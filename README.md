# ccpr

ccpr is a process framework for Claude Code. Playbooks (a bugfix, a
tutor session, a full software project) define phases, teams of
subagents, exit criteria and a definition of done; a deterministic
engine computes the next step from a per-run state file, and hooks
enforce the rules. It is installed *into* a project as a git submodule
at `.ccpr/` and never writes to your Claude Code configuration. You
talk to Claude in natural language; a small `ccpr` CLI exists for
install/update and as an escape hatch.

## Install

```sh
git submodule add <url> .ccpr && .ccpr/bin/ccpr init
```

`init` is technical setup only, safe to run on every clone and in CI:
it copies `agents/*.md` into `.claude/agents/` (plain files, never
symlinks, tracked individually in a managed `.gitignore` block since a
project may keep its own agents alongside them), creates
`.ccpr-local/playbooks/` and `.ccpr-state/{runs,inbox/incoming}/`, and
merges its hook registrations plus a `SendMessage` deny rule into
`.claude/settings.json` — never touching a project's own hooks, deny
rules, `permissions.defaultMode`, or any other existing entry. A
second run is idempotent (byte-identical output); a run that finds a
`.claude/agents/<name>.md` that isn't a previous `ccpr init` copy
refuses to overwrite it and reports a conflict instead. It ends with a
self-test that verifies its own writes (agent copies, hook
registrations, the `SendMessage` deny rule) and exits non-zero if
anything looks off. If `ccpr.config.yml` is present, the self-test
also validates it and checks the configured work-item provider is
actually usable: for the `youtrack` provider, that its token resolves
and a real authenticated request against the instance succeeds — a
broken token or an unreachable host is reported as a failure, never
silently treated as "no work-item tracker configured"; for the
`files` provider, a not-yet-created state directory is only a
warning, since it's created lazily on first work-item write, not by
`init`. A missing `ccpr.config.yml` is reported as informational, not
a failure; a later project-setup playbook creates it.

Runs non-interactively by default. If the project isn't a git
repository yet, `init` offers to run `git init` when stdin is a TTY;
pass `--non-interactive` (or run outside a TTY, e.g. in CI) to fail
instead of prompting. `--project <dir>` overrides project-root
detection (normally: the parent of the `.ccpr/` submodule). `--json`
prints a machine-readable summary instead of plain text, including the
full list of self-test check results. Interactive project
configuration (work-item provider, playbook choice, ...) is a separate
playbook, not part of `init`.

