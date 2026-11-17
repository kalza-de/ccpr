"""A run that closes while the tracker's state mirror fails: the run is closed, and the message names the whole
way out (state, close note, and for a passed definition of done the acceptance boxes), not a gate retry.
"""

import json
import shlex


from ccpr import cli
from ccpr.engine.workitems import WorkItemError
from ccpr.engine.workitems.files import FilesWorkItemProvider

from _cli_engine_test_helpers import ccpr_data_dir, run_ccpr, use_copy_data
from _run_worktree_test_helpers import project as _project

TICKING = (
    "; then tick the acceptance boxes in its body by hand (no command ticks them: edit the body and run "
    "`ccpr item set {item} --body-file <file>`)"
)


def _item(root, body=None):
    argv = ["item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json"]
    if body is not None:
        body_file = root / "item-body.md"
        body_file.write_text(body, encoding="utf-8")
        argv += ["--body-file", str(body_file)]
    return json.loads(run_ccpr(root, *argv).stdout)["fields"]["id"]


def _at_dod(tmp_path, tests, body=None):
    root = _project(tmp_path, setup=None, tests=tests)
    item = _item(root, body)
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", item, "--json").stdout)["run"]
    assert run_ccpr(root, "step", "done", "write-retro").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    return root, run_id, item


def _item_body(root, item):
    return json.loads(run_ccpr(root, "item", "show", item, "--json").stdout)["body"]


def _closed(root, run_id):
    return "status: closed" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def _with_a_failing_tracker(monkeypatch, root, argv, capsys):
    use_copy_data(monkeypatch, root)

    def tracker_down(self, item_id, state):
        raise WorkItemError("tracker down")

    monkeypatch.setattr(FilesWorkItemProvider, "set_state", tracker_down)
    code = cli.main([*argv, "--project", str(root)])
    return code, capsys.readouterr().err


def _way_out(item, state, note):
    return f"`ccpr item set {item} --state {state}`, then `ccpr item note {item} {shlex.quote(note)}` from the main"


def test_a_passed_dod_whose_mirror_fails_names_state_note_and_ticking(tmp_path, monkeypatch, capsys):
    root, run_id, item = _at_dod(tmp_path, "true")

    code, err = _with_a_failing_tracker(monkeypatch, root, ["gate"], capsys)

    assert code == 1
    note = f"Closed by run {run_id}: definition of done passed."
    assert _way_out(item, "done", note) in err
    assert TICKING.format(item=item) in err
    assert _closed(root, run_id)


def test_the_item_set_body_file_command_of_the_message_runs_through_the_cli_and_ticks_the_boxes(
    tmp_path, monkeypatch, capsys
):
    root, _run_id, item = _at_dod(tmp_path, "true", body="- [ ] one\n- [ ] two\n")
    assert "- [ ] one" in _item_body(root, item)
    _code, err = _with_a_failing_tracker(monkeypatch, root, ["gate"], capsys)
    command = [part for part in err.split("`") if part.startswith("ccpr item set ") and "--body-file" in part][0]
    ticked = tmp_path / "ticked.md"
    ticked.write_text(_item_body(root, item).replace("- [ ]", "- [x]"), encoding="utf-8")
    argv = [str(ticked) if part == "<file>" else part for part in shlex.split(command)[1:]]
    monkeypatch.undo()  # the subprocess below is a fresh process; nothing patched reaches it

    result = run_ccpr(root, *argv)

    assert result.returncode == 0, result.stderr
    body = _item_body(root, item)
    assert "- [ ]" not in body
    assert "- [x] one" in body and "- [x] two" in body


def test_an_abort_whose_mirror_fails_names_state_and_note_but_no_ticking(tmp_path, monkeypatch, capsys):
    root, run_id, item = _at_dod(tmp_path, "false")
    for _ in range(3):
        assert run_ccpr(root, "gate", "--non-interactive").returncode == 1
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]

    code, err = _with_a_failing_tracker(monkeypatch, root, ["decide", decision, "abort"], capsys)

    assert code == 1
    assert f"`ccpr item set {item} --state open`, then `ccpr item note {item} 'Run {run_id} ended: " in err
    assert "tick" not in err and "--body-file" not in err
    assert _closed(root, run_id)


