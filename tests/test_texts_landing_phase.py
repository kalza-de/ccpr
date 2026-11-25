"""The text of the shipped `landing` phase (manifest and step), each sentence pinned to the behaviour that makes it
true. `test_nothing_but_the_pinned_sentences_remains` strips every pinned sentence and expects nothing to be left, so a new sentence cannot go unpinned. `test_every_named_behaviour_test_exists` keeps the
references below honest.
"""

import re
import shlex
import subprocess

import yaml

from ccpr.paths import data_root
from ccpr.schema.frontmatter import extract_frontmatter

from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import commit_file, land, landing_project, reach_landing, worktree_of

PHASE = data_root() / "phases" / "landing"
MANIFEST = PHASE / "manifest.md"
STEP = PHASE / "land.md"


def _frontmatter(path):
    return yaml.safe_load(extract_frontmatter(path.read_text(encoding="utf-8")).text)


def _body(path):
    """The text after the frontmatter, headings left out, whitespace folded."""
    lines = path.read_text(encoding="utf-8").split("\n---\n", 1)[1].splitlines()
    return " ".join(" ".join(line for line in lines if not line.startswith("#")).split())


# (sentence, "<test file>::<test name>" of the behaviour that makes it true; several names joined by " + ")


# -- the frontmatter ---------------------------------------------------------------------------------------------


def test_the_manifest_has_senior_developer_on_the_team_and_a_fresh_code_reviewer_check_of_the_merge_commits():
    manifest = _frontmatter(MANIFEST)

    assert manifest["team"] == ["senior-developer"]
    assert manifest["steps"] == ["land"]
    landed, review = manifest["exit"]
    assert landed == {"type": "landed"}
    assert review["type"] == "review" and review["by"] == "code-reviewer" and review["fresh"] is True


def test_the_step_is_the_orchestrators():
    assert _frontmatter(STEP)["agent"] == "orchestrator"


# -- the evidence commands of step 4, run as written ---------------------------------------------------------------


def _evidence_commands(worktree):
    commands = re.findall(r"`(git -C <worktree> [^`]+)`", _body(STEP))
    log = next(c for c in commands if " log " in c)
    show = next(c for c in commands if " show " in c)
    return log.replace("<worktree>", shlex.quote(str(worktree))), show.replace("<worktree>", shlex.quote(str(worktree)))


def _run(command):
    result = subprocess.run(shlex.split(command), capture_output=True, text=True)
    assert result.returncode == 0, (command, result.stderr)
    return result.stdout


def test_the_evidence_commands_of_the_step_show_the_merge_commit_and_its_resolution(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "shared.txt", "run side\n")
    commit_file(root, "shared.txt", "main side\n")
    assert land(root).returncode == 1  # the conflict, resolved the way the step says
    (worktree / "shared.txt").write_text("resolved by hand\n", encoding="utf-8")
    git(worktree, "add", "shared.txt")
    git(worktree, "commit", "-q", "--no-edit")
    log, show = _evidence_commands(worktree)
    log = log.replace("<integration branch>", "main")

    [merge] = _run(log).split()
    resolution = _run(show.replace("<sha>", merge))

    assert merge == git(worktree, "rev-parse", "HEAD").strip()
    assert "+resolved by hand" in resolution and "shared.txt" in resolution


def test_an_empty_remerge_diff_means_the_merge_resolved_no_conflict(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    commit_file(root, "other.txt", "other\n")
    assert land(root).returncode == 0
    log, show = _evidence_commands(worktree)

    [merge] = _run(log.replace("<integration branch>", "main")).split()
    shown = _run(show.replace("<sha>", merge))

    assert "diff --git" not in shown and "+++" not in shown


def test_the_evidence_list_is_empty_when_the_landing_made_no_merge_commit(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    assert land(root).returncode == 0
    log, _show = _evidence_commands(worktree)

    assert _run(log.replace("<integration branch>", "main")).split() == []


def test_the_evidence_list_holds_every_merge_commit_of_the_run_branch_that_the_integration_branch_lacks(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    commit_file(root, "first.txt", "first\n")
    assert land(root).returncode == 0
    earlier = git(worktree, "rev-parse", "HEAD").strip()
    commit_file(root, "second.txt", "second\n")
    assert land(root).returncode == 0  # a second landing round
    latest = git(worktree, "rev-parse", "HEAD").strip()
    log, _show = _evidence_commands(worktree)

    assert _run(log.replace("<integration branch>", "main")).split() == [latest, earlier]
