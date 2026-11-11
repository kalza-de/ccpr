"""Tests for the work-item provider interface (`ccpr.engine.workitems`)
and its `files` implementation: create/read/update/list items and
milestones under `.ccpr-state/workitems/` and `.ccpr-state/
milestones.yml`, and "validate on every read" -- these files may be
edited by hand, so a schema error or a dangling reference must fail
loudly rather than silently produce a wrong result.
"""

import os
import sys

import pytest
import yaml

from ccpr.engine import filelock, workitems
from ccpr.engine.workitems import files as workitems_files
from ccpr.engine.workitems.files import FilesWorkItemProvider, _allocate_item_id
from ccpr.schema.config import WorkItemsConfig, YouTrackConfig

_ROOT_BYPASSES_PERMISSION_BITS = hasattr(os, "geteuid") and os.geteuid() == 0
skip_unless_permission_bits_apply = pytest.mark.skipif(
    sys.platform == "win32" or _ROOT_BYPASSES_PERMISSION_BITS,
    reason="POSIX directory permission bits, meaningless on Windows or as root",
)


@pytest.fixture
def project(tmp_path):
    return tmp_path


@pytest.fixture
def provider(project):
    return FilesWorkItemProvider(project)


# -- factory ------------------------------------------------------------


def test_get_provider_returns_a_files_provider_for_files_config(project):
    provider = workitems.get_provider(project, WorkItemsConfig(provider="files"))

    assert isinstance(provider, FilesWorkItemProvider)


def test_get_provider_returns_a_youtrack_provider_for_youtrack_config(project):
    config = WorkItemsConfig(
        provider="youtrack",
        youtrack=YouTrackConfig(
            instance="tracker-1",
            project="0-0",
            type_map={"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"},
            state_map={"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"},
            priority_map={"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"},
        ),
    )

    provider = workitems.get_provider(project, config)

    assert isinstance(provider, workitems.YouTrackWorkItemProvider)


def test_get_provider_rejects_a_youtrack_config_with_no_youtrack_block(project):
    # WorkItemsConfig.validate() already requires a youtrack block when
    # the provider is "youtrack" -- get_provider() never validates the
    # config itself, only branches on .provider, so this only matters
    # for a hand-built config like this test's (not a validated one a
    # real caller would ever pass through).
    config = WorkItemsConfig(provider="youtrack", youtrack=None)

    with pytest.raises(workitems.WorkItemValidationError, match="youtrack"):
        workitems.get_provider(project, config)


# -- create_item ----------------------------------------------------------


def test_create_item_allocates_a_wi_prefixed_id(provider):
    item = provider.create_item(title="Add login form", type="story", priority="medium")

    assert item.fields.id.startswith("wi-")
    assert item.fields.title == "Add login form"
    assert item.fields.state == "open"


def test_create_item_writes_a_file_readable_via_get_item(provider):
    created = provider.create_item(title="Fix crash", type="bug", priority="high", body="Steps to reproduce.\n")

    fetched = provider.get_item(created.fields.id)

    assert fetched.fields == created.fields
    assert fetched.body == "Steps to reproduce.\n"


def test_create_item_rejects_an_unknown_type(provider):
    with pytest.raises(workitems.WorkItemValidationError):
        provider.create_item(title="X", type="feature", priority="medium")


