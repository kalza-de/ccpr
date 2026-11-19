---
id: deploy-production
agent: devops
inputs:
  - .ccpr-docs/releases/{run}-prepare.md
  - .ccpr-docs/releases/{run}-deploy.md
outputs:
  - .ccpr-docs/releases/{run}-deploy.md
constraints:
  - "Deploy to production only when your briefing says the human gave the go after reading the staging log; without it, stop and say so."
  - "Deploy the project's own way, as the repository and its documentation describe it; do not introduce a new tool or pipeline for this release."
  - "If a smoke test fails, roll back as the rollback plan in .ccpr-docs/releases/<run>-prepare.md says, and record the failure and the rollback in `## Status`."
  - "Never write a secret value, token, or internal host name, address or URL into the log: name them by role (for example 'the production host'), not by what they are."
  - "Do not push, do not run engine transitions and do not change work items or the milestone."
  - "Do not create or push the version tag: where the project's own way starts with a tag, the human or the project's pipeline creates and pushes it, and you take the deployment from there."
  - "Add only `## Production` and `## Status`; keep `## Staging` untouched."
---
Deploy the release to production and complete `.ccpr-docs/releases/<run>-deploy.md` (the run id is
`ccpr status --json`'s `run` field).

1. Read `## Staging` of the log and the rollback plan of
   `.ccpr-docs/releases/<run>-prepare.md`. Stop and say so if the rollback plan is
   missing.
2. Deploy step by step. Write each step into the log right after you did it,
   with what you ran and what it printed (shortened).
3. Run the smoke tests: the few checks that show the new version serves its
   main paths. Record each with its result.
4. Add the sections:

   ```markdown
   ## Production
   [Numbered steps, in the order done, each with what you ran and what it
   printed (shortened). Then one line per smoke test: what it checks, the
   result, `green` or `red`.]

   ## Status
   [`deployed` or `rolled back`, the version now running, and for a failure
   what failed and what the rollback restored.]
   ```

The `second-opinion` step adds `## Second Opinion`; leave it out here.
