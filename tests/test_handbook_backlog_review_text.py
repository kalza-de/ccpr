"""The handbook page of the `backlog-review` recipe says what the recipe and the
`requires` start condition do, and each sentence of it is pinned.

A row of `PAGE_CLAIMS` is one sentence, or one clause of a long sentence, that must
occur exactly once in the whitespace-normalised page. The claims about behaviour
are backed by tests of that behaviour:

- the start refusal (exit 1, nothing written or committed, also with `--at-phase`, the message and its way
  out, no override flag, a recipe without `requires` starts as before, findings filed during the run do not
  block): test_cli_engine_runs_requires.py and test_cli_engine_backlog_review_recipe.py
- the message printed in the page is the one the CLI prints:
  test_cli_engine_runs_requires.py::test_the_refusal_message_in_the_handbook_is_the_one_the_cli_prints
- the verdicts, the clear rule, the independence of the second checker, the batches and the report are the
  ones of the shipped step texts: test_texts_backlog_review_recipe.py
- the `backlog-check` gate is the `read-only` check and the `backlog-apply` gate is the report plus the manual
  criterion: test_cli_engine_backlog_review_recipe.py
"""

import re
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "recipes" / "backlog-review.md"

PAGE_CLAIMS = [
    "Checks every work item that is not `done` or `wont-do` against the current code.",  # 01-checks-every-work-item-that-is-not-done
    "It closes the items that are clear and goes through the rest with you at the end.",  # 02-it-closes-the-items-that-are-clear-and-g
    "Related pages: [commands](../commands.md#ccpr-runs-start) (the start refusal), [inbox-triage](inbox-triage.md) (the way out of that refusal), [project-setup](project-setup.md) (the work-item provider), [ending a run](../ending-a-run.md) (abandon, abort).",  # 03-related-pages-commands-commands-md-ccpr
    "- The backlog has gone stale",  # 04-the-backlog-has-gone-stale
    "items were fixed along the way or overtaken by later decisions",  # 05-items-were-fixed-along-the-way-or-overta
    "nobody can tell without reading each one against the code.",  # 06-nobody-can-tell-without-reading-each-one
    "Run it by hand.",  # 07-run-it-by-hand
    "Nothing starts it for you.",  # 08-nothing-starts-it-for-you
    "It needs a configured work-item provider, so run [project-setup](project-setup.md) first.",  # 09-it-needs-a-configured-work-item-provider
    "ccpr runs start backlog-review",  # 10-ccpr-runs-start-backlog-review
    "The recipe has no work item of its own (`work_item.mode: none`).",  # 11-the-recipe-has-no-work-item-of-its-own-w
    "The items it closes are its output, not its subject.",  # 12-the-items-it-closes-are-its-output-not-i
    "The recipe declares `requires: [inbox-empty]`.",  # 13-the-recipe-declares-requires-inbox-empty
    "`ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`.",  # 14-ccpr-runs-start-refuses-while-an-inbox-e
    "The refusal exits with `1`, writes no run file and makes no commit.",  # 15-the-refusal-exits-with-1-writes-no-run-f
    "It also holds with `--at-phase`, and there is no flag to override it.",  # 16-it-also-holds-with-at-phase-and-there-is
    "The message names the open count, the waiting count and the way out:",  # 17-the-message-names-the-open-count-the-wai
    "ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, but 1 open and 0 waiting in incoming/ -- work them off first with `ccpr runs start inbox-triage`",  # 18-ccpr-runs-error-recipe-backlog-review-st
    "Run [inbox-triage](inbox-triage.md), then start `backlog-review` again.",  # 19-run-inbox-triage-inbox-triage-md-then-st
    "The engine does not chain the two.",  # 20-the-engine-does-not-chain-the-two
    "Only the start checks the inbox: findings filed during the run do not block it.",  # 21-only-the-start-checks-the-inbox-findings
    "A recipe without `requires` starts as before.",  # 22-a-recipe-without-requires-starts-as-befo
    "The recipe has three phases: `backlog-check`, `backlog-apply` and `retro`.",  # 23-the-recipe-has-three-phases-backlog-chec
    "| `collect` | The orchestrator lists the items with `ccpr item list --json` and keeps every item that is not `done` or `wont-do`. It writes their bodies and the git evidence per item to files outside the project and splits them into batches by topic. Without a usable work-item provider it stops and names `project-setup`. | Nothing |",  # 24-collect-the-orchestrator-lists-the-items
    "| `check` | One `code-reviewer` per batch, in parallel, gives each item a verdict with evidence and states what it read. | Nothing |",  # 25-check-one-code-reviewer-per-batch-in-par
    "An item that got no verdict, or whose reviewer says it did not read it, is checked once more by a new `code-reviewer`.",
    "If it still gets no verdict, it is recorded as `DECISION`",
    "and the report names that reason.",
    "`collect` also writes a file that lists every item of the listing, in every state, with its id, state and title.",
    "A reviewer reads it for the states of items named in `depends_on` or in the item text,",
    "and the orchestrator gives its path to each reviewer of `check` and of `confirm`.",
    "Each reviewer of `check` and of `confirm` also reports an open decision or a note in the item text that it waits for a person,",
    "whatever the verdict,",
    "and the orchestrator records it next to the verdict.",
    "| `confirm` | The items proposed for closing are split into batches",  # 26-confirm-the-items-proposed-for-closing-are-split
    "and one fresh `code-reviewer` per batch",  # 26b-and-one-fresh-code-reviewer-per-batch
    "in parallel, checks them a second time, without seeing the first verdict.",  # 26c-in-parallel-checks-them-a-second-time
    "None of them took part in `check`.",  # 26d-none-of-them-took-part-in-check
    "A second verdict without evidence for a claim gets one re-check by a new `code-reviewer`, who is not shown the first verdict.",
    "Only if that re-check again gives a verdict without evidence is it recorded as `DECISION`, with the reason `no evidence after a re-check`.",
    "A second verdict that is missing, or whose reviewer says it did not read the item, gets the same one re-check, and without a verdict after it the item is `DECISION` with the reason `no verdict after a re-check`.",
    "An item gets at most one re-check, whatever its cause, and there is never a second one.",
    "The re-check reviewer gets the same briefing and constraints as the first `confirm` round, but is not shown the first verdict.",
    "A differing verdict means the item is collected. | Nothing |",  # 26e-a-differing-verdict-means-the-item-is-collected
    "| `close-clear` | Closes the clear items: those that are not epics first, then the epics. | Nothing |",  # 27-close-clear-closes-the-clear-items-those
    "| `walk-through` | Goes through the collected items with you, one at a time, the items that are not epics first, then the epics, and carries out your answer. Besides closing or leaving an item, you can leave it open and have a note appended. It then offers the remaining points of each `PARTLY` item as a note. An item whose answer `verdicts.md` already records is not shown or asked again. | Decide each item |",
    "In the walk-through, an epic is shown with the current states of its children.",
    "If the listing of its children fails, you see its message and are asked to repair it, and the orchestrator runs the listing again after the repair.",
    "The question on that epic comes only after the listing succeeds.",
    "If you decline to repair it, the epic stays unchanged and `verdicts.md` records that.",
    "| `assign` | Finds the open items without an epic, under a closed epic, without a milestone and in a released milestone, and asks you one question per case, and per group for an epic case.",
    "It writes an epic or a milestone only on your answer. | Decide each case |",
    "| `report` | Writes `.ccpr-docs/reviews/<run>-backlog.md` and checks it for addresses, hostnames, ports, tokens and logins. | Read it |",  # 29-report-writes-docs-reviews-run-backlog-m
    "| `retro` (own phase) | Reflects on the run and applies 0-3 instincts without asking you. | Read the list at the end |",  # 30-retro-own-phase-reflects-on-the-run-and
    "The `code-reviewer` has no shell and writes no file, by instruction.",  # 31-the-code-reviewer-has-no-shell-and-write
    "The orchestrator therefore writes the item bodies and the git evidence and records the returned verdicts, all in a directory outside the project.",  # 32-the-orchestrator-therefore-writes-the-it
    "| `DONE` | Fully implemented; every acceptance criterion has evidence | Close as `done` if clear |",  # 33-done-fully-implemented-every-acceptance
    "| `SUPERSEDED` | Premise gone or decision overtaken; the replacing item, ADR or commit is named | Close as `wont-do` if clear |",  # 34-superseded-premise-gone-or-decision-over
    "| `PARTLY` | Part is done; names which points remain | No state or text write, in the report; a note on your answer |",  # 35-partly-part-is-done-names-which-points-r
    "| `CURRENT` | Still fully valid | No state or text write, in the report |",  # 36-current-still-fully-valid-no-write-repor
    "| `DECISION` | Code cannot settle it; names the decision a human must take | Collected for the end |",  # 37-decision-code-cannot-settle-it-names-the
    "A verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took no part in that item before.",  # 38-a-verdict-without-evidence-for-a-claim-c
    "Only if the re-check again gives a verdict without evidence is it recorded as `DECISION`, with the reason `no evidence after a re-check`.",
    "An item gets at most one re-check, whatever its cause, a missing verdict or a verdict without evidence; there is never a second re-check.",
    "An item is closed without asking only when all of these hold:",  # 39-an-item-is-closed-without-asking-only-wh
    "- both checkers gave the same closing verdict, `DONE` or `SUPERSEDED`;",  # 40-both-checkers-gave-the-same-closing-verd
    "- the item has no open human decision and no note that it waits for a person;",  # 41-the-item-has-no-open-human-decision-and
    "- no open run is bound to the item",  # 42-no-open-run-is-bound-to-the-item
    "its state is not `resolved`",  # 43-its-state-is-not-resolved
    "waits for your acceptance;",  # 44-waits-for-your-acceptance
    "- for an epic, it has at least one child and every child is `done` or `wont-do`, counting the closes of this run.",  # 45-for-an-epic-every-child-is-done-or-wont
    "Which items count as waiting for a person is judged from the item text.",  # 46-which-items-count-as-waiting-for-a-perso
    "A doubtful case is collected, not closed.",  # 47-a-doubtful-case-is-collected-not-closed
    "An item proposed for closing that a person closed during the run,",
    "so that the fresh listing shows it as `done` or `wont-do`,",
    "gets no write and is not collected,",
    "and its action is `no write, already <state>`.",
    "The same holds for an item not proposed for closing, with the verdict `PARTLY` or `CURRENT`,",
    "that a person closed during the run: it gets no write,",
    "and its action is `no write, already <state>` as well.",
    "An item proposed for closing that is missing from the fresh listing is collected.",
    "Every kept item that is missing from the fresh listing, whatever its verdict, gets the previous state `unknown`.",
    "An epic whose children cannot be listed when the epics are closed is collected, not closed, and `verdicts.md` records that its children could not be listed.",
    "A previous state that `verdicts.md` already records in this run is not overwritten when the fresh listing runs again.",
    "An action that `verdicts.md` already records in this run",
    "is not overwritten when `close-clear` runs again.",
    "A recorded action is a close, `no write, already <state>`, `no write, state could not be read` or a collected record, not the previous state and not a verdict.",
    "The item is not taken again,",
    "so there is no second collected record,",
    "and a close that failed in step 6 is not tried again there;",
    "the walk-through takes the item to you.",
    "The rule for an item that a person closed during the run applies only to an item with no recorded action.",
    "The collected record is the record that an item is collected, not the answer you gave in the walk-through.",
    "Every other item with a closing or a `DECISION` verdict is collected and you decide it.",  # 48-every-other-item-with-a-closing-or-a-dec
    "An item with the verdict `PARTLY` or `CURRENT` leads to no state or text write",  # 49-an-item-with-the-verdict-partly-or-curre
    "its state and text stay unchanged",
    "The one exception is a note appended with `ccpr item note`, written only on your answer in `walk-through`:",
    "the orchestrator words it from what the review found, shows you the exact text and writes it only when you confirm that text.",
    'The walk-through offers it as a fourth choice for a collected item, "leave it open and append a note", and for the remaining points of a `PARTLY` item;',
    "without your answer nothing is written.",
    "The existing text of the item stays in front of the note.",  # 50-its-state-and-text-stay-unchanged
    "and it appears in the report.",  # 51-it-appears-in-the-report
    "Its epic or milestone changes only on your answer in `assign`, and a change stands in its own section of the report.",
    "`assign` runs after the walk-through, so items closed there are not asked about.",
    "It runs `ccpr item list --json` and `ccpr milestone list --json`",
    "and sorts the items whose state is not `done` or `wont-do` into four cases.",
    "An item can be in several:",
    "- **Without an epic**: the type is not `epic` and `parent` is empty.",
    "- **Under a closed epic**: `parent` is an item with the state `done` or `wont-do`.",
    "- **Without a milestone**: the type is not `epic` and `milestone` is empty.",
    "- **In a released milestone**: `milestone` is a name with `released: true`; epics count.",
    "You choose from the open epics and the unreleased milestones.",
    "A case with no value on offer, or with no items, asks nothing,",
    "and a project with neither an open epic nor an unreleased milestone is asked nothing.",
    "You get one question per case, with one overall list for the case.",
    "For a milestone case the list is grouped by epic, and you choose: all unchanged, all to one named milestone, or split up.",
    "For an epic case the orchestrator proposes an epic for each item, the items are grouped by the proposed epic, and you get one question per group: all to the proposed epic, all unchanged, or split up.",
    "Items it has no proposal for form their own group, and for that group you choose: all to one epic you name, all unchanged, or split up.",
    "You name an epic or a milestone as free text, and the question lists the open epics or the unreleased milestones.",
    "The orchestrator prints the full list of the case as text before it asks.",
    "Splitting up goes per case: in an epic case a group is split item by item, and in a milestone case it is split by current epic, with the items without an epic as their own group, and goes item by item only when you ask for it.",
    "The orchestrator proposes and you decide: no epic or milestone is written without your answer.",
    'A chosen value is written with `ccpr item set <id> --parent <id>` or `ccpr item set <id> --milestone "<name>"`.',
    "A write that fails is reported and not retried, and the orchestrator goes on with the next item.",
    "For a case that has items but was not offered, the report says why, because no open epic or no unreleased milestone was on offer.",
    "Leaving items unchanged writes nothing, so the question comes again in the next run.",
    "If either listing fails, the orchestrator tells you its message and writes nothing in this step,",
    "and the report says `not checked` for all four cases.",
    "The orchestrator then goes on to the `report` step.",
    "`assign` records each item with its current value of the field, and an empty value as `none`.",
    "With `backlog_review.ask_without_milestone` set to `false`, `assign` does not look for the case without a milestone and asks nothing about it.",
    "In that case the section `## Without a milestone` of the report is one sentence and has no item rows.",
    "1. The `backlog-check` gate has only the `read-only` check",  # 52-1-the-backlog-check-gate-has-only-the-re
    "it fails if the working tree changed during the phase.",  # 53-it-fails-if-the-working-tree-changed-dur
    "2. The `backlog-apply` gate has two criteria",  # 54-2-the-backlog-apply-gate-has-two-criteri
    "the report `.ccpr-docs/reviews/<run>-backlog.md` must exist",  # 55-the-report-docs-reviews-run-backlog-md-m
    "a manual one, your confirmation that you decided every collected item",  # 56-a-manual-one-your-confirmation-that-you
    "that none was collected.",  # 57-that-none-was-collected
    "The orchestrator asks you;",  # 58-the-orchestrator-asks-you
    "see [`ccpr gate`](../commands.md#ccpr-gate).",  # 59-see-ccpr-gate-commands-md-ccpr-gate
    "3. `retro` writes `.ccpr-docs/retros/<run>-retro-0.md`.",  # 60-3-retro-writes-docs-retros-run-retro-0-m
    "- The closed items, each in its new state.",  # 61-the-closed-items-each-in-its-new-state
    "- The report `.ccpr-docs/reviews/<run>-backlog.md`",  # 62-the-report-docs-reviews-run-backlog-md
    "one row per item with the verdict, the evidence, the previous state and the action.",
    "A row `left open, note appended` marks a note the walk-through wrote;",
    "undo it by editing the item body and removing the appended entry, the last dated line, for example with `ccpr item set <id> --body-file <file>`.",
    "An item with more than one recorded action shows the last one that wrote a state or a note;",
    "`no write, already <state>` and `no write, state could not be read` never replace an earlier write.",
    "Read it to see every automatic close and the state the item had before it, as in `closed as done, was resolved`,",
    "and undo one with `ccpr item set <id> --state <old state>`.",
    "An item that was not checked a second time",
    "has `none` in place of the second verdict.",
    "- The four sections of the report for the epic and milestone cases: `## Without an epic`, `## Under a closed epic`, `## Without a milestone` and `## In a released milestone`.",
    "Each has one row per item with its previous value and the action, `set to <value>, was <previous>`, `left unchanged` or `not offered`.",
    "An empty case says `none`.",
    "The previous value of a `left unchanged` row is the value the item had when `assign` listed it.",
    "A case that was not offered still has one row per item, with the action `not offered`, next to the sentence that says why, and the previous value of such a row is the value the item had when `assign` listed it.",
    "`left unchanged` is only for an answer that left the items unchanged.",
    'Undo a `set to` row with `ccpr item set <id> --parent <previous>` or `ccpr item set <id> --milestone "<previous>"`,',
    "and with `ccpr item set <id> --clear-parent` or `ccpr item set <id> --clear-milestone` where the previous value was none.",
    "- The retro report under `.ccpr-docs/retros/`.",  # 65-the-retro-report-under-docs-retros
    "- **No inbox entry is resolved in this run.** Findings the reviewers report are filed as usual;",  # 66-no-inbox-entry-is-resolved-in-this-run-f
    "inbox triage decides them later.",  # 67-inbox-triage-decides-them-later
    "- **A defective item stops the run in `collect`.**",
    "If `ccpr item list --json` fails with a message that names an item (`has no ccpr mapping` or `has more than one value in`),",
    "the orchestrator shows you the message and tells you to repair the named item.",
    "It does not send you to `project-setup`.",
    "After a repair in the tracker, step 1 runs again.",
    "- **A repair in a project file ends the run.**",
    "The message's `add it to <field>_map in ccpr.config.yml` changes a project file, and that fails the `read-only` gate of `backlog-check`.",
    "End the run with `ccpr runs abandon <run> --reason <why>`, repair, and start `backlog-review` again.",
    "Nothing was closed yet at that point.",
    "- **A failed listing stops `close-clear` before any write.**",
    "If the fresh `ccpr item list --json` fails, the orchestrator stops before any write, shows you the message and runs the step again after the repair.",
    "For a message that names an item the repair is the one of `collect`,",
    "but a repair in `ccpr.config.yml` needs no abandon of the run here, because this phase is not read-only:",
    "unlike in `collect`, no new start is needed.",
    "- **Collected items are recorded when they are collected.**",
    "`check` records an item with the verdict `DECISION` and `confirm` an item with differing verdicts as collected in `verdicts.md` right away, with the reason,",
    "and `walk-through` reads the collected items from there.",
    "- **A close that fails is reported, not retried.** The item is collected for the end.",  # 68-a-close-that-fails-is-reported-not-retri
    "- **The verdicts live outside the project.** If they are gone, for example in a new session, `close-clear` stops and tells you.",  # 69-the-verdicts-live-outside-the-project-if
    "`walk-through`, `assign` and `report` stop the same way.",  # 69b-walk-through-assign-and-report-stop-the-same-way
    "`check` stops the same way when the item files are gone,",
    "and `confirm` when `verdicts.md` is gone.",
    "It does not guess the verdicts and does not check the items again.",  # 70-it-does-not-guess-the-verdicts-and-does
    "- **The actions are recorded with the verdicts.** `close-clear` and `walk-through` record each close, each newly collected item and each answer in `verdicts.md` right after the write,",
    "`assign` records each write the same way, and `report` reads the actions from it.",
    "A rerun of `walk-through` skips a collected item whose answer `verdicts.md` records and writes nothing for it.",
    "Closes already made stay closed after the abandon, and the orchestrator names the ones it still knows.",
    "You can end the run with `ccpr runs abandon <run> --reason <why>` and start `backlog-review` again.",  # 70b-you-can-end-the-run-with-abandon-and-start-again
    "The new start needs an empty inbox",  # 70c-the-new-start-needs-an-empty-inbox
    "so findings filed during the first run go through [inbox-triage](inbox-triage.md) first.",  # 70d-so-findings-filed-during-the-first-run-go-through
]


