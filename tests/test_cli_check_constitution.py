"""`ccpr check` (no paths) warns about constitution lines that are not rules.

Each test works in a throwaway git project (also the working directory).
`ccpr.cli.data_root` points at an empty directory, so only the project's own
files count as checked.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

CONSTITUTION_PATH = ".claude/rules/constitution.md"
WARNING_SUFFIX = "not a rule of the form `- C<n>: <sentence>` -- skipped"


@pytest.fixture(autouse=True)
def _empty_packaged_data(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "data_root", lambda: tmp_path / "no-packaged-data")


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    items = root / ".ccpr-state" / "workitems"
    items.mkdir(parents=True)
    (items / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo item\ntype: task\nstate: open\npriority: medium\n---\nBody.\n",
        encoding="utf-8",
    )
    return root


def _write_constitution(project, text):
    path = project / CONSTITUTION_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_check_warns_once_per_malformed_constitution_line_with_its_line_number(project, capsys):
    _write_constitution(project, "## Must\n- C1: fine rule\n- C7 missing colon\n* C8: star bullet\n- C9: ok\n")

    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        f"ccpr check: warning: {CONSTITUTION_PATH}:3: {WARNING_SUFFIX}",
        f"ccpr check: warning: {CONSTITUTION_PATH}:4: {WARNING_SUFFIX}",
    ]
    assert exit_code == 0
    assert "1 file(s) checked, 0 error(s)" in captured.out


def test_check_prints_no_warning_for_a_constitution_with_only_valid_rules(project, capsys):
    _write_constitution(project, "# Constitution\n\nProse.\n\n## Must\n\n- C1: fine rule\n\n## Should\n\n- C2: ok\n")

    exit_code = cli.main(["check"])

    assert exit_code == 0
    assert capsys.readouterr().err == ""


def test_check_prints_no_warning_without_a_constitution_file(project, capsys):
    exit_code = cli.main(["check"])

    assert exit_code == 0
    assert capsys.readouterr().err == ""


def test_check_with_paths_does_not_read_the_constitution(project, capsys):
    _write_constitution(project, "## Must\n- C7 missing colon\n")
    target = project / ".ccpr-state" / "workitems"

    exit_code = cli.main(["check", str(target)])

    assert exit_code == 0
    assert capsys.readouterr().err == ""


def test_check_numbers_lines_by_newline_only_so_a_form_feed_does_not_shift_them(project, capsys):
    _write_constitution(project, "## Must\n- C1: page\x0cbreak\n- C2 bad\n")

    cli.main(["check"])

    assert capsys.readouterr().err.splitlines() == [f"ccpr check: warning: {CONSTITUTION_PATH}:3: {WARNING_SUFFIX}"]


@pytest.mark.parametrize("marker", ["-", "*", "+"])
def test_check_warns_for_a_list_item_with_any_of_the_three_markers(project, capsys, marker):
    _write_constitution(project, f"## Should\n{marker} C1 not a rule\n")

    cli.main(["check"])

    assert capsys.readouterr().err.splitlines() == [f"ccpr check: warning: {CONSTITUTION_PATH}:2: {WARNING_SUFFIX}"]


@pytest.mark.parametrize("section", ["Must", "Should"])
def test_check_warns_in_both_rule_sections(project, capsys, section):
    _write_constitution(project, f"## {section}\n- C1 bad\n")

    cli.main(["check"])

    assert WARNING_SUFFIX in capsys.readouterr().err


def test_check_does_not_warn_for_a_list_item_outside_must_and_should(project, capsys):
    _write_constitution(project, "## Notes\n- anything goes here\n")

    cli.main(["check"])

    assert capsys.readouterr().err == ""