def test_create_item_rejects_an_epic_with_a_parent(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")

    with pytest.raises(workitems.WorkItemValidationError):
        provider.create_item(title="Bad", type="epic", priority="medium", parent=epic.fields.id)


def test_create_item_with_a_parent_that_does_not_exist_is_rejected(provider):
    with pytest.raises(workitems.WorkItemValidationError, match="wi-000000"):
        provider.create_item(title="Story", type="story", priority="medium", parent="wi-000000")


def test_create_item_with_a_parent_that_is_not_an_epic_is_rejected(provider):
    task = provider.create_item(title="Task", type="task", priority="low")

    with pytest.raises(workitems.WorkItemValidationError, match="not an epic"):
        provider.create_item(title="Story", type="story", priority="medium", parent=task.fields.id)


def test_create_item_with_a_valid_epic_parent_succeeds(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")

    story = provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id)

    assert story.fields.parent == epic.fields.id


def test_create_item_with_an_unknown_milestone_is_rejected(provider):
    with pytest.raises(workitems.WorkItemValidationError, match="Sprint 99"):
        provider.create_item(title="X", type="task", priority="low", milestone="Sprint 99")


def test_create_item_with_an_existing_milestone_succeeds(provider):
    provider.create_milestone("Sprint 24")

    item = provider.create_item(title="X", type="task", priority="low", milestone="Sprint 24")

    assert item.fields.milestone == "Sprint 24"


def test_create_item_two_items_get_distinct_ids(provider):
    a = provider.create_item(title="A", type="task", priority="low")
    b = provider.create_item(title="B", type="task", priority="low")

    assert a.fields.id != b.fields.id


def test_create_item_never_leaves_a_half_written_file_at_the_target_path(project, provider):
    # A regression guard for the id-reservation race: allocating an id
    # must never itself touch disk (no placeholder file at the real
    # `<id>.md` path, however briefly) -- only the one atomic write of
    # the fully-rendered item is allowed to create that file.
    created = provider.create_item(title="A", type="task", priority="low")

    workitems_dir = project / ".ccpr-state" / "workitems"
    assert [p.name for p in workitems_dir.glob("*.md")] == [f"{created.fields.id}.md"]


def test_allocate_item_id_does_not_touch_disk():
    item_id = _allocate_item_id(existing_ids=set())

    assert item_id.startswith("wi-")


def test_allocate_item_id_avoids_a_given_existing_id(monkeypatch):
    calls = iter(["wi-aaaaaa", "wi-bbbbbb"])
    monkeypatch.setattr(workitems_files.secrets, "token_hex", lambda _n: next(calls).removeprefix("wi-"))

    item_id = _allocate_item_id(existing_ids={"wi-aaaaaa"})

    assert item_id == "wi-bbbbbb"


# -- get_item -------------------------------------------------------------


def test_get_item_raises_for_an_unknown_id(provider):
    with pytest.raises(workitems.WorkItemNotFoundError):
        provider.get_item("wi-missing")


def test_get_item_raises_loudly_on_a_hand_broken_file(project, provider):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\nassignee: olli\n---\nBody.\n",
        encoding="utf-8",
    )

    with pytest.raises(workitems.WorkItemValidationError, match="assignee"):
        provider.get_item("wi-a1b2c3")


def test_get_item_raises_loudly_when_id_does_not_match_filename(project, provider):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-wrongid\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nBody.\n",
        encoding="utf-8",
    )

    with pytest.raises(workitems.WorkItemValidationError, match="wi-a1b2c3"):
        provider.get_item("wi-a1b2c3")


# -- symlink refusal (pentest M1) --------------------------------------


def test_get_item_raises_loudly_on_a_symlinked_item_file(project, provider):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    real = directory / "real.md"
    real.write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nBody.\n",
        encoding="utf-8",
    )
    (directory / "wi-a1b2c3.md").symlink_to(real)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.get_item("wi-a1b2c3")


def test_get_item_raises_loudly_on_a_symlinked_workitems_directory(project, provider):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (real_dir / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nBody.\n",
        encoding="utf-8",
    )
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "workitems").symlink_to(real_dir)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.get_item("wi-a1b2c3")


def test_list_milestones_raises_loudly_on_a_symlinked_milestones_file(project, provider):
    (project / ".ccpr-state").mkdir()
    real = project / ".ccpr-state" / "real-milestones.yml"
    real.write_text("milestones:\n  - name: Sprint 24\n", encoding="utf-8")
    (project / ".ccpr-state" / "milestones.yml").symlink_to(real)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.list_milestones()


# -- symlinked .ccpr-state itself, write paths (IC-61) ----------------------


def test_create_item_raises_loudly_on_a_preexisting_symlinked_dot_ccpr_state(project, provider):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state").symlink_to(real_dir)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.create_item(title="X", type="task", priority="low")

    # Nothing was created inside the symlink target -- the write was
    # refused before ever descending into it.
    assert list(real_dir.iterdir()) == []


def test_create_milestone_raises_loudly_on_a_preexisting_symlinked_dot_ccpr_state(project, provider):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state").symlink_to(real_dir)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.create_milestone("Sprint 24")

    assert list(real_dir.iterdir()) == []


