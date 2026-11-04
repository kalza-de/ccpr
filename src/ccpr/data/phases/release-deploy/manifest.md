---
id: release-deploy
title: Release deployment
tags:
  - release
team:
  - devops
  - qa-tester
inputs:
  - docs/releases/{run}-prepare.md
outputs:
  - docs/releases/{run}-deploy.md
steps:
  - deploy
  - second-opinion
exit:
  - type: artifact
    path: docs/releases/{run}-deploy.md
    sections:
      - Deployment Steps
      - Smoke Tests
      - Status
      - Second Opinion
  - type: review
    by: qa-tester
    check: >-
      judging by docs/releases/{run}-deploy.md and the rollback plan of
      docs/releases/{run}-prepare.md, the deployment succeeded, every smoke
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

## Who does what

- `deploy` (`devops`) deploys, runs the smoke tests and writes the log. It
  deploys to staging first where the project has a staging environment.
- `second-opinion` (`qa-tester`, no shell) reads the log and says whether it
  supports the claim that the deployment worked.

## No go-live without a successful deployment and a rollback plan

`exit[1]` fails when the deployment did not succeed, a smoke test is not green,
the rollback plan of `docs/releases/{run}-prepare.md` is missing, or the log
holds a secret value, token or internal host name, address or URL.
`exit[2]` is the human's own confirmation of the go-live, judged with
`ccpr gate-manual` together with the other verdicts.

## A failed deployment

There is no mechanism of its own for it. A failed deployment, rolled back,
makes `exit[1]` fail, and that is an ordinary failed gate attempt. `devops`
then fixes the cause or redeploys outside any step and updates the log, and the
gate runs again with a fresh judge. The third failed attempt in a row opens a
decision: `retry`, `pass-with-conditions` or `abort`. A failed deployment is
`retry` or `abort`; `pass-with-conditions` would go live without a successful
deployment.

## Judge: `exit[1]` needs `fresh: true`

`qa-tester` is on the team (it gave the second opinion), so it may judge only
as a new instance, reading the committed log.
