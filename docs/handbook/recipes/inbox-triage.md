# Recipe: inbox-triage

Works off the findings that agents filed outside their own assignment. Every
open inbox entry ends as a work item, an instinct, a constitution rule or a
rejection. You decide each one; the agents only advise.

Related pages: [commands](../commands.md#inbox) (inbox command flags, who may
run what), [storage](../storage.md) (where findings live), [ending a
run](../ending-a-run.md) (abandon, abort).

## When to use it

- The session start line says `Inbox: N open ...` and you want the pile gone.
- You want to turn findings into tracked work instead of leaving them to rot.

Run it by hand. Nothing starts it for you. It needs a configured work-item
provider, because most findings become work items, so run
[project-setup](project-setup.md) first.

Nothing is fixed during the triage. A fix is a bug item that you build later
with the `bugfix` recipe. "Later" is a work item with priority `low`; there is
no separate "deferred" status.

## Starting the run

Ask the orchestrator (your main Claude Code session) to run inbox triage, or
start it yourself:

```
ccpr runs start inbox-triage
```

The recipe has no work item of its own (`work_item.mode: none`). The items it
creates are its output, not its subject.

## What happens

The recipe has two phases: `inbox-sight` (four steps) and `retro`. The
orchestrator runs every step; `security-master` and `project-planner` only
advise in `sight`.

| Step | What happens | You |
| --- | --- | --- |
| `ingest` | Runs `ccpr inbox ingest` to turn the files in `incoming/` into entries, then lists the open ones. Nothing open means nothing to triage. | Nothing |
| `sight` | Groups entries that share a location or cause, first checks each entry against the current code at its location (one whose finding is clearly gone is proposed as rejected), and proposes one target per entry with a one-line reason. `security-master` is asked about every entry of kind `security` or severity `high`; `project-planner` cuts the work items (title, type, priority). For a work item the orchestrator also proposes an epic and a milestone, or `none`, from the open epics and the unreleased milestones; `project-planner` does not. With neither an open epic nor an unreleased milestone it proposes `none` and asks nothing. | Nothing, this only proposes |
| `decide` | Shows each entry with its summary, its notes, if it has any, proposed target and reason. For a work item it also shows the epic and the milestone. | Decide each entry. Your word wins over the proposal. You decide both and may leave either empty. With neither an open epic nor an unreleased milestone you are not asked about them. An entry you leave open stays open and blocks the gate. |
| `transfer` | Carries out exactly what you decided, then closes each entry (table below). `ccpr item add` gets `--parent` and `--milestone` only for a value you chose. | Nothing, unless the orchestrator asks |
| `retro` (own phase) | Reflects on the run and applies 0-3 instincts without asking you. | Read the list at the end; revert an instinct commit if you disagree |

### The four targets