def test_create_item_raises_loudly_on_a_preexisting_symlinked_workitems_dir(project, provider):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "workitems").symlink_to(real_dir)

    with pytest.raises(workitems.WorkItemValidationError, match="symlink"):
        provider.create_item(title="X", type="task", priority="low")

    assert list(real_dir.iterdir()) == []


def test_create_item_still_bootstraps_a_brand_new_project(project, provider):
    # No .ccpr-state at all yet -- create_item() must still create it
    # (via the safe create-then-verify path), not treat "doesn't exist"
    # as unsafe.
    assert not (project / ".ccpr-state").exists()

    item = provider.create_item(title="X", type="task", priority="low")

    assert item.fields.id.startswith("wi-")
    assert (project / ".ccpr-state" / "workitems" / f"{item.fields.id}.md").is_file()
    assert not (project / ".ccpr-state").is_symlink()


# -- list_items -------------------------------------------------------------


def test_list_items_returns_every_item(provider):
    provider.create_item(title="A", type="task", priority="low")
    provider.create_item(title="B", type="task", priority="low")

    items = provider.list_items()

    assert {item.fields.title for item in items} == {"A", "B"}


def test_list_items_filters_by_epic(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="medium")
    story = provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id)
    provider.create_item(title="Other story", type="story", priority="medium", parent=other_epic.fields.id)

    items = provider.list_items(epic=epic.fields.id)

    assert [item.fields.id for item in items] == [story.fields.id]


def test_list_items_filters_by_milestone(provider):
    provider.create_milestone("Sprint 24")
    in_sprint = provider.create_item(title="In sprint", type="task", priority="low", milestone="Sprint 24")
    provider.create_item(title="Not in sprint", type="task", priority="low")

    items = provider.list_items(milestone="Sprint 24")

    assert [item.fields.id for item in items] == [in_sprint.fields.id]


def test_list_items_filters_by_state(provider):
    open_item = provider.create_item(title="Open", type="task", priority="low")
    done_item = provider.create_item(title="Done", type="task", priority="low")
    provider.set_state(done_item.fields.id, "done")

    items = provider.list_items(state="open")

    assert [item.fields.id for item in items] == [open_item.fields.id]


def test_list_items_on_an_empty_store_is_empty(provider):
    assert provider.list_items() == []


# -- update_item / set_state ------------------------------------------------


def test_update_item_changes_only_given_fields(provider):
    created = provider.create_item(title="A", type="task", priority="low")

    updated = provider.update_item(created.fields.id, title="A (renamed)")

    assert updated.fields.title == "A (renamed)"
    assert updated.fields.type == "task"
    assert updated.fields.priority == "low"


def test_update_item_can_update_the_body(provider):
    created = provider.create_item(title="A", type="task", priority="low", body="old body\n")

    updated = provider.update_item(created.fields.id, body="new body\n")

    assert updated.body == "new body\n"
    assert provider.get_item(created.fields.id).body == "new body\n"


def test_update_item_leaves_body_unchanged_when_not_given(provider):
    created = provider.create_item(title="A", type="task", priority="low", body="kept\n")

    updated = provider.update_item(created.fields.id, title="A2")

    assert updated.body == "kept\n"


def test_update_item_raises_for_an_unknown_id(provider):
    with pytest.raises(workitems.WorkItemNotFoundError):
        provider.update_item("wi-missing", title="X")


def test_update_item_rejects_an_unknown_field(provider):
    created = provider.create_item(title="A", type="task", priority="low")

    with pytest.raises(workitems.WorkItemValidationError, match="assignee"):
        provider.update_item(created.fields.id, assignee="olli")


def test_update_item_rejects_an_invalid_resulting_state(provider):
    created = provider.create_item(title="A", type="task", priority="low")

    with pytest.raises(workitems.WorkItemValidationError):
        provider.update_item(created.fields.id, state="cancelled")


def test_update_item_can_clear_an_optional_field_with_explicit_none(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")
    story = provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id)

    updated = provider.update_item(story.fields.id, parent=None)

    assert updated.fields.parent is None


def test_update_item_rejects_retyping_an_epic_away_while_a_story_still_parents_to_it(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")
    story = provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id)

    with pytest.raises(workitems.WorkItemValidationError, match=story.fields.id):
        provider.update_item(epic.fields.id, type="task")


