---
id: detect
agent: orchestrator
---
Find out what can be determined about the project without asking the
human anything. Performed by the orchestrator directly -- this phase
has no team and launches no subagent (the core pack, whose agents do not modify
project files, stays available).

1. Run `ccpr config detect --json` (`ccpr` is on the
   `PATH`) against the project root -- a local, network-free check of
   marker files (`pyproject.toml`, `package.json`, `go.mod`, ...), a
   bounded file-extension scan for languages without a marker (a plain
   project of `*.py` files) and the git remote URL. It never makes a
   network call itself.
2. Note what it found: detected languages/frameworks, a git host guess
   (or `unknown` if there's no remote or an unrecognised one),
   whether `docs/` is present, suggested test/lint commands, and
   whether this looks like a greenfield project (few/no commits, no
   recognised source markers or source files) or an existing one.

   `ccpr config detect` checks the first word of each suggested command
   without running it: first the project-local tool directories
   `.venv/bin`, `venv/bin`, `node_modules/.bin` and `vendor/bin`, in this
   order, then the `PATH`. A command found in a local directory is
   suggested with that relative path in place of the bare name (for example
   `.venv/bin/pytest -q`). A command it cannot find is left out of
   `suggested_commands` and listed under `command_gaps` with its reason;
   name each such command and its reason to the human. Only the first word
   is checked, so the inner command of an `sh -c` wrapper is not.

   A suggestion such as `.venv/bin/pytest -q` points into a tool directory
   of the project that git ignores and does not copy into a run's
   worktree; if a command uses such a path, the project needs
   `commands.setup` to create that directory in the worktree, otherwise
   the gate's command fails there. Name this to the human; it is not a
   question of its own.
3. Note whether `existing_config` is true -- if it is, this run is a
   **reconfigure**: the `write` step will show a diff against the
   current `ccpr.config.yml` rather than creating a brand-new file.
4. If `config_issues` is present, do not move on to `ask`: name each issue to the human and ask whether they repair `ccpr.config.yml` or remove it for a first write. When they have done it, run `ccpr config detect --json` again and redo steps 2 and 3 with its output; go on only when it reports no `config_issues`.
5. Summarise the findings for the human in one short paragraph before
   moving to `ask`. Don't ask about anything detection already
   answered confidently -- that's the whole point of running it first.
