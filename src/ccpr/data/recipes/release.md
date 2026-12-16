---
id: release
version: 1
title: Release
summary: Ship one milestone by preparing it, deploying it and marking it released.
work_item:
  mode: none
milestone:
  mode: required
phases:
  - use: release-prepare
  - use: release-deploy
  - use: release-close
  - use: retro
---
# Release recipe

Ships one milestone (a version). A milestone collects work from several
runs of `software-project` and `bugfix`; this recipe takes the finished
milestone to the people who use it. Four phases: `release-prepare` checks
the milestone is done and gets release notes and a checklist ready,
`release-deploy` deploys and smoke-tests, `release-close` writes the
monitoring notes, marks the milestone released and removes the files of
closed runs, and `retro` closes the run out (the shipped library phase, see
the manifest of the `retro` phase).

## When to use it

Start it when every item of a milestone is finished and you want to ship the
version: `ccpr runs start release --milestone <name>`. It is started by hand;
nothing in another recipe starts it.

## Rules

- **The run belongs to a milestone, not to a work item.** `work_item.mode: none`
  and `milestone.mode: required`: `ccpr runs start` refuses without
  `--milestone` and for a milestone the tracker does not know.
- **No release while work is open.** The first criterion of `release-prepare`
  is `workitems: milestone-done`: no item with the milestone may be open.
- **No go-live without a successful deployment and a rollback plan.** The
  `release-deploy` gate judges both, and you confirm the go-live yourself
  (a `manual` criterion).
- **No production deploy without your go-ahead.** `devops` deploys to staging,
  where the project has one, and stops. The orchestrator shows you the log and
  asks for your go; only with it `devops` deploys to production. Your
  confirmation at the gate comes after that and confirms the result.
- **The version is marked released at the end.** `release-close` passes only
  when the milestone is released, checked by `workitems: milestone-released`.
- **Deployment is the project's own way.** The recipe prescribes no tool, host
  or pipeline. `devops` follows what the project already does and writes down
  what it did. The version tag is created by you or by the project's own
  pipeline, not by an agent: an agent never pushes, so where the project deploys
  by pushing a tag, you or the pipeline push it and `devops` takes the
  deployment from there.
- **No definition of done of its own.** The recipe declares no `dod`: the
  gates of `release-prepare` and `release-close` already check the milestone,
  so a final check would only repeat them. The definition-of-done gate after `retro`
  has no criteria and passes.

## What it does not do

- Go-to-market, pricing and KPIs.
- User guides, privacy policies and legal notices. A privacy regime that the
  project configures under `regulatory:` is checked where that applies, not
  here.
- Operations after the release.

## The documents

Every run writes its documents under `.ccpr-docs/releases/`, named by run id:
`<run>-release-notes.md`, `<run>-prepare.md`, `<run>-deploy.md` and
`<run>-close.md`. No document holds a secret value, token, or internal host name,
address or URL: a secret is named by where it lives and a host by its role,
never by what it is.

## Marking the milestone released

`release-close` runs `ccpr milestone release <name>` in the main session. With
a tracker whose `milestone_mode` is `human`, you mark the version released in
the tracker yourself; `ccpr milestone release` refuses there and says so.

## Removing the files of closed runs

The last step of `release-close`, `cleanup`, runs `ccpr cleanup --remove` in
the main session without asking you. It removes the files of closed runs
(review, retro, triage, test environment and release reports, and the run
files) and of closed inbox entries in one commit of its own, and tells you
what went and what stayed. Git keeps every removed file; `git revert` of that
commit brings them back. The commit comes after the tag and is local: ccpr
never pushes, so you push it with the other release commits. Release notes stay.
This run's own files stay until the next cleanup. If the command fails, nothing
was removed; the step reports it and the run closes anyway.
