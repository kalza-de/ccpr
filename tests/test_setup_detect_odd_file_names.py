"""`detect._git_listed_paths` returns a file name under its exact bytes."""

import os

import pytest

from ccpr.setup import detect

from _engine_test_helpers import commit_all, init_repo


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(b"ab.txt\r", id="cr-at-end"),
        pytest.param(b"a\rb.txt", id="cr-inside"),
        pytest.param(b"a\nb.txt", id="newline"),
        pytest.param(b" lead.txt", id="leading-space"),
        pytest.param(b"a\xffb.txt", id="not-utf8"),
    ],
)
def test_a_listed_file_name_keeps_its_exact_bytes(tmp_path, name):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial")
    try:
        with open(os.fsencode(root) + b"/" + name, "wb") as handle:
            handle.write(b"x\n")
    except OSError:
        pytest.skip("this file system refuses the name")

    listed = list(detect._git_listed_paths(root))

    assert sorted(listed) == sorted(["README.md", name.decode("utf-8", errors="surrogateescape")])


def test_git_listed_paths_is_none_when_the_listing_fails(monkeypatch, tmp_path):
    def _failing_listing(*args, **kwargs):
        raise detect.GitError("git ls-files failed")

    monkeypatch.setattr(detect, "run_nul", _failing_listing)

    assert detect._git_listed_paths(tmp_path) is None
