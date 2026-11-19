---
id: design
agent: ux-designer
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/ux.md
outputs:
  - .ccpr-docs/project/ux.md
constraints:
  - "Add only your sections; keep `## Decision` untouched."
  - "Do not invent requirements. Anything unknown goes into a line starting `Open question:` inside the relevant section."
---
Read `## Decision` in `.ccpr-docs/project/ux.md` and branch on its first word.

**If `ui`**, add these sections:

- `## User Flows`: one flow per MVP journey of the concept, step by step,
  including the error and empty states that matter.
- `## Screens`: each screen as a textual wireframe (layout, elements,
  actions) and the navigation between screens.
- `## Accessibility`: keyboard operation, screen reader support, contrast,
  and the WCAG level aimed for.
- `## Dark Mode`: how it is supported (theme switching, colors, images).

**If `no-ui`**, add the same four sections and write only
"not applicable -- no user interface (see Decision)" under each. Then stop.
