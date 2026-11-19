"""The provider table (`provider_class`) and the class-level methods every
provider class answers without being constructed (`from_config` and the
setup/self-test/discard hooks that callers reach through the class).
"""

import pytest

from ccpr import credentials
from ccpr.engine import workitems
from ccpr.engine.workitems import files as workitems_files
from ccpr.engine.workitems import youtrack as youtrack_module
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.provider import CredentialsFiling, CredentialsStatus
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


# -- credentials_status / insecure_http_warning ---------------------------------


@pytest.fixture
def credentials_dir(monkeypatch, tmp_path_factory):
    directory = tmp_path_factory.mktemp("ccpr-config") / "dir"
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(directory))
    return directory


def test_files_has_no_credentials_status_and_no_insecure_http_warning(tmp_path):
    config = WorkItemsConfig(provider="files")

    assert FilesWorkItemProvider.credentials_status(tmp_path, config) is None
    assert FilesWorkItemProvider.insecure_http_warning(tmp_path, config) is None


def test_youtrack_without_a_youtrack_block_has_no_credentials_status_and_no_warning(tmp_path, credentials_dir):
    config = WorkItemsConfig(provider="youtrack", youtrack=None)

    assert YouTrackWorkItemProvider.credentials_status(tmp_path, config) is None
    assert YouTrackWorkItemProvider.insecure_http_warning(tmp_path, config) is None


def test_youtrack_credentials_status_is_missing_without_an_entry(tmp_path, credentials_dir):
    status = YouTrackWorkItemProvider.credentials_status(tmp_path, _youtrack_config())

    assert status == CredentialsStatus(kind="missing", detail=None, label="instance 'tracker-1'", tracker="youtrack")


def test_youtrack_credentials_status_is_found_and_names_the_source_never_the_token(tmp_path, credentials_dir):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="SOME_TOKEN_VAR", base_url="https://yt.invalid")
    )

    status = YouTrackWorkItemProvider.credentials_status(tmp_path, _youtrack_config())

    assert (status.kind, status.detail) == ("found", "$SOME_TOKEN_VAR")


def test_youtrack_credentials_status_is_an_error_for_a_broken_credentials_file(tmp_path, credentials_dir):
    credentials_dir.mkdir()
    (credentials_dir / "credentials.yml").write_text("{ not: [valid", encoding="utf-8")

    status = YouTrackWorkItemProvider.credentials_status(tmp_path, _youtrack_config())

    assert status.kind == "error"
    assert status.detail


def test_youtrack_insecure_http_warning_needs_the_opt_in(tmp_path, credentials_dir):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="X", base_url="http://10.0.0.5:8080")
    )

    assert YouTrackWorkItemProvider.insecure_http_warning(tmp_path, _youtrack_config()) is None


def test_youtrack_insecure_http_warning_names_the_instance_with_the_opt_in(tmp_path, credentials_dir):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", base_url="http://10.0.0.5:8080", allow_insecure_http=True),
    )

    line = YouTrackWorkItemProvider.insecure_http_warning(tmp_path, _youtrack_config())

    assert "instance 'tracker-1'" in line


def test_youtrack_insecure_http_warning_judges_a_given_entry_against_the_file_it_is_for(tmp_path, credentials_dir):
    entry = credentials.CredentialEntry(token_env="X", base_url="http://10.0.0.5:8080", allow_insecure_http=True)
    target = tmp_path / "wanted-credentials.yml"

    line = YouTrackWorkItemProvider.insecure_http_warning(tmp_path, _youtrack_config(), entry=entry, target=target)

    assert str(target) in line


def test_youtrack_insecure_http_warning_never_raises_for_a_broken_credentials_file(tmp_path, credentials_dir):
    credentials_dir.mkdir()
    (credentials_dir / "credentials.yml").write_text("{ not: [valid", encoding="utf-8")

    assert YouTrackWorkItemProvider.insecure_http_warning(tmp_path, _youtrack_config()) is None


# -- propose_mappings --------------------------------------------------------


