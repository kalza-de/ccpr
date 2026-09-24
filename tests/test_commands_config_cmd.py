"""Tests for `ccpr config detect|write|show` (IC-29).

Calls `ccpr.commands.config_cmd.run()` in-process against a plain
`--project <tmp_path>` -- no `.ccpr/` submodule layout is needed here
since these commands never touch a run, only `ccpr.config.yml` itself.
`ccpr_root` is this repo's own worktree root (REPO_ROOT): it ships no
regulatory packs yet (`regulatory/` only has `.gitkeep`), which is
exactly what the "unknown regulatory pack" test below relies on.
"""

import json
import subprocess
from pathlib import Path

import pytest

from ccpr.commands import config_cmd

REPO_ROOT = Path(__file__).resolve().parent.parent
MINIMAL_ANSWERS = "work_items:\n  provider: files\ncompanion_level: phase\n"


def _git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "commit", "-q", "-m", "initial", "--allow-empty")
    return root


def _write_answers(tmp_path, text):
    path = tmp_path / "answers.yml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    return _init_repo(tmp_path / "project")


def _run(capsys, *args, ccpr_root=REPO_ROOT):
    exit_code = config_cmd.run(list(args), ccpr_root)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


# --------------------------------------------------------------- detect


def test_detect_prints_json_detection_result(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert "python" in payload["languages"]


def test_detect_plain_text_output_mentions_languages(capsys, project):
    (project / "go.mod").write_text("module x\n\ngo 1.21\n", encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "go" in out


def test_detect_unknown_project_dir_is_a_usage_error(capsys, tmp_path):
    code, out, err = _run(capsys, "detect", "--project", str(tmp_path / "does-not-exist"))

    assert code == 2
    assert "no such directory" in err


# ----------------------------------------------------------------- show


def test_show_refuses_to_follow_a_symlinked_config_path(capsys, project, tmp_path):
    # A planted `ccpr.config.yml -> /etc/passwd`-style symlink must
    # never be silently dereferenced and its target's content printed.
    target = tmp_path / "outside-secret.txt"
    target.write_text("top secret content\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 1
    assert "symlink" in err.lower()
    assert "top secret content" not in out
    assert "top secret content" not in err


def test_show_no_config_file_exits_ok_with_informational_message(capsys, project):
    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0
    assert "no ccpr.config.yml" in out.lower()


def test_show_a_valid_config(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "companion_level: phase" in out


def test_show_json(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["exists"] is True
    assert payload["config"]["companion_level"] == "phase"


def test_show_invalid_config_exits_with_validation_error(capsys, project):
    (project / "ccpr.config.yml").write_text("version: 1\n", encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 1
    assert "missing required field" in err.lower() or "work_items" in err


# ---------------------------------------------------------------- write


def test_write_refuses_to_follow_a_symlinked_config_path_and_writes_nothing(capsys, project, tmp_path):
    # If `ccpr.config.yml` is itself a symlink an attacker planted (a
    # malicious PR checkout, a poisoned dependency postinstall), the
    # diff-source read must not silently disclose the target's
    # content, and the "existing config" load must not follow it either.
    target = tmp_path / "outside-secret.txt"
    target.write_text("top secret content\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "symlink" in err.lower()
    assert "top secret content" not in out
    assert "top secret content" not in err
    # write_atomic()'s Path.replace() would have replaced the symlink
    # inode itself rather than following it -- but this must refuse
    # before ever reaching that point, so the symlink is untouched too.
    assert (project / "ccpr.config.yml").is_symlink()


def test_write_writes_a_new_config_from_detection_plus_answers(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    config_path = project / "ccpr.config.yml"
    assert config_path.is_file()
    text = config_path.read_text(encoding="utf-8")
    assert "companion_level: phase" in text
    assert "pytest -q" in text  # detected python suggestion, no override given


def test_write_project_type_answer_is_recorded_with_detected_git_host(capsys, project):
    _git(project, "remote", "add", "origin", "https://github.com/example/repo.git")
    answers = _write_answers(project, MINIMAL_ANSWERS + "project_type: service\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "type: service" in text
    assert "git_host: github" in text


def test_write_dry_run_writes_nothing_but_shows_a_diff(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert not (project / "ccpr.config.yml").is_file()
    assert "companion_level: phase" in out


def test_write_reconfigure_shows_a_diff_against_the_existing_config_and_preserves_version(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 3\nwork_items:\n  provider: files\ncompanion_level: step\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "-companion_level: step" in out
    assert "+companion_level: phase" in out
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "version: 3" in text


def test_write_reconfigure_preserves_project_type_when_answers_only_change_git_host(capsys, project):
    # Code review finding: an answers file that names only git_host
    # (exactly what phases/setup/ask.md's item 6 describes -- "only
    # ask git host if detect reported unknown") must not silently drop
    # a previously-recorded project.type just because it wasn't
    # repeated.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "project:\n  type: library\n  git_host: other\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "git_host: github\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "type: library" in text
    assert "git_host: github" in text


def test_write_reconfigure_preserves_existing_commands_when_answers_omit_them(capsys, project):
    # A reconfigure that doesn't mention `commands` must not silently
    # replace a hand-tuned command with a fresh (possibly different,
    # possibly empty) detection guess.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "commands:\n  tests: my-custom-test-runner\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "my-custom-test-runner" in text


def test_write_reconfigure_preserves_regulatory_and_default_playbook_when_omitted(capsys, project):
    ccpr_root = project.parent / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "default_playbook: bugfix\nregulatory:\n  - gdpr\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), ccpr_root=ccpr_root
    )

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "default_playbook: bugfix" in text
    assert "- gdpr" in text


def test_write_answers_can_explicitly_clear_a_previously_set_list_field(capsys, project, tmp_path):
    # An explicit empty list (`regulatory: []`) is different from
    # omitting the field entirely -- omitting it carries the existing
    # value over (see the preservation test above), but this must
    # still be able to *remove* a previously-set value on request.
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nregulatory:\n  - gdpr\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory: []\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), ccpr_root=ccpr_root
    )

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "gdpr" not in text
    assert "regulatory" not in text  # an empty list is dropped entirely when rendering, like any other None


def test_write_invalid_answers_exit_1_and_nothing_written(capsys, project):
    answers = _write_answers(project, "companion_level: not-a-real-level\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()


def test_write_a_raw_token_field_in_answers_is_rejected_and_never_written(capsys, project):
    answers = _write_answers(
        project,
        "work_items:\n"
        "  provider: youtrack\n"
        "  youtrack:\n"
        "    base_url: https://example.invalid\n"
        "    project: CCP\n"
        "    token: super-secret-do-not-write-me\n"
        "companion_level: phase\n",
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "super-secret-do-not-write-me" not in out
    assert "super-secret-do-not-write-me" not in err


def test_write_missing_answers_file_is_a_usage_error(capsys, project):
    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(project / "nope.yml"))

    assert code == 2
    assert not (project / "ccpr.config.yml").is_file()


def test_write_unknown_regulatory_pack_is_rejected_and_nothing_written(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - some-pack-that-does-not-exist\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "some-pack-that-does-not-exist" in err


def test_write_accepts_a_regulatory_pack_that_actually_resolves(capsys, project, tmp_path):
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), ccpr_root=ccpr_root
    )

    assert code == 0, err
    assert "gdpr" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_rejects_a_regulatory_pack_whose_file_fails_to_parse(capsys, project, tmp_path):
    # A shallow "does a file with this stem exist" check would accept
    # this -- the gate's own resolution (ccpr.engine.gate.load_regulatory_pack)
    # additionally requires the file to actually parse as a valid
    # RegulatoryPack, and ccpr config write must apply the exact same
    # check so it never writes a config the gate later rejects.
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\n---\n# GDPR (missing required 'criteria' field)\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), ccpr_root=ccpr_root
    )

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "gdpr" in err


def test_write_rejects_a_regulatory_pack_name_that_is_not_kebab_case(capsys, project, tmp_path):
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "GDPR.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - GDPR\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), ccpr_root=ccpr_root
    )

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()


def test_write_json_output_reports_written_and_diff(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["written"] is True
    assert payload["config"]["companion_level"] == "phase"
