"""Tests for `ccpr check`'s default (no-args) scan additionally
covering `.ccpr-state/workitems/*.md` and `.ccpr-state/milestones.yml`
-- this is where a duplicate/inconsistent id or a dangling parent/
milestone reference (e.g. after a bad git merge) actually surfaces,
since nobody would think to pass that path explicitly.

The default scan runs against the project root found from the working
directory (see `cli._run_check()`): each test works in a throwaway git
project (`project`, also the working directory) instead of this repo's
own checkout. `ccpr.cli.data_root` is pointed at an empty directory, so
the shipped recipes, phases and agents do not count as files checked.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo


@pytest.fixture(autouse=True)
def _empty_packaged_data(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "data_root", lambda: tmp_path / "no-packaged-data")


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    return root


def _write_item(directory, item_id, *, type="task", parent=None, milestone=None):
    directory.mkdir(parents=True, exist_ok=True)
    lines = [f"id: {item_id}", "title: Demo item", f"type: {type}", "state: open", "priority: medium"]
    if parent is not None:
        lines.append(f"parent: {parent}")
    if milestone is not None:
        lines.append(f"milestone: {milestone}")
    (directory / f"{item_id}.md").write_text("---\n" + "\n".join(lines) + "\n---\nBody.\n", encoding="utf-8")


def _items_dir(project_root):
    return project_root / ".ccpr-state" / "workitems"


def test_check_default_scan_reports_a_valid_work_item(project, capsys):
    _write_item(_items_dir(project), "wi-a1b2c3")

    exit_code = cli.main(["check"])

    assert exit_code == 0
    assert "1 file(s) checked, 0 error(s)" in capsys.readouterr().out


def test_check_default_scan_reports_a_dangling_parent_reference(project, capsys):
    _write_item(_items_dir(project), "wi-b2c3d4", parent="wi-000000")

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "wi-000000" in out


def test_check_default_scan_reports_a_structural_issue_once_not_twice(project, capsys):
    # A work item's own schema issue is found both by check_file()
    # (structural) and by load_work_items() (which re-parses every
    # file to compute cross-references) -- the existing (file, field,
    # reason, line) dedup in _run_check() must collapse this the same
    # way it already does for the resolver's own re-validation.
    directory = _items_dir(project)
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\nassignee: olli\n---\nBody.\n",
        encoding="utf-8",
    )

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert out.count("assignee") == 1


def test_check_default_scan_reports_the_milestones_file(project, capsys):
    (project / ".ccpr-state").mkdir(parents=True)
    (project / ".ccpr-state" / "milestones.yml").write_text(
        "milestones:\n  - name: Sprint 24\n  - name: Sprint 24\n", encoding="utf-8"
    )

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "duplicate" in out.lower()


def test_check_default_scan_with_no_state_dir_behaves_as_before(project, capsys):

    exit_code = cli.main(["check"])

    assert exit_code == 3
    assert "nothing to check" in capsys.readouterr().err


def test_explicit_path_check_is_unaffected_by_the_default_scan_change(project, capsys):
    # Passing an explicit path still only validates that file --
    # cross-reference checking is exclusively a default-scan behaviour.
    _write_item(_items_dir(project), "wi-b2c3d4", parent="wi-000000")

    exit_code = cli.main(["check", str(_items_dir(project) / "wi-b2c3d4.md")])

    assert exit_code == 0
    assert "1 file(s) checked, 0 error(s)" in capsys.readouterr().out


def test_check_default_scan_reports_a_dependency_cycle_from_a_hand_edit_or_merge(project, capsys):
    directory = _items_dir(project)
    directory.mkdir(parents=True)
    for item_id, other in (("wi-a1b2c3", "wi-b2c3d4"), ("wi-b2c3d4", "wi-a1b2c3")):
        (directory / f"{item_id}.md").write_text(
            f"---\nid: {item_id}\ntitle: T\ntype: task\nstate: open\npriority: medium\n"
            f"depends_on: [{other}]\n---\nBody.\n",
            encoding="utf-8",
        )

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "cycle" in out


def test_check_default_scan_without_a_project_root_fails_instead_of_reporting_success(tmp_path, capsys):
    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert str(tmp_path) in captured.err
    assert "not inside a git repository" in captured.err
    assert "checked" not in captured.out
