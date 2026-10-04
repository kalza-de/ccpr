# ccpr

ccpr is a process framework for Claude Code. Recipes (a bugfix, a
tutor session, a full software project) define phases, teams of
subagents, exit criteria and a definition of done. A deterministic
engine computes the next step from a per-run state file, and hooks
enforce the rules. It is installed *into* a project as a git submodule
at `.ccpr/` and never writes to your Claude Code configuration beyond
what `init` merges (below). You talk to Claude in natural language; a
small `ccpr` CLI exists for install/update and as an escape hatch.

## Install

```sh
git submodule add <url> .ccpr && .ccpr/bin/ccpr init
```

`init` is technical setup only, safe to run on every clone and in CI:

- copies `agents/*.md` into `.claude/agents/` (plain files, never
  symlinks, each listed in a managed `.gitignore` block so they are not
  committed and every clone re-creates them with `init`; a project's own
  agents stay untouched in `.claude/agents/`, but ccpr cannot use them: recipes
  can only name ccpr's own agents, the team guard blocks any other subagent
  (project-own or a built-in such as `general-purpose`; with no run bound only
  `project-guide`, `wingman`, `Explore` and `claude-code-guide` start), and
  the state guard denies every file write by a subagent it has no ccpr agent
  definition for. A file that isn't a previous `init` copy
  is reported as a conflict, not overwritten),
- creates `.ccpr-local/recipes/` and `.ccpr-state/{runs,inbox/incoming}/`,
- merges its hook registrations plus a `SendMessage` deny rule into
  `.claude/settings.json`, never touching a project's own hooks, deny
  rules, `permissions.defaultMode` or any other entry,
- ends with a self-test of its own writes and exits non-zero if
  anything looks off. With a `ccpr.config.yml` present it also validates
  it and checks the work-item provider: for `youtrack`, that the token
  resolves and an authenticated request succeeds (a broken token or
  unreachable host is a failure); for `files`, a missing state directory
  is only a warning (created on first write). No config is informational.

A second run is idempotent. Without a git repository, `init` offers
`git init` on a TTY; `--non-interactive` fails instead. `--project <dir>`
overrides root detection (default: the parent of `.ccpr/`); `--json`
prints a machine-readable summary with every check result. Interactive
configuration is a separate recipe (`project-setup`), not part of `init`.

ccpr commits the `.ccpr` submodule pointer once, in the setup commit; after a
later `git submodule update` or version bump, the human commits it.

Exit codes: `0` ok, `1` a setup step or the self-test failed, `2` usage
error (project root not found).

## Starting a session

Plain `claude` works as before. `.ccpr/bin/ccpr start [claude-args...]`
is the optional way to have the orchestrator greet first: it replaces
itself with an interactive `claude` in the project root, whose first
message asks for the project state. It needs a terminal.

## Commands

Humans rarely need these: the orchestrator (the main Claude session)
drives the engine itself; a session has `ccpr` on its `PATH`, from any
directory. `.ccpr/bin/ccpr <subcommand>` is the same wrapper for a terminal
outside a session, for when it is stuck, for debugging, and for headless/CI use. Every subcommand calls
only the engine's legal transitions, never a raw field setter.

Resolution rules, the same for every subcommand:

- **Project root**: `--project <dir>`, else the parent of `.ccpr/`.
- **Run**: `--run <id>`, else the open run bound to the session
  (`CCPR_SESSION_ID`, exported by the session-start hook), else the sole
  open run, else an error listing the open runs. Selecting the sole open run
  also binds the session to it, unless the session already has a binding to
  a run file that is currently missing (kept, e.g. after a branch switch);
  without `CCPR_SESSION_ID` it is selected but not bound. A binding to a
  missing or closed run counts as no binding.
- **Config**: `ccpr.config.yml` if present.
- `--json` gives stable-key machine output for every subcommand except
  `sprint run` and `config propose-mappings` (no such flag on either).

