"""End-to-end: walk the real, shipped `backlog-review` recipe through the real
`python -m ccpr` entry point as a subprocess, on a files-provider project.
"""

import json
import re
import shlex
from pathlib import Path

from ccpr.paths import data_root

from _bugfix_recipe_test_helpers import current_phase, make_real_project, write_sections
from _cli_engine_test_helpers import commit_all, git, init_repo, run_ccpr, run_step_done

RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]
CHECK_STEPS = ["collect", "check", "confirm"]
APPLY_STEPS = ["close-clear", "walk-through", "assign", "report"]

FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _ok(project_root, *args):
    result = run_ccpr(project_root, *args)
    assert result.returncode == 0, (args, result.stderr)
    return result


def _gate(project_root, *judgements, manual=False):
    command = "gate-manual" if manual else "gate"
    flags = [arg for j in judgements for arg in ("--judge", j)]
    return run_ccpr(project_root, command, *flags, "--non-interactive", "--json")


def _criteria(gate_result):
    return {c["id"]: c for c in json.loads(gate_result.stdout)["criteria"]}


def _start(project_root):
    started = _ok(project_root, "runs", "start", "backlog-review", "--json")
    return json.loads(started.stdout)["run"]


def _add_item(project_root, title, *, type="story"):
    result = _ok(project_root, "item", "add", "--type", type, "--title", title, "--priority", "high", "--json")
    return json.loads(result.stdout)["fields"]["id"]


def _open_entries(project_root):
    return json.loads(_ok(project_root, "inbox", "--json").stdout)["counts"]["open"]


def _steps_done(project_root, steps):
    for step in steps:
        assert run_step_done(project_root, step).returncode == 0


def _walk_check(project_root):
    _steps_done(project_root, CHECK_STEPS)
    gate = _gate(project_root)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "backlog-apply"


def _walk_apply(project_root, run_id, *, close=None):
    """The apply steps; with `close`, that item is closed with the command close-clear names, before they are done."""
    write_sections(project_root, f".ccpr-docs/reviews/{run_id}-backlog.md", ["Items"])
    if close:
        _ok(project_root, *_command_in("phases/backlog-apply/close-clear.md", r"item set <id> --state done", id=close))
    _steps_done(project_root, APPLY_STEPS)
    gate = _gate(project_root, "exit[1]=pass", manual=True)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "retro"


def test_backlog_review_start_is_refused_while_the_inbox_is_not_empty_and_the_way_out_starts_inbox_triage(tmp_path):
    project_root = make_real_project(tmp_path)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming" / "finding.md"
    incoming.parent.mkdir(parents=True)
    incoming.write_text(FINDING, encoding="utf-8")
    commit_all(project_root, "a finding waits")
    head = git(project_root, "rev-parse", "HEAD")

    refused = run_ccpr(project_root, "runs", "start", "backlog-review")

    assert refused.returncode == 1
    assert "recipe 'backlog-review' starts only with an empty inbox" in refused.stderr
    assert "0 open and 1 waiting in incoming/" in refused.stderr
    assert git(project_root, "rev-parse", "HEAD") == head
    assert git(project_root, "status", "--porcelain") == ""
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []

    [command] = re.findall(r"`(ccpr runs start [^`]+)`", refused.stderr)
    way_out = run_ccpr(project_root, *command.split()[1:], "--json")

    assert way_out.returncode == 0, way_out.stderr
    assert json.loads(way_out.stdout)["recipe"] == "inbox-triage"


