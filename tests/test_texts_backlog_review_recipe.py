"""The shipped `backlog-review` recipe, its two phases and their step documents say
what the engine does, and each sentence of them is pinned.

Structure claims are asserted against the resolved recipe. Text claims are rows
of `TEXT_CLAIMS`: a phrase that must occur exactly once in a whitespace-
normalised shipped file. A row is one sentence, or one clause of a long
sentence, so a sentence that states several things has a row for each.

Claims about engine behaviour are backed by tests of that behaviour:

- `ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`, also with `--at-phase`,
  names both counts and `ccpr runs start inbox-triage`, writes and commits nothing, and the named command starts
  inbox-triage: test_cli_engine_runs_requires.py and test_engine_runs_requires.py; and for the shipped recipe
  test_cli_engine_backlog_review_recipe.py::test_backlog_review_start_is_refused_while_the_inbox_is_not_empty_and_the_way_out_starts_inbox_triage
- the `read-only` criterion of `backlog-check` fails when the working tree changes and passes when it does not:
  test_cli_engine_backlog_review_recipe.py::test_backlog_check_gate_fails_when_the_working_tree_changes_and_passes_when_it_does_not
- the run walks start to close through the CLI:
  test_cli_engine_backlog_review_recipe.py::test_backlog_review_recipe_walks_start_to_close_via_the_cli
- `ccpr item list --json` lists every item with its fields and body, `ccpr item set --state` closes an item and
  `ccpr item show` reads one: test_cli_engine_backlog_review_recipe.py::test_the_item_commands_the_texts_name_do_what_the_texts_say
"""

from pathlib import Path

import pytest
import yaml
from ccpr.paths import data_root
from ccpr.resolver import resolve
from ccpr.schema.frontmatter import extract_frontmatter

RECIPE = "recipes/backlog-review.md"
CHECK_MANIFEST = "phases/backlog-check/manifest.md"
COLLECT = "phases/backlog-check/collect.md"
CHECK = "phases/backlog-check/check.md"
CONFIRM = "phases/backlog-check/confirm.md"
APPLY_MANIFEST = "phases/backlog-apply/manifest.md"
CLOSE_CLEAR = "phases/backlog-apply/close-clear.md"
WALK_THROUGH = "phases/backlog-apply/walk-through.md"
ASSIGN = "phases/backlog-apply/assign.md"
REPORT = "phases/backlog-apply/report.md"

