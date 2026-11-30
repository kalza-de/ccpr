---
id: configure
agent: orchestrator
inputs:
  - .ccpr-docs/test-env/{run}-test-env.md
outputs: []
---
Put the commands the `ensure` step proposed into `ccpr.config.yml` with the
human. Performed by the orchestrator directly; subagents cannot talk to the
human and must not edit `ccpr.config.yml`.

1. Read the record file `.ccpr-docs/test-env/<run>-test-env.md` (the run id is
   `ccpr status --json`'s `run` field) and `ccpr config show --json`. The
   commands to compare are the record's `## Commands` and, in a P4 run, the
   `commands` proposed in `## Setup` of `.ccpr-docs/project/plan.md`. When none of
   them differs from `commands` of the config (always so for the status
   `present`, `present, red before the fix` or `present, timed out`, unless P4 proposes more),
   there is nothing to change: ask nothing and mark the step done.
   When the record and `plan.md` give a command under the same name, the record's
   command is the one in the map; name the differing `plan.md` command when you
   show the map.
2. Otherwise show the human the commands that differ. Collect corrections
   and confirm. Check every confirmed command: it runs without a shell
   (`shlex.split`, from the repository root), so it must be a single program
   with arguments -- no `&&`, `;`, pipes, redirects, `cd` or `VAR=value`
   prefixes -- and `tests` must be in the map. Send back anything else to be
   wrapped in a Makefile target or a script.
3. Commands, with the reconfigure flow of the `write` step of the `setup` phase. Build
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
