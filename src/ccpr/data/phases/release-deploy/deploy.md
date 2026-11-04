---
id: deploy
agent: devops
inputs:
  - docs/releases/{run}-prepare.md
outputs:
  - docs/releases/{run}-deploy.md
constraints:
  - "Deploy the project's own way, as the repository and its documentation describe it; do not introduce a new tool or pipeline for this release."
  - "Where the project has a staging environment, deploy there and run the smoke tests before production."
  - "If a smoke test fails, roll back as the rollback plan in docs/releases/<run>-prepare.md says, and record the failure and the rollback in `## Status`."
  - "Never write a secret value, token, or internal host name, address or URL into the log: name them by role (for example 'the production host'), not by what they are."
  - "Do not push, do not run engine transitions and do not change work items or the milestone."
---
Deploy the release and write `docs/releases/<run>-deploy.md` (the run id is
`ccpr status --json`'s `run` field).

1. Read `docs/releases/<run>-prepare.md`: the version tag, the checklist and the
   rollback plan. Stop and say so if the rollback plan is missing.
2. Deploy step by step. Write each step into the log right after you did it,
   with what you ran and what it printed (shortened).
3. Run the smoke tests: the few checks that show the new version serves its
   main paths. Record each with its result.
4. Write the document:

   ```markdown
   # Deployment: <milestone>

   ## Deployment Steps
   [Numbered, in the order done, per environment (staging first where one exists).]

   ## Smoke Tests
   [One line per test: what it checks, the result, `green` or `red`.]

   ## Status
   [`deployed` or `rolled back`, the version now running, and for a failure
   what failed and what the rollback restored.]
   ```

The `second-opinion` step adds `## Second Opinion`; leave it out here.
