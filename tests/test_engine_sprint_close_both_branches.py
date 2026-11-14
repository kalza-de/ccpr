"""`decide <id> abort` and `runs abandon` on the sprint branch close the run on both
branches: on `sprint/<n>` as always, then on the base branch, which is checked out.
"""

import os
import re
import subprocess
from datetime import date
from types import SimpleNamespace

import pytest

from ccpr.engine import flow, gate, gitops, runs
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.errors import EngineError
from ccpr.schema.run import Decision

from _legacy_sprint import start_legacy_sprint
from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo, make_resolution, make_work_item
from _cli_engine_test_helpers import DEFAULT_CONFIG, ccpr_argv, launch_kwargs
from test_engine_flow import _ignore_state_locks

SPRINT_BRANCH = "sprint/APP-Sprint-1"
CONFIG = SimpleNamespace(work_items=FILES_WORK_ITEMS_CONFIG)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    (root / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    commit_all(root, "initial project state")
    return root


def _ccpr(project, *args):
    """A command an error message names, run for real; it must succeed."""
    result = subprocess.run(ccpr_argv(*args), capture_output=True, text=True, **launch_kwargs(project))
    assert result.returncode == 0, result.stderr


def _ccpr_item_set_open(project, item):
    _ccpr(project, "item", "set", item, "--state", "open")


def _ccpr_runs_abandon(project, run_id):
    _ccpr(project, "runs", "abandon", run_id, "--reason", "finishing by hand")


@pytest.fixture
def ccpr_root(tmp_path):
    root = tmp_path / "ccpr"
    init_repo(root)
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


class RecordingProvider:
    """The real provider, with every `set_state` call recorded."""

    def __init__(self, real):
        self._real = real
        self.set_states = []

    def set_state(self, item_id, state):
        self.set_states.append((item_id, state))
        return self._real.set_state(item_id, state)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def tracker(monkeypatch):
    """Every provider the engine resolves while closing, recorded."""
    providers = []
    real = runs._work_items_provider

    def resolve(*args, **kwargs):
        provider = RecordingProvider(real(*args, **kwargs))
        providers.append(provider)
        return provider

    monkeypatch.setattr(runs, "_work_items_provider", resolve)
    return providers


class NonCommittingProvider:
    """A tracker that only records each `set_state` call and the branch the checkout is on at that moment."""

    def __init__(self, project, state="in-progress", fail=None):
        self._project = project
        self._state = state
        self._fail = fail
        self.calls = []
        self.body_writes = []

    def get_item(self, item_id):
        return SimpleNamespace(fields=SimpleNamespace(state=self._state), body="")

    def update_item(self, item_id, **fields):
        self.body_writes.append((item_id, fields["body"], gitops.current_branch(self._project)))

    def set_state(self, item_id, state):
        self.calls.append((item_id, state, gitops.current_branch(self._project)))
        if self._fail is not None:
            raise self._fail


@pytest.fixture
def non_committing_tracker(monkeypatch, project):
    """Every provider the engine resolves from now on is one `NonCommittingProvider`; install it after the setup."""

    def install(**kwargs):
        provider = NonCommittingProvider(project, **kwargs)
        monkeypatch.setattr(runs, "_work_items_provider", lambda *args, **kw: provider)
        return provider

    return install


def _sprint_run(project, *, start_sprint=True):
    """A run with a work item, a started sprint (checkout on its branch) and an open gate decision."""
    _ignore_state_locks(project)
    item = make_work_item(project, state="open")
    commit_all(project, "work item")
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        work_item_mode="optional",
    )
    state = runs.start(
        resolution, "software-project", project, work_item=item, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    if start_sprint:
        start_legacy_sprint(
            resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP"
        )
    gate_decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    run_state = runs.load_run(project, state.run)
    runs.update(project, state.run, "test", decisions=[*run_state.decisions, gate_decision])
    return resolution, state.run, item


def _abort(resolution, project, run_id):
    return gate.decide(resolution, project, run_id, "decision-gate", "abort", config=CONFIG)


def _abandon(resolution, project, run_id):
    return runs.abandon(project, run_id, "changed my mind", work_items_config=FILES_WORK_ITEMS_CONFIG)


def _run_file_on(project, branch, run_id):
    text = git(project, "show", f"{branch}:.ccpr-state/runs/{run_id}.md")
    return text


def _run_file_commit_message(project, branch, run_id):
    return git(project, "log", "-1", "--format=%B", branch, "--", f".ccpr-state/runs/{run_id}.md")


def _assert_closed_on_both_branches(project, run_id, item, base, providers, base_tip_before, result):
    """With the files provider: the run close, the item state and the item note are the base branch's three new commits."""
    assert gitops.current_branch(project) == base
    assert gitops.branch_exists(project, SPRINT_BRANCH)
    for branch in (base, SPRINT_BRANCH):
        shown = _run_file_on(project, branch, run_id)
        assert "status: closed" in shown
    assert runs.load_run(project, run_id).status == "closed"
    assert git(project, "rev-list", "--count", f"{base_tip_before}..{base}").strip() == "3"
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"
    base_message = _run_file_commit_message(project, base, run_id)
    sprint_message = _run_file_commit_message(project, SPRINT_BRANCH, run_id)
    assert f"result: {result}" in base_message and f"result: {result}" in sprint_message
    assert base_message.splitlines()[0] == sprint_message.splitlines()[0]
    mirrored = [call for provider in providers for call in provider.set_states]
    assert mirrored == [(item, "open")]


def _closes_on_both_branches_and_mirrors_once_on_the_base(project, non_committing_tracker, close, result):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    provider = non_committing_tracker()
    base_tip_before = git(project, "rev-parse", base).strip()

    close(resolution, project, run_id)

    assert provider.calls == [(item, "open", base)]
    assert [(i, branch) for i, _body, branch in provider.body_writes] == [(item, base)]
    assert provider.body_writes[0][1] == f"- {date.today().isoformat()}: Run {run_id} ended: {result}.\n"
    assert gitops.current_branch(project) == base
    assert gitops.branch_exists(project, SPRINT_BRANCH)
    for branch in (base, SPRINT_BRANCH):
        assert "status: closed" in _run_file_on(project, branch, run_id)
    assert git(project, "rev-list", "--count", f"{base_tip_before}..{base}").strip() == "1"
    assert f"result: {result}" in _run_file_commit_message(project, base, run_id)
    return run_id


def test_abort_on_the_sprint_branch_closes_the_run_on_both_branches(project, ccpr_root, non_committing_tracker):
    run_id = _closes_on_both_branches_and_mirrors_once_on_the_base(project, non_committing_tracker, _abort, "aborted")

    assert "decision: decision-gate -> abort" in _run_file_commit_message(project, SPRINT_BRANCH, run_id)


def test_abandon_on_the_sprint_branch_closes_the_run_on_both_branches(project, ccpr_root, non_committing_tracker):
    run_id = _closes_on_both_branches_and_mirrors_once_on_the_base(
        project, non_committing_tracker, _abandon, "abandoned"
    )

    assert "reason: changed my mind" in _run_file_commit_message(project, SPRINT_BRANCH, run_id)


CLOSERS = pytest.mark.parametrize(
    ("close", "result"), [(_abort, "aborted"), (_abandon, "abandoned")], ids=["abort", "abandon"]
)


@CLOSERS
def test_with_the_files_provider_the_item_is_open_on_the_base_after_abort_and_abandon(
    project, ccpr_root, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    base_tip_before = git(project, "rev-parse", base).strip()
    sprint_tip_before = git(project, "rev-parse", SPRINT_BRANCH).strip()
    run_file = f".ccpr-state/runs/{run_id}.md"

    close(resolution, project, run_id)

    assert gitops.current_branch(project) == base
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"
    assert git(project, "rev-list", "--count", f"{base_tip_before}..{base}").strip() == "3"
    assert git(project, "diff", "--name-only", f"{base}~1..{base}").split() == [f".ccpr-state/workitems/{item}.md"]
    assert git(project, "diff", "--name-only", f"{base}~2..{base}~1").split() == [f".ccpr-state/workitems/{item}.md"]
    assert git(project, "diff", "--name-only", f"{base}~3..{base}~2").split() == [run_file]
    assert f"Run {run_id} ended: {result}." in FilesWorkItemProvider(project).get_item(item).body
    assert git(project, "rev-list", "--count", f"{sprint_tip_before}..{SPRINT_BRANCH}").strip() == "1"
    assert git(project, "diff", "--name-only", f"{sprint_tip_before}..{SPRINT_BRANCH}").split() == [run_file]


def _refuses_writes_nothing_and_its_way_out_works(project, tracker, break_it, key_text, way_out, close, result):
    base = gitops.current_branch(project)
    key_text = key_text.format(base=base)
    resolution, run_id, item = _sprint_run(project)
    tracker.clear()
    broken = break_it(project, base)
    refs, status = git(project, "for-each-ref"), git(project, "status", "--porcelain")

    with pytest.raises(EngineError) as caught:
        close(resolution, project, run_id)

    message = str(caught.value)
    assert key_text in message
    assert git(project, "for-each-ref") == refs
    assert git(project, "status", "--porcelain") == status
    assert gitops.current_branch(project) == SPRINT_BRANCH
    assert runs.load_run(project, run_id).status == "open"
    assert all(provider.set_states == [] for provider in tracker)
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "in-progress"

    base_tip_before = way_out(project, base, message, broken)
    tracker.clear()
    close(resolution, project, run_id)

    _assert_closed_on_both_branches(project, run_id, item, base, tracker, base_tip_before, result)


def _dirty_checkout(project, base):
    (project / "README.md").write_text("edited\n")


def _commit_everything(project, base, message, broken):
    commit_all(project, "commit as the message says")
    return git(project, "rev-parse", base).strip()


def _untracked_agent_memory(project, base):
    memory = project / ".claude" / "agent-memory" / "qa" / "new.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("new\n")


def _merge_in_progress(project, base):
    (project / "CLASH.md").write_text("sprint side\n")
    commit_all(project, "clash on the sprint branch")
    git(project, "checkout", "-q", "-b", "other", base)
    (project / "CLASH.md").write_text("other side\n")
    commit_all(project, "clash on another branch")
    git(project, "checkout", "-q", SPRINT_BRANCH)
    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)


def _abort_the_merge(project, base, message, broken):
    assert "git merge --abort" in message
    git(project, "merge", "--abort")
    return git(project, "rev-parse", base).strip()


def _base_branch_deleted(project, base):
    base_tip = git(project, "rev-parse", base).strip()
    git(project, "branch", "-D", base)
    return base_tip


def _recreate_the_base_as_the_message_says(project, base, message, base_tip_before_deletion):
    sha = _recreate_hint_sha(message, base)
    assert sha == base_tip_before_deletion
    git(project, "branch", base, sha)
    return sha


@CLOSERS
def test_a_dirty_checkout_refuses_writes_nothing_and_its_way_out_works(project, ccpr_root, tracker, close, result):
    _refuses_writes_nothing_and_its_way_out_works(
        project,
        tracker,
        _dirty_checkout,
        "the checkout has uncommitted changes -- commit or stash them first; closing the run checks out '{base}'",
        _commit_everything,
        close,
        result,
    )


@CLOSERS
def test_uncommitted_agent_memory_refuses_writes_nothing_and_its_way_out_works(
    project, ccpr_root, tracker, close, result
):
    _refuses_writes_nothing_and_its_way_out_works(
        project,
        tracker,
        _untracked_agent_memory,
        "the agent memory has uncommitted changes (.claude/agent-memory/qa/new.md) -- commit or stash them first; "
        "checking out '{base}' would fail over them; closing the run checks out '{base}'",
        _commit_everything,
        close,
        result,
    )


@CLOSERS
def test_a_git_operation_in_progress_refuses_writes_nothing_and_its_way_out_works(
    project, ccpr_root, tracker, close, result
):
    _refuses_writes_nothing_and_its_way_out_works(
        project, tracker, _merge_in_progress, "a merge is in progress", _abort_the_merge, close, result
    )


@CLOSERS
def test_a_missing_base_branch_refuses_writes_nothing_and_its_way_out_works(project, ccpr_root, tracker, close, result):
    _refuses_writes_nothing_and_its_way_out_works(
        project,
        tracker,
        _base_branch_deleted,
        "the base branch '{base}' of sprint 'APP Sprint 1' no longer exists -- recreate it where the sprint started (git branch {base} ",
        _recreate_the_base_as_the_message_says,
        close,
        result,
    )


def _squash_the_sprint_branch(project, base_tip, run_id):
    git(project, "reset", "--soft", base_tip)
    git(project, "commit", "-q", "-m", f"chore(ccpr): {run_id} update")


def _switch_back_and_forth(project, base):
    """Writes the reflog subject of the sprint start again, with the sprint tip as its sha."""
    git(project, "checkout", "-q", base)
    git(project, "checkout", "-q", SPRINT_BRANCH)


def _refused_for_the_missing_base(project, break_lookup):
    """A run on the sprint branch whose base branch was deleted after `break_lookup`;
    returns what the refusal says, with everything needed to finish the close.
    """
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    base_tip_before = git(project, "rev-parse", base).strip()
    break_lookup(project, base, base_tip_before, run_id)
    git(project, "branch", "-D", base)
    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        _abandon(resolution, project, run_id)
    return SimpleNamespace(
        message=str(caught.value), base=base, base_tip=base_tip_before, resolution=resolution, run_id=run_id, item=item
    )


def _closes_on_both_branches_after_the_way_out(project, tracker, refused):
    tracker.clear()
    _abandon(refused.resolution, project, refused.run_id)
    _assert_closed_on_both_branches(
        project, refused.run_id, refused.item, refused.base, tracker, refused.base_tip, "abandoned"
    )
    assert git(project, "rev-parse", f"{refused.base}~3").strip() == refused.base_tip


def _squash_and_switch_back_and_forth(project, base, base_tip, run_id):
    _squash_the_sprint_branch(project, base_tip, run_id)
    _switch_back_and_forth(project, base)


def test_a_missing_base_branch_without_the_start_commit_is_recreated_from_the_reflog_line_the_message_gives(
    project, ccpr_root, tracker
):
    refused = _refused_for_the_missing_base(project, _squash_and_switch_back_and_forth)

    sha = _recreate_hint_sha(refused.message, refused.base)
    assert "no longer exists -- recreate it where the sprint started (git branch " in refused.message
    assert "parent of" not in refused.message
    assert sha != git(project, "rev-parse", SPRINT_BRANCH).strip()
    git(project, "branch", refused.base, sha)

    _closes_on_both_branches_after_the_way_out(project, tracker, refused)


def test_a_missing_base_branch_takes_the_reflog_line_when_the_log_lookup_fails(
    project, ccpr_root, tracker, monkeypatch
):
    real_run = gitops.run

    def fail_the_log(repo_root, args, **kwargs):
        if args[:1] == ["log"]:
            raise EngineError("git log failed: simulated")
        return real_run(repo_root, args, **kwargs)

    refused = _refused_for_the_missing_base(project, lambda *_args: monkeypatch.setattr(gitops, "run", fail_the_log))
    monkeypatch.setattr(gitops, "run", real_run)

    git(project, "branch", refused.base, _recreate_hint_sha(refused.message, refused.base))

    _closes_on_both_branches_after_the_way_out(project, tracker, refused)


def _no_reflog_hint(base):
    return (
        f"no longer exists -- recreate it from the reflog of the sprint branch: run `git reflog show {SPRINT_BRANCH}`, "
        f"find the line 'branch: Created from HEAD', then `git branch {base} <sha of that line>`, "
        "then run this again; if that line is gone, see the handbook, ending-a-run 3.2.3"
    )


def _sha_of_the_creation_line(project):
    lines = [
        line
        for line in git(project, "reflog", "show", SPRINT_BRANCH).splitlines()
        if "branch: Created from HEAD" in line
    ]
    assert len(lines) == 1
    return lines[0].split()[0]


def test_a_missing_base_branch_names_the_reflog_line_to_search_for_when_the_reflog_read_fails(
    project, ccpr_root, tracker, monkeypatch
):
    real_run = gitops.run

    def fail_the_reflog(repo_root, args, **kwargs):
        if args[:1] == ["reflog"]:
            raise gitops.GitError("git reflog failed: simulated")
        return real_run(repo_root, args, **kwargs)

    def break_it(project, base, base_tip, run_id):
        _squash_and_switch_back_and_forth(project, base, base_tip, run_id)
        monkeypatch.setattr(gitops, "run", fail_the_reflog)

    refused = _refused_for_the_missing_base(project, break_it)
    monkeypatch.setattr(gitops, "run", real_run)

    assert _no_reflog_hint(refused.base) in refused.message
    assert "(git branch " not in refused.message
    assert "parent of" not in refused.message
    git(project, "branch", refused.base, _sha_of_the_creation_line(project))

    _closes_on_both_branches_after_the_way_out(project, tracker, refused)


def test_a_missing_base_branch_names_the_reflog_line_to_search_for_when_the_reflog_has_no_such_entry(
    project, ccpr_root
):
    def expire_the_reflog(project, base, base_tip, run_id):
        _squash_the_sprint_branch(project, base_tip, run_id)
        git(project, "reflog", "expire", "--expire=now", "--all")

    refused = _refused_for_the_missing_base(project, expire_the_reflog)

    assert _no_reflog_hint(refused.base) in refused.message
    assert "(git branch " not in refused.message
    assert "parent of" not in refused.message


def test_a_missing_base_branch_does_not_name_the_sprint_tip_when_only_the_creation_entry_expired(project, ccpr_root):
    def expire_the_creation_entry(project, base, base_tip, run_id):
        _squash_and_switch_back_and_forth(project, base, base_tip, run_id)
        git(project, "reflog", "expire", "--expire=now", f"refs/heads/{SPRINT_BRANCH}")
        assert f"checkout: moving from {base} to {SPRINT_BRANCH}" in git(project, "reflog", "show", "HEAD")

    refused = _refused_for_the_missing_base(project, expire_the_creation_entry)

    assert _no_reflog_hint(refused.base) in refused.message
    assert "(git branch " not in refused.message


def test_a_missing_base_branch_does_not_name_a_sha_from_a_sprint_branch_recreated_by_hand(project, ccpr_root):
    def recreate_the_sprint_branch_by_hand(project, base, base_tip, run_id):
        _squash_the_sprint_branch(project, base_tip, run_id)
        tip = git(project, "rev-parse", SPRINT_BRANCH).strip()
        git(project, "checkout", "-q", base)
        git(project, "branch", "-D", SPRINT_BRANCH)
        git(project, "branch", SPRINT_BRANCH, tip)
        git(project, "checkout", "-q", SPRINT_BRANCH)
        assert f"branch: Created from {tip}" in git(project, "reflog", "show", "--format=%gs", SPRINT_BRANCH)

    refused = _refused_for_the_missing_base(project, recreate_the_sprint_branch_by_hand)

    tip = git(project, "rev-parse", SPRINT_BRANCH).strip()
    assert _no_reflog_hint(refused.base) in refused.message
    assert f"git branch {refused.base} {tip}" not in refused.message
    assert "(git branch " not in refused.message


def _recreate_hint_sha(message, base):
    hint = re.search(r"\(git branch (\S+) ([0-9a-f]{40})\), then run this again$", message)
    assert hint is not None and hint.group(1) == base
    return hint.group(2)


def _the_checkout_fails(monkeypatch):
    real_run = gitops.run

    def run(repo_root, args, **kwargs):
        if args[:1] == ["checkout"]:
            raise gitops.GitError("git checkout failed: simulated")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", run)
    return "checking out {base!r} failed: git checkout failed: simulated", SPRINT_BRANCH


def _the_close_on_the_base_fails(monkeypatch):
    real_close = runs.close
    calls = []

    def close(*args, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            raise runs.RunFileError("simulated")
        return real_close(*args, **kwargs)

    monkeypatch.setattr(runs, "close", close)
    return "closing the run on {base!r} failed: simulated", "{base}"


@pytest.mark.parametrize(
    "break_it", [_the_checkout_fails, _the_close_on_the_base_fails], ids=["checkout-fails", "base-close-fails"]
)
@CLOSERS
def test_failure_after_the_sprint_close_names_the_way_out_and_it_works(
    project, ccpr_root, tracker, monkeypatch, break_it, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    base_tip_before = git(project, "rev-parse", base).strip()
    tracker.clear()
    what_failed, checked_out = break_it(monkeypatch)

    with pytest.raises(flow.SprintCloseIncompleteError) as caught:
        close(resolution, project, run_id)

    message = str(caught.value)
    assert f"run {run_id} is closed on {SPRINT_BRANCH}, but {what_failed.format(base=base)}" in message
    assert f"checked out now: {checked_out.format(base=base)!r}" in message
    assert f"work item {item} is not reset yet" in message
    assert f"Finish by hand: `git checkout {base}` (if not already there), then " in message
    assert f"`ccpr runs abandon {run_id} --reason <why>` on {base!r}, which also resets the work item" in message
    assert message.endswith("Nothing was undone.")
    assert "nothing more is needed" not in message
    assert gitops.current_branch(project) == checked_out.format(base=base)
    assert "status: closed" in _run_file_on(project, SPRINT_BRANCH, run_id)
    assert all(provider.set_states == [] for provider in tracker)
    monkeypatch.undo()

    git(project, "checkout", "-q", base)
    _ccpr_runs_abandon(project, run_id)

    assert "status: closed" in _run_file_on(project, base, run_id)
    run_file = f".ccpr-state/runs/{run_id}.md"
    assert git(project, "rev-list", "--count", f"{base_tip_before}..{base}", "--", run_file).strip() == "1"
    assert gitops.current_branch(project) == base
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"


def test_failure_after_the_sprint_close_with_the_base_copy_closed_names_item_set_and_that_way_out_works(
    project, ccpr_root, tracker, monkeypatch
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    git(project, "checkout", "-q", base)
    runs.update(project, run_id, "closed-by-hand", status="closed")
    git(project, "checkout", "-q", SPRINT_BRANCH)
    what_failed, _checked_out = _the_checkout_fails(monkeypatch)

    with pytest.raises(flow.SprintCloseIncompleteError) as caught:
        _abandon(resolution, project, run_id)

    message = str(caught.value)
    assert (
        f"if its copy of the run file is already closed, run `ccpr item set {item} --state open` instead "
        "(only if the item is still in-progress)"
    ) in message
    monkeypatch.undo()
    git(project, "checkout", "-q", base)
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "in-progress"

    _ccpr_item_set_open(project, item)

    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"


def _break_the_base_copy(project, base, run_id):
    git(project, "checkout", "-q", base)
    path = project / ".ccpr-state" / "runs" / f"{run_id}.md"
    path.write_text(path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1"))
    commit_all(project, "break the run file")
    git(project, "checkout", "-q", SPRINT_BRANCH)


@CLOSERS
def test_an_unloadable_base_copy_names_abandon_and_item_set_and_that_way_out_works(
    project, ccpr_root, tracker, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    _break_the_base_copy(project, base, run_id)
    tracker.clear()

    with pytest.raises(flow.SprintCloseIncompleteError) as caught:
        close(resolution, project, run_id)

    message = str(caught.value)
    assert f"run {run_id} is closed on {SPRINT_BRANCH}, but closing the run on {base!r} failed: " in message
    assert (
        f"The run file on {base!r} does not load. Finish by hand: `git checkout {base}` (if not already there), "
        f"`ccpr runs abandon {run_id} --reason <why>` on {base!r} (removes the broken copy), "
        f"then `ccpr item set {item} --state open` (only if the item is still in-progress). Nothing was undone."
    ) in message
    assert message.endswith("Nothing was undone.")
    assert "which also resets the work item" not in message
    assert _mirror_lines(_run_file_commit_message(project, SPRINT_BRANCH, run_id)) == ["mirror: open"]
    assert all(provider.set_states == [] for provider in tracker)
    assert gitops.current_branch(project) == base

    git(project, "checkout", "-q", base)
    _ccpr_runs_abandon(project, run_id)
    assert not (project / ".ccpr-state" / "runs" / f"{run_id}.md").exists()
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "in-progress"
    _ccpr_item_set_open(project, item)

    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"
    assert gitops.current_branch(project) == base


def test_an_unloadable_base_copy_of_a_run_without_a_work_item_names_no_item_step(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    runs.update(project, run_id, "unbind", work_item=None)
    _break_the_base_copy(project, base, run_id)

    with pytest.raises(flow.SprintCloseIncompleteError) as caught:
        _abandon(resolution, project, run_id)

    assert (
        f"The run file on {base!r} does not load. Finish by hand: `git checkout {base}` (if not already there), "
        f"then `ccpr runs abandon {run_id} --reason <why>` on {base!r} (removes the broken copy). "
        "Nothing was undone."
    ) in str(caught.value)
    assert "work item" not in str(caught.value)


def test_failure_after_the_sprint_close_of_a_run_without_a_work_item_does_not_mention_one(
    project, ccpr_root, monkeypatch
):
    resolution, run_id, _item = _sprint_run(project)
    runs.update(project, run_id, "unbind", work_item=None)
    _the_checkout_fails(monkeypatch)

    with pytest.raises(flow.SprintCloseIncompleteError) as caught:
        _abandon(resolution, project, run_id)

    message = str(caught.value)
    assert "work item" not in message
    assert "nothing more is needed if its copy of the run file is already closed. Nothing was undone." in message


def test_a_tracker_failure_after_the_base_close_is_raised_last_with_its_way_out(
    project, ccpr_root, non_committing_tracker
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    provider = non_committing_tracker(fail=runs.workitems.WorkItemError("tracker down"))

    with pytest.raises(runs.WorkItemMirrorError) as caught:
        _abandon(resolution, project, run_id)

    assert f"ccpr item set {item} --state open" in str(caught.value)
    assert f"ccpr item note {item} 'Run {run_id} ended: abandoned.'" in str(caught.value)
    assert "tracker down" in str(caught.value)
    assert str(caught.value).endswith(
        f". The run is closed on {SPRINT_BRANCH} and {base!r}, and {base!r} is checked out now."
    )
    assert provider.calls == [(item, "open", base)]
    assert gitops.current_branch(project) == base
    for branch in (base, SPRINT_BRANCH):
        assert "status: closed" in _run_file_on(project, branch, run_id)


def test_a_tracker_failure_off_the_sprint_branch_says_nothing_about_two_branches(
    project, ccpr_root, non_committing_tracker
):
    resolution, run_id, item = _sprint_run(project, start_sprint=False)
    non_committing_tracker(fail=runs.workitems.WorkItemError("tracker down"))

    with pytest.raises(runs.WorkItemMirrorError) as caught:
        _abandon(resolution, project, run_id)

    assert str(caught.value) == (
        f"run '{run_id}' closed, but updating work item '{item}' to 'open' failed: tracker down -- fix the "
        f"tracker, then run `ccpr item set {item} --state open`, then `ccpr item note {item} "
        f"'Run {run_id} ended: abandoned.'` from the main session or a human terminal"
    )


class _FailingProvider:
    def __init__(self, failure):
        self._failure = failure

    def get_item(self, item_id):
        return SimpleNamespace(fields=SimpleNamespace(state="in-progress"))

    def set_state(self, item_id, state):
        raise self._failure


def _mirror_failure_message(failure):
    state = SimpleNamespace(run="run-1", work_item="wi-1")
    with pytest.raises(runs.WorkItemMirrorError) as caught:
        runs.mirror_closed_run(_FailingProvider(failure), state, "open")
    return str(caught.value)


def test_a_failed_item_commit_says_the_commit_failed_and_names_the_item_set_way_out():
    message = _mirror_failure_message(gitops.GitError("git commit failed: hook rejected"))

    assert message == (
        "run 'run-1' closed, but the commit of work item 'wi-1' failed: git commit failed: hook rejected -- "
        "fix that cause, then run `ccpr item set wi-1 --state open` from the main session or a human terminal"
    )


def test_a_tracker_failure_still_says_to_fix_the_tracker():
    message = _mirror_failure_message(runs.workitems.WorkItemError("tracker down"))

    assert message == (
        "run 'run-1' closed, but updating work item 'wi-1' to 'open' failed: tracker down -- fix the "
        "tracker, then run `ccpr item set wi-1 --state open` from the main session or a human terminal"
    )


def _base_copy_already_closed(project, base, run_id):
    runs.update(project, run_id, "closed-by-hand", status="closed")
    return flow.SKIPPED_ALREADY_CLOSED


def _base_copy_missing(project, base, run_id):
    git(project, "rm", "-q", f".ccpr-state/runs/{run_id}.md")
    git(project, "commit", "-q", "-m", "drop the run file")
    return flow.SKIPPED_NO_RUN_FILE


@pytest.mark.parametrize("prepare_base", [_base_copy_already_closed, _base_copy_missing], ids=["closed", "missing"])
@CLOSERS
def test_base_copy_already_closed_or_missing_is_skipped_with_a_note(
    project, ccpr_root, non_committing_tracker, close, result, prepare_base
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    git(project, "checkout", "-q", base)
    reason = prepare_base(project, base, run_id)
    git(project, "checkout", "-q", SPRINT_BRANCH)
    base_tip_before = git(project, "rev-parse", base).strip()
    provider = non_committing_tracker()

    outcome = close(resolution, project, run_id)

    assert provider.calls == [(item, "open", base)]
    assert outcome.sprint_close == flow.SprintClose(branch=SPRINT_BRANCH, base=base, skipped=reason)
    assert gitops.current_branch(project) == base
    assert git(project, "rev-parse", base).strip() == base_tip_before
    assert "status: closed" in _run_file_on(project, SPRINT_BRANCH, run_id)


@pytest.mark.parametrize("start_sprint", [False, True], ids=["no-sprint", "sprint-checkout-elsewhere"])
@CLOSERS
def test_off_the_sprint_branch_abort_and_abandon_are_unchanged(
    project, ccpr_root, tracker, close, result, start_sprint
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project, start_sprint=start_sprint)
    on = "scratch" if start_sprint else base
    if start_sprint:
        git(project, "checkout", "-q", "-b", on)
    (project / "README.md").write_text("an uncommitted edit that does not matter off the sprint branch\n")
    tracker.clear()
    others = [ref for ref in (base, SPRINT_BRANCH) if ref != on and gitops.branch_exists(project, ref)]
    others_before = {ref: git(project, "rev-parse", ref).strip() for ref in others}
    here_before = git(project, "rev-parse", "HEAD").strip()
    run_file = f".ccpr-state/runs/{run_id}.md"

    outcome = close(resolution, project, run_id)

    assert outcome.sprint_close is None
    assert gitops.current_branch(project) == on
    assert git(project, "rev-list", "--count", f"{here_before}..HEAD", "--", run_file).strip() == "1"
    assert f"result: {result}" in _run_file_commit_message(project, "HEAD", run_id)
    assert {ref: git(project, "rev-parse", ref).strip() for ref in others} == others_before
    assert [call for provider in tracker for call in provider.set_states] == [(item, "open")]
    assert (project / "README.md").read_text().startswith("an uncommitted edit")


@pytest.mark.parametrize("forget", [{"sprint_base": None}, {"sprint": None}], ids=["no-base", "no-sprint"])
@CLOSERS
def test_a_sprint_without_a_recorded_base_closes_as_before(project, ccpr_root, tracker, close, result, forget):
    resolution, run_id, item = _sprint_run(project)
    runs.update(project, run_id, "forget part of the sprint", **forget)
    tracker.clear()
    tip_before = git(project, "rev-parse", "HEAD").strip()

    outcome = close(resolution, project, run_id)

    assert outcome.sprint_close is None
    assert gitops.current_branch(project) == SPRINT_BRANCH
    assert git(project, "rev-list", "--count", f"{tip_before}..HEAD").strip() == "3"
    assert f"result: {result}" in _run_file_commit_message(project, "HEAD", run_id)
    assert _mirror_lines(_run_file_commit_message(project, "HEAD", run_id)) == ["mirror: open"]
    assert [call for provider in tracker for call in provider.set_states] == [(item, "open")]


def test_an_unusable_tracker_refuses_the_close_on_the_sprint_branch_before_anything_is_written(
    project, ccpr_root, tracker
):
    resolution, run_id, _item = _sprint_run(project)
    refs, status = git(project, "for-each-ref"), git(project, "status", "--porcelain")

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.abandon(project, run_id, "changed my mind", work_items_config=None)

    assert git(project, "for-each-ref") == refs
    assert git(project, "status", "--porcelain") == status
    assert gitops.current_branch(project) == SPRINT_BRANCH
    assert runs.load_run(project, run_id).status == "open"


def test_a_run_without_a_work_item_is_closed_on_both_branches_without_asking_the_tracker(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    runs.update(project, run_id, "unbind", work_item=None)
    tracker.clear()

    runs.abandon(project, run_id, "no item", work_items_config=None)

    assert gitops.current_branch(project) == base
    assert "status: closed" in _run_file_on(project, base, run_id)
    assert "status: closed" in _run_file_on(project, SPRINT_BRANCH, run_id)
    assert tracker == []


def _mirror_lines(message):
    return [line for line in message.splitlines() if line.startswith("mirror:")]


@CLOSERS
def test_the_base_close_commit_records_mirror_open_and_the_sprint_close_does_not(
    project, ccpr_root, non_committing_tracker, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    non_committing_tracker()

    close(resolution, project, run_id)

    assert _mirror_lines(_run_file_commit_message(project, base, run_id)) == ["mirror: open"]
    assert _mirror_lines(_run_file_commit_message(project, SPRINT_BRANCH, run_id)) == []


@pytest.mark.parametrize("prepare_base", [_base_copy_already_closed, _base_copy_missing], ids=["closed", "missing"])
@CLOSERS
def test_with_the_base_copy_skipped_the_sprint_close_commit_records_mirror_open(
    project, ccpr_root, non_committing_tracker, close, result, prepare_base
):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    git(project, "checkout", "-q", base)
    prepare_base(project, base, run_id)
    git(project, "checkout", "-q", SPRINT_BRANCH)
    base_tip_before = git(project, "rev-parse", base).strip()
    non_committing_tracker()

    close(resolution, project, run_id)

    assert git(project, "rev-parse", base).strip() == base_tip_before
    assert _mirror_lines(_run_file_commit_message(project, SPRINT_BRANCH, run_id)) == ["mirror: open"]


@CLOSERS
def test_a_crash_before_the_reset_leaves_mirror_open_readable_on_the_base(
    project, ccpr_root, monkeypatch, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)

    def crash(*args, **kwargs):
        raise KeyboardInterrupt("simulated crash")

    monkeypatch.setattr(runs, "mirror_closed_run", crash)

    with pytest.raises(KeyboardInterrupt):
        close(resolution, project, run_id)

    assert gitops.current_branch(project) == base
    log = git(project, "log", "-1", "--format=%B", "--", f".ccpr-state/runs/{run_id}.md")
    assert _mirror_lines(log) == ["mirror: open"]
    assert f"work-item: {item}" in log
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "in-progress"


def test_a_git_failure_reading_the_base_copy_is_raised_before_anything_is_written(
    project, ccpr_root, tracker, monkeypatch
):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    base_tip_before = git(project, "rev-parse", base).strip()
    tracker.clear()
    refs, status = git(project, "for-each-ref"), git(project, "status", "--porcelain")
    real_run = gitops.run

    def fail_the_listing(repo_root, args, **kwargs):
        if args[:1] == ["ls-tree"]:
            raise gitops.GitError("git ls-tree failed: simulated")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", fail_the_listing)

    with pytest.raises(gitops.GitError, match="git ls-tree failed: simulated"):
        _abandon(resolution, project, run_id)

    assert git(project, "for-each-ref") == refs
    assert git(project, "status", "--porcelain") == status
    assert gitops.current_branch(project) == SPRINT_BRANCH
    assert runs.load_run(project, run_id).status == "open"
    assert all(provider.set_states == [] for provider in tracker)
    monkeypatch.setattr(gitops, "run", real_run)

    _abandon(resolution, project, run_id)

    _assert_closed_on_both_branches(project, run_id, item, base, tracker, base_tip_before, "abandoned")
    assert _mirror_lines(_run_file_commit_message(project, base, run_id)) == ["mirror: open"]
    assert _mirror_lines(_run_file_commit_message(project, SPRINT_BRANCH, run_id)) == []


@CLOSERS
def test_a_base_copy_that_is_not_text_leaves_exactly_one_close_commit_with_mirror_open(
    project, ccpr_root, non_committing_tracker, close, result
):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    git(project, "checkout", "-q", base)
    (project / ".ccpr-state" / "runs" / f"{run_id}.md").write_bytes(b"\xff\xfe not utf-8\n")
    commit_all(project, "break the run file")
    git(project, "checkout", "-q", SPRINT_BRANCH)
    base_tip_before = git(project, "rev-parse", base).strip()
    non_committing_tracker()

    with pytest.raises(flow.SprintCloseIncompleteError):
        close(resolution, project, run_id)

    assert git(project, "rev-parse", base).strip() == base_tip_before
    assert _mirror_lines(_run_file_commit_message(project, SPRINT_BRANCH, run_id)) == ["mirror: open"]


def test_a_run_without_a_work_item_has_no_mirror_line_on_either_branch(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    for branch in (base, SPRINT_BRANCH):
        git(project, "checkout", "-q", branch)
        runs.update(project, run_id, "unbind", work_item=None)

    runs.abandon(project, run_id, "no item", work_items_config=None)

    for branch in (base, SPRINT_BRANCH):
        assert _mirror_lines(_run_file_commit_message(project, branch, run_id)) == []


def test_abandon_on_the_base_reports_when_the_sprint_branches_cannot_be_read(project, ccpr_root, monkeypatch):
    base = gitops.current_branch(project)
    _, run_id, _ = _sprint_run(project, start_sprint=False)

    def _unreadable(*args, **kwargs):
        raise EngineError("git for-each-ref failed: broken ref store")

    monkeypatch.setattr(runs, "sprint_branches_holding_open_run", _unreadable)

    outcome = runs.abandon(project, run_id, "changed my mind", work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert outcome.closed is True
    assert runs.load_run(project, run_id).status == "closed"
    assert gitops.current_branch(project) == base
    assert outcome.sprint_branches_open == []
    assert outcome.sprint_branches_error == "git for-each-ref failed: broken ref store"


def test_the_sprint_start_commit_lookup_skips_commits_that_only_look_like_the_start(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    base_tip = git(project, "rev-parse", base).strip()
    subject = f"chore(ccpr): {run_id} sprint"
    git(project, "commit", "-q", "--allow-empty", "-m", f"{subject}\n\nsprint: Another Sprint")
    git(project, "commit", "-q", "--allow-empty", "-m", f"mentions it\n\n{subject}\nsprint: APP Sprint 1")
    git(project, "checkout", "-q", "-b", "side")
    future = {**os.environ, "GIT_COMMITTER_DATE": "2099-01-01T00:00:00"}
    subprocess.run(
        ["git", "-C", str(project), "commit", "-q", "--allow-empty", "-m", f"{subject}\n\nsprint: APP Sprint 1"],
        check=True,
        env=future,
    )
    git(project, "checkout", "-q", SPRINT_BRANCH)
    git(project, "merge", "-q", "--no-ff", "side", "-m", "merge the side branch")
    git(project, "branch", "-D", base)

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        _abandon(resolution, project, run_id)

    assert f"(git branch {base} {base_tip}), then run this again" in str(caught.value)
    git(project, "branch", base, base_tip)
    tracker.clear()

    _abandon(resolution, project, run_id)

    assert gitops.current_branch(project) == base
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"


def test_a_close_without_a_mirror_asks_no_tracker_and_resets_no_item(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    _resolution, run_id, item = _sprint_run(project)
    tracker.clear()

    outcome = flow.close_leaving_the_sprint_branch(project, runs.load_run(project, run_id), result="aborted")

    assert outcome == flow.SprintClose(branch=SPRINT_BRANCH, base=base)
    assert tracker == []
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "in-progress"
    for branch in (base, SPRINT_BRANCH):
        assert _mirror_lines(_run_file_commit_message(project, branch, run_id)) == []


def test_close_writes_the_mirror_it_performs_and_not_the_one_it_only_records(project, ccpr_root, tracker):
    _resolution, run_id, _item = _sprint_run(project)

    runs.close(
        project,
        run_id,
        result="aborted",
        mirror="open",
        record_mirror="done",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    assert _mirror_lines(_run_file_commit_message(project, "HEAD", run_id)) == ["mirror: open"]


def test_abandon_on_the_sprint_branch_does_not_name_other_sprint_branches_that_show_the_run_open(
    project, ccpr_root, tracker
):
    resolution, run_id, _item = _sprint_run(project)
    git(project, "branch", "sprint/Other")

    outcome = _abandon(resolution, project, run_id)

    assert outcome.sprint_close is not None
    assert outcome.sprint_branches_open == []
    assert outcome.sprint_branches_error is None


def test_abandon_on_the_base_names_only_sprint_branches_whose_copy_is_still_open(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, _item = _sprint_run(project)
    git(project, "branch", "sprint/Other")
    runs.update(project, run_id, "closed-by-hand", status="closed")
    git(project, "checkout", "-q", base)

    outcome = _abandon(resolution, project, run_id)

    assert outcome.sprint_branches_open == ["sprint/Other"]


def test_the_copy_of_a_run_file_on_a_branch_loads_only_when_it_is_there_and_valid(project, ccpr_root):
    base = gitops.current_branch(project)
    _resolution, run_id, _item = _sprint_run(project)

    on_sprint = runs.load_run_from_branch(project, run_id, SPRINT_BRANCH)
    on_base = runs.load_run_from_branch(project, run_id, base)
    missing = runs.load_run_from_branch(project, "software-project-0000", SPRINT_BRANCH)
    _break_the_base_copy(project, base, run_id)
    unloadable = runs.load_run_from_branch(project, run_id, base)

    assert on_sprint.sprint == "APP Sprint 1" and on_sprint.run == run_id
    assert on_base.sprint is None and on_base.status == "open"
    assert missing is None
    assert unloadable is None
