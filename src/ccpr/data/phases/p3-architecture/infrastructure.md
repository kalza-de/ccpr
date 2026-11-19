---
id: infrastructure
agent: devops
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/architecture.md
constraints:
  - "Add only the `## Infrastructure` section; keep the others untouched. Open questions of your own go into the existing `## Open Questions` section."
  - "Self-hosted and simple unless discovery.md or concept.md state a different hosting or budget constraint; a managed service needs a written reason."
  - "Do not invent prices. Give a rough range with its assumptions, or write it as an open question."
---
Add an `## Infrastructure` section to `.ccpr-docs/project/architecture.md`
covering:

- hosting and runtime for each component;
- the CI/CD pipeline (build, test, deploy), consistent with the test
  strategy;
- environments (e.g. local, staging, production) and how they differ;
- monitoring and logging;
- rough running costs with the assumptions behind them.
