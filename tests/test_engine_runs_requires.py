"""`ccpr.engine.runs.start()` and a recipe's `requires: [inbox-empty]`."""

import pytest
import yaml

from ccpr.engine import inbox, runs

from _engine_test_helpers import commit_all, git, init_repo, make_resolution

FINDING = {
    "timestamp": "2026-09-24T10:00:00+02:00",
    "source": {"agent": "senior-developer"},
    "kind": "bug",
    "severity": "low",
    "location": "src/x.py:1",
    "summary": "A small finding.",
}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _file_incoming(project, name="finding.md", **overrides):
    directory = project / ".ccpr-state" / "inbox" / "incoming"
    directory.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump({**FINDING, **overrides}, sort_keys=False)
    (directory / name).write_text(f"---\n{text}---\nContext.\n", encoding="utf-8")


def _open_entry(project, **overrides):
    _file_incoming(project, **overrides)
    inbox.ingest(project)


def _resolution(requires=("inbox-empty",)):
    resolution = make_resolution("backlog-review", ["p5-implementation"])
    resolution.recipe("backlog-review").recipe.requires = list(requires) if requires else None
    return resolution


def _assert_nothing_written(project, head_before):
    assert not (project / ".ccpr-state" / "runs").exists()
    assert git(project, "rev-parse", "HEAD").strip() == head_before
    assert git(project, "status", "--porcelain").strip() == ""


def _head(project):
    return git(project, "rev-parse", "HEAD").strip()


def test_start_is_refused_with_an_open_entry_and_writes_nothing(project):
    _open_entry(project)
    head = _head(project)

    with pytest.raises(runs.InboxNotEmptyError) as raised:
        runs.start(_resolution(), "backlog-review", project)

    assert "1 open" in str(raised.value)
    assert "0 waiting in incoming/" in str(raised.value)
    _assert_nothing_written(project, head)


def test_start_is_refused_with_only_a_file_waiting_in_incoming_and_writes_nothing(project):
    _file_incoming(project)
    commit_all(project, "a finding waits")
    head = _head(project)

    with pytest.raises(runs.InboxNotEmptyError) as raised:
        runs.start(_resolution(), "backlog-review", project)

    assert "0 open" in str(raised.value)
    assert "1 waiting in incoming/" in str(raised.value)
    _assert_nothing_written(project, head)


def test_start_at_a_phase_is_refused_the_same_way(project):
    _open_entry(project)
    head = _head(project)

    with pytest.raises(runs.InboxNotEmptyError):
        runs.start(
            _resolution(), "backlog-review", project, start_phase="p5-implementation", reason="mid-flow"
        )

    _assert_nothing_written(project, head)


def test_refusal_names_the_way_out(project):
    _open_entry(project)

    with pytest.raises(runs.InboxNotEmptyError) as raised:
        runs.start(_resolution(), "backlog-review", project)

    assert "`ccpr runs start inbox-triage`" in str(raised.value)


def test_start_proceeds_with_an_empty_inbox(project):
    state = runs.start(_resolution(), "backlog-review", project)

    assert state.recipe == "backlog-review"


def test_start_proceeds_when_the_recipe_has_no_requires_despite_an_open_entry(project):
    _open_entry(project)

    state = runs.start(_resolution(requires=None), "backlog-review", project)

    assert state.status == "open"


def test_a_rejected_entry_does_not_block_the_start(project):
    _open_entry(project)
    [entry] = inbox.list_entries(project)
    inbox.set_status(project, entry.fingerprint, "rejected", reason="not a problem")

    assert runs.start(_resolution(), "backlog-review", project).status == "open"
