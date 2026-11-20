# Recipe: software-project

Takes a project from the first idea to a finished epic, one phase at a time.
You are in the loop for every decision. Between decisions the agents write
the documents, and during the build the sprint runner works through the
items without you.

Related pages: [commands](../commands.md) (syntax, who may run what),
[ending a run](../ending-a-run.md) (abort, park, runner stops),
[storage](../storage.md) (what lives where, item worktrees, protection).

## The phases at a glance

| Phase | Question | Who works | You decide | Result |
| --- | --- | --- | --- | --- |
| P0 discovery | Is it worth doing? | `konzeptor`, `system-architekt`; `business-analyst` judges | go or no-go; confirm problem, goals, audience | `.ccpr-docs/project/discovery.md` |
| P1 concept | What exactly do we build? | `konzeptor`, `business-analyst`; `system-architekt` judges | features and scope, milestones, epic contents | `.ccpr-docs/project/concept.md`, milestones, the epic |
| P2 validation | Do the assumptions hold? | `business-analyst`, `senior-developer`; `konzeptor` judges | proceed or stop; confirm the verdicts | `.ccpr-docs/project/validation.md` |
| P3 architecture | How do we build it? | `system-architekt`, `devops`; `senior-developer` judges | architecture and key decisions; each agent's stack rules | `.ccpr-docs/project/architecture.md`, `.ccpr-docs/project/stack.md`, stack rules in the agents' project memory |
| P3 ux | How is it used? | `ux-designer`; `konzeptor` judges | does the project have a UI; confirm the UX | `.ccpr-docs/project/ux.md` |
| P3 security | What can go wrong? | `security-master`; `system-architekt` judges | accept the remaining risks | `.ccpr-docs/project/security.md` |
| P4 planning | What do we build first? | `project-planner`, `devops`; `system-architekt` judges | backlog, order, build and test commands, a runnable test suite | `.ccpr-docs/project/plan.md`, the items, commands in `ccpr.config.yml` |
| P5 sprint (once per sprint) | Build the next slice | `project-planner`, `senior-developer`, `code-reviewer`, `qa-tester` | sprint contents, answers, `ready`; sprint close; next sprint or move on | `.ccpr-docs/project/sprint.md`, merged code |
| P6 qa | Is it stable enough to ship? | `qa-tester`, `senior-developer`, `code-reviewer` | which bugs block the release | `.ccpr-docs/project/qa.md` |

Every phase ends at a gate: the engine checks that the documents exist and
have their sections, and a judge that is not the author reads the result.
Where the table lists a decision of yours, a confirmation by you is part of
the gate (P5 has none; its decisions happen in the steps and in the choice
after the gate). A "fresh" judge is a new agent session, not the one that wrote the
document.

The orchestrator (your main Claude Code session) talks to you. Subagents
cannot, so it does every interview, every confirmation and every `ccpr`
command. Run `ccpr next` at any point to see where the run stands. Where
agents do not know something, they write it down as an open question instead
of inventing an answer.

## Starting the run

The recipe does not need a work item to start (`work_item.mode: later`).
The epic is created and bound to the run at the end of P1. A follow-up run
may start with an epic already given; then P1 does not create or bind
another one. The artifacts are one file per topic and project: a follow-up
run overwrites them and git keeps the history.

## P0 to P3: decide what to build

**P0 discovery.** The orchestrator inventories existing work items and
documents, describes existing code (read-only; an empty repo is recorded as
greenfield), and interviews you. At the end it shows the document and asks
for the go / no-go. Your answer and your reason are written into the
document; the orchestrator records it with `ccpr outcome go|no_go`. `no_go`
ends the run as rejected, after the gate, so the document must still be
complete. An old verdict found in an existing document is shown to you, never
adopted.

**P1 concept.** Features with priorities, user journeys, an explicit "out of
scope" and a slim business case ("not applicable" is valid for an internal
project). The last step proposes milestones and the epic. After your
confirmation it creates the milestones and the epic and binds the epic to the
run. This needs a work-item provider in `ccpr.config.yml`.