TEXT_CLAIMS = [
    (RECIPE, "Checks every work item that is not `done` or `wont-do` against the current code."),
    (RECIPE, "Backlogs go stale: items get fixed along the way or are overtaken by later decisions."),
    (RECIPE, "Three phases: `backlog-check` gives every item a verdict,"),
    (RECIPE, "`backlog-apply` closes the clear items and goes through the rest with the human"),
    (RECIPE, "`retro` closes the run out (the shipped library phase, see the manifest of the `retro` phase)."),
    (RECIPE, "Start it by hand when the backlog may have gone stale: `ccpr runs start backlog-review`."),
    (RECIPE, "Nothing in another recipe starts it."),
    (RECIPE, "- **It starts only with an empty inbox.** The recipe declares `requires: [inbox-empty]`."),
    (RECIPE, "`ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`."),
    (RECIPE, "The refusal also holds with `--at-phase`."),
    (RECIPE, "The message names the open and the waiting count and `ccpr runs start inbox-triage` as the way out."),
    (RECIPE, "Run the inbox triage first, then start this recipe again;"),
    (RECIPE, "the engine does not chain the two."),
    (RECIPE, "- **Findings filed during the run do not block it.** Only the start checks the inbox."),
    (RECIPE, "- **No inbox entry is resolved in this run.** Inbox triage does that."),
    (
        RECIPE,
        "- **Clear means two checkers agree.** A second, independent `code-reviewer` checks every item proposed for closing.",
    ),
    (RECIPE, "Only on agreement is the item closed without asking."),
    (RECIPE, "- **Everything unclear is collected for the end.** The human decides each collected item;"),
    (RECIPE, "the run never decides for them."),
    (
        RECIPE,
        "- **Partly done and current items get no state or text write.** Their state and text stay unchanged, so it stays clear what is to do.",
    ),
    (RECIPE, "They appear in the report."),
    (
        RECIPE,
        "The one exception is a note: the walk-through offers to append the remaining points of a `PARTLY` item as a note,",
    ),
    (
        RECIPE,
        "and a collected item can be left open with a note, each written with `ccpr item note` only on the human's answer.",
    ),
    (RECIPE, "- **An epic or a milestone is written only on the human's answer.**"),
    (RECIPE, "The step `assign` offers them after the walk-through,"),
    (RECIPE, "a verdict never leads to such a write,"),
    (RECIPE, "and the automatic close writes the state only."),
    (RECIPE, "- **No work item for the run itself.** `work_item.mode: none`:"),
    (RECIPE, "the items it closes are its output, not its subject."),
    (RECIPE, "`backlog-apply` writes `.ccpr-docs/reviews/<run>-backlog.md`, named by run id."),
    (RECIPE, "It has one row per item with the verdict, the evidence, the previous state and the action"),
    (RECIPE, "every automatic close can be read and undone with `ccpr item set --state`."),
    (
        RECIPE,
        "It also has four sections for the epic and milestone cases: `## Without an epic`, `## Under a closed epic`, `## Without a milestone` and `## In a released milestone`.",
    ),
    (
        RECIPE,
        "Each has one row per item with its previous value and the action, so that every assignment can be undone with `ccpr item set`.",
    ),
    (RECIPE, "It carries no address, hostname, port, token or login."),
    (
        RECIPE,
        "Check every open work item against the current code, close the clear ones and go through the rest with the human.",
    ),
    (CHECK_MANIFEST, "Gives every work item that is not `done` or `wont-do` a verdict against the current code."),
    (CHECK_MANIFEST, "The phase changes nothing in the project."),
    (CHECK_MANIFEST, "`read_only: true` adds the engine's `read-only` exit criterion"),
    (CHECK_MANIFEST, "fails the gate if the working tree changes during the phase."),
    (CHECK_MANIFEST, "There are no further exit criteria."),
    (
        CHECK_MANIFEST,
        "- `collect` (the orchestrator) lists the items, writes their bodies and the git evidence per item to files outside the project",
    ),
    (CHECK_MANIFEST, "splits them into batches by topic."),
    (CHECK_MANIFEST, "- `check` (`code-reviewer`) returns one verdict with evidence per item."),
    (CHECK_MANIFEST, "One reviewer takes one batch, and the reviewers run in parallel."),
    (CHECK_MANIFEST, "The orchestrator compares the verdicts with the kept items:"),
    (CHECK_MANIFEST, "an item without a verdict, or with a verdict without evidence for a claim, gets one re-check,"),
    (CHECK_MANIFEST, "and if that again gives no verdict or no evidence it is recorded as `DECISION`."),
    (
        CHECK_MANIFEST,
        "- `confirm` (`code-reviewer`) checks every item proposed for closing a second time, without seeing the first verdict.",
    ),
    (CHECK_MANIFEST, "The items are split into batches, and one fresh reviewer per batch runs in parallel,"),
    (CHECK_MANIFEST, "none of which took part in `check`."),
    (CHECK_MANIFEST, "The orchestrator compares the second verdicts with the items sent to confirm:"),
    (
        CHECK_MANIFEST,
        "an item without a second verdict, or with a second verdict without evidence for a claim, gets one re-check by a new reviewer that took part in neither `check` nor the first `confirm` round,",
    ),
    (CHECK_MANIFEST, "and if that again gives no verdict or no evidence the second verdict is recorded as `DECISION`."),
    (CHECK_MANIFEST, "`code-reviewer` has no shell and writes no file, by instruction."),
    (CHECK_MANIFEST, "The orchestrator therefore writes the item bodies and the git evidence"),
    (CHECK_MANIFEST, "records the returned verdicts in a file outside the project."),
    (
        CHECK_MANIFEST,
        "| `DONE` | Fully implemented; every acceptance criterion has evidence | Close as `done` if clear |",
    ),
    (
        CHECK_MANIFEST,
        "| `SUPERSEDED` | Premise gone or decision overtaken; the replacing item, ADR or commit is named | Close as `wont-do` if clear |",
    ),
    (
        CHECK_MANIFEST,
        "| `PARTLY` | Part is done; names which points remain | No state or text write, in the report; a note on the human's answer |",
    ),
    (CHECK_MANIFEST, "| `CURRENT` | Still fully valid | No state or text write, in the report |"),
    (
        CHECK_MANIFEST,
        "| `DECISION` | Code cannot settle it; names the decision a human must take | Collected for the end |",
    ),
    (
        CHECK_MANIFEST,
        "A verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took no part in that item before.",
    ),
    (
        CHECK_MANIFEST,
        "Only if the re-check again gives a verdict without evidence is it recorded as `DECISION`, with the reason `no evidence after a re-check`.",
    ),
    (CHECK_MANIFEST, "An item gets at most one re-check, whatever its cause."),
    (
        CHECK_MANIFEST,
        "The re-check reviewer gets the same briefing and constraints as the first round, for that item only, and is not shown the first verdict.",
    ),
    (COLLECT, "Collect the items to check."),
    (COLLECT, "Performed by the orchestrator directly."),
    (COLLECT, "1. Run `ccpr item list --json`."),
    (
        COLLECT,
        "If it fails because no work-item provider is configured or usable, stop here and tell the human to run the `project-setup` recipe first.",
    ),
    (COLLECT, "2. Keep every item whose state is not `done` or `wont-do`."),
    (COLLECT, "An item in state `resolved` or `in-progress` is kept too."),
    (
        COLLECT,
        "3. Create the directory `<scratch>/<run>-backlog/` outside the project, where `<run>` is `ccpr status --json`'s `run` field and `<scratch>` is the session's scratch directory",
    ),
    (COLLECT, "the system temporary directory when there is none."),
    (COLLECT, "Everything this phase writes goes there."),
    (COLLECT, "4. Write one file per kept item into it"),
    (COLLECT, "the id, title, type, state, parent, milestone, depends_on and body from the listing."),
    (
        COLLECT,
        "If it fails with a message that names an item (`has no ccpr mapping` or `has more than one value in`), stop here, show the human the message and tell them to repair the named item.",
    ),
    (COLLECT, "Do not name the `project-setup` recipe for this case."),
    (COLLECT, "After a repair in the tracker, run step 1 again."),
    (
        COLLECT,
        "A repair that changes a project file (the message's `add it to <field>_map in ccpr.config.yml`) fails the `read-only` gate of this phase, because the gate compares the tree against the baseline of the phase.",
    ),
    (
        COLLECT,
        "For that repair the human ends the run with `ccpr runs abandon <run> --reason <why>`, repairs, and starts `backlog-review` again with `ccpr runs start backlog-review`;",
    ),
    (COLLECT, "nothing was closed yet at this point."),
    (COLLECT, "`code-reviewer` has no shell and reads these files."),
    (COLLECT, "Write one more file named `all-items.md` into the same directory"),
    (COLLECT, "that lists every item of the listing,"),
    (COLLECT, "in every state,"),
    (COLLECT, "with its id, state and title."),
    (COLLECT, "5. Write the git evidence per item into the item's file"),
    (COLLECT, "the commits that name the whole item id (`git log --format='%h %s' -E --grep='<id>($|[^0-9])'`,"),
    (COLLECT, "so that `IC-25` does not match `IC-257`),"),
    (COLLECT, "without `--all`, so that commits of unmerged branches give no evidence,"),
    (
        COLLECT,
        "for every repository path the item text names, whether it exists and its last commits (`git log -n 5 --format='%h %s' -- <path>`).",
    ),
    (COLLECT, "Both commands print no author name or email."),
    (COLLECT, "6. Split the items into batches by topic"),
    (COLLECT, "items about the same part of the code"),
    (COLLECT, "under the same epic, go together."),
    (COLLECT, "A batch holds at most 10 items;"),
    (COLLECT, "a topic with more items is split into several batches."),
    (
        COLLECT,
        "Write the item bodies, the git evidence, the batches and the verdicts only to files outside the project: the phase is read-only, and a changed working tree fails its gate.",
    ),
    (COLLECT, "If no work-item provider is usable, stop and name the `project-setup` recipe to the human."),
    (CHECK, "Orchestrator, before delegating this step:"),
    (CHECK, "1. Start one `code-reviewer` per batch, all in parallel."),
    (CHECK, "If the item files of the `collect` step or `all-items.md` are gone, for example in a new session,"),
    (CHECK, "stop and tell the human as step 1 of `close-clear` says."),
    (
        CHECK,
        "2. Brief each with the project root, the paths of the item files of its batch, the verdict table of this phase's manifest and the wording of the constraints above.",
    ),
    (CHECK, "Agent, check every item of your batch against the current code:"),
    (CHECK, "1. Read the item file"),
    (CHECK, "the code, tests and documents it names"),
    (CHECK, "decide each acceptance criterion from what is there."),
    (CHECK, "2. For `DONE`, give evidence for every acceptance criterion."),
    (CHECK, "3. For `SUPERSEDED`, name the replacing item, ADR or commit."),
    (CHECK, "4. For `PARTLY`, name the points that remain."),
    (CHECK, "5. For `DECISION`, name the decision a human must take."),
    (CHECK, "6. If the code cannot settle a claim, the verdict is `DECISION`."),
    (
        CHECK,
        "The code cannot settle a claim when its answer lies outside the repository, such as a choice only a person can make; a claim the code could answer but for which you found nothing is a claim without evidence, not `DECISION`.",
    ),
    (CHECK, "`DECISION` means a human must decide;"),
    (CHECK, "a verdict without evidence is not `DECISION` by itself, it gets the re-check of the orchestrator."),
    (
        CHECK,
        "Where you have no evidence for a claim, say so in the verdict instead of turning the claim into `DECISION`.",
    ),
    (CHECK, "where you have none, say so in the verdict instead of turning the claim into `DECISION`."),
    (CHECK, "7. Report an open decision or a note in the item text that it waits for a person, whatever the verdict."),
    (CHECK, "Also give each the path of `all-items.md`."),
    (CHECK, "8. For the state of an item that the item file names in `depends_on` or in its text,"),
    (CHECK, "read `all-items.md`, which lists all items;"),
    (CHECK, "the item files hold the kept items only."),
    (CHECK, "Orchestrator, once the results come back:"),
    (
        CHECK,
        "1. Record each verdict in `<scratch>/<run>-backlog/verdicts.md` (the directory the `collect` step created),",
    ),
    (CHECK, "one row per item with the verdict, the evidence and the reviewer's note on a waiting person."),
    (CHECK, "2. Compare the recorded verdicts with the item list that `collect` kept."),
    (
        CHECK,
        "An item with no verdict, or whose reviewer says it did not read it, gets one re-check by a new `code-reviewer`.",
    ),
    (
        CHECK,
        "If that gives no verdict either, record the item as `DECISION` with the reason `no verdict after a re-check`.",
    ),
    (
        CHECK,
        "3. A verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took no part in that item before.",
    ),
    (
        CHECK,
        "If that again gives a verdict without evidence, record the item as `DECISION` with the reason `no evidence after a re-check`.",
    ),
    (CHECK, "An item gets at most one re-check, whatever its cause, a missing verdict or a verdict without evidence."),
    (
        CHECK,
        "A re-check that again returns no verdict or no evidence makes the item `DECISION`, and there is never a second re-check.",
    ),
    (
        CHECK,
        "The re-check reviewer is a new `code-reviewer` with the same briefing and constraints as the first round, for that item only, and is not shown the first verdict, so that its answer is independent.",
    ),
    (
        CHECK,
        "The reason of that `DECISION` names the outcome of the re-check, whatever the cause of the re-check: `no verdict after a re-check` when the re-check gave no verdict, `no evidence after a re-check` when it gave a verdict without evidence.",
    ),
    (CHECK, "4. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself."),
    (CHECK, "5. An item recorded as `DECISION` is collected for the end;"),
    (CHECK, "record it as collected in `verdicts.md` right away,"),
    (CHECK, "with the reason that its verdict is `DECISION`."),
    (CHECK, "Resolve no inbox entry in this run."),
    (CHECK, "You do not write files, by instruction: return the verdicts as your result."),
    (CHECK, "Begin your result with what you read: the files, commits and item files you opened."),
    (
        CHECK,
        "A verdict is one of `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, and every claim in it names its evidence;",
    ),
    (CONFIRM, "Orchestrator, before delegating this step:"),
    (CONFIRM, "1. Take every item whose verdict in `verdicts.md` is `DONE` or `SUPERSEDED`."),
    (CONFIRM, "If `verdicts.md` or `all-items.md` is gone, for example in a new session,"),
    (CONFIRM, "stop and tell the human as step 1 of `close-clear` says."),
    (CONFIRM, "No other item is checked a second time."),
    (CONFIRM, "2. Split these items into batches"),
    (CONFIRM, "of at most 10 items each."),
    (CONFIRM, "3. Start one fresh `code-reviewer` per batch, all in parallel,"),
    (CONFIRM, "none of which took part in the `check` step."),
    (CONFIRM, "4. Brief each with the project root, the paths of the item files of its batch"),
    (CONFIRM, "the verdict table of this phase's manifest."),
    (CONFIRM, "Also give each the path of `all-items.md`."),
    (CONFIRM, "Do not show any of them the first verdict or the evidence of the first reviewers."),
    (CONFIRM, "Agent, give a verdict for every item of your batch, as in the `check` step"),
    (CONFIRM, "`DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, each with its evidence."),
    (CONFIRM, "Also report an open decision or a note in the item text that it waits for a person,"),
    (CONFIRM, "whatever the verdict,"),
    (CONFIRM, "as step 7 of the agent part of `check` says."),
    (CONFIRM, "Orchestrator, once the results come back:"),
    (CONFIRM, "1. Record each second verdict next to the first in `verdicts.md`."),
    (CONFIRM, "Record the reviewer's report of an open decision or of a note on a waiting person"),
    (CONFIRM, "next to the second verdict."),
    (CONFIRM, "2. Compare the recorded second verdicts with the items sent to confirm."),
    (CONFIRM, "An item with no second verdict, or whose reviewer says it did not read it, gets one re-check"),
    (
        CONFIRM,
        "by a new `code-reviewer` that took part in neither `check` nor the first `confirm` round and is not shown the first verdict or the evidence. If that gives no verdict either,",
    ),
    (
        CONFIRM,
        "If that gives no verdict either, record the second verdict as `DECISION` with the reason `no verdict after a re-check`.",
    ),
    (
        CONFIRM,
        "3. A second verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took part in neither `check` nor the first `confirm` round and is not shown the first verdict or the evidence.",
    ),
    (
        CONFIRM,
        "If that again gives a verdict without evidence, record the second verdict as `DECISION` with the reason `no evidence after a re-check`.",
    ),
    (
        CONFIRM,
        "An item gets at most one re-check, whatever its cause, a missing second verdict or a second verdict without evidence.",
    ),
    (
        CONFIRM,
        "A re-check that again returns no verdict or no evidence makes the second verdict `DECISION`, and there is never a second re-check.",
    ),
    (
        CONFIRM,
        "The re-check reviewer is a new `code-reviewer` with the same briefing and constraints as the first `confirm` round, for that item only, and is not shown the first verdict, so that its answer is independent.",
    ),
    (
        CONFIRM,
        "The reason of that `DECISION` names the outcome of the re-check, whatever the cause of the re-check: `no verdict after a re-check` when the re-check gave no verdict, `no evidence after a re-check` when it gave a verdict without evidence.",
    ),
    (CONFIRM, "4. If both verdicts are the same closing verdict, the item is proposed for closing."),
    (CONFIRM, "5. If the verdicts differ in any way, the item is collected for the end."),
    (CONFIRM, "Record it as collected in `verdicts.md` right away,"),
    (CONFIRM, "with the reason that the verdicts differ."),
    (CONFIRM, "6. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself."),
    (CONFIRM, "Resolve no inbox entry in this run."),
    (CONFIRM, "You do not write files, by instruction: return the verdicts as your result."),
    (CONFIRM, "Begin your result with what you read: the files, commits and item files you opened."),
    (
        CONFIRM,
        "Decide every item yourself from the item file and the code; give evidence for every claim, and where you have none, say so in the verdict instead of turning the claim into `DECISION`.",
    ),
    (
        APPLY_MANIFEST,
        "Carries out the clear closes, goes through the collected items with the human, carries out their answers, lets the human assign epics and milestones and writes the report.",
    ),
    (APPLY_MANIFEST, "The orchestrator does all of it directly;"),
    (APPLY_MANIFEST, "the phase has no team."),
    (APPLY_MANIFEST, "An item is closed without asking only when all of these hold:"),
    (APPLY_MANIFEST, "- both checkers gave the same closing verdict, `DONE` or `SUPERSEDED`;"),
    (APPLY_MANIFEST, "- the item has no open human decision and no note that it waits for a person;"),
    (APPLY_MANIFEST, "- no open run is bound to the item"),
    (APPLY_MANIFEST, "its state is not `resolved`"),
    (APPLY_MANIFEST, "waits for the human's acceptance;"),
    (
        APPLY_MANIFEST,
        "- for an epic, it has at least one child and every child is `done` or `wont-do`, counting the closes of this run.",
    ),
    (APPLY_MANIFEST, "Which items count as waiting for a person is judged from the item text."),
    (APPLY_MANIFEST, "A doubtful case is collected, not closed."),
    (
        APPLY_MANIFEST,
        "Every other item with a closing or a `DECISION` verdict is collected for the end and decided by the human.",
    ),
    (APPLY_MANIFEST, "An item with the verdict `PARTLY` or `CURRENT` leads to no state or text write"),
    (APPLY_MANIFEST, "its state and text stay unchanged"),
    (APPLY_MANIFEST, "and it appears in the report."),
    (
        APPLY_MANIFEST,
        "The one exception is a note appended with `ccpr item note`, written only on the human's answer in `walk-through`:",
    ),
    (
        APPLY_MANIFEST,
        "the walk-through offers it for the remaining points of a `PARTLY` item and as a fourth choice for a collected item.",
    ),
    (APPLY_MANIFEST, "The existing text of the item stays in front of the note."),
    (APPLY_MANIFEST, "Its epic or milestone changes only on the human's answer in `assign`."),
    (
        APPLY_MANIFEST,
        "After the walk-through, `assign` finds the open items without an epic, under a closed epic, without a milestone and in a released milestone, and lets the human assign them.",
    ),
    (APPLY_MANIFEST, "It writes an epic or a milestone only on the human's answer."),
    (APPLY_MANIFEST, "The automatic close in `close-clear` writes the state only."),
    (APPLY_MANIFEST, "Items that are not epics are closed first, then the epics,"),
    (APPLY_MANIFEST, "an epic sees the closes of its children."),
    (APPLY_MANIFEST, "The walk-through takes the collected items in the same order."),
    (APPLY_MANIFEST, "It skips a collected item that already has an answer recorded in `verdicts.md`."),
    (APPLY_MANIFEST, "The human confirmed that every collected item was decided by them, or that none was collected"),
    (CLOSE_CLEAR, "Close the clear items."),
    (CLOSE_CLEAR, "Performed by the orchestrator directly."),
    (CLOSE_CLEAR, "1. Read `verdicts.md` in `<scratch>/<run>-backlog/` (the directory the `collect` step created)."),
    (CLOSE_CLEAR, "If the file is gone, for example in a new session, stop and tell the human"),
    (CLOSE_CLEAR, "that they can end the run with `ccpr runs abandon <run> --reason <why>`"),
    (CLOSE_CLEAR, "and then start `backlog-review` again with `ccpr runs start backlog-review`,"),
    (CLOSE_CLEAR, "and that the new start needs an empty inbox"),
    (CLOSE_CLEAR, "so findings filed during this run go through inbox triage first."),
    (CLOSE_CLEAR, "Do not guess the verdicts and do not check the items again."),
    (CLOSE_CLEAR, "Closes already made stay closed after `ccpr runs abandon`;"),
    (CLOSE_CLEAR, "tell the human which of them you still know."),
    (CLOSE_CLEAR, "2. Run `ccpr item list --json` now"),
    (CLOSE_CLEAR, "not from the item files of the `collect` step, which may be hours old."),
    (CLOSE_CLEAR, "If the fresh listing fails,"),
    (CLOSE_CLEAR, "stop before any write,"),
    (CLOSE_CLEAR, "show the human the message"),
    (CLOSE_CLEAR, "and run step 2 again after the repair."),
    (CLOSE_CLEAR, "For a message that names an item (`has no ccpr mapping` or `has more than one value in`),"),
    (CLOSE_CLEAR, "the repair is the one in step 1 of `collect`."),
    (CLOSE_CLEAR, "A repair in `ccpr.config.yml` needs no abandon of the run here,"),
    (CLOSE_CLEAR, "because this phase is not read-only,"),
    (CLOSE_CLEAR, "so unlike in `collect` no new start is needed."),
    (CLOSE_CLEAR, "This fresh listing is the source of the item text, of the state `resolved` check"),
    (CLOSE_CLEAR, "and of the state each item has before this run closes it."),
    (CLOSE_CLEAR, "Then take each item by the rows of this table that fit."),
    (CLOSE_CLEAR, "Rows 1 to 3 are about the previous state, rows 4 to 7 about the action,"),
    (CLOSE_CLEAR, "and an item can fit one row of each."),
    (
        CLOSE_CLEAR,
        "Rows 2 and 3 apply to every item the `collect` step kept, whether it is proposed for closing or not.",
    ),
    (
        CLOSE_CLEAR,
        "A recorded action is a close, `no write, already <state>`, `no write, state could not be read` or a collected record, not the previous state and not a verdict.",
    ),
    (
        CLOSE_CLEAR,
        "The collected record is the record that an item is collected, not the answer the human gave in `walk-through`.",
    ),
    (
        CLOSE_CLEAR,
        "| Row | What `verdicts.md` already records for the item in this run | What the fresh listing shows | What this step does and records |",
    ),
    (
        CLOSE_CLEAR,
        "| 1 | A previous state | Any | Nothing is overwritten: the previous state stays when step 2 runs again. |",
    ),
    (
        CLOSE_CLEAR,
        "| 2 | No previous state | The item, with its state | Record that state in `verdicts.md` as its previous state. |",
    ),
    (
        CLOSE_CLEAR,
        "| 3 | No previous state | A kept item that is missing from the fresh listing and so has no state there | Record its previous state in `verdicts.md` as `unknown`. If the item is proposed for closing, row 5 also applies; if it is not proposed for closing, this step writes and records nothing more for it. |",
    ),
    (
        CLOSE_CLEAR,
        "| 4 | An action | Any | Nothing is overwritten: the action stays when step 2 runs again, also in a new session that finds `verdicts.md`. |",
    ),
    (
        CLOSE_CLEAR,
        "| 5 | No action | An item proposed for closing that is missing from the fresh listing | Collect it, recorded as collected in `verdicts.md` with the reason that it is missing from the fresh listing, and do not close it. |",
    ),
    (
        CLOSE_CLEAR,
        "| 6 | No action | An item proposed for closing that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do` | Write nothing and propose it no longer. Record in `verdicts.md` the action `no write, already <state>` for it. The item is not collected. |",
    ),
    (
        CLOSE_CLEAR,
        "| 7 | No action | An item not proposed for closing (verdict `PARTLY` or `CURRENT`) that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do` | Write nothing. Record in `verdicts.md` the action `no write, already <state>` for it, as in row 6. |",
    ),
    (CLOSE_CLEAR, "3. Take the items still proposed for closing."),
    (CLOSE_CLEAR, "For each remaining item, check the conditions of 'What is clear' in this phase's manifest"),
    (CLOSE_CLEAR, "the open decision and the waiting note in the item text"),
    (CLOSE_CLEAR, "(read from the fresh listing of step 2, not from the item files of `collect`),"),
    (CLOSE_CLEAR, "the open runs in `ccpr runs --json`, and the state `resolved` in the fresh listing."),
    (
        CLOSE_CLEAR,
        "An item that fails a condition, or where you are in doubt, is collected; record it as collected in `verdicts.md` right away, with the condition it failed.",
    ),
    (CLOSE_CLEAR, "4. Of the items still proposed after step 3, close those that are not epics first."),
    (
        CLOSE_CLEAR,
        "Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`.",
    ),
    (
        CLOSE_CLEAR,
        "Right after each close, record it in `verdicts.md`: the item and the action `closed as done` or `closed as wont-do`.",
    ),
    (CLOSE_CLEAR, "5. Then take the epics still proposed, after step 4,"),
    (CLOSE_CLEAR, "and read the children's states of each with `ccpr item list --epic <id> --json`."),
    (
        CLOSE_CLEAR,
        "An epic with at least one child and every child `done` or `wont-do` is closed the same way as in step 4,",
    ),
    (CLOSE_CLEAR, "and the close is recorded in `verdicts.md` as in step 4."),
    (CLOSE_CLEAR, "An epic with no children is collected, not closed;"),
    (CLOSE_CLEAR, "record it as collected in `verdicts.md` right away, with the reason `no children`."),
    (CLOSE_CLEAR, "If that listing fails for an epic, the epic is collected, not closed;"),
    (
        CLOSE_CLEAR,
        "record it as collected in `verdicts.md` right away, with the reason that its children could not be listed.",
    ),
    (
        CLOSE_CLEAR,
        "Any other epic is collected; record it as collected in `verdicts.md` right away, with the condition it failed.",
    ),
    (CLOSE_CLEAR, "6. A close that fails is reported to the human and the item is collected;"),
    (CLOSE_CLEAR, "record it as collected in `verdicts.md`."),
    (CLOSE_CLEAR, "Do not retry it."),
    (CLOSE_CLEAR, "Close an item only when every condition of 'What is clear' in this phase's manifest holds."),
    (CLOSE_CLEAR, "Write nothing for an item with the verdict `PARTLY` or `CURRENT`;"),
    (CLOSE_CLEAR, "a note on a `PARTLY` item is offered only in `walk-through`."),
    (CLOSE_CLEAR, "Write the state only; never an epic or a milestone."),
    (CLOSE_CLEAR, "Resolve no inbox entry in this run."),
    (WALK_THROUGH, "Go through the collected items with the human."),
    (WALK_THROUGH, "Performed by the orchestrator directly."),
    (WALK_THROUGH, "Read the verdicts from `verdicts.md` as `close-clear` does;"),
    (WALK_THROUGH, "if the file is gone, stop and tell the human as step 1 of `close-clear` says."),
    (WALK_THROUGH, "The collected items are the ones"),
    (WALK_THROUGH, "that `check`, `confirm` and `close-clear` recorded as collected in `verdicts.md`."),
    (
        WALK_THROUGH,
        "A collected item has an answer when this step has recorded the human's decision for it in `verdicts.md`:",
    ),
    (WALK_THROUGH, "a close, leaving it unchanged, `left open, note appended` or a failed write."),
    (
        WALK_THROUGH,
        "The collected record is not an answer, and neither are `no write, already <state>` and `no write, state could not be read`.",
    ),
    (WALK_THROUGH, "1. If no item is collected, say so and go on to step 6."),
    (WALK_THROUGH, "2. Show the collected items one at a time"),
    (
        WALK_THROUGH,
        "Skip, without showing or asking, a collected item that already has an answer recorded in `verdicts.md`:",
    ),
    (WALK_THROUGH, "write nothing and record nothing for it."),
    (WALK_THROUGH, "Take the items that are not epics first, then the epics,"),
    (WALK_THROUGH, "so that an epic is shown after the closes of its children."),
    (
        WALK_THROUGH,
        "For an epic, also show its children with their current states from `ccpr item list --epic <id> --json`.",
    ),
    (WALK_THROUGH, "If that listing fails, show the human the message and ask them to repair it."),
    (WALK_THROUGH, "After the repair, run the listing again."),
    (WALK_THROUGH, "The question on that epic is asked only after the listing succeeds."),
    (WALK_THROUGH, "If the human declines to repair it, the epic stays unchanged"),
    (WALK_THROUGH, "and that is recorded in `verdicts.md`."),
    (WALK_THROUGH, "the id, the title, both verdicts with their evidence"),
    (WALK_THROUGH, "why it was collected."),
    (WALK_THROUGH, "Right before the question on an item, read its current state with `ccpr item show <id> --json`;"),
    (WALK_THROUGH, "the state is `fields.state`."),
    (WALK_THROUGH, "This applies to epics too."),
    (WALK_THROUGH, "If that read fails, also when the item no longer exists, show the human the message"),
    (WALK_THROUGH, "and offer no choice for that item: it stays unchanged."),
    (WALK_THROUGH, "Record the action `no write, state could not be read` in `verdicts.md`."),
    (WALK_THROUGH, "If the state is `done` or `wont-do`, a person closed the item during the run:"),
    (WALK_THROUGH, "tell the human, offer no choice and write nothing,"),
    (
        WALK_THROUGH,
        "and record the action `no write, already <state>` in `verdicts.md`, as `close-clear` does for such an item.",
    ),
    (WALK_THROUGH, "With any other state, ask the question on the item."),
    (WALK_THROUGH, "Offer the choices as an interactive selection"),
    (WALK_THROUGH, "close as `done`, close as `wont-do`, leave it unchanged, or leave it open and append a note."),
    (WALK_THROUGH, "For the answer to append a note, word the note from what the review found:"),
    (WALK_THROUGH, "the points that remain, the parts that are superseded and the decision the item waits for."),
    (WALK_THROUGH, "Show the human the exact text of the note before anything is written."),
    (WALK_THROUGH, 'Write it with `ccpr item note <id> "<text>"` only when the human confirms that text.'),
    (WALK_THROUGH, "If the human does not confirm it, nothing is written and the item stays unchanged."),
    (WALK_THROUGH, "A written note is recorded as the action `left open, note appended`."),
    (
        WALK_THROUGH,
        "6. Then take the items whose final verdict (the second verdict, else the first) is `PARTLY` and that have no action recorded in `verdicts.md` besides the collected record.",
    ),
    (WALK_THROUGH, "An item is offered a note only if it was in the fresh listing of `close-clear` and is still open."),
    (
        WALK_THROUGH,
        "An item whose previous state in `verdicts.md` is `unknown` was missing from that listing (step 2, row 3 of `close-clear`):",
    ),
    (WALK_THROUGH, "tell the human it is missing, offer no note, write nothing and record nothing;"),
    (WALK_THROUGH, "the report then shows it with `no state or text write`."),
    (WALK_THROUGH, "For every other item, read its current state as in step 2 before offering."),
    (
        WALK_THROUGH,
        "If the read fails, show the message, offer no note, write nothing and record the action `no write, state could not be read` in `verdicts.md`, as in step 2.",
    ),
    (
        WALK_THROUGH,
        "If the state is `done` or `wont-do`, offer no note, write nothing and record the action `no write, already <state>`.",
    ),
    (
        WALK_THROUGH,
        "Show each item that is still offered a note with the points that remain from its evidence and offer to append them as a note.",
    ),
    (WALK_THROUGH, "Word, show and write the note as in step 3, only on the human's answer."),
    (WALK_THROUGH, "Without an answer nothing is written and nothing is recorded."),
    (WALK_THROUGH, "A note write that fails is reported and recorded as a failure, as in step 4."),
    (WALK_THROUGH, "Write a note only after the human confirmed its exact text."),
    (WALK_THROUGH, "3. Carry out the answer with `ccpr item set <id> --state done` or `--state wont-do`."),
    (WALK_THROUGH, "Leaving it unchanged writes nothing."),
    (WALK_THROUGH, "4. A write that fails is reported to the human."),
    (WALK_THROUGH, "Do not retry it."),
    (WALK_THROUGH, "5. Right after carrying out each answer, record it in `verdicts.md` with the result of the write;"),
    (WALK_THROUGH, "an answer that leaves the item unchanged is recorded too."),
    (WALK_THROUGH, "The report reads the actions from there."),
    (WALK_THROUGH, "The human decides every collected item; never decide for them."),
    (WALK_THROUGH, "Resolve no inbox entry in this run."),
    (ASSIGN, "Write an epic or a milestone only on the human's answer; the human decides, you only propose."),
    (ASSIGN, "Resolve no inbox entry in this run."),
    (ASSIGN, "Find the open items with a missing or stale epic or milestone and let the human assign them."),
    (ASSIGN, "Performed by the orchestrator directly."),
    (ASSIGN, "This step comes after `walk-through`, so items closed there are not asked about."),
    (
        ASSIGN,
        "Read the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says.",
    ),
    (ASSIGN, "1. Run `ccpr item list --json` and `ccpr milestone list --json` now."),
    (ASSIGN, "If either fails, tell the human its message,"),
    (ASSIGN, "write nothing in this step,"),
    (ASSIGN, "record in `verdicts.md` that the check did not run,"),
    (ASSIGN, "and go on to the `report` step."),
    (ASSIGN, "2. Among the items whose state is not `done` or `wont-do`, find these four cases."),
    (ASSIGN, "An item can be in several."),
    (ASSIGN, "Record them in `verdicts.md`."),
    (ASSIGN, "Record each item together with its current value of the field:"),
    (ASSIGN, "`parent` for the two epic cases, `milestone` for the two milestone cases."),
    (ASSIGN, "An empty current value is recorded as `none`."),
    (ASSIGN, "- **Without an epic**: the type is not `epic` and `parent` is empty."),
    (ASSIGN, "- **Under a closed epic**: `parent` is an item with the state `done` or `wont-do`."),
    (ASSIGN, "A parent that is missing from the listing is not this case."),
    (ASSIGN, "- **Without a milestone**: the type is not `epic` and `milestone` is empty."),
    (ASSIGN, "- **In a released milestone**: `milestone` is a name with `released: true`; epics count."),
    (ASSIGN, "A name that is missing from the milestone list is not this case."),
    (ASSIGN, "Read `backlog_review.ask_without_milestone` from `ccpr.config.yml`; an absent key counts as `true`."),
    (ASSIGN, "When it is `false`, the case **Without a milestone** is not looked for and nothing is asked about it;"),
    (
        ASSIGN,
        "record in `verdicts.md` for that case `switched off: backlog_review.ask_without_milestone is false`.",
    ),
    (
        ASSIGN,
        "The cases **In a released milestone**, **Without an epic** and **Under a closed epic** are checked as before.",
    ),
    (
        ASSIGN,
        "3. What is on offer: the open epics, which are the items of type `epic` whose state is not `done` or `wont-do`, and the unreleased milestones.",
    ),
    (
        ASSIGN,
        "`ccpr item set --milestone` also accepts a released milestone, so only this text keeps one off the offer.",
    ),
    (ASSIGN, "A case with no value on offer, or with no items, asks nothing."),
    (ASSIGN, "A project with neither an open epic nor an unreleased milestone is asked nothing."),
    (ASSIGN, "Record in `verdicts.md` for each case with items that was not offered `not offered: <reason>`,"),
    (ASSIGN, "the reason being no open epic or no unreleased milestone."),
    (ASSIGN, "4. Ask one question per case, with one overall list for the case."),
    (ASSIGN, "Print the full list of the case as text first, then ask."),
    (ASSIGN, "Offer the choices as an interactive selection; you propose, the human decides."),
    (ASSIGN, "- For a milestone case, group the list by epic; items without an epic form their own group."),
    (ASSIGN, "The choices are: all unchanged, all to one named milestone, or split up."),
    (ASSIGN, "The human names the milestone as free text, and the question lists the unreleased names."),
    (ASSIGN, "The selection holds the three choices."),
    (ASSIGN, "- For an epic case, group the items by the epic you propose and ask one question per group."),
    (ASSIGN, "The choices are: all to the proposed epic, all unchanged, or split up."),
    (ASSIGN, "Items you have no proposal for form their own group,"),
    (ASSIGN, "and its choices are: all to one named epic, all unchanged, or split up."),
    (ASSIGN, "The human names the epic as free text, and the question lists the open epics."),
    (ASSIGN, "- Splitting up goes per case."),
    (ASSIGN, "In an epic case, splitting a group goes item by item."),
    (
        ASSIGN,
        "In a milestone case, it continues by current epic, and goes item by item only when the human asks for it.",
    ),
    (
        ASSIGN,
        '5. Carry out the answer with `ccpr item set <id> --parent <id>` or `ccpr item set <id> --milestone "<name>"`.',
    ),
    (ASSIGN, "A write that fails is reported to the human."),
    (ASSIGN, "Do not retry it."),
    (ASSIGN, "Go on with the next item."),
    (
        ASSIGN,
        "Right after each write, record in `verdicts.md` the item, the field, the previous value, the new value and the result;",
    ),
    (ASSIGN, "an answer that leaves the items unchanged is recorded too."),
    (REPORT, "Write `.ccpr-docs/reviews/<run>-backlog.md` (the run id is `ccpr status --json`'s `run` field)."),
    (REPORT, "Performed by the orchestrator directly."),
    (REPORT, "Take the verdicts from `verdicts.md` as `close-clear` does;"),
    (REPORT, "if the file is gone, stop and tell the human as step 1 of `close-clear` says."),
    (REPORT, "1. Write one table row for every checked item"),
    (REPORT, "the id, both verdicts, the evidence, the previous state and the action."),
    (REPORT, "An item that was not checked a second time has `none` in place of the second verdict."),
    (REPORT, "The previous state is the state `close-clear` recorded in `verdicts.md` from its fresh listing."),
    (REPORT, "Take the action of each row from `verdicts.md` too, where `close-clear` and `walk-through` recorded it."),
    (REPORT, "An item whose final verdict (the second verdict, else the first) is `PARTLY` or `CURRENT`"),
    (REPORT, "and that has no action recorded in `verdicts.md`"),
    (REPORT, "gets `no state or text write`;"),
    (REPORT, "an item collected for differing verdicts keeps the action the walk-through recorded."),
    (REPORT, "An item with more than one recorded action takes the last one that wrote something, a state or a note;"),
    (REPORT, "`no write, already <state>` and `no write, state could not be read` never replace an earlier write,"),
    (REPORT, "and the collected record is not an action of the row."),
    (
        REPORT,
        "The action of a close, also of a close from `walk-through`, names the previous state, as in `closed as done, was resolved`.",
    ),
    (REPORT, "A close of an item whose previous state is `unknown`"),
    (REPORT, "reads `closed as done, was unknown`."),
    (
        REPORT,
        "The action is `closed as done`, `closed as wont-do`, `no state or text write` for `PARTLY` and `CURRENT` without a recorded action,",
    ),
    (
        REPORT,
        "The action column records only what the verdict led to: a state write, a note or no write; an epic or milestone change of the item stands in its own section below.",
    ),
    (REPORT, "`no write, already <state>` for an item a person closed during the run,"),
    (REPORT, "what the human decided for a collected item."),
    (REPORT, "`left open, note appended` for an item whose note `walk-through` wrote,"),
    (REPORT, "`no write, state could not be read` for an item whose current state `walk-through` could not read,"),
    (
        REPORT,
        "Undo a `left open, note appended` row by editing the item body and removing the appended entry, the last dated line,",
    ),
    (REPORT, "for example with `ccpr item set <id> --body-file <file>`."),
    (REPORT, "For `PARTLY`, the evidence names the points that remain."),
    (REPORT, "For a verdict recorded as `DECISION` because it got no verdict or no evidence after a re-check,"),
    (REPORT, "in `check` or in `confirm`,"),
    (REPORT, "the evidence names that reason."),
    (REPORT, "2. Write the rows so that every automatic close can be read and undone with `ccpr item set --state`."),
    (
        REPORT,
        "3. After the table, write four sections, always present, in this order, with exactly these headings: `## Without an epic`, `## Under a closed epic`, `## Without a milestone` and `## In a released milestone`.",
    ),
    (REPORT, "Take the cases and the actions from `verdicts.md`, where `assign` recorded them."),
    (REPORT, "- Write one row per item: the id, the previous value and the action."),
    (REPORT, "The action is `set to <value>, was <previous>`, `left unchanged`, `not offered`, or the failed write."),
    (REPORT, "- A case without items says `none`."),
    (REPORT, "A case whose check did not run says `not checked`."),
    (
        REPORT,
        "- A case that `verdicts.md` records as `switched off: backlog_review.ask_without_milestone is false` has no item rows;",
    ),
    (
        REPORT,
        "its section is one sentence that says the case is switched off by `backlog_review.ask_without_milestone`.",
    ),
    (
        REPORT,
        '- Name the undo for `set to` rows only: `ccpr item set <id> --parent <previous>` or `ccpr item set <id> --milestone "<previous>"`,',
    ),
    (
        REPORT,
        "and `ccpr item set <id> --clear-parent` or `ccpr item set <id> --clear-milestone` where the previous value was none.",
    ),
    (REPORT, "The previous value of a `left unchanged` row is the current value that `assign` recorded with the item."),
    (
        REPORT,
        "- A case that was not offered says why in one sentence, taken from the `not offered: <reason>` that `assign` recorded in `verdicts.md`.",
    ),
    (REPORT, "It still gets one row per item,"),
    (REPORT, "with the action `not offered`,"),
    (REPORT, "next to that sentence."),
    (REPORT, "The previous value of a `not offered` row is the current value that `assign` recorded with the item."),
    (REPORT, "Use `left unchanged` only for an answer that left the items unchanged."),
    (REPORT, "4. Search the report for addresses, hostnames, ports, tokens and logins."),
    (REPORT, "Remove each hit before the report is committed."),
    (REPORT, "Name items by id and repository files by repository-relative path."),
    (
        REPORT,
        "Before the report is committed, check it for addresses, hostnames, ports, tokens and logins, and remove what you find.",
    ),
]


