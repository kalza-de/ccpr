---
id: go-ahead
agent: orchestrator
inputs:
  - .ccpr-docs/releases/{run}-deploy.md
constraints:
  - "Ask the human in the main session through the interactive selection, with `## Staging` of .ccpr-docs/releases/<run>-deploy.md in front of them; a subagent does not ask."
  - "Only an explicit go counts: any other answer is no go."
  - "Put the go into the `deploy-production` briefing only when the human gave it after reading the staging log."
---
Ask the human for the go to deploy to production. Performed by the orchestrator directly.

1. Read `## Staging` of `.ccpr-docs/releases/<run>-deploy.md`, and `## Status` if it
   is there.
2. If staging failed (a red smoke test, or `## Status` says `rolled back`), do
   not ask: tell the human what failed, mark this step done and brief
   `deploy-production` without a go, so that it deploys nothing.
3. Otherwise show the human `## Staging`: what was run, each smoke test and its
   result, and, where the project has no staging environment, the production
   steps `devops` will run. Ask whether `devops` may deploy to production.
4. With the go, mark this step done and put into the `deploy-production`
   briefing that the human gave the go after reading the staging log.
5. Without the go, leave this step open and tell the human that the run waits:
   the human can give the go later or end the run.
