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
3. Note whether `existing_config` is true -- if it is, this run is a
   **reconfigure**: the `write` step will show a diff against the
   current `ccpr.config.yml` rather than creating a brand-new file.
4. If `config_issues` is present, do not move on to `ask`: name each issue to the human and ask whether they repair `ccpr.config.yml` or remove it for a first write. When they have done it, run `ccpr config detect --json` again and redo steps 2 and 3 with its output; go on only when it reports no `config_issues`.
5. Summarise the findings for the human in one short paragraph before
   moving to `ask`. Don't ask about anything detection already
   answered confidently -- that's the whole point of running it first.
