"""Passing a gate commits the phase's declared outputs by explicit path
(IC-134): a document edited after the phase's last `step done` (evidence the
human brings after the verdict, the holistic report) was committed by nobody,
because the gate pass committed only the run state.
"""

import json

from _cli_engine_test_helpers import ccpr_data_dir, git, make_project, run_ccpr

_DOC = ".ccpr-docs/bugfix/{run}-triage.md"


def _declare_phase_output(project_root, output):
    manifest = ccpr_data_dir(project_root) / "phases" / "triage" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("outputs: []", f"outputs:\n  - {output}", 1), encoding="utf-8")


def _write(project_root, rel, content="doc\n"):
    path = project_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _start_run(project_root):
    run_ccpr(project_root, "runs", "start", "bugfix")
    return json.loads(run_ccpr(project_root, "status", "--json").stdout)["run"]


def _commits(project_root, count):
    """The last `count` commits, newest first, as `(subject, [files])`."""
    log = git(project_root, "log", "--name-only", "--format=@%s", f"-{count}")
    lines = [chunk.splitlines() for chunk in log.split("@")[1:]]
    return [(subject, [name for name in files if name]) for subject, *files in lines]


def _run_at_triage_gate(tmp_path, output=_DOC):
    """A started bugfix run whose triage steps are done and outcome recorded."""
    project_root = make_project(tmp_path)
    _declare_phase_output(project_root, output)
    run_id = _start_run(project_root)
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "bug").returncode == 0
    return project_root, run_id


def _pass_gate(project_root):
    return run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")


def test_gate_pass_commits_a_phase_document_edited_after_the_last_step_done(tmp_path):
    project_root, run_id = _run_at_triage_gate(tmp_path)
    doc = f".ccpr-docs/bugfix/{run_id}-triage.md"
    _write(project_root, doc, "evidence the human brought after the verdict\n")
    _write(project_root, "mine.txt")
    git(project_root, "add", "mine.txt")

    result = _pass_gate(project_root)

    assert result.returncode == 0, result.stderr
    gate_commit, doc_commit = _commits(project_root, 2)
    assert doc_commit[0].startswith("docs(ccpr):") and doc_commit[1] == [doc]
    assert doc not in gate_commit[1]  # a commit of its own, before the gate-pass commit
    assert git(project_root, "status", "--porcelain", "--", doc) == ""
    assert git(project_root, "diff", "--cached", "--name-only").split() == ["mine.txt"]


def test_gate_pass_with_a_missing_declared_output_commits_nothing_and_still_passes(tmp_path):
    project_root, _run_id = _run_at_triage_gate(tmp_path)

    result = _pass_gate(project_root)

    assert result.returncode == 0, result.stderr
    assert _commits(project_root, 2)[1][0].startswith("chore(ccpr):")  # the outcome, not a doc commit


def test_gate_pass_with_an_unchanged_tracked_output_makes_no_doc_commit(tmp_path):
    project_root, run_id = _run_at_triage_gate(tmp_path)
    doc = f".ccpr-docs/bugfix/{run_id}-triage.md"
    _write(project_root, doc)
    git(project_root, "add", doc)
    git(project_root, "commit", "-q", "-m", "docs: triage")

    result = _pass_gate(project_root)

    assert result.returncode == 0, result.stderr
    assert git(project_root, "log", "--format=%s", "-2").splitlines()[1] == "docs: triage"


def test_gate_pass_commits_the_document_before_a_run_close_by_outcome(tmp_path):
    project_root = make_project(tmp_path)
    _declare_phase_output(project_root, _DOC)
    run_id = _start_run(project_root)
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")
    doc = f".ccpr-docs/bugfix/{run_id}-triage.md"
    _write(project_root, doc)

    result = _pass_gate(project_root)

    assert result.returncode == 0, result.stderr
    assert _commits(project_root, 2)[1] == ("docs(ccpr): " + run_id + " triage outputs", [doc])
    assert git(project_root, "status", "--porcelain", "--", doc) == ""


def _refused(tmp_path, output, prepare):
    project_root, _run_id = _run_at_triage_gate(tmp_path, output)
    prepare(project_root)
    head = git(project_root, "rev-parse", "HEAD")
    result = _pass_gate(project_root)
    assert result.returncode == 1
    assert git(project_root, "rev-parse", "HEAD") == head
    return result.stderr


def test_gate_pass_refuses_a_directory_output_instead_of_committing_everything_in_it(tmp_path):
    stderr = _refused(tmp_path, ".", lambda root: _write(root, "unrelated.txt"))

    assert "not a file" in stderr


