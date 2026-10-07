"""Tests for `ccpr.install.settings` -- `.claude/settings.json` merge."""

import json
import os
import subprocess
import sys

import pytest

from ccpr.install import settings as settings_module
from ccpr.install.settings import (
    DENIED_TOOL,
    PERMISSION_RULES,
    InvalidSettingsError,
    hook_command,
    merge_settings,
)
from ccpr.schema.hook_registry import HookRegistry, HookRegistryEntry

TWO_ENTRY_REGISTRY = HookRegistry(
    hooks=[
        HookRegistryEntry(event="PreToolUse", script="fixture_guard.py", matcher="Bash", timeout=15),
        HookRegistryEntry(event="Stop", script="fixture_stop_guard.py"),
    ]
)

EMPTY_REGISTRY = HookRegistry(hooks=[])

GUARD_COMMAND_TEMPLATE = (
    'python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/{script}"; rc=$?; '
    '[ "$rc" -eq 0 ] || [ "$rc" -eq 2 ] || '
    '{{ echo "ccpr guard {script}: exited $rc -- failed closed" >&2; exit 2; }}; '
    'exit "$rc"'
)
LEGACY_COMMAND_TEMPLATE = 'python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/{script}"'


def _settings_path(project_root):
    return project_root / ".claude" / "settings.json"


def _read_settings(project_root):
    return json.loads(_settings_path(project_root).read_text(encoding="utf-8"))


def test_fresh_settings_json_is_created_with_exact_hook_shape(tmp_path):
    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert result.created_file is True
    data = _read_settings(tmp_path)

    assert data["hooks"]["PreToolUse"] == [
        {
            "matcher": "Bash",
            "hooks": [
                {
                    "type": "command",
                    "command": GUARD_COMMAND_TEMPLATE.format(script="fixture_guard.py"),
                    "timeout": 15,
                }
            ],
        }
    ]
    assert data["hooks"]["Stop"] == [
        {
            "hooks": [
                {
                    "type": "command",
                    "command": GUARD_COMMAND_TEMPLATE.format(script="fixture_stop_guard.py"),
                    "timeout": 30,
                }
            ],
        }
    ]
    # No matcher concept for Stop -- key must be absent entirely, not "".
    assert "matcher" not in data["hooks"]["Stop"][0]


def test_fresh_settings_json_denies_sendmessage_and_sets_no_default_mode(tmp_path):
    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    assert data["permissions"]["deny"][0] == DENIED_TOOL
    assert "defaultMode" not in data["permissions"]


def test_fresh_settings_json_gets_exactly_the_permission_rules(tmp_path):
    merge_settings(tmp_path, EMPTY_REGISTRY)

    permissions = _read_settings(tmp_path)["permissions"]
    assert permissions["deny"] == [
        "SendMessage",
        "Edit(.ccpr-state/runs/**)",
        "Edit(.claude/settings.json)",
        "Edit(.claude/settings.local.json)",
    ]
    assert permissions["ask"] == [
        "Bash(ccpr decide:*)",
        "Bash(ccpr runs abandon:*)",
        "Bash(ccpr runs upgrade:*)",
        "Bash(ccpr gate-manual:*)",
        "Bash(.ccpr/bin/ccpr decide:*)",
        "Bash(.ccpr/bin/ccpr runs abandon:*)",
        "Bash(.ccpr/bin/ccpr runs upgrade:*)",
        "Bash(.ccpr/bin/ccpr gate-manual:*)",
    ]
    assert permissions["allow"] == ["Bash(ccpr:*)"]


