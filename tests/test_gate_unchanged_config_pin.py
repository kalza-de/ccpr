"""The gate's `unchanged` criterion lets `ccpr.config.yml` pass when it differs from the phase base
only in the top-level `ccpr_version` (what `ccpr config pin-version` writes); `read-only` stays strict."""

import pytest

from ccpr import cli

from _engine_test_helpers import commit_all, init_repo
from test_engine_gate_worktree import _read_only_run, _result, _start, _wt

BASE_CONFIG = "# kept by hand\nversion: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
CHANGED = "changed since the phase began: ccpr.config.yml"
PASS = "unchanged since the phase began"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(BASE_CONFIG, encoding="utf-8")
    commit_all(root, "initial project state")
    return root


def _unchanged(project, **kwargs):
    resolution, state = _start(project, team=["senior-developer"], worktree=False, **kwargs)
    return lambda: _result(resolution, project, state.run, "unchanged")


def _write(project, text):
    (project / "ccpr.config.yml").write_text(text, encoding="utf-8")


def test_unchanged_passes_when_a_pin_rewrite_added_ccpr_version_and_dropped_the_comment(project):
    result = _unchanged(project)
    _write(project, "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nccpr_version: 0.6.2\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == ("pass", PASS)


def test_unchanged_passes_when_ccpr_version_changed_its_value(tmp_path):
    root = init_repo(tmp_path / "pinned")
    (root / "ccpr.config.yml").write_text(BASE_CONFIG + "ccpr_version: 0.6.1\n", encoding="utf-8")
    commit_all(root, "pinned project")
    result = _unchanged(root)
    _write(root, BASE_CONFIG + "ccpr_version: 0.6.2\n")

    assert result().status == "pass"


def test_unchanged_fails_when_ccpr_version_was_removed(tmp_path):
    root = init_repo(tmp_path / "pinned")
    (root / "ccpr.config.yml").write_text(BASE_CONFIG + "ccpr_version: 0.6.1\n", encoding="utf-8")
    commit_all(root, "pinned project")
    result = _unchanged(root)
    _write(root, BASE_CONFIG)

    outcome = result()

    assert (outcome.status, outcome.detail) == ("fail", CHANGED)


def test_unchanged_fails_when_another_key_changed(project):
    result = _unchanged(project)
    _write(project, BASE_CONFIG.replace("phase", "step"))

    assert result().detail == CHANGED


def test_unchanged_fails_when_another_key_changed_together_with_ccpr_version(project):
    result = _unchanged(project)
    _write(project, BASE_CONFIG.replace("phase", "step") + "ccpr_version: 0.6.2\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == ("fail", CHANGED)


def test_unchanged_fails_when_the_current_config_does_not_parse(project):
    result = _unchanged(project)
    _write(project, "version: [1\nccpr_version: 0.6.2\n")

    assert result().detail == CHANGED


def test_unchanged_fails_when_the_base_config_does_not_parse(tmp_path):
    root = init_repo(tmp_path / "broken")
    (root / "ccpr.config.yml").write_text("version: [1\n", encoding="utf-8")
    commit_all(root, "broken config")
    result = _unchanged(root)
    _write(root, "version: [1\nccpr_version: 0.6.2\n")

    assert result().detail == CHANGED


def test_unchanged_fails_when_the_current_config_is_not_a_mapping(project):
    result = _unchanged(project)
    _write(project, "- ccpr_version\n")

    assert result().detail == CHANGED


def test_unchanged_fails_when_the_config_was_deleted(project):
    result = _unchanged(project)
    (project / "ccpr.config.yml").unlink()

    assert result().detail == CHANGED


def test_unchanged_fails_for_a_pin_together_with_another_changed_file(project):
    result = _unchanged(project)
    _write(project, "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nccpr_version: 0.6.2\n")
    (project / ".ccpr-custom").mkdir()
    (project / ".ccpr-custom" / "notes.md").write_text("new\n")

    assert result().detail == "changed since the phase began: .ccpr-custom/notes.md"


def test_read_only_still_fails_on_a_ccpr_version_only_change(project):
    _resolution, _state, result = _read_only_run(project, worktree=False)
    _write(project, BASE_CONFIG + "ccpr_version: 0.6.2\n")

    outcome = result()

    assert outcome.status == "fail"
    assert "ccpr.config.yml" in outcome.detail


def test_unchanged_passes_in_the_run_worktree_for_a_pin_only_change(project):
    resolution, state = _start(project, team=["senior-developer"])
    _write(_wt(project, state.run), BASE_CONFIG + "ccpr_version: 0.6.2\n")

    assert _result(resolution, project, state.run, "unchanged").status == "pass"


def test_unchanged_passes_after_a_real_pin_version_in_an_open_run(project, capsys):
    result = _unchanged(project)

    exit_code = cli.main(["config", "pin-version", "0.6.2", "--project", str(project)])

    assert exit_code == 0, capsys.readouterr().err
    assert "ccpr_version: 0.6.2" in (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "# kept by hand" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")
    outcome = result()
    assert (outcome.status, outcome.detail) == ("pass", PASS)
