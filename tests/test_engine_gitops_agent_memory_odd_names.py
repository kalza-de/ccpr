"""`agent_memory_changes` reports a memory file under the exact bytes of its name."""

import os

import pytest

from ccpr.engine import gitops

from _engine_test_helpers import commit_all, init_repo


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(b"a\rb.md", id="cr-inside"),
        pytest.param(b"ab.md\r", id="cr-at-end"),
        pytest.param(b"a\r\nb.md", id="crlf"),
        pytest.param(b"a\nb.md", id="newline"),
        pytest.param(b"a\xffb.md", id="not-utf8"),
    ],
)
def test_a_changed_memory_file_is_reported_under_its_exact_name(project, name):
    directory = os.fsencode(project) + b"/.claude/agent-memory/x"
    os.makedirs(directory)
    try:
        with open(directory + b"/" + name, "wb") as handle:
            handle.write(b"memory\n")
    except OSError:
        pytest.skip("this file system refuses the name")

    expected = ".claude/agent-memory/x/" + name.decode("utf-8", errors="surrogateescape")
    assert gitops.agent_memory_changes(project) == [expected]
