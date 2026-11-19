---
id: deploy-staging
agent: devops
inputs:
  - .ccpr-docs/releases/{run}-prepare.md
outputs:
  - .ccpr-docs/releases/{run}-deploy.md
constraints:
  - "Deploy the project's own way, as the repository and its documentation describe it; do not introduce a new tool or pipeline for this release."
  - "Deploy only to staging, where the project has one; never to production in this step, whatever the plan says."
  - "If a smoke test fails on staging, roll back as the rollback plan in .ccpr-docs/releases/<run>-prepare.md says, and record the failure and the rollback in `## Status`."
  - "Never write a secret value, token, or internal host name, address or URL into the log: name them by role (for example 'the production host'), not by what they are."
  - "Do not push, do not run engine transitions and do not change work items or the milestone."
  - "Do not create or push the version tag: where the project's own way starts with a tag, the human or the project's pipeline creates and pushes it, and you take the deployment from there."
  - "Write only the sections named below; `deploy-production` adds `## Production` and `## Status`, `second-opinion` adds `## Second Opinion`."
---
Deploy the release to staging and write `.ccpr-docs/releases/<run>-deploy.md` (the run id is
`ccpr status --json`'s `run` field).

1. Read `.ccpr-docs/releases/<run>-prepare.md`: the version tag, the checklist and the
   rollback plan. Stop and say so if the rollback plan is missing.
2. Where the project has a staging environment, deploy there step by step.
   Write each step into the log right after you did it, with what you ran and
   what it printed (shortened). Then run the smoke tests: the few checks that
   show the new version serves its main paths. Record each with its result.
3. Where the project has no staging environment, deploy nothing. Write down the
   steps you will run in production and the smoke tests you will run after them.
4. Write the document:

   ```markdown
   # Deployment: <milestone>

   ## Staging
   [Numbered steps, in the order done, each with what you ran and what it
   printed (shortened). Then one line per smoke test: what it checks, the
   result, `green` or `red`. Where the project has no staging environment:
   `not applicable: <reason>`, then the numbered production steps and the
   smoke tests you will run.]
   ```

   After a failed smoke test also add `## Status`: `rolled back`, what failed
   and what the rollback restored.
5. Stop here. Production is not deployed in this step: the orchestrator puts
   the log in front of the human next and asks for the go-ahead.