| Subcommand | Purpose |
| --- | --- |
| `init` | Install (see above). |
| `check [PATH...]` | Validate recipes, phases, steps, agents and `ccpr.config.yml` (below). |
| `status` | Run, recipe@version, phase, iteration, base commits, next action, effective team, open decisions, deferred work items, last verdict, inbox counts; a `ccpr drift:` line (and a `ccpr_drift` field in `--json`, `null` otherwise) when the ccpr checkout moved since the run started. |
| `next` | Just the next action. |
| `runs` | List open runs (invalid run files as issues). |
| `runs start <recipe> [--work-item <id>] [--at-phase <phase> --iteration <n> --reason "..."] [--take-over]` | Start a run; `--at-phase` starts later, only at a phase boundary, with a mandatory reason. Binds the session if `CCPR_SESSION_ID` is set. A work item is set `in-progress` and assigned to your tracker login. The start is refused (exit `4`, nothing written) when the item is `in-progress` with no open run in this clone, or assigned to someone else; `--take-over` overrides that, only after a human confirmed. |
| `runs select <run-id>` | Bind the session to an open run. |
| `runs upgrade [--run <run-id>]` | Human only (a permission prompt in the main session, denied to subagents). Confirms that a run continues under the ccpr checkout as it is now: sets the run's `ccpr_ref` to the checkout's `HEAD` and its `recipe_version` to the recipe as it resolves now, in one commit whose body names old -> new. Exit `3` when the run was started under the current `HEAD`. Refused, nothing written, when the recipe or the run's current phase no longer exists in this ccpr (the message names `runs abandon` and `runs start --at-phase`). |
| `runs abandon <run-id> --reason <text>` | Human only (a permission prompt in the main session, denied to subagents). Ends a run without completing it (wrong recipe, changed mind). An open run is closed like an abort: one commit with the reason, its work item back to `open` under the abort rules, bindings removed; an already closed run is refused. A run file that does not load or cannot be trusted (old format, schema error, conflict markers, differs from `HEAD`, never committed) is deleted instead, in one commit with the reason (an untracked file is just removed); the tracker is not touched, and a work item still visible in the file is named with the `ccpr item set <id> --state open` to run by hand. Abandoning a loadable run with a work item needs the tracker reachable, because it mirrors the item back to `open` (a down tracker or missing `work_items` config refuses: fix that first); a closed run whose file differs from `HEAD` goes down the delete path. |
| `runs bind <item-id> [--take-over]` | Give a run of a `work_item.mode: later` recipe its work item (typically the epic) once it exists; one-time, then mirrored like a work item given at start, with the same claim check and `--take-over`. |
| `sprint start` | In a phase with `repeat: per-sprint`: create the next sprint (`<KEY> Sprint <N>`, N one above the highest existing number for that key) and record it for the current iteration. Idempotent within an iteration (also after its gate passed); a new iteration or phase resets it. Refused, when none is recorded yet, after the gate passed or while a decision is open. Main session only. |
| `sprint next-item [--json]` | Read-only, open to every role: the next pickable item of the run's current sprint (in the sprint, `ready`, every `depends_on` item `done`; priority, then id), exit `0`; or exit `3` with the reason each unfinished item waits (open with questions, not ready, depends on X, in-progress, resolved). |
| `sprint run [--run <id>] [--timeout <seconds>]` | Human only, in a terminal: denied in every Claude Code session, main session included, because it runs headless sessions for hours. The sprint runner. Works only while the run's current step declares `unattended: true` (today `p5-sprint/build`; recipes without such a step cannot use it). See "The sprint runner" below. |
| `sprint list` | Read-only: the project's sprints. |
| `step done <step-id>` | Mark a step of the current phase done. First commits the files the step declares under `outputs:` (placeholders expanded) as `docs(ccpr): <run> <step> outputs`, by explicit path, so anything else staged stays staged; a declared output that does not exist refuses the step and names the file. An unchanged output makes no commit. |
| `outcome <name>` | Record the phase's declared outcome. |
| `gate` | Evaluate the current gate (phase exit criteria or the definition of done); lists pending review/manual criteria with their judge; records the verdict once nothing is pending. A passing verdict first commits the phase's declared documents (the manifest's `outputs:` plus its steps', placeholders expanded) that exist and changed, as `docs(ccpr): <run> <phase> outputs`, by explicit path, so anything else staged stays staged; a missing one is skipped (the artifact criteria check existence), a directory, a symlinked or an ignored one refuses the pass. Reports when the run closed. |
| `gate --judge <criterion-id>=pass\|fail[:note]` | Supply a judgement (repeatable). All pending criteria of the gate must be judged in one call (one `--judge` each); a partial or non-pending judgement records nothing and exits `2`. A pending `manual` criterion is prompted y/n on a TTY unless `--non-interactive`; a `review` criterion needs an agent's judgement. Inside Claude Code, judging a `manual` criterion (and `decide`) triggers a permission prompt for the human. |
| `decide <decision-id> <option> [--defer "<text>" ...] [--item <id> ...] [--milestone <name>]` | Resolve an open decision (repeat-phase choice, or after three gate failures: `retry`, `pass-with-conditions`, `abort`). `--defer`/`--item`/`--milestone` only with `pass-with-conditions`. |
| `inbox [--all]`, `inbox ingest`, `inbox mark-seen`, `inbox resolve <id> (--ref <ref> \| --reject <reason>)` | `inbox` lists findings (read-only); `ingest` moves the files agents filed in `incoming/` into entries (a summary over 200 characters is truncated, the full text stays in the body) and exits `1` when it rejected a file, naming each with its reason; `mark-seen` resets the "new" count; `resolve` closes an open entry as `converted` (`--ref`: a work-item id or commit hash) or `rejected` (`--reject`: the reason), exactly one of the two. A resolved entry is final; main session only. |
| `item add\|show\|list\|set` | Work items: epic/story/bug/task, state, priority, parent, milestone, sprint. `add` needs `--title --type --priority`; `list` filters by `--epic --milestone --sprint --state`; `--sprint <name>` assigns an existing sprint, `set --clear-sprint` removes it. `--depends-on <id>` (repeatable) on `add` records the items that must be `done` before this one is built; on `set` it replaces the whole list, `--clear-depends-on` empties it; `show` and `list` display it. A ticket keeps unanswered questions under `## Open Questions` and moves an answered one to `## Answered Questions` (`- <date>: <question> -- Answer: <text>`); setting an item `ready` is refused while `## Open Questions` still has entries. Dependencies may cross epics; an unknown id, the item itself or a cycle is refused, and `ccpr check` reports unknown ids and cycles in hand-edited item files. In the `files` provider the list is `depends_on: [ids]` in the item frontmatter, in `youtrack` it is the built-in `Depend` link type ("depends on" / "is required for"), which must exist in the tracker. States: `open`, `ready` (can be built without a human), `in-progress`, `resolved` (built and reviewed, waiting for acceptance), `done`, `wont-do`; `ready` and `resolved` are open work for every gate check. A `youtrack` project that uses `ready` or `resolved` needs an entry for it in `state_map`; without one, setting it fails with a hint and every other state keeps working. `set --state in-progress` assigns the item to your tracker login and is refused (exit `4`) when it is assigned to someone else, unless `--take-over` is given after a human confirmed. |
| `milestone add\|list` | Project-wide milestones (`add <name> [--target YYYY-MM-DD] [--description ...]`). |
| `roadmap` | Read-only view: per milestone, target date, counts, overdue flag, open items; plus open items without a milestone. |
| `config detect\|write\|show\|propose-mappings` | Project configuration (below). |

