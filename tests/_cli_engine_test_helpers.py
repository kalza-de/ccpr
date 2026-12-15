"""Shared test helpers for the engine CLI test modules (not collected by
pytest itself -- imported explicitly, hence the leading underscore).

Builds a fresh project root (one git repo) and, next to it, a ccpr copy
(this repo's own `src/`, with a fixture `recipes/`/`phases/`/`agents/` tree as
its packaged data). The copy is a plain directory: ccpr reads its version from
the installed distribution metadata, not from git (`fake_installed_ccpr()`).
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_CCPR_ROOT = REPO_ROOT / "tests" / "fixtures" / "engine_cli"
SHIPPED_DATA_ROOT = REPO_ROOT / "src" / "ccpr" / "data"

DEFAULT_CONFIG = """\
version: 1
work_items:
  provider: files
companion_level: step
commands:
  tests: "true"
"""


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def init_repo(root, *, ignore_worktrees=True):
    """A fresh git repository at `root`. `ignore_worktrees` has git ignore `.ccpr-worktrees/` through
    `.git/info/exclude`, as the managed `.gitignore` block of `ccpr init` does for a real project; ccpr refuses
    to create a worktree where that is not so, and `.gitignore` itself stays free for the test's own lines.
    """
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    if ignore_worktrees:
        exclude = root / ".git" / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(".ccpr-worktrees/\n")
    return root


def commit_all(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def ccpr_data_dir_of(ccpr_root):
    """The packaged data directory inside a ccpr checkout root."""
    return Path(ccpr_root) / "src" / "ccpr" / "data"


def ccpr_copy_root(project_root):
    """The root of the ccpr copy `make_project()` built: `ccpr/` next to the project."""
    return Path(project_root).parent / "ccpr"


def ccpr_data_dir(project_root):
    """The packaged data directory of the ccpr copy `make_project()` built."""
    return ccpr_data_dir_of(ccpr_copy_root(project_root))


def use_copy_data(monkeypatch, project_root):
    """Make in-process engine commands read the ccpr copy's data (what
    `python -m ccpr` from that copy would read), not this repo's shipped data.
    """
    from ccpr.commands import context

    monkeypatch.setattr(context, "packaged_data_root", lambda: ccpr_data_dir(project_root))


def _ignore_packaged_data(directory, names):
    return ["data"] if Path(directory).name == "ccpr" and Path(directory).parent.name == "src" else []


def make_project(tmp_path, *, config=DEFAULT_CONFIG, source_root=FIXTURE_CCPR_ROOT, ignore_worktrees=True):
    """A fresh `<tmp_path>/project` plus a ccpr copy `<tmp_path>/ccpr`:
    this repo's own `src/` (the engine, without its shipped
    `ccpr/data/`) plus `source_root`'s `recipes/`/`phases/`/`agents/` tree
    as the copy's `ccpr/data/`; only the project is a git repo.

    `source_root` defaults to `FIXTURE_CCPR_ROOT` (the fixture set every
    other engine CLI test module uses); pass `SHIPPED_DATA_ROOT` to walk
    this repo's own *real* shipped recipes/phases/agents instead, e.g. for
    an end-to-end test of a real shipped recipe.

    Returns the project root `Path`.
    """
    project_root = tmp_path / "project"
    ccpr_root = ccpr_copy_root(project_root)

    init_repo(project_root, ignore_worktrees=ignore_worktrees)
    (project_root / "ccpr.config.yml").write_text(config, encoding="utf-8")
    commit_all(project_root, "initial project state")

    shutil.copytree(REPO_ROOT / "src", ccpr_root / "src", dirs_exist_ok=True, ignore=_ignore_packaged_data)
    for name in ("agents", "recipes", "phases", "regulatory"):
        if (source_root / name).is_dir():
            shutil.copytree(source_root / name, ccpr_data_dir(project_root) / name, dirs_exist_ok=True)

    return project_root


def ccpr_argv(*args):
    """The command line that launches ccpr: `python -m ccpr`, found through the
    `PYTHONPATH` that `ccpr_env` sets.
    """
    return [sys.executable, "-m", "ccpr", *args]


def ccpr_env(src_root, env=None):
    """`env` (default: the current environment) with `PYTHONPATH` pointing at
    `src_root`, so a launched ccpr imports from there and an installed or
    editable ccpr cannot shadow it. `CLAUDE_PROJECT_DIR` is always dropped, from
    the current environment and from an explicit `env` alike: it would name the
    project root of whoever runs the tests.
    """
    launched = dict(os.environ if env is None else env)
    launched.pop("CLAUDE_PROJECT_DIR", None)
    launched["PYTHONPATH"] = str(src_root)
    return launched


def copy_src_root(project_root):
    """The `src/` directory of the ccpr copy `make_project()` built."""
    return ccpr_copy_root(project_root) / "src"


def launch_kwargs(project_root, env=None):
    """The `cwd` and `env` every launch of ccpr against `project_root` shares:
    the project root as working directory, ccpr imported from the copy's `src`.
    """
    return {"cwd": str(project_root), "env": ccpr_env(copy_src_root(project_root), env)}


def run_ccpr(project_root, *args, env=None):
    """Run ccpr (`python -m ccpr`, imported from the copy's `src`) as
    a subprocess against `project_root`. No `--project` is passed --
    project-root detection (working directory = project) is exercised the same
    way a real deployment would use it.
    """
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, **launch_kwargs(project_root, env))


def run_step_done(project_root, step_id, *args):
    """`ccpr step done <step_id>` for a test that does not care about the step's
    documents: `step done` refuses while a declared output is missing, so the
    outputs it names are stubbed (empty files, left for the engine to commit)
    and the command is repeated -- the writer having written them.
    """
    stubbed = set()
    while True:
        result = run_ccpr(project_root, "step", "done", step_id, *args)
        missing = re.findall(r"([^\s;:]+): does not exist", result.stderr)
        if result.returncode == 0 or not missing or stubbed.issuperset(missing):
            return result
        stubbed.update(missing)
        for rel in missing:
            path = project_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()


def fake_installed_ccpr(project_root, version):
    """Make a ccpr launched from the copy report `version` as its installed version:
    a `ccpr-<version>.dist-info` next to the copy's `ccpr` package, found through
    the same `PYTHONPATH` entry. Replaces a fake made before.
    """
    src_root = copy_src_root(project_root)
    for old in src_root.glob("ccpr-*.dist-info"):
        shutil.rmtree(old)
    dist_info = src_root / f"ccpr-{version}.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: ccpr\nVersion: {version}\n", encoding="utf-8")


def pin_ccpr_version(project_root, version):
    """Put `ccpr_version: <version>` into the project's config and commit it."""
    config = project_root / "ccpr.config.yml"
    config.write_text(config.read_text(encoding="utf-8") + f'ccpr_version: "{version}"\n', encoding="utf-8")
    commit_all(project_root, f"pin ccpr {version}")