def test_update_item_allows_retyping_an_epic_with_no_dependents(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")

    updated = provider.update_item(epic.fields.id, type="task")

    assert updated.fields.type == "task"


def test_update_item_allows_retyping_an_epic_after_its_last_dependent_is_reparented(provider):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")
    story = provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id)
    provider.update_item(story.fields.id, parent=None)

    updated = provider.update_item(epic.fields.id, type="task")

    assert updated.fields.type == "task"


def test_set_state_updates_only_state(provider):
    created = provider.create_item(title="A", type="task", priority="low")

    updated = provider.set_state(created.fields.id, "in-progress")

    assert updated.fields.state == "in-progress"
    assert updated.fields.title == "A"


# -- milestones ---------------------------------------------------------


def test_create_milestone_and_list_milestones(provider):
    provider.create_milestone("Sprint 24", target="2026-09-30", description="Value-mapper completion")

    milestones = provider.list_milestones()

    assert [m.name for m in milestones] == ["Sprint 24"]
    assert milestones[0].target == "2026-09-30"


def test_create_milestone_rejects_a_duplicate_name(provider):
    provider.create_milestone("Sprint 24")

    with pytest.raises(workitems.WorkItemValidationError, match="Sprint 24"):
        provider.create_milestone("Sprint 24")


def test_create_milestone_rejects_a_malformed_target(provider):
    with pytest.raises(workitems.WorkItemValidationError):
        provider.create_milestone("Sprint 24", target="30.09.2026")


def test_a_milestones_file_without_the_released_key_loads_as_not_released(project, provider):
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "milestones.yml").write_text("milestones:\n  - name: Sprint 24\n", encoding="utf-8")

    assert [m.released for m in provider.list_milestones()] == [False]


def test_release_milestone_stores_released_true_and_returns_the_milestone(project, provider):
    provider.create_milestone("Sprint 24", target="2026-09-30")

    milestone = provider.release_milestone("Sprint 24")

    assert milestone.released is True
    assert milestone.target == "2026-09-30"
    assert [m.released for m in provider.list_milestones()] == [True]
    assert "released: true" in (project / ".ccpr-state" / "milestones.yml").read_text(encoding="utf-8")


def test_release_milestone_leaves_the_other_milestones_unreleased(provider):
    provider.create_milestone("v1")
    provider.create_milestone("v2")

    provider.release_milestone("v2")

    assert {m.name: m.released for m in provider.list_milestones()} == {"v1": False, "v2": True}


def _written_milestones(project):
    data = yaml.safe_load((project / ".ccpr-state" / "milestones.yml").read_text(encoding="utf-8"))
    return {m["name"]: m for m in data["milestones"]}


def test_a_created_milestone_is_written_without_the_released_key(project, provider):
    provider.create_milestone("v1")

    assert "released" not in _written_milestones(project)["v1"]


def test_releasing_one_milestone_writes_released_true_only_for_that_one(project, provider):
    provider.create_milestone("v1")
    provider.create_milestone("v2")

    provider.release_milestone("v2")

    written = _written_milestones(project)
    assert "released" not in written["v1"]
    assert written["v2"]["released"] is True


def test_an_unreleased_milestone_file_has_only_the_keys_an_older_ccpr_allows(project, provider):
    provider.create_milestone("v1", target="2026-09-30", description="First")
    provider.create_milestone("v2")

    written = _written_milestones(project)

    assert written["v1"] == {"name": "v1", "target": "2026-09-30", "description": "First"}
    assert written["v2"] == {"name": "v2"}


def test_release_milestone_rejects_an_unknown_name_and_writes_nothing(project, provider):
    provider.create_milestone("v1")
    path = project / ".ccpr-state" / "milestones.yml"
    before = path.read_text(encoding="utf-8")

    with pytest.raises(workitems.WorkItemValidationError, match="unknown milestone 'v9'"):
        provider.release_milestone("v9")

    assert path.read_text(encoding="utf-8") == before


def test_release_milestone_rejects_an_already_released_one_and_writes_nothing(project, provider):
    provider.create_milestone("v1")
    provider.release_milestone("v1")
    path = project / ".ccpr-state" / "milestones.yml"
    before = path.read_text(encoding="utf-8")

    with pytest.raises(workitems.WorkItemValidationError, match="milestone 'v1' is already released"):
        provider.release_milestone("v1")

    assert path.read_text(encoding="utf-8") == before