Exit codes: `0` — ok. `1` — a setup step or the final self-test
failed. `2` — usage error (the project root couldn't be determined).

## Validating files: `ccpr check`

`ccpr check [PATH...]` validates playbooks, phase manifests, step
files, agent definitions and `ccpr.config.yml` against their schemas
(unknown fields, missing required fields, wrong types, and a handful
of cross-field rules such as "a phase's `gate_by` agent can't also be
a member of its own `team`"). Given no paths, it scans every Markdown
file under `playbooks/`, `phases/` and `agents/`; given paths, it
checks exactly those files (or, for a directory, every `.md` file
under it). Each problem is printed as one `path:line: field: reason`
line, followed by a `<n> file(s) checked, <n> error(s)` summary. The
line number is a best-effort lookup of the offending field's top-level
key: it's omitted when that key can't be located at all, and for a
field nested inside a list (e.g. an error under the third `phases`
entry) it points at the enclosing top-level key rather than that
specific entry.

Exit codes:

- `0` — every checked file is valid.
- `1` — at least one validation error was found.
- `2` — usage error (a given path doesn't exist).
- `3` — nothing to check (zero files found; this is deliberately not
  the same as "0").

## Subagents

`agents/*.md` ships 15 Claude Code subagent definitions (e.g.
`senior-developer`, `code-reviewer`, `security-master`, `project-guide`).
A playbook's phase names the team of agents allowed to work in it; the
engine and its hooks enforce that team, so an agent's `description` is
not used for routing and is kept short — it loads into every session,
since all shipped agents are always installed. Only `senior-developer`,
`debugger`, `devops` and `pentester` carry the `Bash` tool; every other
role is read/write-only and relies on the engine to run checks (tests,
dependency audits, ...) as `command` criteria, judging the result
instead of executing it directly.

## Resolving playbooks: cross-file checks

Per-file validation can't catch a playbook pointing at a phase that
doesn't exist, a phase listing a step with no step file, or a team
referencing an unknown agent -- each of those spans more than one
file. The resolver (`ccpr.resolver`) loads every playbook and phase
across all configured sources and checks those references: unknown
`use`/`handoff`/agent references, duplicate playbook or phase ids
across sources, missing or orphaned step files, and stale `based_on`
copies (reported as a warning, not an error). Agents are only ever
loaded from ccpr's own `agents/` directory -- a shared source or
`.ccpr-local/` can reference an existing agent but not add new ones,
for now.

Sources are tried in order: ccpr's own root, then each
`playbook_sources` entry from `ccpr.config.yml` (in config order),
then a project's own `.ccpr-local/` directory (same sub-layout:
`.ccpr-local/playbooks/`, `.ccpr-local/phases/<id>/...`). A project
may only add new playbook/phase ids this way, never redefine one that
already exists elsewhere.

`ccpr check` runs the resolver automatically when called with no path
arguments, appending its errors to the usual per-file output in the
same `path:line: field: reason` format (cross-file issues have no
line number, since they aren't tied to one YAML block). Explicit path
arguments skip it and keep today's per-file-only behaviour.

## Shipped playbooks and phases

- **`tutor`** -- explain code or concepts; the user learns, nothing is
  shipped. One read-only phase, no subagents: the orchestrator (the
  main Claude Code session) explains directly, using the reserved step
  value `agent: orchestrator` (`ccpr.schema.step.ORCHESTRATOR_AGENT`)
  for a step performed by the orchestrator itself rather than
  delegated to a subagent -- the resolver accepts it without an
  `agents/orchestrator.md` file, and it is never eligible to be
  launched as one.
- **`bugfix`** -- fix a single, already-known bug outside a project's
  own planning flow, test-first. Four phases: `triage` (`debugger`)
  reproduces the report and classifies it into `bug` (continue),
  `change_request` or `not_reproducible` (either ends the run
  immediately -- see `ccpr.schema.playbook.PhaseEntry.outcomes`; both
  target `end:...`, so `flow.gate_passed()` closes the run itself the
  moment `triage`'s own exit criteria pass, no separate `runs close`
  needed -- see "Run state: the engine" below); `fix`
  (`senior-developer`) writes a failing regression test, then the
  minimal change that makes it pass; `review` (`code-reviewer` +
  `senior-developer`) reviews the run's diff and resolves any findings
  before a *fresh* `code-reviewer` re-check closes the phase; then the
  shared `postmortem` phase (see below) closes the run out. `review`'s
  diff range can't use `RunState.iteration_base` the way
  `holistic-review` does -- that value resets to the *end* of the fix
  phase by the time `review` starts, not its beginning -- so it uses
  `RunState.run_base` instead (see below); this playbook's `triage`
  phase only ever writes a documentation note, never production code,
  so `run_base..HEAD` covers exactly the fix phase's own work.
- **`project-setup`** -- configure a project's `ccpr.config.yml` with
  the human. `ccpr init` (above) is technical install only and never
  asks a question; this is where the orchestrator actually detects,
  asks, writes and checks, one phase (`setup`) with four ordered
  `agent: orchestrator` steps and no subagents, same shape as `tutor`.
  Its steps never hand-write YAML -- they drive the `ccpr config`
  command family below (`detect`, then `write --answers <file>
  --dry-run` to show a diff before ever touching disk, then for real,
  then `show` plus a full `ccpr init` self-test). A second run against
  a project that already has a config is a *reconfigure*: `write`
  always diffs against what's there. Also works headless -- a CI job
  or a future hosted service can call `ccpr config write` directly
  with its own answers file, no Claude Code session required. See
  `playbooks/project-setup.md` for the full rationale, including why
  its definition of done uses an `artifact` + two `manual` criteria
  rather than a `command` criterion (a `command` criterion's `run`
  name would have to already exist in the very config being created).

`phases/*/manifest.md` also ships two reusable phases any playbook can
drop into its own `phases` list by id, not tied to `tutor` or to any
one playbook:

- **`holistic-review`** reviews a whole phase/iteration's accumulated
  changes as one range -- `RunState.iteration_base` (recorded when the
  phase/iteration began) to the project's current `HEAD` -- rather than
  repeating each step's own diff. Its one step delegates to
  `code-reviewer` (`model: opus`) and writes
  `docs/reviews/<run>-<phase>-<iteration>.md`; since `code-reviewer`
  carries no `Write` tool, the orchestrator writes that file itself
  from the agent's returned report (see "Judging gates" below for the
  path placeholders and freshness check this relies on). Its gate
  can't use `gate_by` (`code-reviewer` is the phase's only team
  member, and a phase's judge must not also be on its team) -- instead,
  a `review` exit criterion with `fresh: true` has `code-reviewer`
  confirm the report's verdict in a new session, which `fresh: true`
  permits despite being the same role.
- **`postmortem`** reflects on a finished run's own record (handover
  prose, gate verdicts, review reports) and proposes 0-3 learnings,
  each targeting an agent's own `.claude/agent-memory/<agent>/`, a
  project rule under `.claude/rules/<topic>.md`, or a local playbook
  change under `.ccpr-local/` -- never a file inside `.ccpr/` itself.
  "Nothing learned" is a complete, valid result. Its one step
  delegates to `project-planner` (the one shipped role that both
  carries `Write` and already owns planning/tracking work) and writes
  `docs/postmortems/<run>.md`; its exit criterion is `manual` with no
  `gate_by`, so a human -- not an agent -- confirms or declines each
  proposal before anything is applied. An applied proposal is a plain
  commit to its target with an `Instinct: <description>` trailer (a
  later reversal uses `Instinct-Revoked: <description>` instead).

## Run state: the engine

`ccpr.engine` owns the per-run state file that is
the single source of truth for one playbook run:
`.ccpr-state/runs/<run>.md`, YAML frontmatter for structured state,
free Markdown body for handover prose. `ccpr.engine.runs.start()`
creates it and pins `playbook_version`/`ccpr_ref`; `update()` rewrites
fields locally; `commit_boundary()` and `close()` commit it via
`ccpr.engine.gitops.commit_only()`, which restricts a commit to
exactly that one path so anything else staged or modified in the
working tree is never swept in. `ccpr.engine.session` binds a Claude
Code session to a run id under the git common dir, never the working
tree, so a binding is local and never committed. `start()` also accepts
an optional mid-flow entry (`start_phase`/`start_iteration`/`reason`) for
a run that begins later than the playbook's first phase. Deciding what's
due *next* and judging gates are a different module and a later ticket,
respectively -- see "Next-step computation" below.

`RunState.iteration_base` is the project's git `HEAD` sha recorded as a
plain fact whenever a run enters a fresh phase or iteration --
`start()`, a phase advance, and a repeating phase's `next-iteration`
decision all set it, mirroring exactly when `ReadOnlyBaseline` is
recorded and for the same reason: it must never linger from a phase it
no longer describes. A phase/step whose scope is "everything this
iteration changed" (e.g. the `holistic-review` library phase) diffs
from here to the current `HEAD` instead of re-deriving a base from git
log. `None` only when the project had no commits yet at run start
(`start()` only requires a git repository, not an existing commit).
Exposed as `iteration_base` by `ccpr status --json`.

`RunState.run_base` is the same kind of fact, recorded once and never
again: the project's git `HEAD` sha at the moment the run itself
started (`start()` only -- no phase transition touches it). A
phase/step whose scope is "everything this run has changed so far",
regardless of how many phase transitions happened since (e.g.
`bugfix`'s `review` phase, see above), diffs from here instead.
Exposed as `run_base` by `ccpr status --json`.

## Next-step computation: the flow engine

`ccpr.engine.flow` computes what's due next for a run. `next_action()` is
a pure function from a resolved playbook plus a run's current state to
one of a closed set of actions -- `RunSteps` (a step, or a whole
not-yet-done parallel group), `RecordOutcome` (a phase that declares
outcomes needs one recorded), `GateDue`, `DecisionPending` (a repeating
phase waiting on a human's next-iteration/phase-complete choice),
`DodDue`, or `RunFinished` (with an optional `handoff` recommendation).
It never touches disk and never judges a gate itself -- checking exit
criteria is a later ticket's job, this only says what's due.

Four transition functions are the only way to change what `next_action()`
returns next: `step_done()` and `record_outcome()` accumulate facts
without committing; `gate_passed()` and `decide()` cross a phase boundary
(or resolve a repeat-phase decision) and always commit exactly one git
boundary. Phase order always comes from the playbook itself -- nothing
here can set a run's phase to an arbitrary value, so skipping a phase or
going back is structurally unreachable, not just discouraged. A run can
also start later than a playbook's first phase (`runs.start(...,
start_phase=..., reason=...)`), but only at a phase boundary, with a
mandatory reason recorded on the run.

## Judging gates: the gate engine

`ccpr.engine.gate` judges whatever the flow engine
says is due -- a phase's exit criteria, or the playbook's definition
of done. `evaluate(resolution, project_root, run_id, config)` runs
every machine-checkable criterion (`artifact`: file/section existence,
a required section matched only as an actual Markdown heading, never
a substring; `command`: a `ccpr.config.yml`-configured command run
with an argument list, never a shell) and reports every other one
(`review`, `manual`, a path-less `artifact`) as `pending` with its
judge -- it never writes to the run file.
`record_verdict(..., judgements={...})` re-runs those same checks (a
supplied judgement can never override a machine result), requires a
`(passed, note)` judgement for every criterion still pending, then
writes the verdict: a pass advances the run (`flow.gate_passed()`, or
`runs.close(..., "done")` for a passed DoD); a failure is recorded and,
on the third in a row, opens a structured decision (`retry`,
`pass-with-conditions`, `adjust-playbook`, `abort`) that only
`decide_gate()` can resolve. A `pass-with-conditions` decision creates
a new work item per `--defer` and/or links an existing one per
`--item` (an optional `--milestone` applies to the created ones), and
records every id on the run's `deferred_items` (IC-17, IC-52) -- the
item's own state in the work-item tracker is what "done" means from
here on, tracked independently of this run.

A passed phase gate whose recorded outcome targets `end:<reason>` or
`handoff:<playbook>` closes the run right there, inside
`flow.gate_passed()` -- see "Run state: the engine" above and that
function's docstring for exactly when and why (its own exit criteria
have always already passed by that point, so this never skips
anything the phase itself required). `GateReport` (what `evaluate()`
and `record_verdict()` both return) carries `closed`/`result`/`handoff`
so a caller learns about it without a second lookup.

An `artifact` criterion's `path` may reference the run currently being
judged via the placeholders `{run}`, `{phase}` and `{iteration}` --
e.g. `docs/reviews/{run}-{phase}-{iteration}.md` for an artifact meant
to be produced fresh each time a phase/iteration runs. `ccpr.engine.gate`
substitutes them (plain string replacement, not a format-string parse,
so an unrelated `{` elsewhere in a path can't raise) right before
resolving the path; nothing else in ccpr expands them, so a literal
placeholder checked outside a gate (e.g. `ccpr check`) is simply not a
real file, not an error. `fresh_head: true` adds a second check on top:
the artifact's frontmatter must carry a `reviewed_head` field equal to
the project's current `HEAD` sha (the full 40-character value -- a
short/abbreviated sha is rejected outright, since it could otherwise
coincidentally satisfy a substring-style comparison), so a report
written for an earlier commit stops satisfying the criterion the
moment the working tree moves on and a re-review is genuinely needed.

A phase manifest's `read_only: true` adds a `read-only` criterion: the
engine snapshots the project's git `HEAD` and a hash of `git status
--porcelain=v1 -z` (paths under `.ccpr-state/` excluded) when the run
enters the phase, and the gate fails if either changed. A project's
`ccpr.config.yml` can activate one or more shared **regulatory packs**
(`regulatory/<name>.md`, shipped under ccpr's own root) -- a pack
criterion applies to a phase whenever any of its tags matches the
phase manifest's `tags`.

## The inbox

A finding an agent makes outside its own assignment (see
`agents/code-reviewer.md`'s Operating Rules) is filed as one file in
`.ccpr-state/inbox/incoming/<name>.md` -- that's the agent's only
interaction with the inbox. `ccpr.engine.inbox.ingest()` is the other
side: it validates each incoming file against
`ccpr.schema.inbox.InboxEntry`, normalizes it, and either promotes it
to `.ccpr-state/inbox/entries/<fingerprint>.md` -- deduplicated by a
fingerprint over its kind/location/summary, bumping an `occurrences`
counter on a repeat instead of writing a second entry -- or moves it
to `.ccpr-state/inbox/rejected/<name>.md` with a sibling `.md.reason`
file, so a malformed finding is never silently dropped. `counts()` and
`list_entries()` read entries back for a dashboard-style view (open,
high-severity, new-since-last-shown); `set_status()` records later
triage (`converted` with a reference, `rejected` with a reason). v1
only collects and shows findings -- it never blocks a gate.

## Engine commands (escape hatch)

Humans never *need* these -- the orchestrator (main Claude session)
drives the engine through natural language and its own tool calls.
`.ccpr/bin/ccpr <subcommand>` exists for when the orchestrator is
stuck, for debugging, and for headless/CI use. Every subcommand only
ever calls the engine's already-legal transitions (never a raw field
setter); `tests/test_cli_engine_no_backdoor.py` guards that statically.

Project root, run selection and config are resolved the same way for
every subcommand below:

- **Project root**: `--project <dir>`, else the parent of the `.ccpr/`
  submodule ccpr is running from.
- **Run**: `--run <id>`, else the run bound to the current session
  (`CCPR_SESSION_ID`, exported into a session's environment by another
  ticket's session-start hook), else the sole open run, else an error
  listing the open runs and asking for `--run`.
- **Config**: `ccpr.config.yml` if present (a `command` exit/DoD
  criterion needs its `commands` mapping; a validation error there
  exits 1 with the schema issues).

`--json` prints a machine-readable, stable-key summary instead of
plain text for every subcommand.

| Subcommand | Purpose |
| --- | --- |
| `status` | Run, playbook@version, phase, iteration, iteration base commit, run base commit, next action, effective team, open decisions, deferred work items, last gate verdict, inbox counts. |
| `next` | Just the next action -- the same computation as `status`, concise. |
| `runs` | List every open run (and any invalid run file as an issue). |
| `runs start <playbook> [--work-item <id>] [--at-phase <phase> --iteration <n> --reason "..."]` | Start a new run; `--at-phase` begins it later than the playbook's first phase (only at a phase boundary, with a mandatory `--reason`). Binds the session when `CCPR_SESSION_ID` is present. |
| `runs select <run-id>` | Bind the current session (`CCPR_SESSION_ID` required) to an existing open run. |
| `step done <step-id>` | Mark a step of the current phase done. |
| `outcome <name>` | Record the current phase's declared outcome. |
| `gate` | Evaluate the current gate (a phase's exit criteria, or the playbook's DoD) and print the report; pending review/manual criteria are listed with their judge. Auto-records the verdict once nothing is left pending. Prints a `run closed: ...` line (and `--json`'s `closed`/`result`/`handoff` keys) when this verdict closed the run -- a passed DoD, or a phase gate that passed with an `end:...`/`handoff:...` outcome. |
| `gate --judge <criterion-id>=pass\|fail[:note]` | Supply a judgement for a pending criterion (repeatable); once every pending criterion has one, records the verdict. A still-pending `manual` criterion is additionally offered as an interactive y/n prompt in a TTY, unless `--non-interactive`. A `review` criterion is never prompted interactively -- it needs an agent's actual judgement (the orchestrator or `claude -p` headless), not a bare confirmation. |
| `decide <decision-id> <option> [--defer "<text>" ...] [--item <id> ...] [--milestone <name>]` | Resolve an open decision -- routed to `flow.decide()` (a repeat-phase decision) or `gate.decide_gate()` (a decision opened after three consecutive gate failures: `retry`, `pass-with-conditions`, `adjust-playbook`, `abort`), by the decision id's shape. `--defer`/`--item`/`--milestone` are only valid with `pass-with-conditions`: `--defer` creates a new work item per occurrence, `--item` links an existing one, `--milestone` applies to the created ones. |
| `inbox [--all]` | Ingest `incoming/`, then show counts and open entries (`--all` for every status). |
| `inbox mark-seen` | Record "now" as the inbox's last-seen marker (resets the `new` count). |

There is deliberately no `runs close`: a run only ever closes through
`gate` reaching a passed DoD, `gate` passing a phase whose recorded
outcome targets `end:...`/`handoff:...`, or `decide ... abort` --
adding a direct close would itself be exactly the kind of raw
state-setter this CLI must not expose.

Exit codes: `0` -- ok. `1` -- an engine/validation error, or a
recorded gate verdict of `failed`. `2` -- usage error (bad flags, an
ambiguous run selection, a malformed `--judge`/`--defer`/`--item`). `3` --
nothing to do (e.g. no open run for `status`/`next`).

## Project configuration: `ccpr config`

`ccpr config detect|write|show` is what the `project-setup` playbook's
steps actually call -- the orchestrator never hand-writes
`ccpr.config.yml` YAML, and the same commands work headless (a CI job,
a future hosted service) with their own `--answers` file, no Claude
Code session required. Project root resolution matches
`ccpr init`: `--project <dir>`, else the parent of the `.ccpr/`
submodule.

- **`ccpr config detect [--project <dir>] [--json]`** runs
  `ccpr.setup.detect` -- a local, network-free read of the project:
  languages/frameworks from marker files (`pyproject.toml` ->
  `python`, `package.json` -> `node` plus a framework guess from its
  dependencies, `go.mod` -> `go`, `Cargo.toml` -> `rust`,
  `pom.xml`/`build.gradle` -> `java`), a git host guess from the
  remote URL (`github`/`gitlab`/`forgejo-gitea`/`other`/`unknown` --
  never a live check against the host, just a string heuristic),
  whether `docs/` exists, suggested test/lint commands per detected
  language, whether the project looks greenfield (very few/no commits
  and no recognised source markers), and whether a `ccpr.config.yml`
  already exists. Never writes anything.
- **`ccpr config write --answers <file.yml> [--project <dir>]
  [--dry-run] [--json]`** merges a detection run with the given
  answers file (`ccpr.schema.config.SetupAnswers` -- work-item
  provider, companion level, project type/git host overrides,
  default playbook, regulatory, commands; reuses
  `WorkItemsConfig`/`YouTrackConfig` verbatim, so a raw `token` field
  is rejected by the generic schema loader's unknown-field check, not
  by a convention a caller has to remember never to write one). An
  answer that's actually given always wins; an *omitted* answer
  carries the matching field's value over unchanged from any existing
  `ccpr.config.yml` on a reconfigure instead of silently dropping or
  replacing it with a fresh guess (`commands` alone falls back to a
  fresh detection suggestion only when there's no existing config to
  carry over from) -- an explicit empty list/dict (`regulatory: []`)
  still clears a field outright, so a reconfigure can deliberately
  remove a previously-set value. Validates the merged result against
  `ProjectConfig` and against the regulatory packs ccpr actually ships,
  resolved exactly the way `ccpr.engine.gate` resolves them at gate
  time (`ccpr.engine.gate.load_regulatory_pack()` -- kebab-case name,
  file presence, *and* that it actually parses as a valid
  `RegulatoryPack`, not just a matching filename): an invalid pack name
  is rejected here rather than being written and only failing later, at
  gate time, with `UnknownRegulatoryPackError`. Shows a unified diff
  against any existing `ccpr.config.yml` (a second run is a
  *reconfigure*, not a fresh write), and writes atomically unless
  `--dry-run`. Refuses outright, writing nothing, if `ccpr.config.yml`
  is itself a symlink, rather than silently reading through it for the
  diff. `--answers` is required. An answers file's `youtrack_credentials`
  (`token_env`/`token_file`, reusing the same schema `credentials.yml`
  itself uses) never ends up in `ccpr.config.yml` -- it's sent to the
  user-local credentials file instead (`ccpr.credentials.
  upsert_credential()`, preserving every other host's entry already
  there), bound to the merged config's own
  `work_items.youtrack.base_url`. In both dry-run and real mode, plain
  text and `--json`, the command states the exact binding it's about
  to make (or would make) -- `binding $YOUTRACK_TOKEN to
  https://yt.example in <credentials_path>`, or `credentials_source`/
  `credentials_base_url`/`credentials_path` for `--json` -- before ever
  touching the token value, so a tampered answers file (or a
  prompt-injected setup agent) can't bind an unrelated secret to an
  attacker-controlled host unseen. Given without a `youtrack` work-item
  provider, it's rejected as a validation error and nothing is written.
  See "Security notes" below for why the token source lives outside
  the repo at all.
- **`ccpr config show [--project <dir>] [--json]`** prints the
  `ccpr.config.yml` that's actually on disk. No file present is not an
  error -- it prints an informational message (or `{"exists": false,
  ...}` for `--json`) and exits `0`. Also refuses, rather than
  dereferencing, a symlinked `ccpr.config.yml`. For a `youtrack`
  provider, also reports whether a matching credentials entry exists
  (`youtrack credentials: found (...)`/`not found`, or
  `youtrack_credentials: {exists, source}` for `--json`) -- the token
  source (an env var name or a file path), never the token value.

Exit codes: `0` -- ok (including "no config yet" for `show`). `1` -- a
validation error (invalid answers, an invalid merged config, an
unknown regulatory pack, or an existing config that fails schema
validation for `show`) -- `write` never writes anything in any of
these cases. `2` -- usage error (a bad flag, an unresolvable project
root, a missing `--answers` file).

### Security notes

`ccpr.config.yml` is a versioned, committed file -- it gets the same
scrutiny as any other file in the repo, which in practice means
**whoever can get a change into it can also change what's under
`.ccpr/`**, since both are reviewed (or not) by the same process. That
used to matter for the `youtrack` work-item provider in a very
concrete way: before a token source moved out of it, `ccpr.config.yml`
could name an arbitrary environment variable or file path as
`token_env`/`token_file` *and* the host that token got sent to
(`base_url`) -- a single tampered line in a reviewed-like-code file
controlled both which secret got read and where it went.

The fix is a split:

- `ccpr.config.yml`'s `youtrack` block only ever carries `base_url`
  and `project` -- which tracker, not which secret. A `token_env`/
  `token_file` found there is rejected hard (no compatibility shim,
  see `ccpr.schema.config.YouTrackConfig`).
- The token source lives in a **user-local credentials file**
  (`ccpr.credentials`), outside the repo entirely: `~/.config/ccpr/
  credentials.yml` on Linux/macOS, `%APPDATA%\ccpr\credentials.yml` on
  Windows, or wherever `CCPR_CONFIG_DIR` points (mainly for tests and
  containers -- never point it at a directory something else writes
  to unsupervised). Entries are keyed by the tracker's `base_url`
  after normalisation (scheme, lowercased host, explicit/default port,
  path without a trailing slash), so a token is only ever sent to the
  exact host it was filed under -- never a partial or fuzzy match.
  `ccpr config write --answers <file>` (its `youtrack_credentials`
  field) and a future non-file work-item provider both go through this
  same module rather than each inventing their own lookup.
- `base_url` itself must be `https`, except for a loopback host
  (`localhost`/`127.0.0.1`/`::1`) used by local test servers, or a
  **literal private IP** (`10.0.0.0/8`, `172.16.0.0/12`,
  `192.168.0.0/16`, `fd00::/8`) -- enforced at schema validation, so
  `ccpr check` catches a plain-http tracker outside these ranges
  before it's ever used to send a token anywhere. `100.64.0.0/10`
  (CGNAT, RFC 6598) is deliberately excluded even though it's also
  non-routable -- it's ISP-shared address space, not a network a
  single operator actually controls, so an arbitrary other customer
  behind the same carrier-grade NAT could hold the same address. A
  hostname is never eligible for the private-IP exception, even one
  that currently resolves to a private address -- no DNS resolution
  happens in this check, and a name that resolves privately now can
  resolve elsewhere at request time. Several known filter-bypass
  tricks (an IPv4-mapped IPv6 literal, `user@host` userinfo on either
  a loopback or a private-IP host, an IPv6 zone/scope id like
  `fd00::1%eth0`, an out-of-range port, a malformed bracketed IPv4
  address) are rejected rather than unwrapped. Both this schema check
  and the token gate below classify a `base_url`'s host through the
  exact same function (`classify_plain_http_host()`), so they cannot
  drift apart on what counts as safe. Allowing the *config* to name a
  private-IP `http://` host is only half the picture -- see the
  `allow_insecure_http` opt-in below for the part that actually
  controls whether a token is ever sent there.
- `ccpr.credentials.resolve_token()` is deny-by-default, not an
  allow-match on `"https"`/`"http"`: it hands out a token for an
  `https` `base_url` unconditionally, for a plain-http one only when
  `resolve_token()` independently re-classifies its host as eligible
  (a hostname, a public IP, or anything ambiguous is refused outright,
  **regardless of any opt-in**; only a literal private IP additionally
  requires its **user-local** credentials entry to set
  `allow_insecure_http: true`, and a loopback host never needs it at
  all) -- and refuses *every other scheme* outright too, including an
  empty one (a protocol-relative `base_url` like `//10.0.0.5/...`), a
  `base_url` with no scheme at all, or a foreign one (`ftp://...`):
  nothing gets a token just because `resolve_token()` has never seen
  its scheme before. The opt-in field only ever lives in
  `credentials.yml`, never in the versioned `ccpr.config.yml` (which
  could otherwise grant itself the exemption by tampering with a
  single line). `resolve_token()` enforces all of this for every
  current and future work-item provider that calls it, independently
  of whether `base_url` ever passed schema validation in the first
  place; a refusal raises `CredentialsError` naming the `base_url` and
  (for the private-IP case) the exact line to add, rather than
  silently sending the token or degrading to "no token". The opt-in is
  a no-op on an `https` or loopback entry. `ccpr config show` and the
  session-start brief both surface a plain-text warning (`token is
  sent unencrypted to <base_url> (...)`) whenever the opt-in is
  actually in effect for a private-IP host -- never the token value
  itself.
- **Residual risk of the opt-in:** `allow_insecure_http` only makes
  sense when the route to that private IP is itself encrypted end to
  end (e.g. a VPN tunnel terminating at the tracker host) -- `ccpr` has
  no way to verify that. If that tunnel is down and the local network
  happens to reuse the same private address range for something else,
  the token is sent in clear text to whoever holds that address on the
  network actually in use at the time.
- No match between a configured `base_url` and a credentials entry is
  a hard failure with no request sent -- never a silent fallback to
  "no token" or a fuzzy nearest-match guess.
- Before the live self-test request (`ccpr init`'s
  `workitems-youtrack-checking` check) *and* before `ccpr config
  write` ever binds a source to a host (dry-run or real, plain text or
  `--json`), the host and the token's *source* (a token file path or
  an env var name) are shown -- never the token value itself.
- The credentials directory and file are created with restrictive
  POSIX permissions (`0700`/`0600`) from their very first byte on
  disk -- no window where either briefly exists with looser,
  umask-dependent permissions. Before reading or writing, `ccpr`
  also refuses (rather than silently trusting) a credentials directory
  or file that's a symlink, not owned by the current user, or
  group/world-writable; Windows skips the ownership/permission check
  (no `os.getuid()`/POSIX mode bits there) but still refuses a
  symlink. A resolved credentials directory that lives *inside* the
  project itself is refused outright, too -- a project-controlled
  `.envrc`/direnv setting `CCPR_CONFIG_DIR` to somewhere under its own
  checkout would otherwise silently defeat the entire "outside the
  repo" guarantee above; point `CCPR_CONFIG_DIR` (if you set it at
  all) somewhere direnv-scoped project settings can't reach.
- An IPv6 literal `base_url` (`https://[2001:db8::1]:8443/...`) keeps
  its brackets through normalisation, so it round-trips as a valid URL
  instead of colliding on the address's own colons.

None of this makes `ccpr.config.yml` any less worth reviewing:
whoever can edit it can still point a project at a different
already-configured tracker, add `playbook_sources`, or change which
`commands` a gate's `command` criterion runs. It only removes the one
thing a versioned file should never be able to do on its own: name an
arbitrary secret and have it sent somewhere.

## JSON Schemas

`schemas/*.schema.json` (draft 2020-12) are generated from the
dataclasses in `scripts/ccpr/schema/` — one file per ccpr file kind —
so editors can offer autocompletion/validation for `ccpr.config.yml`.
Regenerate them after changing a schema dataclass:

```sh
PYTHONPATH=scripts .venv/bin/python -m ccpr.schema --write
```

This is a development-only command; a test (`test_schema_drift.py`)
regenerates every schema in memory on each run and fails if the
committed files no longer match, so the two can't silently drift
apart. Note that editor JSON Schema support only applies to
`ccpr.config.yml` itself (plain YAML) — it does not cover YAML
frontmatter embedded inside Markdown files (playbooks, phase
manifests, step files, agent definitions), since no common editor
resolves a JSON Schema against a frontmatter block today. `ccpr check`
is what validates those.

## Hook guards

Rules are enforced with Claude Code hooks: small scripts registered
in `.claude/settings.json` or a subagent's frontmatter that receive a
JSON payload on stdin and decide whether an action goes ahead. A hook
command that crashes exits 1, which Claude Code treats as a
*non-blocking* error — the action goes through — so a naive guard
fails open on its own bugs. The same is true if a hook simply hangs:
Claude Code's own hook timeout (600 seconds by default for a `command`
hook) is also non-blocking on expiry — a stalled hook doesn't gate the
action either. `scripts/ccpr/hooks/harness.py` closes both gaps: a
guard is written as a pure `decide(payload) -> Decision` function, and
`run_guard()` funnels every failure mode (bad stdin, an exception, an
unexpected return value, a missing/wrong-typed field, or exceeding its
own — much tighter — wall-clock deadline) through exit 2, which blocks
unconditionally. Guard entry scripts live under `hooks/`; each one
needs a test module under `tests/hooks/` covering three mandatory
cases (allowed/forbidden/broken input) per the template in
`tests/hooks/helpers.py` — `tests/test_hook_guard_coverage.py` fails
the suite if any guard is missing that coverage.

