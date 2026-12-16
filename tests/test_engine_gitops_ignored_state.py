"""The commit helpers refuse engine state under `.ccpr-state/` that git ignores,
instead of failing in `git add` or silently committing nothing.
"""

import subprocess

import pytest

from ccpr.engine import gitops, inbox
from ccpr.install import layout

from _engine_test_helpers import commit_all, git, init_repo

RUN = ".ccpr-state/runs/bugfix-1111.md"
TAIL = (
    "ccpr's engine state under .ccpr-state/ must be committed -- remove that rule and run the command again; "
    "nothing was committed"
)


def _message(path, source, line, pattern):
    return f"cannot commit {path}: git ignores it ({source}:{line}: {pattern}); {TAIL}"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    layout.ensure_layout(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _head(root):
    return git(root, "rev-parse", "HEAD").strip()


def _write(root, rel, text="run\n"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_project_without_an_ignore_rule_commits_its_new_run_file(project):
    _write(project, RUN)

    gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert RUN in git(project, "ls-files").split()


def test_a_check_ignore_that_fails_with_another_code_leaves_the_commit_to_git_add(project, monkeypatch):
    real_run_git = gitops.run_git

    def check_ignore_fails(argv, **kwargs):
        if "check-ignore" in argv and "--no-index" in argv:
            naming_the_run_file = f".gitignore\0001\000.ccpr-state/\000{RUN}\000".encode()
            return subprocess.CompletedProcess(argv, 128, stdout=naming_the_run_file, stderr=b"fatal: broken\n")
        return real_run_git(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", check_ignore_fails)
    _write(project, RUN)

    gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert RUN in git(project, "ls-files").split()


@pytest.mark.parametrize(
    "pattern", [".ccpr-state/", ".ccpr-state", "/.ccpr-state/", ".ccpr-state/runs/", ".ccpr-state/*"]
)
def test_an_untracked_run_file_that_a_gitignore_rule_matches_is_refused_naming_the_rule(project, pattern):
    (project / ".gitignore").write_text(f"{pattern}\n")
    commit_all(project, "ignore the state")
    _write(project, RUN)
    before = _head(project)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert str(excinfo.value) == _message(RUN, ".gitignore", 1, pattern)
    assert _head(project) == before
    assert git(project, "diff", "--cached", "--name-only") == ""


def test_the_refusal_is_a_git_error_so_existing_handlers_apply():
    assert issubclass(gitops.StateIgnoredError, gitops.GitError)


def test_a_tracked_modified_run_file_that_a_rule_matches_is_refused(project):
    _write(project, RUN, "first\n")
    gitops.commit_only(project, RUN, "chore(ccpr): start")
    (project / ".gitignore").write_text(".ccpr-state/runs/\n")
    commit_all(project, "ignore the runs")
    _write(project, RUN, "second\n")
    before = _head(project)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_only(project, RUN, "chore(ccpr): step done")

    assert str(excinfo.value) == _message(RUN, ".gitignore", 1, ".ccpr-state/runs/")
    assert _head(project) == before


def test_a_rule_in_the_git_info_exclude_file_is_refused_naming_that_file(project):
    exclude = project / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text("# local\n.ccpr-state/\n")
    _write(project, RUN)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert str(excinfo.value) == _message(RUN, ".git/info/exclude", 2, ".ccpr-state/")


def test_a_rule_in_a_global_excludes_file_is_refused_naming_that_file(project, tmp_path):
    global_excludes = tmp_path / "global-excludes"
    global_excludes.write_text(".ccpr-state/\n")
    git(project, "config", "core.excludesFile", str(global_excludes))
    _write(project, RUN)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert str(excinfo.value) == _message(RUN, str(global_excludes), 1, ".ccpr-state/")


def test_a_negated_rule_that_matches_the_run_file_does_not_make_it_ignored(project):
    (project / ".gitignore").write_text("*.md\n!.ccpr-state/**/*.md\n")
    commit_all(project, "ignore markdown but not the state")
    _write(project, RUN)

    gitops.commit_only(project, RUN, "chore(ccpr): start")

    assert RUN in git(project, "ls-files").split()


def test_the_first_ignored_path_in_sorted_order_is_named(project):
    (project / ".gitignore").write_text(".ccpr-state/\n")
    commit_all(project, "ignore the state")
    _write(project, ".ccpr-state/runs/b.md")
    _write(project, ".ccpr-state/runs/a.md")

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_paths(project, [".ccpr-state/runs/b.md", ".ccpr-state/runs/a.md"], "chore(ccpr): two")

    assert str(excinfo.value).startswith("cannot commit .ccpr-state/runs/a.md: ")


def test_a_path_outside_the_state_directory_is_not_checked(project):
    (project / ".gitignore").write_text("docs/\n")
    commit_all(project, "ignore docs")
    _write(project, "docs/out.md")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.commit_only(project, "docs/out.md", "docs: out")

    assert not isinstance(excinfo.value, gitops.StateIgnoredError)


def test_files_ccpr_keeps_ignored_itself_do_not_trigger_the_refusal(project):
    _write(project, ".ccpr-state/workitems.lock", "")
    _write(project, ".ccpr-state/runs/x.md.tmp", "partial")
    _write(project, ".ccpr-state/inbox/incoming/finding.md", "a finding")

    assert gitops.commit_changes(project, [".ccpr-state"], "chore(ccpr): state") == []


def test_commit_changes_refuses_a_state_directory_that_git_ignores(project):
    (project / ".gitignore").write_text(".ccpr-state/\n")
    commit_all(project, "ignore the state")
    _write(project, ".ccpr-state/inbox/entries/e.md")
    before = _head(project)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_changes(project, [".ccpr-state"], "chore(ccpr): inbox")

    assert str(excinfo.value).startswith("cannot commit .ccpr-state")
    assert str(excinfo.value).endswith(TAIL)
    assert _head(project) == before


def test_commit_changes_refuses_a_listed_file_that_a_rule_inside_the_state_ignores(project):
    (project / ".gitignore").write_text(".ccpr-state/inbox/entries/*.md\n")
    commit_all(project, "ignore the entries")
    _write(project, ".ccpr-state/inbox/entries/e.md")
    _write(project, ".ccpr-state/inbox/entries/ok.txt")
    before = _head(project)

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_changes(project, [".ccpr-state"], "chore(ccpr): inbox")

    assert str(excinfo.value) == _message(
        ".ccpr-state/inbox/entries/e.md", ".gitignore", 1, ".ccpr-state/inbox/entries/*.md"
    )
    assert _head(project) == before


def test_commit_changes_outside_a_git_repository_is_still_no_error(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()

    assert gitops.commit_changes(plain, [".ccpr-state"], "chore(ccpr): state") == []


def test_an_ignored_file_that_is_not_markdown_under_a_given_directory_is_not_refused(project):
    global_excludes = project.parent / "global-excludes"
    global_excludes.write_text("*.swp\n")
    git(project, "config", "core.excludesFile", str(global_excludes))
    _write(project, ".ccpr-state/inbox/entries/notes.swp")

    assert gitops.commit_changes(project, [".ccpr-state/inbox/entries"], "chore(ccpr): inbox") == []


def test_an_ignored_markdown_entry_under_a_given_directory_is_still_refused(project):
    (project / ".gitignore").write_text(".ccpr-state/inbox/entries/*.md\n")
    commit_all(project, "ignore the entries")
    _write(project, ".ccpr-state/inbox/entries/e.md")

    with pytest.raises(gitops.StateIgnoredError):
        gitops.commit_changes(project, [".ccpr-state/inbox/entries"], "chore(ccpr): inbox")


@pytest.mark.parametrize("kept", [line[1:] for line in layout.INCOMING_GITIGNORE.splitlines() if line.startswith("!")])
def test_every_file_the_incoming_gitignore_keeps_in_git_is_a_candidate_for_the_refusal(project, kept):
    (project / ".gitignore").write_text(".ccpr-state/inbox/incoming/\n")
    commit_all(project, "ignore the incoming directory")
    _write(project, f".ccpr-state/inbox/incoming/{kept}", "")

    with pytest.raises(gitops.StateIgnoredError):
        gitops.commit_paths(project, [f".ccpr-state/inbox/incoming/{kept}"], "chore(ccpr): incoming")


def test_a_project_inside_a_larger_git_repository_names_the_project_relative_path_and_still_commits(tmp_path):
    outer = init_repo(tmp_path / "outer")
    inner = outer / "sub" / "project"
    layout.ensure_layout(inner)
    (outer / "README.md").write_text("outer\n")
    commit_all(outer, "initial")
    _write(inner, RUN)

    gitops.commit_only(inner, RUN, "chore(ccpr): start")

    assert f"sub/project/{RUN}" in git(outer, "ls-files").split()
    (inner / ".gitignore").write_text(".ccpr-state/runs/\n")
    commit_all(outer, "ignore the runs")
    _write(inner, ".ccpr-state/runs/bugfix-2222.md")

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_only(inner, ".ccpr-state/runs/bugfix-2222.md", "chore(ccpr): start")

    assert str(excinfo.value) == _message(
        ".ccpr-state/runs/bugfix-2222.md", "sub/project/.gitignore", 1, ".ccpr-state/runs/"
    )


def test_an_ignored_reason_file_of_a_rejected_entry_under_a_given_directory_is_refused(project):
    (project / ".gitignore").write_text("*.reason\n")
    commit_all(project, "ignore the reason files")
    _write(project, ".ccpr-state/inbox/rejected/bad.md.reason")

    with pytest.raises(gitops.StateIgnoredError) as refused:
        gitops.commit_changes(project, [".ccpr-state/inbox/rejected"], "chore(ccpr): inbox")

    assert str(refused.value) == _message(".ccpr-state/inbox/rejected/bad.md.reason", ".gitignore", 1, "*.reason")


def test_the_counted_state_file_suffixes_cover_the_rejected_reason_file_name_inbox_writes():
    reason_file_name = f"bad.md{inbox.REASON_SUFFIX}"

    assert reason_file_name.endswith(gitops.STATE_FILE_SUFFIXES)


def test_a_state_file_with_a_backslash_in_its_name_is_judged_under_that_name(project):
    (project / ".gitignore").write_text(".ccpr-state/*.md\n")
    _write(project, ".ccpr-state/a\\b.md")

    with pytest.raises(gitops.StateIgnoredError) as excinfo:
        gitops.commit_changes(project, [".ccpr-state/a\\b.md"], "chore(ccpr): add")

    assert str(excinfo.value) == _message(".ccpr-state/a\\b.md", ".gitignore", 1, ".ccpr-state/*.md")
