"""`ccpr cleanup`: lists what it would remove; `--remove` removes the files of closed runs and closed inbox
entries in one commit, reports what it did, and leaves everything else alone.
"""

import json
import os
import subprocess

import pytest
from _cleanup_test_helpers import (
    ENTRIES,
    REJECTED,
    entry_path,
    entry_text,
    head_files,
    make_repo,
    run_file_text,
    run_path,
    symlink_dir,
    write,
)
from _cli_engine_test_helpers import make_project, run_ccpr
from _engine_test_helpers import commit_all, git, init_repo
from ccpr import cli
from ccpr.engine import cleanup, gitops

FP1, FP2, FP3 = "0123456789abcdef", "123456789abcdef0", "23456789abcdef01"
REVIEW = ".ccpr-docs/reviews/change-aaaa-review.md"


@pytest.fixture
def project(tmp_path):
    return make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa", "closed"),
            run_path("change-bbbb"): run_file_text("change-bbbb", "open"),
            REVIEW: "r\n",
            ".ccpr-docs/reviews/change-bbbb-review.md": "open run\n",
            ".ccpr-docs/releases/change-aaaa-release-notes.md": "notes\n",
            ".ccpr-docs/project/stack.md": "project doc\n",
            entry_path(FP1): entry_text(FP1, "converted"),
            entry_path(FP2): entry_text(FP2, "rejected"),
            entry_path(FP3): entry_text(FP3, "open"),
            f"{REJECTED}/bad.md": "x\n",
            f"{REJECTED}/bad.md.reason": "why\n",
            f"{REJECTED}/.gitkeep": "",
        },
    )


def _cleanup(root, *args):
    return cli.main(["cleanup", "--project", str(root), *args])


def _commit_count(root):
    return int(git(root, "rev-list", "--count", "HEAD"))


def test_dry_run_writes_nothing_and_lists_counts(project, capsys):
    before = git(project, "rev-parse", "HEAD")

    code = _cleanup(project)

    out = capsys.readouterr().out
    assert code == 0
    assert git(project, "rev-parse", "HEAD") == before
    assert git(project, "status", "--porcelain") == ""
    assert "would remove 1 run files, 1 report files, 2 inbox entries" in out
    assert "run `ccpr cleanup --remove`" in out
    assert (project / REVIEW).exists()


def test_remove_makes_one_commit_with_the_subject_and_counts(project, capsys):
    before = _commit_count(project)

    code = _cleanup(project, "--remove")

    out = capsys.readouterr().out
    assert code == 0
    assert _commit_count(project) == before + 1
    sha = git(project, "rev-parse", "HEAD").strip()
    assert git(project, "log", "-1", "--format=%s").strip() == "chore(ccpr): cleanup closed runs and inbox entries"
    assert "runs: 1, report files: 1, inbox entries: 2" in git(project, "log", "-1", "--format=%B")
    assert f"removed 1 run files, 1 report files, 2 inbox entries in commit {sha[:12]}" in out
    assert head_files(project) == {
        "README.md",
        run_path("change-bbbb"),
        ".ccpr-docs/reviews/change-bbbb-review.md",
        ".ccpr-docs/releases/change-aaaa-release-notes.md",
        ".ccpr-docs/project/stack.md",
        entry_path(FP3),
        f"{REJECTED}/bad.md",
        f"{REJECTED}/bad.md.reason",
        f"{REJECTED}/.gitkeep",
    }
    assert git(project, "status", "--porcelain") == ""


def test_the_rejected_directory_stays_and_its_md_files_are_counted(project, capsys):
    assert _cleanup(project, "--remove") == 0

    out = capsys.readouterr().out
    assert "1 files in .ccpr-state/inbox/rejected/ stay" in out
    assert (project / REJECTED / "bad.md").exists()


def test_json_lists_files_kept_and_open_runs(project, capsys):
    code = _cleanup(project, "--json")

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["removed"] is False
    assert payload["commit"] is None
    assert payload["counts"] == {"runs": 1, "reports": 1, "entries": 2}
    assert payload["files"] == sorted([run_path("change-aaaa"), REVIEW, entry_path(FP1), entry_path(FP2)])
    assert payload["open_runs"] == ["change-bbbb"]
    assert payload["rejected_files"] == 1
    kept = {k["path"]: k for k in payload["kept"]}
    assert kept[entry_path(FP3)] == {"path": entry_path(FP3), "reason": "entry is open", "expected": True}


