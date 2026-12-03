---
id: write
agent: orchestrator
---
Turn the `ask` step's answers into `ccpr.config.yml`, through
`ccpr config write` -- never by hand-editing YAML. Performed by the
orchestrator directly.

1. Write the human's answers to a small YAML file matching
   `ccpr.schema.config.SetupAnswers`, created outside the repo (the
   system temp directory, e.g. `mktemp --suffix=.yml`): it is a scratch
   file and must never be committed. Only
   `work_items` and `companion_level` are required; the example below
   names every key -- drop what the `ask` step did not settle (an
   omitted key keeps the existing value on a reconfigure, an explicit
   empty list or mapping clears it; `work_items` is replaced as a whole,
   so restate its full block; for `youtrack` read item 6 first -- the file
   starts without the maps and gets them after the proposal):

   ```yaml
   # example values only, not defaults
   work_items:
     provider: youtrack            # or `files` (then no `youtrack:` block)
     youtrack:
       instance: tracker-1          # a name of your choosing; the host goes to youtrack_credentials
       project: CT
       type_map: {epic: Epic, story: Story, task: Task, bug: Bug}
       # ready: optional, a tracker state meaning "can be built without a human"
       # resolved: map it to a non-terminal "waiting for acceptance" state, optional
       state_map: {open: Open, ready: Ready, in-progress: In Progress, resolved: Verified, done: Done, wont-do: Won't fix}
       priority_map: {critical: [Critical, Show-stopper], high: Major, medium: Normal, low: Minor}
       milestone_mode: human       # or `engine`
       sprint_field: Sprints
       # milestone_field: Releases   # only when the project's field is not `Fix versions`
   companion_level: phase          # step | phase | exceptions
   project_type: service           # web-app | service | library | cli | mobile | other
   git_host: forgejo-gitea         # github | gitlab | forgejo-gitea | other | unknown
   project_key: CCPR               # optional: short key in sprint names (files provider)
   regulatory: []                  # shipped packs (gdpr, accessibility) or own packs in .ccpr-custom/regulatory/<name>.md
   commands:
     tests: pytest -q
     lint: ruff check .
   recipe_sources:
     - ../shared-recipes
   youtrack_credentials:           # goes to the user-local credentials file
     base_url: https://youtrack.example.com
     token_env: YOUTRACK_TOKEN     # or `token_file: <path>` -- exactly one
     login: your-login             # optional: your tracker login
     allow_insecure_http: false
   ```

   **Instance only.** The tracker is named by `instance: <name>` (letters,
   digits, `_` and `-`), and the host goes in the credentials answer:
   `youtrack_credentials` carries `base_url: <url>` next to its token
   source. `ccpr config write` files that host and token source under the
   name in the user-local credentials file and writes only the name into
   `ccpr.config.yml`. The answers file holds the host, so it stays outside
   the repo like any answers file.

   **No `base_url` in the config.** A `base_url` in the `youtrack` block is
   refused, and so is a user-local credentials file with an entry keyed by a
   URL: delete that entry, then write again with `instance`.

   A `git_host` or `project_key` needs `project_type` (given in the
   answers or already in the config); otherwise the write is rejected.
2. Once the answers are complete (for `youtrack` after item 6), run
   `ccpr config write --project <root> --answers <file> --dry-run` once.
   This shows a unified diff against any existing
   `ccpr.config.yml` (a reconfigure) or the full new content (a first
   write) without touching disk. A `command gaps:` block in this output
   names a command the config will not carry; put it into the closing
   summary.
3. Show the diff to the human inside the closing summary of the `ask`
   step (part 4) and get the one explicit yes there, not for the diff on
   its own. On a reconfigure the diff is the one against the current
   `ccpr.config.yml`, so the summary shows what changes. The binding line
   of the credentials step belongs in it too, with its `rebinding:` or
   unencrypted-token warning line when it printed one. For `youtrack` the
   summary also carries the type, state and priority maps, with the
   default guesses marked "to check".
