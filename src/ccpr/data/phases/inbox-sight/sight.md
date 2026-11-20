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
   type, priority and, for a deferred one, priority `low`.
   For a work item also propose an epic and a milestone, or `none` for either.
   The orchestrator chooses them itself, not `project-planner`,
   which has no shell and cuts only title, type and priority.
   It reads the open epics from `ccpr item list --json`
   (`fields.type` is `epic`, `fields.state` is not `done` or `wont-do`)
   and the unreleased milestones from `ccpr milestone list --json` (`released` is false).
   With no open epic and no unreleased milestone it proposes `none` for both and asks nothing about them.
   For a constitution rule propose the sentence (one sentence, at most 200
   characters, checkable by reading a diff or a commit message) and whether it
   is a Must or Should rule: a rule is what the project decides on top of the law
   (see the `constitution` step of the `setup` phase), not a legal regime and not a
   one-off fix. Read `.claude/rules/constitution.md` and the package's
   `src/ccpr/data/baseline/rules.md` first so a rule that
   exists already is not proposed again. A rule that only repeats a baseline rule
   is not proposed as a constitution rule; the entry is proposed as rejected with
   the reason "the baseline covers it". If it has a filter rule for
   findings about what an agent could do, judge each such entry against it
   first; one that fails it is proposed as rejected with one sentence, not
   as a work item.
3. Ask `security-master` about every entry of kind `security` or severity
   `high`: is it real, and how urgent. Ask `project-planner` to cut the
   work items (title, type, priority) for the entries proposed as one.
   Their answers adjust the proposal; they do not settle it.
