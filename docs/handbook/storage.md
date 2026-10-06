# Where things live

What ccpr keeps where, who writes it, who commits it, and what protects it.
Read this to answer "can I delete this?", "will my teammate see this?" and
"why was my write denied?".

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
| **A. The ccpr checkout** (`.ccpr/` in your project) | The framework: engine, hooks, recipes, phases, agents, schemas | Its own repo, a git submodule of your project | Nobody inside your project. You update it with `git submodule`. |
| **B. The project repo** | Run state, work items, inbox, configuration, the project's own recipes, agent memory, rules, documents | Yes, the project's own repo | The engine, you, the main session, subagents |
| **C. Local only** | Session bindings, the inbox "seen" marker, sprint runner logs, credentials, lock and temp files | Never committed | The engine |
| **D. Item worktrees** | One linked git worktree per item built in the sprint build | Linked worktrees of the project repo, outside the project folder | Orchestrator and `senior-developer` (plain git) |

The framework is versioned once and shared (A). Everything describing the
state of the work is committed with the project, so git history is the audit
trail (B). Everything personal, machine-specific or secret stays out of the
repo (C).

## A. The ccpr checkout

| Path (inside the checkout) | Content |
| --- | --- |
| `bin/ccpr` | The CLI entry point |
| `scripts/ccpr/` | Engine, CLI, schemas, hook logic, installer (a YAML parser is bundled) |
| `agents/*.md` | The 15 shipped subagent definitions. `ccpr init` copies them into the project. |
| `recipes/*.md` | Shipped recipes: `tutor`, `bugfix`, `inbox-triage`, `project-setup`, `software-project` |
| `phases/<id>/` | Reusable phases (`manifest.md` plus one file per step) |
| `regulatory/` | Regulatory packs named under `regulatory:` in `ccpr.config.yml`. The directory holds only a `.gitkeep`. |
| `orchestrator/BRIEF.md` | The brief injected at session start |
| `hooks/*.py`, `hooks/registry.yml` | Hook entry scripts and the list of what `init` registers |
| `schemas/*.schema.json` | JSON Schemas generated from the code, for editor support |
| `docs/adr/` | Design decisions, see the [index](../adr/README.md) |

### How the project points at it

- **By location.** The project root is the parent of a directory named
  exactly `.ccpr`. With any other layout, pass `--project <dir>` to the
  commands that act on a project.
- **By hooks.** `init` writes entries of the form
  `python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/<script>"` into
  `.claude/settings.json`. Guard hooks wrap that call and map every exit other
  than 0 and 2 (a missing or broken `python3`, a crash, a signal) to exit 2,
  so a launcher failure blocks instead of silently disabling the guard;
  context hooks stay bare and fail open.
- **By a pinned version.** A run file records `ccpr_ref`, the `HEAD` commit of
  the checkout when the run started. If the checkout's `HEAD` differs while
  the run is open (drift), `status` and the session start warn, and every
  command that advances the run refuses with exit code 4 until a human runs
  `ccpr runs upgrade`. Closed runs never drift.
- **By a recorded recipe version.** The run file also stores `recipe_version`.
  It is only written and displayed, never compared. Editing a recipe under
  `.ccpr-local/` therefore causes no drift and takes effect immediately.

### Where recipes, phases and agents are loaded from

In this order: the ccpr checkout, every path under `recipe_sources` in
`ccpr.config.yml` (relative to the project root), then `.ccpr-local/` in the
project. A project may add new recipe and phase ids but never redefine an
existing one. Agents load only from the checkout's `agents/`; `.ccpr-local/`
can refer to existing agents but cannot add new ones. Put process changes in
`.ccpr-local/`, never inside `.ccpr/`: the state guard denies every write
there.

## B. The project repo

### Written and committed by the engine

Every engine write under `.ccpr-state/` is committed immediately, one commit
per write, containing only the files that write touched. ccpr never pushes.

