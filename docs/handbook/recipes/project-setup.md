# Recipe: project-setup

Configures a project with you: it writes `ccpr.config.yml`, records the stack,
gives the agents their stack rules and writes the project's constitution. It
is the first recipe a new project runs, and you run it again whenever the
configuration changes.

`ccpr init` is the technical install. Apart from offering `git init` in a
directory that is not a repository, it asks nothing. Everything that needs a
decision from you happens here.

Related pages: [commands](../commands.md#configuration-ccpr-config) (the
`ccpr config` commands, who may run what), [storage](../storage.md) (what
lives where, protection), [ending a run](../ending-a-run.md).

## When to use it

- A new project after `ccpr init`. A session without `ccpr.config.yml` says so
  at start and points here.
- A later change: another tracker, new test or lint commands, a changed state
  mapping, new stack rules, a revised constitution. Running it again is a
  reconfigure, see [Re-running it](#re-running-it-to-reconfigure).

Other recipes depend on it. `software-project` needs a work-item provider
from P1 on, and its sprint flow needs the state mapping described below.

## Starting the run

Ask the orchestrator to run project setup, or start it yourself:

```
ccpr runs start project-setup
```

The recipe has no work item (`work_item.mode: none`). It has one phase,
`setup`, with nine steps. The orchestrator does every step itself except
`specialize/facts`, which the `system-architekt` runs.

## The steps

| Step | What happens | You |
| --- | --- | --- |
| `detect` | `ccpr config detect`: languages, git host guess, greenfield or not, suggested test and lint commands, whether a config already exists. Local, no network. | Read the summary |
| `ask` | Asks only what detection could not know, in four parts (see below). | Answer; confirm the summary |
| `write` | Writes your answers to a scratch file outside the repo. With `youtrack` it first files the credentials with `ccpr config credentials` and proposes the maps with `ccpr config propose-mappings --answers` (see below). It then runs one `ccpr config write --dry-run` and shows the diff in the closing summary, and writes for real, exactly once, after you confirmed it. It deletes the scratch file when the write is done or the setup stops. After a no to the closing summary the credentials already filed stay filed, and the orchestrator tells you so. | Confirm the summary once |
| `check` | `ccpr config show` and a full `ccpr init` self-test. | Confirm the printed summary |
| `specialize/ask` | Shows seven fixed points about the stack, prefilled with what detection found, in one round. Writes your answers as the `## Stated` section of `.ccpr-docs/project/stack.md`. | Confirm everything or correct single points; "don't know" is valid |
| `specialize/facts` | The `system-architekt` reads the code and writes `.ccpr-docs/project/stack.md` around your stated answers. | Nothing |
| `specialize/apply` | Shows each agent's stack rules draft and writes the confirmed ones into the agents' project memory. The `commit` step commits them. | Confirm or drop per agent |
| `constitution` | Writes the project's rules with you. | Answer the public-repo question (unless already answered), optionally add rules, confirm each rule |
| `commit` | Commits the setup paths by explicit path as one `chore: set up ccpr`: `ccpr.config.yml`, `.claude/settings.json`, `.gitignore`, `.ccpr-custom` and `.claude/agent-memory`. The engine commits `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` itself when their steps finish. | Confirm the list |

The orchestrator never edits `ccpr.config.yml` by hand. Every change goes
through `ccpr config write`, which validates the result and refuses an invalid
one without writing anything.

## What `ask` covers

`ask` has four parts, in this order, and asks nothing outside them:

1. **One selection round.** Everything with a fixed set of values (the table below) is one interactive selection, and each option is named by the state it results in.
2. **`youtrack` only: one free-text block** for the instance name, the tracker URL, the project key, the token source and your login.
3. **`youtrack` only: the mapping gaps.** After the proposal (see [Tracker mappings](#tracker-mappings-youtrack-only)) only the values it could not place are asked.
4. **One closing summary,** "I will write and commit this". You confirm it once; the diff and the binding line are shown in it, not asked about separately; for `youtrack` it also lists the maps, with the default guesses marked to check.

| Question | Notes |
| --- | --- |
| Project type | `web-app`, `service`, `library`, `cli`, `mobile` or `other`. Never guessed. |
| Work-item provider | `files` (items under `.ccpr-state/workitems/`, nothing to configure) or `youtrack`. |
| Companion level | `step`, `phase` or `exceptions`: how often the orchestrator checks in with you. Unrelated to Claude Code's own plan mode, which ccpr never sets. |
| Permission mode | `no change` (default), `accept edits` or `auto`, for you only. A choice is written by `ccpr config permission-mode` into `.claude/settings.local.json` after the config write; Claude Code asks you to confirm it. Asked only in a session with a human, never headless. |
| Public repo | Yes or no. Asked once for the `constitution` step; not written to the config; used by the `constitution` step. |
| Regulatory | Names of packs: those shipped in the package under `src/ccpr/data/regulatory/` (`gdpr` and `accessibility`) and the project's own in `.ccpr-custom/regulatory/<name>.md` (a pack in the same format, its review judges shipped agents only; a name that is also a shipped pack's is refused, never shadowed). A name found in neither place, or a pack that is invalid, is refused at write time. Leave it empty if no regime applies. |
| Git host | Only if detection found no remote or an unknown one. Needs the project type. |
| Test and lint commands | A selection of confirm, correct or leave out per command; asked outright if there are none. |

The test and lint answers become the `commands` mapping (name to shell
command), which the sprint runner and gate checks use by name.

A suggestion such as `.venv/bin/pytest -q` points into a tool directory of the
project that git ignores and does not copy into a run's worktree; if a command
uses such a path, the project needs `commands.setup` to create that directory in
the worktree, otherwise the gate's command fails there (see
[`ccpr sprint worktree`](../commands.md#ccpr-sprint-worktree)).

For `youtrack` the orchestrator asks one free-text block: an instance name and
the tracker URL (the URL goes to your credentials file only, see
[Credentials](#credentials)), the project key
(the short name, for example `CT`, or the internal id), where the token comes
from and an optional login. `milestone_mode` is part of the selection round:
`engine` lets ccpr create a new milestone value itself and needs project-admin
rights, `human` only reads existing ones. If you do not answer it, the default
is `engine`.

The milestone field is `Fix versions`. If your project's field has another name,
set `milestone_field` in the `youtrack` block; it is left out of the written file
while it is `Fix versions`. A project without the field (a project from YouTrack's
Scrum template has `Sprints` instead) is named by the health check and the `ccpr
init` self-test, which do not fail on it; a milestone command fails and names
`milestone_field`. A config with a custom `milestone_field` is rejected by ccpr
older than 0.5.2. Milestones are not mapped onto `Sprints`.

## Credentials

The token never goes into `ccpr.config.yml` and never into the conversation.
You name where it comes from:

- `token_env`: the name of an environment variable that holds it, or
- `token_file`: the path of a file that holds it. Give exactly one.

`ccpr config credentials` files that source outside the project, under the instance
name together with the tracker URL; it writes no `ccpr.config.yml`. Its dry run prints the binding line
(`binding <source> to <url> (instance '<name>') in <path>`) and writes nothing. The orchestrator files the credentials at once, and asks you for a yes first only when the dry run shows a `rebinding: <old> -> <new>` line (the instance name was already filed under another URL) or the unencrypted-token warning (a plain `http` URL). The closing summary carries the binding line: read it there, before you confirm. A raw token in the answers is rejected. An optional `login` is your
tracker login, the person work items are assigned to.

**The host stays out of the repo.** Tracker hosts are usually not public, so the
config never holds the URL: it holds `instance: <name>`, and the credentials
answer carries the URL next to the token source (`base_url:`). The URL is filed
under that name in the credentials file and never reaches `ccpr.config.yml`; the
binding line of the credentials dry run shows it together with the name. A `base_url` in the
config is refused, and so is a credentials file with an entry keyed by a URL
(the old form): delete that entry, then write again with `instance`. The full `ccpr init` check later names the
host it contacts.

Location, permissions, the https rule and the rest:
[storage](../storage.md#credentials-and-security).

## Tracker mappings (`youtrack` only)

ccpr states, types and priorities are mapped to the tracker's own values in
`type_map`, `state_map` and `priority_map`. A tracker could name them anything,
so ccpr never types them for you.

The flow, because the token may not pass through the conversation:

1. The orchestrator files the credentials with `ccpr config credentials` (no config is written).
2. The orchestrator runs `ccpr config propose-mappings --answers`. It reads the
   tracker's own values with your token and prints a proposal.
3. You answer only the gaps. The orchestrator writes the config once, with the confirmed
   maps (and without the credentials, which stay filed).

The proposal matches names ignoring case, hyphen, space and underscore
(`In Progress` matches `in-progress`) and adds YouTrack's default values when
the tracker has them; these are marked as default guesses to check. You are not asked about them one by one: they show with the maps in the closing summary. Expect to
place some values yourself: `Won't fix` does not match `wont-do`, and a value
such as `Parked` has no counterpart. Every tracker value must be mapped, or
reading an item that has an unmapped value fails, so the command warns about
each unplaced one. It never proposes `resolved`: map it to a
non-terminal "waiting for acceptance" state, not to one that closes the issue.
Details: [`ccpr config propose-mappings`](../commands.md#ccpr-config-propose-mappings).

Which states must be mapped, and when:

| State | Needed when |
| --- | --- |
| `open`, `in-progress`, `done` | Whenever items change state |
| `ready` | **Before the first sprint.** The sprint flow's start step sets every confirmed item `ready`; without a mapping that fails with a hint. |
| `resolved` | **Before the first sprint.** `ccpr sprint run` refuses to start unless `open`, `in-progress`, `resolved` and `done` are mapped, and `ccpr item set --state resolved` needs it too. |
| `wont-do` | When an item is closed that way |

Every map must be present for the provider to start. A state with no entry
fails when something tries to write it, so a missing `ready` or `resolved`
shows up late, at the first sprint, unless you map it now.

A ccpr value may map to a list of tracker values (for example a tracker with
five priorities against ccpr's four). Reading accepts every listed value;
writing always uses the first one, so put the value ccpr should write first.
The proposal itself offers one value per entry; add lists by hand in the
answers. A tracker value may not appear under two ccpr values.

## The stack step

`specialize/ask`, `specialize/facts` and `specialize/apply` record what the
project is built on and hand the agents rules for it.

- **Ask.** One round with seven fixed points: languages and versions;
  frameworks and defining libraries; data storage; test, lint and format
  tools; build, CI and hosting; conventions and no-gos; what is legacy and
  what is target. All seven are shown at once, prefilled with what
  `ccpr config detect` found. You confirm everything with one answer or
  correct single points; "don't know" is a valid answer and is recorded as
  such. The answers go into `.ccpr-docs/project/stack.md` as the `## Stated`
  section, each marked "stated by the human". A run without a human (headless)
  asks and writes nothing.
- **Facts.** The `system-architekt` reads dependency manifests, language
  version files and build, CI and linter configuration, and writes
  `.ccpr-docs/project/stack.md`: every fact with its source path, and a draft of
  rules for each of `senior-developer`, `code-reviewer`, `qa-tester`,
  `debugger`, `devops` and `security-master`. Anything it could not verify in a
  file is marked `verify`. An agent with nothing stack-specific gets the line
  "nothing stack-specific for this agent". Rules on how agents live with ccpr's
  guards or limits are not knowledge about your code and are left out of the
  drafts. Your stated answers stay as they are
  (the `## Stated` section is kept); a found fact that contradicts one is
  marked `contradicts stated: ...`.
- **Greenfield.** A project with no code, no architecture document and
  nothing stated gets a stack file with one line,
  "greenfield -- no existing code". With stated answers but no code, the rules
  are drafted from what you stated and each is marked `(planned)`. An existing stack
  file that already has facts from an earlier architecture phase is left as
  it is.
- **Apply.** You see each draft next to the facts it rests on, and confirm or
  drop it per agent (or for all at once). A draft over 40 lines is shortened
  with you before it is written. A confirmed draft goes into
  `.claude/agent-memory/<agent>/MEMORY.md` between
  `<!-- ccpr:stack:begin -->` and `<!-- ccpr:stack:end -->`, at most 40 lines
  including the markers: inserted at the top of the file on first write,
  replaced in place on a re-run. In this recipe the step does not commit them: the `commit` step does, with the setup.
  In the architecture phase of `software-project` it commits them itself
  (`docs: give the agents stack rules`). `ccpr step done specialize/facts`
  commits `.ccpr-docs/project/stack.md`.
- A declined draft is written nowhere; an existing block of that agent stays
  untouched. If a memory file has only one of the two markers, or a second
  pair, the orchestrator stops and asks you rather than guess.

The same three steps run again in the architecture phase of `software-project`,
from the architecture document instead of the code: the round of seven points
is then prefilled from `.ccpr-docs/project/architecture.md`.

## The constitution step

The constitution is the short list of rules **this project** decides on top of
the law: the answer to whether the repository is public, and any rules of
your own. A legal regime such
as GDPR is not a rule; it belongs under `regulatory:` in the configuration
(the package ships the packs `gdpr` and `accessibility`).

- **Must** rules are never broken; a review that finds one broken fails.
  **Should** rules are advice a review may note.
- The orchestrator derives candidates from the code, dependency manifests,
  `.ccpr-docs/project/stack.md` and existing ADRs, and shows each with its source.
  A candidate is a suggestion, never a rule.
- It then takes your answer to "Public repo" from the `ask` step, and asks it only if there is none.
  A yes proposes the rule "No hostname, IP address, URL or port of internal infrastructure appears in a committed file or commit message." as Must; a no proposes none.
- It asks one optional question for rules of your own: "No extra rules" is the default.
- On a re-run it proposes dropping a rule that only repeats a baseline rule; you decide, and the id is never reused.
- You confirm each rule one by one as one sentence (at most 200 characters,
  checkable by reading a diff or a commit message): Must, Should, edit or drop
  (on a re-run, for each existing rule too).
  Nothing you did not confirm is written.
- The baseline rules that ccpr ships already apply to every project: no secret
  in a committed file or commit message, and personal data such as tracker
  logins only in user-local files. They are not asked and not copied into the
  file.
- The result is `.claude/rules/constitution.md`, with the headings `Must` and
  `Should` and one bullet per rule, `- C<n>: <one sentence>`. If you chose no
  rules, the file still exists with both headings empty, so "decided: none"
  differs from "never asked". `ccpr step done constitution` commits it.
- Rule ids never change and are never reused, not even the id of a rule you
  removed.

Agents see the rules: Claude Code loads the file for the orchestrator, and
every subagent gets the baseline rules and these rules at start. Review steps
check that no baseline rule and no Must rule is broken. Only you change the file; subagents are asked not to write it, and a change by a phase with subagents fails the gate criterion `unchanged`.

## How it ends

After the last step the orchestrator runs `ccpr gate`. The phase has no exit
criteria of its own, so it passes, and the definition of done is due. It has
six criteria, which you meet or confirm:

1. `ccpr.config.yml` exists on disk (checked by the engine).
2. `ccpr config show` and a full `ccpr init` self-test are green: no failing
   check, the configured provider is actually reachable, no silent fallback to
   another provider (manual).
3. You confirmed that the printed configuration summary is what you want
   (manual).
4. The setup is committed: none of `ccpr.config.yml`,
   `.claude/settings.json`, `.gitignore` or `.ccpr-custom` is listed as
   untracked or modified in the `git status --short` the orchestrator pasted.
   Entries under `.ccpr-state/` are expected and do not count (manual).
5. The stack step is settled: `.ccpr-docs/project/stack.md` is committed and either
   records a greenfield project, or you confirmed or declined each agent's
   draft and every confirmed one is committed (manual).
6. `.claude/rules/constitution.md` exists with both headings (checked by the
   engine).

The orchestrator asks you for the manual ones (see
[`ccpr gate`](../commands.md#ccpr-gate)). A passed definition of done closes
the run. If a gate keeps failing, [ending a run](../ending-a-run.md) shows how
to retry or abort.

## What it leaves behind

| Result | Where |
| --- | --- |
| Project configuration | `ccpr.config.yml` |
| Tracker token source | The user-local credentials file, outside the repo |
| Stack facts and rule drafts | `.ccpr-docs/project/stack.md` |
| Stack rules per agent | `.claude/agent-memory/<agent>/MEMORY.md` |
| Constitution | `.claude/rules/constitution.md` |
| Setup commit | `chore: set up ccpr`, covering the setup paths the `commit` step lists (criterion 4 names the setup paths, criterion 5 the agent memory). The engine commits `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` itself, each in its own commit. |

## Re-running it to reconfigure

Start the recipe again. `detect` notes that a config exists, and every `write`
shows the diff against the current file before it changes anything.

- An answer you give wins. An answer you omit keeps the existing value. An
  explicit empty list or mapping clears the value.
- **`work_items` is replaced as a whole.** Restate its full block, including
  the three maps, or a write drops them. If `ccpr config show` already lists
  all three maps and neither the tracker nor the project changed, restate them
  and skip the proposal.
- An invalid existing config is not carried over except a valid
  `ccpr_version`; a notice names the first problems and the kept version, and
  the write starts from your answers. A file that cannot be read as YAML (not
  valid UTF-8 or not valid YAML), or whose `ccpr_version` is present but
  invalid, is refused with nothing written:
  repair it by hand, or delete it, write again and have the human run
  `ccpr config pin-version`.
- The stack step writes the stack file again and replaces the managed block in
  each confirmed agent's memory. Text outside the markers stays as it is.
- The constitution step shows the current rules, keeps their ids and asks you
  about each one again. A rule you remove is deleted from the file. A rule that only repeats a baseline rule is proposed for removal, never removed by itself.
- A config with a `default_recipe` line is refused; delete the line.

## Pitfalls

- **Map `ready` and `resolved` now.** Without them the first sprint fails at
  its start step, long after you finished setup.
- **A token in the config is rejected.** `token_env` or `token_file` in
  `ccpr.config.yml` fails validation. The source belongs to the credentials
  answer, not the config.
- **A broken token or an unreachable tracker fails the `check` step.** The
  full `ccpr init` self-test makes a real authenticated request and reports a
  failure instead of falling back to "no tracker". `ccpr config show` says
  whether a credentials entry exists, never the token.
- **A project without `Type`, `State` or `Priority` fails the `check` step.**
  The provider health check and the `ccpr init` self-test name every missing
  field; add it in the tracker.
- **A token that may not list the project's custom fields does not fail the `check` step.**
  The provider health check stays ok and the `ccpr init` self-test warns, both
  saying the fields were not checked; any other failure of the listing still fails.
- **Some commands are main-session only.** `config write`, `config credentials` and
  `config propose-mappings` are for the main session only (a request to
  subagents; a config change fails the gate criterion `unchanged`). See
  [who may run what](../commands.md#who-may-run-what).
