---
id: ask
agent: orchestrator
---
Ask the human only what the `detect` step could not determine.
Performed by the orchestrator directly.

Ask about, in one focused round rather than one message per field:

1. **Project type** -- one of `web-app`, `service`, `library`, `cli`,
   `mobile`, `other`. Detection never guesses this.
2. **Work-item provider** -- `files` (a local
   `.ccpr-state/workitems/` directory, nothing to configure) or
   `youtrack` (its base URL -- or, when the config is committed to a
   public repository and must not name the host, an instance name of
   the human's choosing, with the base URL then going only to the
   user-local credentials file -- and project key -- either the short name
   shown in the tracker's UI, e.g. `CT`, or the internal id, e.g.
   `0-7`; `YouTrackWorkItemProvider` resolves whichever form is missing
   from whichever one is given, see `_resolve_project_ids()`). For
   `youtrack`, also ask
   how the token is supplied: an environment variable name (recorded
   as `token_env`), or a path to a file holding it (`token_file`).
   **Never** ask for or record the token value itself -- it must never
   appear in `ccpr.config.yml` or in this conversation;
   `ccpr.schema.config.SetupAnswers` rejects a raw `token` field
   outright if one slips in anyway. Since IC-45, the token source
   itself doesn't go into `ccpr.config.yml` either: record it as the
   answers file's `youtrack_credentials` field, which `ccpr config
   write` sends to the user-local credentials file instead (see
   `ccpr.credentials` and this recipe's own "Rules" section below) --
   the repo config holds `base_url` (or `instance`), `project`, the maps,
   `milestone_mode` and `sprint_field`, never the token source.

   Since IC-58, `youtrack` also needs a complete `type_map`/
   `state_map`/`priority_map` (ccpr value -> tracker value) before the
   provider will construct at all -- `YouTrackWorkItemProvider` refuses
   an incomplete one loudly rather than guessing. `state_map` may
   leave `ready` out: it is only needed once `ccpr item set --state
   ready` is used (setting it without a mapping fails with a hint),
   which the sprint flow's `start` step does for every confirmed item,
   so map it before the first sprint; reading and every other state
   work without it. `resolved` may be left out
   only until the sprint runner is used: `ccpr sprint run` refuses to start
   unless `open`, `in-progress`, `resolved` and `done` are all mapped, and
   `ccpr item set --state resolved` needs it too. The maps are gathered
   after the first write, so the token never passes through this
   conversation: the `write` step runs `ccpr config propose-mappings`
   (it resolves the token itself from the user-local credentials file)
   and writes again with the confirmed maps. Here, record
   `base_url` (or `instance` plus the base URL for the credentials
   file), `project`, the token source and `milestone_mode` (asked
   below); the maps wait for that proposal, which is
   presented for confirmation instead of asking the human to type out
   all fourteen values by hand. It matches tracker names to ccpr values
   by an ASCII case-insensitive exact name; a ccpr value with no match
   is left out, not guessed (`ready` is proposed on an exact name match; `resolved` is never proposed: map it on
   purpose to a non-terminal "waiting for acceptance" tracker state, not
   to a tracker state called Resolved that closes the issue), so ask directly about any tracker value it
   did not place (it lists them as `#` comment lines). A project lacking its Type, State or Priority field
   makes the command fail naming the field -- the tracker needs fixing
   first.

   If the tracker's bundle has more values than ccpr does for a field
   (e.g. a default Priority bundle with 5 values against ccpr's 4), a
   ccpr value may map to a list of tracker values instead of one (e.g.
   `critical: [Critical, Show-stopper]`); the proposal only ever offers
   a single string per value. Reading accepts any listed tracker value,
   but ccpr writes only the first one: `open: [Backlog, Parked, Blocked]`
   always writes Backlog, also when `ccpr item ask` parks an item. Put the
   value ccpr should write first. Also ask `milestone_mode`: `engine` (ccpr
   may create a new Fix version itself; needs project-admin rights) or
   `human` (ccpr only ever reads existing ones).
3. **Companion level** -- `step` (check in after every step), `phase`
   (check in at phase boundaries) or `exceptions` (check in only when
   something needs a decision). Explain briefly: this is unrelated to
   Claude Code's own plan mode -- ccpr sets a permission mode only on
   request, only per person and project, in
   `.claude/settings.local.json` (item 7), and whoever wants plan mode
   enables it in their own Claude Code settings, not through this config.
4. **Regulatory** -- e.g. GDPR, accessibility. Only pack names that
   `ccpr config write` can actually find under the ccpr checkout's
   `src/ccpr/data/regulatory/*.md` are accepted (that directory does not
   exist yet and is created with the first pack); say plainly if none
   are shipped yet rather than letting the human name one that will
   later fail the gate.
5. **Git host** -- only if `detect` reported `unknown` (no remote
   configured, or a URL it didn't recognise). A `git_host` (or
   `project_key`) answer needs `project_type`.
6. **Test/lint commands** -- confirm or correct `detect`'s
   suggestions; ask outright if it found none for this project's
   languages.
7. **Permission mode** -- the Claude Code permission mode for this
   project, for you only: `no change` (the default; Claude Code's own
   default mode stays), `accept edits` (`acceptEdits`) or `auto`
   (`auto`). It is not part of the answers file and never goes into
   `ccpr.config.yml` or the committed `.claude/settings.json`; the
   `write` step applies a choice through `ccpr config permission-mode`
   into `.claude/settings.local.json`. Headless, with no human to ask:
   `no change`, and the question is skipped.

Record the answers -- they become the `write` step's `--answers` file
(`ccpr.schema.config.SetupAnswers`), not free text carried in
conversation only.
