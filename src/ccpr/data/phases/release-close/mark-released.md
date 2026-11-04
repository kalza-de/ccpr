---
id: mark-released
agent: orchestrator
constraints:
  - "Run `ccpr milestone release <name>` in the main session; a subagent does not run it."
  - "With a tracker whose `milestone_mode` is `human`, the command refuses: ask the human to mark the version released in the tracker, then gate."
---
Mark the run's milestone released. Performed by the orchestrator directly.

1. Take the milestone from this run's entry in `ccpr runs --json`.
2. Run `ccpr milestone release <name>`. Exit 1 means it refused, and it says
   why: an unknown milestone, one already released, or a tracker in
   `milestone_mode: human`.
3. For a refusal by `milestone_mode: human`, ask the human to mark the version
   released in the tracker and wait for their word.
4. Check with `ccpr milestone list` that the milestone shows `[released]`.
