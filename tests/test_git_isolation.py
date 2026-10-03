"""Guard: every git subprocess of the engine goes through `ccpr.gitrun`,
which pins `GIT_NO_REPLACE_OBJECTS`, so a `refs/replace/*` ref planted in
the repo can never change what an ancestry, diff or hash check sees.
"""

import ast
import subprocess
from pathlib import Path

from ccpr import gitrun

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts" / "ccpr"
SUBPROCESS_CALLS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput"}

# Direct subprocess calls allowed per module: the helper itself, and the
# recipe-defined command runner (never git).
# engine/sprintrun.py: the one `claude` session Popen of the sprint runner (never git; its
# git calls go through gitops).
ALLOWED_CALLS = {"gitrun.py": 1, "engine/gate.py": 1, "engine/sprintrun.py": 1}
# Modules that may import subprocess at all (setup/detect.py only for its exception types).
ALLOWED_IMPORTS = {"gitrun.py", "engine/gate.py", "setup/detect.py", "engine/sprintrun.py"}


def _subprocess_calls(tree):
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in SUBPROCESS_CALLS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
    ]


def _imports_subprocess(tree):
    return any(
        (isinstance(n, ast.Import) and any(a.name == "subprocess" for a in n.names))
        or (isinstance(n, ast.ImportFrom) and n.module == "subprocess")
        for n in ast.walk(tree)
    )


def test_no_production_module_spawns_a_subprocess_outside_the_git_helper():
    unexpected = []
    for path in sorted(SCRIPTS.rglob("*.py")):
        if "_vendor" in path.parts:
            continue
        rel = path.relative_to(SCRIPTS).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if len(_subprocess_calls(tree)) != ALLOWED_CALLS.get(rel, 0):
            unexpected.append(f"{rel}: unexpected direct subprocess call count")
        if _imports_subprocess(tree) and rel not in ALLOWED_IMPORTS:
            unexpected.append(f"{rel}: imports subprocess")

    assert unexpected == []


def test_run_git_ignores_a_replace_ref_while_plain_git_follows_it(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "f").write_text("a\n")
    git("add", "f")
    git("commit", "-q", "-m", "first")
    first = git("rev-parse", "HEAD")
    (tmp_path / "f").write_text("b\n")
    git("commit", "-q", "-am", "second")
    second = git("rev-parse", "HEAD")
    git("replace", "-f", first, second)
    argv = ["git", "-C", str(tmp_path), "log", "-1", "--format=%s", first]

    plain = subprocess.run(argv, capture_output=True, text=True).stdout.strip()
    guarded = gitrun.run_git(argv, capture_output=True, text=True).stdout.strip()

    assert (plain, guarded) == ("second", "first")


def test_git_env_keeps_the_environment_and_pins_the_variable(monkeypatch):
    monkeypatch.setenv("CCPR_TEST_MARKER", "kept")
    monkeypatch.setenv("GIT_NO_REPLACE_OBJECTS", "0")

    env = gitrun.git_env({"EXTRA": "1"})

    assert (env["CCPR_TEST_MARKER"], env["EXTRA"], env["GIT_NO_REPLACE_OBJECTS"]) == ("kept", "1", "1")