def test_pass_with_conditions_whose_mirror_fails_says_the_run_is_closed_and_offers_no_gate_retry(
    tmp_path, monkeypatch, capsys
):
    root, run_id, item = _at_dod(tmp_path, "false")
    for _ in range(3):
        assert run_ccpr(root, "gate", "--non-interactive").returncode == 1
    follow_up = _item(root)
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]

    code, err = _with_a_failing_tracker(
        monkeypatch, root, ["decide", decision, "pass-with-conditions", "--item", follow_up], capsys
    )

    assert code == 1
    assert f"run {run_id!r} closed, but updating work item {item!r} to 'done' failed" in err
    assert "retry with an ordinary gate call" not in err and "closing the run failed" not in err
    note = f"Closed by run {run_id}: pass-with-conditions; items {follow_up}."
    assert _way_out(item, "done", note) in err
    assert "tick" not in err
    assert _closed(root, run_id)


def test_the_item_note_command_of_the_message_runs_through_the_cli_and_lands_the_note(tmp_path, monkeypatch, capsys):
    root, run_id, item = _at_dod(tmp_path, "true")
    _code, err = _with_a_failing_tracker(monkeypatch, root, ["gate"], capsys)
    command = err.split(", then ")[2].split("`")[1]  # the `ccpr item note ...` of the message

    result = run_ccpr(root, *shlex.split(command)[1:])

    assert result.returncode == 0, result.stderr
    body = run_ccpr(root, "item", "show", item, "--json").stdout
    assert f"Closed by run {run_id}: definition of done passed." in json.loads(body)["body"]


def test_an_abandon_of_an_item_with_a_dangling_reference_is_refused_before_any_write_and_the_run_stays_open(
    tmp_path, capsys, monkeypatch
):
    root = _project(tmp_path, setup=None)
    item = _item(root)
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", item, "--json").stdout)["run"]
    [item_file] = (root / ".ccpr-state" / "workitems").glob(f"{item}*")
    text = item_file.read_text(encoding="utf-8")
    item_file.write_text(text.replace("\n---\n", "\nparent: wi-missing\n---\n", 1), encoding="utf-8")
    use_copy_data(monkeypatch, root)

    code = cli.main(["runs", "abandon", run_id, "--reason", "x", "--project", str(root)])

    assert code == 1
    assert "the work-item tracker is not reachable/usable: " in capsys.readouterr().err
    assert not _closed(root, run_id)


def test_the_item_note_command_of_a_kept_changing_close_note_runs_through_the_cli_and_lands_the_note(
    tmp_path, monkeypatch, capsys
):
    root, run_id, item = _at_dod(tmp_path, "true")
    use_copy_data(monkeypatch, root)
    real_set_state, real_get_item = FilesWorkItemProvider.set_state, FilesWorkItemProvider.get_item
    racing = {"armed": False, "inside": False}

    def set_state(self, item_id, state):
        result = real_set_state(self, item_id, state)
        racing["armed"] = True
        return result

    def get_item(self, item_id):
        got = real_get_item(self, item_id)
        if racing["armed"] and not racing["inside"]:
            racing["inside"] = True
            self.update_item(item_id, body=got.body.rstrip() + "\n\nCONCURRENT EDIT\n")
            racing["inside"] = False
        return got

    monkeypatch.setattr(FilesWorkItemProvider, "set_state", set_state)
    monkeypatch.setattr(FilesWorkItemProvider, "get_item", get_item)

    code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1
    assert _closed(root, run_id)
    assert "run the command again" not in err
    assert "someone edited the item at the same time; run `ccpr item note " in err
    assert "fix the cause" not in err
    assert f"`ccpr item set {item} --body-file <file>`" in err
    command = [part for part in err.split("`") if part.startswith("ccpr item note ")][0]
    monkeypatch.undo()  # the subprocess below is a fresh process; nothing patched reaches it
    result = run_ccpr(root, *shlex.split(command)[1:])
    assert result.returncode == 0, result.stderr
    body = json.loads(run_ccpr(root, "item", "show", item, "--json").stdout)["body"]
    assert f"Closed by run {run_id}: definition of done passed." in body