def _normalised(relative):
    return " ".join((data_root() / relative).read_text(encoding="utf-8").split())


@pytest.mark.parametrize(
    "claim", TEXT_CLAIMS, ids=[f"{i:03d}-{c[0].rsplit('/', 1)[-1]}" for i, c in enumerate(TEXT_CLAIMS)]
)
def test_backlog_review_text_claim(claim):
    relative, phrase = claim

    assert _normalised(relative).count(phrase) == 1


def test_no_shipped_text_says_no_evidenced_verdict_for_a_re_check_that_again_gave_a_verdict_without_evidence():
    page = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "recipes" / "backlog-review.md"
    texts = [_normalised(relative) for relative in (CHECK, CONFIRM, CHECK_MANIFEST)]
    texts.append(" ".join(page.read_text(encoding="utf-8").split()))

    assert all("no evidenced verdict" not in text for text in texts)


def test_check_names_no_directory_of_this_phase_for_the_verdicts():
    assert "directory of this phase" not in _normalised(CHECK)


def test_collect_asks_git_for_no_commit_of_other_branches():
    assert "git log --all" not in _normalised(COLLECT)


def test_no_batch_size_is_left_to_an_adjective():
    for relative in (COLLECT, CONFIRM, CHECK_MANIFEST):
        assert "small enough" not in _normalised(relative)


