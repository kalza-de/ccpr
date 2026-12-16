"""`cleanup.plan`: which files of closed runs and closed inbox entries may go, and which stay named."""

import os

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
from _engine_test_helpers import commit_all, git, init_repo
from ccpr.engine import cleanup

FP1, FP2, FP3 = "0123456789abcdef", "123456789abcdef0", "23456789abcdef01"


def _kept(plan):
    return {k.path: k for k in plan.kept}


@pytest.fixture
def project(tmp_path):
    return make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa", "closed"),
            run_path("change-bbbb"): run_file_text("change-bbbb", "open"),
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
            ".ccpr-docs/retros/change-aaaa-retro-0.md": "r\n",
            ".ccpr-docs/bugfix/change-aaaa-triage.md": "r\n",
            ".ccpr-docs/releases/change-aaaa-close.md": "r\n",
            ".ccpr-docs/releases/change-aaaa-release-notes.md": "notes\n",
            ".ccpr-docs/publications/change-aaaa-log.md": "r\n",
            ".ccpr-docs/test-env/change-aaaa-test-env.md": "r\n",
            ".ccpr-docs/reviews/change-bbbb-review.md": "open run report\n",
            ".ccpr-docs/project/stack.md": "project doc\n",
            entry_path(FP1): entry_text(FP1, "converted"),
            entry_path(FP2): entry_text(FP2, "rejected"),
            entry_path(FP3): entry_text(FP3, "open"),
        },
    )


def test_closed_run_files_and_reports_are_removable(project):
    plan = cleanup.plan(project)

    assert plan.runs == [run_path("change-aaaa")]
    assert plan.run_ids == ["change-aaaa"]
    assert plan.reports == [
        ".ccpr-docs/bugfix/change-aaaa-triage.md",
        ".ccpr-docs/publications/change-aaaa-log.md",
        ".ccpr-docs/releases/change-aaaa-close.md",
        ".ccpr-docs/retros/change-aaaa-retro-0.md",
        ".ccpr-docs/reviews/change-aaaa-review.md",
        ".ccpr-docs/test-env/change-aaaa-test-env.md",
    ]
    assert plan.entries == [entry_path(FP1), entry_path(FP2)]


def test_open_run_files_and_reports_stay(project):
    plan = cleanup.plan(project)

    assert run_path("change-bbbb") not in plan.removable
    assert ".ccpr-docs/reviews/change-bbbb-review.md" not in plan.removable
    kept = _kept(plan)
    assert kept[run_path("change-bbbb")].expected
    assert kept[".ccpr-docs/reviews/change-bbbb-review.md"].reason == "run change-bbbb is open"
    assert plan.open_runs == ["change-bbbb"]


def test_open_inbox_entries_stay(project):
    plan = cleanup.plan(project)

    assert entry_path(FP3) not in plan.removable
    assert _kept(plan)[entry_path(FP3)].reason == "entry is open"


def test_project_documents_and_release_notes_stay(project):
    plan = cleanup.plan(project)

    assert ".ccpr-docs/project/stack.md" not in plan.removable
    assert ".ccpr-docs/project/stack.md" not in _kept(plan)
    notes = ".ccpr-docs/releases/change-aaaa-release-notes.md"
    assert notes not in plan.removable
    assert _kept(plan)[notes].expected


def test_project_directory_is_not_scanned_even_with_a_run_named_file(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa"),
            ".ccpr-docs/project/change-aaaa-notes.md": "mine\n",
        },
    )

    assert cleanup.plan(root).removable == [run_path("change-aaaa")]


@pytest.mark.parametrize("change", ["modify", "stage", "retype"])
def test_a_file_that_differs_from_head_stays_and_is_named(project, change):
    report = ".ccpr-docs/reviews/change-aaaa-review.md"
    path = project / report
    if change == "retype":
        path.unlink()
        (project / "other.txt").write_text("t\n", encoding="utf-8")
        os.symlink(project / "other.txt", path)
    else:
        path.write_text("edited\n", encoding="utf-8")
        if change == "stage":
            git(project, "add", report)

    plan = cleanup.plan(project)

    assert report not in plan.removable
    assert _kept(plan)[report].reason == "changed since the last commit; commit or restore it first"


