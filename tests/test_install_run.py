"""Tests for `ccpr.install.run` -- the `ccpr init` orchestrator."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ccpr.install.run import EXIT_FAILURE, EXIT_OK, EXIT_USAGE_ERROR, run_init

FIXTURE_CCPR_ROOT = Path(__file__).resolve().parent / "fixtures" / "ccpr_root"


@pytest.fixture
def ccpr_root(tmp_path):
    dest = tmp_path / "ccpr_root"
    shutil.copytree(FIXTURE_CCPR_ROOT, dest)
    return dest


@pytest.fixture
def git_project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True, text=True)
    return root


def _no_prompt(prompt):
    raise AssertionError(f"must not prompt: {prompt}")


def _snapshot(project_root):
    files = {}
    for path in sorted(project_root.rglob("*")):
        if path.is_file():
            files[str(path.relative_to(project_root))] = path.read_bytes()
    return files


def test_fresh_init_succeeds_and_writes_the_expected_layout(ccpr_root, git_project_root):
    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_OK, outcome.errors
    assert (git_project_root / ".ccpr-local" / "recipes" / ".gitkeep").is_file()
    assert (git_project_root / ".ccpr-state" / "runs" / ".gitkeep").is_file()
    assert (git_project_root / ".ccpr-state" / "inbox" / "incoming" / ".gitkeep").is_file()
    assert (git_project_root / ".claude" / "agents" / "agent-one.md").is_file()
    assert (git_project_root / ".claude" / "agents" / "agent-two.md").is_file()
    assert (git_project_root / ".claude" / "settings.json").is_file()


def test_second_run_is_byte_identical(ccpr_root, git_project_root):
    run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)
    before = _snapshot(git_project_root)

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_OK, outcome.errors
    assert _snapshot(git_project_root) == before


def test_settings_report_says_created_then_unchanged(ccpr_root, git_project_root):
    first = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)
    second = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert any(m.startswith("settings.json: created,") for m in first.messages)
    assert any(m.startswith("settings.json: unchanged,") for m in second.messages)


def test_non_git_project_non_interactive_fails_without_prompting_and_without_a_git_init_hint(ccpr_root, tmp_path):
    project_root = tmp_path / "not-a-repo"
    project_root.mkdir()

    outcome = run_init(data_root=ccpr_root, project=project_root, non_interactive=True, input_fn=_no_prompt)

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any(str(project_root) in e and "not inside a git repository" in e for e in outcome.errors)
    assert not any("git init" in e for e in outcome.errors)
    assert not (project_root / ".git").exists()


def test_non_git_project_without_a_terminal_fails_like_non_interactive(ccpr_root, tmp_path):
    project_root = tmp_path / "not-a-repo"
    project_root.mkdir()

    outcome = run_init(
        data_root=ccpr_root, project=project_root, non_interactive=False, input_fn=_no_prompt, stdin_isatty=False
    )

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any(str(project_root) in e for e in outcome.errors)
    assert not any("git init" in e for e in outcome.errors)
    assert not (project_root / ".git").exists()


def test_non_git_project_interactive_yes_runs_git_init_and_proceeds(ccpr_root, tmp_path):
    project_root = tmp_path / "not-a-repo-yet"
    project_root.mkdir()

    outcome = run_init(
        data_root=ccpr_root,
        project=project_root,
        non_interactive=False,
        input_fn=lambda _prompt: "y",
        stdin_isatty=True,
    )

    assert outcome.exit_code == EXIT_OK, outcome.errors
    assert (project_root / ".git").is_dir()
    assert outcome.project_root == project_root.resolve()


def test_the_git_init_prompt_names_the_resolved_absolute_path_of_the_start_directory(ccpr_root, tmp_path, monkeypatch):
    (tmp_path / "real").mkdir()
    monkeypatch.chdir(tmp_path)
    prompts = []

    outcome = run_init(
        data_root=ccpr_root,
        project=Path("real") / ".." / "real",
        non_interactive=False,
        input_fn=lambda prompt: prompts.append(prompt) or "n",
        stdin_isatty=True,
    )

    assert outcome.exit_code == EXIT_FAILURE
    assert len(prompts) == 1
    assert str((tmp_path / "real").resolve()) in prompts[0]
    assert ".." not in prompts[0]
    assert not (tmp_path / "real" / ".git").exists()


def test_without_project_the_start_directory_is_claude_project_dir_then_the_working_directory(
    ccpr_root, git_project_root, tmp_path, monkeypatch
):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(git_project_root))

    from_env = run_init(data_root=ccpr_root, project=None, non_interactive=True)

    monkeypatch.delenv("CLAUDE_PROJECT_DIR")
    (git_project_root / "sub").mkdir()
    monkeypatch.chdir(git_project_root / "sub")
    from_cwd = run_init(data_root=ccpr_root, project=None, non_interactive=True)

    assert from_env.exit_code == EXIT_OK, from_env.errors
    assert from_cwd.exit_code == EXIT_OK, from_cwd.errors
    assert from_env.project_root == from_cwd.project_root == git_project_root.resolve()
    assert not (git_project_root / "sub" / ".claude").exists()


def test_without_project_outside_a_git_repository_the_error_names_the_working_directory(ccpr_root, tmp_path):
    outcome = run_init(data_root=ccpr_root, project=None, non_interactive=True, input_fn=_no_prompt)

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any(str(tmp_path) in e for e in outcome.errors)


def _what_git_says(directory):
    """The first non-empty stderr line of git's own refusal for `directory`, untranslated;
    its wording differs between git versions (2.55: "not a git repository: (null)").
    """
    result = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"},
    )
    assert result.returncode != 0, result.stdout
    return next(line.strip() for line in result.stderr.splitlines() if line.strip())


def test_a_git_failure_other_than_not_a_repository_fails_init_loudly_without_the_git_init_offer(ccpr_root, tmp_path):
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / ".git").write_text("gitdir: /nonexistent\n")

    outcome = run_init(
        data_root=ccpr_root, project=broken, non_interactive=False, input_fn=_no_prompt, stdin_isatty=True
    )

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any(str(broken) in e and _what_git_says(broken) in e for e in outcome.errors)
    assert not any("not inside a git repository" in e or "git init" in e for e in outcome.errors)
    assert not (broken / ".git").is_dir()


def test_a_missing_project_directory_is_a_usage_error_without_the_git_init_offer(ccpr_root, tmp_path):
    outcome = run_init(
        data_root=ccpr_root, project=tmp_path / "gone", non_interactive=False, input_fn=_no_prompt, stdin_isatty=True
    )

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any("gone" in e and "does not exist" in e for e in outcome.errors)


def test_a_separate_git_dir_project_is_a_usage_error_without_the_git_init_offer(ccpr_root, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(
        ["git", "init", "-q", "--separate-git-dir", str(tmp_path / "elsewhere")], cwd=work, check=True, capture_output=True
    )

    outcome = run_init(
        data_root=ccpr_root, project=work, non_interactive=False, input_fn=_no_prompt, stdin_isatty=True
    )

    assert outcome.exit_code == EXIT_USAGE_ERROR
    assert any(str(work) in e and "not named .git" in e for e in outcome.errors)


def test_agent_conflict_fails_the_run(ccpr_root, git_project_root):
    dest_dir = git_project_root / ".claude" / "agents"
    dest_dir.mkdir(parents=True)
    (dest_dir / "agent-one.md").write_text("project-authored, not a ccpr copy\n")

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert any("agent-one.md" in e for e in outcome.errors)
    assert (dest_dir / "agent-one.md").read_text() == "project-authored, not a ccpr copy\n"


def test_failing_self_test_check_fails_the_run(ccpr_root, git_project_root):
    # An invalid ccpr.config.yml passes every earlier setup step (it
    # isn't read until the final self-test) but must still fail the
    # whole run -- the self-test result is the run's last word, not
    # just advisory logging.
    (git_project_root / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert any("self-test" in e for e in outcome.errors)
    self_test_ids = {r["id"] for r in outcome.self_test_results}
    assert "config-invalid:work_items" in self_test_ids


def test_invalid_settings_json_fails_and_leaves_file_untouched(ccpr_root, git_project_root):
    settings_path = git_project_root / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("{not valid json", encoding="utf-8")

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert settings_path.read_text(encoding="utf-8") == "{not valid json"


def test_unexpected_exception_in_a_step_exits_cleanly_not_a_crash(ccpr_root, git_project_root, monkeypatch):
    # A tool meant to "run safely in CI" must never surface a raw
    # traceback for a bug in one of its own steps -- run_init() has an
    # outer catch-all specifically so an exception type nobody
    # anticipated still produces a clean, reportable failure.
    import ccpr.install.run as run_mod

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(run_mod.layout_mod, "ensure_layout", boom)

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert any("boom" in e for e in outcome.errors)


def test_a_symlinked_ccpr_state_subdir_fails_init_with_a_clean_message(ccpr_root, git_project_root):
    """A hostile clone/merge delivering `.ccpr-state/runs` as a symlink
    (IC-61) must fail `ccpr init` with a specific, actionable error --
    not the generic `run_init()` catch-all's "unexpected error: ..."
    wording, which is reserved for a genuinely unanticipated bug.
    """
    outside_target = git_project_root.parent / "outside-target"
    outside_target.mkdir()
    (git_project_root / ".ccpr-state").mkdir()
    (git_project_root / ".ccpr-state" / "runs").symlink_to(outside_target)

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert any("symlink" in e.lower() for e in outcome.errors)
    assert not any("unexpected error" in e.lower() for e in outcome.errors)
    assert list(outside_target.iterdir()) == []


def test_a_symlinked_ccpr_local_fails_init_with_a_clean_message(ccpr_root, git_project_root):
    """Same refusal as the `.ccpr-state/runs` case above, for the other
    directory `ensure_layout()` scaffolds (`.ccpr-local/recipes`,
    IC-61 residual) -- routed through the same generic
    `ccpr_paths.UnsafeStatePathError`, so no separate `except` clause
    was needed in `run_init()` to surface it cleanly.
    """
    outside_target = git_project_root.parent / "ccpr-local-outside-target"
    outside_target.mkdir()
    (git_project_root / ".ccpr-local").symlink_to(outside_target)

    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    assert outcome.exit_code == EXIT_FAILURE
    assert any("symlink" in e.lower() for e in outcome.errors)
    assert not any("unexpected error" in e.lower() for e in outcome.errors)
    assert list(outside_target.iterdir()) == []


def test_json_summary_is_valid_json_and_reports_ok(ccpr_root, git_project_root):
    outcome = run_init(data_root=ccpr_root, project=git_project_root, non_interactive=True)

    payload = outcome.as_json_dict()
    encoded = json.dumps(payload)
    decoded = json.loads(encoded)
    assert decoded["ok"] is True
    assert decoded["exit_code"] == EXIT_OK