def test_a_close_note_that_fails_for_another_reason_still_says_to_fix_the_cause(tmp_path, monkeypatch, capsys):
    root, run_id, item = _at_dod(tmp_path, "true")
    use_copy_data(monkeypatch, root)
    real_set_state, real_update_item = FilesWorkItemProvider.set_state, FilesWorkItemProvider.update_item
    state_mirrored = {"done": False}

    def set_state(self, item_id, state):
        result = real_set_state(self, item_id, state)
        state_mirrored["done"] = True
        return result

    def update_item(self, item_id, **fields):
        if not state_mirrored["done"]:
            return real_update_item(self, item_id, **fields)
        raise WorkItemError("tracker down")

    monkeypatch.setattr(FilesWorkItemProvider, "set_state", set_state)
    monkeypatch.setattr(FilesWorkItemProvider, "update_item", update_item)

    code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1
    assert _closed(root, run_id)
    assert f"into work item {item!r} failed: tracker down -- fix the cause, then run `ccpr item note " in err
    assert "someone edited the item" not in err


END_RECIPE = """\
---
id: ends-by-outcome
version: 1
title: Ending by an outcome, with a work item
summary: A recipe in a worktree whose triage phase can end the run, mirrored to a work item.
work_item:
  mode: optional
worktree: true
phases:
  - use: triage
    outcomes:
      bug: continue
      not_reproducible: "end:{reason}"
  - use: retro
---
# Ending by an outcome
"""


def _ended_by_outcome_with_a_failing_mirror(tmp_path, monkeypatch, capsys, reason):
    root = _project(tmp_path, setup=None)
    (ccpr_data_dir(root) / "recipes" / "ends-by-outcome.md").write_text(
        END_RECIPE.format(reason=reason), encoding="utf-8"
    )
    item = _item(root)
    run_id = json.loads(run_ccpr(root, "runs", "start", "ends-by-outcome", "--work-item", item, "--json").stdout)["run"]
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0
    code, err = _with_a_failing_tracker(monkeypatch, root, ["gate-manual", "--judge", "exit[0]=pass"], capsys)
    monkeypatch.undo()  # the commands below run in fresh processes; nothing patched reaches them
    return root, run_id, item, code, err


def _command_of(err, fragment):
    return next(part for part in err.split("`") if part.startswith(fragment))


def test_an_end_outcome_whose_mirror_fails_names_state_and_note_and_both_commands_run_through_the_cli(
    tmp_path, monkeypatch, capsys
):
    root, run_id, item, code, err = _ended_by_outcome_with_a_failing_mirror(tmp_path, monkeypatch, capsys, "rejected")

    assert code == 1
    assert _closed(root, run_id)
    assert _way_out(item, "open", f"Run {run_id} ended: rejected.") in err
    assert "tick" not in err and "--body-file" not in err
    for fragment in (f"ccpr item set {item} --state", f"ccpr item note {item}"):
        result = run_ccpr(root, *shlex.split(_command_of(err, fragment))[1:])
        assert result.returncode == 0, result.stderr
    shown = json.loads(run_ccpr(root, "item", "show", item, "--json").stdout)
    assert shown["fields"]["state"] == "open"
    assert f"Run {run_id} ended: rejected." in shown["body"]


def test_the_item_note_command_of_a_close_note_with_a_single_quote_lands_the_note_unchanged(
    tmp_path, monkeypatch, capsys
):
    reason = "can't reproduce"
    root, run_id, item, _code, err = _ended_by_outcome_with_a_failing_mirror(tmp_path, monkeypatch, capsys, reason)
    note = f"Run {run_id} ended: {reason}."
    assert shlex.quote(note) != f"'{note}'"  # the quote is escaped in the message, so the round trip is a real one
    command = next(part for part in err.split("`") if part.startswith(f"ccpr item note {item} "))
    assert shlex.split(command)[-1] == note

    result = run_ccpr(root, *shlex.split(command)[1:])

    assert result.returncode == 0, result.stderr
    assert note in json.loads(run_ccpr(root, "item", "show", item, "--json").stdout)["body"]