def test_an_untracked_file_is_never_listed(project):
    write(project, ".ccpr-docs/reviews/change-aaaa-extra.md")
    write(project, entry_path("3456789abcdef012"), entry_text("3456789abcdef012", "converted"))

    plan = cleanup.plan(project)

    assert ".ccpr-docs/reviews/change-aaaa-extra.md" not in plan.removable + [k.path for k in plan.kept]
    assert entry_path("3456789abcdef012") not in plan.removable


def test_changed_run_file_and_entry_stay(project):
    (project / run_path("change-aaaa")).write_text(run_file_text("change-aaaa") + "\nedit\n", encoding="utf-8")
    (project / entry_path(FP1)).write_text(entry_text(FP1, "converted") + "edit\n", encoding="utf-8")

    plan = cleanup.plan(project)

    assert plan.runs == [] and plan.entries == [entry_path(FP2)]
    kept = _kept(plan)
    assert kept[run_path("change-aaaa")].reason.startswith("changed since")
    assert kept[entry_path(FP1)].reason.startswith("changed since")
    # the report of a run whose file is changed stays too, and says why
    assert kept[".ccpr-docs/reviews/change-aaaa-review.md"].reason == "run change-aaaa has uncommitted changes"


def test_symlink_and_gitlink_stay(tmp_path):
    root = make_repo(tmp_path, {run_path("change-aaaa"): run_file_text("change-aaaa")})
    (root / "target.md").write_text("t\n", encoding="utf-8")
    (root / ".ccpr-docs/reviews").mkdir(parents=True)
    os.symlink("../../target.md", root / ".ccpr-docs/reviews/change-aaaa-review.md")
    sub = tmp_path / "sub"
    init_repo(sub)
    write(sub, "f", "f\n")
    commit_all(sub, "sub")
    git(
        root,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        str(sub),
        ".ccpr-docs/retros/change-aaaa-retro-0.md",
    )
    commit_all(root, "links")

    plan = cleanup.plan(root)

    kept = _kept(plan)
    assert kept[".ccpr-docs/reviews/change-aaaa-review.md"].reason == "a symlink or submodule, not touched"
    assert kept[".ccpr-docs/retros/change-aaaa-retro-0.md"].reason == "a symlink or submodule, not touched"
    assert plan.reports == []


@pytest.mark.parametrize("deletion", ["worktree", "index"])
def test_a_file_already_deleted_is_removable_so_an_interrupted_cleanup_finishes(project, deletion):
    report = ".ccpr-docs/reviews/change-aaaa-review.md"
    if deletion == "worktree":
        (project / report).unlink()
    else:
        git(project, "rm", "-q", report)

    plan = cleanup.plan(project)

    assert report in plan.reports


REPORT_PATH = ".ccpr-docs/reviews/change-aaaa-review.md"


def test_a_report_removed_from_the_index_but_still_on_disk_stays_with_its_edit(project):
    report = ".ccpr-docs/reviews/change-aaaa-review.md"
    git(project, "rm", "-q", "--cached", report)
    (project / report).write_text("my edit\n", encoding="utf-8")

    plan = cleanup.plan(project)
    cleanup.remove(project, plan)

    reason = _kept(plan)[report].reason
    assert "removed from git's index but still on disk" in reason
    assert "commit that removal or `git add` it back" in reason
    assert report not in plan.removable
    assert (project / report).read_text(encoding="utf-8") == "my edit\n"


