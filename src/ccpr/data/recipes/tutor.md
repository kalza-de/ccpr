---
id: tutor
version: 1
title: Tutor
summary: Explain code or concepts; the user learns, nothing is shipped.
work_item:
  mode: none
phases:
  - use: explain
    team: []
dod:
  - type: manual
    check: "User confirms the concept is understood"
---
# Tutor recipe

A tutoring session: the user wants to understand something -- a piece
of code, a concept, a design decision -- not have it changed. There is
exactly one phase and no phase team (the core pack, helpers that do not
modify project files, is always available): the orchestrator (the main Claude
Code session) explains directly.

## Rules

- **Explain before solving.** If the user's real goal turns out to be
  a change, say so and recommend the right recipe (e.g. a bugfix or
  a feature recipe) instead of quietly starting to edit.
- **No changes to production code.** The `explain` phase is
  `read_only: true` -- the gate checks the working tree is unchanged.
  This recipe only ever reads.
- **No phase team.** The core pack (helpers that do not modify project files) is always
  available, but the orchestrator itself does the explaining and, if it
  notices something out of scope along the way, files that finding to
  the inbox itself -- no helper does either job.
