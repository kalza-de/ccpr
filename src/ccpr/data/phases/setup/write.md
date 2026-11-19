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
   so restate its full block; for `youtrack` read item 2 first -- the
   first answers file has no maps, a second write adds them):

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
   regulatory: []                  # pack names from src/ccpr/data/regulatory/*.md: gdpr, accessibility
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
2. Run `ccpr config write --project <root> --answers <file> --dry-run`
   first. This shows a unified diff against any existing
   `ccpr.config.yml` (a reconfigure) or the full new content (a first
   write) without touching disk.
3. Show the diff to the human inside the closing summary of the `ask`
   step (part 4) and get the one explicit yes there, not for the diff on
   its own. On a reconfigure the diff is the one against the current
   `ccpr.config.yml`, so the summary shows what changes. The `rebinding:`
   and unencrypted-token warning lines of the dry-run belong in it too.
4. Once the closing summary is confirmed, run the same command again
   without `--dry-run` to write it for real.
5. A validation error (invalid answers, an unknown regulatory pack)
   exits non-zero and writes nothing. Fix the answers file and retry
   -- never patch `ccpr.config.yml` directly to work around it.
6. **`youtrack` needs two writes.** The type/state/priority maps come
   from the tracker, which only `ccpr config` may talk to with the
   token. Every `ccpr config write` below still runs `--dry-run` first
   and shows its diff, plus the binding line when credentials are given.
   The closing summary is shown and confirmed once, after the dry-run of
   the first write (a); the second write (c) shows its dry-run diff and
   is not confirmed again. If `ccpr config show` already lists all three maps and the
   tracker and project are unchanged, restate those maps in the answers
   and skip a-c: a write without them would drop them, since
   `work_items` is replaced as a whole.
   a. Write the answers without the maps (maps are optional in the
      schema), with `youtrack_credentials` (its `base_url` too), through
      steps 2-4.
   b. Run `ccpr config propose-mappings --project <root>`. It reads
      `work_items.youtrack` from the written config, prints which token
      source it uses for which host on stderr, and prints a proposal
      (ASCII name matches ignoring case, hyphen, space and underscore,
      plus marked default guesses; an unmatched ccpr value is left out). Ask the human only about its gaps (part 3 of the `ask` step);
      `milestone_mode` was asked in part 1, restate it in the answers.
      The default guesses are not asked: they stay in the maps and are
      named as "to check" when the dry-run of the second write is shown.
   c. Add the confirmed maps to the same answers file (restate the whole
      `work_items` block, it is replaced as a whole), drop
      `youtrack_credentials` (the filed entry stays untouched when the
      answers omit it) and write again through steps 2-4.
7. **Permission mode.** After the write is done, apply the `ask` step's
   permission-mode answer: `ccpr config permission-mode <acceptEdits|auto>`
   for `accept edits` (`acceptEdits`) or `auto`. On `no change` nothing is
   run. The command writes only the project's
   `.claude/settings.local.json`; it is a human-only action, so Claude
   Code asks the human to confirm it. Headless, nothing is run.