def test_assign_step_1_names_the_report_step_and_not_the_next_step():
    step_1 = _step(ASSIGN, 1)

    assert step_1.endswith("and go on to the `report` step.")
    assert "next step" not in step_1


def test_close_clear_reads_no_children_with_item_show():
    assert "item show" not in _normalised(CLOSE_CLEAR)


def _step(relative, number):
    """The text of one numbered step: from `<number>. ` up to the next step number, normalised."""
    text = _normalised(relative)
    start = text.index(f" {number}. ") + 1
    end = text.index(f" {number + 1}. ", start)
    return text[start:end]


def test_close_clear_checks_an_epics_children_in_step_5_and_not_in_step_3():
    step_3 = _step(CLOSE_CLEAR, 3)
    step_5 = _step(CLOSE_CLEAR, 5)

    assert step_3.startswith("3. Take the items still proposed for closing.")
    assert "--epic" not in step_3
    assert "children" not in step_3
    assert step_5.startswith("5. Then take the epics")
    assert "`ccpr item list --epic <id> --json`" in step_5


def test_close_clear_collects_an_epic_whose_children_cannot_be_listed_in_step_5():
    step_5 = _step(CLOSE_CLEAR, 5)

    assert "If that listing fails for an epic, the epic is collected, not closed;" in step_5
    assert "with the reason that its children could not be listed." in step_5


