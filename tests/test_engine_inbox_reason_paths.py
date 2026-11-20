"""A rejected incoming file is named by its bare file name in the `.reason` text,
never by an absolute path: the reason is committed, and a path carries the
home directory and the login.
"""

from pathlib import Path

import pytest
import yaml

from ccpr.engine import inbox

from _engine_test_helpers import commit_all, git, init_repo

VALID_FIELDS = {
    "timestamp": "2026-09-24T10:00:00+02:00",
    "source": {"agent": "senior-developer"},
    "kind": "bug",
    "severity": "low",
    "location": "src/ccpr/engine/inbox.py:1",
    "summary": "A finding.",
}
NAME = "finding-1.md"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _write_incoming(project, text):
    directory = project / ".ccpr-state" / "inbox" / "incoming"
    directory.mkdir(parents=True)
    path = directory / NAME
    path.write_text(text, encoding="utf-8")
    return path


def _front_matter(**overrides):
    return f"---\n{yaml.safe_dump({**VALID_FIELDS, **overrides}, sort_keys=False)}---\nbody\n"


def _field_issue_with_line():
    return _front_matter(kind="test")


def _yaml_error():
    return "---\nkind: [unclosed\n---\nbody\n"


def _issue_without_line():
    return _front_matter(summary="first line\nsecond line")


SHAPES = [_field_issue_with_line, _yaml_error, _issue_without_line]


def _assert_names_file_not_paths(reason, project, incoming_path):
    assert NAME in reason
    assert str(project) not in reason
    assert str(incoming_path) not in reason
    assert str(Path.home()) not in reason


@pytest.mark.parametrize("make_text", SHAPES, ids=lambda fn: fn.__name__.strip("_"))
def test_reason_names_the_file_by_name_and_no_absolute_path(project, make_text):
    incoming_path = _write_incoming(project, make_text())

    result = inbox.ingest(project)

    assert len(result.rejected) == 1
    reason_file = project / ".ccpr-state" / "inbox" / "rejected" / f"{NAME}.reason"
    _assert_names_file_not_paths(result.rejected[0].reason, project, incoming_path)
    _assert_names_file_not_paths(reason_file.read_text(encoding="utf-8"), project, incoming_path)


def test_committed_reason_names_the_file_by_name_and_no_absolute_path(project):
    incoming_path = _write_incoming(project, _field_issue_with_line())

    inbox.ingest(project)

    committed = git(project, "show", f"HEAD:.ccpr-state/inbox/rejected/{NAME}.reason")
    _assert_names_file_not_paths(committed, project, incoming_path)
