---
id: knowledge-apply
title: Knowledge apply
tags:
  - knowledge
team: []
inputs: []
outputs:
  - .ccpr-docs/reviews/{run}-knowledge.md
steps:
  - propose
  - apply
exit:
  - type: artifact
    path: .ccpr-docs/reviews/{run}-knowledge.md
    sections:
      - Summary
      - Changes
      - Kept
      - Not checked
      - Constitution
      - Reported for later
  - type: unchanged
    paths:
      - .claude/rules/constitution.md
      - ccpr.config.yml
      - .ccpr-custom/
  - type: manual
    check: "The human decided every proposed change, or none was proposed"
---
# Knowledge apply phase

Shows the human the proposed changes (the full text of every change also goes to a file outside the project), writes the accepted ones and commits them, one commit per file. The orchestrator does all of it directly; the phase has no team.

## What it may change

Only what the human accepted, in these files: `.ccpr-docs/project/stack.md` (never its `## Stated` section), the rule files in `.claude/rules/` and its subdirectories except the constitution, and the `MEMORY.md` of the agents. The managed stack block of an agent is rewritten from `stack.md` only as its own numbered proposal that the human accepted. Text outside the block markers of a `MEMORY.md`, including retro instincts, stays as it is except where an accepted change names it. The `unchanged` criterion fails the gate if the constitution, `ccpr.config.yml` or `.ccpr-custom/` changes. The phase does not write to the tracker.

## What is accepted

A change is accepted only by a recorded answer of the human to the question for that change, its package or its file, and only the numbers that answer includes. No answer, or nothing selected, means no change. A free-text answer other than `all but` or `only` with numbers is asked again. Without a human to ask, the phase stops and writes nothing.

## Other open runs

A run with a worktree does not see the commits made here until `ccpr runs land` brings main into it. `propose` names those runs.
