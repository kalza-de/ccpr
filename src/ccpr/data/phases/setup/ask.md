---
id: ask
agent: orchestrator
---
Ask the human only what the `detect` step could not determine.
Performed by the orchestrator directly.

The step has four parts, in this order. Nothing is asked outside them,
and no field gets a message of its own.

**Part 1: one selection round.** Ask every field of this part as one
interactive selection, not as a numbered text list; free text is only
for a value without a fixed set, such as a corrected command. Word each
option label as the resulting state (for example "work items as files
under `.ccpr-state/workitems/`"), not only as an action. The fields:

- **Project type** -- one of `web-app`, `service`, `library`, `cli`,
  `mobile`, `other`. Detection never guesses this.
- **Companion level** -- `step` (check in after every step), `phase`
  (check in at phase boundaries) or `exceptions` (check in only when
  something needs a decision). Explain briefly: this is unrelated to
  Claude Code's own plan mode -- ccpr sets a permission mode only on
  request, only per person and project, in
  `.claude/settings.local.json` (the permission mode below), and whoever wants plan mode
  enables it in their own Claude Code settings, not through this config.
- **Work-item provider** -- `files` (a local
  `.ccpr-state/workitems/` directory, nothing to configure) or
  `youtrack` (asked further in parts 2 and 3).
- **Public repo** -- `yes` or `no`: whether the repository will be
  public. It is not a field of the answers file and never goes into
  `ccpr.config.yml`; it is kept only in this conversation. It is asked
  once here, and the `constitution` step uses it.
- **Regulatory** -- the shipped packs are `gdpr` and `accessibility`;
  the human may select none, one or both.
  Accepted are the package's shipped packs and the project's own packs in
  `.ccpr-custom/regulatory/<name>.md`; a name found in neither place fails
  at write time, so do not let the human name one. List the project's own
  packs next to the shipped ones.
- **Git host** -- only if `detect` reported `unknown` (no remote
  configured, or a URL it didn't recognise). A `git_host` (or
  `project_key`) answer needs `project_type`.
- **Test/lint commands** -- offer each suggested command as a selection
  with the choices `confirm`, `correct` and `leave out`; free text is
  only for the correction. Ask outright if `detect` found none for this
  project's languages. For each `command_gaps` entry of `detect`, do not offer the
  suggestion for confirmation: name the command and its reason, and ask
  outright for a command to use or whether to leave that command out.
  `ccpr config write` does not check a command the human gives, so a
  corrected command is not checked again.
- **Milestone mode** -- only when the provider is `youtrack`, asked in
  the same selection after the provider: `engine` (ccpr
  may create a new milestone value itself; needs project-admin rights) or
  `human` (ccpr only ever reads existing ones).
- **Permission mode** -- the Claude Code permission mode for this
  project, for you only: `no change` (the default; Claude Code's own
  default mode stays), `accept edits` (`acceptEdits`) or `auto`
  (`auto`). It is not part of the answers file and never goes into
  `ccpr.config.yml` or the committed `.claude/settings.json`; the
  `write` step applies a choice through `ccpr config permission-mode`
  into `.claude/settings.local.json`. Headless, with no human to ask:
  `no change`, and the question is skipped.

**Part 2: `youtrack` only, one free-text block.** Ask in one message,
not field by field: an instance name of the human's choosing -- letters,
digits, `_` and `-` -- and the tracker's base URL, which goes only to
the user-local credentials file, never to `ccpr.config.yml`, since
tracker hosts are usually not public -- and project key -- either the short name
shown in the tracker's UI, e.g. `CT`, or the internal id, e.g.
`0-7`; ccpr looks up whichever form is missing from the one given. Also
ask how the token is supplied: an environment variable name (recorded
as `token_env`), or a path to a file holding it (`token_file`), and the
human's own tracker login (next paragraph).
**Never** ask for or record the token value itself -- it must never
appear in `ccpr.config.yml` or in this conversation;
`ccpr.schema.config.SetupAnswers` rejects a raw `token` field
outright if one slips in anyway. The token source
itself doesn't go into `ccpr.config.yml` either: record it as the
answers file's `youtrack_credentials` field, which `ccpr config
write` sends to the user-local credentials file instead (see
`ccpr.credentials` and this recipe's own "Rules" section below) --
the repo config holds `instance`, `project`, the maps,
`milestone_mode`, `milestone_field` and `sprint_field`, never the token source.

Once this block is answered, the `write` step files the credentials with
`ccpr config credentials --answers <file>`; the proposal of part 3 reads
them from there.

The block also asks for the human's own tracker login -- optional,
so the human may skip it. Work items are assigned to it when a run
starts with `--work-item` (`ccpr runs start`) and on `ccpr item set
--state in-progress`; without a login nothing is assigned and those
commands print a hint. Record it as `login` under the answers file's
`youtrack_credentials`: like the token source it goes only to the
user-local credentials file, never to `ccpr.config.yml`. It must be
non-empty without leading or trailing whitespace and at most 100
characters; it is not checked against the tracker. A write that leaves
it out keeps the login already filed for that instance.

Ask for `milestone_field` only
when the project's milestone field is not named `Fix versions`, and leave it
out of the answers otherwise.

**Part 3: `youtrack` only, the mapping gaps.** The `write` step runs
this part after the credentials are filed and
`ccpr config propose-mappings --answers <file>` has proposed from them. Ask only about the gaps
of the proposal, in one message: a ccpr value that has no entry in the
proposal (`resolved`, which is never proposed, and `ready` when it has no
name match) and each tracker value that a `# tracker values not placed
in` line lists (the `unmatched` values). Do not ask about a ccpr value
the proposal matched by name or filled with a default guess, and do not
ask about the default guesses one by one: they are the `# default
guesses, check them:` line (the `defaults` values), and the closing summary
(part 4) shows them marked "to check" with the maps.

`youtrack` needs a `type_map`, `state_map` and
`priority_map` (ccpr value -> tracker value) to construct:
`YouTrackWorkItemProvider` refuses a missing map, an empty tracker value
or empty list, and a tracker value under two ccpr values, loudly
rather than guessing. The maps need not be complete: a ccpr value
without an entry fails only when it is written, and a tracker value
that no ccpr value maps to fails only when an item carrying it is
read. `state_map` may
leave `ready` out: it is only needed once `ccpr item set --state
ready` is used (setting it without a mapping fails with a hint),
which the sprint flow's `start` step does for every confirmed item,
so map it before the first sprint; reading and every other state
work without it. `resolved` may be left out
only until the sprint runner is used: `ccpr sprint run` refuses to start
unless `open`, `in-progress`, `resolved` and `done` are all mapped, and
`ccpr item set --state resolved` needs it too. The maps are gathered
before the one write, after the credentials are filed, so the token never
passes through this conversation: the `write` step runs
`ccpr config propose-mappings --answers <file>` (it resolves the token
itself from the user-local credentials file) and writes once with the
confirmed maps. Here, record
`instance`, the base URL for the credentials file, `project`, the token
source and `milestone_mode` (asked in part 1); the maps wait for that proposal, so the human does not type out
all fourteen values by hand. It matches tracker names to ccpr values
by an ASCII name equal ignoring case, hyphen, space and underscore, then adds
the YouTrack default values the tracker has and marks them as default guesses to check;
a ccpr value with no match is left out (`ready` is proposed on a name match; `resolved` is never proposed: map it on
purpose to a non-terminal "waiting for acceptance" tracker state, not
to a tracker state called Resolved that closes the issue), so ask directly about any tracker value it
did not place (it lists them as `#` comment lines and warns that every tracker value must be mapped, or reading an item that has an unmapped value fails). A project lacking its Type, State or Priority field
makes the command fail naming the field -- the tracker needs fixing
first.

If the tracker's bundle has more values than ccpr does for a field
(e.g. a default Priority bundle with 5 values against ccpr's 4), a
ccpr value may map to a list of tracker values instead of one (e.g.
`critical: [Critical, Show-stopper]`); the proposal only ever offers
a single string per value. Reading accepts any listed tracker value,
but ccpr writes only the first one: `open: [Backlog, Parked, Blocked]`
always writes Backlog, also when `ccpr item ask` parks an item. Put the
value ccpr should write first.

**Part 4: one closing summary.** After the credentials are filed, the
proposal is settled and the one `ccpr config write --dry-run` of the
`write` step has run, show one summary, "I will write and commit this", and
ask for one explicit yes to it. The summary lists the answers of parts 1
and 2 (never a token value), for `youtrack` the type, state and priority
maps with the default guesses marked "to check", the binding line of the
credentials step (`binding <source> to <url> ...`) when credentials are
given, every `rebinding: <old> -> <new>` line of the credentials step (the
instance name was already filed under another URL), the unencrypted-token
warning line of the credentials step (a plain `http` URL), the diff of
`ccpr.config.yml` (on a reconfigure the diff against the current file) and
the setup paths the `commit` step will commit (`ccpr.config.yml`,
`.claude/settings.json`, `.gitignore`, `.ccpr-custom`,
`.claude/agent-memory` if anything is there by then; the engine commits `.ccpr-docs/project/stack.md`
and `.claude/rules/constitution.md` itself when their steps finish). Where
the credentials step ran, a rebinding or unencrypted-token line was already
answered with a yes before the credentials were filed. On the reconfigure
path that skips the credentials step, the binding, `rebinding:` and
unencrypted-token lines come from the `ccpr config write --dry-run` and are
shown in this summary; no yes is asked before the filing. That yes covers the one `ccpr config write` of the `write` step; no write
and no diff is confirmed again on its own.

Record the answers -- they become the `write` step's `--answers` file
(`ccpr.schema.config.SetupAnswers`), not free text carried in
conversation only.
