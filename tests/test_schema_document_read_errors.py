"""Regression tests: an unreadable file must become an Issue, not crash.

`ccpr check` scans a whole tree of files; a single binary/non-UTF-8 or
otherwise unreadable file must not take the whole run down with an
uncaught exception -- it should be reported like any other invalid
file and let the rest of the batch continue.
"""

from ccpr.schema.agent import Agent
from ccpr.schema.config import ProjectConfig
from ccpr.schema.document import load_markdown_document, load_yaml_document


def test_non_utf8_markdown_file_is_reported_as_an_issue_not_a_crash(tmp_path):
    path = tmp_path / "broken.md"
    path.write_bytes(b"---\nname: demo\n\xff\xfe---\nbody\n")

    result = load_markdown_document(path, Agent)

    assert not result.ok
    assert str(path) in result.issues[0].file


def test_non_utf8_yaml_file_is_reported_as_an_issue_not_a_crash(tmp_path):
    path = tmp_path / "ccpr.config.yml"
    path.write_bytes(b"version: 1\n\xff\xfe\n")

    result = load_yaml_document(path, ProjectConfig)

    assert not result.ok
    assert str(path) in result.issues[0].file


def test_missing_file_is_reported_as_an_issue_not_a_crash(tmp_path):
    path = tmp_path / "does-not-exist.md"

    result = load_markdown_document(path, Agent)

    assert not result.ok
    assert str(path) in result.issues[0].file
