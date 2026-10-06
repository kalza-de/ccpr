# 0002 Work items, milestones, and conditional gate passes

- Status: Accepted, partly superseded by [ADR 0011](0011-less-engine-machinery.md) (target state, not yet implemented)
- Date: 29.09.2026

> **Partly superseded.** [ADR 0011](0011-less-engine-machinery.md) removes claiming, makes the reset to `open` unconditional, limits `pass-with-conditions` to `--item` and puts the providers behind an interface in the core. The data model, milestones, sprints and run-to-item coupling stay.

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
`WorkItemProvider` (`scripts/ccpr/engine/workitems/provider.py`). No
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
run ties to the tracker (`scripts/ccpr/schema/recipe.py`):

- `mode`: `required` (a start without an item is refused), `optional`,
  `later` (the item may be bound after the start) or `none` (a start with an
  item is refused). `types` optionally limits the item type.
- At `ccpr runs start` the engine checks the item before it writes anything:
  it exists, is not closed, has an allowed type, is an epic where a remaining
  `workitems` criterion needs one, and is not claimed by someone else (see
  Claiming) (`engine/runs.py`, `start()` and `_validate_work_item()`).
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
its section and never touches another section. Roles are enforced by the
hooks (ADR 0001), so a role that may only ask or judge needs no `item set`.

**Who writes items.** A human edits items freely in the tracker. Agents go
through engine commands only, and only as far as their role reaches
(`scripts/ccpr/hooks/state.py`; table in the
[handbook](../handbook/commands.md#who-may-run-what)): planning agents
(`konzeptor`, `project-planner`) create and set items with `--state open` only,
`item resolve` belongs to `senior-developer`, `item accept` and `item reject`
to the main session, and `item ask` to every role. So no agent can set an item
to `done`, and none can close one to get a gate through. The item state in the
tracker is the only record of "done"; ccpr reads it on every call and keeps no
copy, so a change made in the tracker is not drift. The overdue flag is
computed from the milestone target and the open items on each call
(`scripts/ccpr/commands/workitem_view.py`, used by `status` and `roadmap`),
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
condition, and each becomes a work item:

- `--defer "<text>"` creates one new `task`/`medium`/`open` item per
  occurrence; `--item <id>` links an existing open item (never modified);
  `--milestone` applies to the created ones.
- Everything is validated before anything is written (tracker reachable,
  milestone exists, linked items open). A tracker outage leaves the
  decision open.
- Phase scope: created items are parented to the run's epic if it has
  one. Definition-of-done scope: the run closes in the same call and its
  epic goes to `done`, so items are created unparented and name the epic
  in their body instead, which yields standalone backlog items and no
  open child under a done epic.
- Phase scope with an `end:`/`handoff:` outcome is refused, since the run
  would close; use `abort`.
- The ids are recorded on the run's `deferred_items`.

The tracker is the single source of truth from then on. The gate does
not re-check the conditions, and the run does not track their progress.
`ccpr status` lists the ids.

**Claiming.** A tracker is reached with a shared token, so the API user
is not the person. Work is claimed by *visibility plus a warning*, not by
a lock:

- The person is the optional `login` of the tracker's entry in the
  user-local credentials file (ADR 0003). Without it the engine sets no
  assignee and says so once.
- `youtrack` uses the `Assignee` field, which must be a single-user field:
  with any other shape (e.g. multi-user) items read as unassigned and
  assigning fails with the tracker's own error. The `files` provider has no
  owner field: its assignee is always none and setting one is a no-op.
- Following the state mirror: a run start (and `ccpr item set --state
  in-progress`) sets the assignee to the person; the DoD pass leaves it;
  an abort resets the item to `open` and clears the assignee only when no
  other open run is bound and the assignee is none or the person's login
  (see the last bullet).
- `ccpr runs start` and `ccpr runs bind` are refused without writing
  anything (exit `4`) when the item is assigned to a login other than the
  person's, or is `in-progress` with no open run in this clone bound to it.
  An open run here never excuses a foreign assignee: run files arrive by
  `git pull`, so it may be a colleague's. An item assigned to the person,
  or an unassigned `in-progress` item with an open run here, goes ahead
  (with no login every assignee counts as someone else). Logins are
  compared ignoring case, as the tracker does. `--take-over` overrides the
  refusal and overwrites the assignee. `item set --state in-progress`
  applies only the assignee rule. Nothing enforces that the override
  follows a human's confirmation; the orchestrator brief says it must.
- A take-over without a known login cannot assign anyone: it goes ahead,
  leaves the assignee untouched and says so, with the hint how to add the
  login.
- An abort resets an item to `open` only when it is unassigned or the
  person's (then the assignee is cleared too); if someone else holds it,
  state and assignee stay and the abort returns a warning saying so.

This is a warning, not a lock: two people starting at the same moment can
both pass (last write wins). Without a configured login, and with the
`files` provider, the check cannot tell a colleague's pulled open run from
one's own, so it fires only while the tracker already shows `in-progress`
and the run file has not been pulled yet.

Rejected: a lock (the `files` provider cannot enforce one across clones,
and a take-over would need an override anyway); an agent or recipe as
assignee (it names a tool, not the person who answers for the work);
deriving the person from the git e-mail (not the tracker login; wrong or
missing often); the token's owner as assignee (the shared account, the
very thing that hides the person).

## Alternatives considered

- A `due` field on deferred conditions ("must be done before phase X"):
  deferred work is a normal work item, parented to the run's epic at phase
  scope or standalone at definition-of-done scope (see Conditional passes),
  and a human can move it to a later milestone. With epic and milestone a
  third due mechanism is not needed, and a date would need its own
  semantics ("next gate after the date") that are hard to test
  deterministically. Overdue is computed from the milestone target.
- A generic "any REST API" adapter: every tracker has its own semantics
  (custom fields, labels, workflows). Instead a small provider interface with
  two implementations, `files` and `youtrack`
  (`scripts/ccpr/engine/workitems/__init__.py` selects between them); a new
  tracker is a new provider.
- Queuing a gate evaluation while the tracker is offline: an unreachable
  tracker yields no verdict and no counted attempt, and the gate is run again
  once it is back (`scripts/ccpr/engine/gate.py`,
  `WorkItemsUnavailableError`).

## Consequences

- One tracker, one truth; conditions survive the run that created them.
- A condition can be silently dropped by closing its item in the
  tracker; that is a tracker workflow decision, not a gate concern.
- The provider seam keeps engine and CLI free of tracker branches, at
  the cost of a lowest-common-denominator item model.

## Accepted risks

- If creating items fails partway, the ones already created stay; ccpr
  does not roll back or retry. The error names them so a rerun does not
  duplicate them.
- The `youtrack` provider updates read-then-write without a remote
  lock: concurrent edits to the same field are last-writer-wins.
- The `files` provider has no tamper check by design (hand-editing is a
  feature); validation on read is its guard.
- Some YouTrack command syntax was unverified against a live instance;
  see `docs/youtrack-provider-manual-check.md`.