def test_a_run_file_removed_from_the_index_but_still_on_disk_stays_with_its_reports(project):
    git(project, "rm", "-q", "--cached", run_path("change-aaaa"))

    plan = cleanup.plan(project)
    cleanup.remove(project, plan)

    assert run_path("change-aaaa") not in plan.removable
    assert "removed from git's index but still on disk" in _kept(plan)[run_path("change-aaaa")].reason
    assert _kept(plan)[REPORT_PATH].reason == "run change-aaaa has uncommitted changes"
    assert (project / run_path("change-aaaa")).exists() and (project / REPORT_PATH).exists()


def test_deleted_run_and_entry_files_are_judged_by_their_content_in_head(project):
    (project / run_path("change-aaaa")).unlink()
    (project / run_path("change-bbbb")).unlink()
    (project / entry_path(FP1)).unlink()
    (project / entry_path(FP3)).unlink()

    plan = cleanup.plan(project)

    assert run_path("change-aaaa") in plan.runs and run_path("change-bbbb") not in plan.runs
    assert entry_path(FP1) in plan.entries and entry_path(FP3) not in plan.entries
    assert plan.open_runs == ["change-bbbb"]


def test_deleted_run_file_that_is_not_utf8_in_head_stays(tmp_path):
    root = init_repo(tmp_path / "repo")
    path = root / run_path("change-aaaa")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"---\nrun: \xff\xfe\n---\n")
    commit_all(root, "state")
    path.unlink()

    plan = cleanup.plan(root)

    assert plan.runs == []
    assert _kept(plan)[run_path("change-aaaa")].reason.startswith("does not load")


def test_report_matching_an_open_run_by_shared_prefix_stays(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa", "closed"),
            run_path("change-aaaa-bbbb"): run_file_text("change-aaaa-bbbb", "open"),
            ".ccpr-docs/reviews/change-aaaa-bbbb-review.md": "r\n",
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
        },
    )

    plan = cleanup.plan(root)

    assert plan.reports == [".ccpr-docs/reviews/change-aaaa-review.md"]
    assert _kept(plan)[".ccpr-docs/reviews/change-aaaa-bbbb-review.md"].reason == "run change-aaaa-bbbb is open"


def test_report_without_run_file_stays_and_is_named(project):
    write(project, ".ccpr-docs/reviews/change-zzzz-review.md")
    write(project, ".ccpr-docs/reviews/notes.md")
    commit_all(project, "orphans")

    plan = cleanup.plan(project)

    kept = _kept(plan)
    for name in ("change-zzzz-review.md", "notes.md"):
        assert kept[f".ccpr-docs/reviews/{name}"].reason.startswith("no run file for it")
        assert not kept[f".ccpr-docs/reviews/{name}"].expected


def test_run_file_that_does_not_load_stays_and_its_reports_stay(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): "not a run file at all\n",
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
        },
    )

    plan = cleanup.plan(root)

    assert plan.removable == []
    kept = _kept(plan)
    assert kept[run_path("change-aaaa")].reason == "does not load; `ccpr runs abandon` removes it"
    assert kept[".ccpr-docs/reviews/change-aaaa-review.md"].reason == "run change-aaaa does not load"
    assert not kept[".ccpr-docs/reviews/change-aaaa-review.md"].expected


def test_unrecognised_files_in_the_scanned_directories_are_named(project):
    write(project, f"{ENTRIES}/readme.txt")
    write(project, ".ccpr-state/runs/notes.txt")
    write(project, ".ccpr-docs/reviews/sub/change-aaaa-review.md")
    commit_all(project, "strangers")

    kept = _kept(cleanup.plan(project))

    assert kept[f"{ENTRIES}/readme.txt"].reason == "not an inbox entry"
    assert kept[".ccpr-state/runs/notes.txt"].reason == "not a run file"
    assert kept[".ccpr-docs/reviews/sub/change-aaaa-review.md"].reason == "in a subdirectory, not written by ccpr"


