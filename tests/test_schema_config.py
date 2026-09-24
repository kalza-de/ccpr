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


class DescribeSetupAnswers:
    """`ccpr.setup.answers.yml` shape for `ccpr config write --answers`."""

    def test_minimal_answers_load(self):
        from ccpr.schema.config import SetupAnswers

        data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

        instance, issues = load_dataclass(data, SetupAnswers)

        assert issues == []
        assert instance.companion_level == "phase"

    def test_a_raw_token_field_under_youtrack_is_rejected_not_written(self):
        from ccpr.schema.config import SetupAnswers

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

    def test_project_type_and_git_host_are_optional_overrides(self):
        from ccpr.schema.config import SetupAnswers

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

    def test_commands_and_regulatory_are_optional(self):
        from ccpr.schema.config import SetupAnswers

        data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

        instance, issues = load_dataclass(data, SetupAnswers)

        assert issues == []
        assert instance.commands is None
        assert instance.regulatory is None
        assert instance.playbook_sources is None
