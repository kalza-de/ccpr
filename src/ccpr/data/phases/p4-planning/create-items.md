---
id: create-items
agent: orchestrator
inputs:
  - docs/project/plan.md
outputs:
  - docs/project/plan.md
---
Turn the proposals into work items and config with the human. Performed by
the orchestrator directly; subagents cannot talk to the human and must not
create work items or edit `ccpr.config.yml`.

1. Show the human the `## Backlog` and `## Order` proposal and the
   proposed `commands` of `## Setup`. Collect corrections (items dropped,
   merged, re-prioritised, another milestone, other commands) and confirm.
   Update `## Backlog`, `## Order` and `## Setup` in plan.md so they match
   what the human confirmed. Check every confirmed command: it runs
   without a shell (`shlex.split`, from the repository root), so it must be a single program with arguments -- no `&&`, `;`, pipes,
   redirects, `cd` or `VAR=value` prefixes -- and `tests` must be in the
   map. Send back anything else to be wrapped in a Makefile target or a
   script.
2. Commands, with the reconfigure flow of the `write` step of the `setup` phase. Build
   the answers file programmatically from `ccpr config show --json`, do
   not retype it. Stop and tell the human if `show` exits non-zero or
   reports `exists: false`. Otherwise copy `config.work_items` and
   `config.companion_level` exactly, add the FULL confirmed `commands` map
   (a given `commands` replaces the old one, so keep existing entries you
   want to keep) and nothing else. The answers file lives outside the
   repository. Run `ccpr config write --answers <file> --dry-run`: the
   diff must change `commands:` only -- anything else means stop and ask
   the human. Show the diff, and only after the human's explicit "yes" run
   it again without `--dry-run`.
3. Items, re-entrant: `ccpr runs --json` gives the epic id (the run's
   bound work item). `ccpr item list --json --epic <epic-id>` lists what
   exists; skip every confirmed item whose title already exists there.
   Create the rest with
   `ccpr item add --type story|task --title "<title>" --priority <priority> --parent <epic-id> --milestone "<milestone>" --body-file <file>`, where
   the scratch file holds the item's description and acceptance criteria
   from `## Backlog`.
   Afterwards run `ccpr item list --json --epic <epic-id>` again. Any
   child without a milestone (e.g. an existing item attached in P1) needs
   one: ask the human which, then
   `ccpr item set <id> --milestone "<name>"`.
4. Append `## Plan Decision` to `docs/project/plan.md`: what the human
   changed against the proposals (in their words), the verbatim output of
   `ccpr item list --epic <epic-id>` and of `ccpr config show`, each in a
   fenced block, so a reviewer without Bash can check them. Keep
   `## Open Questions` (add it with "none" if empty).