def test_json_of_a_removal_names_the_commit(project, capsys):
    code = _cleanup(project, "--remove", "--json")

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["removed"] is True
    assert payload["commit"] == git(project, "rev-parse", "HEAD").strip()


def test_second_call_says_nothing_to_remove_and_makes_no_commit(project, capsys):
    assert _cleanup(project, "--remove") == 0
    capsys.readouterr()
    head = git(project, "rev-parse", "HEAD")

    code = _cleanup(project, "--remove")

    assert code == 0
    assert "nothing to remove" in capsys.readouterr().out
    assert git(project, "rev-parse", "HEAD") == head


def test_nothing_to_remove_with_json_says_so(tmp_path, capsys):
    root = make_repo(tmp_path, {})

    assert _cleanup(root, "--remove", "--json") == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["removed"] is False and payload["files"] == [] and payload["commit"] is None


def test_staged_change_of_the_user_stays_staged(project):
    write(project, "user.txt")
    git(project, "add", "user.txt")

    assert _cleanup(project, "--remove") == 0

    assert git(project, "status", "--porcelain") == "A  user.txt\n"


def test_files_that_stay_for_a_reason_are_named_with_it(project, capsys):
    write(project, ".ccpr-docs/reviews/change-zzzz-review.md")
    commit_all(project, "orphan")

    _cleanup(project)

    out = capsys.readouterr().out
    assert (
        ".ccpr-docs/reviews/change-zzzz-review.md: no run file for it; `git rm` removes it if you do not need it" in out
    )
    assert "change-bbbb-review.md" not in out  # an open run's report is an expected stay: counted, not listed
    assert "4 more files stay as expected (open runs, open entries, release notes)" in out


def test_open_runs_are_listed_with_the_notice(project, capsys):
    _cleanup(project, "--remove")

    out = capsys.readouterr().out
    assert "open runs: change-bbbb" in out
    assert "a run in a worktree may need `ccpr runs land`" in out


def test_no_open_run_means_no_open_run_line(tmp_path, capsys):
    root = make_repo(tmp_path, {run_path("change-aaaa"): run_file_text("change-aaaa")})

    _cleanup(root, "--remove")

    assert "open runs" not in capsys.readouterr().out


def test_failing_hook_restores_every_file_and_says_nothing_was_removed(project, capsys):
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho hook said no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    head = git(project, "rev-parse", "HEAD")

    code = _cleanup(project, "--remove")

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.strip() == "ccpr cleanup: error: hook said no -- nothing was removed"
    assert git(project, "rev-parse", "HEAD") == head
    assert git(project, "status", "--porcelain") == ""
    assert (project / REVIEW).exists()