def test_permission_rules_keep_user_entries_and_never_duplicate(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(
        json.dumps(
            {
                "permissions": {
                    "deny": ["Bash(rm -rf /)", "Edit(.claude/settings.json)"],
                    "ask": ["Bash(git push:*)"],
                    "allow": ["Bash(ls:*)"],
                }
            }
        ),
        encoding="utf-8",
    )

    merge_settings(tmp_path, EMPTY_REGISTRY)
    first = settings_path.read_text(encoding="utf-8")
    result = merge_settings(tmp_path, EMPTY_REGISTRY)

    assert result.changed is False
    assert settings_path.read_text(encoding="utf-8") == first
    permissions = json.loads(first)["permissions"]
    for kind, rules in PERMISSION_RULES.items():
        for rule in rules:
            assert permissions[kind].count(rule) == 1
    assert "Bash(rm -rf /)" in permissions["deny"]
    assert "Bash(git push:*)" in permissions["ask"]
    assert "Bash(ls:*)" in permissions["allow"]


def test_permission_list_that_is_not_an_array_is_rejected(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(json.dumps({"permissions": {"ask": "x"}}), encoding="utf-8")

    with pytest.raises(InvalidSettingsError):
        merge_settings(tmp_path, EMPTY_REGISTRY)


def test_empty_registry_creates_no_hooks_key(tmp_path):
    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    assert "hooks" not in data


def test_file_ends_with_2_space_indent_and_trailing_newline(tmp_path):
    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    text = _settings_path(tmp_path).read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert not text.endswith("}\n\n")
    assert '\n  "' in text  # 2-space indent


def test_second_run_is_byte_identical(tmp_path):
    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    before = _settings_path(tmp_path).read_bytes()

    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert result.created_file is False
    assert _settings_path(tmp_path).read_bytes() == before


def test_second_run_does_not_write_the_file(tmp_path, monkeypatch):
    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    writes = []
    monkeypatch.setattr(settings_module, "write_atomic", lambda *args, **kwargs: writes.append(args))

    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert writes == []
    assert result.changed is False


def test_a_run_that_adds_a_hook_writes_the_file_and_reports_a_change(tmp_path):
    merge_settings(tmp_path, EMPTY_REGISTRY)

    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert result.changed is True


def test_foreign_entries_are_preserved_and_ccpr_hooks_added_once_on_rerun(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    original = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Edit",
                    "hooks": [{"type": "command", "command": "echo project-owned-hook", "timeout": 5}],
                }
            ]
        },
        "permissions": {
            "deny": ["Bash(rm -rf /)"],
            "defaultMode": "acceptEdits",
        },
        "someOtherProjectSetting": {"nested": True},
    }
    settings_path.write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")

    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    once = _read_settings(tmp_path)
    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    twice = _read_settings(tmp_path)

    assert once == twice  # idempotent at the JSON-value level

    # Foreign entries untouched.
    assert {
        "matcher": "Edit",
        "hooks": [{"type": "command", "command": "echo project-owned-hook", "timeout": 5}],
    } in twice["hooks"]["PreToolUse"]
    assert "Bash(rm -rf /)" in twice["permissions"]["deny"]
    assert twice["permissions"]["defaultMode"] == "acceptEdits"
    assert twice["someOtherProjectSetting"] == {"nested": True}

    # ccpr's own entries present exactly once.
    ccpr_groups = [g for g in twice["hooks"]["PreToolUse"] if g.get("matcher") == "Bash"]
    assert len(ccpr_groups) == 1
    assert DENIED_TOOL in twice["permissions"]["deny"]
    assert twice["permissions"]["deny"].count(DENIED_TOOL) == 1


def test_shrinking_registry_removes_the_dropped_hook_but_keeps_foreign_ones(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    original = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Edit", "hooks": [{"type": "command", "command": "echo foreign", "timeout": 5}]}
            ]
        }
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    one_entry_registry = HookRegistry(
        hooks=[HookRegistryEntry(event="PreToolUse", script="fixture_guard.py", matcher="Bash", timeout=15)]
    )
    merge_settings(tmp_path, one_entry_registry)

    data = _read_settings(tmp_path)
    assert "Stop" not in data["hooks"]
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert any("fixture_guard.py" in c for c in commands)
    assert any(c == "echo foreign" for c in commands)
    assert not any("fixture_stop_guard.py" in c for c in commands)