| Path | Content | Written by |
| --- | --- | --- |
| `.ccpr-state/runs/<recipe>-<4 hex>.md` | One file per run. The frontmatter is the state (phase, iteration, steps done, decisions, last gate verdict, work item, sprint, base commits, `ccpr_ref`). The body is empty at start; the engine carries it over unchanged. | The engine only |
| `.ccpr-state/workitems/wi-<6 hex>.md` | One work item per file (frontmatter plus body). `files` provider only. | `ccpr item ...` |
| `.ccpr-state/milestones.yml` | All milestones. `files` provider only. | `ccpr milestone add` |
| `.ccpr-state/sprints.yml` | Known sprints (`<KEY> Sprint <N>`). `files` provider only. | `ccpr sprint start` |
| `.ccpr-state/inbox/entries/<fingerprint>.md` | One validated, de-duplicated finding. The id is a 16-character hash. | `ccpr inbox ingest`, `ccpr inbox resolve` |
| `.ccpr-state/inbox/rejected/<name>.md` and `<name>.md.reason` | A malformed finding and why it was rejected. Nothing is dropped silently. | `ccpr inbox ingest` |

A closed run stays in `runs/` with `status: closed`. Commit subjects follow
`chore(ccpr): <run id> <event>` for run files, `chore(ccpr): item <id> add|set`
for work items (with the `files` provider `ask`, `resolve`, `accept` and
`reject` also commit as `set`), and similar lines for milestones, sprints and
inbox changes; `git log` shows them.

A run file is accepted only if its frontmatter equals `HEAD`; a hand edit or a
file left by a killed command is refused. Removing or repairing a run file:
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
`outputs:` (for example `docs/project/discovery.md`). Their writers often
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

### Written by you, the main session or agents

| Path | Content | Written by | Committed by |
| --- | --- | --- | --- |
| `ccpr.config.yml` | Project configuration, for example `work_items`, `companion_level`, `commands`, `regulatory`, `recipe_sources`, `project` | `ccpr config write` (main session; denied to subagents). Do not write it by hand. | You. `config write` does not commit. In `project-setup` the `commit` step commits it with the setup (`chore: set up ccpr`); if it is still uncommitted when the setup gate passes, the engine commits it as a declared output of the setup phase. |
| `.ccpr-local/recipes/`, `.ccpr-local/phases/<id>/` | The project's own recipes and phases | You and the main session (denied to subagents) | You. Despite the name this is committed project content. `init` creates `.ccpr-local/recipes/.gitkeep` but does not commit it. |
| `.claude/settings.json` | Hook registrations and ccpr's permission rules (`deny`, `ask`, `allow`), merged next to the project's own settings | `ccpr init` (idempotent). The main session may write it, subagents may not. | You. `init` does not commit it. |
| `.claude/rules/constitution.md` | The project's rules: `## Must` and `## Should`, one rule per bullet with a stable id | The main session, after you confirmed each rule | The engine, as a declared output of the `constitution` step |
| `.claude/rules/<topic>.md` | Other rules for the orchestrator, for example from a retro | The main session | The main session, by explicit path |
| `.claude/agent-memory/<agent>/MEMORY.md` | An agent's project memory. `specialize` inserts a delimited block of stack rules at the top on first write and replaces it in place on a re-run; the rest belongs to the agent and the retro. | The agent itself (own directory only) or the main session | The main session, by explicit path: `specialize`, `retro` (one commit per instinct) and `close-stories`; the setup commit lists the path if anything is still uncommitted |
| `docs/project/*.md`, `docs/reviews/*.md`, `docs/retros/*.md` | Recipe documents: discovery, concept, architecture, plan, review and retro reports; in the sprint phase also `docs/project/sprint.md` | Agents and the main session | The engine, as declared outputs. Exception: during the sprint build the main session commits `sprint.md` itself after each item (`docs: sprint record for <id>`). |
| Item build output | Code and tests for one item on branch `item/<id>` | `senior-developer`, in the item worktree | The developer on the item branch. The main session merges with `git merge --no-ff -m "<type>: <title> (<id>)"`. |
| `.ccpr-state/inbox/incoming/<name>.md` | A finding an agent files | An agent with the `Write` tool creates a new `*.md` here (create only, never overwrite). A read-only agent reports it and the main session files it. | Not versioned. `ccpr inbox ingest` moves it into `entries/` or `rejected/`. |

