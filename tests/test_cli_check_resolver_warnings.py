"""`ccpr check` (no paths) reports resolver warnings on stderr.

A stale `based_on` copy is the one warning the resolver produces. It is
printed as `ccpr check: warning: <message>`, not counted, and does not change
the exit code. Each test works in a throwaway git project that is also the
working directory, with the shipped recipes as packaged data.
"""

import re
from pathlib import Path

import pytest

from ccpr import cli
from ccpr.schema.document import Issue

from _cli_engine_test_helpers import init_repo

SHIPPED_BUGFIX = Path(__file__).resolve().parent.parent / "src" / "ccpr" / "data" / "recipes" / "bugfix.md"
STALE_COPY = ".ccpr-custom/recipes/my-fix.md"


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    text = SHIPPED_BUGFIX.read_text(encoding="utf-8")
    text = re.sub(r"^id: bugfix$", "id: my-fix\nbased_on: bugfix@0", text, count=1, flags=re.M)
    copy = root / STALE_COPY
    copy.parent.mkdir(parents=True)
    copy.write_text(text, encoding="utf-8")
    return root


def _write_invalid_work_item(project):
    items = project / ".ccpr-state" / "workitems"
    items.mkdir(parents=True)
    (items / "wi-b2c3d4.md").write_text(
        "---\nid: wi-b2c3d4\ntitle: Demo\ntype: task\nstate: open\npriority: medium\nparent: wi-000000\n---\nBody.\n",
        encoding="utf-8",
    )


def _assert_one_stale_warning(err):
    lines = err.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("ccpr check: warning: ")
    assert STALE_COPY in lines[0]
    assert "based on bugfix@0, but the current version is 1" in lines[0]


def test_check_warns_on_stderr_about_a_stale_based_on_copy_and_still_exits_0(project, capsys):
    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 0
    _assert_one_stale_warning(captured.err)
    assert "0 error(s)" in captured.out


def test_check_does_not_count_the_warning_next_to_a_real_error(project, capsys):
    _write_invalid_work_item(project)

    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "wi-b2c3d4.md" in captured.out
    assert "warning" not in captured.out
    assert "1 error(s)" in captured.out.splitlines()[-1]
    _assert_one_stale_warning(captured.err)


def test_check_with_an_explicit_path_prints_no_resolver_warning(project, capsys):
    exit_code = cli.main(["check", STALE_COPY])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "warning:" not in captured.err


def test_handbook_check_section_says_stale_based_on_copies_are_warnings():
    handbook = (Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md").read_text(
        encoding="utf-8"
    )
    section = handbook.split("### `ccpr check`", 1)[1].split("\n### ", 1)[0]

    assert "stale `based_on` copies as warnings" in " ".join(section.split())


def test_check_prints_a_repeated_resolver_warning_only_once(project, monkeypatch, capsys):
    warning = Issue(STALE_COPY, "based_on", "based on bugfix@0, but the current version is 1")
    monkeypatch.setattr(cli, "_resolver_issues", lambda root: ([], [warning, warning]))

    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err.count("ccpr check: warning: ") == 1


def test_check_prints_an_error_and_a_warning_that_share_file_field_and_reason(project, monkeypatch, capsys):
    reason = "based on bugfix@0, but the current version is 1"
    error = Issue(STALE_COPY, "based_on", reason)
    warning = Issue(STALE_COPY, "based_on", reason)
    monkeypatch.setattr(cli, "_resolver_issues", lambda root: ([error], [warning]))

    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert error.format() in captured.out.splitlines()
    assert captured.err.count("ccpr check: warning: ") == 1
    assert "1 error(s)" in captured.out.splitlines()[-1]
