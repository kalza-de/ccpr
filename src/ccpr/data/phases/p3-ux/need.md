---
id: need
agent: orchestrator
inputs:
  - .ccpr-docs/project/concept.md
outputs:
  - .ccpr-docs/project/ux.md
---
Find out whether the project has a user interface. Performed by the
orchestrator directly; never decide it yourself.

1. Show the human the features and journeys of `.ccpr-docs/project/concept.md`
   in a few lines and ask: does this project have a user interface (web,
   mobile, desktop, terminal UI -- any interactive interface counts)? A
   library, a background service or a non-interactive CLI has none.
2. Create `.ccpr-docs/project/ux.md` with the heading `# UX` and a `## Decision`
   section. Its first word is `ui` or `no-ui`, followed by the human's reason
   in their own words. Before you write the section, replace each secret value and each piece of personal data in the reason by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
3. Mark this step done with `ccpr step done need`.

No outcome is recorded: both cases continue with the next step.