There is deliberately no `runs close`: a run closes only when `gate`
passes a definition of done or a phase with an `end:...`/`handoff:...`
outcome, or via `decide ... abort`. `runs abandon` is the human-only exception:
it ends a run without completing it and is the way out of a run file that no
longer loads; it sets no field to a value of the caller's choosing.

Exit codes: `0` ok, `1` engine/validation error or a recorded `failed`
verdict, `2` usage error (incl. a partial or misdirected `gate --judge`), `3` nothing to do (e.g. no open run),
`4` a human must confirm first (`runs start`/`runs bind`/`item set --state in-progress` on an item that may be taken;
repeat with `--take-over` once they agreed; without a configured login it leaves the assignee unchanged and warns).
Exit `4` is also what a run-affecting command (`step done`, `outcome`, `gate`, `decide`, `runs bind`,
`sprint start|run`) answers when the ccpr checkout's `HEAD` is not the `ccpr_ref` the run was started under:
it refuses before anything is written, and a human confirms with `runs upgrade` (or ends the run with
`runs abandon`). `status` warns; the other read-only commands work unchanged (`next` names the drift only when the recipe or phase is gone).

Work-item mutation (`item add|set`, `milestone add`) is restricted to
the planning agents and the main session; a subagent may give an item the state `open` only (`--state ready`,
`in-progress`, `resolved`, `done` and `wont-do` are the main session's). The narrow transitions: `item ask <id> "<text>"` (open to
every role) appends a dated question under `## Open Questions` of a sprint item
(at most 2000 characters, one line) and sets the item back to `open`;
`item resolve <id>` (`senior-developer`, main session) moves `in-progress` to
`resolved`; `item accept <id>` moves `resolved` to `done` and `item reject <id>
"<reason>"` moves it back to `in-progress` with the reason dated under `##
Acceptance Log` (both main session only). Design: ADR 0002.

**The sprint runner** (`ccpr sprint run`, started by a human from a terminal, long-running). It refuses
unless the run is open, its current step declares `unattended: true`, the sprint is started and
the main checkout is clean, on a branch, not an `item/*` branch and with no git operation in progress.
Then, per pickable item (`sprint next-item`: `ready`, dependencies `done`), it starts one fresh
`claude -p --permission-mode acceptEdits --allowedTools <rules> --add-dir <project>.worktrees --session-id <id> -- "<prompt>"` session in
the project root, bound to the run through the usual session binding. The prompt names the run, the step
file and the one item. Why `acceptEdits` and `--add-dir`: the session edits files in the item's worktree
(outside the project tree, so `--add-dir`) without a prompt nobody could answer, while every other
command still goes through the project's allowlist and the hooks; a command that is denied cannot ask,
so the session records it as a question in the ticket instead. Never a bypass mode. A headless session cannot ask, so the runner also passes `--allowedTools` for its own sessions only (no project setting changes): Bash for the ccpr wrapper (`ccpr`, `.ccpr/bin/ccpr`), exactly the git forms the build step uses (`status`, `diff`, `log`, `add`, `commit`, `merge`, `rebase`, `branch --list|--merged|--show-current|-d`, `worktree add|remove|list`; no push, reset, clean, config, `branch -D` or `worktree prune`), `cd` (the worktree is entered with `cd <worktree> && ...`) and the project's test command (`commands.tests`, run as `cd <worktree> && <commands.tests>`). Anything else the developer needs must be in the project's allowlist, or the command is denied and becomes a question in the ticket.
After the session (any exit code; killed after `--timeout`, default 10800 seconds, its whole process
group) the runner first checks that the main checkout is as it left it (same branch it started on, clean,
no git operation, no `item/*` branch) and that no commit other than the engine's own (`chore(ccpr): ...`)
touched `.ccpr-state/`, `.claude/`, `.ccpr-local/`, `ccpr.config.yml` or the `.ccpr` pointer; if not, it
stops (it never parks on a bad checkout). Then it reads the item: `done` goes on only if `item/<id>` is merged into the start branch (or was deleted after a merge commit naming `(<id>)`), else the runner stops; an item that reached `wont-do` or left the sprint is recorded, not parked; `open` with a new `## Open Questions` entry is parked; anything else is parked
by the runner with "session ended without result (exit <code>, state <state>); log: <path>". An item
starts at most once per invocation; a failed write stops the runner; Ctrl-C, SIGTERM and SIGHUP kill the
session and stop it with exit `130` and the summary. When nothing is pickable, one closing session completes the step per `build.md`
("Done"), and the runner checks that the step is done. Each session's output is a log under the git
common dir, `<common dir>/ccpr/runner/<run>/<timestamp>-<item>.log` (local, never committed; the path is
printed; a park text in a ticket names it relative to the git common dir and says whether `item/<id>` is merged). The agents' memory under `.claude/agent-memory/` never counts as a dirty checkout or a protected change; `close-stories` commits it. At the end it prints what is done, what is parked (first line of the question) and why it
stopped, and exits `0` only if the step is done. The sessions run with `CCPR_UNATTENDED=1`, which puts the hooks into a stricter mode (no human-only action can be confirmed, no edit of `ccpr.config.yml`, `.claude/settings*.json`, `.claude/rules/**` or `.ccpr-local/**`, and an item can only be set `open` or `in-progress` by hand; see ADR 0001). `CCPR_CLAUDE_BIN` replaces the `claude` binary; it is a
test hook, not a setting.

