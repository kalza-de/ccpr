"""Tests for `ccpr.install.legacy` -- detection of submodule-era entries."""

import json

from ccpr.install.legacy import find_legacy_entries


def _settings(project, data):
    (project / ".claude").mkdir(parents=True, exist_ok=True)
    (project / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")


def _hook(command):
    return {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": command}]}]}}


def test_python3_on_a_hooks_script_outside_the_ccpr_dir_is_a_finding(tmp_path):
    _settings(tmp_path, _hook('python3 "$CLAUDE_PROJECT_DIR/vendor/hooks/prompt_status.py"'))

    (finding,) = find_legacy_entries(tmp_path)

    assert finding == '.claude/settings.json: hook command python3 "$CLAUDE_PROJECT_DIR/vendor/hooks/prompt_status.py"'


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