def test_files_has_no_tracker_to_read_mappings_from(tmp_path):
    with pytest.raises(workitems.WorkItemValidationError, match="no tracker to read mappings from"):
        FilesWorkItemProvider.propose_mappings(tmp_path, WorkItemsConfig(provider="files"))


def test_youtrack_propose_mappings_reads_the_configured_tracker(tmp_path, monkeypatch):
    calls = []

    def fake_propose(project_root, config):
        calls.append((project_root, config))
        return {"type_map": {}}

    monkeypatch.setattr(youtrack_module, "propose_mappings", fake_propose)
    work_items = _youtrack_config()

    proposal = YouTrackWorkItemProvider.propose_mappings(tmp_path, work_items)

    assert proposal == {"type_map": {}}
    assert calls == [(tmp_path, work_items.youtrack)]


# -- credentials filing (config write) ----------------------------------------


def _entry(**kwargs):
    return credentials.CredentialEntry(**{"token_env": "YT_TOKEN", "base_url": "https://yt.invalid", **kwargs})


def test_only_youtrack_takes_credentials():
    assert FilesWorkItemProvider.takes_credentials is False
    assert YouTrackWorkItemProvider.takes_credentials is True


def test_files_has_no_credentials_to_check_and_refuses_to_file_any(tmp_path, credentials_dir):
    credentials_dir.mkdir()
    (credentials_dir / "credentials.yml").write_text("{ not: [valid", encoding="utf-8")

    FilesWorkItemProvider.check_credentials_writable(tmp_path)

    with pytest.raises(workitems.WorkItemValidationError, match="takes no credentials"):
        FilesWorkItemProvider.file_credentials(tmp_path, WorkItemsConfig(provider="files"), _entry(), dry_run=False)


def test_youtrack_check_credentials_writable_passes_without_a_credentials_file(tmp_path, credentials_dir):
    YouTrackWorkItemProvider.check_credentials_writable(tmp_path)


def test_youtrack_check_credentials_writable_refuses_a_broken_credentials_file_with_its_error(
    tmp_path, credentials_dir
):
    credentials_dir.mkdir()
    (credentials_dir / "credentials.yml").write_text("{ not: [valid", encoding="utf-8")
    _, expected = credentials.load_credentials_file(project_root=tmp_path)

    with pytest.raises(workitems.WorkItemValidationError) as raised:
        YouTrackWorkItemProvider.check_credentials_writable(tmp_path)

    assert str(raised.value) == expected


def test_youtrack_file_credentials_writes_the_entry_and_reports_the_binding(tmp_path, credentials_dir):
    filing = YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(login="me"), dry_run=False)

    assert filing == CredentialsFiling(
        path=credentials.credentials_path(),
        source="$YT_TOKEN",
        instance="tracker-1",
        base_url="https://yt.invalid",
        login="me",
        previous_base_url=None,
        written=True,
    )
    assert credentials.filed_instance_base_url("tracker-1", project_root=tmp_path) == "https://yt.invalid"


def test_youtrack_file_credentials_dry_run_reports_the_binding_and_writes_nothing(tmp_path, credentials_dir):
    filing = YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(), dry_run=True)

    assert filing.written is False
    assert filing.path == credentials.credentials_path()
    assert not credentials.credentials_path().exists()


def test_youtrack_file_credentials_keeps_the_login_already_filed_when_the_answer_has_none(tmp_path, credentials_dir):
    credentials.upsert_credential("tracker-1", _entry(login="filed-login"))

    filing = YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(), dry_run=True)

    assert filing.login == "filed-login"


def test_youtrack_file_credentials_names_the_host_an_instance_is_rebound_from(tmp_path, credentials_dir):
    credentials.upsert_credential("tracker-1", _entry(base_url="https://old.example.com"))

    filing = YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(), dry_run=True)

    assert filing.previous_base_url == "https://old.example.com"


def test_youtrack_file_credentials_names_no_previous_host_for_the_same_host(tmp_path, credentials_dir):
    credentials.upsert_credential("tracker-1", _entry())

    filing = YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(), dry_run=False)

    assert filing.previous_base_url is None