Sprints: an item carries at most one sprint. The `files` provider keeps the
known sprints in `.ccpr-state/sprints.yml`; the sprint key is `project.key` of
`ccpr.config.yml` if set, else the project folder name. The `youtrack`
provider syncs one multi-version custom field (`work_items.youtrack.sprint_field`,
default `Sprints`; its version bundle lists the sprints, and the key is the
tracker project's short name); it does not use the tracker's agile board, and an
issue holding more than one value in that field is refused, and because
the project is listed as a whole, such an issue blocks listing for the
entire project until the tracker is fixed (trim it to one value). Changing the
key (`project.key`, the folder name or the tracker's short name) restarts the
numbering under the new prefix. A `sprint start` killed after the sprint was created but before the run recorded it leaves a sprint no run holds; the next start creates the following one, and the gap in the numbering is harmless. `sprint start` commits
`.ccpr-state/sprints.yml` itself (like `milestones.yml`: the engine commits every state write at once). Two `workitems`
gate checks read the sprint of the current iteration: `sprint-planned` (at
least one item of the run's epic carries it) and `sprint-done` (every such
item is `done` or `wont-do`, so a `resolved` one still fails; the report lists each with its state).

The `inbox` criterion (`- type: inbox`, no other fields) passes when no inbox
entry is `open` and no finding waits in `incoming/` (not yet ingested), and
otherwise lists the open entry ids and the number waiting. It is a type of its
own, not a `workitems` check: it reads only the inbox and so needs no
work-item provider.

## Validating files: `ccpr check`

`ccpr check [PATH...]` validates recipes, phase manifests, step files,
agent definitions and `ccpr.config.yml` against their schemas (unknown
or missing fields, wrong types, cross-field rules such as "a phase's
`gate_by` agent can't be a member of its own `team`"). With no paths it
scans `recipes/`, `phases/` and `agents/` and also runs the cross-file
resolver; with paths it checks exactly those files (or every `.md` under
a directory) and skips the resolver. Output is one
`path:line: field: reason` line per problem plus a summary. The line
number is best effort: it points at the field's top-level key, or is
omitted.

Exit codes: `0` valid, `1` errors found, `2` usage error (path missing),
`3` nothing to check (zero files; deliberately not `0`).

**Cross-file checks.** The resolver (`ccpr.resolver`) loads every
recipe and phase from all sources and reports unknown `use`/`handoff`/
agent references, duplicate recipe or phase ids across sources,
missing or orphaned step files, and stale `based_on` copies (a warning).

**Reusing a step of another phase.** An entry in a phase manifest's
`steps` list (also inside a `parallel` group) may be written
`<phase-id>/<step-id>`, e.g. `holistic-review/review`. It refers to the
step file `<step-id>.md` of that library phase, looked up in the same
sources as phases (ccpr, shared sources, `.ccpr-local`). The qualified
string is the step's id inside the referencing phase (`ccpr step done
holistic-review/review`, `steps_done`, `ccpr next`). Only the step file is
taken over, not the other phase's manifest, so its exit criteria stay the
referencing phase's business. One level only: the referenced step is a plain
step file, and its agent must exist like a local step's agent. A missing
phase or step, a self-reference and anything but exactly one `/` between two
ids is an error. A step file's frontmatter `id` must equal its file name
without `.md`. A local step `review` and a referenced `holistic-review/review`
in the same phase are two independent steps, each needing its own
`ccpr step done`.

A step file may declare `unattended: true` (default `false`): the step needs no
human while it runs, as one headless session per unit of work. Only an
`orchestrator` step may; recipes cannot declare it. `ccpr next` lists such
steps (`"unattended"` in `--json`). Today only `p5-sprint/build` does.

Every step's agent, local or reused, must be `orchestrator` or a member of the
phase's effective team (the recipe entry's `team` override, else the
manifest's `team`); otherwise `ccpr check` reports the phase, step and agent.
This static rule is deliberately stricter than the run-time team guard: core
agents such as `wingman` or `project-guide`, the `gate_by` agent and review
judges may be spawned at run time, but they may not own a step unless they are
in the effective team.
Sources are tried in order: ccpr's own root, each `recipe_sources`
entry in `ccpr.config.yml`, then the project's `.ccpr-local/`
(`recipes/`, `phases/<id>/...`). A project may add new ids but never
redefine an existing one. Agents load only from ccpr's own `agents/`.

## Subagents

`agents/*.md` ships 15 subagent definitions (e.g. `senior-developer`,
`code-reviewer`, `security-master`, `project-guide`). A recipe phase
names the team allowed to work in it; the hooks enforce that team, so
an agent's `description` is not used for routing and stays short (all
agents are always installed and load into every session). Only
`senior-developer`, `debugger`, `devops` and `pentester` carry `Bash`;
every other role relies on the engine to run checks as `command`
criteria and only judges the result.

## Shipped recipes and phases

- **`tutor`**: explain code or concepts; nothing is shipped. One
  read-only phase, no phase team (the always-available core pack aside); the orchestrator explains directly
  (step `agent: orchestrator`, a reserved value that needs no agent file).
- **`bugfix`**: fix one known bug, test-first. Phases: `triage`
  (`debugger`; outcome `bug` continues, `change_request` or
  `not_reproducible` ends the run), `fix` (`senior-developer`: failing
  regression test, then the minimal change), `review` (`code-reviewer` +
  `senior-developer`, closed by a *fresh* `code-reviewer` re-check,
  diffing from the run's start commit), then `retro`.
- **`inbox-triage`**: work off the open inbox entries, started by hand,
  no work item. One `inbox-sight` phase (team `project-planner` +
  `security-master`, consulted only) of orchestrator steps: `ingest`,
  `sight` (propose a target per entry), `decide` (the human decides per
  entry), `transfer` (carry it out, then `ccpr inbox resolve`). Targets:
  a work item (`ccpr item add`; deferring is one with low priority), an
  instinct (as in `retro`), a constitution rule (written into
  `.claude/rules/constitution.md`, see "Project constitution") or a
  rejection; never an immediate fix, that is a bug item for `bugfix`. Exit
  and DoD: the `inbox` criterion (no open entry, nothing waiting in
  `incoming/`), the phase also a `manual` confirmation by the human. No
  report: the decision lives in the entry's `reference` or `reason`. Then
  `retro`.
- **`project-setup`**: configure `ccpr.config.yml` with the human. One
  `setup` phase of orchestrator steps that drive `ccpr config`
  (`detect`, `write --dry-run`, `write`, `show` plus an `init`
  self-test); never hand-written YAML. Then the shared `specialize`
  steps record the stack in `docs/project/stack.md` and, once the human
  confirmed, give the agents stack rules in their project memory, and the
  `constitution` step writes the project's rules with the human (see
  "Project constitution"). Re-running it reconfigures. See
  `recipes/project-setup.md`.
- **`software-project`**: from discovery to a finished epic. Under
  construction: P0 to P6 exist so far. `p0-discovery` (`konzeptor` +
  `system-architekt`, reviewed by `business-analyst`) interviews the human,
  reviews existing code and tickets, and writes
  `docs/project/discovery.md`; outcome `go` continues, `no_go` ends the run
  as rejected. `p1-concept` (`konzeptor` + `business-analyst`, reviewed by
  `system-architekt`) turns it into `docs/project/concept.md` (features,
  journeys, out of scope, slim business case), then creates the milestones
  and the epic with the human's confirmation and binds the epic to the run
  (`work_item.mode: later`). `p2-validation` (`business-analyst` +
  `senior-developer`, reviewed by `konzeptor`) lists the risky assumptions,
  tests the technical ones with throwaway spikes, collects sourced evidence
  for the rest and writes `docs/project/validation.md`; outcome `proceed`
  continues, `stop` ends the run as rejected. `p3-architecture`
  (`system-architekt` + `devops`, reviewed by `senior-developer`) writes
  `docs/project/architecture.md`; `p3-ux` (`ux-designer`, reviewed by
  `konzeptor`) writes `docs/project/ux.md` and is optional by design (a
  project without a UI passes in minutes); `p3-security`
  (`security-master`, reviewed by `system-architekt`) writes
  `docs/project/security.md`. `p4-planning` (`project-planner` +
  `devops`, reviewed by `system-architekt`) proposes the backlog, sets up
  build, CI and tests, and with the human's confirmation creates the items
  under the epic and the commands in `ccpr.config.yml`; result
  `docs/project/plan.md`. `p5-sprint` repeats once per sprint (the human
  decides after each whether to run another): it plans the sprint from the
  backlog, starts it with the human, builds the ready items one by one
  without a human present (test-first in a worktree per item, reviewed,
  judged by `qa-tester`, merged, set `done`), closes the sprint with the
  human, and ends with a retro and a whole-sprint review; result
  `docs/project/sprint.md`, overwritten by each sprint. `p6-qa` writes and
  runs test cases for the features and every security control, turns each
  failure into a bug under the epic, lets the human decide which bugs block
  the release, fixes the blocking ones test-first, and ends with a retro and
  a whole-phase review; result `docs/project/qa.md`. See
  `recipes/software-project.md`.

Reusable phases in `phases/*/manifest.md`, usable by any recipe:

- **`holistic-review`**: reviews everything a phase/iteration changed as
  one range (`iteration_base..HEAD`) with `code-reviewer` on `opus`,
  writing `docs/reviews/<run>-<phase>-<iteration>.md` (the orchestrator
  writes it, since the reviewer has no `Write`). Its exit criterion is a
  `fresh: true` review, since the phase's only agent cannot be its own
  `gate_by`.
- **`retro`**: the orchestrator reflects on the run's record and on
  the session (above all the human's corrections) and applies 0-3 instincts
  automatically, without asking per instinct: knowledge an agent needs goes
  under `## Instincts` in its `.claude/agent-memory/<agent>/MEMORY.md`,
  below the managed stack block; knowledge for the orchestrator goes into
  `.claude/rules/<topic>.md`. Each instinct is its own commit with an
  `Instinct: <description>` trailer (`Instinct-Revoked:` to reverse). A
  change to the process under `.ccpr-local/` is only proposed in the
  report for the human to decide; never a file inside `.ccpr/`. "Nothing
  learned" is valid. Writes `docs/retros/<run>-<phase>-<iteration>.md`, whose sections are
  the phase's exit check; the human gets a short list of what was written.
  Used by `bugfix` and `inbox-triage` and, as the shared step `retro/reflect`, by
  `p4-planning`, `p5-sprint` and `p6-qa`.

## Project constitution

The rules a project decides on top of the law live in
`.claude/rules/constitution.md`, in the project, not in ccpr. Two sections,
one rule per bullet, ids stable and never reused:

```
## Must

- C1: No personal data leaves the EU.

## Should

- C2: Prefer boring technology.
```

A **Must** rule is never broken, a **Should** rule is advice.

- **Read by**: the orchestrator (Claude Code loads `.claude/rules/` by
  itself) and every subagent (the `SubagentStart` hook hands it the rules,
  read from the file at run time; a missing file adds nothing).
- **Checked by**: a `review` criterion "no Must rule is broken", over the diff
  and the commit messages of the range, in `holistic-review`, in the bugfix
  `review` phase and in `p3-architecture` (decisions in
  `docs/project/architecture.md`; that review may also propose missing Must
  rules to the human), and in `p5-sprint` and `p6-qa` (over the
  iteration). A project without the file passes.
- **Written by**: the human decides, the orchestrator writes. The
  `constitution` step of `project-setup` derives candidates from the code,
  `docs/project/stack.md` and ADRs, asks four fixed questions (data
  protection, hosting, licensing, security) and the human confirms each rule;
  a re-run revises it. An inbox entry can become a rule too
  (`inbox-triage`). `retro` only proposes a change in its report. The state
  guard keeps subagents from writing `.claude/rules/**`.
- **Boundary**: a legal regime that applies (e.g. GDPR) is not a rule; it
  goes to `regulatory:` in `ccpr.config.yml`. The constitution holds what the
  project decides on top of that.

## Project configuration: `ccpr config`

What `project-setup` calls; also usable headless with an `--answers`
file. Root resolution matches `init`.

- **`ccpr config detect [--project <dir>] [--json]`**: local,
  network-free read of the project: languages and frameworks from marker
  files, a git-host guess from the remote URL, whether `docs/` exists,
  suggested test/lint commands, greenfield or not, and whether a config
  exists. Writes nothing.
- **`ccpr config write --answers <file.yml> [--project <dir>]
  [--dry-run] [--json]`**: merges detection with the answers
  (`ccpr.schema.config.SetupAnswers`). A given answer wins; an omitted
  one keeps the existing config's value; an explicit empty list or dict
  clears it. `work_items` is replaced as a whole, not merged, and an
  invalid existing config is not carried over from (a notice on stderr
  says so and names the first issues, in dry-run too). Validates the result, including the regulatory packs ccpr
  ships, shows a unified diff against any existing config, and writes
  atomically. It refuses a symlinked `ccpr.config.yml`. A raw `token` in
  the answers is rejected. `youtrack_credentials` (`token_env` or
  `token_file`, optionally `login`) goes to the user-local credentials file, never into the
  config, and the command prints the exact binding (token source to
  host) before touching the token, in dry-run too. It requires the
  `youtrack` provider.
- **`ccpr config propose-mappings [--project <dir>]`**: for the
  `youtrack` provider, reads `work_items.youtrack` from the config,
  resolves the token from the user-local credentials file (refusing an
  unsafe transport) and prints a type/state/priority mapping proposal
  from the tracker's bundle values (exact matches of ASCII names, case-
  insensitive) and lists the tracker values it did not place as comment
  lines. It takes no token or URL argument and writes nothing.
- **`ccpr config show [--project <dir>] [--json]`**: prints the config on
  disk (none is not an error, exit `0`; a symlink is refused). For
  `youtrack` it reports whether a credentials entry exists and its
  source, never the token.

Exit codes: `0` ok, `1` validation error (nothing is written), `2`
usage error.

### Credentials and security

`ccpr.config.yml` is versioned and reviewed like code, so it names only
the tracker (`base_url`, `project`), never a secret. Tokens live in a
user-local file: `~/.config/ccpr/credentials.yml` (Linux/macOS),
`%APPDATA%\ccpr\credentials.yml` (Windows), or under `CCPR_CONFIG_DIR`.
Entries are keyed by normalised `base_url`. `base_url` must be `https`;
plain `http` only to loopback, or to a literal private IP with
`allow_insecure_http: true` in the credentials entry (never in the
config). This is the one place ccpr writes outside the project. Full
rules, limits and residual risks: [ADR 0003](docs/adr/0003-credentials-outside-the-repository.md).
An entry may also carry `login: <your tracker login>`: the person the
engine assigns work items to (the token belongs to a shared account).
Without it nothing is assigned and the engine says so once. It is not
checked when stored; a tracker that does not know it rejects the
assignment with an error naming the login -- on `runs start` that arrives
after the run exists (a mirror error), so fix the login and assign by hand.
Logins are compared ignoring case. Re-running `config write` keeps the
filed login and shows it in the binding line.
Whoever can edit `ccpr.config.yml` still influences the tracker, the
`recipe_sources` and the `commands` a gate runs: review it like code.

## Hooks

`ccpr init` registers guards (they block; a crash, timeout or malformed
input blocks rather than allows) and context hooks (they never block):

- team guard: only the run's team, judges and a small core pack may start,
- state guard: protects `.ccpr-state/`, `.ccpr-local/`, `.ccpr/`, `.git/`,
  `.claude/rules/` (main session only) and agent memory from writes; a Bash
  command naming `.ccpr-state`, `.ccpr` (as a path word, like `.git`) and the
  like is denied outright, reads included (use Read, or Grep/Glob if your tools include them, or `ccpr status`);
  invoking `.ccpr/bin/ccpr` and the fixed setup-commit `git add`/`git commit`
  form (main session only) are exempt. It also keeps engine
  transitions (`gate`, `step`, `outcome`, `decide`, `runs start|select|bind|abandon|upgrade`, `sprint start|run`,
  `inbox ingest|mark-seen|resolve`) with the main session: a subagent's attempt is denied.
  `ccpr sprint run` is denied in the main session too (a human starts it in a terminal).
  In the main session, `ccpr decide`, `ccpr runs abandon`, `ccpr runs upgrade` and `ccpr gate --judge` on a `manual`
  criterion (or one whose type cannot be determined) raise a permission
  prompt for the human instead of running. The confirmation needs a
  permission prompt: `bypassPermissions` and `dontAsk` cannot show one and
  are denied, and `claude -p` shows none (the hook cannot detect it), so
  human judgements need an interactive session. Prompting in auto mode
  needs Claude Code v2.1.211 or newer,
- MCP tool guard: limits MCP tools per phase (`mcp_tools`),
- SessionStart and UserPromptSubmit context hooks: inject the
  orchestrator brief, open runs (SessionStart adds one line listing the open runs started under another ccpr `HEAD`) and a one-line status,
- SubagentStart context hook: gives every new subagent the project
  constitution's rules (see "Project constitution") and tells a subagent
  named by a current step of the bound run which step document to read first.

`hooks/registry.yml` lists what `init` registers. Each guard needs a
test module under `tests/hooks/` (allowed/forbidden/broken input;
`tests/test_hook_guard_coverage.py` enforces it). Rationale and known
limits: ADRs [0001](docs/adr/0001-write-protection-layers.md) and
[0005](docs/adr/0005-team-mcp-guards-and-context-hooks.md). These are
guard rails against mistakes, not a sandbox against a deliberately
adversarial agent.

## Where things live

| Path | Content |
| --- | --- |
| `agents/`, `recipes/`, `phases/`, `regulatory/` | Shipped subagents, recipes, reusable phases, regulatory packs |
| `orchestrator/BRIEF.md` | Brief injected at session start |
| `hooks/` | Hook entry scripts and `registry.yml` |
| `scripts/ccpr/` | The engine, CLI, schemas and hook logic |
| `schemas/*.schema.json` | JSON Schemas per file kind |
| `docs/adr/` | Design decisions, see the [index](docs/adr/README.md) |
| `.ccpr-state/` (in the project) | `runs/`, `inbox/`, `workitems/`, `milestones.yml`, `sprints.yml` (tracked in the project repository; the engine commits each of its writes itself, at once, and only the files it wrote; ccpr never pushes) |
| `.ccpr-local/` (in the project) | The project's own recipes and phases |
| `.claude/agent-memory/` (in the project) | The agents' project memory, tracked project content. `specialize` writes a delimited block of stack rules at the top of an agent's `MEMORY.md`; the rest of the file belongs to the agent and the retro |

### Git and `.ccpr-state/`

Upgrading from a version before engine writes committed themselves: re-run
`ccpr init` (it creates and commits `.ccpr-state/.gitignore`), then check
plain `git status` (the state guard blocks any command that names
`.ccpr-state`, read-only ones included, also in the main session).
`ccpr inbox ingest` commits leftover inbox entries;
any other leftover change there (work items, `sprints.yml`, `milestones.yml`)
is committed once by hand (in Claude Code: `! git commit ...`). A dirty run
file left by the old version is refused with the fix named (commit it or
check it out).

ccpr never pushes. Every engine write of `.ccpr-state/` (a run file, a work
item, a milestone, the sprint list, an inbox entry) is committed by the engine
itself right away, as `chore(ccpr): ...`, and only the files it wrote. A closed
run stays as a file with `status: closed`. While a merge, rebase, cherry-pick,
revert or `am` is in progress, `.git/index.lock` exists, or paths are still
unmerged, every ccpr command that writes refuses up front and changes nothing;
read-only commands keep working. Finish or abort the git operation, resolve the
conflicts, or have the human delete a stale lock (in Claude Code:
`! rm .git/index.lock`; the guard keeps agents away from `.git`), then repeat
the command. A writing command also refuses while an item's branch (`item/*`, see
`p5-sprint/build`) is checked out in the project root: run ccpr in the main
checkout, never in an item's worktree. Ordinary branches and linked worktrees are
unaffected. `ccpr init` creates `.ccpr-state/.gitignore` (lock and temp files) and `.ccpr-state/inbox/incoming/.gitignore` (findings agents file there stay untracked and do not make the checkout look dirty); in a project from before that, re-run it.
`ccpr init` commits the `.ccpr-state` scaffold it creates (`.gitkeep` files and
those `.gitignore` files) as `chore(ccpr): init state directories`; it commits nothing
else (not `.claude/settings.json`, the root `.gitignore` or `.ccpr-local/`).
`ccpr step done` commits the documents the step declares as its `outputs:` (the
writers of those documents often have no shell); it never pushes and never takes
a file the step did not declare. A passing gate does the same for the phase's declared documents, so an edit made after the last `step done` is committed too. `ccpr config write` writes `ccpr.config.yml` but does not commit it: the
project configuration is the human's to review and commit.

Two separate rules decide what runs when. The git-busy guard asks "does this
command write?" and works by command name: `cli.py` has an explicit read-only
list (`check`, `start`, `status`, `next`, `roadmap`, `runs` list, `runs select`,
`inbox` list, `inbox mark-seen`, `item show|list`, `milestone list`, `sprint
list|next-item`, `config detect|show|propose-mappings`, and any `--help`); every other
command is refused during a git operation, even if a given call would have
written nothing (`gate` with only pending criteria, `config write --dry-run`).
The hook rules ask "who may run it?" (main session, subagent, human prompt).
They are independent: `runs select` and `inbox mark-seen` only write local
state under `.git` and so run during a merge, yet subagents still may not
run them.

Where two branches meet, three files can conflict:

- `milestones.yml` or `sprints.yml` edited on both branches: resolve the YAML
  by hand (keep both lists' entries), `git add` it and finish the merge.
- Inbox entries with the same fingerprint added on both branches (the same
  finding filed twice): keep one file and set `occurrences` to the sum.
- A run file edited on both branches: resolve it, keeping the front matter of
  the branch whose run state is further along. Until then every command naming
  that run says "resolve the merge conflict in <file>".

A run file left uncommitted (a command killed between its write and its
commit) or changed by hand is refused with the way out named: the human runs
`git diff -- <file>`, then `git checkout -- <file>` to drop the change (a file
that was never committed: `rm <file>`, or commit it). In Claude Code, prefix
the command with `!`; the guard keeps agents away from `.ccpr-state/`.

Design decisions:

- [0001](docs/adr/0001-write-protection-layers.md) write protection layers and their limits
- [0002](docs/adr/0002-work-items-and-conditional-gate-passes.md) work items and conditional gate passes
- [0003](docs/adr/0003-credentials-outside-the-repository.md) credentials outside the repository
- [0004](docs/adr/0004-run-state-flow-and-gate-engine.md) run state, flow and gate engine, inbox
- [0005](docs/adr/0005-team-mcp-guards-and-context-hooks.md) team and MCP guards, context hooks

## JSON Schemas

`schemas/*.schema.json` (draft 2020-12) are generated from the
dataclasses in `scripts/ccpr/schema/`, one per file kind, so editors can
complete and validate `ccpr.config.yml`. Regenerate after changing a
schema dataclass (development only):

```sh
PYTHONPATH=scripts .venv/bin/python -m ccpr.schema --write
```

`test_schema_drift.py` fails if the committed files drift. Editors apply
a schema only to plain YAML (`ccpr.config.yml`), not to frontmatter
inside Markdown files; `ccpr check` validates those.

## Requirements

- Python >= 3.10
- git

Set `CCPR_DEBUG=1` to print a full traceback when a command hits an unexpected (non-engine) error; the one-line message and exit code `1` stay the same.

## Tests

Dev dependencies: `pytest` (test runner), `pytest-xdist` (runs the suite in parallel by default) and `ruff` (lint check, run as part of the suite).

```sh
python3 -m venv .venv && .venv/bin/pip install pytest pytest-xdist ruff
.venv/bin/python -m pytest
```

Contribution rules (TDD, commits, docstring conventions): see [CONTRIBUTING.md](CONTRIBUTING.md).
