"""Guard: every git subprocess of the engine goes through `ccpr.engine.gitops.run_git`,
which pins `GIT_NO_REPLACE_OBJECTS`, so a `refs/replace/*` ref planted in
the repo can never change what an ancestry, diff or hash check sees.
"""

import ast
import os
import subprocess
from pathlib import Path

from ccpr.engine import gitops

from _cli_engine_test_helpers import commit_all, git, init_repo, make_project, run_ccpr

SCRIPTS = Path(__file__).resolve().parent.parent / "src" / "ccpr"
SUBPROCESS_CALLS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput"}

# Direct subprocess calls allowed per module: the helper itself, and the
# recipe-defined command runner (never git).
# engine/sprintrun.py: the one `claude` session Popen of the sprint runner (never git; its
# git calls go through gitops).
ALLOWED_CALLS = {"engine/gitops.py": 1, "engine/commandrun.py": 1, "engine/sprintrun.py": 1}
# Modules that may import subprocess at all (setup/detect.py only for its exception types).
ALLOWED_IMPORTS = {"engine/gitops.py", "engine/commandrun.py", "setup/detect.py", "engine/sprintrun.py"}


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
        rel = path.relative_to(SCRIPTS).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if len(_subprocess_calls(tree)) != ALLOWED_CALLS.get(rel, 0):
            unexpected.append(f"{rel}: unexpected direct subprocess call count")
        if _imports_subprocess(tree) and rel not in ALLOWED_IMPORTS:
            unexpected.append(f"{rel}: imports subprocess")

    assert unexpected == []


def test_run_git_ignores_a_replace_ref_while_plain_git_follows_it(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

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
    guarded = gitops.run_git(argv, capture_output=True, text=True).stdout.strip()

    assert (plain, guarded) == ("second", "first")


def test_git_env_keeps_the_environment_and_pins_the_variable(monkeypatch):
    monkeypatch.setenv("CCPR_TEST_MARKER", "kept")
    monkeypatch.setenv("GIT_NO_REPLACE_OBJECTS", "0")

    env = gitops.git_env({"EXTRA": "1"})

    assert (env["CCPR_TEST_MARKER"], env["EXTRA"], env["GIT_NO_REPLACE_OBJECTS"]) == ("kept", "1", "1")


def test_git_env_drops_the_variables_that_redirect_git_to_another_repository(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/elsewhere/.git")
    monkeypatch.setenv("GIT_WORK_TREE", "/elsewhere")

    env = gitops.git_env()

    assert "GIT_DIR" not in env
    assert "GIT_WORK_TREE" not in env


def test_git_env_still_applies_an_extra_git_variable(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/elsewhere/.git")

    env = gitops.git_env({"GIT_INDEX_FILE": "/tmp/throwaway-index"})

    assert env["GIT_INDEX_FILE"] == "/tmp/throwaway-index"


def test_run_git_acts_on_the_directory_it_is_given_not_on_the_repo_git_dir_names(tmp_path, monkeypatch):
    here = init_repo(tmp_path / "here")
    there = init_repo(tmp_path / "there")
    (there / "f").write_text("a\n")
    commit_all(there, "only in there")
    monkeypatch.setenv("GIT_DIR", str(there / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(there))

    toplevel = gitops.run(here, ["rev-parse", "--show-toplevel"])

    assert Path(toplevel).resolve() == here.resolve()


def test_runs_start_commits_into_the_project_even_when_git_dir_and_work_tree_name_another_repo(tmp_path):
    project_root = make_project(tmp_path)
    other = init_repo(tmp_path / "other")
    (other / "f").write_text("a\n")
    commit_all(other, "other repo state")
    other_head = git(other, "rev-parse", "HEAD").strip()
    project_head = git(project_root, "rev-parse", "HEAD").strip()
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    env.update({"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)})

    result = run_ccpr(project_root, "runs", "start", "bugfix", env=env)

    assert result.returncode == 0, result.stderr
    assert git(other, "rev-parse", "HEAD").strip() == other_head
    assert not (other / ".ccpr-state").exists()
    assert git(project_root, "rev-parse", "HEAD").strip() != project_head
    assert git(project_root, "log", "-1", "--format=%s").strip().endswith(" start")
    assert any((project_root / ".ccpr-state" / "runs").glob("*.md"))
