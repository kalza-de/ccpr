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
REPORT = "phases/backlog-apply/report.md"

TEXT_CLAIMS = [
    (RECIPE, 'Checks every work item that is not `done` or `wont-do` against the current code.'),  # recipe-01-checks-every-work-item-that-is-not-done
    (RECIPE, 'Backlogs go stale: items get fixed along the way or are overtaken by later decisions.'),  # recipe-02-backlogs-go-stale-items-get-fixed-along
    (RECIPE, 'Three phases'),  # recipe-03-three-phases
    (RECIPE, '`backlog-check` gives every item a verdict, `backlog-apply` closes the clear items and goes through the rest with the human'),  # recipe-04-backlog-check-gives-every-item-a-verdict
    (RECIPE, '`retro` closes the run out (the shipped library phase, see `phases/retro/manifest.md`).'),  # recipe-05-retro-closes-the-run-out-the-shipped-lib
    (RECIPE, 'Start it by hand when the backlog may have gone stale: `ccpr runs start backlog-review`.'),  # recipe-06-start-it-by-hand-when-the-backlog-may-ha
    (RECIPE, 'Nothing in another recipe starts it.'),  # recipe-07-nothing-in-another-recipe-starts-it
    (RECIPE, '- **It starts only with an empty inbox.** The recipe declares `requires: [inbox-empty]`.'),  # recipe-08-it-starts-only-with-an-empty-inbox-the-r
    (RECIPE, '`ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`.'),  # recipe-09-ccpr-runs-start-refuses-while-an-inbox-e
    (RECIPE, 'The refusal also holds with `--at-phase`.'),  # recipe-10-the-refusal-also-holds-with-at-phase
    (RECIPE, 'The message names the open and the waiting count and `ccpr runs start inbox-triage` as the way out.'),  # recipe-11-the-message-names-the-open-and-the-waiti
    (RECIPE, 'Run the inbox triage first, then start this recipe again;'),  # recipe-12-run-the-inbox-triage-first-then-start-th
    (RECIPE, 'the engine does not chain the two.'),  # recipe-13-the-engine-does-not-chain-the-two
    (RECIPE, '- **Findings filed during the run do not block it.** Only the start checks the inbox.'),  # recipe-14-findings-filed-during-the-run-do-not-blo
    (RECIPE, '- **No inbox entry is resolved in this run.** Inbox triage does that.'),  # recipe-15-no-inbox-entry-is-resolved-in-this-run-i
    (RECIPE, '- **Clear means two checkers agree.** A second, independent `code-reviewer` checks every item proposed for closing.'),  # recipe-16-clear-means-two-checkers-agree-a-second
    (RECIPE, 'Only on agreement is the item closed without asking.'),  # recipe-17-only-on-agreement-is-the-item-closed-wit
    (RECIPE, '- **Everything unclear is collected for the end.** The human decides each collected item;'),  # recipe-18-everything-unclear-is-collected-for-the
    (RECIPE, 'the run never decides for them.'),  # recipe-19-the-run-never-decides-for-them
    (RECIPE, '- **Partly done and current items get no write at all.** Their state and text stay unchanged, so it stays clear what is to do.'),  # recipe-20-partly-done-and-current-items-get-no-wri
    (RECIPE, 'They appear in the report only.'),  # recipe-21-they-appear-in-the-report-only
    (RECIPE, '- **No work item for the run itself.** `work_item.mode'),  # recipe-22-no-work-item-for-the-run-itself-work-ite
    (RECIPE, 'none`'),  # recipe-23-none
    (RECIPE, 'the items it closes are its output, not its subject.'),  # recipe-24-the-items-it-closes-are-its-output-not-i
    (RECIPE, '`backlog-apply` writes `docs/reviews/<run>-backlog.md`, named by run id.'),  # recipe-25-backlog-apply-writes-docs-reviews-run-ba
    (RECIPE, 'It has one row per item with the verdict, the evidence, the previous state and the action'),
    (RECIPE, 'every automatic close can be read and undone with `ccpr item set --state`.'),  # recipe-27-every-automatic-close-can-be-read-and-un
    (RECIPE, 'It carries no address, hostname, port, token or login.'),  # recipe-28-it-carries-no-address-hostname-port-toke
    (RECIPE, 'Check every open work item against the current code, close the clear ones and go through the rest with the human.'),  # recipe-29-check-every-open-work-item-against-the-c
    (CHECK_MANIFEST, 'Gives every work item that is not `done` or `wont-do` a verdict against the current code.'),  # check-manifest-01-gives-every-work-item-that-is-not-done-o
    (CHECK_MANIFEST, 'The phase changes nothing in the project.'),  # check-manifest-02-the-phase-changes-nothing-in-the-project
    (CHECK_MANIFEST, '`read_only'),  # check-manifest-03-read-only
    (CHECK_MANIFEST, "true` adds the engine's `read-only` exit criterion"),  # check-manifest-04-true-adds-the-engine-s-read-only-exit-cr
    (CHECK_MANIFEST, 'fails the gate if the working tree changes during the phase.'),  # check-manifest-05-fails-the-gate-if-the-working-tree-chang
    (CHECK_MANIFEST, 'There are no further exit criteria.'),  # check-manifest-06-there-are-no-further-exit-criteria
    (CHECK_MANIFEST, '- `collect` (the orchestrator) lists the items, writes their bodies and the git evidence per item to files outside the project'),  # check-manifest-07-collect-the-orchestrator-lists-the-items
    (CHECK_MANIFEST, 'splits them into batches by topic.'),  # check-manifest-08-splits-them-into-batches-by-topic
    (CHECK_MANIFEST, '- `check` (`code-reviewer`) returns one verdict with evidence per item.'),  # check-manifest-09-check-code-reviewer-returns-one-verdict
    (CHECK_MANIFEST, 'One reviewer takes one batch, and the reviewers run in parallel.'),  # check-manifest-10-one-reviewer-takes-one-batch-and-the-rev
    (CHECK_MANIFEST, 'The orchestrator compares the verdicts with the kept items:'),
    (CHECK_MANIFEST, 'an item without a verdict gets one re-check,'),
    (CHECK_MANIFEST, 'and if that gives none it is recorded as `DECISION`.'),
    (CHECK_MANIFEST, '- `confirm` (`code-reviewer`) checks every item proposed for closing a second time, without seeing the first verdict.'),  # check-manifest-11-confirm-code-reviewer-checks-every-item
    (CHECK_MANIFEST, 'The items are split into batches'),  # check-manifest-11b-the-items-are-split-into-batches
    (CHECK_MANIFEST, 'one fresh reviewer per batch'),  # check-manifest-11d-one-fresh-reviewer-per-batch
    (CHECK_MANIFEST, 'runs in parallel'),  # check-manifest-11e-runs-in-parallel
    (CHECK_MANIFEST, 'none of which took part in `check`.'),  # check-manifest-11c-none-of-which-took-part-in-check
    (CHECK_MANIFEST, '`code-reviewer` has no shell and writes no file, by instruction.'),  # check-manifest-12-code-reviewer-has-no-shell-and-writes-no
    (CHECK_MANIFEST, 'The orchestrator therefore writes the item bodies and the git evidence'),  # check-manifest-13-the-orchestrator-therefore-writes-the-it
    (CHECK_MANIFEST, 'records the returned verdicts in a file outside the project.'),  # check-manifest-14-records-the-returned-verdicts-in-a-file
    (CHECK_MANIFEST, '| `DONE` | Fully implemented; every acceptance criterion has evidence | Close as `done` if clear |'),  # check-manifest-15-done-fully-implemented-every-acceptance
    (CHECK_MANIFEST, '| `SUPERSEDED` | Premise gone or decision overtaken; the replacing item, ADR or commit is named | Close as `wont-do` if clear |'),  # check-manifest-16-superseded-premise-gone-or-decision-over
    (CHECK_MANIFEST, '| `PARTLY` | Part is done; names which points remain | No write, report only |'),  # check-manifest-17-partly-part-is-done-names-which-points-r
    (CHECK_MANIFEST, '| `CURRENT` | Still fully valid | No write, report only |'),  # check-manifest-18-current-still-fully-valid-no-write-repor
    (CHECK_MANIFEST, '| `DECISION` | Code cannot settle it; names the decision a human must take | Collected for the end |'),  # check-manifest-19-decision-code-cannot-settle-it-names-the
    (CHECK_MANIFEST, 'A verdict without evidence for a claim counts as `DECISION`.'),  # check-manifest-20-a-verdict-without-evidence-for-a-claim-c
    (COLLECT, 'Collect the items to check.'),  # collect-01-collect-the-items-to-check
    (COLLECT, 'Performed by the orchestrator directly.'),  # collect-02-performed-by-the-orchestrator-directly
    (COLLECT, '1. Run `ccpr item list --json`.'),  # collect-03-1-run-ccpr-item-list-json
    (COLLECT, 'If it fails because no work-item provider is configured or usable, stop here and tell the human to run the `project-setup` recipe first.'),  # collect-04-if-it-fails-because-no-work-item-provide
    (COLLECT, '2. Keep every item whose state is not `done` or `wont-do`.'),  # collect-05-2-keep-every-item-whose-state-is-not-don
    (COLLECT, 'An item in state `resolved` or `in-progress` is kept too.'),  # collect-06-an-item-in-state-resolved-or-in-progress
    (COLLECT, "3. Create the directory `<scratch>/<run>-backlog/` outside the project, where `<run>` is `ccpr status --json`'s `run` field and `<scratch>` is the session's scratch directory"),  # collect-07-3-create-the-directory-scratch-run-backl
    (COLLECT, 'the system temporary directory when there is none.'),  # collect-08-the-system-temporary-directory-when-ther
    (COLLECT, 'Everything this phase writes goes there.'),  # collect-09-everything-this-phase-writes-goes-there
    (COLLECT, '4. Write one file per kept item into it'),  # collect-10-4-write-one-file-per-kept-item-into-it
    (COLLECT, 'the id, title, type, state, parent, depends_on and body from the listing.'),  # collect-11-the-id-title-type-state-parent-depends-o
    (COLLECT, '`code-reviewer` has no shell and reads these files.'),  # collect-12-code-reviewer-has-no-shell-and-reads-the
    (COLLECT, '5. Write the git evidence per item into the same file'),  # collect-13-5-write-the-git-evidence-per-item-into-t
    (COLLECT, "the commits that name the whole item id (`git log --format='%h %s' -E --grep='<id>($|[^0-9])'`,"),
    (COLLECT, 'so that `IC-25` does not match `IC-257`),'),
    (COLLECT, 'without `--all`, so that commits of unmerged branches give no evidence,'),
    (COLLECT, "for every repository path the item text names, whether it exists and its last commits (`git log -n 5 --format='%h %s' -- <path>`)."),
    (COLLECT, 'Both commands print no author name or email.'),
    (COLLECT, '6. Split the items into batches by topic'),  # collect-17-6-split-the-items-into-batches-by-topic
    (COLLECT, 'items about the same part of the code'),  # collect-18-items-about-the-same-part-of-the-code
    (COLLECT, 'under the same epic, go together.'),  # collect-19-under-the-same-epic-go-together
    (COLLECT, 'A batch holds at most 10 items;'),
    (COLLECT, 'a topic with more items is split into several batches.'),
    (COLLECT, 'Write the item bodies, the git evidence, the batches and the verdicts only to files outside the project: the phase is read-only, and a changed working tree fails its gate.'),  # collect-21-write-the-item-bodies-the-git-evidence-t
    (COLLECT, 'If no work-item provider is usable, stop and name the `project-setup` recipe to the human.'),  # collect-22-if-no-work-item-provider-is-usable-stop
    (CHECK, 'Orchestrator, before delegating this step:'),  # check-01-orchestrator-before-delegating-this-step
    (CHECK, '1. Start one `code-reviewer` per batch, all in parallel.'),
    (CHECK, 'If the item files of the `collect` step are gone, for example in a new session,'),
    (CHECK, 'stop and tell the human as step 1 of `close-clear` says.'),
    (CHECK, "2. Brief each with the project root, the paths of the item files of its batch, the verdict table of this phase's manifest and the wording of the constraints above."),  # check-03-2-brief-each-with-the-project-root-the-p
    (CHECK, 'Agent, check every item of your batch against the current code:'),  # check-04-agent-check-every-item-of-your-batch-aga
    (CHECK, '1. Read the item file'),  # check-05-1-read-the-item-file
    (CHECK, 'the code, tests and documents it names'),  # check-06-the-code-tests-and-documents-it-names
    (CHECK, 'decide each acceptance criterion from what is there.'),  # check-07-decide-each-acceptance-criterion-from-wh
    (CHECK, '2. For `DONE`, give evidence for every acceptance criterion.'),  # check-08-2-for-done-give-evidence-for-every-accep
    (CHECK, '3. For `SUPERSEDED`, name the replacing item, ADR or commit.'),  # check-09-3-for-superseded-name-the-replacing-item
    (CHECK, '4. For `PARTLY`, name the points that remain.'),  # check-10-4-for-partly-name-the-points-that-remain
    (CHECK, '5. For `DECISION`, name the decision a human must take.'),  # check-11-5-for-decision-name-the-decision-a-human
    (CHECK, '6. If the code cannot settle a claim, the verdict is `DECISION`.'),  # check-12-6-if-the-code-cannot-settle-a-claim-the
    (CHECK, '7. Report an open decision or a note in the item text that it waits for a person, whatever the verdict.'),  # check-13-7-report-an-open-decision-or-a-note-in-t
    (CHECK, 'Orchestrator, once the results come back:'),  # check-14-orchestrator-once-the-results-come-back
    (CHECK, "1. Record each verdict in `<scratch>/<run>-backlog/verdicts.md` (the directory the `collect` step created),"),
    (CHECK, "one row per item with the verdict, the evidence and the reviewer's note on a waiting person."),
    (CHECK, '2. Compare the recorded verdicts with the item list that `collect` kept.'),
    (CHECK, 'An item with no verdict, or whose reviewer says it did not read it, gets one re-check by a new `code-reviewer`.'),
    (CHECK, 'If that gives no verdict either, record the item as `DECISION` with the reason `no verdict after a re-check`.'),
    (CHECK, '3. Record a verdict without evidence for a claim as `DECISION`.'),
    (CHECK, '4. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself.'),  # check-17-3-file-an-out-of-scope-finding-a-reviewe
    (CHECK, 'Resolve no inbox entry in this run.'),  # check-18-resolve-no-inbox-entry-in-this-run
    (CHECK, 'You do not write files, by instruction: return the verdicts as your result.'),  # check-19-you-do-not-write-files-by-instruction-re
    (CHECK, 'Begin your result with what you read: the files, commits and item files you opened.'),  # check-20-begin-your-result-with-what-you-read-the
    (CHECK, 'A verdict is one of `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, and every claim in it names its evidence.'),  # check-21-a-verdict-is-one-of-done-superseded-part
    (CONFIRM, 'Orchestrator, before delegating this step:'),  # confirm-01-orchestrator-before-delegating-this-step
    (CONFIRM, '1. Take every item whose verdict in `verdicts.md` is `DONE` or `SUPERSEDED`.'),  # confirm-02-1-take-every-item-whose-verdict-in-verdi
    (CONFIRM, 'If `verdicts.md` is gone, for example in a new session,'),
    (CONFIRM, 'stop and tell the human as step 1 of `close-clear` says.'),
    (CONFIRM, 'No other item is checked a second time.'),
    (CONFIRM, '2. Split these items into batches'),  # confirm-04-2-split-these-items-into-batches
    (CONFIRM, 'of at most 10 items each.'),
    (CONFIRM, '3. Start one fresh `code-reviewer` per batch'),  # confirm-04c-3-start-one-fresh-code-reviewer-per-batch
    (CONFIRM, 'all in parallel'),  # confirm-04d-all-in-parallel
    (CONFIRM, 'none of which took part in the `check` step.'),  # confirm-04e-none-of-which-took-part-in-the-check-step
    (CONFIRM, '4. Brief each with the project root, the paths of the item files of its batch'),  # confirm-05-4-brief-each-with-the-project-root
    (CONFIRM, "the verdict table of this phase's manifest."),  # confirm-05b-the-verdict-table-of-this-phase-s-manifest
    (CONFIRM, "Do not show any of them the first verdict or the evidence of the first reviewers."),  # confirm-06-do-not-show-any-of-them-the-first-verdict
    (CONFIRM, 'Agent, give a verdict for every item of your batch, as in the `check` step'),  # confirm-07-agent-give-a-verdict-for-every-item-of
    (CONFIRM, '`DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, each with its evidence.'),  # confirm-08-done-superseded-partly-current-or-decisi
    (CONFIRM, 'Orchestrator, once the results come back:'),
    (CONFIRM, '1. Record each second verdict next to the first in `verdicts.md`.'),
    (CONFIRM, '2. Record a second verdict without evidence for a claim as `DECISION`.'),
    (CONFIRM, '3. If both verdicts are the same closing verdict, the item is proposed for closing.'),
    (CONFIRM, '4. If the verdicts differ in any way, the item is collected for the end.'),
    (CONFIRM, '5. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself.'),
    (CONFIRM, 'Resolve no inbox entry in this run.'),  # confirm-14-resolve-no-inbox-entry-in-this-run
    (CONFIRM, 'You do not write files, by instruction: return the verdicts as your result.'),  # confirm-15-you-do-not-write-files-by-instruction-re
    (CONFIRM, 'Begin your result with what you read: the files, commits and item files you opened.'),  # confirm-16-begin-your-result-with-what-you-read-the
    (CONFIRM, 'Decide every item yourself from the item file and the code; a verdict without evidence for a claim counts as `DECISION`.'),  # confirm-17-decide-every-item-yourself-from-the-item
    (APPLY_MANIFEST, 'Carries out the clear closes, goes through the collected items with the human, carries out their answers and writes the report.'),  # apply-manifest-01-carries-out-the-clear-closes-goes-throug
    (APPLY_MANIFEST, 'The orchestrator does all of it directly;'),  # apply-manifest-02-the-orchestrator-does-all-of-it-directly
    (APPLY_MANIFEST, 'the phase has no team.'),  # apply-manifest-03-the-phase-has-no-team
    (APPLY_MANIFEST, 'An item is closed without asking only when all of these hold:'),  # apply-manifest-04-an-item-is-closed-without-asking-only-wh
    (APPLY_MANIFEST, '- both checkers gave the same closing verdict, `DONE` or `SUPERSEDED`;'),  # apply-manifest-05-both-checkers-gave-the-same-closing-verd
    (APPLY_MANIFEST, '- the item has no open human decision and no note that it waits for a person;'),  # apply-manifest-06-the-item-has-no-open-human-decision-and
    (APPLY_MANIFEST, '- no open run is bound to the item'),  # apply-manifest-07-no-open-run-is-bound-to-the-item
    (APPLY_MANIFEST, 'its state is not `resolved`'),  # apply-manifest-08-its-state-is-not-resolved
    (APPLY_MANIFEST, "waits for the human's acceptance;"),  # apply-manifest-09-waits-for-the-human-s-acceptance
    (APPLY_MANIFEST, '- for an epic, every child is `done` or `wont-do`, counting the closes of this run.'),  # apply-manifest-10-for-an-epic-every-child-is-done-or-wont
    (APPLY_MANIFEST, 'Which items count as waiting for a person is judged from the item text.'),  # apply-manifest-11-which-items-count-as-waiting-for-a-perso
    (APPLY_MANIFEST, 'A doubtful case is collected, not closed.'),  # apply-manifest-12-a-doubtful-case-is-collected-not-closed
    (APPLY_MANIFEST, 'Every other item with a closing or a `DECISION` verdict is collected for the end and decided by the human.'),  # apply-manifest-13-every-other-item-with-a-closing-or-a-dec
    (APPLY_MANIFEST, 'An item with the verdict `PARTLY` or `CURRENT` gets no write'),  # apply-manifest-14-an-item-with-the-verdict-partly-or-curre
    (APPLY_MANIFEST, 'its state and text stay unchanged'),  # apply-manifest-15-its-state-and-text-stay-unchanged
    (APPLY_MANIFEST, 'it appears in the report only.'),  # apply-manifest-16-it-appears-in-the-report-only
    (APPLY_MANIFEST, 'Items that are not epics are closed first'),  # apply-manifest-17-items-that-are-not-epics-are-closed-firs
    (APPLY_MANIFEST, 'the epics'),  # apply-manifest-18-the-epics
    (APPLY_MANIFEST, 'an epic sees the closes of its children.'),
    (APPLY_MANIFEST, 'The walk-through takes the collected items in the same order.'),
    (APPLY_MANIFEST, 'The human confirmed that every collected item was decided by them, or that none was collected'),  # apply-manifest-20-the-human-confirmed-that-every-collected
    (CLOSE_CLEAR, 'Close the clear items.'),  # close-clear-01-close-the-clear-items
    (CLOSE_CLEAR, 'Performed by the orchestrator directly.'),  # close-clear-02-performed-by-the-orchestrator-directly
    (CLOSE_CLEAR, '1. Read `verdicts.md` in `<scratch>/<run>-backlog/` (the directory the `collect` step created).'),  # close-clear-03-1-read-verdicts-md-in-scratch-run-backlo
    (CLOSE_CLEAR, 'If the file is gone, for example in a new session, stop and tell the human'),  # close-clear-04-if-the-file-is-gone-for-example-in-a-new
    (CLOSE_CLEAR, 'that they can end the run with `ccpr runs abandon <run> --reason <why>`'),  # close-clear-04b-that-they-can-end-the-run-with-abandon
    (CLOSE_CLEAR, 'and then start `backlog-review` again with `ccpr runs start backlog-review`,'),  # close-clear-04c-and-then-start-backlog-review-again
    (CLOSE_CLEAR, 'and that the new start needs an empty inbox'),  # close-clear-04d-and-that-the-new-start-needs-an-empty-inbox
    (CLOSE_CLEAR, 'so findings filed during this run go through inbox triage first.'),  # close-clear-04e-so-findings-filed-during-this-run-go-through
    (CLOSE_CLEAR, 'Do not guess the verdicts and do not check the items again.'),
    (CLOSE_CLEAR, 'Closes already made stay closed after `ccpr runs abandon`;'),
    (CLOSE_CLEAR, 'tell the human which of them you still know.'),
    (CLOSE_CLEAR, '2. Run `ccpr item list --json` now'),
    (CLOSE_CLEAR, 'not from the item files of the `collect` step, which may be hours old.'),
    (CLOSE_CLEAR, 'This fresh listing is the source of the state `resolved` check'),
    (CLOSE_CLEAR, 'and of the state each item has before this run closes it.'),
    (CLOSE_CLEAR, "Record each item's state from it in `verdicts.md` as its previous state."),
    (CLOSE_CLEAR, '3. Take the items proposed for closing.'),
    (CLOSE_CLEAR, "For each, check the conditions of 'What is clear' in this phase's manifest"),  # close-clear-07-for-each-check-the-conditions-of-what-is
    (CLOSE_CLEAR, 'the open decision and the waiting note in the item text, the open runs in `ccpr runs --json`, the state `resolved` in the fresh listing,'),
    (CLOSE_CLEAR, 'and for an epic the states of its children with `ccpr item list --epic <id> --json`.'),
    (CLOSE_CLEAR, 'An item that fails a condition, or where you are in doubt, is collected;'),
    (CLOSE_CLEAR, 'record it as collected in `verdicts.md` right away, with the condition it failed.'),
    (CLOSE_CLEAR, '4. Close the items that are not epics first.'),  # close-clear-11-3-close-the-items-that-are-not-epics-fir
    (CLOSE_CLEAR, 'Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`.'),
    (CLOSE_CLEAR, 'Right after each close, record it in `verdicts.md`: the item and the action `closed as done` or `closed as wont-do`.'),
    (CLOSE_CLEAR, "5. Then check the epics against the children's states from `ccpr item list --epic <id> --json`, counting the closes of step 4"),  # close-clear-13-4-then-check-the-epics-against-the-child
    (CLOSE_CLEAR, 'close those that are clear the same way.'),  # close-clear-14-close-those-that-are-clear-the-same-way
    (CLOSE_CLEAR, '6. A close that fails is reported to the human and the item is collected;'),
    (CLOSE_CLEAR, 'record it as collected in `verdicts.md`.'),
    (CLOSE_CLEAR, 'Do not retry it.'),  # close-clear-16-do-not-retry-it
    (CLOSE_CLEAR, "Close an item only when every condition of 'What is clear' in this phase's manifest holds."),  # close-clear-17-close-an-item-only-when-every-condition
    (CLOSE_CLEAR, 'Write nothing for an item with the verdict `PARTLY` or `CURRENT`.'),  # close-clear-18-write-nothing-for-an-item-with-the-verdi
    (CLOSE_CLEAR, 'Resolve no inbox entry in this run.'),  # close-clear-19-resolve-no-inbox-entry-in-this-run
    (WALK_THROUGH, 'Go through the collected items with the human.'),  # walk-through-01-go-through-the-collected-items-with-the
    (WALK_THROUGH, 'Performed by the orchestrator directly.'),  # walk-through-02-performed-by-the-orchestrator-directly
    (WALK_THROUGH, 'Read the verdicts from `verdicts.md` as `close-clear` does;'),  # walk-through-02b-read-the-verdicts-from-verdicts-md
    (WALK_THROUGH, 'if the file is gone, stop and tell the human as step 1 of `close-clear` says.'),  # walk-through-02c-if-the-file-is-gone-stop-as-close-clear-says
    (WALK_THROUGH, '1. If no item is collected, say so and go on to the next step.'),  # walk-through-03-1-if-no-item-is-collected-say-so-and-go
    (WALK_THROUGH, '2. Show the collected items one at a time'),
    (WALK_THROUGH, 'Take the items that are not epics first, then the epics,'),
    (WALK_THROUGH, 'so that an epic is shown after the closes of its children.'),
    (WALK_THROUGH, 'For an epic, also show its children with their current states from `ccpr item list --epic <id> --json`.'),
    (WALK_THROUGH, 'the id, the title, both verdicts with their evidence'),  # walk-through-05-the-id-the-title-both-verdicts-with-thei
    (WALK_THROUGH, 'why it was collected.'),  # walk-through-06-why-it-was-collected
    (WALK_THROUGH, 'Offer the choices as an interactive selection'),  # walk-through-07-offer-the-choices-as-an-interactive-sele
    (WALK_THROUGH, 'close as `done`, close as `wont-do`'),  # walk-through-08-close-as-done-close-as-wont-do
    (WALK_THROUGH, 'leave it unchanged.'),  # walk-through-09-leave-it-unchanged
    (WALK_THROUGH, '3. Carry out the answer with `ccpr item set <id> --state done` or `--state wont-do`.'),  # walk-through-10-3-carry-out-the-answer-with-ccpr-item-se
    (WALK_THROUGH, 'Leaving it unchanged writes nothing.'),  # walk-through-11-leaving-it-unchanged-writes-nothing
    (WALK_THROUGH, '4. A write that fails is reported to the human.'),  # walk-through-12-4-a-write-that-fails-is-reported-to-the
    (WALK_THROUGH, 'Do not retry it.'),  # walk-through-13-do-not-retry-it
    (WALK_THROUGH, "5. Right after carrying out each answer, record it in `verdicts.md` with the result of the write;"),
    (WALK_THROUGH, 'an answer that leaves the item unchanged is recorded too.'),
    (WALK_THROUGH, 'The report reads the actions from there.'),
    (WALK_THROUGH, 'The human decides every collected item; never decide for them.'),  # walk-through-15-the-human-decides-every-collected-item-n
    (WALK_THROUGH, 'Resolve no inbox entry in this run.'),  # walk-through-16-resolve-no-inbox-entry-in-this-run
    (REPORT, "Write `docs/reviews/<run>-backlog.md` (the run id is `ccpr status --json`'s `run` field)."),  # report-01-write-docs-reviews-run-backlog-md-the-ru
    (REPORT, 'Performed by the orchestrator directly.'),  # report-02-performed-by-the-orchestrator-directly
    (REPORT, 'Take the verdicts from `verdicts.md` as `close-clear` does;'),  # report-02b-take-the-verdicts-from-verdicts-md
    (REPORT, 'if the file is gone, stop and tell the human as step 1 of `close-clear` says.'),  # report-02c-if-the-file-is-gone-stop-as-close-clear-says
    (REPORT, '1. Write one table row for every checked item'),  # report-03-1-write-one-table-row-for-every-checked
    (REPORT, 'the id, both verdicts, the evidence, the previous state and the action.'),
    (REPORT, 'The previous state is the state `close-clear` recorded in `verdicts.md` from its fresh listing.'),
    (REPORT, 'Take the action of each row from `verdicts.md` too, where `close-clear` and `walk-through` recorded it.'),
    (REPORT, 'The action of a close, also of a close from `walk-through`, names the previous state, as in `closed as done, was resolved`.'),
    (REPORT, 'The action is `closed as done`, `closed as wont-do`, `no write` for `PARTLY` and `CURRENT`'),
    (REPORT, 'what the human decided for a collected item.'),  # report-06-what-the-human-decided-for-a-collected-i
    (REPORT, 'For `PARTLY`, the evidence names the points that remain.'),
    (REPORT, 'For an item recorded as `DECISION` because it got no verdict after a re-check, the evidence names that reason.'),  # report-07-for-partly-the-evidence-names-the-points
    (REPORT, '2. Write the rows so that every automatic close can be read and undone with `ccpr item set --state`.'),  # report-08-2-write-the-rows-so-that-every-automatic
    (REPORT, '3. Search the report for addresses, hostnames, ports, tokens and logins.'),  # report-09-3-search-the-report-for-addresses-hostna
    (REPORT, 'Remove each hit before the report is committed.'),  # report-10-remove-each-hit-before-the-report-is-com
    (REPORT, 'Name items by id and repository files by repository-relative path.'),  # report-11-name-items-by-id-and-repository-files-by
    (REPORT, 'Before the report is committed, check it for addresses, hostnames, ports, tokens and logins, and remove what you find.'),  # report-12-before-the-report-is-committed-check-it
]