`.ccpr-state/inbox/incoming/` has its own `.gitignore`, so filed findings stay
untracked and do not make the checkout look dirty. File findings in the main
checkout, never in an item worktree: the state guard denies it, because the
copy is lost when the worktree is removed.

The sprint runner and the build step recognise a merged item by the merge
commit naming it as `(<id>)`, not by branch ancestry, because a fresh branch
with no commits of its own looks merged.

### Written by `ccpr init`, not committed

| Path | Content | Why it is not committed |
| --- | --- | --- |
| `.claude/agents/<name>.md` | Plain-file copies of the 15 shipped agents (never symlinks) | They are copies of `.ccpr/agents/`; every clone re-creates them with `init`. `init` also removes a copy whose source agent no longer exists. |
| `.gitignore`, managed block | A block between `# >>> ccpr managed >>>` and `# <<< ccpr managed <<<` listing each copied agent file individually | The directory is not ignored as a whole, because a project may keep its own agents there. The block lives in the committed `.gitignore`; `init` rewrites only that block. |

A file in `.claude/agents/` that is not a previous `init` copy is reported as
a conflict and never overwritten. A project's own agents stay untouched, but
ccpr cannot use them: recipes can only name ccpr's own agents, the team guard
blocks any other subagent, and the state guard denies every file write by a
subagent it has no ccpr agent definition for.

`init` commits only its `.ccpr-state` scaffold (the `.gitkeep` files and the
two `.gitignore` files in `.ccpr-state/` and `.ccpr-state/inbox/incoming/`) as
`chore(ccpr): init state directories`. The `.ccpr` submodule pointer is
committed once, in the setup commit; after a later `git submodule update` you
commit it yourself.

## C. Local only