def test_list_milestones_on_an_empty_store_is_empty(provider):
    assert provider.list_milestones() == []


# -- health_check -----------------------------------------------------------


def test_health_check_ok_on_an_empty_store(provider):
    status = provider.health_check()

    assert status.ok
    assert "0 item" in status.detail


def test_health_check_reports_not_ok_on_a_broken_store(project, provider):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text("not even frontmatter\n", encoding="utf-8")

    status = provider.health_check()

    assert not status.ok
    assert status.detail  # names the problem, never raises


@skip_unless_permission_bits_apply
def test_health_check_reports_not_ok_on_a_permission_error_instead_of_raising(project, provider):
    # health_check()'s own contract (ccpr.engine.workitems.provider.
    # WorkItemProvider.health_check): "never raises for a routine
    # connectivity or validation problem" -- an unreadable store is
    # exactly that, not a programming error.
    state_dir = project / ".ccpr-state"
    (state_dir / "workitems").mkdir(parents=True)
    state_dir.chmod(0o000)
    try:
        status = provider.health_check()
    finally:
        state_dir.chmod(0o700)

    assert not status.ok
    assert status.detail


# -- read-path OSError translation (IC-17 fix pass) -------------------------


@skip_unless_permission_bits_apply
def test_list_items_wraps_a_permission_error_as_a_work_item_error(project, provider):
    # A raw PermissionError escaping from the directory-chain check
    # (ccpr.paths.verify_dir_chain(), reached via ccpr.schema.check.
    # load_work_items()) must never surface as an uncaught traceback --
    # every provider method funnels through _load_universe(), so this
    # is fixed there, once, mirroring _locked()'s existing OSError ->
    # WorkItemError translation on the write side.
    state_dir = project / ".ccpr-state"
    (state_dir / "workitems").mkdir(parents=True)
    state_dir.chmod(0o000)
    try:
        with pytest.raises(workitems.WorkItemError):
            provider.list_items()
    finally:
        state_dir.chmod(0o700)


@skip_unless_permission_bits_apply
def test_get_item_wraps_a_permission_error_as_a_work_item_error(project, provider):
    state_dir = project / ".ccpr-state"
    (state_dir / "workitems").mkdir(parents=True)
    state_dir.chmod(0o000)
    try:
        with pytest.raises(workitems.WorkItemError):
            provider.get_item("wi-a1b2c3")
    finally:
        state_dir.chmod(0o700)


# -- store-wide write lock -------------------------------------------------


def test_a_write_op_raises_a_clean_work_item_error_when_the_lock_is_held(project, provider, monkeypatch):
    # A short timeout so this test doesn't itself take DEFAULT_TIMEOUT
    # seconds to fail -- exclusive_lock() looks DEFAULT_TIMEOUT up at
    # call time (not as a bound default), so this monkeypatch is seen
    # by the provider's own (un-parameterised) exclusive_lock() call.
    monkeypatch.setattr(filelock, "DEFAULT_TIMEOUT", 0.2)

    with filelock.exclusive_lock(workitems_files._lock_path(project)):
        with pytest.raises(workitems.WorkItemError) as exc_info:
            provider.create_milestone("Sprint 24")

    assert not isinstance(exc_info.value, filelock.LockTimeoutError)


def test_create_milestone_raises_a_clean_work_item_error_on_a_dangling_lock_symlink(project, provider):
    lock_path = workitems_files._lock_path(project)
    lock_path.parent.mkdir(parents=True)
    lock_path.symlink_to(project / "does-not-exist")

    with pytest.raises(workitems.WorkItemError) as exc_info:
        provider.create_milestone("Sprint 24")

    assert not isinstance(exc_info.value, OSError)
    assert not (project / "does-not-exist").exists()


def test_create_milestone_raises_a_clean_work_item_error_when_the_lock_path_is_a_directory(project, provider):
    lock_path = workitems_files._lock_path(project)
    lock_path.mkdir(parents=True)

    with pytest.raises(workitems.WorkItemError) as exc_info:
        provider.create_milestone("Sprint 24")

    assert not isinstance(exc_info.value, OSError)


def test_a_write_op_does_not_mislabel_an_oserror_from_its_own_body_as_a_lock_problem(project, provider, monkeypatch):
    def _boom(*args, **kwargs):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(workitems_files.atomic, "write_atomic", _boom)

    with pytest.raises(OSError, match="disk full"):
        provider.create_milestone("Sprint 24")


