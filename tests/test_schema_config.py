"""Tests for the ccpr.config.yml project config schema."""

import pytest

from ccpr.schema.config import ProjectConfig, SetupAnswers, WorkItemsConfig, YouTrackConfig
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


def test_youtrack_provider_with_base_url_and_project_only_passes():
    # Since IC-45, ccpr.config.yml never carries a token source itself
    # -- base_url + project is a complete, valid youtrack block.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"base_url": "https://example.invalid", "project": "CCP"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


def test_youtrack_provider_with_token_env_in_repo_config_is_rejected_hard():
    # IC-45: a token source no longer belongs in the versioned
    # ccpr.config.yml at all -- no compatibility shim, rejected with a
    # message pointing at `ccpr config` instead of the old
    # "exactly one of token_env/token_file" cross-field rule.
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

    assert instance is None
    issue = next(i for i in issues if i.field_path == "work_items.youtrack.token_env")
    assert "ccpr config" in issue.reason


def test_youtrack_provider_with_token_file_in_repo_config_is_rejected_hard():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "base_url": "https://example.invalid",
                "project": "CCP",
                "token_file": "/run/secrets/youtrack",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    issue = next(i for i in issues if i.field_path == "work_items.youtrack.token_file")
    assert "ccpr config" in issue.reason


def test_youtrack_base_url_must_be_https():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"base_url": "http://example.invalid", "project": "CCP"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_youtrack_base_url_allows_plain_http_for_loopback_hosts(host):
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"base_url": f"http://{host}:8080", "project": "CCP"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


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


def test_project_field_defaults_to_none_for_backward_compatibility():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.project is None


def test_project_meta_loads_with_type_and_git_host():
    data = {**VALID_FILES, "project": {"type": "service", "git_host": "github"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.project.type == "service"
    assert instance.project.git_host == "github"


def test_project_meta_rejects_unknown_type():
    data = {**VALID_FILES, "project": {"type": "spaceship", "git_host": "github"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "project.type" for i in issues)


def test_project_meta_rejects_unknown_git_host():
    data = {**VALID_FILES, "project": {"type": "service", "git_host": "bitbucket"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "project.git_host" for i in issues)


def test_project_meta_accepts_unknown_as_a_valid_git_host():
    data = {**VALID_FILES, "project": {"type": "cli", "git_host": "unknown"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


# `ccpr config write --answers <file.yml>`'s SetupAnswers shape.


def test_setup_answers_minimal_answers_load():
    data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.companion_level == "phase"


def test_setup_answers_raw_token_field_under_youtrack_is_rejected_not_written():
    data = {
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "base_url": "https://example.invalid",
                "project": "CCP",
                "token": "secret-value-that-must-never-be-written",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any(i.field_path == "work_items.youtrack.token" and i.reason == "unknown field" for i in issues)


def test_setup_answers_project_type_and_git_host_are_optional_overrides():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "step",
        "project_type": "library",
        "git_host": "gitlab",
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.project_type == "library"
    assert instance.git_host == "gitlab"


def test_setup_answers_commands_and_regulatory_are_optional():
    data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.commands is None
    assert instance.regulatory is None
    assert instance.playbook_sources is None
    assert instance.youtrack_credentials is None


def test_setup_answers_youtrack_credentials_with_token_env_loads():
    data = {
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"base_url": "https://example.invalid", "project": "CCP"},
        },
        "companion_level": "phase",
        "youtrack_credentials": {"token_env": "YOUTRACK_TOKEN"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.youtrack_credentials.token_env == "YOUTRACK_TOKEN"
    assert instance.youtrack_credentials.token_file is None


def test_setup_answers_youtrack_credentials_rejects_a_raw_token_field():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "youtrack_credentials": {"token": "super-secret-do-not-write-me"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any(i.field_path == "youtrack_credentials.token" and i.reason == "unknown field" for i in issues)


def test_setup_answers_youtrack_credentials_rejects_both_sources_given():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "youtrack_credentials": {"token_env": "X", "token_file": "/tmp/y"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any("exactly one of" in i.reason for i in issues)
