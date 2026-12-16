---
id: plan
agent: project-planner
inputs:
  - .ccpr-docs/project/plan.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/sprint.md
constraints:
  - "Propose only open, ready or in-progress items that appear in the pasted `ccpr item list` output, by their id and title. Do not invent items or scope, and do not create or change work items; you have no shell."
  - "Respect the dependencies and order rationale of plan.md; keep the sprint small enough to finish."
  - "Name every dependency between the proposed items (`depends_on`) with the reason. A forgotten dependency is the main risk of an unattended build: the runner would build on something that is not there yet."
  - "Never invent answers. Unknowns become lines starting `Open question:`."
  - "Add only your sections; keep the others untouched."
---
Orchestrator, before delegating: read the epic id from `ccpr runs --json`
and paste the output of `ccpr item list --epic <epic-id>` (open, ready and
in-progress items; leave the finished ones out) into the briefing (the planner
has no shell), together with `plan.md`'s `## Order`. For every item whose body
has `## Open Questions` entries, paste those entries too (`ccpr item show <id>`);
`## Answered Questions` entries are history and are left out.
Items left over from an earlier sprint appear there with their state and
their questions; that is expected.

Agent: create `.ccpr-docs/project/sprint.md` with the heading `# Sprint` (overwrite the
file of an earlier sprint) and:

- `## Sprint Goal`: one or two sentences: what is usable or true at the end
  of this sprint that is not today.
- `## Proposal`: the items for this sprint: id, title, why it is in, and its
  acceptance criteria as the item states them. Do not promise an order: the
  build order is fixed only by `depends_on` and by priority (ties by id), so
  an order that matters has to be a dependency. For each
  item the ids it depends on and why (`depends_on`), or "no dependencies".
  Add the ids you leave out on purpose and why.
- `## Open Questions`: every proposed or left-out item that still has
  entries under `## Open Questions` in its ticket (not `## Answered Questions`), with the question
  verbatim, except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind), so the human can answer them before the sprint starts; an item
  with an unanswered question cannot be set `ready`. Plus your own
  `Open question:` lines.

The `start`, `build` and `close-stories` steps add `## Items`,
`## Implementation`, `## Review` and `## Sprint Decision`, and keep and
extend `## Open Questions`; leave them out here.