def _resume_row(number):
    """The four cells of one row of the resume table in step 2 of `close-clear`."""
    step_2 = _step(CLOSE_CLEAR, 2)
    start = step_2.index(f"| {number} | ") + len(f"| {number} | ")
    following = step_2.find(f"| {number + 1} | ", start)
    end = following if following != -1 else len(step_2)
    return step_2[start:end].rstrip(" |").split(" | ")


def test_close_clear_step_2_has_a_resume_table_with_seven_rows_in_order():
    step_2 = _step(CLOSE_CLEAR, 2)
    positions = [step_2.index(f"| {number} | ") for number in range(1, 8)]

    assert positions == sorted(positions)
    assert "| 8 | " not in step_2
    assert all(len(_resume_row(number)) == 3 for number in range(1, 7))


def test_close_clear_step_2_does_not_overwrite_a_recorded_previous_state_in_row_1():
    recorded, listing, does = _resume_row(1)

    assert (recorded, listing) == ("A previous state", "Any")
    assert does == "Nothing is overwritten: the previous state stays when step 2 runs again."


def test_close_clear_step_2_records_the_state_of_the_fresh_listing_as_previous_state_in_row_2():
    recorded, listing, does = _resume_row(2)

    assert (recorded, listing) == ("No previous state", "The item, with its state")
    assert does == "Record that state in `verdicts.md` as its previous state."