def test_invalid_json_raises_and_leaves_file_untouched(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(InvalidSettingsError):
        merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert settings_path.read_text(encoding="utf-8") == "{not valid json"


def test_non_object_json_raises_and_leaves_file_untouched(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("[1, 2, 3]", encoding="utf-8")

    with pytest.raises(InvalidSettingsError):
        merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert settings_path.read_text(encoding="utf-8") == "[1, 2, 3]"


def test_symlink_at_settings_path_is_refused_not_read_through(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    secret = tmp_path.parent / "secret.json"
    secret.write_text('{"api_key": "super-secret"}', encoding="utf-8")
    settings_path.symlink_to(secret)

    with pytest.raises(InvalidSettingsError):
        merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    # The symlink target must never be modified, and the symlink
    # itself must still point where it did (never replaced/followed).
    assert secret.read_text(encoding="utf-8") == '{"api_key": "super-secret"}'
    assert settings_path.is_symlink()
    assert settings_path.resolve() == secret.resolve()


def test_foreign_hook_command_merely_containing_the_marker_substring_survives(tmp_path):
    # A foreign command that happens to *mention* /.ccpr/hooks/ (e.g. a
    # log message, an unrelated tool's own path) must not be mistaken
    # for a ccpr-generated one -- only an exact match of the generated
    # template counts.
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    foreign_command = 'echo "look, a path: /.ccpr/hooks/not-actually-mine.py"'
    original = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": foreign_command, "timeout": 5}]}
            ]
        }
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert foreign_command in commands


def test_hook_command_rejects_a_script_name_it_did_not_generate_itself(tmp_path):
    # Defense in depth: HookRegistryEntry.validate() already rejects
    # this at the schema/loader boundary, but hook_command() must not
    # rely solely on that -- a HookRegistry can be constructed
    # directly (bypassing the loader's validate() call), so the
    # command-string builder re-checks its own input.
    with pytest.raises(ValueError):
        hook_command('evil.py"; rm -rf ~ #')


def test_hook_command_rejects_a_trailing_newline_script_name():
    # Pentest LOW-003 (IC-58): Python's `$` matches just before a
    # single trailing "\n" at the end of a string, so a naive
    # `^...$` shape check (SAFE_SCRIPT_PATTERN) let "fixture_guard.py\n"
    # through even though it isn't the exact filename shape claimed.
    with pytest.raises(ValueError):
        hook_command("fixture_guard.py\n")


def test_a_command_with_a_trailing_newline_is_not_treated_as_ccprs_own(tmp_path):
    # Same LOW-003 bypass, one layer up: _HOOK_COMMAND_RE (built from
    # SAFE_SCRIPT_PATTERN) is also anchored with `^...$` and matched
    # via `.match()` -- a command string that differs from the exact
    # ccpr-generated shape by only a trailing newline must not be
    # mistaken for ccpr's own (see the module docstring's "exact
    # match" merge-identity contract, mirroring
    # test_foreign_hook_command_merely_containing_the_marker_substring_survives
    # above for the substring case).
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    almost_own_command = hook_command("fixture_guard.py") + "\n"
    original = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": almost_own_command, "timeout": 5}]}
            ]
        }
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert almost_own_command in commands


def _run_hook_command(command, project_dir, path_dir):
    env = {"PATH": str(path_dir), "CLAUDE_PROJECT_DIR": str(project_dir)}
    return subprocess.run(["/bin/sh", "-c", command], env=env, capture_output=True, text=True, timeout=30)


def _install_script(project_dir, body):
    hooks_dir = project_dir / ".ccpr" / "hooks"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "fixture_guard.py").write_text(body, encoding="utf-8")


