# Command reference

Every `ccpr` command: what it does, its key flags, what it writes and who may
run it. You rarely type these yourself: the orchestrator (the main Claude Code
session) drives the engine. The command line is for when it gets stuck, for
debugging, and for headless or CI use. `ccpr` is the installed command on your `PATH`;
every Claude Code launch needs it there, because the hooks call it.

Related: [storage](storage.md) (where files live, who commits what, the
protection layers), [ending a run](ending-a-run.md) (abandon, end, park, version
mismatch, runner stops).

## Rules for all commands

### Project, run, config

| What | Rule |
| --- | --- |
| Project root | The main checkout of the git repository containing `--project <dir>`, else `CLAUDE_PROJECT_DIR`, else the working directory. If none is a git repository: usage error, exit `2`. |
| Run | `--run <id>`, else the open run bound to this session (`CCPR_SESSION_ID`), else the only open run, else an error listing the open runs. Picking the only open run also binds the session, unless `CCPR_SESSION_ID` is unset or the session is bound to a run file that is currently missing (that binding is kept). A binding to a missing or closed run counts as none. |
| Config | `ccpr.config.yml` in the project root, if present. One that exists but is invalid makes every engine command fail with exit `1`. None at all is fine. |
| `--json` | Machine-readable output with stable keys, where the flag exists. Not on `check`, `start`, `sprint run` and `config propose-mappings`. |