**P2 validation.** Only the risky assumptions are listed. Technical ones are
tested with throwaway spikes (the code is not kept, only the findings), the
rest needs cited evidence; a claim without a source is written down as an
opinion. You rule on proceed or stop (`ccpr outcome proceed|stop`). `stop`
ends the run as rejected. There is no way back to P1 inside the run: change
the concept in a new run.

**P3 architecture, ux, security.** Three phases, one after the other:

- Architecture: stack, components, data model, interfaces, measurable
  non-functional requirements, key decisions, test strategy, infrastructure.
  At the end the orchestrator first asks seven fixed questions about the
  stack in one round, prefilled from the architecture document, then shows
  each agent's draft of stack rules; you
  confirm or decline each one. Confirmed rules are written into the agent's
  project memory and committed together with `.ccpr-docs/project/stack.md`.
- UX: the first question is whether there is a user interface. Without one
  the phase passes in minutes and `ux.md` says "not applicable".
- Security: assets, threats, and a control or an accepted risk for each
  threat. It comes last so it covers the UI flows. You confirm the accepted
  risks.

The architecture gate and the gates of P5 and P6 check that no baseline rule
is broken. If the project has a constitution in `.claude/rules/constitution.md`
(written by you), they check that no **Must** rule is broken too; without the
file only the baseline rules are checked. The
architecture review may also propose Must rules the architecture shows to be
missing; you decide, it never writes them.

## P4 planning

The `project-planner` proposes the backlog from the MVP features, the UX
flows and the security controls: stories sized for one sprint, each with
acceptance criteria, plus the order. `devops` makes the project buildable
(layout, CI, linter) and proposes the `commands` for `ccpr.config.yml`; it
does not edit the config itself.

Then two shared steps, `test-env/ensure` and `test-env/configure`, check that
the project can run its tests. `devops` runs the proposed `tests` command and
sets up a test runner and a smoke test when there is none. The orchestrator
shows you the commands and, after your confirmation, writes them with
`ccpr config write`. The record is `.ccpr-docs/test-env/<run>-test-env.md`.

The orchestrator shows you the backlog proposal. After your confirmation it
creates the items under the epic and records the decision in
`.ccpr-docs/project/plan.md`. A retro closes the phase. A run started before the
upgrade is offered `test-env/ensure` and, after it, `test-env/configure` as its
remaining steps.

Check the commands carefully: `commands.tests` is what the build later runs
for every item. Each `commands` entry runs without a shell (no `&&`, pipes,
`cd` or other shell syntax); the build runs exactly the tests command in the item's worktree.
The optional `commands.setup` runs in every item worktree after it is created or updated and gives it its environment.

Every item needs a milestone, or the P4 gate (`epic-planned`) fails.

## The sprint loop (P5)

P5 repeats once per sprint. After each sprint's gate you decide: another
sprint (`next-iteration`), move on to P6 (`phase-complete`), or throw the sprint
away (`discard-sprint`). The steps:

| Step | Needs you? | What happens |
| --- | --- | --- |
| plan | yes | `project-planner` proposes a sprint from the open items |
| start | yes | you answer questions, confirm dependencies, set items `ready`; the sprint and its worktree are created |
| build | no | one item after the other: build, review, test, accept, merge |
| close-stories | yes | the base branch is landed in the sprint branch; you see what is done and what is parked |
| retro | no (you see the result) | reflection on the sprint |
| holistic review | no (you see the result) | whole-sprint review, then the gate |

`.ccpr-docs/project/sprint.md` collects the sprint. It is one file per project,
overwritten by each sprint.

### 1. Plan

The orchestrator pastes the open items of the epic into the briefing (the
planner has no shell). The planner writes the sprint goal, the proposed items
with acceptance criteria, **the dependencies between the items with the
reason**, and every item that still has open questions.

