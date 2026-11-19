---
id: release-deploy
title: Release deployment
tags:
  - release
team:
  - devops
  - qa-tester
inputs:
  - .ccpr-docs/releases/{run}-prepare.md
outputs:
  - .ccpr-docs/releases/{run}-deploy.md
steps:
  - deploy-staging
  - go-ahead
  - deploy-production
  - second-opinion
exit:
  - type: artifact
    path: .ccpr-docs/releases/{run}-deploy.md
    sections:
      - Staging
      - Production
      - Status
      - Second Opinion
  - type: review
    by: qa-tester
    check: >-
      judging by .ccpr-docs/releases/{run}-deploy.md and the rollback plan of
      .ccpr-docs/releases/{run}-prepare.md, the deployment succeeded, every smoke
      test is green, and a rollback plan is present, and no secret value,
      token or internal host name, address or URL appears in the log; a
      deployment that was rolled back, or a smoke test that failed, does not
      pass
    fresh: true
  - type: manual
    check: "The human confirmed the go-live of this release"
---
# Release deployment phase

Deploys the release the project's own way and records what happened.
Production is deployed only after the human's go-ahead.

## Who does what

- `deploy-staging` (`devops`) deploys to staging where the project has a
  staging environment, runs the smoke tests there and starts the log. Where the
  project has none, it deploys nothing and writes down the production steps. It
  never deploys to production.
- `go-ahead` (the orchestrator, in the main session, never a subagent) puts
  `## Staging` of the log in front of the human and asks for the go to deploy
  to production.
- `deploy-production` (`devops`) deploys to production, runs the smoke tests
  and completes the log, only when its briefing says the human gave the go
  after reading the staging log.
- `second-opinion` (`qa-tester`, no shell) reads the log and says whether it
  supports the claim that the deployment worked.

## No production deploy without the human's go-ahead

`go-ahead` is where the human is asked. With the go, the orchestrator marks the
step done and puts into the `deploy-production` briefing that the human gave
it after reading the staging log. Without the go, `go-ahead` stays open and the
run waits: the human can give the go later or end the run. If staging failed (a
red smoke test or a rollback), the orchestrator does not ask: it tells the
human, marks `go-ahead` done and briefs `deploy-production` without a go, so
`devops` stops and deploys nothing.

## No go-live without a successful deployment and a rollback plan

`exit[1]` fails when the deployment did not succeed, a smoke test is not green,
the rollback plan of `.ccpr-docs/releases/{run}-prepare.md` is missing, or the log
holds a secret value, token or internal host name, address or URL.
`exit[2]` is the human's own confirmation of the go-live, judged with
`ccpr gate-manual` together with the other verdicts. It confirms the result
after the production deploy; the go before it is the `go-ahead` step.

## A failed deployment

There is no mechanism of its own for it. A failed deployment, rolled back,
makes `exit[1]` fail, and that is an ordinary failed gate attempt. A staging
smoke test that fails ends the same way: nothing goes to production, and the
gate fails because `## Production` is missing. `devops` then fixes the cause or
redeploys outside any step and updates the log, and the gate runs again with a
fresh judge. A redeploy to production needs the human's go again. The third
failed attempt in a row opens a decision: `retry`, `pass-with-conditions` or
`abort`. A failed deployment is `retry` or `abort`; `pass-with-conditions`
would go live without a successful deployment.

## Judge: `exit[1]` needs `fresh: true`

`qa-tester` is on the team (it gave the second opinion), so it may judge only
as a new instance, reading the committed log.
