"""Tests for file-kind derivation and the check_file()/discover
functions that back the `ccpr check` subcommand.
"""

from pathlib import Path

import pytest

from ccpr.schema.check import UnknownKindError, check_file, derive_kind, discover_default_files


def test_playbook_file_is_derived_from_playbooks_directory():
    assert derive_kind(Path("playbooks/bugfix.md")) == "playbook"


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


def test_check_file_on_valid_fixture_has_no_issues():
    path = Path(__file__).parent / "fixtures" / "playbooks" / "valid-playbook.md"

    issues = check_file(path)

    assert issues == []


def test_check_file_on_invalid_fixture_reports_issues():
    path = Path(__file__).parent / "fixtures" / "playbooks" / "invalid-playbook.md"

    issues = check_file(path)

    assert issues != []


def test_discover_default_files_only_looks_under_the_three_known_dirs(tmp_path):
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "playbooks" / "bugfix.md").write_text("x", encoding="utf-8")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "dev.md").write_text("x", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("x", encoding="utf-8")

    found = discover_default_files(tmp_path)

    assert {p.name for p in found} == {"bugfix.md", "dev.md"}


def test_discover_default_files_on_a_repo_with_no_content_yet_is_empty(tmp_path):
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "phases").mkdir()
    (tmp_path / "agents").mkdir()

    found = discover_default_files(tmp_path)

    assert found == []