# -- sprints ----------------------------------------------------------------


def test_list_sprints_on_an_empty_store_is_empty(provider):
    assert provider.list_sprints() == []


def test_create_sprint_and_list_sprints_round_trip_through_the_sprints_file(project, provider):
    created = provider.create_sprint("APP Sprint 1")
    provider.create_sprint("APP Sprint 2")

    assert created.name == "APP Sprint 1"
    assert [s.name for s in provider.list_sprints()] == ["APP Sprint 1", "APP Sprint 2"]
    assert (project / ".ccpr-state" / "sprints.yml").is_file()


def test_create_sprint_rejects_a_duplicate_name(provider):
    provider.create_sprint("APP Sprint 1")

    with pytest.raises(workitems.WorkItemValidationError, match="already exists"):
        provider.create_sprint("APP Sprint 1")


def test_create_sprint_rejects_an_empty_name(provider):
    with pytest.raises(workitems.WorkItemValidationError):
        provider.create_sprint("  ")


def test_an_item_can_be_created_with_a_known_sprint(provider):
    provider.create_sprint("APP Sprint 1")

    item = provider.create_item(title="X", type="task", priority="low", sprint="APP Sprint 1")

    assert item.fields.sprint == "APP Sprint 1"
    assert provider.get_item(item.fields.id).fields.sprint == "APP Sprint 1"


def test_create_item_with_an_unknown_sprint_is_rejected(provider):
    with pytest.raises(workitems.WorkItemValidationError, match="unknown sprint"):
        provider.create_item(title="X", type="task", priority="low", sprint="APP Sprint 9")


def test_update_item_sets_and_clears_the_sprint(provider):
    provider.create_sprint("APP Sprint 1")
    item = provider.create_item(title="X", type="task", priority="low")

    assigned = provider.update_item(item.fields.id, sprint="APP Sprint 1")
    cleared = provider.update_item(item.fields.id, sprint=None)

    assert assigned.fields.sprint == "APP Sprint 1"
    assert cleared.fields.sprint is None
    assert provider.get_item(item.fields.id).fields.sprint is None


def test_update_item_with_an_unknown_sprint_is_rejected_and_changes_nothing(provider):
    item = provider.create_item(title="X", type="task", priority="low")

    with pytest.raises(workitems.WorkItemValidationError, match="unknown sprint"):
        provider.update_item(item.fields.id, sprint="APP Sprint 9")

    assert provider.get_item(item.fields.id).fields.sprint is None


def test_update_item_without_a_sprint_argument_leaves_the_sprint_alone(provider):
    provider.create_sprint("APP Sprint 1")
    item = provider.create_item(title="X", type="task", priority="low", sprint="APP Sprint 1")

    updated = provider.update_item(item.fields.id, title="Renamed")

    assert updated.fields.sprint == "APP Sprint 1"


def test_list_items_filters_by_sprint(provider):
    provider.create_sprint("APP Sprint 1")
    provider.create_sprint("APP Sprint 2")
    in_one = provider.create_item(title="One", type="task", priority="low", sprint="APP Sprint 1")
    provider.create_item(title="Two", type="task", priority="low", sprint="APP Sprint 2")
    provider.create_item(title="None", type="task", priority="low")

    items = provider.list_items(sprint="APP Sprint 1")

    assert [i.fields.id for i in items] == [in_one.fields.id]


def test_sprint_key_defaults_to_the_project_folder_name(project):
    assert FilesWorkItemProvider(project).sprint_key() == project.name


def test_sprint_key_prefers_the_configured_project_key(project):
    assert FilesWorkItemProvider(project, project_key="APP").sprint_key() == "APP"


def test_get_provider_hands_the_project_key_to_a_files_provider(project):
    provider = workitems.get_provider(project, WorkItemsConfig(provider="files"), project_key="APP")

    assert provider.sprint_key() == "APP"


# -- assignee: the files provider has none -----------------------------------


def test_files_provider_items_never_have_an_assignee(provider):
    item = provider.create_item(title="t", type="task", priority="medium")

    assert provider.get_item(item.fields.id).assignee is None


