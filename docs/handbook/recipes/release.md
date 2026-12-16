# Recipe: release

Ships one milestone (a version). The milestone collects work from several
runs of `software-project` and `bugfix`; this recipe takes the finished
version through preparation, deployment and the release mark. Nothing goes to
production without your go, and you confirm the go-live yourself.

Related pages: [commands](../commands.md) (syntax, who may run what, the
`workitems` checks), [ending a run](../ending-a-run.md) (abort, abandon),
[storage](../storage.md) (what lives where).

## The phases at a glance

| Phase | Who works | Gate judge | Result |
| --- | --- | --- | --- |
| `release-prepare` | `tech-writer`, `devops`, `security-master` | a fresh `security-master`; the engine checks the milestone | `.ccpr-docs/releases/<run>-release-notes.md`, `.ccpr-docs/releases/<run>-prepare.md` |
| `release-deploy` | `devops` (staging), the orchestrator (asks you), `devops` (production), then `qa-tester` | a fresh `qa-tester`, and you | `.ccpr-docs/releases/<run>-deploy.md` |
| `release-close` | `devops`, then the orchestrator | the engine | `.ccpr-docs/releases/<run>-close.md`, the milestone marked released, the files of closed runs removed |
| `retro` | the orchestrator | none (the report is checked by the engine) | `.ccpr-docs/retros/<run>-retro-0.md`, 0 to 3 instincts |

The definition of done has no criteria: the recipe declares no `dod`, so the
gate after `retro` passes at once and closes the run.

## When to use it

| Use `release` when | Use something else when |
| --- | --- |
| Every item of a milestone is finished and you want to ship that version | Items of the milestone are still open: finish them with `software-project` or [bugfix](bugfix.md) first |
| | You want to fix one bug: [bugfix](bugfix.md) |

It does not cover go-to-market, pricing or KPIs, user guides, privacy policies
and legal notices, or operations after the release. Deployment is the
project's own way: the recipe prescribes no tool, host or pipeline.

## Starting the run

```
ccpr runs start release --milestone <name>
```

The run belongs to a milestone and has no work item
(`work_item.mode: none`, `milestone.mode: required`). `ccpr runs start`
refuses without `--milestone`, for a milestone the tracker does not know and
when you give a work item; no run file is written in those cases.

## Prepare

The orchestrator hands `tech-writer` (no shell) the listing of the milestone's
items (`ccpr item list --milestone <name>`). Three steps, in this order:

1. `notes`: `tech-writer` writes `.ccpr-docs/releases/<run>-release-notes.md` with
   the sections `Changes`, `Upgrade Notes` and `Known Issues`.
2. `checklist`: `devops` writes `.ccpr-docs/releases/<run>-prepare.md` with the
   sections `Config and Secrets`, `Data Changes`, `Rollback Plan` and
   `Version Tag and CI`. Every item is checkable; one that does not apply is
   marked `not applicable` with a reason. No secret value, token or internal host name, address or URL goes into it.
3. `security-check`: `security-master` adds the section `Security Check` to
   the same document.

The orchestrator also puts the run id and the document path into the briefing
of every agent without a shell: `tech-writer`, `security-master` and, in
Deploy, `qa-tester`.

The gate has four criteria:

| Criterion | What it checks |
| --- | --- |
| `exit[0]` | `workitems: milestone-done`: no item of the milestone is open, in progress or resolved; the detail names the open ones |
| `exit[1]` | the release notes have their three sections |
| `exit[2]` | the checklist has its five sections |
| `exit[3]` | a fresh `security-master` judges that the security check names what was checked and found, every checklist item is checked or marked not applicable with a reason, the rollback plan names concrete steps, and no secret value, token or internal host name, address or URL appears |

`exit[0]` is first on purpose: nothing else is worth checking while work is
open. The version tag and CI are judged in `exit[3]`; the engine does not check
them.

## Deploy

1. `deploy-staging`: `devops` deploys the project's own way to staging, where
   the project has one, runs the smoke tests there and starts
   `.ccpr-docs/releases/<run>-deploy.md` with the section `Staging`. Where the
   project has no staging environment, `Staging` says `not applicable` with the
   reason and lists the production steps `devops` will run. It does not deploy
   to production.
2. `go-ahead`: the orchestrator puts `Staging` in front of you and asks for your
   go to deploy to production. Without your go nothing goes to production and
   the run waits: you can give the go later or end the run. If staging failed,
   you are not asked.
