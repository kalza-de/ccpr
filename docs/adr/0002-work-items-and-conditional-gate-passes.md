# 0002 Work items, milestones, and conditional gate passes

- Status: Accepted, partly superseded by [ADR 0011](0011-less-engine-machinery.md) (claiming, resets and `--item` implemented; provider interface open)
- Date: 29.09.2026

> **Partly superseded.** [ADR 0011](0011-less-engine-machinery.md) removed claiming, made the reset to `open` unconditional and limited `pass-with-conditions` to `--item`; putting the providers behind an interface in the core is still open. The data model, milestones, sprints and run-to-item coupling stay.

## Context

A run needs a backlog to draw from and a place for follow-up work that
must not be forgotten. Gates sometimes fail three times in a row for
reasons a human decides can be handled later. If the run recorded those
"later" items itself and re-checked them, ccpr would grow a second
tracker with its own state.

## Decision

**Work items** (epic, story, bug, task; states `open`, `ready`, `in-progress`,
`resolved`, `done`, `wont-do`; `ready` can be built without a human and
`resolved` is built and waiting for acceptance, so both still count as
open work) live behind a tracker-agnostic interface,
`WorkItemProvider` (`src/ccpr/engine/workitems/provider.py`). No
method or exception names a tracker-specific concept. The provider is
selected by `work_items.provider` in `ccpr.config.yml`:

- `files`: one Markdown file per item in `.ccpr-state/workitems/`, all
  milestones in `.ccpr-state/milestones.yml`. Hand-editable; every read
  validates the whole store and fails on any inconsistency (dangling
  parent or milestone, non-epic parent, duplicate name).
- `youtrack`: items are issues, milestones are Fix-versions; type, state
  and priority map through tables in the config, not guesses.

**Milestones** are project-wide (not per run) and group items, for
example under a release version. `ccpr item add|show|list|set`,
`ccpr milestone add|list` and the read-only `ccpr roadmap` work across
runs; the roadmap is computed fresh from the provider on every call.
Who may run the mutating verbs is under "Who writes items" below.

**Sprints** follow the milestone pattern: an item carries at most one
`sprint`, the known sprints are listed and created through the provider
(`files`: `.ccpr-state/sprints.yml`; `youtrack`: the version bundle of a
multi-version custom field named by `sprint_field`, default `Sprints`, whose
value ccpr writes and reads as exactly one entry; the tracker's agile board is
not used). Names are `<KEY> Sprint <N>` with a project-wide counter.
`ccpr sprint start` (main session only, an engine transition) records the
sprint of the current iteration in the run file; the `sprint-planned` and
`sprint-done` gate checks evaluate against it.

Three groupings: an **epic** groups items, and for a run that has one it is
the run's work item, whose children the gate checks look at. A **milestone**
is a project-wide version. A **sprint** is a project-wide named batch; a run
records the sprint of its current iteration.

**Run-to-item coupling.** A recipe declares in its `work_item` block how a
run ties to the tracker (`src/ccpr/schema/recipe.py`):

- `mode`: `required` (a start without an item is refused), `optional`,
  `later` (the item may be bound after the start) or `none` (a start with an
  item is refused). `types` optionally limits the item type.
- At `ccpr runs start` the engine checks the item before it writes anything:
  it exists, is not closed, has an allowed type, is an epic where a remaining
  `workitems` criterion needs one (`engine/runs.py`, `start()` and
  `_validate_work_item()`).