With `--json`, a refusal, an error or "nothing to do" prints one line on
stderr and no JSON on stdout, for example `status` without an open run (exit
`3`) or `gate` when no gate is due (exit `1`). `gate` is the exception once a
gate is due: it prints its report on stdout while criteria are pending, and
when a recorded verdict is `failed` (exit `1`). With `--judge` and criteria
still pending it refuses with exit `2`: the report on stdout, then one error
line on stderr. The exit code says which case it was, see
[exit codes](#exit-codes).

The session-start hook exports `CCPR_SESSION_ID`; in a plain terminal it is
not set. `--run` only matters for commands that act on an existing run:
`status`, `next`, `step done`, `outcome`, `gate`, `gate-manual`, `decide`, `runs bind`
and `sprint start|worktree|next-item|run`. Everywhere else it is accepted
and ignored (`runs`, `runs start`, `runs select`, `runs take-over`, `runs measure`, `runs abandon`, `cleanup`, `inbox`,
`item`, `milestone`, `roadmap`, `sprint list`).

### Subcommands

`runs`, `step`, `inbox`, `item`, `milestone`, `sprint` and `config` are groups.
The subcommand must be the first argument after the group name, spelled in
full: `ccpr runs --json abandon x` is a usage error, because the ask rules match
`ccpr runs abandon` in exactly that spelling. Flags may be abbreviated
(`--proj`). `ccpr runs` and `ccpr inbox` alone list; `sprint`, `item`,
`milestone`, `step` and `config` alone are usage errors. `ccpr` alone prints the
help (exit `0`), an unknown command exits `2`, `ccpr --version` prints
`ccpr <version>`.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | OK. |
| `1` | Engine or validation error (also a run file that does not load, when no run is open), a recorded `failed` gate verdict, an unexpected error (one line; `CCPR_DEBUG=1` adds the traceback). |
| `2` | Usage error: bad flags, no project root, several open runs and no `--run` (for `sprint run`: several open runs that have a sprint), a partial or misdirected `gate --judge`, `runs select` without `CCPR_SESSION_ID`. |
| `3` | Nothing to do: no open run, `check` found no files, `sprint next-item` with nothing pickable. |
| `4` | The installed ccpr cannot go on: it is older than the project's or the run's `ccpr_version`, or the run's recipe or phase is gone (below). |
| `130` | `sprint run` only: interrupted. |

A command that stops with a message, or warns, uses one of three forms on
stderr. A refusal or error that ends the command with exit `1`, `2` or `4` is
`<prog>: error: <message>`. A nothing-to-do message (exit `3`), for example for no
open run or for `check` finding no files, is `<prog>: <message>`, with no word
after the program name. A warning that does not change the exit code is
`<prog>: warning: <message>`. A command whose result is a report on stdout exits `1`
without an `error:` line when the report is a failure: a `gate` that records a
`failed` verdict, `check` with findings, `inbox ingest` with rejected files, and a
failed `sprint run`. `inbox ingest` with an unreadable `incoming/` or `entries/`, or an unusable `rejected/`, ends with the
`error:` form instead, naming the path. With no open run, a run file that does not load is
an error (exit `1`), not "no open run": the message names the file, its load
error and the hint `ccpr runs abandon <run> --reason <why>`. This also holds for
the run file of an already closed run, and `ccpr runs abandon` deletes such a file.
The only open run is used although another run file does not load.

Exit `4` means the installed ccpr and the project or run do not match:

- **Older than the project's pin.** `runs start` refuses when the installed
  version is older than `ccpr_version` in `ccpr.config.yml`
  (`check_installed_version_against_pin`). Run `uv tool upgrade ccpr` (or
  install the newer tag, if you installed a concrete tag), or have a human set
  the pin with `ccpr config pin-version`.
- **Older than the run.** A run records the installed version as `ccpr_version`
  when it starts. `step done`, `outcome`, `gate`, `gate-manual`, `decide`,
  `runs bind`, `sprint start` and `sprint run` refuse before writing anything
  when the installed version is older than that
  (`refuse_when_run_cannot_continue`). Run `uv tool upgrade ccpr` again (or
  install the newer tag, if you installed a concrete tag), or end the run with
  [`runs abandon`](#ccpr-runs-abandon).
- **Recipe or phase gone.** The same commands, and `next`, refuse when the
  installed ccpr no longer has the run's recipe or current phase
  (`recipe_or_phase_gone`). The message names `runs abandon` and a restart with
  `runs start <recipe> --at-phase <phase> --reason <why>`.

A ccpr that is newer than the project's pin only warns (session start,
`runs start`). A run file written before `ccpr_version` existed carries only the
legacy `ccpr_ref`; for it the version check is skipped, the recipe and phase
check still applies. See [ending a run](ending-a-run.md) and
[Updating ccpr](#updating-ccpr).

### Writes, commits and the git guard

A command that writes commits its own files at once as `chore(ccpr): ...`;
ccpr never pushes. `step done` and a passing `gate` first commit the documents
a step or phase declares as outputs, by explicit path, as `docs(ccpr): ...`;
anything else you have staged stays staged. Every command not marked
read-only below is guarded: it refuses, and changes nothing, when

- a merge, rebase, cherry-pick, revert or `am` is in progress, `.git/index.lock`
  exists, or paths are unmerged;
- the branch of a work item (`item/<id>`), of a run (`run/<run id>`) or of a sprint (`sprint/<name>`) is checked
  out in the project root. The engine commits state on the checked-out branch, so run it in the main
  checkout; a run in a worktree builds in its own worktree and leaves the main checkout on its branch.
  A bare `ccpr` in an item or run worktree, or with `--project <worktree>`,
  acts on the main checkout (the project root is the parent of the git common
  dir) and is refused only when the main checkout itself has an `item/<id>`,
  `run/<run id>` or `sprint/<name>` branch checked out. The message names the branch and says to switch
  the main checkout back to the integration branch first. This holds for a run that recorded a sprint without a
  worktree too: its sprint branch in the main checkout is refused like any other.

Not guarded (never refused by the git check): `check`, `start`, `status`, `next`, `roadmap`, `runs`
(list), `runs select`, `runs measure`, `inbox` (list), `inbox mark-seen`, `item show|list`,
`milestone list`, `sprint list|next-item`, `config detect|show|propose-mappings`
and `--help`.

### Who may run what

A human in a normal terminal is never restricted. In Claude Code the
permission rules decide; everything else is a
request in the agent and step texts, not enforced:

| Commands | Who | How |
| --- | --- | --- |
| `decide`, `runs abandon`, `gate-manual`, `config pin-version`, `config permission-mode` | the human only | permission prompt (`ask` rules); `gate-manual` takes the full `--judge` set including `manual` criteria, `gate --judge` refuses a `manual` one |
| `gate`, `step done`, `outcome`, `runs start\|bind\|select\|take-over\|land`, `sprint start`, `sprint worktree`, `inbox ingest\|mark-seen\|note\|resolve` | the orchestrator in the main session | request: subagents only read |
| `sprint run` | the human, in a terminal | request: never from a Claude Code session |
| `item add`, `item set`, `item note`, `milestone add`, `milestone release` | main session or a human terminal | request |
| `cleanup` | main session or a human terminal; no permission prompt, because git keeps what it removes | request |
| `item ask` | every role | request |
| `item resolve` | `senior-developer` and the main session | request |
| `item accept`, `item reject` | main session | request |
| `config write`, `config propose-mappings` | main session | request; a config change fails the gate criterion `unchanged` |
| `config credentials` | main session | request |
| `config pin-version`, `config permission-mode` | the human only | permission prompt (`ask` rule), see the first row |
| `status`, `next`, `roadmap`, `runs` (list), `runs measure`, `inbox` (list), `item show\|list`, `milestone list`, `sprint list\|next-item`, `config detect\|show`, `check`, `init`, `start` | everyone | open |

- A permission prompt cannot be shown in the modes `bypassPermissions` and
  `dontAsk`; the five human-only actions are denied there. `init` writes one
  `ask` rule per action. An env prefix, an
  absolute path, a variable or `eval` can get around a rule; that is accepted
  ([ADR 0010](../adr/0010-wall-check-request.md)).
- The sprint build step has the orchestrator run every `ccpr` command itself;
  subagents report in their result text. See
  [the software-project recipe](recipes/software-project.md).
- The permission rules `init` merges into `.claude/settings.json`, and what
  they protect: [storage](storage.md#protection).

**Unattended sessions.** The headless sessions of `sprint run` run with the
runner's allow-list (below). A prompt cannot be answered there, so the
human-only actions are refused. Measured with Claude Code 2.1.294 and the
earlier set of eight `ask` rules (four actions, each in the `ccpr` and the
`.ccpr/bin/ccpr` form; `config permission-mode` was added later and is not in
this measurement): in headless
`claude -p` sessions 16 of 16 cases were refused (the eight `ask` entries in
`auto` and `manual` mode); in an
interactive session in auto mode all 8 `ask` entries raised the permission
prompt (internal live checks). Ask in the ticket with `ccpr item ask` and stop with the item.

## Setup and validation

### `ccpr init`

```
ccpr init [--project <dir>] [--non-interactive] [--json]
```

Technical setup. Safe on every clone and in CI, idempotent, asks no
configuration questions (that is the `project-setup` recipe). In order:

1. Needs a git repository; without one it asks `Run git init now? [y/N]` on a
   terminal, otherwise (or with `--non-interactive`) it fails.
2. Detects entries left by the submodule installation: a hook command in
   `.claude/settings.json` that points into `.ccpr/hooks/`, a permission rule in
   `allow` or `ask` that contains `.ccpr/bin/ccpr`, a `.ccpr` submodule path in
   `.gitmodules`. Any finding stops `init` with exit `1` before step 3, so
   nothing is created in the project (a `git init` from step 1 is the only
   possible exception); it names each entry and the manual procedure (remove the entries
   and the submodule by hand, then run `init` again; see
   [Migrating from the submodule installation](#migrating-from-the-submodule-installation)). A file it cannot read or
   parse yields no finding here. Then an existing `ccpr.config.yml` is checked;
   see the paragraph after this list.
3. Creates `.ccpr-custom/recipes/`, `.ccpr-state/runs/` and
   `.ccpr-state/inbox/incoming/` (with `.gitkeep`) and the `.gitignore` files
   under `.ccpr-state/`; commits the new `.ccpr-state` files as
   `chore(ccpr): init state directories`.
4. Replaces a blanket `.claude` line in `.gitignore` (`.claude`, `.claude/`,
   `.claude/*`, `.claude/**`, each also with a leading `/`) by
   `.claude/settings.local.json` and reports each replaced line. Unless git already ignores
   `.claude/settings.local.json` (by `.gitignore`, `.git/info/exclude` or a global excludes file), it then
   appends that line to `.gitignore` in the file's own line ending and reports
   `gitignore: added .claude/settings.local.json`; where a rule already ignores the file it adds
   nothing. This happens before step 7 writes an absolute path into that file. Writes
   `.claude/agent-memory/**/MEMORY.md merge=union` to `.gitattributes` unless
   the line is already there. The line gets the file's own line ending, and it
   counts as already there only as git reads it: spaces and tabs at either end
   are ignored, nothing else. A file without any line ending gets `\n`, and a
   lone `\r` is never taken as a line ending.
5. Copies `agents/*.md` of ccpr and the project's own agents in
   `.ccpr-custom/agents/*.md` to `.claude/agents/` as plain files and updates
   the managed block in `.gitignore`. The same block lists `.ccpr-worktrees/`, the directory inside the
   project where run and sprint worktrees live, also when the project has no agent copy; commit the
   block, because `ccpr runs start` and `ccpr sprint start` refuse while git does not ignore that
   directory. An own agent file that is invalid (name,
   schema, `permissionMode` or `hooks`, a symlink) stops `init` before anything
   is written: exit `1`, one line `invalid own agent: <file>: <field>: <reason>`
   each. A file that is not an earlier copy is a
   conflict (exit `1`) and is never overwritten; the copy of an agent whose
   source is gone is removed. A copy that is overwritten because it differed is
   named in one line each: `agent copy overwritten: <path> differed from the
   installed definition`.
6. Merges ccpr's hook registrations and its permission rules (`deny`, `ask` and `allow`:
   `SendMessage`, run and settings files, `ccpr decide`, `ccpr runs abandon`, `ccpr`) into
   `.claude/settings.json`; nothing else in the file changes. A file that is not
   a JSON object, or is a symlink, stops `init`; so does a linked `.claude`, which the paragraph after this list
   covers.
7. Removes the entry an older ccpr wrote for the worktrees directory (the sibling directory
   `<project>.worktrees`, as an absolute path) from `permissions.additionalDirectories` in the
   user-local `.claude/settings.local.json`, and says what it removed. Any other entry stays, a missing file
   is not created, and ccpr writes no `additionalDirectories` entry any more, because the worktrees lie
   inside the project. In the same file it adds a read-only rule `Read(/<absolute path>/**)` for the
   ccpr data directory to `permissions.allow`, because the step documents that `ccpr next` names lie in that
   directory, outside the project, and a session in the default permission mode would ask before reading
   them. The rule gives no write access. It is written for the resolved path of the data directory and,
   where the path as `ccpr next` prints it differs because of a symlink, also for that path. A data
   directory inside the project gets no rule. It says what it added, or that the rule was already there. A
   rule for an earlier data directory (after a Python or install change) stays in the file; `init` does not
   remove it. In the same file it also sets `autoCompactWindow` to `500000`, so that a long orchestrator
   session compacts earlier, but only when the key is missing: an existing value stays whatever it is, and
   `init` says `autoCompactWindow is already set (<value>), left as it is`. A project that already uses ccpr
   gets this key, and the hint to run `/compact` after a closed run (`BRIEF.md`), only after a new ccpr
   release, a reinstall and `ccpr init`. If git tracks `.claude/settings.local.json`, step 4 adds no ignore line for
   it and this step writes no path or rule into it; `init` then says `settings.local.json: .claude/settings.local.json
   is tracked by git` and names the way out: run `git rm --cached .claude/settings.local.json`, then
   `ccpr init` again, which adds them (the `autoCompactWindow` key counts as one of the writes). `init` stops with exit `1`, naming the file and writing
   nothing into it, if the file is a symlink, cannot be read, is not valid JSON, is not a JSON object, has a
   `permissions` that is not a JSON object, or has a `permissions.additionalDirectories` or a
   `permissions.allow` that is not a JSON array.
8. Runs a self-test (agent copies, settings and hooks; the `legacy-entries`
   check, which fails on the same entries as step 2; with a config, its
   validity and the work-item provider: `youtrack` needs a resolvable token, a
   request that succeeds and a project with the custom fields `Type`, `State`
   and `Priority`; a missing milestone or sprint field is only a warning that
   names `milestone_field` or `sprint_field`; a token that may not list the
   project's custom fields makes that check a warning that says the fields were
   not checked; for `files` a missing `.ccpr-state/workitems/` is only a
   warning).

An existing `ccpr.config.yml` that is not a valid config (not a regular file,
unreadable, invalid YAML, a schema issue) stops `init` with exit `1` before
step 3, so nothing is created in the project (a `git init` from step 1 is the
only possible exception). An absent config is fine.

A `.claude` or `.claude/agents` that is a symlink or not a directory stops `init` the same way, right after step 1
and before step 2 reads anything: exit `1`, one line `unsafe .claude directory: <path>: <reason>` and the way out
(replace the link or file by a real directory, run `init` again). Every link is refused, also one into the project
and a dangling one, because steps 5 to 7 would write, and the self-test of step 8 would read, behind it. Nothing
is written in or behind the link. A project directory that is itself reached through a symlink works as before.

`init` rolls nothing back: a failure after step 2 leaves what the steps before
it wrote; a failed commit in step 3 leaves the created directories; an
unreadable `.gitignore` in step 4 leaves what step 3 wrote, and an unreadable
`.gitattributes` leaves that plus the `.gitignore` lines already replaced, which
`init` names; and a conflict in step 5 leaves the agent copies that did not
conflict.

Exit: `0` ok, `1` a step or the self-test failed, `2` no project root. Only the
`.ccpr-state` scaffolding is committed; `.claude/settings.json`, `.gitignore`,
`.gitattributes` and `.ccpr-custom/` are left for you.

### Migrating from the submodule installation

For a project that has ccpr as a `.ccpr` submodule. Do it in a terminal,
with no Claude session running in the project, and in this order:

1. Close or abandon every open run.
2. Install the package ([README](../../README.md#install)) and check `ccpr --version`.
3. Remove the old hook entries (commands that point into `.ccpr/hooks/`) and
   the `Bash(.ccpr/bin/ccpr ...)` permission rules from
   `.claude/settings.json`. Commit.
4. Only then remove the submodule, and commit:

   ```sh
   git submodule deinit -f .ccpr
   git rm -f .ccpr
   rm -rf .git/modules/.ccpr
   ```

5. `ccpr init`, review `git diff .claude/settings.json`, then
   `ccpr config pin-version` (human), and commit.

Never the other way round: with the submodule gone and the old hook entries
still in place, every hook command fails and blocks each prompt. `ccpr init`
also stops while any of these entries is left
([`ccpr init`](#ccpr-init), step 2).

If a session is already locked up that way, start it once with
`claude --settings '{"disableAllHooks": true}'` and repair the settings
file. This switches off the team guard too: use it only to repair. Without
a session, edit `.claude/settings.json` in a terminal.

### `ccpr check`

```
ccpr check [<path> ...]
```

Validates recipes, phase manifests, step files and agent definitions against
their schemas, including cross-field rules (a phase's `gate_by` agent may not
be in its own `team`).

- **No paths:** the recipes, phases and agents shipped in the installed package, the
  project's work-item files, the cross-file resolver (unknown `use`/`handoff`/
  agent references, duplicate ids, missing or orphaned step files, stale
  `based_on` copies as warnings) and work-item cross-checks (parent not an epic,
  unknown milestone or sprint, duplicates, a `ready` item with open questions,
  `depends_on` problems; `files` provider only). The resolver also checks the
  project's `.ccpr-custom/` (its recipes and phases) and each directory named in
  `recipe_sources` of `ccpr.config.yml`: an error in their files is reported,
  but the files are not counted in `N file(s) checked`. It also checks every pack file in
  `.ccpr-custom/regulatory/`, whether `ccpr.config.yml` names it or not (not counted either): the
  schema, an `id` equal to the file name, a name that is also a shipped pack's, and review judges that
  are shipped agents. It checks every file in `.ccpr-custom/agents/` as well (not counted either):
  the schema, a kebab-case name equal to the file name, no clash with a shipped agent, `orchestrator` or a Claude Code
  built-in, no `permissionMode` or `hooks`, no symlink, and no use as a judge (`gate_by`, a
  `review` criterion's `by`). Each error carries the file path. See [Own agents](storage.md#own-agents).
- **Paths:** exactly those files, or every `.md` under a directory; resolver and
  work-item cross-checks are skipped. A pack file under a `regulatory/` directory and an agent file
  under `.ccpr-custom/agents/` are checked against their schema only; the clash, name and judge
  checks run only in `ccpr check` without a path.
- **Inbox entries:** `ccpr check .ccpr-state/inbox/entries` is the command the inbox messages name for an
  invalid entry file. It reports every `*.md` directly in `entries/` that the inbox does not list, each with the
  file and the reason, and exits `1`. It also reports a `*.md` in a subdirectory of `entries/`, which the inbox
  never lists, as `cannot determine file kind`. A file directly in `entries/` is invalid when it cannot be loaded as an entry (bad YAML, a schema
  problem, conflict markers, not UTF-8, no permission to read it, a symlink, a directory, a FIFO), has a file name that is not
  16 lowercase hex characters, has no `fingerprint`, or has a `fingerprint` that differs from its file name. It never waits on a FIFO.
- **Malformed constitution lines:** a run without paths warns once per malformed
  rule line in `.claude/rules/constitution.md`, and the subagent context names
  the skipped lines; a malformed rule line is a list item (`-`, `*` or `+`
  followed by a space) in `## Must` or `## Should` that is not
  `- C<n>: <sentence>`.
- `ccpr.config.yml` is validated only when you name it
  (`ccpr check path/to/ccpr.config.yml`). A run without paths reads it only to
  find `recipe_sources`; an invalid config is ignored there, and `commands` is
  never cross-checked, because it stays empty until planning writes it. A
  `command` criterion naming a command that is not configured is reported by
  `ccpr gate`, when the criterion runs. Naming a config that passes its schema check also checks that every
  `regulatory` name resolves to a valid pack, shipped or in `.ccpr-custom/regulatory/` next to that config; each name
  that does not is reported as an error of the field `regulatory`.
- **Shell syntax in `commands`:** a named `ccpr.config.yml` that passes the schema check also prints a warning on
  stderr (`ccpr check: warning: ...`) for each `commands.<name>` entry that uses a leading `cd`, a `VAR=value`
  prefix, `&&`, `||`, `|`, `;`, `&` or a redirect (`<`, `>`, `2>&1`) outside quotes, because entries run without a
  shell. The warning names the entry and the way out (`sh -c '...'`, a Makefile target or a script). It is not
  counted and does not change the exit code. `$(...)`, backticks, globs and `~` are not reported, the inner command
  of a `sh -c` call is not checked, and an entry that cannot be parsed is not reported either. A config with a schema
  error gets the error and no warning. A run without paths does not look at `commands`.

Output: `path:line: field: reason` per problem (line is best effort), then
`N file(s) checked, M error(s)`. Exit: `0` valid, `1` errors, `2` a path does not
exist, `3` no files (deliberately not `0`). No `--project`, no `--json`.

### `ccpr start`

```
ccpr start [claude-args...]
```

Opens an interactive Claude Code session in the project root whose first message
makes the orchestrator report where the project stands. Extra arguments go to
`claude` unchanged; the process replaces itself with `claude`. Needs a terminal
(else exit `2`), `claude` on the `PATH` (else `1`) and a git repository as project root
(else `2`). Plain `claude` still works; this is a convenience.

## Configuration: `ccpr config`

`ccpr config <detect|write|credentials|show|propose-mappings|pin-version|permission-mode>`. Root as for `init`; no
`--run`. Credentials: see [storage](storage.md).

### `ccpr config detect`

```
ccpr config detect [--project <dir>] [--json]
```

Local, network-free read of the project; writes nothing: languages and
frameworks, git host guess, whether `docs/` exists, suggested test and lint
commands, greenfield or not, whether a config exists. Anything under the name
`ccpr.config.yml` counts as an existing config, also a directory or a dangling
symlink; if it is not a valid config, `--json` lists each problem under
`config_issues` (left out when there is none) and the text output prints one
`config issue:` line per problem. A symlinked `ccpr.config.yml` is always
reported as a config issue, also when its target is a valid config, because
`config show`, `config write`, `config propose-mappings` and
`config pin-version` refuse a symlink.

Each suggested command is checked without being run, on its first word only.
A bare name is looked up in `.venv/bin`, `venv/bin`, `node_modules/.bin` and
`vendor/bin` of the project, in this order, then on the `PATH`; a local
directory wins over the `PATH`, and the suggestion then names that relative
path (`.venv/bin/pytest -q`), because a configured command is run without a
shell. A first word with a slash must be an executable file (a relative path
counts from the project root). A command that is not found, is not an executable file or cannot
be parsed is left out of `suggested_commands`; `--json` lists it under
`command_gaps` (command name to `command` and `reason`) and the text output
prints a `command gaps:` block with one `<name>: <command> -- <reason>` line
each. The inner command of a `sh -c` call is not checked. `config write`
does not check a command given in the answers.

### `ccpr config write`

```
ccpr config write [--project <dir>] --answers <file.yml> [--dry-run] [--json]
```

Merges the detected facts and an answers file (shape `SetupAnswers`; the `write`
step of `project-setup` has a complete example) into `ccpr.config.yml`.

- A given answer wins; an omitted one keeps the existing value; an explicit empty
  list or dict clears it. `work_items` is replaced whole. An invalid existing
  config is not carried over except a valid `ccpr_version` (a notice names the
  first problems and the kept version). If the file cannot be read as YAML (not
  valid UTF-8 or not valid YAML), or its `ccpr_version` is present but not a
  PEP 440 version string, the write is refused with exit 1 and nothing written;
  repair the file by hand, or delete it, run `config write` again and have the
  human run `config pin-version`.
- The result is validated (including every regulatory pack named, shipped or the project's own in
  `.ccpr-custom/regulatory/`; an invalid or clashing project pack is refused with its file path), a unified
  diff is printed, the file is written atomically. A symlinked config is
  refused. A config that is not a regular file (for example a directory) is
  refused and nothing is written, also with `--dry-run`.
- A raw `token` in the answers is rejected. `youtrack_credentials`
  (`token_env` or `token_file`, optional `login`) goes to the user-local
  credentials file, never the config, and needs the `youtrack` provider.
  `work_items.youtrack` names the tracker with `instance: <name>`, and the
  credentials answer carries the `base_url`: the host is filed under the name
  and the config gets only the name. A `base_url` in `work_items.youtrack` is
  refused (non-zero exit, nothing written, the message points to `instance`). A
  credentials file with an entry keyed by a URL is refused too; delete that
  entry, then write again. With the `youtrack` provider an invalid credentials
  file stops `config write` before anything is written (a dry run too); with the
  `files` provider it is not read. The answers file is validated before anything is written. If the name is already filed under another host, the output adds
  `rebinding: <old> -> <new>` (dry run too, and `credentials_previous_base_url`
  in `--json`); read it before you confirm. The
  exact binding (token source to host) is printed; the token value itself is
  never read. Run `--dry-run` first to see the binding before anything is
  written. When the entry is plain http to a literal private IP with
  `allow_insecure_http: true`, `config write` prints the same unencrypted-token
  warning as `config show` after the binding lines (`insecure_http_warning` in
  `--json`, only when set); a dry run judges the `youtrack_credentials` in the
  answers file, otherwise the credentials file after the write is judged.
- `config write` prints a `command gaps:` block (`command_gaps` in `--json`, only when there is one) for each command `config detect` could not find that the written config does not carry; a command given in the answers or already in the config is not listed. It is a notice, not an error: the exit code stays `0`.
- `config write` rewrites the whole file from the merged config, so YAML comments in an existing `ccpr.config.yml` are dropped.
- `--dry-run` writes nothing but is still refused while git is busy.

Exit: `0` ok; `1` validation error (nothing written) or the credentials file
could not be written (the config is then already written); `2` answers file
missing, no project root or `--project` not a directory. The config is written,
not committed.

### `ccpr config credentials`

```
ccpr config credentials [--project <dir>] --answers <file.yml> [--dry-run] [--json]
```

Files the `youtrack_credentials` of an answers file (the file `config write` takes)
in the user-local credentials file. It writes no `ccpr.config.yml`.

- It prints the binding line, as `config write` does. If the name is already
  filed under another host, it adds `rebinding: <old> -> <new>`. When the
  entry is plain http to a literal private IP with `allow_insecure_http: true`,
  it prints the unencrypted-token warning after the binding lines.
- `--dry-run` prints the binding and writes nothing.
- `--json` prints the `credentials_*` keys of `config write`, and
  `insecure_http_warning` only when set.
- It never reads or prints a token value.
- It refuses with exit `1` and writes nothing when the answers are invalid,
  `work_items.provider` is not `youtrack`, the answers have no
  `youtrack_credentials`, or the credentials file is invalid. It also exits `1`
  when the credentials file cannot be written.
- It exits `2` when the answers file is missing.
- It is refused while git is busy, like `config write`.

### `ccpr config show`

```
ccpr config show [--project <dir>] [--json]
```

Prints the config on disk. None is not an error (exit `0`); a symlinked or
invalid one exits `1`. For `youtrack` it reports whether a credentials entry
exists and where from, never the token, and warns about plain `http`. With an
`instance` it names the instance, never the host from the credentials file.

### `ccpr config propose-mappings`

```
ccpr config propose-mappings [--project <dir>] [--answers <file.yml>]
```

For `youtrack`: reads `work_items.youtrack`, resolves the token from the
credentials file and prints a type, state and priority mapping built from the
tracker's own values.

- A ccpr value matches the tracker value of the same name, ignoring case,
  hyphen, space and underscore (ASCII names only): `in-progress` matches
  `In Progress`. When two tracker values have the same normalised name, neither
  is proposed and both are listed as unplaced.
- It then adds default values of a YouTrack project, only when the tracker has
  them: `critical` Show-stopper, `high` Major, `medium` Normal, `low` Minor;
  `open` Backlog, `wont-do` Cancelled; `story` Feature, `bug` Cosmetics,
  Exception, Usability Problem and Performance Problem. A ccpr value with
  several tracker values becomes a list. A comment line starting
  `# default guesses, check them:` names these entries.
- Unmatched ccpr values are left out and unplaced tracker values are listed as
  comment lines. When any tracker value stays unplaced, a `# warning:` comment
  line and a `warning:` line on stderr say that every tracker value must be
  mapped, or reading an item that has an unmapped value fails.
- The `warning:` line and the `using ... for ...` line go to stderr, so only
  stdout belongs in the answers file; `2>&1` would mix them in.
- It never proposes `resolved`: a tracker state named "Resolved" is often
  terminal, while ccpr's `resolved` is non-terminal ("waiting for acceptance"),
  so you place it yourself. It does propose `ready` when the tracker has such a
  state.
- `--answers <file.yml>` reads `work_items` from that answers file instead of
  `ccpr.config.yml`. The answers win over an existing config, and a config
  that is missing or invalid is not read. A setup run can so propose mappings
  before `config write`; the token comes from the credentials file, so file it
  first with `config credentials`.
- With `--answers`, a missing answers file exits `2`, and invalid answers or the
  `files` provider exit `1`.
- No token or URL argument, writes nothing, exit `1` without a config and
  without `--answers`, or with another provider, no `--json`.

### `ccpr config pin-version`

```
ccpr config pin-version [--project <dir>] [<version>]
```

Sets `ccpr_version` in `ccpr.config.yml`, the version this project expects.
It is the only command that sets it. Human only: an `ask` rule makes Claude
Code prompt for it.

- Without `<version>` it pins the installed ccpr version; with one, that
  version in its normalised spelling (`v1.0` is stored as `1.0`). It must be a valid version (looks like `0.4.0`). With no
  installed ccpr distribution found (`unknown`) there is no default, so pass
  one.
- It needs an existing, valid config and keeps its other settings: no
  config, a symlinked or an invalid one is refused.
- It rewrites the whole file from the loaded config, so YAML comments in `ccpr.config.yml` are dropped.
- A pin during an open run is allowed: the gate's `unchanged` criterion ignores a `ccpr.config.yml` change that only sets `ccpr_version`; a `read_only` phase still fails on it.
- Prints `pinned ccpr_version <version> in <path>`. The file is written, not
  committed.

Exit: `0` ok; `1` no valid version to pin, or no usable config (nothing
written); `2` no project root or `--project` not a directory.

### `ccpr config permission-mode`

```
ccpr config permission-mode [--project <dir>] <acceptEdits|auto>
```

Sets `permissions.defaultMode` in the project's `.claude/settings.local.json`,
the Claude Code permission mode for you only. It writes nowhere else: not the
committed `.claude/settings.json`, not `~/.claude`. Human only: an `ask` rule
makes Claude Code prompt on every call, so an agent cannot raise the mode
unseen. The `project-setup` recipe runs it when you ask for a mode.

- The mode is exactly `acceptEdits` or `auto`; any other value is a usage
  error and nothing is written. Claude Code 2.1.316 accepted both values as
  `defaultMode` in `.claude/settings.local.json`, and in auto mode the `ask`
  rule for `ccpr decide` still raised the permission prompt (checked by hand
  on 2026-11-02 on macOS with the interactive
  internal live checks). The `ask` rule for
  `ccpr config permission-mode` itself was not part of this check.
- A missing file is created with just that key. In an existing file every
  other entry stays as it is; an existing `permissions.defaultMode` is
  replaced and the output names the old value.
- A symlinked file, a symlinked `.claude` (also one into the project), a file that is not valid JSON or not a
  JSON object, or `permissions` that is not an object is refused and left as it is; nothing is read or written
  behind the link, and the output names the path.
- Prints `set permissions.defaultMode <mode> in <path>`, with `(was <old>)`
  after the mode when it replaced a value. The file is written, not
  committed (it is gitignored).

Exit: `0` ok; `1` unusable settings file (nothing written); `2` no project
root, `--project` not a directory, or a mode other than the two allowed.

## Runs

These act on one run, chosen as in [Project, run, config](#project-run-config).

### `ccpr status`

```
ccpr status [--project <dir>] [--run <run-id>] [--json]
```

Snapshot of the run: id, recipe and version, phase and iteration, base commits,
the run's worktree (see below), effective team, status, next action, open decisions, deferred items, gate
attempts, last verdict, how the run was selected, inbox counters (and a line when
files wait or are stuck in `incoming/`, and a line naming an inbox directory that cannot be read;
`--json` carries those paths as `inbox.unreadable` and the stuck files as `inbox.stuck`), and for a run with an epic the epic, its open items
and overdue milestones. For a work item that is not an epic, `--json` has
`work_item` with `id`, `title`, `type` and `state` (and `mirror_notice` when there
is one), and the text has the line `work item: <id> <title> (<state>)`. A tracker
problem becomes a one-line notice. A
`ccpr versions:` line names the installed version, the project's pin and the
version the run started under (`--json`: `ccpr_versions` with `installed`,
`expected`, `run`). Works for a closed run via `--run`, unless [`ccpr cleanup`](#ccpr-cleanup) removed its
file (`no run file at <path>`). Read-only.

For a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)), the text has the line
`worktree: <path>` after `run base:` and `--json` has `worktree` with that path. Both are left out
for any other run.

For an open run whose work item is assigned to someone other than your tracker login, `--json` has
`work_item.ownership_warning` and the text a line before the `work item:` line (next to `mirror_notice`). It names the
assignee and `ccpr runs take-over <run-id>`, because the run may be in use in another clone (see
[handover](handover.md)). It is left out for a closed run, an unassigned item, an unknown login (the files provider has
none) and a tracker error (the `unavailable` notice stays). The session-start hook makes no tracker call and shows no such warning.

For a run whose sprint lives in its own worktree (see [`ccpr sprint start`](#ccpr-sprint-start)), the text has the line
`sprint worktree: <path>` after `run base:` and `--json` has `sprint_worktree` with that path. Both are left out
while the run has no sprint worktree.

`--json` has `review_range` with `base` and `head`, and the text has the line `review range: <base>..<head>`,
right after the `worktree:` line when there is one, else after `run base:`. A review reads the commits
`<base>..<head>` and the diff `<base>...<head>`. For a run without a worktree it is `run_base..HEAD`: `base` is the
run base and `head` is `HEAD`. For a run in a worktree it is the commits on `run/<run id>` that the branch checked
out in the main checkout does not reach (`base` is `refs/heads/<that branch>`, `head` is
`refs/heads/run/<run id>`), so commits that another run lands on that branch while this run is paused, or that a
pull brings in during the run, are not in it. For a run whose sprint lives in its worktree it is the commits on
`sprint/<name>` that the branch checked out in the main checkout does not reach (`head` is
`refs/heads/sprint/<name>`), so a base that `ccpr runs land` merged into the sprint branch is not in it either. When
the main checkout is on a detached HEAD or has a `run/*`, `sprint/*` or `item/*` branch checked out, or when
the run branch of a run in a worktree, or the sprint branch of a sprint in its worktree, does not exist (for a run branch that exists only as a remote-tracking branch, such as after a handover, the way out is `ccpr runs take-over <run-id>`; without one it is the `git reflog` restore), the range cannot be determined: `ccpr status` still exits `0`
and shows everything else, `--json` has `review_range` as `null` and `review_range_error` with the reason and the
way out, and the text has `review range: cannot be determined -- <reason and way out>` in place of the range.
A run without a worktree is not affected.
The review's `base_commit` is the output of `git merge-base <base> <head>`: the run base for a run without a
worktree, the fork point of the run branch for a run in a worktree.
For a run in a worktree, or with its sprint in one, whose integration branch does not contain the run's start commit (`run_base`), `--json` also
has `review_range_warning` with the reason and the way out and the text has `review range warning: <text>` right after
the `review range:` line; the range is still shown, and the review shows the warning to the human, who confirms the
range or switches the main checkout first. A run without a worktree, without a run base or with an undeterminable range
has none.

An invalid file in `inbox/entries/` (see [`ccpr inbox`](#ccpr-inbox)) is named on a line after the inbox counters:
`` inbox: invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, then repair or delete it; the counts above may be too low ``.
The exit code stays `0`, and `--json` carries the paths as `inbox.invalid`, only when there are some.

### `ccpr next`

```
ccpr next [--project <dir>] [--run <run-id>] [--json]
```

Only the next action: steps (with agents and step documents, unattended ones
marked), an outcome to record, a due gate, a pending decision or the definition
of done. Exit `1` for a closed run. Refuses with exit `4` when the run's recipe
or phase no longer exists. Read-only.

### `ccpr runs`

```
ccpr runs [--project <dir>] [--json]
```

Lists open runs. Run files that do not load, are uncommitted, differ from `HEAD`
or hold merge markers are listed as issues on stderr, most with the way out
`ccpr runs abandon <id> --reason <why>`. In `--json`, a run that builds in a worktree has `worktree` with
its path; the field is left out for any other run. Read-only.

### `ccpr runs start`

```
ccpr runs start [--work-item <id>] [--milestone <name>]
                [--at-phase <phase> [--iteration <n>] --reason <text>]
                <recipe>
```

Starts a run and binds the session to it (if `CCPR_SESSION_ID` is set).

| Flag | Meaning |
| --- | --- |
| `<recipe>` | Recipe id. |
| `--work-item <id>` | The item the run belongs to. Required, optional, forbidden or deferred by the recipe's `work_item.mode` (`required`, `optional`, `none`, `later`). |
| `--milestone <name>` | Must exist; governed by `milestone.mode`. |
| `--at-phase <phase>` | Start at a later phase, only at a boundary. Needs `--reason`. |
| `--iteration <n>` | With `--at-phase` on a `repeat: per-sprint` phase: the iteration (`0` or more, required there). Elsewhere omit it or give `0`. Needs `--at-phase`. |
| `--reason <text>` | Why it starts late. Required with `--at-phase`, refused without. |

- Refuses with exit `1`, before it writes anything (also with `--at-phase`), when a name in `regulatory` of
  `ccpr.config.yml` does not resolve to a valid pack; the message names each pack, the reason and the way out
  (repair the pack file or the `regulatory` list, then start again).
- Creates the run file under a run id that no start commit in the history of any ref has used, so the id of a run
  removed by [`ccpr cleanup`](#ccpr-cleanup) is not drawn again (a shallow clone knows only the history it has, and a history git cannot read counts no id as taken), pins `recipe_version`, records the installed ccpr version as
  `ccpr_version`,
  records the iteration and run base (the project's `HEAD`) and the content
  tree of the working tree at that moment (what `unchanged` compares
  against), and commits
  `chore(ccpr): <run> start`.
- A recipe with `worktree: true` (a boolean in its frontmatter, `false` when left out) gets its own git
  worktree: before it writes the run file, `ccpr runs start` creates `.ccpr-worktrees/<run id>` (inside the project) on a
  new branch `run/<run id>` from the branch checked out in the main checkout, and runs `commands.setup` of
  `ccpr.config.yml` in it if there is one. The run branch starts from the last commit of that branch
  (`refs/heads/<branch>`), so uncommitted changes in the main checkout, and the run file itself, which is
  committed afterwards, are not on `run/<run id>`. A failing setup is reported with its exit status and the last
  lines of its output. Anything already at that path, or an existing `run/<run id>` branch, is refused
  with exit `1` and nothing is changed; the message says to start the run again, which picks another run id.
  If the worktree, its setup or the run file fails, `runs start` exits `1` naming the cause, writes no
  run file and no commit, and removes the worktree and branch it created itself, never one that was there
  before. The run file then has `worktree: true`, left out for any other run, and a run file without it runs
  as before. The command prints the line `worktree: <path>`, and `--json` has `worktree` with that path.
- A recipe with `worktree: true` in a project without `commands.setup` starts all the same. The command then prints the
  warning "the worktree <path> has no environment of its own: this project has no commands.setup -- if its tests need
  one (e.g. a virtual environment), add commands.setup with `ccpr config write`" on stderr, and `--json` has the same
  text in `warning` instead; the field is left out when there is no warning. A recipe without `worktree: true` and a
  project with `commands.setup` get no warning.
- A work item is validated first and nothing is written if that fails: it exists,
  is not `done` or `wont-do`, has a type the recipe allows, and is an epic if a
  gate criterion needs one. Criteria that need `--work-item` (unless
  `work_item.mode: later`): `epic-done`, `epic-planned`, `epic-bound`,
  `sprint-planned`, `sprint-done`; `milestone-done` and `milestone-released` need
  `--milestone`. Only
  criteria from the start phase onward count. `sprint-planned` holds when at
  least one item of the run's epic carries the sprint, `sprint-done` when every
  such item is `done` or `wont-do` (a `resolved` one still fails).
- A recipe with `requires: [inbox-empty]` (shipped: `backlog-review`) is refused with exit `1` while an
  inbox entry is open or a finding waits in `incoming/`; nothing is written or committed, also with
  `--at-phase`, and no flag overrides it. The message gives both counts and names
  `ccpr runs start inbox-triage` as the way out; see [backlog-review](recipes/backlog-review.md#the-inbox-must-be-empty).
  The start is refused as well while a file in `incoming/` is stuck (see [`ccpr inbox`](#ccpr-inbox)); its message
  names the file with its reason, says to repair or remove it by hand, and does not name `inbox-triage`.
  When files wait as well, the waiting part comes first and the stuck part follows after `; `.
  The same refusal applies while an inbox directory cannot be read; its message names the path, says to
  repair it and start again, and does not name `inbox-triage`.
  It applies as well while a file in `inbox/entries/` is invalid: the message then reads
  `` ... but found an invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, repair or delete it, then start again ``
  and does not name `inbox-triage` either. When an inbox directory cannot be read too, the `cannot read` message comes first.
- After the commit the item is set `in-progress` and assigned to your tracker
  login. A tracker failure then is reported with the fix; the run stays open.
- To run again on a closed item, reopen it first with
  `ccpr item set <id> --state open`; see [ending a run](ending-a-run.md).

### `ccpr runs select`

```
ccpr runs select [--project <dir>] [--json] <run-id>
```

Binds this session to an open run. Needs `CCPR_SESSION_ID` (else exit `2`); an
unknown or closed run is an error. Writes only the local binding, no commit.

### `ccpr runs take-over`

```
ccpr runs take-over [--project <dir>] [--json] <run-id>
```

Continues an open run that builds in a worktree in this clone, typically one handed over from another clone (see
[handover](handover.md)). `<run-id>` is required, never auto-selected. In this order:

1. The worktree `.ccpr-worktrees/<run-id>`: on the local branch `run/<run-id>` if it exists; else, when exactly one
   remote-tracking branch `<remote>/run/<run-id>` exists, on a new local branch that tracks it; a worktree that is
   registered on `run/<run-id>` already is used as it is.
2. `commands.setup` runs in a new worktree and in a reused one (with the warning of `runs start` when there is no setup
   command). A failing setup or an interrupt removes the worktree and only a branch this command created; a local
   `run/<run-id>` that existed before stays, and a reused worktree is never removed.
3. The session is bound when `CCPR_SESSION_ID` is set, like `runs select`; without it nothing is bound and the
   command still works.
4. For a run with a work item, the item is set `in-progress` and assigned to your tracker login. A tracker failure then
   leaves the worktree and names `ccpr item set <id> --state in-progress`, which repairs both. With the files provider
   there is no login: the output says `none set`.

It writes no run state, makes no commit, and never fetches or pushes. It refuses, with nothing changed: an unknown or
closed run, a run without `worktree: true`, a run whose sprint lives in a sprint worktree, a run the installed ccpr
cannot continue, `.ccpr-worktrees/` not ignored by git, a worktree in the old location, a path that exists but is not a
worktree or is one on another branch, `run/<run-id>` checked out in another worktree, no local and no remote-tracking
branch (names `git fetch`), a local branch that differs from its remote-tracking branch (behind, ahead or diverged:
the message names the git command for that case), a branch on several remotes (names them) and, like every writing
command, a main checkout with a `run/*`, `sprint/*` or `item/*` branch checked out or git in the middle of an
operation.

Text output: `took over <run summary>`, `worktree: <path>`, `branch: <name> (<where from>)` and `assignee: <login>`.
`--json` has the run's view plus `branch`, `source` (`existing-worktree`, `local-branch` or `remote-branch`), `remote`
(the remote of the remote-tracking branch, else `null`), `session` (the bound session id or `null`), `assignee` (the
login or `null`) and `warning` (only when there is one, for example no setup command).

### `ccpr runs bind`

```
ccpr runs bind [--run <run-id>] <item-id>
```

Gives a run of a `work_item.mode: later` recipe its work item (typically the
epic) once it exists. One time only; validated like `runs start`. Commits
`chore(ccpr): <run> bind`, then sets the item `in-progress` and assigns it to
your tracker login; repeating with the same item completes a failed mirror.

### Updating ccpr

There is no `ccpr update`: ccpr is a package, so you update it with the
installer. If you installed from the `stable` branch (the README install),
`uv tool upgrade ccpr` fetches the branch again and installs the latest
release:

```sh
uv tool upgrade ccpr
ccpr --version
```

If you installed a concrete tag (`@<tag>`), `uv tool upgrade` does not move
it. Run the install command again with the new tag; it replaces the installed
version:

```sh
uv tool install "git+https://github.com/kalza-de/ccpr@<new-tag>"
ccpr --version
```

Then, in each project:

1. `ccpr init`: re-copies the agents and merges any new hook registrations and
   permission rules.
2. `ccpr config pin-version` (human only, a permission prompt in a session):
   records the installed version as `ccpr_version` in `ccpr.config.yml`.
   Commit the change.

Open runs keep the version they started under. A ccpr newer than the project's
`ccpr_version` only warns (session start, `runs start`). A ccpr older than the
project's `ccpr_version` is refused with exit `4` at `runs start`, and a
ccpr older than the version an open run started under is refused with exit `4`
by every command that acts on that run. Upgrade ccpr (or install the newer tag
again, if you installed a concrete tag), or end the run with [`runs abandon`](#ccpr-runs-abandon). A change to a project recipe
under `.ccpr-custom/` is not a version change (`recipe_version` is recorded,
never compared).

### `ccpr runs land`

```
ccpr runs land [--project <dir>] [--run <run-id>] [--json]
```

Prepares the landing of a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)): it brings the
integration branch, the branch checked out in the main checkout, into the run branch `run/<run id>` inside the
worktree. It writes only into the worktree and the git directory. Like every writing command it is refused while
git is busy in the main checkout.

- When the integration branch has a change outside `.ccpr-state/` that the run branch lacks, it runs `git merge
  --no-ff` of the integration branch in the worktree, with the message `Merge branch '<integration branch>' into
  run/<run id>`. Otherwise it merges nothing, because the engine's own state commits on the integration branch need
  no merge.
- It refuses with exit `1` and changes nothing: a closed run, a review range that cannot be
  determined (the message is the `review_range_error` of [`ccpr status`](#ccpr-status), with its way out), a worktree
  directory that is missing, a worktree that does not have `run/<run id>` checked out (the message names `git
  switch`), a merge already in progress in the worktree, uncommitted changes in the worktree (the agents' memory under
  `.claude/agent-memory/` does not count) and protected paths in the branch diff. Each message names the way out.
- For a run whose sprint lives in its worktree the same happens with `sprint/<name>` in the sprint worktree:
  it brings the base branch into the sprint branch, with the message `Merge branch '<base>' into sprint/<name>`, and
  the output names that worktree. `close-stories` runs it for the sprint.
- A run without a worktree, such as one started before its recipe set `worktree: true`, has nothing to land: the
  command exits `0`, changes nothing and prints `nothing to land: run <run id> has no worktree`; `--json` prints
  `merged` false, with `worktree`, `branch` and `integration_branch` set to `null`.
- The branch diff may change nothing under `.ccpr-state/`, under `.claude/` apart from `.claude/agent-memory/` and
  `.claude/rules/` (the constitution `.claude/rules/constitution.md` stays protected), under
  `.ccpr-custom/` and not `ccpr.config.yml`, neither in a commit (a subject `chore(ccpr): ...` is no excuse, because the
  engine never commits on a run branch; a rename lists both its old and its new path) nor in the resolution of a merge;
  the message lists each `<short sha> <path>`. The check runs again after the merge, and a resolution that touches a
  protected path is refused with the merge commit left on the branch; the message names the `git reset --keep` that
  undoes it when the merge commit is the tip of the run branch.
- The deny rules that `ccpr init` writes name the paths of the main checkout, so they do not apply to the copies of
  `ccpr.config.yml`, `.ccpr-state/runs/`, `.claude/settings.json` and `.claude/settings.local.json` in a run's
  worktree; a change to the tracked ones there is refused at landing, by `ccpr runs land` and by the `landed`
  criterion. `.claude/settings.local.json` is not tracked (`ccpr init` git-ignores it), so it is not part of that check.
- A conflict leaves the merge open in the worktree and exits `1`. The message names the conflicting files and the way
  out: resolve them there, `git -C <worktree> add <files>`, `git -C <worktree> commit --no-edit`, then run the command
  again, or give up with `git -C <worktree> merge --abort`. With `--json` the result is still printed, with `conflicts`
  filled and `merged` false.
- The plain output is the line `worktree: <path>`, then `merged <integration branch> into <run branch>: <commit>` or
  `nothing to merge: <integration branch> has no change that <run branch> lacks`. `--json` prints `run`, `worktree`,
  `branch`, `integration_branch`, `merged`, `merge_commit` (`null` when nothing was merged), `conflicts` and `protected`
  (always empty in a result, because a protected path is refused). A refusal prints nothing on stdout.

### `ccpr runs measure`

```
ccpr runs measure [--project <dir>] [--json] <run-id>
```

Reports what a closed or abandoned run used, per phase, per agent and in total: input, output, cache-read and
cache-creation tokens, tool calls, wall time and active time. `<run-id>` is required (`--run` is ignored); an open
run is refused (exit `1`), because its end is not known. A run whose file [`ccpr cleanup`](#ccpr-cleanup) removed is measured
from the git history alone; a run with no start commit in the history (a shallow clone, say) gets
`no start commit of run <id> found in the git history`. Read-only: it reads the run file, the git history and the Claude
Code transcripts, writes nothing and commits nothing. It prints numbers, session ids, phase and agent names and file
paths, never transcript text. `--json` has the same numbers: `run`, `complete`, `window`, `sessions`, `phases`,
`agents`, `total`, `warnings` and `not_measured`; times are in seconds.

**Which transcripts.** The sessions of a run are the ones that acted on it and were noted for it: the session of `runs start`,
`runs select` and `runs take-over`, every item and closing session of `sprint run`, and the session of a command that
changes the run or acts on its behalf (`step done`, `outcome`, `gate`, `gate-manual`, `decide`, `runs bind`,
`runs land`, `sprint start`, `sprint worktree`), also when the run was chosen with `--run`. A session that only looked
at the run (`ccpr status`, `ccpr next`, or the binding `status` makes when one run is open) is not noted, and its
work is not counted. The note is a local file per run and session under `<git common dir>/ccpr/run-sessions/`, kept
after the run closes ([storage](storage.md#c-local-only)); it needs `CCPR_SESSION_ID` and is best effort, so a session
that could not be noted is missed. A run started before ccpr wrote these notes has none; its sessions are found
through the `ccpr` calls that name it in the project's transcripts (also behind `NAME=value` words or
`caffeinate` with its flags, but no other wrapper; `step`, `outcome`, `gate`, `gate-manual`, `decide`,
`sprint`, `runs select|take-over|abandon|land|bind` with the run id, a `runs start` whose result names it, or one of
these calls without a run whose `--json` result has the run id as its top-level `run` field). The
transcripts are read from `projects/` in `$CLAUDE_CONFIG_DIR` when that is set and not empty, else in Claude Code's
default directory in your home directory (the rule `sprint run` uses for Claude Code's `.claude.json`); that Claude
Code puts its transcripts there is assumed from the variable's name and was not verified. A session's subagents are read
too. No transcript at all is an error (exit `1`), never zeros; a recorded session whose transcript is missing is
named in a warning (`complete: false`) and the numbers cover the rest. A phase of the run that has a time window but
no transcript entry (no assistant message in it) is named in a warning too: its numbers are missing, not zero.

**What is counted.** Tokens and tool calls once per assistant message (`message.id`) and per `tool_use` id, over all
files, since one message is often written as several transcript lines that repeat its usage. A message belongs to
the phase that contains its own time; the phases come from the `gate-pass` commits of the run (a phase entered twice
is one row). Entries before the run's `start` commit or after its `close` or `abandon` commit are cut. The transcript
format is Claude Code's own and undocumented: an assistant entry that lacks a field the command counts, or a line that
is not a JSON object, fails the command (exit `1`) with the file, the line and the Claude Code version, and no
content. Only a last line that has no line ending and does not parse is passed over, because it is still being
written. Other entry types are ignored.

**Wall time and active time.** Wall time is the run's window, and per phase the phase's part of it. Active time
puts the user and assistant entries of all main sessions and subagents on one timeline and counts the gap between two
neighbours unless the later one is human input: a user entry with `origin.kind` `human`, a `!` or `/` command typed
in the session, or the answer to an `AskUserQuestion`. A task notification, an agent message, another tool result,
a headless session's prompt and everything in a subagent file end an active gap. A user entry without an `origin`
that Claude Code flags `isMeta` or `isCompactSummary` (a command caveat, a reminder, a compact summary) is skipped:
it is written just before the human's own entry, which then decides whether the gap was waiting. There is no threshold: a long
background task counts. A gap that reaches across the window start or end or a phase boundary is cut there, so the
phases add up to the total and active time never exceeds wall time. Time before the first and after the last entry of
the run is not counted. An agent has no wall time: its active time is the span from its first to its last entry in
the window, minus the time the run waited for a human, summed over its starts, so the time between two starts is not
counted; the main session's span includes waiting for its subagents, and the agents' times overlap.

**Not measured.** Every output ends with this list: start-up context and anything outside the window; tool run
time and waiting for a human as such; a permission prompt, which looks like a running tool and counts as active; a
machine asleep during a task (active); a background task that runs while the next event is human input (counted
as waiting); another run in the same session at the same time (counted in both); transcripts on other machines (a
run handed over between machines is measured in part on each); sessions that continued an older run without naming it
and without `--json`, and the item sessions of an older sprint run; billing (the token counts are Claude Code's own). Human input is
recognised by the `origin` Claude Code writes; a version without it shows the waiting as active time.

### `ccpr runs abandon`

```
ccpr runs abandon [--project <dir>] --reason <text> <run-id>
```

**Human only.** Ends a run without completing it. `<run-id>` is required, never
auto-selected (`--run` is ignored); `--reason` is required, not empty, and goes
into the commit.

An open run that loads is closed like an abort
(`chore(ccpr): <run> abandon`, `result: abandoned`), its work item goes back to
`open` under the abort rules, and session bindings are removed. A run whose sprint is in its worktree is closed on
the base branch, and the sprint worktree is removed without force: one with uncommitted work stays and is
named, and `sprint/<name>` is kept. `--json` prints `run` and `closed` (for a deleted run file: `run`,
`closed`, `work_item`). A run file that
does not load is deleted instead (a commit if tracked, plain
removal if not) and the tracker is not touched. An already closed run is
refused. In the first case, a run with a work item needs a configured,
reachable tracker. What each outcome
leaves behind: [ending a run](ending-a-run.md).

A run that builds in a worktree has its worktree removed after the close, with `git worktree remove` and no
`--force`: a worktree with uncommitted or untracked files stays, and the output names it with the command that removes
it by hand. The branch `run/<run id>` always stays, so built work is not lost, and the output names it with the command
`git branch -D run/<run id>` that deletes it, and, when the branch has an upstream, the command that deletes the remote
branch (`delete_remote_branch`, as for [a closed run](#closing-a-run-in-a-worktree)). Nothing is merged. `--json` has `worktree_close` with the fields
described under [closing a run in a worktree](#closing-a-run-in-a-worktree), plus `branch_kept` (`true`) and
`delete_branch` (the command). A run without a worktree prints as before.

### `ccpr step done`

```
ccpr step done [--run <run-id>] [--json] <step-id>
```

Marks a step of the current phase done (a step reused from another phase is
`<phase-id>/<step-id>`). First commits the step's declared `outputs:`
(placeholders expanded) as `docs(ccpr): <run> <step> outputs` (no commit if
unchanged), then records `step-done`. Refused when the phase's gate already
passed, the step is not in the phase or is already done, or a declared output is
missing (the file is named), a directory, behind a symlink or ignored by git.

### `ccpr outcome`

```
ccpr outcome [--run <run-id>] [--json] <name>
```

Records the phase's declared outcome. All steps must be done and the name must
be declared by the phase. Calling again before the gate passes overwrites it. An
outcome that ends the run (`end:...`, `handoff:...`) takes effect only when the
gate passes.

### `ccpr gate`

```
ccpr gate [--run <run-id>] [--json]
          [--judge <criterion-id>=pass|fail[:note]] [--non-interactive]
          [--list] [--full]
```

Evaluates the due gate: the phase's exit criteria or, after the last phase, the
definition of done. Machine-checkable criteria (artifacts, `command`,
`workitems`, `inbox`, `sprint-branch`, `unchanged`, `read-only`, `landed`) run once, except the implicit `landed` of a definition of done: it is checked before the
`command` criteria and again after them. A `command` criterion of the definition of done can be skipped when `skip_unchanged_commands` is set (see below). `review` and `manual` criteria are `pending`, each with its judge.

| Flag | Meaning |
| --- | --- |
| `--judge <id>=pass\|fail[:note]` | Judge a pending criterion other than a `manual` one (that is `ccpr gate-manual`). Repeatable. |
| `--non-interactive` | Never prompt, even on a terminal. |
| `--list` | Print one line `<id> <type>` for each criterion of the due gate (with `--json`, a list of `{id, type}`) and run nothing. With `--judge` it is a usage error: exit `2`, nothing recorded. |
| `--full` | Run every `command` criterion, even one that `skip_unchanged_commands` would skip (see below). Without that key in `ccpr.config.yml` it changes nothing. |

- On a terminal, pending `manual` criteria are prompted `[y/n]` even without
  `--judge`. If a `review` criterion is still pending afterwards, the answers are
  discarded and nothing is recorded.
- A `command` criterion keeps the whole output of its command in a local-only file (see [storage](storage.md)) and its detail names it: `exit <code>`, then `full output: <path>`, then the last 4000 characters of the output. If the file cannot be written, the status stays as it is and the second line reads `full output not kept: <reason>`.
- **Skipping a command in the definition of done (opt-in).** With `skip_unchanged_commands: [tests]` in
  `ccpr.config.yml` (command names from `commands`), a passed phase gate records for each listed `command`
  criterion the command line and the content tree it ran on (`command_passes` in the run file, in the
  `gate-pass` commit). The `command` criterion of the definition of done then passes without running when the
  worktree's tree still equals the recorded one, ignoring `.ccpr-state/`, the agents' memory and the files other
  runs write themselves (review reports, triage notes, retros, test-environment records); every other tracked
  file counts, `.ccpr-docs/project/` and `.claude/rules/` included, and so does an untracked file unless
  `.gitignore` matches it (generated files, `.env`, build output are not compared). The tree is the run's
  worktree, or the project for a run without a worktree. A failed run of the command drops its record, so the
  next gate runs it. The detail reads `skipped: <name> already passed on
  this tree in phase <phase>, gate attempt <n>, commit <sha>`. It runs as before when the key is absent or empty,
  the command is not listed, nothing was recorded, the command line in `commands` changed, the tree differs or
  cannot be compared, and always in a phase gate; `landed` is checked first either way. Only a passed gate
  records, and the latest pass of a command replaces the earlier one. The environment is not compared: another
  interpreter, an updated tool outside the lock file or a flaky test is not seen a second time. `--full` (also
  on `ccpr gate-manual`) runs the command anyway. A `ccpr` older than the release that added the key refuses a
  config that sets it.
- The `inbox` criterion fails while an entry is open, a finding waits in `incoming/`, or an inbox
  directory cannot be read (a symlink, a file instead of a directory, no permission). In the last case
  the detail starts with `cannot read <paths> -- repair it`, and it counts as a failed attempt like an open
  entry. A directory that does not exist counts as empty.
- The `inbox` criterion also fails while a file in `incoming/` is stuck (see [`ccpr inbox`](#ccpr-inbox)): the detail
  names it and says to repair or remove it by hand.
- The `inbox` criterion also fails while a file in `entries/` is invalid. The detail then contains
  `` invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, then repair or delete it ``
  after any `cannot read` part and before the open and waiting counts, and it counts as a failed attempt like an open entry.
- No `--judge` and something pending: prints the report, exit `0`, writes nothing.
- With `--judge`, every pending criterion must be judged in this one call and
  every judged id must be pending; otherwise nothing is recorded and exit is `2`.
  A judgement never overrides a machine result.
- When nothing is pending the verdict is recorded and printed. A pass advances
  to the next phase (after the last phase the definition of done becomes due). A
  passed definition of done, or a passed phase whose outcome is `end:...` or
  `handoff:...`, closes the run. A passed `repeat: per-sprint` phase opens a
  repeat decision. A failure is counted; the third in a row opens a decision
  (`retry`, `pass-with-conditions`, `abort`).
- An unreachable tracker for a `workitems` criterion records nothing and is not a
  failed attempt. A run with an open decision refuses `gate` until `decide`.
- `workitems: milestone-released` passes when the run's milestone is marked
  released (see `ccpr milestone release`). It fails with `not released yet`, or,
  like `milestone-done`, with `no milestone` when the run has none and with
  `not found` when the tracker no longer knows the milestone.
- A passing verdict first commits the phase's existing declared documents that
  changed (manifest and step `outputs:`) as `docs(ccpr): <run> <phase> outputs`.
  A missing one is skipped; a directory, symlink or ignored path refuses the
  pass. With `fresh_head` set this commit counts as a change after the review.
  The state commit is `gate-pass`, `gate-fail` or `close` and records the last
  verdict.

Exit: `0` passed or open report, `1` failed verdict, `2` judge errors, `4` the installed ccpr cannot continue the run.
`--judge` for an id the gate does not have is a judge error that names the gate's ids; it is refused before any criterion runs.
`--judge` on a `manual` criterion is a judge error that names `ccpr gate-manual`; it is refused before any criterion runs.

#### `ccpr gate-manual`

The same command and flags as `ccpr gate` (`--full` included), except that `--judge` also takes
`manual` criteria: all pending criteria of the gate, manual and others, in one
call. It stores no verdict beforehand and adds no run state. It has its own
`ask` rule, so Claude Code puts the question to the human.

#### Gate criteria of a run in a worktree

In a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)), each gate criterion looks at the
tree its subject lives in:

- `read-only` and `unchanged` (the declared ones, the default `unchanged` check and the ones of the definition
  of done) compare the main checkout and the worktree, each against its own base, and give one result.
- When either tree changed, the result is `fail` and its detail names the changed paths with the tree they are
  in, `main checkout` or `worktree`.
- If either comparison cannot be made, or the run has no base recorded for its worktree (it was started
  before the run recorded one), the result is an `error`, never a `pass`, and the detail names the tree.
- `command` criteria (tests and lint, in the phase exits and in the definition of done) run in the worktree;
  the command line is still read from `ccpr.config.yml` in the main checkout. `tests`, `lint` and `commands.setup` must
  leave only git-ignored output in the worktree, or the definition of done fails `landed`.
- `artifact` paths are looked up in the main checkout.
- `landed` passes when the worktree has `run/<run id>` checked out and no uncommitted changes (the agents' memory under
  `.claude/agent-memory/` does not count), the integration branch has no change outside `.ccpr-state/` that the run
  branch lacks, no merge is in progress in the worktree and the branch diff holds no protected path, the checks of
  [`ccpr runs land`](#ccpr-runs-land). A commit on the integration branch that changes only `.ccpr-state/`, a review
  report `.ccpr-docs/reviews/<run>-review.md`, a triage note `.ccpr-docs/bugfix/<run>-triage.md`, a retro `.ccpr-docs/retros/<run>-<phase>-<n>.md`,
  a test environment record `.ccpr-docs/test-env/<run>-test-env.md` or the agents' memory does not count as a change the run branch lacks; any other path in it does.
  Otherwise it fails with the cause and the way out; for a moved integration
  branch the detail says to run `ccpr runs land`, then the gate again. If git cannot tell, the result is an `error`.
  It passes for a run without a worktree, with the detail `run <run id> has no worktree, so there is nothing to land`.
  The shipped `landing` phase lists it as an exit criterion, and the definition
  of done of every run in a worktree gets it implicitly, with the id `landed` before its declared criteria.
  When `landed` does not pass, the `command` criteria of the definition of done are not run: each is recorded as
  `fail`, with a detail that starts `not run` and sends to the `landed` result for the way out.
  When it passed, it is checked once more after the command criteria, and that result is the one recorded.
  The definition of done of a run without a worktree is unchanged.
- In the worktree the default `unchanged` check of a phase does not count a protected path as changed when the run
  branch has all the integration branch's changes outside `.ccpr-state/` and the path has the content of the
  integration branch, which is what the landing merge brings in. A path that differs from its base and from the
  integration branch fails, and the main checkout is checked as before.
- `fresh_head` compares the report's `reviewed_head` with the tip of `run/<run id>`, not with the `HEAD` of the main
  checkout; a run branch that does not exist fails the criterion, naming the branch.
- A run without a worktree is judged as before.
- The run records the content tree of its worktree as it records the main checkout's: when the run starts
  (after the setup) and when each phase or iteration begins. They are kept reachable under
  `refs/ccpr/baselines/<run>/` like the other trees, and the run file holds them as
  `worktree_iteration_content_base` and `worktree_run_content_base`, left out for any other run.
- Neither base is shown in the `--json` output of `ccpr runs`, `ccpr runs start`, `ccpr runs bind` and
  `ccpr sprint start`, nor by `ccpr status`.

#### Closing a run in a worktree

A passed definition of done, and `ccpr decide <id> pass-with-conditions` on it, close a run in a worktree in this
order:

1. `git merge --no-ff` of `run/<run id>` into the integration branch in the main checkout, with the message `Merge
   branch 'run/<run id>' into <integration branch>` and the body lines `run: <run id>` and, for a run with a work
   item, `work-item: <id>`. A branch that is already in the integration branch is not merged. If the merge fails it is
   aborted, the run stays open with no close commit, nothing is recorded and the command exits `1` naming the cause and
   the way out: fix it and run `ccpr gate` again, after `ccpr runs land` if the merge conflicted.
2. The close commit.
3. `git worktree remove` of the worktree, without `--force`.
4. `git branch -d run/<run id>`, which deletes only a merged branch.

A worktree with uncommitted or untracked files (ignored files do not count) stays, and so does a branch that `-d`
refuses. The output names each with the command that removes it by hand. A failure after step 1 never undoes the merge.
A close commit that fails after the merge leaves the run open with the merge in place; the message says so, and the
next `ccpr gate` closes the run without merging again. A failing tracker update after the close does not keep step 3
and 4 from running; its error then also says what was done to the branch and the worktree.

The plain output of `ccpr gate` and `ccpr decide` has one line per fact: `merged run/<run id> into <integration
branch> (<commit>)` or `nothing to merge: ...`, `removed worktree <path>`, `deleted branch run/<run id>` and
`left <what> -- remove it by hand: <how>`. `--json` has `worktree_close` with `branch`, `worktree`,
`integration_branch`, `merge_commit` (`null` when nothing was merged), `worktree_removed`, `branch_deleted` and `left`
(each with `what` and `how`), and `delete_remote_branch` when the run branch has an upstream (see below). The key
`worktree_close` is left out for a run without a worktree.

When `run/<run id>` has an upstream when the run closes (a handover or a push with `-u` sets one), the plain output
ends with ``kept the remote branch of run/<run id> -- delete it with `git push <remote> --delete <branch>` `` with the
real remote and branch name, and `worktree_close` has `delete_remote_branch` with the command. The upstream is read
before the local branch is deleted; ccpr never deletes the remote branch itself. Nothing is added without an upstream
or when the remote-tracking branch is gone.

`ccpr decide <id> abort` and a passed phase gate with an ending outcome (`end:`, `handoff:`) close a run in a
worktree like [`ccpr runs abandon`](#ccpr-runs-abandon): nothing is merged, the worktree is removed without
`--force`, so one with uncommitted work stays and is named, and the branch `run/<run id>` stays. The plain output of
`ccpr decide` and `ccpr gate` then ends with `removed worktree <path>` or `left <what> -- remove it by hand: <how>`,
and `kept branch run/<run id> -- delete it with <command>`; `--json` has the same `worktree_close` with `branch_kept`
(`true`) and `delete_branch`. A run without a worktree prints as before. If the tracker update fails after such a
close, the worktree is still cleaned up and the error says what was done to the worktree and the branch.

#### The default `unchanged` check and `may_change`

A phase with a non-empty effective team gets an `unchanged` criterion
implicitly over `.ccpr-custom/`, `ccpr.config.yml` and `.claude/rules/constitution.md`
(a `read_only` phase is the same check over the whole project). A phase that
legitimately writes one of them lists it under `may_change:` in its
`manifest.md`:

```yaml
may_change:
  - .claude/rules/constitution.md
```

- Entries are project-relative git pathspecs, excluded from the default
  `unchanged` check only; they do not widen any other criterion.
- Validation (`ccpr check`): every entry must be non-empty, must not be
  absolute, must not contain a `..` component and must not start with `:`
  (pathspec magic).
- `may_change` on a `read_only` phase is a validation error: that phase leaves
  the whole project alone.
- Entries are git pathspecs, and `*` matches `/` there: an entry such as
  `*.md` or `.` switches off large parts of the default check (`.` all of it).
  Name the narrowest path or glob the phase really writes.
- A phase that declares `team: []` (the `retro` phase) has no default check of
  its own; its `may_change` only takes effect through the phases that reference
  its steps and have a team.
- It belongs to the phase manifest, not the recipe: a recipe cannot grant the
  exception to a phase it uses.
- A protected path that a phase changed within its `may_change` is accepted once
  that run's gate for the phase has passed: the run records the content in its own
  run file, a blob id per path and `deleted` for a removed file. The `unchanged`
  check of every other run, open or closed, does not count that path as changed
  while its current content is one of the recorded ones; a later edit with other
  content, a hand edit and a run file that does not load still fail. Until that
  gate has passed, the `unchanged` checks of other runs keep failing on the path.
  The `read-only` check does not use the record.
- The check compares the working tree with a content tree recorded when the
  phase began (when the run started, for the definition of done), not with a
  commit: an edit that was already uncommitted at that moment does not count,
  committing it later does not either, but a further edit after it does. A run
  file written before this was recorded falls back to the commit it records.
  The recorded trees are kept reachable by refs under `refs/ccpr/baselines/<run>/`
  inside the git dir (so `git gc --prune` cannot remove them) until the run ends.
- Files ignored by git are invisible to the check, so a project that
  git-ignores e.g. `.ccpr-custom/` gets no protection for it.
- If git cannot do the comparison (for example an unknown base commit), the
  criterion is an `error`, never a `pass`.

### `ccpr decide`

```
ccpr decide [--run <run-id>] [--json] [--item <id>] <decision-id> <option>
```

Resolves an open decision (ids look like `decision-1`).

| Decision | Options |
| --- | --- |
| Repeat (after a `repeat: per-sprint` gate passed) | `next-iteration`, `phase-complete`, and `discard-sprint` while the run has a sprint |
| Phase or definition-of-done gate (after three failures) | `retry`, `pass-with-conditions`, `abort` |

| Flag | Meaning |
| --- | --- |
| `--item <id>` | `pass-with-conditions` only. Links an existing item in state `open`, `ready`, `in-progress` or `resolved`; it is not changed. Repeatable. |

- A repeat decision of a sprint in its worktree (`sprint_worktree`, see
  [`sprint start`](#ccpr-sprint-start)) is taken in the main checkout, which stays on the base branch
  (`sprint_base`). `next-iteration` and `phase-complete` merge `sprint/<name>` into the base branch
  with `git merge --no-ff` from the main checkout, without switching it, record the decision there, then remove the
  sprint worktree without `--force` and delete the merged branch with `git branch -d`; a failure after the merge
  never undoes it. Before it writes anything it exits `1` and changes nothing when the main checkout is not on
  the base branch, is dirty or in the middle of a git operation, or when the sprint worktree is missing, has another
  branch checked out, has a merge in progress or has uncommitted changes; each message ends with
  `deciding merges sprint/<name> into '<base>'`. A merge that conflicts is aborted, nothing is recorded, and the
  error names `ccpr runs land` and deciding again. If recording the decision fails after the merge, it exits
  `1` with `decision <id> could not be recorded: ... the merge stays; fix the cause, then decide again`, and
  deciding again goes on from the merge. A worktree or branch that could not be removed is named in the
  output and under `worktree_close` (`--json`). For a run that recorded a sprint without a worktree, `next-iteration`
  and `phase-complete` only record the decision: nothing is merged and no branch is changed. `discard-sprint` of such
  a sprint starts the same iteration again and changes no branch; the sprint branch is left as it is.
- `discard-sprint` (only offered while the run has a sprint) of a sprint in its worktree merges nothing: it
  records the decision on the base branch, starts the iteration again, removes the sprint worktree without force
  (one with uncommitted work stays and is named, under `worktree_close`) and keeps `sprint/<name>`. The output
  (and `--json`, under `discarded`) lists the sprint's items already `done` in the tracker: with the
  `youtrack` provider they stay `done` there and you clean them up; with the `files` provider they are
  committed on the base branch and keep their state, so you reopen what should be built again. Details: [ending a run](ending-a-run.md).
- `retry` clears the decision and resets the attempt counter. `abort` closes the
  run (`result: aborted`) and sets the work item back to `open` under the same
  rules as `runs abandon`. Details:
  [ending a run](ending-a-run.md).
- `pass-with-conditions` needs at least one `--item`, records the ids as
  deferred items, then behaves like a pass. The gate creates no items: create
  the follow-up first (`ccpr item add`), then link it with `--item`. It is
  refused for a phase whose recorded outcome ends the run (use `abort` or
  `retry`) and for unusable phase outputs. All validation happens before
  anything is written. At the definition-of-done gate it closes the run and
  marks the run's epic `done`, so create the follow-up without `--parent` on
  that epic (not checked by ccpr).
- `--item` with any other option exits `2`, and so do the removed `--defer` and
  `--milestone`.
- Commit subjects: `decision` (repeat), `gate-decision` (`retry`,
  `pass-with-conditions`), `close` (`abort`).

How a run ends and what `abort` leaves behind: [ending a run](ending-a-run.md).

## Cleanup

### `ccpr cleanup`

```
ccpr cleanup [--remove] [--project <dir>] [--json]
```

Lists the files of closed runs and closed inbox entries that can go. With
`--remove` it deletes them in one commit of its own. Git keeps every file:
`git revert` of the commit brings them back. Without `--remove` nothing is
written. `--run` is accepted and ignored.

- **Removed** (only when committed and unchanged since `HEAD`): the run file of a
  closed or abandoned run, its report files (the directories `reviews`, `retros`,
  `bugfix`, `releases`, `publications` and `test-env` under `.ccpr-docs/`, files
  named `<run id>-...`), and the inbox entries that are `converted` or `rejected`.
- **Stays**: everything of an open run, open inbox entries, release notes
  (`*-release-notes.md`), project documents, work items, milestones, sprints,
  configuration and every other file. A file that is not committed, differs from
  `HEAD`, is hidden from `git status` (`assume-unchanged`, `skip-worktree`, a
  sparse checkout; the output names the flag and how to clear it, and groups the
  files a sparse checkout hides per directory, while `--json` lists every path),
  is a symlink or a submodule, a run file that does not load, a report
  that no run file matches, and any other file in these directories is named with
  its reason. The files in `.ccpr-state/inbox/rejected/` stay too: they are
  findings ccpr could not accept, so nobody decided them; the output gives their
  number. What stays is listed in [storage](storage.md#what-stays-current-what-is-a-log-what-can-go).
- **Output**: `would remove N run files, N report files, N inbox entries`, or
  after `--remove` `removed ... in commit <sha>`, or `nothing to remove`; then
  the files that stay for a reason, a count of the expected stays, the number of
  files in `inbox/rejected/`, and the open runs with one notice (a run in a
  worktree may need `ccpr runs land`, and a review of a run without a worktree
  may have to be repeated). After a removal the last lines give
  `git revert <sha>` and the command that reads a removed file
  ([storage](storage.md#what-stays-current-what-is-a-log-what-can-go)).
- **`--json`** keys: `removed`, `commit`, `counts` (`runs`, `reports`, `entries`),
  `files`, `kept` (a list of `path`, `reason` and `expected`), `open_runs` and
  `rejected_files`.
- **Writes**: one commit, `chore(ccpr): cleanup closed runs and inbox entries`,
  whose body has the counts and the removed run ids. It commits only the listed
  paths; anything else you staged stays staged. If the commit fails (a hook, for
  example), every file is put back, the command exits `1` and says `nothing was
  removed`; if the files cannot be put back either, it exits `1` and says they are
  deleted on disk but not committed, with the command that restores them or
  `ccpr cleanup --remove` again, which finishes the removal. If it is killed after the deletion and before the commit, the next call
  finishes it.
- **Exit codes**: `0` for a list, a removal and `nothing to remove`; `1` for an
  error; `2` for a usage error. It is refused with exit `1` like every writing
  command while git is busy, also without `--remove`
  ([writes and the git guard](#writes-commits-and-the-git-guard)).
- **Who may run it**: agents too. There is no permission prompt: the release
  recipe's last step runs `ccpr cleanup --remove` without asking and tells you
  what it removed ([release](recipes/release.md#close)). In a project without that
  recipe, run it by hand.

## Sprints

### `ccpr sprint start`

```
ccpr sprint start [--run <run-id>] [--json]
```

In a `repeat: per-sprint` phase: creates the next sprint, `<KEY> Sprint <N>` (`N`
one above the highest existing number for that key) and records it for the
current iteration. The key is `project.key` from the config, else the project
folder name (`files`) or the tracker project's short name (`youtrack`).
Changing the key restarts the numbering under the new prefix.
Idempotent within an iteration, also after its gate passed (a recorded sprint is
handed back and no branch is touched). Refused when none is
recorded and the gate has passed or a decision is open, and in a phase that does
not repeat per sprint. A new iteration or phase resets it.

It also creates the sprint worktree `.ccpr-worktrees/<run id>` (inside the project) on a new branch `sprint/<sprint name>`
(whitespace in the name becomes `-`: `sprint/APP-Sprint-3`), started from the branch that is checked out in the
main checkout, runs `commands.setup` in it, and records `sprint_worktree` and that branch as `sprint_base` in
the run file; the main checkout stays on the base branch, where the run-file commit lands. `--json` and the
plain output name the worktree (`sprint_worktree`). Without `commands.setup` it prints, on stderr, the same
warning as `runs start` for the sprint worktree, and `--json` has it in `warning` instead. Checked before
anything is created: the main checkout
must be on a branch (not a detached HEAD), clean (changes under
`.claude/agent-memory/` do not count), without a git operation in progress, and
not on an `item/*` or `sprint/*` branch, and the run must not build in a worktree of its own. If the sprint
exists by then but its worktree cannot be made (invalid name, branch already exists, something at the path, a
failing setup), nothing is recorded and the error names the sprint to remove from the sprint list; if only
recording fails, the worktree and branch are removed again. With `files` it commits twice (`sprints.yml`, then
the run file, both on the base branch); with `youtrack` the sprint is created in the tracker and only the run
file is committed.

### `ccpr sprint list`

```
ccpr sprint list [--json]
```

Lists the project's sprints. Needs a config (else exit `2`).

### `ccpr sprint next-item`

```
ccpr sprint next-item [--run <run-id>] [--json]
```

Names the next item of the run's current sprint that may be built. Needs a
config (else exit `2`) and a sprint recorded for the current iteration. An item
is pickable when it is in the sprint, `ready`, and every `depends_on` item is
`done`. Order: priority (`critical` first), then id. Exit `0` with the item, or
exit `3` when nothing is pickable. In both cases it then prints one line per
waiting item (open, in-progress, resolved, or blocked by a dependency) with the
reason; further pickable items are not listed. `--json`:
`{"sprint", "item" (id, title, type, priority, or null), "remaining" (id, title,
state, reason)}`. Only entries under `## Open Questions` count as open
questions.

### `ccpr sprint worktree`

```
ccpr sprint worktree <id> [--project <dir>] [--run <run-id>] [--json]
```

Prepares the worktree of item `<id>` for the sprint build and runs the
project's `commands.setup` in it. The integration branch is the sprint branch `sprint/<name>` of the selected run
(`--run`, else auto-selected like every command that acts on a run) while its sprint lives in its worktree;
for a run without a sprint worktree (it has no sprint)
and for a project without an open run it is the branch checked out in the main checkout. The worktree is
`.ccpr-worktrees/<id>` inside the project, on branch `item/<id>`. A sprint branch that does not exist is
refused with exit `1`, nothing changed, and the message names the command that restores it. Refused with exit `1`, nothing changed, on a
detached HEAD or with an `item/*` branch checked out in the main checkout, and
for an id other than letters, digits, `.`, `_` and `-`. Four cases:

1. Neither branch nor worktree: `git worktree add -b item/<id> <worktree> <integration branch>`.
2. The branch exists, the worktree does not: the branch is checked out in a new
   worktree and rebased onto the integration branch as in case 4.
3. Something else is at the path (a worktree on another branch or a detached
   HEAD, a registered worktree whose directory is gone, a file or a directory
   with entries at the path that is no worktree, or the branch checked out in
   another worktree): refused with exit `1`, nothing changed; the message names
   the path and what is there. An empty directory at the path counts as nothing
   being there: the worktree is created in it.
4. Both exist: if `git status --porcelain` in the worktree lists anything (an
   untracked file counts), it is refused with exit `1` and the paths listed;
   otherwise the branch is rebased onto the integration branch. If the rebase
   fails, it is aborted, the branch stays as it was and the command exits `1`
   naming the conflicting files.

**Setup.** `commands.setup` of `ccpr.config.yml` is optional, next to `tests`
and `lint`, for example `sh -c 'uv venv -q --allow-existing .venv && uv pip install -q -e . pytest ruff'`.
After case 1, 2 or 4 succeeded it runs in the worktree, every time, also in an
existing worktree, so a failed or partial setup is repaired by running the
command again. The setup must be safe to run again, because it runs on every
call, an existing `.venv` included. It is parsed with `shlex` and run without a shell, like the
gate's commands, with a 30 minute timeout. Without `commands.setup` nothing
runs and the output says so. A non-zero exit, an unparsable or empty command or
a timeout ends with exit `1`, the command, its exit status and the last 20
lines of its output; the worktree stays. Files the setup creates in the
worktree must be ignored by git, otherwise the next run finds the worktree
dirty and refuses it. The main checkout's `.venv` is not reused: an editable
install in it imports the main checkout's `src/`.

`--json` prints `worktree`, `branch`, `integration_branch`, `created`,
`rebased`, `commits` (the item branch's commits not on the integration branch
after the command, `hash` and `subject`, oldest first) and `setup` (`null`
without `commands.setup`, else `command` and `status` `ok`). Exit `0` only when
the worktree is ready and the setup, if any, succeeded; `1` refused or failed;
`2` usage error. ccpr itself writes only into the project (its worktrees go into `.ccpr-worktrees/`) and the git
directory; what `commands.setup` writes is up to that command.

### `ccpr sprint run`

```
ccpr sprint run [--project <dir>] [--run <run-id>] [--timeout <seconds>]
```

The sprint runner: one fresh headless session per pickable item, one after the
other, then a closing session when nothing is pickable. **Human only, in a
terminal**, never from a Claude Code session. No `--json`. `--timeout`
(default `10800` seconds, must be positive) kills a session that runs longer.

Without `--run`, the runner takes the only open run that has a sprint, however
many other runs are open. A session binding plays no role, and the runner
writes no binding for the session it was started from. With several open runs
that have a sprint it refuses with exit `2`, naming them, and you pass
`--run <id>`. With open runs but none with a sprint it refuses with exit `1`,
naming the open runs and saying to run `ccpr sprint start` first or to pass
`--run <id>`; a run file that does not load is named in the same message. With
no open run it refuses as every run command does: exit `3`, or exit `1` naming
a run file that does not load. `--run` wins: the run it names is taken, and one
without a sprint is refused as before.

It refuses before starting anything unless a `claude` binary is found, a config
exists (else exit `2`), the run is open at a step that declares
`unattended: true` (in the shipped recipes, only the software-project build
step), a sprint is recorded, the tracker can write `open`, `in-progress`,
`resolved` and `done` (for `youtrack`, `state_map` needs an entry for each;
`resolved` must be non-terminal), the main checkout is on a branch, clean
(changes under `.claude/agent-memory/` do not count) with no git operation and no
`item/*` branch, and the installed ccpr can continue the run. The branch it finds
checked out is the branch the runner started on. For a sprint in its worktree that branch must be the run's base
branch (`sprint_base`), else it refuses with `the main checkout is on '<branch>', not on the sprint's base branch
'<base>'`, and a run of that layout that records no `sprint_base` is refused too. A run whose sprint has no sprint worktree (a
leftover: ccpr no longer creates one) is refused before anything starts, with a message that names
`ccpr runs abandon <run> --reason <why>`. The sprint worktree is checked as
well: it must exist, be on its sprint branch `sprint/<name>` (not on another branch, not on a detached HEAD), be
clean (changes under `.claude/agent-memory/` do not count) and have no git operation in progress; each refusal
names the sprint worktree and its path. Both checkouts are checked again before each item and after every session, the closing session included. It also refuses
while a session marker (`session.json` under the runner's local directory)
names a process group that is still alive, naming the pid and the item. If the
marker's session is gone (the earlier runner was killed), it first re-runs the
checks that follow a session over `head_before..HEAD` and removes the marker
when they are clean, else it refuses with the reason and keeps the marker. For a sprint in its worktree the marker also holds `sprint_head_before`, the
sprint worktree's head before the session, and the same checks run on the sprint worktree over
`<sprint_head_before>..HEAD`; a marker of that layout without `sprint_head_before` is refused, naming the marker. The
checkout must be on the marker's `start_branch` (a marker written by an older
version has none, and the current branch is taken instead); on another branch it
refuses with `the main checkout is on '<current>', the runner started on
'<start_branch>'`. A
marker it cannot read or parse is refused too, naming the file.

Each session is a headless `claude -p` run in the project root with
`--permission-mode acceptEdits` (never a bypass mode) and an allow-list built
per session, in which every git rule names an exact directory,
`git -C <path> <subcommand>`, and none has a `*` before the subcommand (Claude
Code's `*` spans several words, so `git -C * status` would also match
`git -C <dir> -c <option> status`). Each rule is allowed bare and with
arguments. An item session gets `ccpr`, `git -C <worktree>` with `status`,
`add`, `commit`, `diff` or `log`, `git -C <sprint worktree>` with `status`, `diff`, `log`, `merge`,
`branch --merged`, `branch --show-current` or `branch -d`, `git -C <project root>` with `status`, `add`,
`commit`, `branch --show-current` or `worktree remove`, `cd` and the project's test command. The
closing session gets `ccpr` and read-only git on the project root: `git -C
<project root>` with `status`, `log` or `diff`, no worktree rule and no
writing git. There is no bare `git ...` rule, because a bare command follows the
session's working directory, which `cd <worktree> && <tests>` moves. A path that
is reached through a symlink (`/tmp` is `/private/tmp` on macOS) gets a rule for
the path as the runner has it and for its realpath. A path that the shell
would quote (one with a space, for example) also gets its rules with the path in
double quotes and in single quotes; a path holding a double quote, `$`, a
backtick or a backslash gets no double-quoted form, and a path holding a single
quote gets no single-quoted form. Apart from those quoted forms, paths are put
into the rules unescaped, so a path with glob characters, a comma or a parenthesis may
leave a rule not matching and the session parked. The prompt names the exact
project root (and, in an item session, the exact worktree) and says every git
command runs as `git -C <that path> ...`.
For a sprint in its worktree the item prompt also names the sprint worktree as the place the item is merged into the
sprint branch, and an item counts as merged when its merge commit is in that sprint branch; a merge in the main
checkout does not count.
A session may also read, and only read, the directories the recipe steps come
from when they lie outside the project (the ccpr data directory,
`recipe_sources` entries) and, for a directory reached through a symlink, the
link path as well as its target.
The session hooks run the `ccpr` that is first on `PATH`; the runner leaves `PATH` unchanged. When that is not the
runner's own install (none on `PATH`, none beside the interpreter, or a different one), it warns before the first
session and goes on; start `ccpr sprint run` from the install that is first on `PATH`.
The runner changes project state in one way only: when
a session ends without a result it parks the item with the same engine call as
`ccpr item ask` (question under `## Open Questions`, item back to `open`). It
also writes a session binding, the run-session record, a log file and the session marker per
session; all other writes come from the sessions it starts. It prints progress lines and a summary of done,
parked and ended items, plus the reason if it stopped early (and the interrupted
item, if any).

Exit: `0` only if the step is done; `1` stopped early or refused up front; `2`
usage error; `3` no open run; `4` the installed ccpr cannot continue the run; `130` interrupted. What the runner
checks after each session, when it stops, and where logs live: [ending a
run](ending-a-run.md) and [storage](storage.md). Per-item flow:
[the software-project recipe](recipes/software-project.md).

Not verified live: how a real headless `claude -p` session behaves (how Claude
Code matches the allow-list rules, whether hooks fire the same way, subagents
under `acceptEdits`, whether `CCPR_SESSION_ID` reaches the session).

## Inbox

Findings that agents make outside their assignment. Project-wide; no run
needed. They wait as files in `.ccpr-state/inbox/incoming/` until ingested.

### `ccpr inbox`

```
ccpr inbox [--all] [--json]
```

Lists findings and prints `inbox: open=N high=N new=N` (plus a line when files
wait or are stuck in `incoming/`). `--all` includes resolved entries that [`ccpr cleanup`](#ccpr-cleanup) has not removed. `--json`: `counts`,
`entries`. Read-only.

An entry with notes is listed with them (see [`ccpr inbox note`](#ccpr-inbox-note)): one indented line per note under the
entry, and a `notes` list in `--json`. An entry without notes prints as before.

An inbox directory that cannot be read (`entries/` or `incoming/` is a symlink or a file, or lacks read or
search permission, even when it can still be listed; so is a symlinked `inbox/`) is named on a line after the counts:
`inbox: cannot read <paths> -- repair it; the counts above may be too low`. The exit code stays `0`, and
`counts` in `--json` then has an `unreadable` list of the paths. A healthy inbox has no such key. A
directory that does not exist counts as empty.

A `*.md` in `incoming/` that `ingest` can never consume is not counted as waiting: a directory, a symlink,
a FIFO or other special file, or a regular file that cannot be opened for reading. It is named in the same
line as the waiting files, joined to them by `; `:
`N stuck in incoming/: incoming/<name> (<reason>) -- repair or remove it by hand -- ingest cannot read it`.
The reason is `not a regular file`, `a symlink` or `cannot be read`. Running `ccpr inbox ingest` again does not help,
because it skips the file. `counts` in `--json` then has a `stuck` list of `incoming/<name> (<reason>)`, only when
there are some. Nothing is moved or written. A file that can be opened for reading, mode `444` included, counts as waiting.

A file in `entries/` that is not a valid entry is not listed and not counted. It is named on a line after the counts and
after any `cannot read` line:
`` inbox: invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, then repair or delete it; the counts above may be too low ``.
The exit code stays `0`, and `counts` in `--json` then has an `invalid` list of the paths, only when there are some.
A name matching `*.md` is invalid when it cannot be loaded as an entry (a symlink, a directory and a FIFO included),
or its name is not 16 lowercase hex characters, or its `fingerprint` is missing or differs from the file name,
or its `timestamp` is missing or not ISO 8601 with an offset. Other names such as `.gitkeep` are ignored. Repairing
or deleting the file is an exception to editing nothing under `.ccpr-state/` by hand: `ccpr check .ccpr-state/inbox/entries` says why
it is invalid, and there is no command for the repair.

### `ccpr inbox ingest`

```
ccpr inbox ingest [--json]
```

Turns each `*.md` file in `incoming/` into an entry in one commit
(`chore(ccpr): inbox ingest`). Each file ends as `created`, `duplicate`,
`rejected` or `skipped` (not a `*.md` file, or could not be opened). A skipped `*.md` stays in `incoming/`, and
`ccpr inbox` names it as stuck.

- Validated first: at most 64 KiB, no symlinks or special files. A faulty file
  moves to `rejected/` with a `.reason` file.
- Deduplicated by a fingerprint of kind, location and summary; a duplicate raises
  `occurrences`. The check knows only the entries that exist: after
  [`ccpr cleanup`](#ccpr-cleanup) removed a closed entry, the same finding becomes a new open entry. A summary over 200 characters is cut with an ellipsis (the full
  text stays in the body).
- Sets `timestamp` to the ingest time (UTC); a `timestamp` in the incoming file is ignored.

Exits `1` if any file was rejected (each named with its reason). If the commit
fails, repeat the command. The commit also takes a deletion or a repair under `entries/`, so deleting or repairing an invalid
entry file is committed by the next `ingest`.

If `incoming/` or `entries/` cannot be read (a symlink, a file, or no permission), it exits `1` with
`error: cannot read <paths> -- repair it; nothing was ingested` and touches nothing. It does the same
when `rejected/` is a symlink, a file or has no write permission, and names `rejected/` too. If a write into
`rejected/` or the move out of `incoming/` still fails while files are processed, it exits `1` with
`error: cannot write <path> (<reason>) -- repair it, then run ingest again; files processed before the failure are already in entries/ and are committed by the next successful ingest`. A missing `incoming/`
is `ingest: nothing incoming` with exit `0`.

### `ccpr inbox mark-seen`

```
ccpr inbox mark-seen [--json]
```

Resets the "new" counter via a local marker. Not committed.

### `ccpr inbox note`

```
ccpr inbox note <entry-id> <text>
```

Appends a dated note to an open entry, for a correction such as a wrong location. `<entry-id>` is the entry's
`fingerprint` from `ccpr inbox --json`. The note is `- <date>: <text>`, folded to one line, at most 2000 characters,
under a `## Notes` heading at the end of the body (created by the first note; later notes go under it). The frontmatter
and the earlier body stay byte for byte, so the fingerprint, the validity and the status do not change.
Commits `chore(ccpr): inbox <id> note`.

An empty text is a usage error (exit `2`). An unknown id is refused (exit `1`), naming `ccpr inbox` to list the open ids.
A resolved entry is refused (exit `1`) because resolved entries are final; file a new entry in `incoming/` instead.
Nothing is written when it refuses.

### `ccpr inbox resolve`

```
ccpr inbox resolve (--ref <ref> | --reject <reason>) <entry-id>
```

Closes an open entry. `<entry-id>` is the entry's `fingerprint` from
`ccpr inbox --json`. Exactly one of `--ref` (the work-item id or commit hash the
finding became; entry becomes `converted`) or `--reject` (why no action is
needed; entry becomes `rejected`); an empty value is a usage error. A resolved
entry is final. Commits `chore(ccpr): inbox <id> <status>`.

## Work items, milestones, roadmap

Project-wide; no run needed. They need a config with `work_items.provider` (else
exit `2`). Types: `epic|story|bug|task`. Priorities:
`critical|high|medium|low`. States:

| State | Meaning |
| --- | --- |
| `open` | Not ready: new, or sent back with a question. |
| `ready` | Can be built without a human. Refused while the ticket has entries under `## Open Questions`. |
| `in-progress` | Being worked on. |
| `resolved` | Built, reviewed, tests green; waiting for acceptance. |
| `done`, `wont-do` | Final. |

`ready` and `resolved` still count as open work for gate checks and `roadmap`. A
`youtrack` project needs `state_map` entries for `ready` and `resolved`; without
one, setting that state fails with a hint and other states keep working. ccpr
writes only the first tracker value listed in an entry. `item set --state`
accepts any state; the narrow transitions below carry the meaning.

Body sections (one list line per entry, `- <date>: <text>`): `## Open Questions`
(written by `item ask`; only these entries count as open anywhere),
`## Answered Questions` (moved there by a human or the orchestrator editing the
body with `item set --body-file`, as `- <date>: <question> -- Answer: <text>`),
`## Acceptance Log` (written by `item reject`). A heading inside a fenced code
block is not a heading.

### `ccpr item add`

```
ccpr item add --title <title> --type <type> --priority <priority>
              [--state <state>] [--parent <id>] [--milestone <name>]
              [--sprint <name>] [--source <text>] [--depends-on <id> ...]
              [--body-file <path>]
```

Creates an item (`files` provider id: `wi-<6 hex>`) and prints it. `--state`
defaults to `open`; `ready` is refused with open questions in the body.
`--parent` must be an existing epic; `--milestone` and `--sprint` must exist
(`ccpr sprint list`). `--depends-on` (repeatable) means build only after that
item is `done`; it may cross epics, and the item itself, an unknown id or a cycle
is refused. `--body-file` is at most 1 MiB; symlinks, special files and an empty
or whitespace-only file are refused (exit `2`, nothing created); it is not limited
to the project directory. Commits `chore(ccpr): item <id> add`
(`files`) or calls the tracker (`youtrack`).

When the new item is not an epic, `item add` prints at most one hint line on stderr after it created the item.
The hint names the new item's id and the `ccpr item set` command that sets what is missing:

```
ccpr item add: hint: <id> has no epic; set one with `ccpr item set <id> --parent <epic-id>`
ccpr item add: hint: <id> has no milestone; set one with `ccpr item set <id> --milestone <name>`
ccpr item add: hint: <id> has no epic and no milestone; set them with `ccpr item set <id> --parent <epic-id> --milestone <name>`
```

The epic is named only if `--parent` was not given and an open epic exists
(type `epic`, state not `done` or `wont-do`); the milestone only if `--milestone` was not given and an unreleased milestone exists.
A project with no open epic and no unreleased milestone never sees the hint, and a new item of type `epic` never gets one.

The hint changes neither the exit code nor stdout, plain or `--json`.

If reading the items or milestones fails, or the hint line cannot be printed,
the hint is dropped silently: the item stays created and the command exits `0`.

A defective item (a tracker value with no mapping, or more than one value in the milestone field)
shows up in `ccpr item list`, which fails and names it.

### `ccpr item show`, `ccpr item list`

```
ccpr item show [--json] <id>
ccpr item list [--epic <id>] [--milestone <name>] [--sprint <name>]
               [--state <state>] [--json]
```

`show` prints one item including `depends on:` and, when the tracker has one, `assignee:`. `list` combines its filters
(`--epic`: items whose parent is that epic) and prints `N item(s)` and one line
per item with type, state, priority and whatever of parent, milestone, sprint,
depends-on and assignee is set. `--json` adds a top-level `assignee` key
(`null` when unassigned). Read-only.

### `ccpr item set`

```
ccpr item set [--title <title>] [--type <type>] [--state <state>]
              [--priority <priority>] [--parent <id> | --clear-parent]
              [--milestone <name> | --clear-milestone]
              [--sprint <name> | --clear-sprint]
              [--source <text> | --clear-source]
              [--depends-on <id> ... | --clear-depends-on]
              [--body-file <path>] <id>
```

- Changes only the fields you give; at least one is required. A flag and its
  `--clear-` twin are mutually exclusive (exit `2`). `--body-file` replaces the
  body; an empty or whitespace-only file is refused (exit `2`) and nothing is
  written, including the other fields given, so `item set` cannot clear a body.
- `--depends-on` **replaces the whole list**; `--clear-depends-on` empties it.
  Only the effect of this write is judged, so a problem elsewhere in the store
  neither blocks it nor is hidden by it.
- Setting `ready` is refused while the body has open questions (checked only on
  the change to `ready`).
- Changing an epic to another type is refused while items still have it as
  parent.
- `--state in-progress` also assigns the item to your tracker login. Without a
  login the assignee is unchanged and a hint is printed.

Commits `chore(ccpr): item <id> set` (`files`).

### Narrow transitions

`ask`, `resolve`, `accept` and `reject` each change one thing by rule, so a role
that may only do that does not get the free setter `item set`. They print the
updated item (`--json`: `{"fields", "body"}`) and need a config with a provider.
A wrong state is a validation error (exit `1`) naming the state needed. Who may
run which: [Who may run what](#who-may-run-what). In the sprint build the
orchestrator runs all four.

| Command | From, to | What it records |
| --- | --- | --- |
| `ccpr item ask <id> "<question>"` | any state but `done`/`wont-do`, to `open` | `- <today>: <question>` under `## Open Questions` (section created at the end if missing). Refused for an item in no sprint. |
| `ccpr item resolve <id>` | `in-progress` to `resolved` | Nothing in the body. |
| `ccpr item accept <id>` | `resolved` to `done` | Nothing in the body. |
| `ccpr item reject <id> "<reason>"` | `resolved` to `in-progress` | `- <today>: <reason>` under `## Acceptance Log`. |

- After a `reject` the item is `in-progress`; it must go through `item resolve`
  again before `accept`, which takes only `resolved`.
- The text of `ask` and `reject` is folded to one line, non-empty, at most 2000
  characters. It is only ever added as one dated list line at the end of its
  section, so it cannot rewrite the item or start a heading. `ask` and `reject` read
  the item again before they write and, if the text changed, append to the fresh
  text, up to three attempts, as `item note` does. On every read they check again
  what they checked first and refuse with the same message: `ask` that the item is
  not `done` or `wont-do` and is in a sprint, `reject` that it is still `resolved`;
  a change of the state alone, with an unchanged text, is refused too. A change that
  lands after the last check and before the write can still lose one entry.
- Commit (`files`): `chore(ccpr): item <id> set` for all four.

### `ccpr item note`

```
ccpr item note [--json] <id> "<note>"
```

Appends `- <today>: <note>` to the very end of the item's text, after one blank
line, in any state (also `done` and `wont-do`). The old text stays in front of
it, except that its trailing newlines become exactly one; no field, state or
section changes. If the last heading of the text is `## Open Questions`,
`## Answered Questions` or `## Acceptance Log`, the note goes under a new
`## Notes` heading, so it does not become an entry of that section. The note is folded to one line, non-empty, at most 2000
characters; otherwise nothing is written. Prints the updated item. Before it writes, it reads the
text again; if another note, an `item ask` or a manual edit changed the text in the meantime,
it appends the note to the fresh text and checks again, up to three attempts.
A change that lands after the last check and before the write is still lost,
in the files store and in YouTrack alike. If the text changed on every attempt,
nothing is written and the command fails naming the item and asking you to run it again.

### `ccpr milestone`

```
ccpr milestone add [--target <YYYY-MM-DD>] [--description <text>] <name>
ccpr milestone list [--json]
ccpr milestone release [--json] <name>
```

Project-wide milestones. `add` refuses an existing name and commits
`chore(ccpr): milestone <name> add` (`files`). `list` is read-only; it marks a
released milestone with `[released]`, and its `--json` has a `released` key per
milestone.

`release` marks a milestone released. With `files` it stores `released: true`
in `.ccpr-state/milestones.yml` and commits `chore(ccpr): milestone <name>
release`. With `youtrack` and `milestone_mode: engine` it sets the milestone's
value in `milestone_field` released in the tracker. With `milestone_mode: human`
it refuses, sends no request and exits `1`; mark that value released in the
tracker instead.
An unknown or an already released milestone is refused with exit `1` and
nothing is written. The `released` key of `ccpr roadmap --json` follows the
same flag.

### `ccpr roadmap`

```
ccpr roadmap [--json]
```

Computed, read-only: per milestone the target date, counts of open, done and
`wont-do` items, an overdue flag and the open items; then open items without a
milestone. Nothing is stored.