def test_gate_pass_refuses_a_gitignored_output(tmp_path):
    def prepare(root):
        _write(root, ".gitignore", "docs/\n")
        _write(root, "docs/out.md")

    stderr = _refused(tmp_path, "docs/out.md", prepare)

    assert "ignored" in stderr


def test_gate_pass_commits_an_output_declared_only_by_a_step(tmp_path):
    project_root = make_project(tmp_path)
    step_file = ccpr_data_dir(project_root) / "phases" / "triage" / "investigate.md"
    step_file.write_text(
        step_file.read_text(encoding="utf-8").replace(
            "agent: dev\n", "agent: dev\noutputs:\n  - docs/step-only.md\n", 1
        ),
        encoding="utf-8",
    )
    run_ccpr(project_root, "runs", "start", "bugfix")
    _write(project_root, "docs/step-only.md", "first\n")
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "bug").returncode == 0
    _write(project_root, "docs/step-only.md", "edited after the step\n")

    result = _pass_gate(project_root)

    assert result.returncode == 0, result.stderr
    assert _commits(project_root, 2)[1][1] == ["docs/step-only.md"]
    assert git(project_root, "status", "--porcelain", "--", "docs").strip() == ""


def test_gate_pass_with_fresh_head_commits_a_report_edited_after_the_review(tmp_path):
    """The holistic report is declared by the manifest only and no step commits it;
    an edit after its review is still uncommitted when the gate judges, and passes.
    """
    project_root = make_project(tmp_path)
    manifest = ccpr_data_dir(project_root) / "phases" / "triage" / "manifest.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8")
        .replace("outputs: []", "outputs:\n  - docs/report.md", 1)
        .replace(
            '  - type: manual\n    check: "the outcome is clear"',
            "  - type: artifact\n    path: docs/report.md\n    fresh_head: true",
            1,
        ),
        encoding="utf-8",
    )
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    reviewed = git(project_root, "rev-parse", "HEAD").strip()
    _write(project_root, "docs/report.md", f"---\nreviewed_head: {reviewed}\n---\nreview\n")
    _write(project_root, "docs/report.md", f"---\nreviewed_head: {reviewed}\n---\nreview, edited after\n")

    result = run_ccpr(project_root, "gate")

    assert result.returncode == 0, result.stdout + result.stderr
    gate_commit, doc_commit = _commits(project_root, 2)
    assert doc_commit[1] == ["docs/report.md"] and "docs/report.md" not in gate_commit[1]


def test_gate_records_a_failed_attempt_when_the_fresh_head_report_has_an_invalid_date(tmp_path):
    project_root = make_project(tmp_path)
    manifest = ccpr_data_dir(project_root) / "phases" / "triage" / "manifest.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8")
        .replace("outputs: []", "outputs:\n  - docs/report.md", 1)
        .replace(
            '  - type: manual\n    check: "the outcome is clear"',
            "  - type: artifact\n    path: docs/report.md\n    fresh_head: true",
            1,
        ),
        encoding="utf-8",
    )
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    _write(project_root, "docs/report.md", "---\nreviewed_head: x\nd: 2026-13-45\n---\nreview\n")

    result = run_ccpr(project_root, "gate")

    assert result.returncode == 1 and "unexpected" not in result.stderr, result.stdout + result.stderr
    assert "[fail] exit[0] (artifact)" in result.stdout
    assert "requires valid YAML frontmatter" in result.stdout
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["gate_attempts"] == 1


def test_decide_pass_with_conditions_refuses_an_unusable_output_before_writing_anything(tmp_path):
    project_root = make_project(tmp_path)
    _declare_phase_output(project_root, "docs/out.md")
    _start_run(project_root)
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    for _ in range(3):
        run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=fail:not ready")
    [decision] = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"]
    added = run_ccpr(
        project_root, "item", "add", "--title", "follow-up work", "--type", "task", "--priority", "medium", "--json"
    )
    item_id = json.loads(added.stdout)["fields"]["id"]
    _write(project_root, ".gitignore", "docs/\n")
    _write(project_root, "docs/out.md")
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "decide", decision, "pass-with-conditions", "--item", item_id)

    assert result.returncode == 1
    assert "ignored" in result.stderr and "closing the run" not in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head
    dirty = git(project_root, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").splitlines()
    assert [line for line in dirty if not line.endswith("workitems.lock")] == []
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["decisions_open"] == [decision] and status["deferred_items"] == []