- With `later`, a start without an item is accepted even though a remaining
  `workitems` criterion needs an epic; an item given at start is checked as
  above. `ccpr runs bind` attaches the item once, with the same validation;
  there is no rebind or unbind. The `epic-bound`
  check of the `p1-concept` phase is what makes a `software-project` run bind
  its epic. Commands: [handbook](../handbook/commands.md#ccpr-runs-bind).
- A separate `milestone` policy (`required`, `optional`, `none`) has the same
  shape. It defaults to `none`; no shipped recipe sets it.
- Shipped recipes: `software-project` is `later` with `types: [epic]`,
  `bugfix` is `optional` with `types: [bug]`, `tutor`, `project-setup` and
  `inbox-triage` are `none`.

**Narrow transitions.** Besides the free setter `item set`, four commands
change one thing by rule (`ccpr.engine.itemflow`): `item ask` (a sprint item,
any unfinished state back to `open`, a dated question under `## Open
Questions`), `item resolve` (`in-progress` to `resolved`), `item accept`
(`resolved` to `done`) and `item reject` (`resolved` to `in-progress`, the
reason dated under `## Acceptance Log`, not `## Acceptance`, which
holds the criteria). Text goes in as one line at the end of
its section and never touches another section. *Superseded: roles are no longer enforced by hooks; they are requests ([ADR 0010](0010-wall-check-request.md)).* A role that may only ask or judge needs no `item set`.

**Who writes items.** *Superseded by [ADR 0010](0010-wall-check-request.md): the role table below is no longer enforced by a hook (the state guard is gone); it states what each role is asked to do.* A human edits items freely in the tracker. Agents go
through engine commands only, and only as far as their role reaches
(table in the
[handbook](../handbook/commands.md#who-may-run-what)): planning agents
(`konzeptor`, `project-planner`) create and set items with `--state open` only,
`item resolve` belongs to `senior-developer`, `item accept` and `item reject`
to the main session, and `item ask` to every role. So no agent can set an item
to `done`, and none can close one to get a gate through. The item state in the
tracker is the only record of "done"; ccpr reads it on every call and keeps no
copy, so a change made in the tracker is not drift. The overdue flag is
computed from the milestone target and the open items on each call
(`src/ccpr/commands/workitem_view.py`, used by `status` and `roadmap`),
never stored.

**Dependencies.** An item may carry `depends_on`, a list of ids of items
that must be `done` before it is built; they may belong to other epics.
`files` keeps the list in the item's frontmatter (omitted when empty),
`youtrack` uses the built-in `Depend` link ("depends on" / "is required
for"). An unknown id, a self-dependency and a cycle are refused on every
write; for `files`, `ccpr check` reports them too, since a hand edit or a
merge can introduce them.

Dependencies on another project's items are out of scope. A `Depend` link
to another project's issue reads back as an id this project cannot resolve;
a `set` that keeps it is refused (the message names this cause), and the
sprint runner treats such a dependency as not done.

**Conditional passes.** After three consecutive gate failures the
engine opens a decision (`retry`, `pass-with-conditions`, `abort`). `pass-with-conditions` needs at least one
condition, and each is an existing work item:

- `--item <id>` links an existing open item (never modified). The gate
  creates no items: whoever wants follow-up work creates the item first
  (`ccpr item add`) and links it.
- Everything is validated before anything is written (tracker reachable,
  linked items open). A tracker outage leaves the decision open.
- Definition-of-done scope: the run closes in the same call and its epic
  goes to `done`, so the follow-up item is created without `--parent` on
  that epic, which yields a standalone backlog item and no open child under
  a done epic. This is documented only; ccpr does not check it.
- Phase scope with an `end:`/`handoff:` outcome is refused, since the run
  would close; use `abort`.
- The ids are recorded on the run's `deferred_items`.

The tracker is the single source of truth from then on. The gate does
not re-check the conditions, and the run does not track their progress.
`ccpr status` lists the ids.

**Assignee.** A tracker is reached with a shared token, so the API user
is not the person. Visibility is all there is: no claim is checked and
nothing is refused ([ADR 0011](0011-less-engine-machinery.md)).

- The person is the optional `login` of the tracker's entry in the
  user-local credentials file (ADR 0003). Without it the engine sets no
  assignee and says so once.
- `youtrack` uses the `Assignee` field, which must be a single-user field:
  with any other shape (e.g. multi-user) items read as unassigned and
  assigning fails with the tracker's own error. The `files` provider has no
  owner field: its assignee is always none and setting one is a no-op.
- Following the state mirror: a run start, a first `ccpr runs bind` and
  `ccpr item set --state in-progress` set the item `in-progress` and its
  assignee to the person, whoever held it before; the DoD pass and an abort
  leave the assignee. An abort resets an `in-progress` item to `open`
  without conditions. Logins are compared ignoring case, as the tracker
  does.

Rejected: a lock or a refusal when someone else holds the item (the `files`
provider cannot enforce one across clones); an agent or recipe as
assignee (it names a tool, not the person who answers for the work);
deriving the person from the git e-mail (not the tracker login; wrong or
missing often); the token's owner as assignee (the shared account, the
very thing that hides the person).

## Alternatives considered

- A `due` field on deferred conditions ("must be done before phase X"):
  deferred work is a normal work item created beforehand and linked with
  `--item` (see Conditional passes), and a human can move it to a later milestone. With epic and milestone a
  third due mechanism is not needed, and a date would need its own
  semantics ("next gate after the date") that are hard to test
  deterministically. Overdue is computed from the milestone target.
- A generic "any REST API" adapter: every tracker has its own semantics
  (custom fields, labels, workflows). Instead a small provider interface with
  two implementations, `files` and `youtrack`
  (`src/ccpr/engine/workitems/__init__.py` selects between them); a new
  tracker is a new provider.
- Queuing a gate evaluation while the tracker is offline: an unreachable
  tracker yields no verdict and no counted attempt, and the gate is run again
  once it is back (`src/ccpr/engine/gate.py`,
  `WorkItemsUnavailableError`).

## Consequences

- One tracker, one truth; conditions survive the run that created them.
- A condition can be silently dropped by closing its item in the
  tracker; that is a tracker workflow decision, not a gate concern.
- The provider seam keeps engine and CLI free of tracker branches:
  `tests/test_no_provider_names_outside_providers.py` fails on a provider name
  comparison or a provider import outside `src/ccpr/engine/workitems/`; the one
  exception is the config format (`src/ccpr/schema/config.py`), which says a
  `youtrack` block is set exactly when the provider is `youtrack`. This is
  at the cost of a lowest-common-denominator item model.

## Accepted risks

- If closing the run fails after a `pass-with-conditions` was recorded, the
  decision stays recorded; ccpr does not roll back or retry. The error names
  the linked items.
- The `youtrack` provider updates read-then-write without a remote
  lock: concurrent edits to the same field are last-writer-wins.
- The `files` provider has no tamper check by design (hand-editing is a
  feature); validation on read is its guard.
- Some YouTrack command syntax was unverified against a live instance;
  see `docs/youtrack-provider-manual-check.md`.
