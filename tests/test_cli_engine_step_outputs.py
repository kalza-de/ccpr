"""`ccpr step done` commits the step's own declared `outputs:` by explicit path
(IC-133): writers without a shell cannot commit, and nothing else commits a
phase document, so the engine does it as part of recording the step.
"""

from _cli_engine_test_helpers import ccpr_data_dir, git, make_project, run_ccpr

_STEP = "investigate"


def _declare_outputs(project_root, *outputs):
    step_file = next((ccpr_data_dir(project_root) / "phases").glob(f"*/{_STEP}.md"))
    text = step_file.read_text(encoding="utf-8")
    listed = "".join(f"  - {output}\n" for output in outputs)
    step_file.write_text(text.replace("agent: dev\n", f"agent: dev\noutputs:\n{listed}", 1), encoding="utf-8")


def _started_run(tmp_path, *outputs):
    project_root = make_project(tmp_path)
    _declare_outputs(project_root, *outputs)
    run_ccpr(project_root, "runs", "start", "bugfix")
    return project_root


def _write(project_root, rel, content="doc\n"):
    path = project_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_step_done_commits_the_declared_output_and_leaves_an_unrelated_staged_file_alone(tmp_path):
    project_root = _started_run(tmp_path, "docs/out.md")
    _write(project_root, "docs/out.md")
    _write(project_root, "mine.txt")
    git(project_root, "add", "mine.txt")

    result = run_ccpr(project_root, "step", "done", _STEP)

    assert result.returncode == 0, result.stderr
    assert git(project_root, "log", "--format=%s", "-2").splitlines()[1].startswith("docs(ccpr):")
    assert git(project_root, "show", "--name-only", "--format=", "HEAD~1").split() == ["docs/out.md"]
    assert git(project_root, "diff", "--cached", "--name-only").split() == ["mine.txt"]


def test_step_done_refuses_when_a_declared_output_is_missing_and_records_nothing(tmp_path):
    project_root = _started_run(tmp_path, "docs/out.md", "docs/other.md")
    _write(project_root, "docs/out.md")
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "step", "done", _STEP)

    assert result.returncode == 1
    assert "docs/other.md" in result.stderr
    assert "docs/out.md" not in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head
    _write(project_root, "docs/other.md")
    assert run_ccpr(project_root, "step", "done", _STEP).returncode == 0  # not recorded before, so repeatable


def test_step_done_with_a_tracked_unchanged_output_makes_no_doc_commit(tmp_path):
    project_root = _started_run(tmp_path, "docs/out.md")
    _write(project_root, "docs/out.md")
    git(project_root, "add", "docs/out.md")
    git(project_root, "commit", "-q", "-m", "docs: out")

    result = run_ccpr(project_root, "step", "done", _STEP)

    assert result.returncode == 0, result.stderr
    assert git(project_root, "log", "--format=%s", "-1").startswith("chore(ccpr):")
    assert git(project_root, "log", "--format=%s", "-2").splitlines()[1] == "docs: out"


def test_step_done_resolves_the_placeholders_in_a_declared_output(tmp_path):
    project_root = _started_run(tmp_path, "docs/{phase}/{iteration}.md")
    phase = next((ccpr_data_dir(project_root) / "phases").glob(f"*/{_STEP}.md")).parent.name
    _write(project_root, f"docs/{phase}/0.md")

    result = run_ccpr(project_root, "step", "done", _STEP)

    assert result.returncode == 0, result.stderr
    assert git(project_root, "show", "--name-only", "--format=", "HEAD~1").split() == [f"docs/{phase}/0.md"]


def _refused(tmp_path, output, prepare):
    project_root = _started_run(tmp_path, output)
    prepare(project_root)
    head = git(project_root, "rev-parse", "HEAD")
    result = run_ccpr(project_root, "step", "done", _STEP)
    assert result.returncode == 1
    assert git(project_root, "rev-parse", "HEAD") == head
    return result.stderr


def test_step_done_refuses_a_directory_output_instead_of_committing_everything_in_it(tmp_path):
    stderr = _refused(tmp_path, ".", lambda root: _write(root, "unrelated.txt"))

    assert "not a file" in stderr


def test_step_done_refuses_an_output_that_is_gitignored(tmp_path):
    def prepare(root):
        _write(root, ".gitignore", "docs/\n")
        _write(root, "docs/out.md")

    stderr = _refused(tmp_path, "docs/out.md", prepare)

    assert "docs/out.md" in stderr and "ignored" in stderr


def test_step_done_refuses_an_output_behind_a_symlinked_directory(tmp_path):
    def prepare(root):
        _write(root, "real/out.md")
        (root / "docs").symlink_to(root / "real")

    stderr = _refused(tmp_path, "docs/out.md", prepare)

    assert "symlink" in stderr


def test_step_done_refuses_an_output_outside_the_project(tmp_path):
    stderr = _refused(tmp_path, "../out.md", lambda root: None)

    assert "escapes the project root" in stderr


def test_step_done_without_declared_outputs_commits_none_of_the_other_dirty_files(tmp_path):
    project_root = _started_run(tmp_path)
    _write(project_root, "mine.txt")
    _write(project_root, "wip.txt")
    git(project_root, "add", "mine.txt")

    result = run_ccpr(project_root, "step", "done", _STEP)

    assert result.returncode == 0, result.stderr
    committed = git(project_root, "show", "--name-only", "--format=", "HEAD").split()
    assert len(committed) == 1 and committed[0].startswith(".ccpr-state/runs/")
    assert git(project_root, "diff", "--cached", "--name-only").split() == ["mine.txt"]
    assert git(project_root, "status", "--porcelain", "wip.txt").startswith("??")