Dependencies are the main risk of an unattended build: a forgotten one makes
the runner build on something that is not there yet. The build order is
decided only by dependencies and priority (ties by id), so an order that
matters has to be a dependency.

### 2. Start

The orchestrator goes through the proposal with you:

1. You correct the proposal and answer the open questions. Each answered
   question moves from `## Open Questions` to `## Answered Questions` in the
   ticket.
2. Dependencies are set (`--depends-on`). A dependency must be in the sprint
   or already `done`, otherwise the item waits for it all sprint and is not
   built. Unknown ids and cycles are refused.
3. `ccpr sprint start` creates the sprint and, next to the project, the sprint
   worktree `<project>.worktrees/<run id>` on a new branch `sprint/<sprint name>`
   (whitespace becomes `-`), started from the branch that is checked out, and runs
   `commands.setup` in it. The main checkout stays on that branch, the base branch, and has to be clean
   before: the orchestrator commits the sprint document first. The base branch is recorded in the run
   (`sprint_base`). From here on the merged items land on the sprint branch in the
   sprint worktree, while the engine's commits and the sprint document stay on the base branch.
4. Each confirmed item gets the sprint (`item set --sprint`).
5. For each confirmed item you say that nothing is undecided: criteria clear,
   questions answered, dependencies set. Only then does the orchestrator set
   it `ready`. The engine refuses `ready` while a question is open.
6. The tracker listing goes into `## Items` of the sprint document.

Then the orchestrator tells you to start the runner (or, if you work
interactively, that the sprint worktree now belongs to the build). Nobody should
work in the main checkout or in the sprint worktree during the build.

