# 0002 Work items, milestones, and conditional gate passes

- Status: Accepted
- Date: 29.09.2026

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
Mutating verbs are restricted to planning agents and the main session
(see ADR 0001).

**Sprints** follow the milestone pattern: an item carries at most one
`sprint`, the known sprints are listed and created through the provider
(`files`: `.ccpr-state/sprints.yml`; `youtrack`: the version bundle of a
multi-version custom field named by `sprint_field`, default `Sprints`, whose
value ccpr writes and reads as exactly one entry; the tracker's agile board is
not used). Names are `<KEY> Sprint <N>` with a project-wide counter.
`ccpr sprint start` (main session only, an engine transition) records the
sprint of the current iteration in the run file; the `sprint-planned` and
`sprint-done` gate checks evaluate against it.

**Narrow transitions.** Besides the free setter `item set`, four commands
change one thing by rule (`ccpr.engine.itemflow`): `item ask` (a sprint item,
any unfinished state back to `open`, a dated question under `## Open
Questions`), `item resolve` (`in-progress` to `resolved`), `item accept`
(`resolved` to `done`) and `item reject` (`resolved` to `in-progress`, the
reason dated under `## Acceptance Log`, not `## Acceptance`, which
holds the criteria). Text goes in as one line at the end of
its section and never touches another section. Roles are enforced by the
hooks (ADR 0001), so a role that may only ask or judge needs no `item set`.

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