def test_gitkeep_is_not_named(tmp_path):
    root = make_repo(
        tmp_path,
        {f"{d}/.gitkeep": "" for d in (".ccpr-state/runs", ENTRIES, ".ccpr-docs/reviews")},
    )

    plan = cleanup.plan(root)

    assert plan.removable == [] and plan.kept == []


def test_invalid_inbox_entry_stays(tmp_path):
    bad_name = "not-a-fingerprint"
    root = make_repo(
        tmp_path,
        {
            entry_path(FP1): "no frontmatter\n",
            f"{ENTRIES}/{bad_name}.md": entry_text(FP2, "converted"),
            entry_path(FP3): entry_text("ffffffffffffffff", "converted"),
        },
    )

    plan = cleanup.plan(root)

    assert plan.entries == []
    for path in (entry_path(FP1), f"{ENTRIES}/{bad_name}.md", entry_path(FP3)):
        assert _kept(plan)[path].reason == "does not load; `ccpr inbox` names the problem"


def test_rejected_directory_is_counted_and_never_listed(tmp_path):
    root = make_repo(
        tmp_path,
        {
            f"{REJECTED}/one.md": "x\n",
            f"{REJECTED}/one.md.reason": "why\n",
            f"{REJECTED}/two.md": "x\n",
            f"{REJECTED}/.gitkeep": "",
        },
    )

    plan = cleanup.plan(root)

    assert plan.rejected_count == 2
    assert plan.removable == [] and plan.kept == []


@pytest.mark.parametrize(
    "linked, files",
    [
        (".ccpr-docs/reviews", {".ccpr-docs/reviews/change-aaaa-review.md": "r\n"}),
        (".ccpr-docs", {".ccpr-docs/reviews/change-aaaa-review.md": "r\n"}),
        (".ccpr-state", {".ccpr-state/inbox/entries/" + FP1 + ".md": entry_text(FP1, "converted")}),
        (".ccpr-state/runs", {run_path("change-aaaa"): run_file_text("change-aaaa")}),
        (".ccpr-state/inbox/entries", {entry_path(FP1): entry_text(FP1, "converted")}),
    ],
)
def test_a_symlinked_directory_is_never_followed_and_its_files_are_not_removable(tmp_path, linked, files):
    root = make_repo(tmp_path, files)
    outside = tmp_path / "outside"
    for rel in files:
        write(outside, rel[len(linked) + 1 :], "outside file, must survive\n")
    symlink_dir(root, linked, outside)

    plan = cleanup.plan(root)

    assert plan.removable == []
    assert [k.path for k in plan.kept if k.path in files] == []
    assert plan.kept
    assert all("is a symlink or not a directory, not followed" in k.reason for k in plan.kept)


def test_a_repository_without_commits_has_nothing_to_remove(tmp_path):
    root = init_repo(tmp_path / "repo")

    plan = cleanup.plan(root)

    assert plan.removable == [] and plan.kept == [] and plan.rejected_count == 0


def test_several_hundred_runs_cost_a_fixed_number_of_git_calls(tmp_path, monkeypatch):
    files = {}
    for i in range(300):
        run_id = f"change-{i:04x}"
        files[run_path(run_id)] = run_file_text(run_id)
        files[f".ccpr-docs/reviews/{run_id}-review.md"] = "r\n"
    root = make_repo(tmp_path, files)
    calls = []
    real = cleanup.gitops.run_nul
    monkeypatch.setattr(cleanup.gitops, "run_nul", lambda *a, **k: calls.append(a[1][0]) or real(*a, **k))

    plan = cleanup.plan(root)

    assert len(plan.runs) == 300 and len(plan.reports) == 300
    assert calls == ["ls-tree", "status", "ls-files"]


def test_remove_commits_the_plan_and_names_runs_and_counts_in_the_body(project):
    plan = cleanup.plan(project)

    sha = cleanup.remove(project, plan)

    assert sha == git(project, "rev-parse", "HEAD").strip()
    message = git(project, "log", "-1", "--format=%B").strip()
    assert message.startswith("chore(ccpr): cleanup closed runs and inbox entries\n\n")
    assert "runs: 1, report files: 6, inbox entries: 2" in message
    assert "change-aaaa" in message
    assert head_files(project) >= {run_path("change-bbbb"), entry_path(FP3), ".ccpr-docs/project/stack.md"}
    assert run_path("change-aaaa") not in head_files(project)