With a YouTrack tracker, the start step needs `ready` in
`work_items.youtrack.state_map`, and the runner needs `open`, `in-progress`,
`resolved` and `done`; see [commands](../commands.md#ccpr-sprint-run).

### 3. Build

This step runs without you. Two ways to run it:

- **Unattended.** You start `ccpr sprint run` in a
  terminal, outside Claude Code. See [the runner](#the-unattended-runner).
- **Interactive.** The orchestrator in your session builds the items one
  after the other with the same steps. Without an item id it takes items
  until `ccpr sprint next-item` reports nothing pickable.

The next item is the first one, by priority and id, that is in the sprint,
`ready`, and whose dependencies are all `done`.

### 4. Close

See [Sprint end](#sprint-end).

## Item states

An item moves `open` → `ready` → `in-progress` → `resolved` → `done`
(`wont-do` is yours to set). `ready` means "can be built without a human": the
main session sets it in the start step after you confirmed, and the engine
refuses it while a question is open. The build sets `in-progress` when it
takes the item, `item resolve` after review and green tests, and `item accept`
after `qa-tester` accepted and the branch is merged. `item ask` sends an item
back to `open`.

When `qa-tester` does not accept an item, `item reject` sends it back to
`in-progress` with the reason under `## Acceptance Log`. After the fix the
build runs `item resolve` again and asks `qa-tester` again; `item accept`
works only on a `resolved` item.

You can set any state interactively with `ccpr item set`. Agents do not set
`done` or `wont-do`; that is a request in the agent and step texts.

## Questions and dependencies

**Questions live in the ticket.** If a decision is not recorded, a criterion
is unclear, a command is denied, a limit is reached or anything else is
unclear, the build does not guess. It runs `ccpr item ask <id> "<question>"`:
a dated line under `## Open Questions` (one line, at most 2000 characters),
and the item goes back to `open`. The item has to be in a sprint. The branch
and worktree of the item stay.

Nothing continues mid-sprint, even if you answer early. In the next sprint's
plan the planner lists every item with open questions; you answer them in
the start step and only then can the item be `ready` again.

The orchestrator runs every `ccpr` command in the build; subagents report in
their reply text. Which role may run what:
[commands](../commands.md#who-may-run-what).

**Dependencies.** `depends_on` on an item means: build me only after these
are `done`. With the `files` provider it is a list in the item's frontmatter.
With YouTrack it is a link type named exactly `Depend` (inward "depends on",
outward "is required for"), which must exist in the tracker; ccpr checks it
before writing a dependency (the YouTrack command syntax is not verified
live). Only items of the same project count; another project's issue is
unknown and blocks. With the `files` provider `ccpr check` reports unknown ids
and cycles in the item files; both providers refuse unknown ids and cycles
when `--depends-on` is set. `ccpr sprint next-item` says for every waiting
item why it waits.

## The build step per item

The main checkout stays on the base branch, and the orchestrator runs every `ccpr` command there.
Code is built in a linked worktree on the branch `item/<id>`, which starts from the sprint branch, and is merged
into the sprint branch in the sprint worktree: [item worktrees](../storage.md#d-item-worktrees).

1. **Check.** The main checkout and the sprint worktree are clean (agent memory excepted) and no merge
   or rebase runs, otherwise the whole step stops for you. A leftover from a
   dead session (an item still `in-progress` or `resolved`) is never resumed
   or accepted: it is parked with a question that says whether its branch is
   merged. When the runner gives a session one item, the runner does this
   parking itself.
2. **Take it.** The item becomes `in-progress`. `ccpr sprint worktree`
   creates the worktree fresh, or reuses the branch of a parked item and
   rebases it onto the sprint branch, and runs `commands.setup` in it.
   A dirty or inconsistent worktree, a rebase conflict or a failing setup
   becomes a question.
3. **Build.** `senior-developer` works test-first in the worktree: one commit
   per TDD cycle, only this item's acceptance criteria, no extra scope.
4. **Review.** `code-reviewer` reads the diff against the sprint branch.
   The developer fixes every critical and important finding. At most three
   review rounds in total per item, then a question.
5. **Test.** The full test command (`commands.tests`) runs in the worktree.
   Green: `item resolve`.
6. **Accept.** `qa-tester` judges each acceptance criterion.
   - Accepted: the orchestrator checks that the branch does not touch
     protected paths (see [protection](../storage.md#protection)). If it does,
     nothing is merged and a question is asked. Otherwise the branch is merged into the sprint branch in the
     sprint worktree with `git merge --no-ff` (message `<type>: <title> (<id>)`), then `item
     accept`, then the item's worktree and branch are removed. A merge conflict is
     aborted and becomes a question.
   - Rejected: `item reject`, fix, review, test, `item resolve`, judge again.
     At most three rejections.
7. **Record.** The result goes into `## Implementation` and `## Review` of
   the sprint document and is committed on the base branch.

If a `ccpr` write fails, the whole step stops and reports; it never loops
back to pick the same item again.

## The unattended runner

`ccpr sprint run` is human-only. Start it in a terminal after the start step,
outside any Claude Code session, and leave the main checkout and the sprint worktree
alone while it runs. It works only while the run's current step is the
`build` step, the only step that declares itself unattended. Flags, exit
codes, preconditions and logs: [commands](../commands.md#ccpr-sprint-run).

Per pickable item it starts one fresh headless session with a narrow allow-list
and only the commands the build needs; anything else a developer needs must
be in the project's own allowlist, otherwise it is denied and becomes a
question in the ticket. Details (the refusal of human-only actions in headless
sessions was measured with Claude Code 2.1.294): [commands](../commands.md#ccpr-sprint-run).

Per item the runner counts done, parked or closed, and stops when something
needs a human; see [ending a
run](../ending-a-run.md#4-the-sprint-runner-interruption-and-stops). When
nothing is pickable any more, a closing session finishes the build step.

## Sprint end

In the close step you see three groups: items that are `done`, items that are
parked (open with questions, each question shown) and anything else
(`ready`, `in-progress`, `resolved`) with the reason it was not finished.

- You may reopen a `done` item that is not right (`ccpr item set <id> --state
  open`) and say why in its ticket.
- An item whose branch is merged but which is not `done` means a session
  died between the merge and `item accept`. If you decide the work is
  accepted, the orchestrator sets it `resolved` (if it is not yet) and runs
  `item accept`. Without your word it is left alone.
- Every item that is not `done` leaves the sprint and goes back to the
  backlog, with its state and its questions. A parked item's branch and
  worktree stay for the next sprint.

The step starts with a landing, before the groups above are shown: the orchestrator runs `ccpr runs land`, which merges
the base branch into the sprint branch in the sprint worktree when the base changed in code; on a conflict it
stops and asks you. The gate's `sprint-branch` criterion fails until this is done, so the gate and the
holistic review see the sprint as it will land on the base. What the phase itself commits on the base branch does
not count as the base having moved; a code change there after this step fails the criterion again, and the way out
is `ccpr runs land` again and a new holistic review.

The orchestrator writes `## Sprint Decision` and commits what the agents
learned during the build (`.claude/agent-memory/`), each file by explicit
path; this step stays interactive. Then come the
retro, the whole-sprint holistic review and the gate. If the holistic review
says "changes required", the developer fixes the findings and the review is
repeated; the retro is not repeated.

The gate needs at least one item that still carries the sprint, so a sprint
in which nothing is finished cannot pass. After three failed gate attempts a
decision opens (`retry`, `pass-with-conditions`, `abort`) and you decide. The
way a run ends is in [ending a run](../ending-a-run.md).

After a passed gate you choose `next-iteration` (another sprint, back to
plan) or `phase-complete`. Either way `ccpr decide` merges the sprint branch into the base branch from the
main checkout (`--no-ff`, no checkout is switched), records your decision there, then removes the sprint
worktree and deletes the merged branch: the base branch gets the whole sprint only now, with your decision as
the approval. It refuses before writing anything while the main checkout is dirty or not on the base branch, or
the sprint worktree is missing, on another branch or not clean. A failure after the merge never undoes it, and
what stays is named. The next sprint's plan picks up the returned items, and its worktree is made at the same path.

`discard-sprint` merges nothing: it records your decision on the base branch, starts the iteration again, removes
the sprint worktree and keeps `sprint/<name>`; deleting the sprint branch is up to you. It lists the sprint's items
that already read `done`. With the `youtrack` provider they stay `done` in the tracker and you clean them up; with
the `files` provider they are committed on the base branch and keep their state, so you reopen what should be
built again.

`abort` of a three-failure decision and `ccpr runs abandon` close the run on the base branch as always and
remove the sprint worktree without force (one with uncommitted work stays and is named); the sprint branch is
kept. See [ending a run](../ending-a-run.md).

A run that started its sprint before the sprint moved into its own worktree finishes the old way: its sprint
branch is checked out in the main checkout, `close-stories` merges the base branch there, and `decide`, `abort`
and `abandon` check out the base branch from the sprint branch. Its next sprint starts in a worktree. See
[ending a run](../ending-a-run.md).

## P6 quality assurance

The sprints tested each story against its own criteria. P6 tests the whole.

1. `qa-tester` derives test cases from the features, the test strategy and at
   least one case for every security control.
2. `senior-developer` automates and runs them and writes each result into
   `.ccpr-docs/project/qa.md`. Every failure becomes a finding.
3. The orchestrator creates a bug under the epic for each finding and
   proposes whether it blocks the release. **You decide.** A blocking bug
   stays under the epic; a non-blocking one moves out of the epic into the
   backlog.
4. `senior-developer` fixes the blocking bugs test-first.
5. After your confirmation the orchestrator sets each fixed bug, and any
   other finished item of the epic, to `done`.
6. Retro and whole-phase holistic review, then the gate.

## Done

The run is finished when the discovery, concept, validation, architecture,
ux, security, plan and qa documents exist and the epic has no item that is
open, ready, in progress or resolved. A story still open after the last sprint
blocks the end until it is done or you deliberately move it out of the epic.
The sprint document is not part of the check: each sprint overwrites it and
has its own gate.
