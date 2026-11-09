"""File names that text-mode decoding would alter (a carriage return, bytes that are
not UTF-8) go through the baseline listing and back to git under their own bytes.
"""

import os
import subprocess

import pytest

from ccpr.engine import readonly

from _cli_engine_test_helpers import make_project, run_ccpr
from _engine_test_helpers import commit_all, init_repo

ODD_NAMES = [
    pytest.param(b"a\rb.txt", id="cr-inside"),
    pytest.param(b"ab.txt\r", id="cr-at-end"),
    pytest.param(b"a\r\nb.txt", id="crlf"),
    pytest.param(b"a\nb.txt", id="newline"),
    pytest.param(b" lead.txt", id="leading-space"),
    pytest.param(b"a\xffb.txt", id="not-utf8"),
]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _write(project, name, content=b"x\n"):
    try:
        with open(os.fsencode(project) + b"/" + name, "wb") as handle:
            handle.write(content)
    except OSError:
        pytest.skip("this file system refuses the name")
    return name.decode("utf-8", errors="surrogateescape")


def _tree_names(project, tree):
    out = subprocess.run(
        ["git", "-C", str(project), "ls-tree", "-r", "-z", "--name-only", tree], capture_output=True, check=True
    ).stdout
    return [n.decode("utf-8", errors="surrogateescape") for n in out.split(b"\0") if n]


@pytest.mark.parametrize("scope", [["."], ["*"]])
@pytest.mark.parametrize("name", ODD_NAMES)
def test_a_file_name_is_in_the_baseline_tree_byte_exact(project, name, scope):
    exact = _write(project, name)

    base = readonly._content_tree_hash(project, scope)

    assert exact in _tree_names(project, base)


@pytest.mark.parametrize("name", ODD_NAMES)
def test_a_force_added_ignored_file_is_in_the_baseline_tree_byte_exact(project, name):
    (project / ".gitignore").write_text("*.txt\n")
    commit_all(project, "ignore text files")
    exact = _write(project, name)
    subprocess.run(["git", "-C", str(project), "add", "-f", "--", exact], check=True)

    base = readonly.compute_content_base(project)

    assert exact in _tree_names(project, base)


@pytest.mark.parametrize("name", ODD_NAMES)
def test_changed_paths_returns_the_edited_file_name_byte_exact(project, name):
    exact = _write(project, name)
    base = readonly.compute_content_base(project)

    _write(project, name, b"changed\n")

    assert readonly.changed_paths(project, base, ["."]) == [exact]


def test_runs_start_works_with_an_untracked_file_whose_name_has_a_carriage_return(tmp_path):
    project_root = make_project(tmp_path)
    _write(project_root, b"a\rb.txt")

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 0, result.stderr