def test_close_clear_step_2_records_unknown_for_a_kept_item_missing_from_the_listing_in_row_3():
    recorded, listing, does = _resume_row(3)

    assert recorded == "No previous state"
    assert listing.startswith("A kept item that is missing from the fresh listing")
    assert does.startswith("Record its previous state in `verdicts.md` as `unknown`.")


def test_close_clear_step_2_does_not_overwrite_a_recorded_action_when_it_runs_again_in_row_4():
    recorded, listing, does = _resume_row(4)

    assert (recorded, listing) == ("An action", "Any")
    assert "the action stays when step 2 runs again, also in a new session that finds `verdicts.md`." in does


def test_close_clear_step_2_names_what_counts_as_a_recorded_action_before_the_table():
    step_2 = _step(CLOSE_CLEAR, 2)
    definition = "A recorded action is a close, `no write, already <state>`, `no write, state could not be read` or a collected record, not the previous state and not a verdict."

    assert step_2.index(definition) < step_2.index("| Row | ")


def test_close_clear_step_2_applies_the_missing_and_person_closed_rows_only_to_an_item_without_a_recorded_action():
    assert _resume_row(5)[0] == "No action"
    assert _resume_row(6)[0] == "No action"


def test_close_clear_step_2_collects_a_proposed_item_missing_from_the_listing_in_row_5():
    _, listing, does = _resume_row(5)

    assert listing == "An item proposed for closing that is missing from the fresh listing"
    assert does.startswith("Collect it, recorded as collected in `verdicts.md` with the reason that it is missing")
    assert does.endswith("and do not close it.")


