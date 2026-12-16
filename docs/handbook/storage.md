# Where things live

What ccpr keeps where, who writes it, who commits it, and what protects it.
Read this to answer "can I delete this?" (see
[what stays current, what is a log, what can go](#what-stays-current-what-is-a-log-what-can-go)),
"will my teammate see this?" and "why was my write denied?".

Terms used here:

- **Engine**: the code behind the `ccpr` command. It is the only writer of
  run state.
- **Main session**: the interactive Claude Code session you talk to (the
  orchestrator).
- **Subagent**: an agent the main session starts for one job (for example
  `senior-developer`).
- **Run**: one pass through a recipe. Its state is one file.

For command syntax see [commands](commands.md). For interrupting, abandoning
and repairing a run see [ending a run](ending-a-run.md).

## The places at a glance

| Place | What lives there | In git? | Written by |
| --- | --- | --- | --- |
| **A. The installed package** (`ccpr`, once per machine) | The framework: engine, hooks, recipes, phases, agents, schemas | Not in your project; installed with `uv tool` | Nobody inside your project. You update it with `uv tool upgrade ccpr`, or by installing a new tag if you pinned a concrete tag ([updating ccpr](commands.md#updating-ccpr)). |
| **B. The project repo** | Run state, work items, inbox, configuration, the project's own recipes, agent memory, rules, documents | Yes, the project's own repo | The engine, you, the main session, subagents |
| **C. Local only** | Session bindings, the inbox "seen" marker, sprint runner logs, credentials, lock and temp files | Never committed | The engine |
| **D. Item worktrees** | One linked git worktree per item built in the sprint build | Linked worktrees of the project repo, in `.ccpr-worktrees/` inside the project folder (ignored by git) | Orchestrator and `senior-developer` (plain git) |

The framework is versioned once and shared (A). Everything describing the
state of the work is committed with the project, so git history is the audit
trail (B). Everything personal, machine-specific or secret stays out of the
repo (C).

## A. The installed package

The layout of the ccpr source tree; the files under `src/ccpr/data/` ship inside the package.

| Path (in the ccpr source tree) | Content |
| --- | --- |
| `src/ccpr/` | Engine, CLI (`ccpr` and `ccpr hook <name>`), schemas, hook logic, installer (PyYAML is a declared dependency) |
| `src/ccpr/data/agents/*.md` | The 15 shipped subagent definitions. `ccpr init` copies them into the project. |
| `src/ccpr/data/recipes/*.md` | Shipped recipes: `tutor`, `bugfix`, `change`, `inbox-triage`, `backlog-review`, `knowledge-review`, `project-setup`, `release`, `software-project` |
| `src/ccpr/data/phases/<id>/` | Reusable phases (`manifest.md` plus one file per step) |
| `src/ccpr/data/regulatory/` | Regulatory packs named under `regulatory:` in `ccpr.config.yml`: `gdpr` and `accessibility`. The project's own packs live in `.ccpr-custom/regulatory/` (see below). |
| `src/ccpr/data/baseline/rules.md` | The baseline rules `B<n>` that every project gets and cannot weaken. The `SubagentStart` hook hands them to every subagent. |
| `src/ccpr/data/baseline/findings.md` | The out-of-scope findings duty and the inbox entry format. The `SubagentStart` hook hands them to every subagent. |
| `src/ccpr/data/orchestrator/BRIEF.md` | The brief injected at session start. Claude Code delivers a hook output only up to 10000 characters, so it stays short; the rules for agents live in the two baseline files. |
| `src/ccpr/data/hooks/registry.yml` | The list of what `init` registers |
| `schemas/*.schema.json` | JSON Schemas generated from the code, for editor support |
| `docs/adr/` | Design decisions, see the [index](../adr/README.md) |

### How the project points at it

- **By location.** The project root is the main checkout of the git
  repository that contains `--project <dir>`, else `CLAUDE_PROJECT_DIR`, else
  the working directory.
- **By hooks.** `init` writes entries of the form `ccpr hook <name> || {...}`
  into `.claude/settings.json`; the first `ccpr` on `PATH` is used. A guard
  hook maps every non-zero exit other than 2 (`ccpr` missing from `PATH`, a
  crash, a signal) to exit 2 with a one-line message, so a launcher failure
  blocks instead of silently disabling the guard; the guard also exits 2 on its
  own internal errors (fail-closed); a real block (2) passes through with its
  own reason. A context hook catches its own errors and still exits 0; only
  when `ccpr` itself fails (missing from `PATH`, a usage error, a crash before
  the hook runs) does the command exit 1, a non-blocking error, so it never
  blocks a prompt. Claude Code shows only the first line of stderr for such an
  error, so the context command discards `ccpr`'s own stderr
  (`ccpr hook <name> 2>/dev/null || {...}`) and its one-line message is all
  that is shown: hook name, exit code, the `ccpr --version` hint and the
  reproduction command `ccpr hook <name> </dev/null`. That stderr is discarded
  on exit 0 as well, so a context hook's notices on stderr (`subagent-start`
  writes its degrade line there) no longer reach even the debug log.
- **By the installed version.** A run file records `ccpr_version`, the version
  of the installed ccpr when the run started. While the run is open, every
  command that advances it refuses with exit code 4 if the installed ccpr is
  older than that version; a newer ccpr is fine. The project's `ccpr_version`
  in `ccpr.config.yml` is checked the same way at `runs start` (older: exit 4,
  newer: warning). A run file written before `ccpr_version` existed carries the
  legacy field `ccpr_ref` instead and skips this check. See
  [Updating ccpr](commands.md#updating-ccpr).
- **By a recorded recipe version.** The run file also stores `recipe_version`.
  It is only written and displayed, never compared. Editing a recipe under
  `.ccpr-custom/` therefore changes no version and takes effect immediately.

### Where recipes, phases and agents are loaded from

In this order: the installed package, every path under `recipe_sources` in
`ccpr.config.yml` (relative to the project root), then `.ccpr-custom/` in the
project. A project may add new recipe and phase ids but never redefine an
existing one. Agents load from the package's `src/ccpr/data/agents/` and from the
project's `.ccpr-custom/agents/` (see [Own agents](#own-agents)); an `agents/`
directory inside a `recipe_sources` directory is not loaded. Put process changes in
`.ccpr-custom/`, never inside the installed package: it is replaced on every
update.

## B. The project repo

### Written and committed by the engine

Every engine write under `.ccpr-state/` is committed immediately, one commit
per write, containing only the files that write touched. ccpr never pushes.

If git ignores a path ccpr is about to commit under `.ccpr-state/`, also through `.git/info/exclude` or a global excludes file, the command stops with exit `1`, names the path and the ignore rule, and commits nothing. This holds also when the command has nothing new to commit.

| Path | Content | Written by |
| --- | --- | --- |
| `.ccpr-state/runs/<recipe>-<4 hex>.md` | One file per run. The frontmatter is the state (phase, iteration, steps done, decisions, last gate verdict, work item, sprint, `sprint_base` (the branch the sprint branch was created from) and `sprint_worktree` (present only while the sprint lives in its worktree), base commits, `ccpr_version`). The body is empty at start; the engine carries it over unchanged. | The engine only |
| `.ccpr-state/workitems/wi-<6 hex>.md` | One work item per file (frontmatter plus body). `files` provider only. | `ccpr item ...` |
| `.ccpr-state/milestones.yml` | All milestones. The `released: true` key is written only for a released milestone; a missing key means not released. Once a milestone is released, a ccpr older than `milestone release` cannot read the file (`unknown field`). `files` provider only. | `ccpr milestone add`, `ccpr milestone release` |
| `.ccpr-state/sprints.yml` | Known sprints (`<KEY> Sprint <N>`). `files` provider only. Committed on the base branch, which stays checked out in the main checkout during a sprint, like the run file and every other state commit. | `ccpr sprint start` |
| `.ccpr-state/inbox/entries/<fingerprint>.md` | One validated, de-duplicated finding. The id is a 16-character hash. | `ccpr inbox ingest`, `ccpr inbox note`, `ccpr inbox resolve` |
| `.ccpr-state/inbox/rejected/<name>.md` and `<name>.md.reason` | A malformed finding and why it was rejected. Nothing is dropped silently. | `ccpr inbox ingest` |

**Invalid entry files.** An `entries/*.md` that cannot be loaded as an entry, or whose
`fingerprint` is missing or differs from its file name, is not an entry: `ccpr inbox`
names it, the `inbox` gate fails and `backlog-review` does not start. `ccpr check
.ccpr-state/inbox/entries` says why. This is an exception to the rule that
nothing under `.ccpr-state/` is edited by hand: repair or delete the file. A deletion or a repair
stays uncommitted until the next `ccpr inbox ingest`, which commits it in its
`chore(ccpr): inbox ingest` commit.

A closed run stays in `runs/` with `status: closed` until `ccpr cleanup` removes its file.
Commit subjects follow
`chore(ccpr): <run id> <event>` for run files, `chore(ccpr): item <id> add|set`
for work items (with the `files` provider `ask`, `resolve`, `accept` and
`reject` also commit as `set`), and similar lines for milestones, sprints and
inbox changes; `git log` shows them. `ccpr cleanup` commits as
`chore(ccpr): cleanup closed runs and inbox entries`.

A run file whose frontmatter differs from `HEAD` (a hand edit, or a file left
by a killed command) is accepted with a warning; the next writing command
commits it as it is. Removing or repairing a run file:
[ending a run](ending-a-run.md).

**Work item files.** Frontmatter: `id`, `title`, `type` (`epic`, `story`,
`bug`, `task`), `state` (`open`, `ready`, `in-progress`, `resolved`, `done`,
`wont-do`), `priority`, and optionally `parent`, `milestone`, `sprint`,
`source` and `depends_on`. The body holds the description and acceptance
criteria, and once used `## Open Questions`, `## Answered Questions` and
`## Acceptance Log` (written by `ccpr item ask` and `reject`, see
[commands](commands.md)). Moving an answered question to
`## Answered Questions` is a body edit with `ccpr item set <id> --body-file`.
Work item files have no tamper check; `ccpr check` reports a `ready` item with
open questions and invalid `depends_on` entries.

**Declared documents.** A step or phase can declare documents under
`outputs:` (for example `.ccpr-docs/project/discovery.md`). Their writers often
have no shell, so the engine commits them, by explicit path only (anything
else you staged stays staged):

- `ccpr step done <step>` commits the step's declared outputs as
  `docs(ccpr): <run> <step> outputs`, before recording the step. An unchanged
  output makes no commit. An output that is missing, a directory, behind a
  symlink or ignored by git makes `step done` refuse.
- A passing `ccpr gate` commits the phase's declared outputs (manifest plus
  steps) that exist and changed, as `docs(ccpr): <run> <phase> outputs`.
  Missing outputs are skipped; a directory, symlink or ignored path makes the
  pass refuse.

### What stays current, what is a log, what can go

ccpr files fall into three kinds:

- **Kept current**: read and changed while you work. Never removed by ccpr.
- **A log**: written once, read later to see what happened. Git history keeps
  every version.
- **Local**: never committed; see [C. Local only](#c-local-only).

Only [`ccpr cleanup`](commands.md#ccpr-cleanup) removes files, and only the
files of closed runs and closed inbox entries. It makes one commit, so
`git revert` brings them back.

| Kind | Class | `ccpr cleanup` |
| --- | --- | --- |
| `.ccpr-state/runs/<run>.md`, open | kept current | stays |
| `.ccpr-state/runs/<run>.md`, closed or abandoned | log | removed |
| `.ccpr-state/inbox/entries/` open entries | kept current | stays |
| `.ccpr-state/inbox/entries/` converted or rejected entries | log; they stop the same finding being filed again | removed |
| `.ccpr-state/inbox/rejected/` (findings ccpr could not accept) | log; nobody decided them | stays, counted in the output |
| `.ccpr-state/workitems/`, `milestones.yml`, `sprints.yml` | kept current | never touched |
| `.ccpr-docs/project/` | kept current | never touched |
| `.ccpr-docs/reviews/`, `retros/`, `bugfix/`, `test-env/`, `publications/` and the release logs (`<run>-prepare.md`, `-deploy.md`, `-close.md`) of a closed run | log | removed |
| the files of an open run in those directories | kept current | stay |
| `.ccpr-docs/releases/<run>-release-notes.md` | log, kept | stays |
| any other file in those directories, or a file with no run file of its own | not written by a closed run ccpr can match | stays, named in the output |
| other directories under `.ccpr-docs/` | yours | never scanned |
| `.ccpr-custom/`, `ccpr.config.yml` | kept current | never touched |
| `.claude/rules`, `.claude/agent-memory` | kept current; checked against the code by `knowledge-review` ([guide](recipes/knowledge-review.md)) | never touched |
| local files under the git dir | local | never touched |

A file that is not committed, or differs from `HEAD`, is never removed, and
neither is a symlink. A file whose removal is staged but which is still on disk
(`git rm --cached`) stays too, named with how to go on; a staged removal of a file
that is gone from the disk is finished by `ccpr cleanup`. A file git hides from `git status`
(`assume-unchanged`, `skip-worktree`, or outside a sparse checkout) stays as well: it is
named with how to clear the flag. In a sparse checkout the files inside it are still
removed; the ones outside stay. A run file that does not load stays with its reports;
`ccpr runs abandon` removes such a file ([ending a run](ending-a-run.md)).

**Reading a removed file.** `ccpr cleanup --remove` prints the command, with the
path of one removed file. For any path:

```
git show "$(git log -1 --format=%H --diff-filter=D -- <path>)^:<path>"
```

It finds the commit that deleted the path and prints the file as it was just
before. The close note of a done work item still names the report's path, so
this command is how to read it after a cleanup.

**Undoing a cleanup.** Find the commit with `git log --grep='^chore(ccpr): cleanup'`
and run `git revert <commit>`. A cleanup commit is local until you push it. On a
detached `HEAD` the commit lands there like any engine commit; after
`git switch <branch>` the files are back. If the commit fails and git cannot put
the files back either, the message says they are deleted on disk but not
committed and names `git checkout -- <directories>` (only when that would not
revert an edit of yours) or a second `ccpr cleanup --remove`, which finishes
the removal.

**Other open runs.** The cleanup always goes ahead and names the open runs.
After it, a run in a worktree whose branch lacks the removed release or
publication logs may fail its `landed` check once; `ccpr runs land` fixes
that. A run without a worktree that waits for a review may find the review
stale and have to repeat it, because the cleanup commit changes the checkout.
An open run whose start predates a change to a protected path that a now removed
run accepted can fail the `unchanged` check and names the paths; `git revert` of
the cleanup commit repairs it. Merging a run branch that did not change the
removed files is clean.

**Other commands.** `ccpr runs` and `ccpr sprint run` read open runs only, and
`ccpr status --run <id>` of a removed run says `no run file at <path>`.
[`ccpr runs measure`](commands.md#ccpr-runs-measure) still measures a removed
run from the git history, if the history has its start. `ccpr inbox --all`
shows only the entries that stay. The closed entries are what stops an
identical finding from being filed again: after a cleanup the same finding
becomes a new open entry. `ccpr runs start` never draws the id of a removed run
again, because it skips every id that has a start commit in the history of any
ref; a shallow clone knows only the history it has, and when git cannot read the
history at all (a ref to a missing object) `ccpr runs start` still works and no
id counts as taken, so only an existing run file keeps an id from being drawn.

**A report nobody can match.** A report in one of the directories whose run
file is gone (an earlier abandon deleted it) stays, and `ccpr cleanup` names it
with "no run file for it". Remove it with `git rm <path>` if you do not need it,
or leave it: it harms nothing, and git keeps it either way.

### Written by you, the main session or agents

| Path | Content | Written by | Committed by |
| --- | --- | --- | --- |
| `ccpr.config.yml` | Project configuration, for example `work_items`, `companion_level`, `commands`, `regulatory`, `recipe_sources`, `project`, `skip_unchanged_commands` (names of `commands` whose definition-of-done run is skipped on an unchanged tree; see [`ccpr gate`](commands.md#ccpr-gate)) | `ccpr config write` (main session; subagents are asked not to run it, and a config change fails the gate criterion `unchanged`). Do not write it by hand. | You. `config write` does not commit. In `project-setup` the `commit` step commits it with the setup (`chore: set up ccpr`); if it is still uncommitted when the setup gate passes, the engine commits it as a declared output of the setup phase. |
| `.ccpr-custom/regulatory/<name>.md` | The project's own regulatory packs, named under `regulatory:` in `ccpr.config.yml`. The `id` equals the file name, a name that is also a shipped pack's is an error, review judges are shipped agents. The directory is protected like the rest of `.ccpr-custom/`. | You and the main session | You |
| `.ccpr-custom/agents/<name>.md` | The project's own agents, same schema as the shipped ones. `ccpr init` copies them to `.claude/agents/`. The directory is protected like the rest of `.ccpr-custom/`. See [Own agents](#own-agents). | You and the main session | You |
| `.ccpr-custom/recipes/`, `.ccpr-custom/phases/<id>/` | The project's own recipes and phases | You and the main session (a change by a phase with subagents fails the gate criterion `unchanged`) | You. Despite the name this is committed project content. `init` creates `.ccpr-custom/recipes/.gitkeep` but does not commit it. |
| `.claude/settings.json` | Hook registrations and ccpr's permission rules (`deny`, `ask`, `allow`), merged next to the project's own settings | `ccpr init` (idempotent). The `Edit(.claude/settings.json)` deny rule blocks edits in every session, the main session included. | You. `init` does not commit it. |
| `.claude/rules/constitution.md` | The project's rules: `## Must` and `## Should`, one rule per bullet with a stable id | The main session, after you confirmed each rule | The engine, as a declared output of the `constitution` step |
| `.claude/rules/<topic>.md` | Other rules for the orchestrator, for example from a retro. Not protected: a change lands in git like any other file (only the constitution is protected) | The main session | The main session, by explicit path |
| `.claude/agent-memory/<agent>/MEMORY.md` | An agent's project memory. `specialize` inserts a delimited block of stack rules at the top on first write and replaces it in place on a re-run; the rest belongs to the agent and the retro. | The agent itself (asked to write only its own directory) or the main session | The main session, by explicit path: `specialize/apply` in the architecture phase of `software-project`, `retro` (one commit per instinct) and `close-stories`; in a `project-setup` run the `commit` step, with the setup commit |
| `.ccpr-docs/project/*.md`, `.ccpr-docs/reviews/*.md`, `.ccpr-docs/retros/*.md` | Recipe documents: discovery, concept, architecture, plan, review and retro reports; in the sprint phase also `.ccpr-docs/project/sprint.md` | Agents and the main session | The engine, as declared outputs. Exception: during the sprint build the main session commits `sprint.md` itself after each item (`docs: sprint record for <id>`). |
| Item build output | Code and tests for one item on branch `item/<id>` | `senior-developer`, in the item worktree | The developer on the item branch. The main session merges with `git merge --no-ff -m "<type>: <title> (<id>)"`. |
| `.ccpr-state/inbox/incoming/<name>.md` | A finding an agent files | An agent whose instructions let it write files creates a new `*.md` here (asked to create only, not to overwrite). An agent whose instructions say not to write files (a reviewer) reports it and the main session files it. | Not versioned. `ccpr inbox ingest` moves it into `entries/` or `rejected/`. |

`ccpr.config.yml` takes one optional section for the `backlog-review` recipe,
`backlog_review`, with one key, `ask_without_milestone` (a boolean, default
`true`). Set to `false`, it switches off the "Without a milestone" question of
the `assign` step, while "In a released milestone" is still checked. A
non-boolean value or another key under `backlog_review` makes the config
invalid. `ccpr config write` leaves the section out while the key has its
default and writes `backlog_review:` with `ask_without_milestone: false`
otherwise, because older ccpr versions reject a key they do not know.

`.ccpr-state/inbox/incoming/` has its own `.gitignore`, so filed findings stay
untracked and do not make the checkout look dirty. File findings in the main
checkout, never in an item worktree: a copy there is lost when the
worktree is removed.

The sprint runner and the build step recognise a merged item by the merge
commit naming it as `(<id>)`, not by branch ancestry, because a fresh branch
with no commits of its own looks merged.

### Written by `ccpr init`, not committed

| Path | Content | Why it is not committed |
| --- | --- | --- |
| `.claude/agents/<name>.md` | Plain-file copies of the 15 shipped agents and of the project's own agents (never symlinks) | They are copies of the package's `src/ccpr/data/agents/` and of `.ccpr-custom/agents/`; every clone re-creates them with `init`. `init` also removes a copy whose source agent no longer exists. |
| `.gitignore`, managed block | A block between `# >>> ccpr managed >>>` and `# <<< ccpr managed <<<` listing each copied agent file individually | The directory is not ignored as a whole, because a project may keep its own agents there. The block lives in the committed `.gitignore`; `init` rewrites only that block. |

Never adapt a shipped agent's definition in a project: `init` overwrites every copy with
the installed definition (or, for an own agent, with its source in `.ccpr-custom/agents/`) and prints one line per copy that differed, and the
session start warns about a copy that differs. What an agent should know about
your project goes into its agent memory (`.claude/agent-memory/<agent>/MEMORY.md`).

A file in `.claude/agents/` that is not a previous `init` copy and has the
name of an agent `init` would copy is reported as a conflict and never
overwritten. A file with any other name stays untouched, but ccpr cannot use
it: recipes name only shipped and own agents (below), and the team guard
blocks any other subagent.

### Own agents

A project defines a role ccpr does not ship (a mobile developer, a tax
reviewer) as `.ccpr-custom/agents/<name>.md`, with the same schema as a
shipped agent (the `name` in the frontmatter equals the file name). A recipe
or phase in `.ccpr-custom/` may then name it in a `team` and as a step's
`agent`. Agent memory (`.claude/agent-memory/<agent>/MEMORY.md`) is the other
way to give an agent project knowledge; it cannot change an agent's tools,
model or system prompt, an own agent can.

- **Copy.** `ccpr init` copies each own agent to `.claude/agents/` like a
  shipped one: a plain file, listed in the managed block of `.gitignore`,
  removed when its source is gone, a conflict when a foreign file has the
  name. Run `ccpr init` after every change to an own agent; the self-test and
  the session start warn about a copy that differs from its source.
- **Protected.** `.ccpr-custom/` is a protected path, so a run that changes an
  own agent fails the gate criterion `unchanged`.
- **Name.** Kebab-case lowercase (like a recipe id). The name may not be a
  shipped agent's, `orchestrator` or a Claude Code built-in: `Explore`,
  `Plan`, `general-purpose`, `claude`, `statusline-setup`,
  `claude-code-guide` and `web-fetch`.
- **Frontmatter.** `permissionMode` and `hooks` are refused. `tools`,
  `model`, `autoCompactWindow` (an integer of at least 100000; a smaller
  value or a non-integer such as `200k` is refused with file and field),
  `mcpServers` (by name only) and the other shipped fields are allowed; a
  field the schema does not know is refused. A symlinked source is refused.
- **MCP servers.** An inline `mcpServers` mapping (a server with its own start
  command inside the agent file) is refused. Define the server in the
  project's `.mcp.json` and name it in the agent's `mcpServers` list:

  ```
  {"mcpServers": {"xcode": {"command": "invented-mcp-server", "args": []}}}
  ```

  and in `.ccpr-custom/agents/<name>.md`:

  ```
  mcpServers:
    - xcode
  ```
- **Never a judge.** An own agent may be a team member or a step's agent. It may not be a phase's `gate_by`, the `by` of a
  `review` criterion (in an exit criterion or the recipe's `dod`) or a
  regulatory pack's judge: judging stays with shipped agents.
- **Checks.** `ccpr check` without a path checks every file in
  `.ccpr-custom/agents/` (not counted in `N file(s) checked`); with a path it
  checks the schema only. `ccpr init` checks them first and refuses an invalid
  one before it writes anything: `invalid own agent: <file>: <field>: <reason>`,
  exit `1`. The session-start self-test reports an invalid source as a fail
  naming the file. Only `check` and `init` enforce these rules: the runtime
  (team guard, hooks) does not validate an own agent's frontmatter again.
- **`recipe_sources`.** An `agents/` directory inside a `recipe_sources`
  directory is not loaded.

To make a hand-made agent in `.claude/agents/` usable, move it and run `init`:

```
git mv .claude/agents/<name>.md .ccpr-custom/agents/<name>.md
ccpr init
```

After the move the file in `.claude/agents/` is a copy that `init` manages. An
agent that sets `permissionMode` or `hooks`, or has a name the rules above
refuse, must be changed first. The schema limits (no inline `mcpServers`
mapping, no unknown fields) hold for own agents as for shipped ones.

`init` commits only its `.ccpr-state` scaffold (the `.gitkeep` files and the
two `.gitignore` files in `.ccpr-state/` and `.ccpr-state/inbox/incoming/`) as
`chore(ccpr): init state directories`. Everything else `init` changes (for
example `.claude/settings.json`) is left for you to commit.

## C. Local only

| Where | Content | Written by |
| --- | --- | --- |
| `<git common dir>/ccpr/sessions/<session id>` | One file per Claude Code session holding the id of the run it is bound to | The engine: `runs start`, automatic selection of the sole open run, `runs select`, `ccpr sprint run` (a new session id per headless session) |
| `<git common dir>/ccpr/run-sessions/<run id>/<session id>` | One file per run and session that acted on the run, holding the time of the first record (never read). Kept after the run closes or is abandoned. | `runs start`, `runs select`, `runs take-over`, every session of `ccpr sprint run`, and a command that changes the run or acts on its behalf (`step done`, `gate`, `decide`, `--run` included); not `ccpr status`, `ccpr next` or the binding they make. Best effort, a failure to write it never fails the command. Read by `ccpr runs measure`. |
| `<git common dir>/ccpr/inbox-last-seen` | An ISO timestamp. Findings ingested after it count as "new". | `ccpr inbox mark-seen` |
| `<git common dir>/ccpr/runner/<run id>/<UTC timestamp>-<item id>.log` (and `...-final.log`) | Output of one headless session of `ccpr sprint run`. Timestamp format `YYYYMMDDTHHMMSS`; the closing session is `final`. | `ccpr sprint run` |
| `<git common dir>/ccpr/runner/<run id>/session.json` | The headless session of `ccpr sprint run` that is running (or ended without its checks): `pid` and `pgid` of the session leader, `item` (`final` for the closing session), `head_before`, `start_branch` (the branch the runner started on; a marker of an older version has none) and, for a sprint in its own worktree, `sprint_head_before` (the sprint worktree's head before the session; left out otherwise). | `ccpr sprint run`: written before a session starts, removed after the checks that follow it ran. An interrupted or killed runner leaves it; the next start re-checks it or refuses ([ending a run](ending-a-run.md)). |
| `<git common dir>/ccpr/gate/<run id>/<criterion id>.log` | The whole output of the last run of one `command` criterion in that run (stdout, then stderr). Characters of the criterion id outside `A-Z a-z 0-9 . _ -` become `_`, so `exit[0]` is `exit_0_.log`. | `ccpr gate` and `ccpr gate-manual`: overwritten on each evaluation of the criterion. Never committed, and not removed when the run closes. Readable only by its owner (mode `0600`, POSIX). |
| `~/.config/ccpr/credentials.yml` (Linux, macOS), `%APPDATA%\ccpr\credentials.yml` (Windows) or `$CCPR_CONFIG_DIR/credentials.yml` | Tracker credentials, see [Credentials](#credentials-and-security) | `ccpr config write` |
| `.ccpr-state/workitems.lock` | Write lock of the work item store (`files` provider) | The engine |
| `.<name>.<pid>.<uuid>.tmp` next to a target file | Temp file of an atomic write; normally gone right after | The engine |

The git common dir is the `.git` of the main checkout, shared by all
worktrees. These files are personal and machine-local.

- A binding is removed when its run closes (every binding to that run, in this
  clone) and by `runs abandon`. The sprint runner creates one per headless
  session and does not remove them per item, so they accumulate until the run
  closes.
- Nothing deletes the runner logs. Remove old ones by hand. `session.json` is
  not a log: the runner removes it itself (or refuses to start with it).
- `.ccpr-state/.gitignore` ignores `*.lock` and `*.tmp` inside `.ccpr-state/`
  only. A temp file elsewhere is not ignored but exists only during the write.

| Variable | Meaning | Set by |
| --- | --- | --- |
| `CCPR_SESSION_ID` | The session id. Without it a run is selected but not bound, and `runs select` fails with exit 2. | Session-start hook |
| `CCPR_CONFIG_DIR` | Overrides the credentials directory | You |

The installed `ccpr` must be on the `PATH` of every Claude Code launch: the
hooks call `ccpr hook <name>` and fail closed without it.

ccpr does not touch your user-level `~/.claude/`; `init` writes only inside
the project. The only file ccpr writes outside the project is the credentials
file. Run and sprint worktrees lie inside the project, in `.ccpr-worktrees/`.

## D. Item worktrees

The sprint branch itself lives in the sprint worktree `.ccpr-worktrees/<run id>` inside the project (the same directory), which `ccpr sprint start` creates and `ccpr decide` removes after it merged the sprint branch into the base branch; the main checkout stays on the base branch.

The sprint build works on each item in its own linked git worktree on branch
`item/<id>`, at `.ccpr-worktrees/<id>` inside the project, which git ignores
(see [where worktrees live](#where-worktrees-live)). `ccpr sprint worktree <id>` creates it, on a new branch `item/<id>` from the sprint branch `sprint/<sprint name>` of the run (dependent items see their predecessors' code), and runs `commands.setup` in it. git does not copy ignored files such as a `.venv` into a worktree, so `commands.setup` is what gives it its environment; see [`sprint worktree`](commands.md#ccpr-sprint-worktree). After a merge into the sprint branch
the main session removes the worktree and deletes the branch; branch and
worktree of a parked item stay for the next sprint. Git keeps worktree
metadata under `<git common dir>/worktrees/`.

- A worktree holds a stale copy of `.ccpr-state/`. Nothing may use or commit
  it.
- In a session, a bare `ccpr` takes the parent of the git common dir as the
  project root, so it acts on the main checkout even when the shell is inside
  a worktree or `--project <worktree>` is given. A writing command refuses
  while an `item/*` branch is checked out in that main checkout.
- In the build flow, an item's work reaches the integration branch only
  through a merge commit.

## Protection

Three levels keep agents away from state: a **wall** (a hook or a Claude Code
permission rule that blocks at once), a **check** (a deterministic test at the
gate) and a **request** (prompt text). They are guard rails against an
over-eager agent, not a sandbox against a deliberately hostile one. Design and
limits: [wall, check, request](../adr/0010-wall-check-request.md). The
earlier hook-based model is in
[write protection layers](../adr/0001-write-protection-layers.md).

### Hooks that `init` registers

The team guard blocks; a crash, timeout or malformed input blocks rather than allows.
Context hooks never block. Who may run which `ccpr` command is in
[commands](commands.md).

| Hook | Protects or provides |
| --- | --- |
| Team guard | Which subagents may start: the run's current team, its gate and review judges (the review criteria of the phase's gate, those of a configured `regulatory` pack included, and the definition-of-done judges once that is due) and a small core pack (`project-guide`, `wingman`, `Explore`, `claude-code-guide`). With no run bound, only the core pack. With a run bound, an invalid `ccpr.config.yml` or an unknown or invalid `regulatory` pack blocks every subagent, core pack included, and names the cause; repairing the file is not blocked. |
| Session start, prompt submit | Inject the orchestrator brief, open runs and a one-line status |
| Subagent start | Gives each subagent the baseline rules, the out-of-scope findings duty and the constitution rules and points it to its step document |

### Permission rules

`init` merges these rules into `.claude/settings.json`:

- deny: `SendMessage`, `Edit(.ccpr-state/runs/**)`,
  `Edit(.claude/settings.json)`, `Edit(.claude/settings.local.json)`,
  `Edit(ccpr.config.yml)` (an
  `Edit` rule also stops the Write tool and a Bash redirect into the path);
- ask: `decide`, `runs abandon`, `gate-manual`, `config pin-version` and
  `config permission-mode`, each as `Bash(ccpr <action>:*)` (five rules);
- allow: `Bash(ccpr:*)`.

`init` never sets `permissions.defaultMode`. Only `ccpr config permission-mode`
(human only, on request) writes it, into the gitignored
`.claude/settings.local.json` of the project and nowhere else.

Everything else in the project is not blocked by a hook. A change to
`.ccpr-custom/`, `ccpr.config.yml` or `.claude/rules/constitution.md` by a phase with
subagents is caught by the gate criterion `unchanged`; a run file that differs
from `HEAD` only warns when it is read. Which role may run which `ccpr` command,
and that nothing writes to `.git/`, are requests in the agent and step texts.

### Where worktrees live

Every worktree ccpr builds (a run's, a sprint's, an item's) is a directory below `.ccpr-worktrees/` in the
project root, named by its run id or item id.

- **The ignore entry.** `ccpr init` lists `.ccpr-worktrees/` in the managed block of `.gitignore`. Commit the
  block. While git does not ignore the directory (not by `.gitignore`, `.git/info/exclude` or a global
  excludes file), `ccpr runs start`, `ccpr sprint start` and `ccpr sprint worktree` refuse before they create
  anything, and the message names the way out: run `ccpr init`, commit `.gitignore`, run the command again.
  With the entry in place, `git status` of the main checkout stays clean while a worktree is open.
- **A worktree from an older ccpr.** Older versions built the worktrees in a sibling directory,
  `<project folder>.worktrees/`. A run or sprint opened before the upgrade, with its worktree still there, is
  refused by every command that needs the worktree until you move it. The message names the two commands:
  `mkdir -p <project>/.ccpr-worktrees` and `git -C <project> worktree move <old path> <new path>`; uncommitted
  work moves with the worktree. `ccpr init` also removes the entry an older version wrote for that sibling
  directory into `permissions.additionalDirectories` of `.claude/settings.local.json`; no entry is needed for
  the new place. Other entries stay.
- **Tools that ignore `.gitignore`** also see the worktrees, each a full copy of the project: plain `find`,
  `du` and `grep -r`, a Docker build context without a `.dockerignore`, backup tools and IDE indexers. `ruff`
  honours `.gitignore` and skips them. `pytest` skips dot directories by default, so a project without
  `testpaths` does not collect from them either.
- **Rules and `CLAUDE.md` load twice.** A Claude Code session in the main checkout that reads a file in a
  worktree also loads that worktree's `CLAUDE.md` and `.claude/rules/` (checked 04.12.2026). A run that
  changes a rule therefore shows the old and the new text side by side in such a session. ccpr copies nothing
  from `.claude/` into a worktree, so ignored files such as agent copies and `settings.local.json` are not
  there.
- **Permission rules reach the worktree.** The deny rules in `.claude/settings.json` (for example
  `Edit(ccpr.config.yml)`) also match the worktree's copies of those files, because the worktree is inside
  the project; landing refuses these paths as well.
- **`git clean -xdff` deletes a worktree.** In the main checkout, `git clean` with the force flag twice and
  `-x` removes the ignored `.ccpr-worktrees/` directory, uncommitted work in it included. A single `-f`
  (`-xdf`) skips it. Committed work survives on the branch `run/<run id>` or `item/<id>`.

### Item worktrees

The build step tells the main session not to merge a branch that touches
`.ccpr-state/`, `.claude/` (except `.claude/agent-memory/` and a rule under
`.claude/rules/` other than `constitution.md`), `.ccpr-custom/`,
`ccpr.config.yml`, and to ask a human instead. The
sprint runner stops if a commit that is not an engine commit
(`chore(ccpr): ...`) changed any of those paths. Agent memory is exempt and
never counts as a dirty checkout. See [ending a run](ending-a-run.md).

## Merge conflicts

Three kinds of file can conflict when branches meet:

- `milestones.yml` or `sprints.yml` edited on both branches: resolve the YAML
  by hand, keep the entries of both lists, `git add` it and finish the merge.
- Inbox entries with the same fingerprint on both branches: keep one file and
  set `occurrences` to the sum.
- An inbox entry changed differently on both branches: git leaves conflict markers
  in the file and the engine refuses to write until the merge is finished. Finish
  it per file (`git checkout --ours -- <file>` or `--theirs`, then `git add` and
  `git commit`). A file committed with its markers still in it is an invalid entry:
  the `inbox` gate and the start of `backlog-review` refuse until you repair or delete it.
- A run file edited on both branches: keep the frontmatter of the branch whose
  run is further along. Until then every command naming that run reports
  `resolve the merge conflict in <file>`.

Commands that write also refuse while git is mid-operation or the index is
locked; see [commands](commands.md).

## Credentials and security

`ccpr.config.yml` is versioned and reviewed like code, so it names only the
tracker (`instance`, `project`), never a secret and never a host. Tokens live
in the user-local credentials file (location under [C. Local only](#c-local-only)),
in an entry keyed by the `instance` name, which carries the `base_url` next to
the token source. Tracker hosts are usually not public, so a `base_url` in the
config is refused. The config cannot name a host, only pick one of your own
entries; a missing entry is an error naming the instance, and the https rule
and the private-IP rule apply to the stored URL. A credentials file with an
entry keyed by a URL (the old form) is invalid as a whole: the error names that
key; delete that entry, then run `ccpr config write` with `instance`. An entry names the token source
(`token_env` or `token_file`) and may carry `login`, the person the engine
assigns work items to. Logins are compared ignoring case. The login is not
checked when it is stored: an unknown login makes the tracker reject the
assignment with an error naming it, and on `runs start` that error arrives
after the run exists, so fix the login and assign the item by hand. Re-running
`config write` keeps a filed login and shows it in the binding line. A raw token in the answers file is rejected. A config
cannot choose which secret is read, because the token source lives outside
the repo.

The credentials directory must lie outside the project, must not be a
symlink, must be owned by you and must not be group- or world-writable
(POSIX). `ccpr config write` creates the file with mode 0600 and its directory
with 0700 (POSIX). The https-only transport rule and its private-IP exception:
[credentials outside the repository](../adr/0003-credentials-outside-the-repository.md).

Whoever can edit `ccpr.config.yml` still influences the tracker, the
`recipe_sources` and the `commands` a gate runs: review changes like code.

## Where the tracker fits

The work item provider is set in `ccpr.config.yml` under
`work_items.provider`.

| | `files` | `youtrack` |
| --- | --- | --- |
| Work items | Files under `.ccpr-state/workitems/` | Issues in the tracker |
| Milestones | `.ccpr-state/milestones.yml`, with a `released` flag | In the tracker, in a multi-version field (`milestone_field`, default `Fix versions`); `milestone release` sets the released flag of the milestone's value |
| Sprints | `.ccpr-state/sprints.yml` | In the tracker, in a multi-version field (`sprint_field`, default `Sprints`) |
| Assignees | None | The login from your credentials entry |
| Dependencies | `depends_on` list in the item frontmatter | The built-in `Depend` link type, which must exist in the tracker |
| Repo holds | All of the above | Only an `instance` name and the project name |

With `youtrack`, token source and login come from the local credentials file,
run files still hold the work item id and are committed as usual, and a
dependency on an issue of another project counts as unknown and blocks.
An issue with more than one value in the sprint field is refused (ccpr only
ever writes one); because listing reads the whole project, one such issue
blocks every listing until it is trimmed to one value. The tracker's agile
board is not used.

`state_map` in `ccpr.config.yml` maps ccpr states to tracker states. A state
with no `state_map` entry cannot be written. `ccpr sprint run` needs `open`,
`in-progress`, `resolved` and `done` and refuses to start naming the missing
ones. If an entry lists several tracker values, ccpr reads all of them but
writes only the first.

## Upgrading to 0.6.0

Version 0.6.0 renames the directory of the project's own recipes and phases to `.ccpr-custom/` and moves ccpr's output documents from `docs/` to `.ccpr-docs/`. ccpr moves nothing itself: it refuses and names the commands.

Rename the directory with `git mv .ccpr-local .ccpr-custom`. A directory git does not track is moved with `mv .ccpr-local .ccpr-custom`, and the message names both. While `.ccpr-local/` exists, every command that loads the project's recipes, `ccpr check` and `ccpr init` stop with exit `1` and name this command, and `init` creates nothing. If `.ccpr-custom/` exists as well, the message asks you to move the files of `.ccpr-local/` into it with `git mv` and to remove `.ccpr-local/`.

The output documents of the directories `project`, `reviews`, `retros`, `bugfix` and `releases` move to `.ccpr-docs/<dir>/`. `ccpr step done` and the gate stop with exit `1` while one of them is still under `docs/`; the message lists the files and gives one command per directory, for example `mkdir -p .ccpr-docs/reviews && git mv docs/reviews/<run id>-review.md .ccpr-docs/reviews/`, with `mv` instead of `git mv` for a file git does not track. An `artifact` criterion that checks such a file reports `error` with the same message. A recipe of your own that declares a path under the old `docs/` directories is not checked.

The move of the output documents does not touch a protected path, so a run open during that move still goes on. The move of `.ccpr-local/` does not work that way: while it exists every command that loads the project, also `ccpr runs abandon`, refuses, and after the move an open run's next gate fails the default `unchanged` criterion, because the moved files under `.ccpr-custom/` count as a change. If the project still has `.ccpr-local/`, close its open runs with the ccpr version you have before you install this one; if a run is still open, end it with `ccpr runs abandon` after the move. Inbox entries written before the upgrade load as they are.

Only ccpr's own files count: the project documents ccpr writes under `docs/project/`, and in the other four directories the files whose name starts with the id of a run in `.ccpr-state/runs/` followed by a dash. Any other file under `docs/` is yours and stays where it is.

ccpr does not edit `.claude/rules/*.md`; change the lines there that name the old paths yourself.

## See also

- [commands](commands.md): syntax, exit codes, who may run which command
- [ending a run](ending-a-run.md): interruptions, abandoning, repairs
- [Design decisions](../adr/README.md)
