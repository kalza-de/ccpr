"""Tests for file-kind derivation and the check_file()/discover
functions that back the `ccpr check` subcommand.
"""

from pathlib import Path

import pytest

from ccpr.schema.check import UnknownKindError, check_file, derive_kind, discover_default_files


def test_recipe_file_is_derived_from_recipes_directory():
    assert derive_kind(Path("recipes/bugfix.md")) == "recipe"


def test_agent_file_is_derived_from_agents_directory():
    assert derive_kind(Path("agents/senior-developer.md")) == "agent"


def test_phase_manifest_is_derived_from_manifest_filename():
    assert derive_kind(Path("phases/p5-implementation/manifest.md")) == "phase-manifest"


def test_step_file_is_any_other_markdown_file_under_a_phase_dir():
    assert derive_kind(Path("phases/p5-implementation/implement.md")) == "step"


def test_config_file_is_derived_from_its_fixed_filename():
    assert derive_kind(Path("/some/where/ccpr.config.yml")) == "config"


def test_unrecognised_location_raises():
    with pytest.raises(UnknownKindError):
        derive_kind(Path("docs/random-notes.md"))


def test_run_file_is_derived_from_ccpr_state_runs_directory():
    assert derive_kind(Path(".ccpr-state/runs/bugfix-a1b2.md")) == "run"


def test_inbox_entries_file_is_derived_from_ccpr_state_inbox_entries_directory():
    assert derive_kind(Path(".ccpr-state/inbox/entries/deadbeefdeadbeef.md")) == "inbox-entry"


def test_inbox_incoming_file_is_derived_from_ccpr_state_inbox_incoming_directory():
    assert derive_kind(Path(".ccpr-state/inbox/incoming/some-finding.md")) == "inbox-entry"


def test_work_item_file_is_derived_from_ccpr_state_workitems_directory():
    assert derive_kind(Path(".ccpr-state/workitems/wi-a1b2c3.md")) == "work-item"


def test_milestones_file_is_derived_from_its_fixed_ccpr_state_path():
    assert derive_kind(Path(".ccpr-state/milestones.yml")) == "milestones-file"


def test_a_yml_file_named_milestones_elsewhere_is_not_recognised():
    with pytest.raises(UnknownKindError):
        derive_kind(Path("docs/milestones.yml"))


def test_check_file_on_valid_fixture_has_no_issues():
    path = Path(__file__).parent / "fixtures" / "recipes" / "valid-recipe.md"

    issues = check_file(path)

    assert issues == []


def test_check_file_on_invalid_fixture_reports_issues():
    path = Path(__file__).parent / "fixtures" / "recipes" / "invalid-recipe.md"

    issues = check_file(path)

    assert issues != []


def test_check_file_on_a_valid_run_file_has_no_issues(tmp_path):
    path = tmp_path / ".ccpr-state" / "runs" / "bugfix-a1b2.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\n"
        "run: bugfix-a1b2\n"
        "status: open\n"
        "recipe: bugfix\n"
        "recipe_version: 1\n"
        "ccpr_ref: deadbeef\n"
        "phase: p5-implementation\n"
        "iteration: 0\n"
        "gate_attempts: 0\n"
        "decisions: []\n"
        "---\n",
        encoding="utf-8",
    )

    assert derive_kind(path) == "run"
    assert check_file(path) == []


def test_check_file_on_a_valid_inbox_entry_has_no_issues(tmp_path):
    path = tmp_path / ".ccpr-state" / "inbox" / "entries" / "deadbeefdeadbeef.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"  # unquoted, as an agent would naturally write it
        "source:\n"
        "  agent: senior-developer\n"
        "kind: bug\n"
        "severity: low\n"
        "location: scripts/ccpr/schema/loader.py:42\n"
        "summary: Edge case not covered by the current type check.\n"
        "fingerprint: deadbeefdeadbeef\n"
        "---\n",
        encoding="utf-8",
    )

    assert derive_kind(path) == "inbox-entry"
    assert check_file(path) == []


def test_check_file_refuses_a_leaf_symlinked_run_file(tmp_path):
    real = tmp_path / "elsewhere" / "victim.md"
    real.parent.mkdir(parents=True)
    real.write_text(
        "---\n"
        "run: secret-recipe-zzzz\nstatus: open\nrecipe: secret-recipe\n"
        "recipe_version: 1\nccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\n"
        "gate_attempts: 0\ndecisions: []\n---\n",
        encoding="utf-8",
    )
    link = tmp_path / ".ccpr-state" / "runs" / "bugfix-a1b2.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)

    issues = check_file(link)

    assert any("symlink" in i.reason.lower() for i in issues)


def test_check_file_refuses_a_leaf_symlinked_inbox_entry(tmp_path):
    real = tmp_path / "elsewhere" / "victim.md"
    real.parent.mkdir(parents=True)
    real.write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"
        "source:\n  agent: attacker\n"
        "kind: bug\nseverity: low\nlocation: a.py:1\nsummary: Planted.\n"
        "---\n",
        encoding="utf-8",
    )
    link = tmp_path / ".ccpr-state" / "inbox" / "entries" / "deadbeefdeadbeef.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)

    issues = check_file(link)

    assert any("symlink" in i.reason.lower() for i in issues)


def test_discover_default_files_only_looks_under_the_three_known_dirs(tmp_path):
    (tmp_path / "recipes").mkdir()
    (tmp_path / "recipes" / "bugfix.md").write_text("x", encoding="utf-8")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "dev.md").write_text("x", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("x", encoding="utf-8")

    found = discover_default_files(tmp_path)

    assert {p.name for p in found} == {"bugfix.md", "dev.md"}


def test_discover_default_files_on_a_repo_with_no_content_yet_is_empty(tmp_path):
    (tmp_path / "recipes").mkdir()
    (tmp_path / "phases").mkdir()
    (tmp_path / "agents").mkdir()

    found = discover_default_files(tmp_path)

    assert found == []


def test_a_file_in_a_regulatory_dir_is_checked_as_a_regulatory_pack(tmp_path):
    valid = tmp_path / "regulatory" / "nis2.md"
    invalid = tmp_path / "regulatory" / "gobd.md"
    valid.parent.mkdir()
    valid.write_text(
        "---\nid: nis2\ntitle: Pack\ncriteria:\n  - tags: [security]\n    criterion:\n"
        "      type: manual\n      check: audit trail\n---\n# Pack\n"
    )
    invalid.write_text("---\nid: gobd\ntitle: Pack\n---\n# Pack\n")

    assert derive_kind(valid) == "regulatory-pack"
    assert check_file(valid) == []
    assert [issue.field for issue in check_file(invalid)] == ["criteria"]


def test_a_regulatory_pack_that_is_a_symlink_is_reported(tmp_path):
    target = tmp_path / "elsewhere.md"
    target.write_text("---\nid: nis2\ntitle: Pack\ncriteria: []\n---\n# Pack\n")
    link = tmp_path / "regulatory" / "nis2.md"
    link.parent.mkdir()
    link.symlink_to(target)

    assert check_file(link) != []