def _python3_bin_dir(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    os.symlink(sys.executable, bin_dir / "python3")
    return bin_dir


def _python3_stub_dir(tmp_path, exit_code):
    bin_dir = tmp_path / "stub-bin"
    bin_dir.mkdir()
    stub = bin_dir / "python3"
    stub.write_text(f"#!/bin/sh\necho 'pyenv: python3: command not found' >&2\nexit {exit_code}\n")
    stub.chmod(0o755)
    return bin_dir


def test_guard_command_fails_closed_with_exit_2_when_python3_is_missing(tmp_path):
    empty_path = tmp_path / "empty-path"
    empty_path.mkdir()

    completed = _run_hook_command(hook_command("fixture_guard.py"), tmp_path, empty_path)

    assert completed.returncode == 2
    assert "ccpr guard fixture_guard.py: exited 127 -- failed closed" in completed.stderr


@pytest.mark.parametrize("launcher_exit", [1, 126, 127, 139])
def test_guard_command_fails_closed_when_python3_exists_but_cannot_run_the_script(tmp_path, launcher_exit):
    stub_dir = _python3_stub_dir(tmp_path, launcher_exit)

    completed = _run_hook_command(hook_command("fixture_guard.py"), tmp_path, stub_dir)

    assert completed.returncode == 2
    assert f"ccpr guard fixture_guard.py: exited {launcher_exit} -- failed closed" in completed.stderr


def test_guard_command_passes_exit_0_through_unchanged(tmp_path):
    _install_script(tmp_path, "import sys\nsys.stdout.write('{\"ok\": true}')\n")

    completed = _run_hook_command(hook_command("fixture_guard.py"), tmp_path, _python3_bin_dir(tmp_path))

    assert completed.returncode == 0
    assert completed.stdout == '{"ok": true}'
    assert "failed closed" not in completed.stderr


def test_guard_command_passes_exit_2_through_unchanged(tmp_path):
    _install_script(tmp_path, "import sys\nsys.stderr.write('script blocked')\nsys.exit(2)\n")

    completed = _run_hook_command(hook_command("fixture_guard.py"), tmp_path, _python3_bin_dir(tmp_path))

    assert completed.returncode == 2
    assert completed.stderr == "script blocked"


def test_guard_command_maps_any_other_script_exit_to_2(tmp_path):
    _install_script(tmp_path, "import sys\nsys.exit(7)\n")

    completed = _run_hook_command(hook_command("fixture_guard.py"), tmp_path, _python3_bin_dir(tmp_path))

    assert completed.returncode == 2
    assert "ccpr guard fixture_guard.py: exited 7 -- failed closed" in completed.stderr


def test_guard_command_delivers_stdin_to_the_script(tmp_path):
    _install_script(tmp_path, "import sys\nsys.stdout.write(sys.stdin.read())\n")
    env = {"PATH": str(_python3_bin_dir(tmp_path)), "CLAUDE_PROJECT_DIR": str(tmp_path)}

    completed = subprocess.run(
        ["/bin/sh", "-c", hook_command("fixture_guard.py")],
        env=env,
        input='{"tool_name": "Bash"}',
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert completed.returncode == 0
    assert completed.stdout == '{"tool_name": "Bash"}'


def test_context_hook_command_stays_a_bare_python3_invocation():
    assert hook_command("context/session_start.py") == LEGACY_COMMAND_TEMPLATE.format(
        script="context/session_start.py"
    )


def test_rerun_replaces_legacy_bare_guard_entry_instead_of_duplicating_it(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    legacy = LEGACY_COMMAND_TEMPLATE.format(script="fixture_guard.py")
    original = {
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": legacy, "timeout": 15}]}]
        }
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    data = _read_settings(tmp_path)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert commands == [hook_command("fixture_guard.py")]
    assert result.hooks_unchanged == ["PreToolUse/fixture_guard.py"]
    assert result.hooks_added == ["Stop/fixture_stop_guard.py"]


def test_guard_command_with_a_mismatched_script_in_the_message_is_not_ccprs_own(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    odd = GUARD_COMMAND_TEMPLATE.format(script="a.py").replace("hooks/a.py", "hooks/b.py")
    original = {
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": odd, "timeout": 5}]}]}
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert odd in commands
