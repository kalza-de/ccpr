"""Builds the committed files `ccpr cleanup` works on, in a plain git repository (not collected by
pytest itself).
"""

import os
from pathlib import Path

from _engine_test_helpers import commit_all, git, init_repo
from ccpr.engine import runs
from ccpr.schema.run import RunState

RUNS = ".ccpr-state/runs"
ENTRIES = ".ccpr-state/inbox/entries"
REJECTED = ".ccpr-state/inbox/rejected"


def run_file_text(run_id, status="closed"):
    state = RunState(
        run=run_id, status=status, recipe=run_id.rpartition("-")[0], recipe_version=1,
        phase="p", iteration=0, gate_attempts=0, decisions=[], ccpr_version="0.7.10",
    )  # fmt: skip
    return runs._render(state, "")


def entry_text(fingerprint, status="open"):
    reference = "reference: IC-1\n" if status == "converted" else ""
    reason = "reason: duplicate\n" if status == "rejected" else ""
    return (
        "---\ntimestamp: '2026-11-03T20:45:00+01:00'\nsource:\n  agent: code-reviewer\nkind: bug\nseverity: low\n"
        f"location: a.py\nsummary: s\nfingerprint: {fingerprint}\nstatus: {status}\noccurrences: 1\n{reference}{reason}---\nbody\n"
    )


def write(root, rel, text="report\n"):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_repo(tmp_path, files):
    """A repository whose single commit holds `files` (path -> text)."""
    root = init_repo(tmp_path / "repo")
    write(root, "README.md", "x\n")
    for rel, text in files.items():
        write(root, rel, text)
    commit_all(root, "state")
    return root


def run_path(run_id):
    return f"{RUNS}/{run_id}.md"


def entry_path(fingerprint):
    return f"{ENTRIES}/{fingerprint}.md"


def head_files(root):
    return set(git(root, "ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0")) - {""}


def symlink_dir(root, rel, target):
    """Replace the committed directory `rel` by a symlink to `target` (a directory outside the project)."""
    import shutil

    shutil.rmtree(Path(root) / rel)
    os.symlink(target, Path(root) / rel)