`hooks/registry.yml` declares which of those guard scripts `ccpr init`
actually registers into a project's `.claude/settings.json` (schema:
`scripts/ccpr/schema/hook_registry.py`); `hooks/example_guard.py` is a
test fixture for the harness itself and is deliberately not listed
there.

Three production guards are registered so far.

The **team guard** (`hooks/team_guard.py`, logic in
`scripts/ccpr/hooks/team.py`): a `PreToolUse` guard on `Agent`/`Task`
calls that only lets a subagent start if it's in the current run's
core pack, effective team, or judges (the phase's `gate_by`/review-
criterion reviewers, plus the playbook's DoD judges once the DoD is
due). The core pack is `project-guide`, `wingman`, and Claude Code's
own read-only built-ins `Explore` and `claude-code-guide`; every other
built-in (`general-purpose`, `Plan`, `statusline-setup`, ...) is only
allowed if a playbook's team/judges lists it explicitly. No bound run
means only the core pack may start; every other inconsistency (an
unresolvable playbook, a missing/invalid run file, an unsafe session
id) fails closed.

The **state guard** (`hooks/state_guard.py`, logic in
`scripts/ccpr/hooks/state.py`): a `PreToolUse` guard on
`Write`/`Edit`/`MultiEdit`/`NotebookEdit`/`Bash` calls that denies a
write-shaped call into a path only the engine itself, or only the main
session, may write. This is what closes the team guard's own
known-limitation writeup below: `.ccpr-state/runs/**` (the run files
the team guard trusts) is denied to everyone, for both file tools and
a best-effort pattern match over `Bash`; `.ccpr-state/inbox/**` allows
only creating a brand-new `*.md` file directly in `incoming/`, never
editing or overwriting one; `.ccpr-state/**` is otherwise denied
entirely; `.ccpr-local/**` (project playbook overrides) is main-
session-only; `.ccpr/**` (the submodule) is denied to everyone;
`.claude/agent-memory/<name>/**` restricts a subagent to its own
directory, with a **read-only agent** (one whose `tools:` frontmatter
carries neither `Write` nor `Edit`) restricted to *only* that
directory for every write, anywhere -- and, since a `Bash` command
can't be verified to stay that narrowly scoped, denied write-shaped
`Bash` usage outright instead; and `.git/**` (including the tamper
check's own local hash store below) is denied to everyone too,
checked both as an ordinary project-relative path and, independently,
as the resolved git common dir itself, since a linked worktree's
common dir resolves entirely outside that worktree's own project root.
All paths are resolved (`..`, symlinks, relative-vs-absolute,
case-folded) before a rule is applied, so a path trick can't slip past
a literal-prefix check; anything that can't be resolved at all fails
closed. The `Bash` rule is an allowlist (a small, closed set of
commands verified read-only), not a blocklist of write commands --
enumerating every way to write a file is a losing game a security
review demonstrated in practice (`git apply`/`git update-index`
neither look "write-shaped" by keyword nor get caught by one).

Defense in depth: even if a write somehow bypasses this guard (a gap
in the `Bash` pattern matching, a future tool this harness doesn't
cover yet, filesystem access entirely outside Claude Code), the engine
itself no longer simply trusts a run file's on-disk content --
`ccpr.engine.integrity` hashes the frontmatter text of every engine
write under the git common dir and verifies it (or the last git-
committed version, for a teammate's pulled change) on every engine
read, raising `RunTamperedError` otherwise; the team guard already
fails closed on any exception `decide()` raises, so a hand-edited run
file is blocked whether or not the state guard's own pattern matching
caught the write that produced it. See
`scripts/ccpr/hooks/team.py`'s and `scripts/ccpr/engine/integrity.py`'s
module docstrings for the full writeup, including each guard's
documented, accepted limits (a `Bash` command hidden behind command
substitution, an unresolvable `agent_type` on a payload this guard
can't otherwise identify, ...).

The **MCP tool guard** (`hooks/mcp_guard.py`, logic in
`scripts/ccpr/hooks/mcp.py`): a `PreToolUse` guard, matched on
`mcp__.*`, that restricts which MCP tools the current run's phase may
call. A phase manifest's optional `mcp_tools` field is a list of glob
patterns matched against a tool call's full name
(`mcp__<server>__<tool>`, e.g. `mcp__github__*` or
`mcp__youtrack__get_issue`) -- a playbook's phase entry may override
it, the same override semantics the team guard already uses for
`team`. Leaving the field undeclared (the default) keeps that phase
unrestricted; declaring it as a list, even an empty one, restricts
every MCP tool call to only what matches -- an empty list denies MCP
tools outright. This applies identically to the main session and to
any subagent call. No run bound to the session is the one deliberate
exception to this guard's own fail-closed default: there is no phase
to restrict by in that case, so every MCP tool stays unrestricted,
same as the team guard's core-pack-only default is itself the
stricter case, not the looser one. Every other inconsistency (a bound
run that isn't open, a phase no longer in its playbook, an
unresolvable playbook, a missing/tampered run file, an unsafe session
id) fails closed, exactly like the team guard. Matching is
case-sensitive (`fnmatch.fnmatchcase()`, not the case-folding
`fnmatch()`) so the guard's behaviour doesn't depend on which OS it
runs on.

## Session context: the SessionStart/UserPromptSubmit hooks

Two more hooks are registered by `ccpr init`, but they are **context
hooks, not guards**: `hooks/context/session_start.py` and
`hooks/context/prompt_status.py` (logic in `scripts/ccpr/hooks/context.py`,
run through `scripts/ccpr/hooks/context_harness.py` instead of the
guard harness) never block anything -- verified against
https://code.claude.com/docs/en/hooks (fetched 24.09.2026): exit code
2 blocks the prompt outright on `UserPromptSubmit`, and even on
`SessionStart`, where it happens to be non-blocking, it still surfaces
as a noisy error notice. Both events add plain stdout to the model's
context automatically on exit 0, so neither hook needs the JSON
`hookSpecificOutput.additionalContext` envelope. Every internal
failure (bad stdin, an exception, a deadline overrun) degrades to a
single `[ccpr] <name> unavailable: <reason>` line instead. The naming
convention (`hooks/context/*.py`) is also what keeps these two out of
the guard-coverage meta-test: `hooks/*.py` is scanned non-recursively,
so a script one directory deeper is never discovered by it; a lighter
meta-test (`tests/test_hook_context_coverage.py`) requires the same
kind of full coverage from a context hook's own test module instead
(`"normal"`/`"degrades_gracefully"` in place of a guard's
`"allowed"`/`"forbidden"`/`"broken_input"`).

**SessionStart** injects the orchestrator brief (`orchestrator/BRIEF.md`,
shipped separately so it can be read and updated on its own), the
open-runs choice list, the session's own bound run if any, an inbox
summary (only the three counts from `ccpr.engine.inbox.counts()` --
never an entry's own `summary`/`location` text, which can be agent- or
attacker-written, see that module's docstring), a `ccpr.config.yml`
hint if it's missing, and any failing `quick=True` self-test check. It
also exports `CCPR_SESSION_ID` (the hook payload's `session_id`,
sanitized) via `$CLAUDE_ENV_FILE` -- verified (same fetch) to be a
file path Claude Code provides to a `SessionStart` hook, which it
sources into every later `Bash` tool call in the session once the
hook appends `export NAME=value` lines to it. If a future Claude Code
version's payload doesn't carry `CLAUDE_ENV_FILE`, the export is
silently skipped (`ccpr.hooks.context_harness._apply_env_updates()`
is a no-op without it) -- the documented fallback is that the
orchestrator passes `--run <id>` explicitly to `.ccpr/bin/ccpr`
instead of relying on the env var.

**UserPromptSubmit** injects exactly one line for the session's bound
run, recomputed fresh from the run file on every call (never cached,
so a phase change made between two prompts -- by the engine, another
tool call, or a `/compact` -- shows up immediately):

    [ccpr] <playbook> · <phase> iter <n> · next: <action summary> · team: <agents>

Nothing is injected when no run is bound and none are open; a short
hint ("N run(s) open, none bound to this session") when runs are open
but none is bound yet. Measured against the fixture playbook in
`tests/hooks/test_prompt_status.py`: a typical line is ~110 characters
(~28 tokens at a chars/4 estimate) and the whole hook call, including
interpreter startup, resolving the playbook and rendering the line,
takes under 150ms. The `SessionStart` context (brief included) is
larger -- typically 2.5-3 KB (~650-700 tokens) and a similar ~100-150ms
-- since it loads once per session rather than once per prompt.

Practice-test checklist (the automated half -- a run's phase changing
between two `prompt_status.py` calls without restarting the process --
is covered by `tests/test_hook_context.py::
test_build_prompt_status_line_recomputes_after_a_phase_change_from_another_session`;
the rest needs a real Claude Code session):

- [ ] Start a run in a real Claude Code session and confirm the status
      line appears on the next prompt.
- [ ] Advance the run a step (e.g. via `.ccpr/bin/ccpr step done` once
      that ticket ships) and confirm the very next prompt's line
      reflects the new phase/step -- not the one from session start.
- [ ] Run `/compact` mid-session and confirm `SessionStart` fires with
      `source: "compact"`, the bound run is still shown, and the next
      prompt's status line still matches the run file on disk.
- [ ] Check `$CLAUDE_ENV_FILE` (or the orchestrator's own environment)
      actually carries `CCPR_SESSION_ID` after session start.

## Requirements

- Python >= 3.10
- git

## Tests

Dev dependencies: `pytest` (test runner) and `ruff` (lint check, run as part of the suite).

```sh
python3 -m venv .venv && .venv/bin/pip install pytest ruff
.venv/bin/python -m pytest
```