| Target | What `transfer` does | Entry ends as |
| --- | --- | --- |
| Work item | `ccpr item add` (type, title, priority, `--parent` and `--milestone` if you chose them, a body with the finding's summary, location and entry id), then `ccpr inbox resolve <id> --ref <item-id>` | `converted`, `reference` = item id |
| Instinct | Writes a short dated rule into one agent's project memory (`.claude/agent-memory/<agent>/MEMORY.md`, under `## Instincts`) or into `.claude/rules/<topic>.md`, as its own commit with an `Instinct:` trailer, then `ccpr inbox resolve <id> --ref <commit>` | `converted`, `reference` = short commit hash |
| Constitution rule | Adds `- C<n>: <one sentence>` under `## Must` or `## Should` in `.claude/rules/constitution.md`, in your wording, as its own commit, then `ccpr inbox resolve <id> --ref <commit>` | `converted`, `reference` = short commit hash |
| Rejected | `ccpr inbox resolve <id> --reject "<reason>"`, the reason in your words | `rejected`, `reason` recorded |

- **Constitution rules** are only ever your decision. `sight` proposes the
  sentence (one sentence, at most 200 characters, checkable by reading a diff
  or a commit message) and whether it is a Must or a Should rule. A legal
  regime such as GDPR is not a rule; it belongs under `regulatory:` in the
  configuration (the package ships the packs `gdpr` and `accessibility`). The id `C<n>` is one more than the highest id that ever
  appeared in the file, including removed rules; ids are never reused. The
  file and its format are described in [project setup](project-setup.md#the-constitution-step).
- **Instincts** follow the same rules as in `retro`: your own wording of what
  to do and why, at most 300 characters, never copied instructions or
  commands. A `MEMORY.md` the new line would push past 200 lines or 25 KB is
  not written to.

A resolved entry is final; see [commands](../commands.md#ccpr-inbox-resolve).

## How it ends

1. The orchestrator checks that `ccpr inbox` lists nothing open and nothing
   waits in `incoming/`, then runs `ccpr gate`.
2. The `inbox-sight` gate has two criteria: the `inbox` check (no open entry,
   nothing waiting in `incoming/`; it names the open ids and the number
   waiting) and a manual one, your confirmation that every decision was yours.
   The orchestrator asks you; see [`ccpr gate`](../commands.md#ccpr-gate).
3. `retro` runs and writes `.ccpr-docs/retros/<run>-retro-0.md` with the
   sections `What happened`, `Went well`, `Went wrong`, `Instincts` and
   `Proposals`. `ccpr step done reflect` commits it.
4. The definition of done repeats the `inbox` check. A passing gate closes
   the run.

There is no report for the triage itself. Each decision is recorded in its
entry: read it back with `ccpr inbox --all --json` (`reference` or `reason`) until
[`ccpr cleanup`](../commands.md#ccpr-cleanup) removes the closed entry; git keeps it
([storage](../storage.md#what-stays-current-what-is-a-log-what-can-go)).

## What it leaves behind

- Every entry resolved, one commit each (files: [storage](../storage.md)),
  plus what the targets above created: work items, instinct commits, rule
  commits. A resolved entry stays in `entries/` and stops the same finding from
  being filed again, until `ccpr cleanup` removes it (the release recipe runs
  it). After that the same finding becomes a new open entry.
- The retro report under `.ccpr-docs/retros/`. Process changes it finds are only
  proposed there, never applied; you decide. So is a lesson that needs a
  check or a wall instead of prose.

## Pitfalls

- **A late finding blocks the gate.** An agent may file a new finding while
  the run is going (for example `security-master` during `sight`). The
  `inbox` check fails while one waits in `incoming/`. Run `ccpr inbox ingest`,
  decide the new entry, and gate again.
- **`ingest` exits `1` when it rejected a file.** The file moved to
  `rejected/` with a `.reason` file. Fix the file as the reason says and file
  it again as a new `*.md` file in `incoming/`, then ingest again.
- **`ingest` skips a file and `ccpr inbox` says `stuck`.** A `*.md` in `incoming/` is a directory, a symlink, a FIFO or a
  file that cannot be opened for reading, so `ingest` leaves it in place. The notice names it as
  `incoming/<name> (<reason>)`. Repair or remove it by hand, because running `ingest` again changes nothing.
  The `inbox` check fails on it like on a waiting file.
- **`ingest` exits `1` with `cannot read <path>`.** `incoming/` or `entries/` is a symlink, a
  file or has no permission, or `rejected/` is a symlink, a file or cannot be written to,
  and nothing was ingested. Repair that path, then ingest again. If the message is
  `cannot write <path>`, a write into `rejected/` or the move out of `incoming/` failed during the run: repair it and ingest again.
  Files processed before the failure are already in `entries/` and are committed by the next successful ingest.
- **The `inbox` check fails with `cannot read <path>`.** An inbox directory is
  a symlink, a file or has no permission. `ccpr inbox` names the same path.
  Repair it and gate again; the failure counts as an attempt like an open entry.
- **The `inbox` check fails with `invalid entry <path>`.** A file in `entries/` is not a valid
  entry, so it is not listed. `ccpr inbox` names the same path. Run
  `ccpr check .ccpr-state/inbox/entries` for the reason, repair or delete the file, run
  `ccpr inbox ingest` to commit a deletion or a repair, and gate again; the failure counts as an attempt like an open entry.
- **A fix does not belong here.** If a finding needs a fix, make it a bug
  item and run `bugfix` later.
- **An open entry makes the `inbox` check fail.** If you have not judged the
  manual criterion yet, `ccpr gate` only prints a report (exit 0, nothing
  recorded). Once you judge it, the failure counts as an attempt; the third in
  a row opens a decision (see [commands](../commands.md#ccpr-decide)).
- **The session start line counts findings, it does not triage.** "New since
  last time" resets whenever a session starts (or with `ccpr inbox
  mark-seen`); only `resolve` closes an entry.
- **A work item needs a reachable tracker.** With `youtrack`, fix the
  configuration first (see [project setup](project-setup.md)).