3. `deploy-production`: with your go in its briefing, `devops` deploys to
   production, runs the smoke tests and adds `Production` and `Status`. A
   failed smoke test is rolled back as the rollback plan says, and the failure
   and the rollback go into `Status`. Without your go in the briefing it
   deploys nothing.
4. `second-opinion`: `qa-tester` (no shell) reads the log and adds the section
   `Second Opinion`; every gap becomes a line starting `Doubt:`, a secret or
   internal address it sees in the log included.

The gate has three criteria: the four sections (`Staging`, `Production`,
`Status` and `Second Opinion`), a fresh `qa-tester` who judges that the
deployment succeeded, every smoke test is green, a rollback plan is present and
the log holds no secret value, token or internal host name, address or URL, and
your confirmation of the go-live. That confirmation comes after the production
deploy and confirms its result; your go before it is step 2. A `manual`
criterion goes through `ccpr gate-manual` with all verdicts of the gate in one
call; plain `ccpr gate --judge` refuses it.

A failed deployment has no mechanism of its own. A rolled-back deployment makes
the review criterion fail, which counts as a failed gate attempt. A failed
staging smoke test ends the same way: nothing goes to production and the gate
fails because `Production` is missing. `devops` fixes the cause or redeploys
outside any step and updates the log, and the gate runs again with a fresh
judge. A redeploy to production needs your go again. The third failed attempt
in a row opens a decision (`retry`, `pass-with-conditions` or `abort`, see
[commands](../commands.md#ccpr-decide)); for a failed deployment that is
`retry` or `abort`, because `pass-with-conditions` would go live without a
successful deployment.

## Close

1. `monitoring`: `devops` writes `.ccpr-docs/releases/<run>-close.md` with
   `Monitoring` and `Runbook`; a section the project does not need says
   `not applicable` with the reason.
2. `mark-released`: the orchestrator, in the main session, runs
   `ccpr milestone release <name>` (a subagent does not run it). With a tracker
   whose `milestone_mode` is `human`, the command refuses and you mark the
   version released in the tracker.
3. `cleanup`: the orchestrator, in the main session, runs `ccpr cleanup --remove`
   without asking you and tells you how many files went, in which commit, what
   stays for a reason and which runs are still open. See
   [Cleanup after the release](#cleanup-after-the-release).

The gate has the close document with its two sections and
`workitems: milestone-released`, which fails with `not released yet` until the
milestone is released. Then `retro` runs like in the other recipes.

### Cleanup after the release

[`ccpr cleanup`](../commands.md#ccpr-cleanup) removes the files of closed runs
(review, retro, triage, test environment and release reports, and the run
files) and of closed inbox entries in one commit of its own. It runs after the
tag and after the milestone is marked released, so the tag holds the full state.
Release notes stay. The files of the release run itself stay until the next
cleanup, because the run is still open. The commit is local: ccpr never pushes,
so you push it with the other release commits. Git keeps every file; how to read
one and how to undo the cleanup: [storage](../storage.md#what-stays-current-what-is-a-log-what-can-go).

If the command fails, nothing was removed (unless its message says the files are
deleted on disk but not committed): the step tells you the reason and the
run closes anyway, because the release is already out. Run `ccpr cleanup`
again once the cause is fixed.

**A release run started before the upgrade.** A run of `release` that sits in
`release-close` when you install a ccpr with this step finds one more step,
`cleanup`, after `mark-released`: the gate waits for it. Run it, or mark it done
with `ccpr step done cleanup`.

## Pitfalls

- **The version tag is not made by an agent.** You or the project's own
  pipeline create and push it. `devops` never pushes, so where the project
  deploys by pushing a tag, you or the pipeline push it and `devops` takes the
  deployment from there.
- **The second opinion judges only the log `devops` wrote.** `qa-tester` has no
  shell and cannot repeat the deployment; your confirmation of the go-live
  covers the rest.
- **An open item blocks the first gate.** Finish it or set it to `wont-do`,
  then gate again.
- **`pass-with-conditions` is not for a failed deployment.** See Deploy.
- **Do not gate `release-close` before the milestone is marked released.**
  Each early gate counts as a failed attempt, and the third opens a decision.
  Mark the version released first, then gate.
- **A `youtrack` project in `milestone_mode: human` needs you at the end.**
  Mark the version released in the tracker's milestone field
  (`milestone_field`, default `Fix versions`), then gate.