def test_files_provider_set_assignee_is_a_no_op(provider, project):
    item = provider.create_item(title="t", type="task", priority="medium")
    path = project / ".ccpr-state" / "workitems" / f"{item.fields.id}.md"
    before = path.read_text(encoding="utf-8")

    provider.set_assignee(item.fields.id, "jdoe")

    assert path.read_text(encoding="utf-8") == before
    assert provider.get_item(item.fields.id).assignee is None


def test_files_provider_has_no_acting_login_and_no_hint(provider):
    assert provider.acting_login() is None
    assert provider.missing_login_hint() is None


# -- commit callback (IC-122) ---------------------------------------------


def test_the_commit_callback_gets_the_relative_path_and_message_of_each_write(project):
    calls = []
    provider = FilesWorkItemProvider(project, commit=lambda path, message: calls.append((path, message)))

    item = provider.create_item(title="t", type="task", priority="medium")
    provider.update_item(item.fields.id, title="u")
    provider.create_milestone("m1")
    provider.release_milestone("m1")
    sprint = provider.create_next_sprint()

    assert calls == [
        (f".ccpr-state/workitems/{item.fields.id}.md", f"chore(ccpr): item {item.fields.id} add"),
        (f".ccpr-state/workitems/{item.fields.id}.md", f"chore(ccpr): item {item.fields.id} set"),
        (".ccpr-state/milestones.yml", "chore(ccpr): milestone m1 add"),
        (".ccpr-state/milestones.yml", "chore(ccpr): milestone m1 release"),
        (".ccpr-state/sprints.yml", f"chore(ccpr): sprint {sprint.name} create"),
    ]


def test_a_failing_commit_callback_removes_a_new_file_and_restores_a_changed_one(project):
    provider = FilesWorkItemProvider(project)
    item = provider.create_item(title="t", type="task", priority="medium")
    item_file = project / ".ccpr-state" / "workitems" / f"{item.fields.id}.md"
    before = item_file.read_text()

    def _fail(path, message):
        raise RuntimeError("commit failed")

    failing = FilesWorkItemProvider(project, commit=_fail)

    with pytest.raises(RuntimeError):
        failing.update_item(item.fields.id, title="changed")
    with pytest.raises(RuntimeError):
        failing.create_milestone("m1")
    with pytest.raises(RuntimeError):
        failing.create_item(title="new", type="task", priority="medium")

    assert item_file.read_text() == before
    assert not (project / ".ccpr-state" / "milestones.yml").exists()
    assert [i.fields.id for i in provider.list_items()] == [item.fields.id]


def test_a_resolved_item_is_stored_and_listed_by_state(provider):
    item = provider.create_item(title="Built", type="task", priority="low")

    provider.set_state(item.fields.id, "resolved")

    assert provider.get_item(item.fields.id).fields.state == "resolved"
    assert [i.fields.id for i in provider.list_items(state="resolved")] == [item.fields.id]


# -- depends_on -----------------------------------------------------------


def test_create_item_stores_dependencies_and_reads_them_back(provider):
    first = provider.create_item(title="First", type="task", priority="low")

    second = provider.create_item(title="Second", type="task", priority="low", depends_on=[first.fields.id])

    assert second.fields.depends_on == [first.fields.id]
    assert provider.get_item(second.fields.id).fields.depends_on == [first.fields.id]


def test_an_item_without_dependencies_has_no_depends_on_key_in_its_file(project, provider):
    item = provider.create_item(title="Alone", type="task", priority="low")

    text = (project / ".ccpr-state" / "workitems" / f"{item.fields.id}.md").read_text(encoding="utf-8")

    assert "depends_on" not in text
    assert provider.get_item(item.fields.id).fields.depends_on == []


def test_create_item_refuses_a_dependency_on_an_unknown_item(provider):
    with pytest.raises(workitems.WorkItemValidationError, match="unknown work item 'wi-000000'") as excinfo:
        provider.create_item(title="X", type="task", priority="low", depends_on=["wi-000000"])

    assert "other projects are not supported" in str(excinfo.value)


def test_a_real_item_with_the_old_placeholder_id_can_be_depended_on(project, provider):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-000000.md").write_text(
        "---\nid: wi-000000\ntitle: T\ntype: task\nstate: open\npriority: low\n---\n", encoding="utf-8"
    )

    item = provider.create_item(title="X", type="task", priority="low", depends_on=["wi-000000"])

    assert item.fields.depends_on == ["wi-000000"]


