"""Tests for `ccpr.install.legacy` -- detection of submodule-era entries."""

import json

from ccpr.install.legacy import find_legacy_entries


def _settings(project, data):
    (project / ".claude").mkdir(parents=True, exist_ok=True)
    (project / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")


def _hook(command):
    return {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": command}]}]}}


def test_python3_on_a_hooks_script_outside_the_ccpr_dir_is_no_finding(tmp_path):
    _settings(tmp_path, _hook('python3 "$CLAUDE_PROJECT_DIR/vendor/hooks/prompt_status.py"'))
    assert find_legacy_entries(tmp_path) == []

    _settings(tmp_path, _hook("python3 .claude/hooks/my_guard.py"))
    assert find_legacy_entries(tmp_path) == []


def test_a_hook_command_in_the_ccpr_hooks_dir_is_a_finding_without_python3(tmp_path):
    _settings(tmp_path, _hook('bash "$CLAUDE_PROJECT_DIR/.ccpr/hooks/x.sh"'))

    (finding,) = find_legacy_entries(tmp_path)

    assert finding == '.claude/settings.json: hook command bash "$CLAUDE_PROJECT_DIR/.ccpr/hooks/x.sh"'


def test_a_hook_command_with_a_newline_is_one_folded_finding_line(tmp_path):
    _settings(tmp_path, _hook("cd x\npython3 .ccpr/hooks/a.py"))

    (finding,) = find_legacy_entries(tmp_path)

    assert finding == ".claude/settings.json: hook command cd x python3 .ccpr/hooks/a.py"


def test_a_permission_rule_with_a_newline_is_one_folded_finding_line(tmp_path):
    _settings(tmp_path, {"permissions": {"allow": ["Bash(.ccpr/bin/ccpr\nstatus)"]}})

    (finding,) = find_legacy_entries(tmp_path)

    assert finding == ".claude/settings.json: permissions.allow rule Bash(.ccpr/bin/ccpr status)"


def test_a_quoted_or_slash_terminated_submodule_path_is_the_same_finding(tmp_path):
    for path_value in ('".ccpr"', ".ccpr/"):
        (tmp_path / ".gitmodules").write_text(f'[submodule "c"]\n\tpath = {path_value}\n')

        assert find_legacy_entries(tmp_path) == [".gitmodules: submodule path .ccpr"]


def test_ccpr_hook_commands_of_the_package_format_are_no_finding(tmp_path):
    _settings(tmp_path, _hook("ccpr hook team-guard"))

    assert find_legacy_entries(tmp_path) == []


def test_unreadable_or_malformed_files_yield_no_finding(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    (tmp_path / ".gitmodules").write_bytes(b"\xff\xfe")

    assert find_legacy_entries(tmp_path) == []


def test_a_submodule_at_another_path_is_no_finding(tmp_path):
    (tmp_path / ".gitmodules").write_text('[submodule "x"]\n\tpath = vendor/.ccpr-tools\n')

    assert find_legacy_entries(tmp_path) == []


def test_a_linked_claude_dir_is_not_read_through_and_gives_no_finding(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "settings.json").write_text(
        json.dumps(_hook('bash "$CLAUDE_PROJECT_DIR/.ccpr/hooks/x.sh"')), encoding="utf-8"
    )
    project = tmp_path / "project"
    project.mkdir()
    (project / ".claude").symlink_to(outside)

    assert find_legacy_entries(project) == []
