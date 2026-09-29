"""Tests for sprint naming (`ccpr.engine.workitems.sprints`): the name is
`<KEY> Sprint <N>` with a project-wide counter.
"""

import pytest

from ccpr.engine import workitems
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.sprints import create_next_sprint, next_sprint_name


def test_the_first_sprint_is_number_one():
    assert next_sprint_name("APP", []) == "APP Sprint 1"


def test_the_counter_is_one_above_the_highest_existing_number():
    assert next_sprint_name("APP", ["APP Sprint 1", "APP Sprint 2"]) == "APP Sprint 3"


def test_a_gap_in_the_numbering_does_not_get_refilled():
    assert next_sprint_name("APP", ["APP Sprint 1", "APP Sprint 4"]) == "APP Sprint 5"


def test_names_with_another_prefix_are_ignored():
    existing = ["OTHER Sprint 9", "Sprint 12", "APPX Sprint 7", "app Sprint 8", "APP Sprint 2"]

    assert next_sprint_name("APP", existing) == "APP Sprint 3"


def test_names_that_only_look_like_the_pattern_are_ignored():
    existing = ["APP Sprint 9 extra", "APP Sprint x", "APP Sprint ", "APP Sprint 10b", "APP Sprint 1"]

    assert next_sprint_name("APP", existing) == "APP Sprint 2"


def test_a_key_with_regex_characters_is_matched_literally():
    assert next_sprint_name("A.B", ["AxB Sprint 5", "A.B Sprint 2"]) == "A.B Sprint 3"


def test_create_next_sprint_creates_the_name_in_the_provider(tmp_path):
    provider = FilesWorkItemProvider(tmp_path, project_key="APP")
    provider.create_sprint("APP Sprint 1")

    created = create_next_sprint(provider)

    assert created.name == "APP Sprint 2"
    assert [s.name for s in provider.list_sprints()] == ["APP Sprint 1", "APP Sprint 2"]


def test_create_next_sprint_uses_the_folder_name_without_a_configured_key(tmp_path):
    project = tmp_path / "myproj"
    project.mkdir()

    created = create_next_sprint(FilesWorkItemProvider(project))

    assert created.name == "myproj Sprint 1"


def test_create_next_sprint_is_reexported_from_the_package():
    assert workitems.create_next_sprint is create_next_sprint