def test_a_finding_filed_and_ingested_during_the_run_blocks_neither_gate_and_stays_open(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming" / "finding.md"
    incoming.parent.mkdir(parents=True)
    incoming.write_text(FINDING, encoding="utf-8")
    commit_all(project_root, "a finding is filed during the check")
    _ok(project_root, "inbox", "ingest")
    assert _open_entries(project_root) == 1
    _steps_done(project_root, CHECK_STEPS)

    check_gate = _gate(project_root)

    assert check_gate.returncode == 0, check_gate.stdout
    assert current_phase(project_root) == "backlog-apply"

    _walk_apply(project_root, run_id)

    assert current_phase(project_root) == "retro"
    assert _open_entries(project_root) == 1


HANDBOOK_PAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "recipes" / "backlog-review.md"


def _text(relative):
    path = relative if isinstance(relative, Path) else data_root() / relative
    return " ".join(path.read_text(encoding="utf-8").split())


def _command_in(relative, pattern, **placeholders):
    """The one `ccpr ...` command in backticks that matches `pattern`, with each `<name>` filled in."""
    [command] = set(re.findall(rf"`(ccpr {pattern})`", _text(relative)))
    for name, value in placeholders.items():
        command = command.replace(f"<{name}>", value)
    return command.split()[1:]


def _git_command_in(relative, pattern, **placeholders):
    """The one `git ...` command in backticks that matches `pattern`, as an argument list without `git`."""
    [command] = set(re.findall(rf"`(git {pattern})`", _text(relative)))
    for name, value in placeholders.items():
        command = command.replace(f"<{name}>", value)
    return shlex.split(command)[1:]


def _way_out_commands(run_id, relative="phases/backlog-apply/close-clear.md"):
    text = _text(relative)
    [abandon] = re.findall(r"`(ccpr runs abandon [^`]+)`", text)
    [restart] = re.findall(r"`(ccpr runs start backlog-review)`", text)
    return (
        abandon.replace("<run>", run_id).replace("<why>", "verdicts-lost").split()[1:],
        restart.split()[1:],
    )


def test_the_way_out_of_lost_verdicts_ends_the_run_and_backlog_review_starts_again(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    abandon, restart = _way_out_commands(run_id)

    ended = run_ccpr(project_root, *abandon)
    again = run_ccpr(project_root, *restart, "--json")

    assert ended.returncode == 0, ended.stderr
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["recipe"] == "backlog-review"
    assert json.loads(again.stdout)["run"] != run_id


def test_the_way_out_the_check_and_confirm_steps_point_to_ends_a_run_in_backlog_check_and_starts_again(tmp_path):
    for step in ("check", "confirm"):
        assert "as step 1 of `close-clear` says" in _text(f"phases/backlog-check/{step}.md")
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    assert current_phase(project_root) == "backlog-check"
    abandon, restart = _way_out_commands(run_id)

    ended = run_ccpr(project_root, *abandon)
    again = run_ccpr(project_root, *restart, "--json")

    assert ended.returncode == 0, ended.stderr
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["run"] != run_id
    assert current_phase(project_root) == "backlog-check"


def test_the_way_out_collect_names_for_a_repair_in_a_project_file_ends_the_run_and_starts_it_again(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    config_file = project_root / "ccpr.config.yml"
    config_file.write_text(config_file.read_text(encoding="utf-8") + "# repaired mapping\n", encoding="utf-8")
    _steps_done(project_root, CHECK_STEPS)
    assert _gate(project_root).returncode == 1
    assert "ccpr.config.yml" in _criteria(_gate(project_root))["read-only"]["detail"]
    abandon, restart = _way_out_commands(run_id, "phases/backlog-check/collect.md")

    ended = run_ccpr(project_root, *abandon)
    git(project_root, "add", "-A")
    git(project_root, "commit", "-q", "-m", "repair the mapping")
    again = run_ccpr(project_root, *restart, "--json")

    assert ended.returncode == 0, ended.stderr
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["run"] != run_id
    assert current_phase(project_root) == "backlog-check"


def test_the_git_evidence_commands_collect_names_match_a_whole_id_on_merged_history_without_author_data(tmp_path):
    repo = init_repo(tmp_path / "evidence")
    git(repo, "config", "user.name", "Some Author")
    git(repo, "config", "user.email", "some.author@example.org")
    git(repo, "checkout", "-q", "-b", "main")
    for name, message in [
        ("a", "fix: IC-25 the small one"),
        ("b", "feat: IC-257 the big one"),
        ("c", "docs: refs IC-25, IC-257"),
    ]:
        (repo / f"{name}.txt").write_text(name, encoding="utf-8")
        commit_all(repo, message)
    git(repo, "checkout", "-q", "-b", "unmerged")
    (repo / "d.txt").write_text("d", encoding="utf-8")
    commit_all(repo, "fix: IC-25 only on an unmerged branch")
    git(repo, "checkout", "-q", "main")
    by_id = _git_command_in(
        "phases/backlog-check/collect.md", re.escape("log --format='%h %s' -E --grep='<id>($|[^0-9])'"), id="IC-25"
    )
    by_path = _git_command_in(
        "phases/backlog-check/collect.md", re.escape("log -n 5 --format='%h %s' -- <path>"), path="a.txt"
    )

    found = git(repo, *by_id)
    last = git(repo, *by_path)

    subjects = [line.split(" ", 1)[1] for line in found.splitlines()]
    assert subjects == ["docs: refs IC-25, IC-257", "fix: IC-25 the small one"]
    assert [line.split(" ", 1)[1] for line in last.splitlines()] == ["fix: IC-25 the small one"]
    for output in (found, last):
        assert "Some Author" not in output
        assert "example.org" not in output


def test_a_close_made_before_the_way_out_stays_closed_after_the_run_is_abandoned(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    item = _add_item(project_root, "Already implemented")
    _ok(project_root, *_command_in("phases/backlog-apply/close-clear.md", r"item set <id> --state done", id=item))
    abandon, _ = _way_out_commands(run_id)

    ended = run_ccpr(project_root, *abandon)

    assert ended.returncode == 0, ended.stderr
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []
    assert _state(project_root, item) == "done"


def test_the_way_out_of_lost_verdicts_needs_inbox_triage_first_when_a_finding_was_filed_during_the_run(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming" / "finding.md"
    incoming.parent.mkdir(parents=True)
    incoming.write_text(FINDING, encoding="utf-8")
    commit_all(project_root, "a finding is filed during the run")
    _ok(project_root, "inbox", "ingest")
    abandon, restart = _way_out_commands(run_id)
    assert run_ccpr(project_root, *abandon).returncode == 0

    refused = run_ccpr(project_root, *restart)

    assert refused.returncode == 1
    [triage] = re.findall(r"`(ccpr runs start inbox-triage)`", refused.stderr)
    started = run_ccpr(project_root, *triage.split()[1:], "--json")
    assert started.returncode == 0, started.stderr
    assert json.loads(started.stdout)["recipe"] == "inbox-triage"


def test_backlog_review_run_binds_to_no_work_item_and_starts_in_backlog_check(tmp_path):
    project_root = make_real_project(tmp_path)

    run_id = _start(project_root)

    [run_state] = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]
    assert (run_state["run"], run_state["recipe"], run_state["work_item"]) == (run_id, "backlog-review", None)
    assert current_phase(project_root) == "backlog-check"


def test_backlog_review_refuses_a_work_item(tmp_path):
    project_root = make_real_project(tmp_path)
    item = _add_item(project_root, "Export to CSV")

    result = run_ccpr(project_root, "runs", "start", "backlog-review", "--work-item", item)

    assert result.returncode == 1
    assert "this recipe does not use work items, but one was given" in result.stderr


def test_backlog_check_gate_fails_when_the_working_tree_changes_and_passes_when_it_does_not(tmp_path):
    project_root = make_real_project(tmp_path)
    _start(project_root)
    _steps_done(project_root, CHECK_STEPS)
    stray = project_root / "stray.txt"
    stray.write_text("changed during the check\n", encoding="utf-8")

    failed = _gate(project_root)

    assert failed.returncode == 1
    read_only = _criteria(failed)["read-only"]
    assert read_only["status"] == "fail"
    assert "stray.txt" in read_only["detail"]
    assert current_phase(project_root) == "backlog-check"

    stray.unlink()
    passed = _gate(project_root)

    assert passed.returncode == 0
    assert _criteria(passed)["read-only"]["status"] == "pass"
    assert current_phase(project_root) == "backlog-apply"


def test_backlog_apply_gate_fails_without_the_report_and_waits_for_the_humans_confirmation(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    _steps_done(project_root, ["close-clear", "walk-through", "assign"])

    no_report = _gate(project_root, "exit[1]=pass", manual=True)

    assert no_report.returncode == 1
    assert "next action is RunSteps" in no_report.stderr

    write_sections(project_root, f".ccpr-docs/reviews/{run_id}-backlog.md", ["Items"])
    assert run_step_done(project_root, "report").returncode == 0
    pending = _gate(project_root)
    refused = _gate(project_root, "exit[1]=pass")

    assert _criteria(pending)["exit[0]"]["status"] == "pass"
    assert (_criteria(pending)["exit[1]"]["type"], _criteria(pending)["exit[1]"]["status"]) == ("manual", "pending")
    assert refused.returncode == 2
    assert current_phase(project_root) == "backlog-apply"


def test_backlog_apply_gate_has_no_read_only_or_unchanged_criterion_so_a_repair_in_a_project_file_needs_no_abandon(
    tmp_path,
):
    project_root = make_real_project(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    write_sections(project_root, f".ccpr-docs/reviews/{run_id}-backlog.md", ["Items"])
    _steps_done(project_root, APPLY_STEPS)

    criteria = _criteria(_gate(project_root))

    assert sorted(criteria) == ["exit[0]", "exit[1]"]


def test_the_item_commands_the_texts_name_do_what_the_texts_say(tmp_path):
    project_root = make_real_project(tmp_path)
    open_item = _add_item(project_root, "Still to do")
    done_item = _add_item(project_root, "Already finished")
    _ok(project_root, "item", "set", done_item, "--state", "done")

    listing = json.loads(_ok(project_root, "item", "list", "--json").stdout)
    kept = [entry for entry in listing if entry["fields"]["state"] not in ("done", "wont-do")]

    assert [entry["fields"]["id"] for entry in kept] == [open_item]
    assert set(kept[0]["fields"]) >= {"id", "title", "type", "state", "parent", "depends_on"}
    assert "body" in kept[0]

    _ok(project_root, "item", "set", open_item, "--state", "wont-do")
    shown = json.loads(_ok(project_root, "item", "show", open_item, "--json").stdout)

    assert shown["fields"]["state"] == "wont-do"


def test_the_listing_commands_close_clear_names_show_the_state_and_the_children_of_an_epic(tmp_path):
    project_root = make_real_project(tmp_path)
    epic = _add_item(project_root, "The epic", type="epic")
    child = _add_item(project_root, "A child still to do")
    _ok(project_root, "item", "set", child, "--parent", epic)
    listing = _command_in("phases/backlog-apply/close-clear.md", r"item list --json")
    children = _command_in("phases/backlog-apply/close-clear.md", r"item list --epic <id> --json", id=epic)

    everything = json.loads(_ok(project_root, *listing).stdout)
    of_the_epic = json.loads(_ok(project_root, *children).stdout)

    assert {entry["fields"]["id"]: entry["fields"]["state"] for entry in everything}[epic] != "done"
    assert [(entry["fields"]["id"], entry["fields"]["state"]) for entry in of_the_epic] == [(child, "open")]


def test_the_listing_command_close_clear_names_shows_an_item_closed_during_the_run_as_done_or_wont_do(tmp_path):
    project_root = make_real_project(tmp_path)
    closed_done = _add_item(project_root, "Closed as done by a person")
    closed_wont_do = _add_item(project_root, "Closed as wont-do by a person")
    still_open = _add_item(project_root, "Still open")
    _ok(project_root, "item", "set", closed_done, "--state", "done")
    _ok(project_root, "item", "set", closed_wont_do, "--state", "wont-do")
    listing = _command_in("phases/backlog-apply/close-clear.md", r"item list --json")

    states = {
        entry["fields"]["id"]: entry["fields"]["state"] for entry in json.loads(_ok(project_root, *listing).stdout)
    }

    assert states[closed_done] == "done"
    assert states[closed_wont_do] == "wont-do"
    assert states[still_open] not in ("done", "wont-do")


def test_the_listing_command_close_clear_names_carries_a_waiting_note_added_to_the_body_during_the_run(tmp_path):
    project_root = make_real_project(tmp_path)
    item = _add_item(project_root, "Gets a waiting note during the run")
    body_file = tmp_path / "body.md"
    body_file.write_text("Waits for a person to decide.\n", encoding="utf-8")
    _ok(project_root, "item", "set", item, "--body-file", str(body_file))
    listing = _command_in("phases/backlog-apply/close-clear.md", r"item list --json")

    bodies = {entry["fields"]["id"]: entry["body"] for entry in json.loads(_ok(project_root, *listing).stdout)}

    assert "Waits for a person to decide." in bodies[item]


def test_an_epic_is_closed_after_the_close_of_its_open_child_and_not_while_a_child_stays_open(tmp_path):
    project_root = make_real_project(tmp_path)
    closing_epic = _add_item(project_root, "Epic whose child this run closes", type="epic")
    closing_child = _add_item(project_root, "Child closed by this run")
    kept_epic = _add_item(project_root, "Epic whose child stays open", type="epic")
    kept_child = _add_item(project_root, "Child left open")
    _ok(project_root, "item", "set", closing_child, "--parent", closing_epic)
    _ok(project_root, "item", "set", kept_child, "--parent", kept_epic)

    def children_states(epic):
        command = _command_in("phases/backlog-apply/close-clear.md", r"item list --epic <id> --json", id=epic)
        return {
            entry["fields"]["id"]: entry["fields"]["state"] for entry in json.loads(_ok(project_root, *command).stdout)
        }

    assert children_states(closing_epic) == {closing_child: "open"}
    _ok(
        project_root,
        *_command_in("phases/backlog-apply/close-clear.md", r"item set <id> --state done", id=closing_child),
    )
    closed_children = children_states(closing_epic)
    assert set(closed_children.values()) <= {"done", "wont-do"}
    assert closed_children == {closing_child: "done"}
    _ok(
        project_root,
        *_command_in("phases/backlog-apply/close-clear.md", r"item set <id> --state done", id=closing_epic),
    )

    assert _state(project_root, closing_epic) == "done"
    assert not set(children_states(kept_epic).values()) <= {"done", "wont-do"}
    assert _state(project_root, kept_epic) != "done"


def test_the_listing_command_close_clear_names_for_an_epic_without_children_returns_an_empty_listing(tmp_path):
    project_root = make_real_project(tmp_path)
    epic = _add_item(project_root, "An epic with no children", type="epic")
    command = _command_in("phases/backlog-apply/close-clear.md", r"item list --epic <id> --json", id=epic)

    result = run_ccpr(project_root, *command)

    assert result.returncode == 0
    assert json.loads(result.stdout) == []


def _state(project_root, item):
    return json.loads(_ok(project_root, "item", "show", item, "--json").stdout)["fields"]["state"]


def test_the_walk_through_shows_an_epic_with_the_current_states_of_its_children(tmp_path):
    project_root = make_real_project(tmp_path)
    epic = _add_item(project_root, "The epic", type="epic")
    closed_child = _add_item(project_root, "Closed earlier in the walk-through")
    open_child = _add_item(project_root, "Still to do")
    for child in (closed_child, open_child):
        _ok(project_root, "item", "set", child, "--parent", epic)
    _ok(project_root, "item", "set", closed_child, "--state", "done")
    show = _command_in("phases/backlog-apply/walk-through.md", r"item list --epic <id> --json", id=epic)

    shown = json.loads(_ok(project_root, *show).stdout)

    assert {entry["fields"]["id"]: entry["fields"]["state"] for entry in shown} == {
        closed_child: "done",
        open_child: "open",
    }


def test_a_close_is_undone_with_the_previous_state_the_fresh_listing_showed(tmp_path):
    project_root = make_real_project(tmp_path)
    in_progress = _add_item(project_root, "Under way")
    resolved = _add_item(project_root, "Waits for acceptance")
    _ok(project_root, "item", "set", in_progress, "--state", "in-progress")
    _ok(project_root, "item", "set", resolved, "--state", "resolved")
    listing = json.loads(
        _ok(project_root, *_command_in("phases/backlog-apply/close-clear.md", r"item list --json")).stdout
    )
    previous = {entry["fields"]["id"]: entry["fields"]["state"] for entry in listing}
    for item in (in_progress, resolved):
        _ok(project_root, *_command_in("phases/backlog-apply/close-clear.md", r"item set <id> --state done", id=item))
        assert _state(project_root, item) == "done"
    for item in (in_progress, resolved):
        undo = _command_in(
            HANDBOOK_PAGE, r"item set <id> --state <old state>", id=item, **{"old state": previous[item]}
        )
        _ok(project_root, *undo)

    assert [_state(project_root, item) for item in (in_progress, resolved)] == ["in-progress", "resolved"]


def test_backlog_review_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = make_real_project(tmp_path)
    item = _add_item(project_root, "Already implemented")
    run_id = _start(project_root)
    _walk_check(project_root)
    _walk_apply(project_root, run_id, close=item)
    assert _state(project_root, item) == "done"

    write_sections(project_root, f".ccpr-docs/retros/{run_id}-retro-0.md", RETRO_SECTIONS)
    assert run_step_done(project_root, "reflect").returncode == 0
    assert _gate(project_root).returncode == 0

    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"
    closing = _gate(project_root)

    assert closing.returncode == 0
    report = json.loads(closing.stdout)
    assert (report["verdict"], report["criteria"]) == ("passed", [])
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def _templates(relative, pattern):
    """Every distinct `ccpr ...` command in backticks that matches `pattern`, as an argument list without `ccpr`."""
    return {tuple(shlex.split(c)[1:]) for c in re.findall(rf"`(ccpr {pattern})`", _text(relative))}


def _fill(template, *values, **named):
    """The argument list with each `<id>` filled from `values` in order and each other `<name>` from `named`."""
    values = list(values)
    filled = []
    for argument in template:
        while "<id>" in argument:
            argument = argument.replace("<id>", values.pop(0), 1)
        for name, value in named.items():
            argument = argument.replace(f"<{name}>", value)
        filled.append(argument)
    return filled


def _add_milestone(project_root, name, *, released=False):
    _ok(project_root, "milestone", "add", name)
    if released:
        _ok(project_root, "milestone", "release", name)


def _assign_cases(items, milestones):
    """The four cases of step 2 of `assign`, applied to the two listings as the text words them."""
    closed = {"done", "wont-do"}
    by_id = {entry["fields"]["id"]: entry["fields"] for entry in items}
    released = {m["name"] for m in milestones if m["released"]}
    cases = {
        "without an epic": set(),
        "under a closed epic": set(),
        "without a milestone": set(),
        "in a released milestone": set(),
    }
    for fields in by_id.values():
        if fields["state"] in closed:
            continue
        is_epic = fields["type"] == "epic"
        if not is_epic and not fields["parent"]:
            cases["without an epic"].add(fields["id"])
        if fields["parent"] in by_id and by_id[fields["parent"]]["state"] in closed:
            cases["under a closed epic"].add(fields["id"])
        if not is_epic and not fields["milestone"]:
            cases["without a milestone"].add(fields["id"])
        if fields["milestone"] in released:
            cases["in a released milestone"].add(fields["id"])
    return cases


def test_the_listings_assign_names_hold_the_fields_that_sort_the_open_items_into_the_four_cases(tmp_path):
    project_root = make_real_project(tmp_path)
    _add_milestone(project_root, "0.1.0", released=True)
    _add_milestone(project_root, "0.2.0")
    open_epic = _add_item(project_root, "Open epic", type="epic")
    closed_epic = _add_item(project_root, "Closed epic", type="epic")
    epic_without_milestone = _add_item(project_root, "Epic without a milestone", type="epic")
    no_epic = _add_item(project_root, "No epic")
    under_closed = _add_item(project_root, "Under a closed epic")
    no_milestone = _add_item(project_root, "No milestone")
    in_released = _add_item(project_root, "In a released milestone")
    healthy = _add_item(project_root, "Healthy")
    for item, parent, milestone in [
        (no_epic, None, "0.2.0"),
        (under_closed, closed_epic, "0.2.0"),
        (no_milestone, open_epic, None),
        (in_released, open_epic, "0.1.0"),
        (healthy, open_epic, "0.2.0"),
    ]:
        if parent:
            _ok(project_root, "item", "set", item, "--parent", parent)
        if milestone:
            _ok(project_root, "item", "set", item, "--milestone", milestone)
    _ok(project_root, "item", "set", closed_epic, "--state", "done")
    _ok(project_root, "item", "set", open_epic, "--milestone", "0.1.0")
    [item_list] = _templates("phases/backlog-apply/assign.md", r"item list --json")
    [milestone_list] = _templates("phases/backlog-apply/assign.md", r"milestone list --json")

    items = json.loads(_ok(project_root, *item_list).stdout)
    milestones = json.loads(_ok(project_root, *milestone_list).stdout)
    cases = _assign_cases(items, milestones)

    assert cases == {
        "without an epic": {no_epic},
        "under a closed epic": {under_closed},
        "without a milestone": {no_milestone},
        "in a released milestone": {in_released, open_epic},
    }
    assert epic_without_milestone not in cases["without a milestone"]


def test_an_epic_or_milestone_written_as_assign_says_is_undone_with_the_previous_value_the_listing_showed(tmp_path):
    project_root = make_real_project(tmp_path)
    _add_milestone(project_root, "0.1.0")
    _add_milestone(project_root, "0.2.0")
    epic = _add_item(project_root, "Epic", type="epic")
    other_epic = _add_item(project_root, "Other epic", type="epic")
    item = _add_item(project_root, "Item")
    _ok(project_root, "item", "set", item, "--parent", other_epic, "--milestone", "0.1.0")
    [set_parent] = _templates("phases/backlog-apply/assign.md", r"item set <id> --parent <id>")
    [set_milestone] = _templates("phases/backlog-apply/assign.md", r'item set <id> --milestone "<name>"')
    [undo_parent] = _templates("phases/backlog-apply/report.md", r"item set <id> --parent <previous>")
    [undo_milestone] = _templates("phases/backlog-apply/report.md", r'item set <id> --milestone "<previous>"')
    [clear_parent] = _templates("phases/backlog-apply/report.md", r"item set <id> --clear-parent")
    [clear_milestone] = _templates("phases/backlog-apply/report.md", r"item set <id> --clear-milestone")

    def fields():
        return json.loads(_ok(project_root, "item", "show", item, "--json").stdout)["fields"]

    previous = fields()
    _ok(project_root, *_fill(set_parent, item, epic))
    _ok(project_root, *_fill(set_milestone, item, name="0.2.0"))
    assert (fields()["parent"], fields()["milestone"]) == (epic, "0.2.0")
    _ok(project_root, *_fill(undo_parent, item, previous=previous["parent"]))
    _ok(project_root, *_fill(undo_milestone, item, previous=previous["milestone"]))
    assert (fields()["parent"], fields()["milestone"]) == (previous["parent"], previous["milestone"])

    _ok(project_root, *_fill(clear_parent, item))
    _ok(project_root, *_fill(clear_milestone, item))
    assert (fields()["parent"], fields()["milestone"]) == (None, None)
