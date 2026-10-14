"""`payload.project_root_from_payload()`: the main checkout of the git repository
containing `$CLAUDE_PROJECT_DIR`, else the payload's `cwd`; `ProjectRootError`
when neither is given or the directory is no usable project. One definition for
every hook that needs the root.
"""

import pytest

from ccpr.engine import gitops
from ccpr.hooks.payload import project_root_from_payload

from _engine_test_helpers import init_repo


def test_claude_project_dir_wins_over_the_payload_cwd(tmp_path):
    project = init_repo(tmp_path / "project")
    other = init_repo(tmp_path / "other")

    root = project_root_from_payload({"cwd": str(other)}, {"CLAUDE_PROJECT_DIR": str(project)})

    assert root == project.resolve()


def test_the_payload_cwd_is_the_fallback_and_a_subdirectory_resolves_to_the_project(tmp_path):
    project = init_repo(tmp_path / "project")
    sub = project / "a" / "b"
    sub.mkdir(parents=True)

    assert project_root_from_payload({"cwd": str(sub)}, {}) == project.resolve()


@pytest.mark.parametrize("env", [{}, None, {"CLAUDE_PROJECT_DIR": ""}])
def test_no_start_directory_raises_and_an_empty_value_counts_as_unset(env):
    with pytest.raises(gitops.ProjectRootError, match="no CLAUDE_PROJECT_DIR and no payload cwd"):
        project_root_from_payload({}, env)


def test_a_start_directory_outside_any_repository_raises_naming_it(tmp_path):
    with pytest.raises(gitops.NotAGitRepositoryError, match=str(tmp_path)):
        project_root_from_payload({"cwd": str(tmp_path)}, {})


def test_a_wrong_typed_cwd_still_raises_like_every_payload_accessor():
    with pytest.raises(TypeError):
        project_root_from_payload({"cwd": 5}, {})
