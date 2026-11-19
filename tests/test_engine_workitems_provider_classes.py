"""The provider table (`provider_class`) and the class-level methods every
provider class answers without being constructed (`from_config` and the
setup/self-test/discard hooks that callers reach through the class).
"""

import pytest

from ccpr.engine import workitems
from ccpr.engine.workitems import files as workitems_files
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.schema.config import WorkItemsConfig, YouTrackConfig

_MAPS = {
    "type_map": {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"},
    "state_map": {"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"},
    "priority_map": {"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"},
}


def _youtrack_config(**overrides):
    return WorkItemsConfig(
        provider="youtrack", youtrack=YouTrackConfig(instance="tracker-1", project="0-0", **{**_MAPS, **overrides})
    )


def test_provider_class_names_the_class_of_each_configured_provider():
    assert workitems.provider_class(WorkItemsConfig(provider="files")) is FilesWorkItemProvider
    assert workitems.provider_class(_youtrack_config()) is YouTrackWorkItemProvider


def test_the_table_holds_exactly_the_two_providers():
    assert workitems.PROVIDER_CLASSES == {"files": FilesWorkItemProvider, "youtrack": YouTrackWorkItemProvider}


def test_files_from_config_uses_the_project_key_and_commits_state_writes(tmp_path, monkeypatch):
    committed = []
    monkeypatch.setattr(
        workitems_files.gitops, "commit_changes", lambda root, paths, message: committed.append((root, paths, message))
    )

    provider = FilesWorkItemProvider.from_config(tmp_path, WorkItemsConfig(provider="files"), project_key="KEY")
    sprint = provider.create_next_sprint()

    assert sprint.name == "KEY Sprint 1"
    assert committed == [(tmp_path, [".ccpr-state/sprints.yml"], "chore(ccpr): sprint KEY Sprint 1 create")]


def test_youtrack_from_config_builds_the_provider_from_the_youtrack_block(tmp_path):
    provider = YouTrackWorkItemProvider.from_config(tmp_path, _youtrack_config())

    assert isinstance(provider, YouTrackWorkItemProvider)


def test_youtrack_from_config_without_a_youtrack_block_is_a_validation_error(tmp_path):
    with pytest.raises(workitems.WorkItemValidationError, match="work_items.youtrack: required when provider"):
        YouTrackWorkItemProvider.from_config(tmp_path, WorkItemsConfig(provider="youtrack", youtrack=None))
