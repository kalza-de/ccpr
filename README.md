# ccpr

ccpr is a process framework for Claude Code. Playbooks (a bugfix, a
tutor session, a full software project) define phases, teams of
subagents, exit criteria and a definition of done; a deterministic
engine computes the next step from a per-run state file, and hooks
enforce the rules. It is installed *into* a project as a git submodule
at `.ccpr/` and never writes to your Claude Code configuration. You
talk to Claude in natural language; a small `ccpr` CLI exists for
install/update and as an escape hatch.

## Install

`init` is not implemented yet — only `--version` and `--help` are
available today, so the second half of this command currently exits
with an error. The submodule step itself works already:

```sh
git submodule add <url> .ccpr && .ccpr/bin/ccpr init
```

## Requirements

- Python >= 3.10
- git

## Tests

```sh
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest
```
