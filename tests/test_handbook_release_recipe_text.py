"""Pins the handbook page of the `release` recipe, the `milestone-released`
check in `commands.md` and the other pages that list the recipe.

Each claim is a row of `TEXT_CLAIMS`: a phrase that must occur exactly once in
the whitespace-normalised page. Behaviour claims are also backed by a test of
the behaviour itself:

- start refusals (no milestone, unknown milestone, a work item, no run file):
  test_cli_engine_release_recipe.py::test_release_start_is_refused_without_a_milestone_and_for_an_unknown_one_and_writes_no_run
  test_cli_engine_release_recipe.py::test_release_start_is_refused_for_a_work_item
- `exit[0]` names the open items and passes once they are done:
  test_cli_engine_release_recipe.py::test_release_prepare_gate_fails_while_an_item_of_the_milestone_is_open_and_passes_once_it_is_done
- the `security-master` judge of `exit[3]`:
  test_cli_engine_release_recipe.py::test_release_prepare_gate_asks_a_judge_for_the_security_review
- the five checklist sections:
  test_cli_engine_release_recipe.py::test_release_prepare_gate_fails_when_the_prepare_checklist_lacks_a_section
- `qa-tester` judge, `manual` go-live, `gate-manual` and the plain `gate --judge` refusal:
  test_cli_engine_release_recipe.py::test_release_deploy_gate_needs_the_humans_go_live_through_gate_manual
- failed deployment, third attempt, the decision options:
  test_cli_engine_release_recipe.py::test_release_deploy_that_failed_goes_through_the_ordinary_gate_and_opens_a_decision_after_three_attempts
- every early `release-close` gate is a failed attempt and the third opens a decision:
  test_cli_engine_release_recipe.py::test_release_close_gate_counts_every_early_gate_and_the_third_opens_a_decision
- `not released yet` until the milestone is released:
  test_cli_engine_release_recipe.py::test_release_close_gate_fails_until_the_milestone_is_released
- the empty DoD gate after `retro`:
  test_cli_engine_release_recipe.py::test_release_recipe_walks_start_to_close_via_the_cli
- `milestone release` refuses in `milestone_mode: human`:
  test_commands_workitem_cmd.py::test_milestone_release_with_youtrack_in_human_mode_exits_1_names_the_tracker_and_sends_no_request
- a `wont-do` item does not hold `milestone-done`:
  test_engine_gate.py::test_evaluate_workitems_milestone_done_passes_when_the_only_other_item_is_wont_do
- a staging that was never followed by a production deploy fails the gate on the missing `Production` section,
  and the gate is not due while `go-ahead` is open:
  test_cli_engine_release_recipe.py::test_release_deploy_gate_fails_when_production_was_never_deployed
  test_cli_engine_release_recipe.py::test_release_deploy_gate_is_not_due_while_the_go_ahead_step_is_open
- `milestone-released` messages (`not released yet`, `no milestone`, `not found`):
  test_engine_gate.py::test_evaluate_workitems_milestone_released_fails_when_the_milestone_is_not_released
  test_engine_gate.py::test_evaluate_workitems_milestone_released_fails_when_the_run_has_no_milestone
  test_engine_gate.py::test_evaluate_workitems_milestone_released_fails_when_the_milestone_no_longer_exists
- `milestone-released` needs `--milestone` at start:
  test_engine_runs.py::test_start_refuses_an_optional_milestone_omitted_when_the_dod_needs_it_released
- the phases-at-a-glance table (who works, gate judge, result):
  test_texts_release_recipe.py::test_release_teams_are_the_ones_the_recipe_names
  test_texts_release_recipe.py::test_release_steps_run_in_the_order_and_by_the_agent_the_texts_name
  test_texts_release_recipe.py::test_release_prepare_gate_starts_with_milestone_done_then_both_documents_then_a_fresh_security_review
  test_texts_release_recipe.py::test_release_deploy_gate_has_the_log_sections_a_fresh_qa_review_and_the_manual_go_live
  test_texts_release_recipe.py::test_release_close_gate_needs_the_close_document_and_the_released_milestone
  test_texts_release_recipe.py::test_release_phases_declare_the_documents_they_write_under_docs_releases
  test_texts_release_recipe.py::test_release_retro_is_the_orchestrators_and_its_gate_is_only_an_engine_checked_report
  (`0 to 3 instincts`: test_texts_release_recipe.py::test_release_text_claim[retro-reflect-allows-zero-to-three-instincts])
- `ccpr item list --milestone <name>` lists only that milestone's items:
  test_commands_workitem_cmd.py::test_item_list_filters_by_milestone
- the run's milestone is in `ccpr runs --json`, and `ccpr status --json` has `run`:
  test_cli_engine_release_recipe.py::test_release_run_binds_to_the_milestone_and_starts_in_release_prepare
  test_cli_engine_status.py::test_status_json_has_the_documented_keys
- `ccpr milestone release` refuses an unknown milestone, a released one and `milestone_mode: human`, and
  `ccpr milestone list` shows `[released]`:
  test_commands_workitem_cmd.py::test_milestone_release_of_an_unknown_milestone_is_an_engine_error_and_writes_nothing
  test_commands_workitem_cmd.py::test_milestone_release_of_a_released_milestone_is_an_engine_error_and_writes_nothing
  test_commands_workitem_cmd.py::test_milestone_list_marks_a_released_milestone_and_json_has_the_key
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = "docs/handbook/recipes/release.md"
COMMANDS = "docs/handbook/commands.md"

TEXT_CLAIMS = {
    "page-says-what-the-recipe-ships": (
        PAGE,
        "Ships one milestone (a version). The milestone collects work from several runs of `software-project` "
        "and `bugfix`",
    ),
    "page-dod-has-no-criteria": (
        PAGE,
        "The definition of done has no criteria: the recipe declares no `dod`, so the gate after `retro` passes "
        "at once and closes the run.",
    ),
    "page-use-it-when-every-item-is-finished": (
        PAGE,
        "| Every item of a milestone is finished and you want to ship that version |",
    ),
    "page-leaves-out-gtm-legal-and-operations": (
        PAGE,
        "It does not cover go-to-market, pricing or KPIs, user guides, privacy policies and legal notices, or "
        "operations after the release.",
    ),
    "page-deployment-is-the-projects-own-way": (
        PAGE,
        "Deployment is the project's own way: the recipe prescribes no tool, host or pipeline.",
    ),
    "page-start-command": (PAGE, "ccpr runs start release --milestone <name>"),
    "page-run-has-a-milestone-and-no-work-item": (
        PAGE,
        "The run belongs to a milestone and has no work item (`work_item.mode: none`, `milestone.mode: required`).",
    ),
    "page-start-refusals-write-no-run-file": (
        PAGE,
        "`ccpr runs start` refuses without `--milestone`, for a milestone the tracker does not know and when you "
        "give a work item; no run file is written in those cases.",
    ),
    "page-orchestrator-hands-tech-writer-the-listing": (
        PAGE,
        "The orchestrator hands `tech-writer` (no shell) the listing of the milestone's items "
        "(`ccpr item list --milestone <name>`). Three steps, in this order:",
    ),
    "page-notes-step-and-sections": (
        PAGE,
        "`notes`: `tech-writer` writes `.ccpr-docs/releases/<run>-release-notes.md` with the sections `Changes`, "
        "`Upgrade Notes` and `Known Issues`.",
    ),
    "page-checklist-step-and-sections": (
        PAGE,
        "`checklist`: `devops` writes `.ccpr-docs/releases/<run>-prepare.md` with the sections `Config and Secrets`, "
        "`Data Changes`, `Rollback Plan` and `Version Tag and CI`.",
    ),
    "page-checklist-items-are-checkable-and-hold-no-secret": (
        PAGE,
        "Every item is checkable; one that does not apply is marked `not applicable` with a reason. "
        "No secret value, token or internal host name, address or URL goes into it.",
    ),
    "page-security-check-section": (
        PAGE,
        "`security-check`: `security-master` adds the section `Security Check` to the same document.",
    ),
    "page-orchestrator-briefs-the-run-id-to-agents-without-a-shell": (
        PAGE,
        "The orchestrator also puts the run id and the document path into the briefing of every agent without a "
        "shell: `tech-writer`, `security-master` and, in Deploy, `qa-tester`.",
    ),
    "page-prepare-gate-has-four-criteria": (PAGE, "The gate has four criteria:"),
    "page-exit0-is-milestone-done-and-names-open-items": (
        PAGE,
        "`workitems: milestone-done`: no item of the milestone is open, in progress or resolved; the detail "
        "names the open ones",
    ),
    "page-exit1-release-notes-sections": (PAGE, "| `exit[1]` | the release notes have their three sections |"),
    "page-exit2-checklist-sections": (PAGE, "| `exit[2]` | the checklist has its five sections |"),
    "page-exit3-fresh-security-master": (
        PAGE,
        "a fresh `security-master` judges that the security check names what was checked and found, every "
        "checklist item is checked or marked not applicable with a reason, the rollback plan names concrete "
        "steps, and no secret value, token or internal host name, address or URL appears",
    ),
    "page-exit0-is-first-on-purpose": (
        PAGE,
        "`exit[0]` is first on purpose: nothing else is worth checking while work is open.",
    ),
    "page-version-tag-and-ci-are-judged-not-checked-by-the-engine": (
        PAGE,
        "The version tag and CI are judged in `exit[3]`; the engine does not check them.",
    ),
    "page-takes-the-finished-version-through-the-three-parts": (
        PAGE,
        "this recipe takes the finished version through preparation, deployment and the release mark.",
    ),
    "page-nothing-goes-to-production-without-the-go": (
        PAGE,
        "Nothing goes to production without your go, and you confirm the go-live yourself.",
    ),
    "page-glance-row-deploy": (
        PAGE,
        "| `release-deploy` | `devops` (staging), the orchestrator (asks you), `devops` (production), then `qa-tester` | a fresh `qa-tester`, and you | `.ccpr-docs/releases/<run>-deploy.md` |",
    ),
    "page-deploy-staging-step": (
        PAGE,
        "`deploy-staging`: `devops` deploys the project's own way to staging, where the project has one, runs the smoke tests there and starts `.ccpr-docs/releases/<run>-deploy.md` with the section `Staging`.",
    ),
    "page-deploy-staging-without-a-staging-environment": (
        PAGE,
        "Where the project has no staging environment, `Staging` says `not applicable` with the reason and lists the production steps `devops` will run.",
    ),
    "page-deploy-staging-does-not-deploy-to-production": (
        PAGE,
        "It does not deploy to production.",
    ),
    "page-go-ahead-step": (
        PAGE,
        "`go-ahead`: the orchestrator puts `Staging` in front of you and asks for your go to deploy to production.",
    ),
    "page-without-the-go-the-run-waits": (
        PAGE,
        "Without your go nothing goes to production and the run waits: you can give the go later or end the run.",
    ),
    "page-a-failed-staging-is-not-put-to-you": (
        PAGE,
        "If staging failed, you are not asked.",
    ),
    "page-deploy-production-step": (
        PAGE,
        "`deploy-production`: with your go in its briefing, `devops` deploys to production, runs the smoke tests and adds `Production` and `Status`.",
    ),
    "page-failed-smoke-test-is-rolled-back-and-recorded": (
        PAGE,
        "A failed smoke test is rolled back as the rollback plan says, and the failure and the rollback go into `Status`.",
    ),
    "page-production-step-without-the-go-deploys-nothing": (
        PAGE,
        "Without your go in the briefing it deploys nothing.",
    ),
    "page-second-opinion-step": (
        PAGE,
        "`second-opinion`: `qa-tester` (no shell) reads the log and adds the section `Second Opinion`; every gap becomes a line starting `Doubt:`, a secret or internal address it sees in the log included.",
    ),
    "page-deploy-gate-criteria": (
        PAGE,
        "The gate has three criteria: the four sections (`Staging`, `Production`, `Status` and `Second Opinion`), a fresh `qa-tester` who judges that the deployment succeeded, every smoke test is green, a rollback plan is present and the log holds no secret value, token or internal host name, address or URL, and your confirmation of the go-live.",
    ),
    "page-confirmation-comes-after-production": (
        PAGE,
        "That confirmation comes after the production deploy and confirms its result; your go before it is step 2.",
    ),
    "page-manual-go-live-goes-through-gate-manual": (
        PAGE,
        "A `manual` criterion goes through `ccpr gate-manual` with all verdicts of the gate in one call; plain `ccpr gate --judge` refuses it.",
    ),
    "page-failed-deployment-is-an-ordinary-failed-attempt": (
        PAGE,
        "A failed deployment has no mechanism of its own. A rolled-back deployment makes the review criterion fail, which counts as a failed gate attempt.",
    ),
    "page-failed-staging-smoke-test-ends-the-same-way": (
        PAGE,
        "A failed staging smoke test ends the same way: nothing goes to production and the gate fails because `Production` is missing.",
    ),
    "page-failed-deployment-is-fixed-outside-a-step": (
        PAGE,
        "`devops` fixes the cause or redeploys outside any step and updates the log, and the gate runs again with a fresh judge.",
    ),
    "page-redeploy-to-production-needs-the-go-again": (
        PAGE,
        "A redeploy to production needs your go again.",
    ),
    "page-third-failed-attempt-opens-a-decision": (
        PAGE,
        "The third failed attempt in a row opens a decision (`retry`, `pass-with-conditions` or `abort`, see "
        "[commands](../commands.md#ccpr-decide)); for a failed deployment that is `retry` or `abort`, because "
        "`pass-with-conditions` would go live without a successful deployment.",
    ),
    "page-monitoring-step": (
        PAGE,
        "`monitoring`: `devops` writes `.ccpr-docs/releases/<run>-close.md` with `Monitoring` and `Runbook`; a section "
        "the project does not need says `not applicable` with the reason.",
    ),
    "page-mark-released-runs-in-the-main-session": (
        PAGE,
        "`mark-released`: the orchestrator, in the main session, runs `ccpr milestone release <name>` (a subagent "
        "does not run it). With a tracker whose `milestone_mode` is `human`, the command refuses and you mark the "
        "version released in the tracker.",
    ),
    "page-close-gate": (
        PAGE,
        "The gate has the close document with its two sections and `workitems: milestone-released`, which fails "
        "with `not released yet` until the milestone is released.",
    ),
    # -- second pass: remaining sentences and table cells of the page
    "page-glance-row-prepare": (
        PAGE,
        "| `release-prepare` | `tech-writer`, `devops`, `security-master` | a fresh `security-master`; the engine "
        "checks the milestone | `.ccpr-docs/releases/<run>-release-notes.md`, `.ccpr-docs/releases/<run>-prepare.md` |",
    ),
    "page-glance-row-close": (
        PAGE,
        "| `release-close` | `devops`, then the orchestrator | the engine | `.ccpr-docs/releases/<run>-close.md`, the "
        "milestone marked released |",
    ),
    "page-glance-row-retro": (
        PAGE,
        "| `retro` | the orchestrator | none (the report is checked by the engine) | "
        "`.ccpr-docs/retros/<run>-retro-0.md`, 0 to 3 instincts |",
    ),
    "page-use-something-else-when-items-are-open": (
        PAGE,
        "| Items of the milestone are still open: finish them with `software-project` or [bugfix](bugfix.md) first |",
    ),
    "page-use-something-else-to-fix-one-bug": (PAGE, "| | You want to fix one bug: [bugfix](bugfix.md) |"),
    "page-retro-runs-like-in-the-other-recipes": (PAGE, "Then `retro` runs like in the other recipes."),
    "page-tag-pitfall-the-tag-is-not-made-by-an-agent": (
        PAGE,
        "**The version tag is not made by an agent.** You or the project's own pipeline create and push it.",
    ),
    "page-tag-pitfall-devops-never-pushes": (PAGE, "`devops` never pushes,"),
    "page-tag-pitfall-a-tag-triggered-deploy": (
        PAGE,
        "so where the project deploys by pushing a tag, you or the pipeline push it and `devops` takes the "
        "deployment from there.",
    ),
    "page-second-opinion-pitfall-judges-only-the-log": (
        PAGE,
        "**The second opinion judges only the log `devops` wrote.** `qa-tester` has no shell and cannot repeat "
        "the deployment;",
    ),
    "page-second-opinion-pitfall-the-confirmation-covers-the-rest": (
        PAGE,
        "your confirmation of the go-live covers the rest.",
    ),
    "page-open-item-pitfall": (
        PAGE,
        "**An open item blocks the first gate.** Finish it or set it to `wont-do`, then gate again.",
    ),
    "page-pass-with-conditions-pitfall": (
        PAGE,
        "**`pass-with-conditions` is not for a failed deployment.** See Deploy.",
    ),
    "page-early-close-gate-pitfall-title": (
        PAGE,
        "**Do not gate `release-close` before the milestone is marked released.**",
    ),
    "page-early-close-gate-counts-as-a-failed-attempt": (
        PAGE,
        "Each early gate counts as a failed attempt, and the third opens a decision.",
    ),
    "page-early-close-gate-mark-first": (PAGE, "Mark the version released first, then gate."),
    "page-human-mode-pitfall-title": (
        PAGE,
        "**A `youtrack` project in `milestone_mode: human` needs you at the end.**",
    ),
    "page-human-mode-marks-the-version-in-the-milestone-field": (
        PAGE,
        "Mark the version released in the tracker's milestone field",
    ),
    "page-human-mode-names-the-config-key-and-default-field": (
        PAGE,
        "(`milestone_field`, default `Fix versions`)",
    ),
    "page-human-mode-then-gate": (PAGE, "`Fix versions`), then gate."),
    "commands-milestone-released-needs-a-milestone-at-start": (
        COMMANDS,
        "`milestone-done` and `milestone-released` need `--milestone`.",
    ),
    "commands-milestone-released-check": (
        COMMANDS,
        "`workitems: milestone-released` passes when the run's milestone is marked released (see `ccpr milestone "
        "release`). It fails with `not released yet`, or, like `milestone-done`, with `no milestone` when the run "
        "has none and with `not found` when the tracker no longer knows the milestone.",
    ),
    "readme-lists-the-recipe-with-its-guide": (
        "README.md",
        "- **`release`**: ship one milestone: prepare, deploy, mark it released. "
        "[Guide](docs/handbook/recipes/release.md).",
    ),
    "readme-retro-is-used-by-release": (
        "README.md",
        "Used by `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release` and,",
    ),
    "handbook-index-lists-the-recipe-guide": (
        "docs/handbook/README.md",
        "| [release](recipes/release.md) | How do I ship a finished milestone: prepare, deploy, mark it released? |",
    ),
    "concept-counts-eight-recipes-including-release": (
        "docs/concept.md",
        "Eight recipes (`tutor`, `bugfix`, `change`, `inbox-triage`, `backlog-review`, `project-setup`, `release`, "
        "`software-project` including the autopilot)",
    ),
    "concept-says-release-is-built": (
        "docs/concept.md",
        "The `release` recipe ships one milestone (prepare, deploy, mark it released); operations after the "
        "release are not built.",
    ),
    "concept-no-longer-lists-release-as-open": (
        "docs/concept.md",
        "**Open outside the rebuild:** more regulatory packs, more recipes.",
    ),
    "retro-manifest-lists-release-among-the-recipes-that-end-with-it": (
        "src/ccpr/data/phases/retro/manifest.md",
        "The `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release` recipes end with it.",
    ),
}


def _normalised(relative):
    return " ".join((ROOT / relative).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("claim", sorted(TEXT_CLAIMS))
def test_release_handbook_claim(claim):
    relative, phrase = TEXT_CLAIMS[claim]

    assert _normalised(relative).count(phrase) == 1


def test_concept_no_longer_says_the_release_recipe_is_planned_or_unbuilt():
    text = _normalised("docs/concept.md")

    assert "planned, not built" not in text
    assert "build or drop the `release` recipe" not in text
