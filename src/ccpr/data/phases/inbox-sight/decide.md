---
id: decide
agent: orchestrator
---
The human decides per entry. Performed by the orchestrator; never decide
for the human.

1. Show the proposal entry by entry: id, summary, proposed target, reason.
   An entry with notes is shown with them, as `ccpr inbox` prints them under the entry.
   For a work item the proposal also shows its epic and its milestone, or `none`.
   An entry that failed the project's constitution filter rule for findings
   about what an agent could do is shown with the proposed target rejected
   and that rule as the reason; the human decides as for any other entry.
2. Ask for the decision on each one. Their word wins, whatever the
   proposal said; an entry they leave open stays open and keeps the gate
   from passing.
   They also decide a work item's epic and milestone, and may leave either empty.
   With no open epic and no unreleased milestone it asks nothing about them.
3. Note each decision (target; for a work item type, priority, epic and milestone, the last two possibly empty; for a
   constitution rule the sentence and whether it is a Must or Should rule,
   as the human worded it) so the next step carries out exactly that.