def test_the_message_body_holds_400_run_ids(tmp_path):
    files = {run_path(f"change-{i:04x}"): run_file_text(f"change-{i:04x}") for i in range(400)}
    root = make_repo(tmp_path, files)

    cleanup.remove(root, cleanup.plan(root))

    message = git(root, "log", "-1", "--format=%B")
    assert all(f"change-{i:04x}" in message for i in range(400))
    assert max(len(line) for line in message.split("\n")) <= 100


def test_a_failing_commit_raises_cleanup_error_and_leaves_every_file(project):
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    with pytest.raises(cleanup.CleanupError) as raised:
        cleanup.remove(project, cleanup.plan(project))

    assert "no" in str(raised.value)
    assert git(project, "status", "--porcelain") == ""


def test_a_symlinked_run_file_stays_and_so_do_the_reports_of_its_run(tmp_path):
    root = make_repo(
        tmp_path,
        {
            ".ccpr-state/real.md": run_file_text("change-aaaa"),
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
        },
    )
    (root / ".ccpr-state/runs").mkdir()
    os.symlink("../real.md", root / run_path("change-aaaa"))
    commit_all(root, "link")

    plan = cleanup.plan(root)

    assert plan.removable == []
    kept = _kept(plan)
    assert kept[run_path("change-aaaa")].reason == "a symlink or submodule, not touched"
    assert kept[".ccpr-docs/reviews/change-aaaa-review.md"].reason == "run change-aaaa is a symlink or submodule"


def test_a_run_file_behind_a_symlinked_runs_directory_is_never_read(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa", "open"),
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
        },
    )
    outside = tmp_path / "outside"
    write(outside, "change-aaaa.md", run_file_text("change-aaaa", "closed"))
    symlink_dir(root, ".ccpr-state/runs", outside)

    plan = cleanup.plan(root)

    assert plan.removable == []
    assert plan.open_runs == []
    assert _kept(plan)[".ccpr-docs/reviews/change-aaaa-review.md"].reason.startswith("no run file for it")


def test_an_open_run_file_not_yet_committed_keeps_the_reports_of_its_run(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa", "closed"),
            run_path("change-zzzz"): run_file_text("change-zzzz", "open"),
            ".ccpr-docs/reviews/change-aaaa-review.md": "r\n",
            ".ccpr-docs/reviews/change-yyyy-review.md": "r\n",
        },
    )
    write(root, run_path("change-yyyy"), run_file_text("change-yyyy", "open"))

    plan = cleanup.plan(root)

    assert plan.reports == [".ccpr-docs/reviews/change-aaaa-review.md"]
    assert _kept(plan)[".ccpr-docs/reviews/change-yyyy-review.md"].reason == "run change-yyyy is open"
    assert plan.open_runs == ["change-yyyy", "change-zzzz"]


def test_an_untracked_file_in_the_runs_directory_counts_only_when_its_name_is_a_run_id(tmp_path):
    root = make_repo(
        tmp_path,
        {
            run_path("change-aaaa"): run_file_text("change-aaaa"),
            ".ccpr-docs/reviews/Not_A_Run-review.md": "r\n",
            ".ccpr-docs/reviews/broken-1234-review.md": "r\n",
        },
    )
    write(root, ".ccpr-state/runs/Not_A_Run.md", run_file_text("change-aaaa", "open"))
    write(root, ".ccpr-state/runs/broken-1234.md", "not a run\n")

    plan = cleanup.plan(root)

    kept = _kept(plan)
    assert plan.runs == [run_path("change-aaaa")]
    assert kept[".ccpr-docs/reviews/broken-1234-review.md"].reason == "run broken-1234 does not load"
    assert kept[".ccpr-docs/reviews/Not_A_Run-review.md"].reason.startswith("no run file for it")