def test_a_failing_hook_and_a_failing_restore_say_the_files_are_deleted_but_not_committed(project, capsys, monkeypatch):
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho hook said no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    real = gitops.run_nul

    def checkout_fails(repo_root, args, **kwargs):
        if args[0] == "checkout":
            raise gitops.GitError("git checkout failed", stderr="fatal: Unable to create index.lock")
        return real(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run_nul", checkout_fails)

    code = _cleanup(project, "--remove")

    err = capsys.readouterr().err
    assert code == 1
    assert err.startswith("ccpr cleanup: error: the commit failed (hook said no)")
    assert "deleted on disk but not committed" in err
    assert "nothing was removed" not in err
    assert "`ccpr cleanup --remove` again" in err
    assert not (project / REVIEW).exists()


def test_the_last_lines_name_the_commit_and_the_command_that_reads_a_removed_file(project, capsys):
    _cleanup(project, "--remove")

    lines = capsys.readouterr().out.rstrip("\n").split("\n")
    sha = git(project, "rev-parse", "HEAD").strip()
    assert lines[-2] == f"undo it with: git revert {sha[:12]}"
    assert lines[-1].startswith("read a removed file, for example: git show ")


def _printed_read_command(output):
    return output.rstrip("\n").split("\n")[-1].split("for example: ", 1)[1]


@pytest.mark.parametrize("name", ["change-aaaa-review.md", "change-aaaa-my review.md", "change-aaaa-$HOME`x`.md"])
def test_the_printed_command_shows_a_removed_file_whatever_its_name(tmp_path, capsys, name):
    root = make_repo(
        tmp_path,
        {run_path("change-aaaa"): run_file_text("change-aaaa"), f".ccpr-docs/reviews/{name}": "the report\n"},
    )
    _cleanup(root, "--remove")
    printed = _printed_read_command(capsys.readouterr().out)

    shown = subprocess.run(printed, shell=True, cwd=root, capture_output=True, text=True)

    assert shown.returncode == 0, shown.stderr
    assert shown.stdout == "the report\n"


def test_the_printed_command_reads_the_run_file_too_when_it_is_the_only_file(tmp_path, capsys):
    root = make_repo(tmp_path, {run_path("change-aaaa"): run_file_text("change-aaaa")})
    _cleanup(root, "--remove")
    printed = _printed_read_command(capsys.readouterr().out)

    shown = subprocess.run(printed, shell=True, cwd=root, capture_output=True, text=True)

    assert shown.stdout.startswith("---\nrun: change-aaaa\n")


def test_the_run_option_is_accepted_and_ignored(project, capsys):
    assert _cleanup(project, "--run", "change-bbbb") == 0
    assert "would remove" in capsys.readouterr().out


def test_removal_is_refused_while_git_is_busy(project, capsys):
    (project / ".git" / "index.lock").write_text("", encoding="utf-8")

    code = _cleanup(project, "--remove")

    assert code != 0
    assert (project / REVIEW).exists()


def test_a_listing_is_refused_while_git_is_busy_too(project):
    (project / ".git" / "MERGE_HEAD").write_text("0" * 40 + "\n", encoding="utf-8")

    assert _cleanup(project) != 0


def test_a_symlinked_report_directory_never_costs_a_file_outside_the_project(project, tmp_path, capsys):
    outside = tmp_path / "outside"
    write(outside, "change-aaaa-review.md", "outside, must survive\n")
    symlink_dir(project, ".ccpr-docs/reviews", outside)

    code = _cleanup(project, "--remove")

    out = capsys.readouterr().out
    assert code == 0
    assert (outside / "change-aaaa-review.md").read_text(encoding="utf-8") == "outside, must survive\n"
    assert ".ccpr-docs/reviews is a symlink or not a directory, not followed" in out
    assert head_files(project) >= {REVIEW}


def test_a_symlinked_ccpr_docs_directory_never_costs_a_file_outside_the_project(project, tmp_path, capsys):
    outside = tmp_path / "outside"
    write(outside, "reviews/change-aaaa-review.md", "outside, must survive\n")
    write(outside, "project/stack.md", "outside project doc\n")
    symlink_dir(project, ".ccpr-docs", outside)

    code = _cleanup(project, "--remove")

    assert code == 0
    assert (outside / "reviews/change-aaaa-review.md").read_text(encoding="utf-8") == "outside, must survive\n"
    assert (outside / "project/stack.md").exists()
    assert os.path.islink(project / ".ccpr-docs")


def test_a_file_deleted_by_hand_is_removed_by_the_commit_but_stays_missing_after_a_failure(project):
    (project / ".ccpr-docs/reviews/change-aaaa-review.md").unlink()
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    assert _cleanup(project, "--remove") == 1

    assert not (project / REVIEW).exists()
    assert (project / entry_path(FP1)).exists()


def test_a_repository_without_commits_has_nothing_to_remove(tmp_path, capsys):
    root = init_repo(tmp_path / "empty")

    assert _cleanup(root, "--remove") == 0
    assert "nothing to remove" in capsys.readouterr().out


def test_a_removal_of_400_closed_runs_is_one_commit_and_two_scans(tmp_path):
    files = {}
    for i in range(400):
        run_id = f"change-{i:04x}"
        files[run_path(run_id)] = run_file_text(run_id)
        files[f".ccpr-docs/reviews/{run_id}-review.md"] = "r\n"
    root = make_repo(tmp_path, files)
    before = _commit_count(root)

    assert _cleanup(root, "--remove") == 0

    assert _commit_count(root) == before + 1
    assert head_files(root) == {"README.md"}


def test_the_other_commands_work_on_a_cleaned_project_and_on_a_fresh_clone_of_it(tmp_path):
    project_root = make_project(tmp_path / "work")
    first = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0
    assert run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    entry = project_root / ENTRIES / f"{FP1}.md"
    write(project_root, f"{ENTRIES}/{FP1}.md", entry_text(FP1, "converted"))
    commit_all(project_root, "closed entry")
    assert (project_root / run_path(first)).exists()

    removal = run_ccpr(project_root, "cleanup", "--remove")
    assert removal.returncode == 0, removal.stderr
    assert not (project_root / run_path(first)).exists() and not entry.exists()

    clone = tmp_path / "work" / "clone"
    git(tmp_path / "work", "clone", "-q", str(project_root), str(clone))
    for where in (project_root, clone):
        for command in (("status",), ("runs",), ("inbox",), ("check",)):
            result = run_ccpr(where, *command)
            assert result.returncode in (0, 3), (where.name, command, result.stdout, result.stderr)
            assert "Traceback" not in result.stderr
    started = run_ccpr(clone, "runs", "start", "bugfix", "--json")
    assert started.returncode == 0, started.stderr


def _sparse_project(project, extra_reports=4):
    for number in range(extra_reports):
        write(project, f".ccpr-docs/reviews/change-aaaa-review-{number}.md")
    commit_all(project, "more reports")
    git(project, "sparse-checkout", "set", "--cone", ".ccpr-state/runs", ".ccpr-state/inbox/entries")


def test_a_sparse_checkout_removes_what_is_inside_and_names_the_rest_per_directory(project, capsys):
    _sparse_project(project)

    code = _cleanup(project, "--remove")

    out = capsys.readouterr().out
    assert code == 0
    assert "removed 1 run files, 0 report files, 2 inbox entries in commit" in out
    assert (
        f"  .ccpr-docs/reviews/: 6 files, {cleanup.SKIP_WORKTREE_REASON}" in out
    )  # 4 + the review + the open run's report
    assert "change-aaaa-review-1.md" not in out
    assert head_files(project) >= {REVIEW, ".ccpr-docs/reviews/change-aaaa-review-3.md"}
    assert run_path("change-aaaa") not in head_files(project)


def test_a_single_hidden_file_is_named_by_its_path(project, capsys):
    git(project, "update-index", "--skip-worktree", REVIEW)

    _cleanup(project)

    assert f"  {REVIEW}: {cleanup.SKIP_WORKTREE_REASON}" in capsys.readouterr().out


def test_json_of_a_sparse_checkout_keeps_every_hidden_path(project, capsys):
    _sparse_project(project)

    _cleanup(project, "--json")

    kept = {k["path"]: k["reason"] for k in json.loads(capsys.readouterr().out)["kept"]}
    hidden = [path for path, reason in kept.items() if reason == cleanup.SKIP_WORKTREE_REASON]
    assert sorted(hidden) == sorted(
        [
            REVIEW,
            ".ccpr-docs/reviews/change-bbbb-review.md",
            *(f".ccpr-docs/reviews/change-aaaa-review-{n}.md" for n in range(4)),
        ]
    )


def test_assume_unchanged_files_are_not_grouped(project, capsys):
    for number in range(2):
        write(project, f".ccpr-docs/reviews/change-aaaa-review-{number}.md")
    commit_all(project, "more reports")
    for name in ("change-aaaa-review-0.md", "change-aaaa-review-1.md"):
        git(project, "update-index", "--assume-unchanged", f".ccpr-docs/reviews/{name}")

    _cleanup(project)

    out = capsys.readouterr().out
    assert f"  .ccpr-docs/reviews/change-aaaa-review-0.md: {cleanup.ASSUME_UNCHANGED_REASON}" in out
    assert f"  .ccpr-docs/reviews/change-aaaa-review-1.md: {cleanup.ASSUME_UNCHANGED_REASON}" in out


def test_a_report_with_a_backslash_goes_and_the_edited_file_it_looks_like_stays(project, capsys):
    write(project, ".ccpr-docs/reviews/change-aaaa-x\\y.md", "backslash report\n")
    write(project, ".ccpr-docs/reviews/change-aaaa-x/y.md", "in a subdirectory\n")
    commit_all(project, "two look-alikes")
    (project / ".ccpr-docs" / "reviews" / "change-aaaa-x" / "y.md").write_text("edited\n", encoding="utf-8")

    assert ".ccpr-docs/reviews/change-aaaa-x\\y.md" in head_files(project)

    code = _cleanup(project, "--remove")

    assert code == 0
    assert not (project / ".ccpr-docs" / "reviews" / "change-aaaa-x\\y.md").exists()
    assert ".ccpr-docs/reviews/change-aaaa-x\\y.md" not in head_files(project)
    assert ".ccpr-docs/reviews/change-aaaa-x/y.md" in head_files(project)
    assert (project / ".ccpr-docs" / "reviews" / "change-aaaa-x" / "y.md").read_text(encoding="utf-8") == "edited\n"
