"""Tests for the ccpr.config.yml project config schema."""

from ccpr.schema.config import ProjectConfig, WorkItemsConfig, YouTrackConfig
from ccpr.schema.loader import load_dataclass

VALID_FILES = {
    "version": 1,
    "work_items": {"provider": "files"},
    "companion_level": "phase",
}


def test_valid_files_provider_config_loads_without_issues():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.work_items.provider == "files"


def test_youtrack_provider_without_youtrack_block_is_rejected():
    data = {
        "version": 1,
        "work_items": {"provider": "youtrack"},
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("youtrack" in i.reason.lower() for i in issues)


def test_youtrack_provider_with_both_token_env_and_token_file_is_rejected():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "base_url": "https://example.invalid",
                "project": "CCP",
                "token_env": "YOUTRACK_TOKEN",
                "token_file": "/run/secrets/youtrack",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("token_env" in i.reason or "token_file" in i.reason for i in issues)


def test_youtrack_provider_with_exactly_one_token_source_passes():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "base_url": "https://example.invalid",
                "project": "CCP",
                "token_env": "YOUTRACK_TOKEN",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


def test_youtrack_provider_without_any_token_source_is_rejected():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"base_url": "https://example.invalid", "project": "CCP"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("token_env" in i.reason or "token_file" in i.reason for i in issues)


def test_companion_level_rejects_unknown_value():
    data = {**VALID_FILES, "companion_level": "always"}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "companion_level" for i in issues)


def test_commands_mapping_allows_free_keys():
    data = {**VALID_FILES, "commands": {"tests": "pytest -q", "lint": "ruff check ."}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.commands["tests"] == "pytest -q"


def test_playbook_sources_defaults_to_none():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.playbook_sources is None