def _normalised(path):
    return " ".join(path.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("phrase", PAGE_CLAIMS, ids=[f"{i:03d}" for i in range(len(PAGE_CLAIMS))])
def test_backlog_review_handbook_claim(phrase):
    assert _normalised(PAGE).count(phrase) == 1


def test_the_page_names_no_internal_module():
    assert not re.search(r"ccpr\.engine\.|ccpr\.commands\.|ccpr\.resolver", PAGE.read_text(encoding="utf-8"))


REPO = PAGE.parent.parent.parent.parent

# (file, phrase) rows for the lists and counts outside the page that name the recipe
LIST_CLAIMS = [
    (
        "docs/handbook/README.md",
        "| [backlog-review](recipes/backlog-review.md) | How do I check the open work items against the code, "
        "close the clear ones and decide the rest? |",
    ),
    (
        "README.md",
        "- **`backlog-review`**: check every open work item against the code, close the clear ones and go through "
        "the rest with you; starts only with an empty inbox. [Guide](docs/handbook/recipes/backlog-review.md).",
    ),
    ("README.md", "Used by `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release` and,"),
    (
        "docs/concept.md",
        "- Eight recipes (`tutor`, `bugfix`, `change`, `inbox-triage`, `backlog-review`, `project-setup`, `release`, "
        "`software-project` including the autopilot)",
    ),
    (
        "docs/handbook/storage.md",
        "Shipped recipes: `tutor`, `bugfix`, `change`, `inbox-triage`, `backlog-review`, `project-setup`, `release`, "
        "`software-project` |",
    ),
    (
        "src/ccpr/data/phases/retro/manifest.md",
        "The `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release` recipes end with it.",
    ),
    (
        "docs/handbook/commands.md",
        "- A recipe with `requires: [inbox-empty]` (shipped: `backlog-review`) is refused with exit `1` while an "
        "inbox entry is open or a finding waits in `incoming/`; nothing is written or committed, also with "
        "`--at-phase`, and no flag overrides it. The message gives both counts and names "
        "`ccpr runs start inbox-triage` as the way out; see "
        "[backlog-review](recipes/backlog-review.md#the-inbox-must-be-empty).",
    ),
]


@pytest.mark.parametrize("claim", LIST_CLAIMS, ids=[f"{i}-{c[0]}" for i, c in enumerate(LIST_CLAIMS)])
def test_a_list_or_count_outside_the_page_names_backlog_review(claim):
    relative, phrase = claim

    assert _normalised(REPO / relative).count(phrase) == 1


def test_every_shipped_recipe_has_a_handbook_page_and_a_row_in_the_handbook_readme():
    shipped = sorted(p.stem for p in (REPO / "src" / "ccpr" / "data" / "recipes").glob("*.md"))
    readme = (REPO / "docs" / "handbook" / "README.md").read_text(encoding="utf-8")

    assert shipped == [
        "backlog-review",
        "bugfix",
        "change",
        "inbox-triage",
        "project-setup",
        "release",
        "software-project",
        "tutor",
    ]
    for recipe in shipped:
        assert (REPO / "docs" / "handbook" / "recipes" / f"{recipe}.md").is_file()
        assert f"(recipes/{recipe}.md)" in readme
