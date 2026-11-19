"""The default `unchanged` check of a run that began under the old project directory passes the
documented move to `.ccpr-custom/`, in the main checkout and in the run worktree."""

from pathlib import Path

import pytest

from ccpr.engine import gitops

from _engine_test_helpers import commit_all, init_repo
from test_engine_gate_worktree import WORKTREE, _result, _start, _wt


# --- the default unchanged check across the 0.6.0 layout move ------------------------------------

EMPTY_PLACEHOLDER = Path(".ccpr-custom") / "recipes" / ".gitkeep"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / ".ccpr-custom").mkdir()
    (root / ".ccpr-custom" / "recipe.md").write_text("recipe\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def legacy_project(tmp_path):
    """A project as 0.4.x left it: its own recipes under `.ccpr-local/`, committed."""
    root = init_repo(tmp_path / "legacy")
    (root / ".ccpr-local" / "recipes").mkdir(parents=True)
    (root / ".ccpr-local" / "recipes" / ".gitkeep").write_text("")
    (root / ".ccpr-local" / "recipes" / "mine.md").write_text("my recipe\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "project with the old layout")
    return root


def _move_layout(tree, *, edit=None):
    git = lambda *args: gitops.run(tree, list(args))  # noqa: E731
    git("mv", ".ccpr-local", ".ccpr-custom")
    if edit is not None:
        (tree / ".ccpr-custom" / edit).write_text("edited while moving\n")
    git("add", "-A")
    git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "-m", "move the layout")


def _default_unchanged(project, **kwargs):
    resolution, state = _start(project, team=["senior-developer"], **kwargs)
    return lambda: _result(resolution, project, state.run, "unchanged"), state


def test_default_unchanged_passes_when_the_main_checkout_moved_ccpr_local_to_ccpr_custom(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)

    outcome = result()

    assert (outcome.status, outcome.detail) == ("pass", "unchanged since the phase began")


def test_default_unchanged_fails_naming_a_moved_file_whose_content_was_edited_while_moving(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project, edit="recipes/mine.md")

    outcome = result()

    assert (outcome.status, outcome.detail) == (
        "fail",
        "changed since the phase began: .ccpr-custom/recipes/mine.md",
    )


def test_default_unchanged_fails_on_a_new_file_next_to_the_moved_ones(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)
    (legacy_project / ".ccpr-custom" / "recipes" / "new.md").write_text("new\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == (
        "fail",
        "changed since the phase began: .ccpr-custom/recipes/new.md",
    )


def test_default_unchanged_fails_on_a_moved_file_that_is_a_different_file_in_the_base(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)
    (legacy_project / ".ccpr-custom" / "recipes" / "copy.md").write_text("my recipe\n")

    assert result().detail == "changed since the phase began: .ccpr-custom/recipes/copy.md"


def test_default_unchanged_passes_for_an_empty_recipes_placeholder_created_after_the_phase_began(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / EMPTY_PLACEHOLDER).parent.mkdir(parents=True)
    (project / EMPTY_PLACEHOLDER).write_text("")

    assert result().status == "pass"


def test_default_unchanged_fails_for_the_recipes_placeholder_with_content(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / EMPTY_PLACEHOLDER).parent.mkdir(parents=True)
    (project / EMPTY_PLACEHOLDER).write_text("not empty\n")

    assert result().detail == "changed since the phase began: .ccpr-custom/recipes/.gitkeep"


def test_default_unchanged_fails_for_an_empty_gitkeep_outside_the_recipes_directory(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / ".ccpr-custom" / "phases").mkdir()
    (project / ".ccpr-custom" / "phases" / ".gitkeep").write_text("")

    assert result().detail == "changed since the phase began: .ccpr-custom/phases/.gitkeep"


def test_default_unchanged_passes_when_the_run_worktree_moved_ccpr_local_to_ccpr_custom(legacy_project):
    result, state = _default_unchanged(legacy_project)
    _move_layout(_wt(legacy_project, state.run))

    outcome = result()

    assert (outcome.status, outcome.detail) == ("pass", "unchanged since the phase began")


def test_default_unchanged_fails_in_the_worktree_for_a_moved_file_edited_while_moving(legacy_project):
    result, state = _default_unchanged(legacy_project)
    _move_layout(_wt(legacy_project, state.run), edit="recipes/mine.md")

    outcome = result()

    assert outcome.status == "fail"
    assert outcome.detail == f"{WORKTREE}: changed since the phase began: .ccpr-custom/recipes/mine.md"