def test_update_item_replaces_and_clears_dependencies(provider):
    first = provider.create_item(title="First", type="task", priority="low")
    second = provider.create_item(title="Second", type="task", priority="low")
    third = provider.create_item(title="Third", type="task", priority="low")

    provider.update_item(third.fields.id, depends_on=[first.fields.id, second.fields.id])
    replaced = provider.update_item(third.fields.id, depends_on=[second.fields.id])
    cleared = provider.update_item(third.fields.id, depends_on=None)

    assert replaced.fields.depends_on == [second.fields.id]
    assert cleared.fields.depends_on == []


def test_update_item_keeps_dependencies_when_the_field_is_not_given(provider):
    first = provider.create_item(title="First", type="task", priority="low")
    second = provider.create_item(title="Second", type="task", priority="low", depends_on=[first.fields.id])

    updated = provider.update_item(second.fields.id, title="Renamed")

    assert updated.fields.depends_on == [first.fields.id]


def test_update_item_refuses_a_self_dependency(provider):
    item = provider.create_item(title="X", type="task", priority="low")

    with pytest.raises(workitems.WorkItemValidationError, match="itself"):
        provider.update_item(item.fields.id, depends_on=[item.fields.id])


def test_update_item_refuses_a_dependency_cycle_and_leaves_the_file_alone(provider):
    first = provider.create_item(title="First", type="task", priority="low")
    second = provider.create_item(title="Second", type="task", priority="low", depends_on=[first.fields.id])

    with pytest.raises(workitems.WorkItemValidationError, match="cycle"):
        provider.update_item(first.fields.id, depends_on=[second.fields.id])

    assert provider.get_item(first.fields.id).fields.depends_on == []


def test_update_item_allows_a_dependency_across_epics(provider):
    epic_a = provider.create_item(title="A", type="epic", priority="low")
    epic_b = provider.create_item(title="B", type="epic", priority="low")
    story_a = provider.create_item(title="SA", type="story", priority="low", parent=epic_a.fields.id)
    story_b = provider.create_item(title="SB", type="story", priority="low", parent=epic_b.fields.id)

    updated = provider.update_item(story_b.fields.id, depends_on=[story_a.fields.id])

    assert updated.fields.depends_on == [story_a.fields.id]


def test_a_ready_item_is_stored_and_listed_by_state(provider):
    item = provider.create_item(title="Defined", type="task", priority="low", state="ready")

    assert provider.get_item(item.fields.id).fields.state == "ready"
    assert [i.fields.id for i in provider.list_items(state="ready")] == [item.fields.id]


# -- ready needs every question answered ----------------------------------------

_ASKED = "Text.\n\n## Open Questions\n\n- 2026-10-04: Which table?\n"
_ANSWERED = "Text.\n\n## Answered Questions\n\n- 2026-10-04: Which table? -- Answer: orders\n"


def test_an_item_with_an_open_question_cannot_be_set_ready_and_the_message_says_how_to_answer(provider):
    item = provider.create_item(title="T", type="task", priority="low", body=_ASKED)

    with pytest.raises(workitems.WorkItemValidationError, match="1 open question") as excinfo:
        provider.set_state(item.fields.id, "ready")

    assert "Answered Questions" in str(excinfo.value) and "--body-file" in str(excinfo.value)
    assert provider.get_item(item.fields.id).fields.state == "open"


def test_create_with_state_ready_and_an_open_question_is_refused(provider):
    with pytest.raises(workitems.WorkItemValidationError, match="open question"):
        provider.create_item(title="T", type="task", priority="low", state="ready", body=_ASKED)


def test_an_answered_question_does_not_block_ready_and_the_answer_can_come_with_the_state_change(provider):
    item = provider.create_item(title="T", type="task", priority="low", body=_ASKED)

    updated = provider.update_item(item.fields.id, body=_ANSWERED, state="ready")

    assert updated.fields.state == "ready"
    assert (
        provider.create_item(title="U", type="task", priority="low", state="ready", body=_ANSWERED).fields.state
        == "ready"
    )


def test_other_states_are_not_blocked_by_open_questions(provider):
    item = provider.create_item(title="T", type="task", priority="low", body=_ASKED)

    assert provider.set_state(item.fields.id, "in-progress").fields.state == "in-progress"