| Where | Content | Written by |
| --- | --- | --- |
| `<git common dir>/ccpr/sessions/<session id>` | One file per Claude Code session holding the id of the run it is bound to | The engine: `runs start`, automatic selection of the sole open run, `runs select`, `ccpr sprint run` (a new session id per headless session) |
| `<git common dir>/ccpr/inbox-last-seen` | An ISO timestamp. Findings filed after it count as "new". | `ccpr inbox mark-seen` |
| `<git common dir>/ccpr/runner/<run id>/<UTC timestamp>-<item id>.log` (and `...-final.log`) | Output of one headless session of `ccpr sprint run`. Timestamp format `YYYYMMDDTHHMMSS`; the closing session is `final`. | `ccpr sprint run` |
| `~/.config/ccpr/credentials.yml` (Linux, macOS), `%APPDATA%\ccpr\credentials.yml` (Windows) or `$CCPR_CONFIG_DIR/credentials.yml` | Tracker credentials, see [Credentials](#credentials-and-security) | `ccpr config write` |
| `.ccpr-state/workitems.lock` | Write lock of the work item store (`files` provider) | The engine |
| `.<name>.<pid>.<uuid>.tmp` next to a target file | Temp file of an atomic write; normally gone right after | The engine |

The git common dir is the `.git` of the main checkout, shared by all
worktrees. These files are personal and machine-local.

- A binding is removed when its run closes (every binding to that run, in this
  clone) and by `runs abandon`. The sprint runner creates one per headless
  session and does not remove them per item, so they accumulate until the run
  closes.
- Nothing deletes the runner logs. Remove old ones by hand.
- `.ccpr-state/.gitignore` ignores `*.lock` and `*.tmp` inside `.ccpr-state/`
  only. A temp file elsewhere is not ignored but exists only during the write.

| Variable | Meaning | Set by |
| --- | --- | --- |
| `CCPR_SESSION_ID` | The session id. Without it a run is selected but not bound, and `runs select` fails with exit 2. | Session-start hook |
| `CCPR_CONFIG_DIR` | Overrides the credentials directory | You |
| `CCPR_UNATTENDED=1` | Marks a session started by the sprint runner; the hooks switch to the stricter mode under [Protection](#protection) | `ccpr sprint run`, for every session it starts |

The session-start hook also puts the checkout's `bin/` on the session's `PATH`
(via `CLAUDE_ENV_FILE`), so a session runs a bare `ccpr` from any directory.

ccpr does not touch your user-level `~/.claude/`; `init` writes only inside
the project. The only file ccpr writes outside the project is the credentials
file; besides that, `ccpr sprint run` creates the empty directory
`<project>.worktrees/` next to the project.

## D. Item worktrees

The sprint build works on each item in its own linked git worktree on branch
`item/<id>`, at `../<project folder>.worktrees/<id>`: a sibling of the project
folder, so nothing needs a `.gitignore` entry. The build step
([software-project recipe](recipes/software-project.md)) creates it with
`git worktree add -b item/<id> <worktree> <integration branch>`. After a merge
the main session removes the worktree and deletes the branch; branch and
worktree of a parked item stay for the next sprint. Git keeps worktree
metadata under `<git common dir>/worktrees/`.

- A worktree holds a stale copy of `.ccpr-state/`. Nothing may use or commit
  it.
- In a session, a bare `ccpr` is the main checkout's wrapper, so it acts on
  the main checkout even when the shell is inside a worktree. Only
  `--project <worktree>` points it elsewhere, and a writing command then
  refuses while an `item/*` branch is checked out in the project root it acts
  on.
- In the build flow, an item's work reaches the integration branch only
  through a merge commit.

## Protection

Several independent layers keep agents away from state. They are guard rails
against mistakes, not a sandbox against a deliberately hostile agent. Design
and limits: [write protection layers](../adr/0001-write-protection-layers.md)
and [team and MCP guards](../adr/0005-team-mcp-guards-and-context-hooks.md).

### Hooks that `init` registers

Guards block; a crash, timeout or malformed input blocks rather than allows.
Context hooks never block. Who may run which `ccpr` command is in
[commands](commands.md).

| Hook | Protects or provides |
| --- | --- |
| Team guard | Which subagents may start: the run's current team, its gate and review judges (including the definition-of-done judges once that is due) and a small core pack (`project-guide`, `wingman`, `Explore`, `claude-code-guide`). With no run bound, only the core pack. |
| State guard | Files and Bash, as described below |
| MCP guard | Limits MCP tools per phase (`mcp_tools`) |
| Session start, prompt submit | Inject the orchestrator brief, open runs and a one-line status |
| Subagent start | Gives each subagent the constitution rules and points it to its step document |

### Who may write what (Claude tools)

Applies to `Write`/`Edit` calls in Claude Code. Humans in a normal terminal
are not affected.

| Path | Main session | Subagent |
| --- | --- | --- |
| `.ccpr-state/runs/**` | denied | denied |
| `.ccpr-state/inbox/incoming/<name>.md` | create only (`Write`) | create only, if the agent has `Write` |
| Rest of `.ccpr-state/**` | denied | denied |
| `.ccpr/**` | denied | denied |
| `.git/**` and the git common dir | denied | denied |
| `.ccpr-local/**`, `ccpr.config.yml`, `.claude/settings*.json`, `.claude/rules/**` | allowed | denied |
| `.claude/agent-memory/**` | allowed | own directory only |
| Anything else in the project | allowed | agents with `Write`/`Edit` only; a read-only agent may write just its own agent memory |

A subagent with no ccpr agent definition is denied every write. Paths are
resolved (symlinks, `..`) and compared case-insensitively; a protected path
that is itself a symlink elsewhere stays protected.

### Bash

A Bash command that names `.ccpr-state`, `.ccpr`, `ccpr/sessions` or `.git` is
denied, reads included. `.ccpr` and `.git` count as whole path words: `cd
.ccpr`, `git -C .ccpr` and `ls .ccpr` are denied; `.ccpr-local`, `.gitignore`
and `my.ccpr` are not. The main session reads these files with `Read` by their
known path (step document paths come from `ccpr next --json`), or uses
`ccpr status`. A current Claude Code main session has no `Grep` or `Glob`; a
subagent whose tools list includes them may use them.

Two exemptions: invoking `.ccpr/bin/ccpr`, and the fixed setup commit
(`git add -- <paths>` and `git commit -m "chore: set up ccpr" -- <paths>`,
main session only, not unattended). A subagent's Bash may additionally not
name `.ccpr-local`, `ccpr.config.yml` or `.claude`.

### Item worktrees

A path inside a linked worktree of the project, even one outside the project
folder, gets the same zone rules relative to that worktree's root, and the
stricter decision wins. The worktree is not an unprotected copy of
`.ccpr-state/`, `.claude/rules/` and the rest. Any other path outside the
project and its linked worktrees is not restricted by the state guard, except
the git common dir.

Beyond the guard:

- The build step tells the main session not to merge a branch that touches
  `.ccpr-state/`, `.claude/` (except `.claude/agent-memory/`), `.ccpr-local/`,
  `ccpr.config.yml` or the `.ccpr` pointer, and to ask a human instead.
- The sprint runner stops if a commit that is not an engine commit
  (`chore(ccpr): ...`) changed any of those paths. Agent memory is exempt and
  never counts as a dirty checkout. See [ending a run](ending-a-run.md).

### Unattended sessions

Sessions started by `ccpr sprint run` carry `CCPR_UNATTENDED=1`, and the main
session's rules get stricter:

- `.ccpr-local/**`, `ccpr.config.yml`, `.claude/settings*.json` and
  `.claude/rules/**` are denied as for a subagent.
- A Bash command may not name `.ccpr-local`, `.claude` or `ccpr.config.yml`.
- `.claude/agent-memory/**` stays writable with `Write`/`Edit`.
- The setup commit is not allowed.

Not verified live: whether the hooks receive this variable inside a headless
`claude -p` session.

## Merge conflicts

Three kinds of file can conflict when branches meet:

- `milestones.yml` or `sprints.yml` edited on both branches: resolve the YAML
  by hand, keep the entries of both lists, `git add` it and finish the merge.
- Inbox entries with the same fingerprint on both branches: keep one file and
  set `occurrences` to the sum.
- A run file edited on both branches: keep the frontmatter of the branch whose
  run is further along. Until then every command naming that run reports
  `resolve the merge conflict in <file>`.

Commands that write also refuse while git is mid-operation or the index is
locked; see [commands](commands.md).

## Credentials and security

`ccpr.config.yml` is versioned and reviewed like code, so it names only the
tracker (`base_url`, `project`), never a secret. Tokens live in the
user-local credentials file (location under [C. Local only](#c-local-only)),
keyed by the normalised `base_url`. A public repository can keep the host out
of the config too: name an `instance` instead of the `base_url`, and the
credentials file holds an entry under that name which carries the `base_url`
next to the token source. The config then cannot name a host, only pick one of
your own entries; a missing entry is an error naming the instance, and the
https rule and the private-IP rule apply to the stored URL. An entry names the token source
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
| Milestones | `.ccpr-state/milestones.yml` | In the tracker (Fix versions) |
| Sprints | `.ccpr-state/sprints.yml` | In the tracker, in a multi-version field (`sprint_field`, default `Sprints`) |
| Assignees | None | The login from your credentials entry |
| Dependencies | `depends_on` list in the item frontmatter | The built-in `Depend` link type, which must exist in the tracker |
| Repo holds | All of the above | Only `base_url` (or an `instance` name) and the project name |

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

## See also

- [commands](commands.md): syntax, exit codes, who may run which command
- [ending a run](ending-a-run.md): interruptions, abandoning, repairs
- [Design decisions](../adr/README.md)
