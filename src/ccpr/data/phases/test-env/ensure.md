---
id: ensure
agent: devops
inputs: []
outputs:
  - .ccpr-docs/test-env/{run}-test-env.md
constraints:
  - "Do not edit ccpr.config.yml: propose the `tests` command (and a `setup` command if the environment needs one) in the record file; the `configure` step applies them with the human."
  - "Each proposed command runs without a shell: a single program with arguments, from the repository root. No `&&`, `;`, pipes, redirects, `cd` or `VAR=value` prefixes; if more is needed, wrap it in a Makefile target or a script (`make test`, `./scripts/test.sh`)."
  - "Commit your setup work (Conventional Commits): stage only the files you created or changed, by explicit path (`git add <paths>`, never `git add -A` or `git add .`), check `git status` before committing, and never include `.ccpr-state/`. In a run with a worktree use `git -C <worktree> ...`."
  - "Leave only git-ignored output in the worktree: any other new file makes the definition of done fail at its `landed` check."
  - "Never ask the human to skip the test environment: without a runnable test suite the phase cannot pass."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Find out whether the project can run its tests, and make it able to when it
cannot. The run id is `ccpr status --json`'s `run` field.

1. Take the command to check: `commands.tests` of `ccpr config show --json`.
   A P4 run without one takes the `tests` command proposed in `## Setup` of
   `.ccpr-docs/project/plan.md`.
2. Run it from the repository root. In a run with a worktree (`ccpr status
   --json` has a `worktree` field) run it there, in a subshell,
   `(cd <worktree> && <tests command>)`, so the session stays in the main
   checkout. Run it in the foreground with a tool timeout that covers the whole suite
   with headroom (the maximum the tool allows); never start it in the
   background and wait for it. Note the timeout you used, its exit code and
   the last lines of its output.
   A timeout is when the tool reports that the command hit its time limit
   (timed out, or was stopped at the limit) and the suite printed no final
   summary of its own. A suite that ended with its own non-zero exit code and
   summary is not a timeout. When in doubt between a timeout and a red suite,
   treat it as a timeout.
3. Sort the result:
   - It exits 0: the test environment is **present**. Set up nothing.
   - It ran tests and some failed: the environment is **present, red before
     the fix**. Set up nothing, keep the failing summary (the names of the
     failed tests and their count) and finish this step. A red suite is the
     reason for the run, not a missing environment; the exit criterion of the
     phase still needs it green.
   - There is no `tests` command, the command is not found, there is no
     runner, or nothing was collected (pytest exits 5 without tests, jest
     exits 1 without `--passWithNoTests`): **set up** the environment, see
     step 4.
   - The run hit the tool timeout: the environment is **present, timed
     out**. A timeout is not a failing suite and is never recorded as
     `present, red before the fix`. Set up nothing and finish this step.
   - Any other outcome (a collection or import error, a usage
     error such as pytest exit 2 or 4) sets up nothing: it is recorded as
     **present, red before the fix** with the summary of the output, and the
     step finishes.
4. Set up: layout, test runner and one real smoke test that runs and passes,
   for the stack of `.ccpr-docs/project/architecture.md` when the project has it.
   Do not rely on an empty suite. Touch only what testing needs (runner,
   its configuration, the smoke test), nothing else. Run the proposed
   `tests` command exactly as you will propose it, from the repository root
   (in the worktree for a run with one), and record its exit code. It must
   exit 0.
5. Write the record file `.ccpr-docs/test-env/<run>-test-env.md` in the main
   checkout, also for a run with a worktree. Headings and content:
   - `## Status`: exactly one of `present`, `present, red before the fix`,
     `present, timed out` or `set up`.
   - `## Commands`: one line per command, `` - `<name>`: `<command>` (exit
     <code>) ``, `tests` always in it; for `set up` these are the PROPOSED
     commands, otherwise the configured `tests` command.
   - `## Failing summary`: only for `present, red before the fix`, the
     failing tests from step 3 in a fenced block.
   - `## Timeout`: only for `present, timed out`, the timeout used and the
     last lines of the output in a fenced block.