4. Once the closing summary is confirmed, run the same command again
   without `--dry-run` to write it for real. A setup runs exactly one
   `ccpr config write` without `--dry-run`: this one; the credentials step
   and the proposal run no `ccpr config write` at all.
5. A validation error (invalid answers, an unknown regulatory pack)
   exits non-zero and writes nothing. Fix the answers file and retry
   -- never patch `ccpr.config.yml` directly to work around it. The
   answers file is kept for the retry.
6. **`youtrack` files the credentials and proposes the maps before the one
   write.** The type/state/priority maps come from the tracker, which only
   `ccpr config` may talk to with the token. `ccpr config credentials` files
   the token source and writes no `ccpr.config.yml`, so the maps and the
   credentials are settled before the dry-run of item 2, and
   `ccpr config write` runs only once. There is one closing summary and one
   yes: none of a to c is a summary or a second yes, and besides the gaps of
   b, the only question before the closing summary is the one in a.
   If `ccpr config show` already lists all three maps and the
   tracker and project are unchanged, restate those maps in the answers
   and skip a to c: a write without them would drop them, since
   `work_items` is replaced as a whole. On that path no credentials step
   runs: if the answers still carry `youtrack_credentials`, the one real
   `ccpr config write` files them, and the binding line, any `rebinding:`
   line and the unencrypted-token warning come from the
   `ccpr config write --dry-run` of item 2 and go into the closing summary,
   whose one yes covers them; no yes is asked before the filing.
   a. Write the answers without the maps (maps are optional in the
      schema), with `youtrack_credentials` (its `base_url` too). Run
      `ccpr config credentials --project <root> --answers <file> --dry-run`.
      It prints the binding line, a `rebinding:` line when the name is
      filed under another URL and the unencrypted-token warning for a plain
      `http` URL, and files nothing. Only when the dry run shows a
      `rebinding:` line or the unencrypted-token warning, show those lines
      to the human and ask for a yes before filing. On a no nothing is filed
      and the setup stops. Otherwise, and after the yes, run
      `ccpr config credentials --project <root> --answers <file>` at once.
      Its binding line goes into the closing summary. If it exits non-zero,
      nothing is filed: fix the answers file and run it again.
   b. Run `ccpr config propose-mappings --project <root> --answers <file>`.
      It reads `work_items.youtrack` from the answers file, so no
      `ccpr.config.yml` is needed, prints which token source it uses for
      which host on stderr, and prints a proposal (ASCII name matches
      ignoring case, hyphen, space and underscore, plus marked default
      guesses; an unmatched ccpr value is left out). Ask the human only
      about its gaps (part 3 of the `ask` step);
      `milestone_mode` was asked in part 1, restate it in the answers.
      The default guesses are not asked: they stay in the maps and are
      marked "to check" in the closing summary.
   c. Add the confirmed maps to the same answers file (restate the whole
      `work_items` block, it is replaced as a whole), drop
      `youtrack_credentials` (the filed entry stays untouched when the
      answers omit it), then continue with item 2.
7. **Permission mode.** After the write is done, apply the `ask` step's
   permission-mode answer: `ccpr config permission-mode <acceptEdits|auto>`
   for `accept edits` (`acceptEdits`) or `auto`. On `no change` nothing is
   run. The command writes only the project's
   `.claude/settings.local.json`; it is a human-only action, so Claude
   Code asks the human to confirm it. Headless, nothing is run.
8. **Delete the answers file.** The orchestrator deletes the answers file;
   the engine deletes nothing. It deletes it after the one real
   `ccpr config write` succeeded. It also deletes it when the human answers
   no to the closing summary. It also deletes it when the setup stops
   without a write, including a no to the question in item 6 a. After a
   validation error (item 5) it keeps the file for the retry.
   A no to the closing summary does not undo the credentials that
   `ccpr config credentials` already filed: they stay filed, and the
   orchestrator tells the human so.