def test_youtrack_file_credentials_turns_a_credentials_error_into_a_work_item_error(tmp_path, credentials_dir):
    credentials_dir.mkdir()
    (credentials_dir / "credentials.yml").write_text("{ not: [valid", encoding="utf-8")

    with pytest.raises(workitems.WorkItemError):
        YouTrackWorkItemProvider.file_credentials(tmp_path, _youtrack_config(), _entry(), dry_run=False)


# -- self_test_checks ----------------------------------------------------------


def test_files_self_test_check_warns_while_the_workitems_dir_is_not_created_yet(tmp_path):
    checks = FilesWorkItemProvider.self_test_checks(tmp_path, WorkItemsConfig(provider="files"))

    [(check_id, status, detail)] = checks
    assert (check_id, status) == ("workitems-files", "warn")
    assert "not created yet" in detail


def test_files_self_test_check_is_ok_when_the_workitems_dir_exists(tmp_path):
    (tmp_path / ".ccpr-state" / "workitems").mkdir(parents=True)

    checks = FilesWorkItemProvider.self_test_checks(tmp_path, WorkItemsConfig(provider="files"))

    assert [(check_id, status) for check_id, status, _ in checks] == [("workitems-files", "ok")]


def test_files_self_test_check_fails_for_a_symlinked_state_dir(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / ".ccpr-state").symlink_to(elsewhere)

    checks = FilesWorkItemProvider.self_test_checks(project, WorkItemsConfig(provider="files"))

    assert [(check_id, status) for check_id, status, _ in checks] == [("workitems-files", "fail")]


def test_youtrack_self_test_checks_fail_on_the_token_when_no_entry_is_filed(tmp_path, credentials_dir):
    checks = YouTrackWorkItemProvider.self_test_checks(tmp_path, _youtrack_config())

    assert [(check_id, status) for check_id, status, _ in checks] == [("workitems-youtrack-token", "fail")]


def test_youtrack_self_test_checks_name_the_target_before_the_request_and_fail_when_unreachable(
    tmp_path, credentials_dir, monkeypatch
):
    monkeypatch.setenv("YT_SELF_TEST_TOKEN", "secret-value")
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="YT_SELF_TEST_TOKEN", base_url="http://127.0.0.1:1"),
    )

    checks = YouTrackWorkItemProvider.self_test_checks(tmp_path, _youtrack_config())

    assert [(check_id, status) for check_id, status, _ in checks] == [
        ("workitems-youtrack-checking", "info"),
        ("workitems-youtrack-token", "ok"),
        ("workitems-youtrack-reachable", "fail"),
    ]
    assert "instance 'tracker-1' (http://127.0.0.1:1) with $YT_SELF_TEST_TOKEN" in checks[0][2]
    assert all("secret-value" not in detail for _, _, detail in checks)


# -- sprint_discard_notes ------------------------------------------------------


def test_the_provider_classes_know_their_configured_names():
    assert (FilesWorkItemProvider.name, YouTrackWorkItemProvider.name) == ("files", "youtrack")


def test_files_discard_notes_for_a_sprint_on_the_main_checkout_say_the_items_went_with_the_branch():
    notes = FilesWorkItemProvider.sprint_discard_notes("main", "sprint/APP-Sprint-1", worktree=False)

    assert notes == [
        "with the files provider these items live on sprint/APP-Sprint-1 and went with it; "
        "'main' shows their state from before the sprint",
        "the sprint's entry in .ccpr-state/sprints.yml stays on 'main' "
        "(sprint start committed it there before the branch existed)",
    ]


def test_files_discard_notes_for_a_sprint_in_its_worktree_say_the_items_keep_their_state():
    notes = FilesWorkItemProvider.sprint_discard_notes("main", "sprint/APP-Sprint-1", worktree=True)

    assert notes == [
        "with the files provider these items are committed on 'main' and keep their state; "
        "reopen what should be built again"
    ]


@pytest.mark.parametrize("worktree", [False, True])
def test_youtrack_discard_notes_say_the_items_stay_done_in_the_tracker(worktree):
    notes = YouTrackWorkItemProvider.sprint_discard_notes("main", "sprint/APP-Sprint-1", worktree=worktree)

    assert notes == [
        "with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you"
    ]