def _normalised(relative):
    return " ".join((data_root() / relative).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("claim", TEXT_CLAIMS, ids=[f"{i:03d}-{c[0].rsplit('/', 1)[-1]}" for i, c in enumerate(TEXT_CLAIMS)])
def test_backlog_review_text_claim(claim):
    relative, phrase = claim

    assert _normalised(relative).count(phrase) == 1


def test_check_names_no_directory_of_this_phase_for_the_verdicts():
    assert "directory of this phase" not in _normalised(CHECK)


def test_collect_asks_git_for_no_commit_of_other_branches():
    assert "git log --all" not in _normalised(COLLECT)


def test_no_batch_size_is_left_to_an_adjective():
    for relative in (COLLECT, CONFIRM, CHECK_MANIFEST):
        assert "small enough" not in _normalised(relative)


def test_close_clear_reads_no_children_with_item_show():
    assert "item show" not in _normalised(CLOSE_CLEAR)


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
        ("report", "orchestrator"),
    ]


def test_backlog_apply_gate_needs_the_report_and_the_humans_confirmation(backlog_review):
    apply = _phase(backlog_review, "backlog-apply")
    artifact, manual = apply.manifest.exit

    assert (artifact.type, artifact.path) == ("artifact", "docs/reviews/{run}-backlog.md")
    assert manual.type == "manual"
    assert manual.check == "The human confirmed that every collected item was decided by them, or that none was collected"
    assert list(apply.manifest.outputs) == ["docs/reviews/{run}-backlog.md"]


def test_only_the_report_step_writes_a_project_file_and_it_writes_the_declared_output(backlog_review):
    written = {
        (entry.use, step.id): _frontmatter(f"phases/{entry.use}/{step.id}.md").get("outputs", [])
        for entry in backlog_review.phases
        if entry.use != "retro"
        for step in entry.steps
    }

    assert {key: value for key, value in written.items() if value} == {
        ("backlog-apply", "report"): ["docs/reviews/{run}-backlog.md"]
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