def test_close_clear_step_2_writes_nothing_for_an_item_a_person_closed_in_row_6():
    _, listing, does = _resume_row(6)

    assert "a person closed during the run" in listing
    assert "shows it as `done` or `wont-do`" in listing
    assert does.startswith("Write nothing and propose it no longer.")
    assert "the action `no write, already <state>`" in does
    assert does.endswith("The item is not collected.")


def test_close_clear_step_2_applies_rows_2_and_3_to_every_kept_item_and_adds_nothing_for_a_missing_unproposed_one():
    step_2 = _step(CLOSE_CLEAR, 2)

    assert (
        "Rows 2 and 3 apply to every item the `collect` step kept, whether it is proposed for closing or not." in step_2
    )
    does = _resume_row(3)[2]
    assert "If the item is proposed for closing, row 5 also applies;" in does
    assert does.endswith("if it is not proposed for closing, this step writes and records nothing more for it.")


def test_close_clear_step_2_writes_nothing_for_an_unproposed_item_a_person_closed_in_row_7():
    recorded, listing, does = _resume_row(7)

    assert recorded == "No action"
    assert listing.startswith("An item not proposed for closing (verdict `PARTLY` or `CURRENT`)")
    assert "that a person closed during the run" in listing
    assert listing.endswith("shows it as `done` or `wont-do`")
    assert does.startswith("Write nothing.")
    assert "the action `no write, already <state>` for it," in does
    assert does.endswith("as in row 6.")


