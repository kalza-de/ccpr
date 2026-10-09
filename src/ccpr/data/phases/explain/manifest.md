---
id: explain
title: Explain
tags:
  - learning
team: []
inputs: []
outputs: []
steps:
  - explain
exit: []
read_only: true
---
# Explain phase

The orchestrator explains the requested code or concept to the user.
`read_only: true` adds the engine's `read-only` exit criterion, which
fails the gate if the working tree changes during the phase -- the
mechanical enforcement of "no changes to production code" for this
recipe. There are no further exit criteria: the recipe's
definition of done (the user confirming they understood) is the only
other thing this run checks.