REPORT = ".ccpr-docs/reviews/change-aaaa-review.md"


def test_an_edited_assume_unchanged_report_stays_with_its_edit_and_names_the_flag(project):
    git(project, "update-index", "--assume-unchanged", REPORT)
    (project / REPORT).write_text("my edit\n", encoding="utf-8")

    plan = cleanup.plan(project)
    cleanup.remove(project, plan)

    reason = _kept(plan)[REPORT].reason
    assert "assume-unchanged" in reason and "`git update-index --no-assume-unchanged`" in reason
    assert REPORT not in plan.removable
    assert (project / REPORT).read_text(encoding="utf-8") == "my edit\n"
    assert REPORT in head_files(project)


def test_a_skip_worktree_report_stays_and_names_the_flag(project):
    git(project, "update-index", "--skip-worktree", REPORT)

    plan = cleanup.plan(project)

    reason = _kept(plan)[REPORT].reason
    assert "skip-worktree" in reason and "`git update-index --no-skip-worktree`" in reason
    assert "`git sparse-checkout disable`" in reason
    assert REPORT not in plan.removable


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_flagged_run_file_stays_and_keeps_the_reports_of_its_run(project, flag):
    git(project, "update-index", flag, run_path("change-aaaa"))

    plan = cleanup.plan(project)

    assert run_path("change-aaaa") not in plan.removable
    assert REPORT not in plan.removable
    assert run_path("change-aaaa") in _kept(plan)
    assert _kept(plan)[REPORT].reason == "run change-aaaa is hidden from `git status`"
    assert not plan.reports


def test_a_flagged_open_run_file_still_reads_as_open(project):
    git(project, "update-index", "--assume-unchanged", run_path("change-bbbb"))

    plan = cleanup.plan(project)

    assert plan.open_runs == ["change-bbbb"]
    assert _kept(plan)[run_path("change-bbbb")].expected


def test_a_flagged_inbox_entry_stays_and_names_the_flag(project):
    git(project, "update-index", "--assume-unchanged", entry_path(FP1))

    plan = cleanup.plan(project)

    assert "assume-unchanged" in _kept(plan)[entry_path(FP1)].reason
    assert entry_path(FP1) not in plan.removable


def test_the_files_inside_a_real_sparse_checkout_are_removed_and_the_rest_stays_named(project):
    git(project, "sparse-checkout", "set", "--cone", ".ccpr-state/runs", ".ccpr-state/inbox/entries")
    assert not (project / REPORT).exists() and (project / run_path("change-aaaa")).exists()

    plan = cleanup.plan(project)
    sha = cleanup.remove(project, plan)

    assert run_path("change-aaaa") in plan.runs and entry_path(FP1) in plan.entries
    assert plan.reports == []
    assert "skip-worktree" in _kept(plan)[REPORT].reason
    assert git(project, "rev-parse", "HEAD").strip() == sha
    assert run_path("change-aaaa") not in head_files(project) and entry_path(FP1) not in head_files(project)
    assert REPORT in head_files(project)


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("h", cleanup.ASSUME_UNCHANGED_REASON),
        ("S", cleanup.SKIP_WORKTREE_REASON),
        ("s", cleanup.SKIP_WORKTREE_REASON),  # skip-worktree and assume-unchanged together, as older git prints it
        ("H", None),
    ],
)
def test_each_tag_of_ls_files_v_has_its_reason(tmp_path, monkeypatch, tag, expected):
    monkeypatch.setattr(cleanup.gitops, "run_nul", lambda *a, **k: [f"{tag} {REPORT}", "H other.md"])

    assert cleanup._hidden(tmp_path).get(REPORT) == expected
    assert "other.md" not in cleanup._hidden(tmp_path)