def test_report_step_1_does_not_claim_that_every_action_means_no_write():
    step_1 = _step(REPORT, 1)

    assert "The action column records only what the verdict led to: a state write, a note or no write;" in step_1
    assert "That action says only" not in step_1


def test_close_clear_step_3_does_not_take_an_item_with_a_recorded_action_again():
    step_3 = _step(CLOSE_CLEAR, 3)

    assert (
        "An item that already has an action recorded in `verdicts.md` in this run (row 4 of the table in step 2) "
        "is not taken again in steps 3 to 5, so no second collected record is written for it."
    ) in step_3
    assert (
        "A close that failed in step 6 is not tried again here; the walk-through takes the item to the human." in step_3
    )
    assert "not retried" not in step_3
    assert step_3.index("is not taken again") < step_3.index("For each remaining item, check the conditions")


def test_collect_names_the_all_items_file_in_step_4_and_the_evidence_goes_into_the_item_file_in_step_5():
    assert "named `all-items.md`" in _step(COLLECT, 4)
    assert "into the item's file" in _step(COLLECT, 5)
    assert "`all-items.md`" not in _step(COLLECT, 5)


def test_walk_through_step_2_asks_for_the_repair_reruns_the_listing_and_records_unchanged_on_decline():
    step_2 = _step(WALK_THROUGH, 2)

    assert "show the human the message and ask them to repair it. After the repair, run the listing again." in step_2
    assert (
        "If the human declines to repair it, the epic stays unchanged and that is recorded in `verdicts.md`." in step_2
    )


def test_walk_through_step_2_reads_the_state_before_the_choices_are_offered():
    step_2 = _step(WALK_THROUGH, 2)

    assert step_2.index("read its current state with `ccpr item show <id> --json`") < step_2.index(
        "Offer the choices as an interactive selection"
    )


def test_walk_through_step_6_reads_the_state_before_the_note_is_offered():
    text = _normalised(WALK_THROUGH)
    step_6 = text[text.index(" 6. Then take the items") :]

    assert step_6.index("read its current state as in step 2") < step_6.index("offer to append them as a note")


def _frontmatter(relative):
    return yaml.safe_load(extract_frontmatter((data_root() / relative).read_text(encoding="utf-8")).text)


@pytest.fixture(scope="module")
def backlog_review():
    resolution = resolve(data_root())
    assert not resolution.errors
    return resolution.recipes["backlog-review"]


def _phase(backlog_review, phase):
    return next(entry for entry in backlog_review.phases if entry.use == phase)


def test_backlog_review_has_no_work_item_requires_an_empty_inbox_and_has_no_dod(backlog_review):
    assert backlog_review.recipe.work_item.mode == "none"
    assert backlog_review.recipe.requires == ["inbox-empty"]
    assert backlog_review.recipe.dod is None


def test_backlog_review_phases_are_check_apply_then_the_shipped_retro(backlog_review):
    assert [entry.use for entry in backlog_review.phases] == ["backlog-check", "backlog-apply", "retro"]
    assert [entry.repeat for entry in backlog_review.phases] == [None, None, None]


def test_backlog_check_is_read_only_with_the_code_reviewer_as_its_team_and_no_exit_criteria_of_its_own(backlog_review):
    check = _phase(backlog_review, "backlog-check")

    assert list(check.team) == ["code-reviewer"]
    assert check.manifest.read_only is True
    assert check.manifest.exit == []
    assert not check.manifest.may_change
    assert list(check.manifest.outputs) == []


def test_backlog_check_steps_run_in_the_order_and_by_the_agent_the_texts_name(backlog_review):
    steps = [(step.id, step.agent) for step in _phase(backlog_review, "backlog-check").steps]

    assert steps == [("collect", "orchestrator"), ("check", "code-reviewer"), ("confirm", "code-reviewer")]


def test_backlog_apply_has_no_team_and_the_orchestrator_does_every_step(backlog_review):
    apply = _phase(backlog_review, "backlog-apply")

    assert list(apply.team) == []
    assert apply.manifest.read_only is False
    assert [(step.id, step.agent) for step in apply.steps] == [
        ("close-clear", "orchestrator"),
        ("walk-through", "orchestrator"),
        ("assign", "orchestrator"),
        ("report", "orchestrator"),
    ]


def test_backlog_apply_gate_needs_the_report_and_the_humans_confirmation(backlog_review):
    apply = _phase(backlog_review, "backlog-apply")
    artifact, manual = apply.manifest.exit

    assert (artifact.type, artifact.path) == ("artifact", ".ccpr-docs/reviews/{run}-backlog.md")
    assert manual.type == "manual"
    assert (
        manual.check == "The human confirmed that every collected item was decided by them, or that none was collected"
    )
    assert list(apply.manifest.outputs) == [".ccpr-docs/reviews/{run}-backlog.md"]


def test_only_the_report_step_writes_a_project_file_and_it_writes_the_declared_output(backlog_review):
    written = {
        (entry.use, step.id): _frontmatter(f"phases/{entry.use}/{step.id}.md").get("outputs", [])
        for entry in backlog_review.phases
        if entry.use != "retro"
        for step in entry.steps
    }

    assert {key: value for key, value in written.items() if value} == {
        ("backlog-apply", "report"): [".ccpr-docs/reviews/{run}-backlog.md"]
    }


def test_the_reviewer_steps_say_they_write_no_file_by_instruction():
    for step in ("check", "confirm"):
        constraints = _frontmatter(f"phases/backlog-check/{step}.md")["constraints"]
        assert "You do not write files, by instruction: return the verdicts as your result." in constraints


def test_the_recipe_and_phase_titles_and_the_reviewers_model_are_the_ones_the_texts_use(backlog_review):
    assert (backlog_review.recipe.id, backlog_review.recipe.version, backlog_review.recipe.title) == (
        "backlog-review",
        1,
        "Backlog review",
    )
    assert _frontmatter(CHECK_MANIFEST)["title"] == "Backlog check"
    assert _frontmatter(APPLY_MANIFEST)["title"] == "Backlog apply"
    assert _frontmatter(CHECK)["model"] == "opus"
    assert _frontmatter(CONFIRM)["model"] == "opus"
