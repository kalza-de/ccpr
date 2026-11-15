---
id: setup
title: Setup
tags:
  - setup
team:
  - system-architekt
inputs: []
outputs:
  - ccpr.config.yml
may_change:
  - ccpr.config.yml
  - .claude/rules/constitution.md
steps:
  - detect
  - ask
  - write
  - check
  - specialize/ask
  - specialize/facts
  - specialize/apply
  - constitution
  - commit
exit: []
---
# Setup phase

The orchestrator configures the project with the human: detect what it
can on its own, ask only what it can't, write `ccpr.config.yml`
through `ccpr config write`, verify the result, then commit the
setup so it reaches the teammates. Between the check and the commit,
the shared `specialize` steps ask the human about the stack, record it and
offer the agents stack rules for their project memory (see
the manifest of the `specialize` phase). Every step is the orchestrator's own
except `specialize/facts`, which the `system-architekt` runs: that is why
it is the phase's only team member. For a project without code and without
stated stack answers, `specialize/facts` records one line and finishes. The `constitution` step
then writes the project's rules with the human
(`.claude/rules/constitution.md`) (committed by `ccpr step done constitution`).

`exit: []` is deliberate: this phase has no criteria of its own,
because it's also the whole `project-setup` recipe -- every real
check (the config file exists, `ccpr config show`/the init self-test
are green, the human confirmed the summary, the setup is committed, the stack rules
were confirmed or declined, the constitution file exists) lives in the recipe's
`dod` instead, evaluated once after this phase's (trivially passing)
gate. See the `project-setup` recipe for why the definition of done
is shaped the way it is.
