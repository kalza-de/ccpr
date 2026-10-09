---
id: sight
agent: orchestrator
constraints:
  - "Propose only. Never resolve an entry, create a work item or write a constitution rule in this step."
  - "Targets are exactly: work item, instinct, constitution rule, rejected. No immediate fix: a fix becomes a bug item that goes through the bugfix recipe. Deferring is a work item with low priority."
---
Group the open entries and propose a target for each. Performed by the
orchestrator; the proposal is input for the human's decision, not a
decision.

1. Group entries that belong together (same location, same cause).
2. Propose per entry one target -- work item, instinct, constitution
   rule or rejected -- with a one-line reason. For a work item also propose
   type, priority and, for a deferred one, priority `low`. For a constitution
   rule propose the sentence (one sentence, at most 200 characters,
   checkable by reading a diff or a commit message) and whether it is a
   Must or Should rule: a rule is what the project decides on top of the law
   (see `phases/setup/constitution.md`), not a legal regime and not a
   one-off fix. Read `.claude/rules/constitution.md` first so a rule that
   exists already is not proposed again. If it has a filter rule for
   findings about what an agent could do, judge each such entry against it
   first; one that fails it is proposed as rejected with one sentence, not
   as a work item.
3. Ask `security-master` about every entry of kind `security` or severity
   `high`: is it real, and how urgent. Ask `project-planner` to cut the
   work items (title, type, priority) for the entries proposed as one.
   Their answers adjust the proposal; they do not settle it.
