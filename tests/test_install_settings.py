"""Tests for `ccpr.install.settings` -- `.claude/settings.json` merge."""

import json
import os

import pytest

from ccpr.install import settings as settings_module
from ccpr.install.settings import (
    DENIED_TOOL,
    PERMISSION_RULES,
    InvalidSettingsError,
    context_command,
    guard_command,
    hook_command,
    merge_settings,
)
from ccpr.schema.hook_registry import HookRegistry, HookRegistryEntry

TWO_ENTRY_REGISTRY = HookRegistry(
    hooks=[
        HookRegistryEntry(event="PreToolUse", name="team-guard", matcher="Bash", timeout=15),
        HookRegistryEntry(event="Stop", name="prompt-status"),
    ]
)

EMPTY_REGISTRY = HookRegistry(hooks=[])

GUARD_COMMAND_TEMPLATE = (
    'ccpr hook {name} || {{ rc=$?; [ "$rc" -eq 2 ] && exit 2; '
    'echo "ccpr hook {name} failed closed with exit code $rc '
    '(127 means ccpr is not on PATH); run ccpr --version to diagnose" >&2; exit 2; }}'
)
CONTEXT_COMMAND_TEMPLATE = (
    "ccpr hook {name} 2>/dev/null || {{ rc=$?; "
    'echo "ccpr hook {name} failed with exit code $rc (127 means ccpr is not on PATH); '
    'run ccpr --version or reproduce with: ccpr hook {name} </dev/null" >&2; exit 1; }}'
)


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
                    "command": GUARD_COMMAND_TEMPLATE.format(name="team-guard"),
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
                    "command": CONTEXT_COMMAND_TEMPLATE.format(name="prompt-status"),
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
        "Edit(ccpr.config.yml)",
    ]
    assert permissions["ask"] == [
        "Bash(ccpr decide:*)",
        "Bash(ccpr runs abandon:*)",
        "Bash(ccpr gate-manual:*)",
        "Bash(ccpr config pin-version:*)",
        "Bash(ccpr config permission-mode:*)",
    ]
    assert permissions["allow"] == ["Bash(ccpr:*)"]


def test_config_permission_mode_is_a_human_only_ask_rule():
    assert "Bash(ccpr config permission-mode:*)" in PERMISSION_RULES["ask"]
    assert "Bash(ccpr config permission-mode:*)" not in PERMISSION_RULES["allow"]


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
            "PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "echo foreign", "timeout": 5}]}]
        }
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)
    one_entry_registry = HookRegistry(
        hooks=[HookRegistryEntry(event="PreToolUse", name="team-guard", matcher="Bash", timeout=15)]
    )
    merge_settings(tmp_path, one_entry_registry)

    data = _read_settings(tmp_path)
    assert "Stop" not in data["hooks"]
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert any("team-guard" in c for c in commands)
    assert any(c == "echo foreign" for c in commands)
    assert not any("prompt-status" in c for c in commands)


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


def test_foreign_hook_command_merely_mentioning_ccpr_hook_survives(tmp_path):
    # A foreign command that happens to *mention* `ccpr hook` (e.g. a log
    # message, an unrelated tool's own path) must not be mistaken for a
    # ccpr-generated one -- only an exact match of the generated template counts.
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    foreign_command = 'echo "ccpr hook team-guard is not mine"'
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


@pytest.mark.parametrize("name", ['evil"; rm -rf ~ #', "team-guard\n", "a b", "$(whoami)", "`id`", "../x", ""])
def test_the_command_builders_reject_an_unsafe_name(name):
    # Defense in depth: HookRegistryEntry.validate() already rejects these at
    # the schema/loader boundary, but a HookRegistry can be constructed directly,
    # so the builders that interpolate the name into a shell command re-check it.
    with pytest.raises(ValueError):
        guard_command(name)
    with pytest.raises(ValueError):
        context_command(name)
    with pytest.raises(ValueError):
        hook_command(name)


def test_hook_command_rejects_a_safe_name_that_is_not_a_known_hook():
    with pytest.raises(ValueError):
        hook_command("no-such-hook")


def test_hook_command_gives_guards_the_guard_form_and_context_hooks_the_context_form():
    assert hook_command("team-guard") == GUARD_COMMAND_TEMPLATE.format(name="team-guard")
    for name in ("session-start", "prompt-status", "subagent-start"):
        assert hook_command(name) == CONTEXT_COMMAND_TEMPLATE.format(name=name)


@pytest.mark.parametrize("name", ["team-guard", "session-start", "prompt-status", "subagent-start"])
def test_generated_commands_are_one_line_and_cannot_run_a_command_in_their_message(name):
    command = hook_command(name)

    assert "\n" not in command
    # Inside double quotes a backtick or `$(` would run a command; only `$rc` expands.
    assert "`" not in command
    assert "$(" not in command
    assert "$" not in command.replace("$rc", "").replace("$?", "")


def test_a_command_with_a_trailing_newline_is_not_treated_as_ccprs_own(tmp_path):
    # `$` matches just before a trailing "\n": a command that differs from the
    # generated shape by only a trailing newline must not be mistaken for ccpr's
    # own (see the module docstring's "exact match" merge-identity contract).
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    almost_own_command = hook_command("team-guard") + "\n"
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


def test_a_guard_command_whose_message_names_another_hook_is_not_ccprs_own(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    odd = GUARD_COMMAND_TEMPLATE.format(name="team-guard").replace(
        'echo "ccpr hook team-guard', 'echo "ccpr hook other-guard'
    )
    assert odd != GUARD_COMMAND_TEMPLATE.format(name="team-guard")
    original = {
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": odd, "timeout": 5}]}]}
    }
    settings_path.write_text(json.dumps(original) + "\n", encoding="utf-8")

    merge_settings(tmp_path, EMPTY_REGISTRY)

    data = _read_settings(tmp_path)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert odd in commands


def test_a_removed_registry_entry_of_either_form_is_stripped_on_rerun(tmp_path):
    merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    merge_settings(tmp_path, EMPTY_REGISTRY)

    assert "hooks" not in _read_settings(tmp_path)


def test_merge_reports_hooks_by_event_and_name(tmp_path):
    merge_settings(tmp_path, HookRegistry(hooks=[HookRegistryEntry(event="Stop", name="prompt-status")]))

    result = merge_settings(tmp_path, TWO_ENTRY_REGISTRY)

    assert result.hooks_unchanged == ["Stop/prompt-status"]
    assert result.hooks_added == ["PreToolUse/team-guard"]


def test_a_settings_file_that_is_not_utf8_is_rejected_naming_the_path(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_bytes(b"\xff\xfe{")

    with pytest.raises(InvalidSettingsError) as caught:
        merge_settings(tmp_path, EMPTY_REGISTRY)

    assert str(caught.value).startswith(f"{settings_path}: cannot read file: ")
    assert settings_path.read_bytes() == b"\xff\xfe{"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads files regardless of mode")
def test_an_unreadable_settings_file_is_rejected_naming_the_path(tmp_path):
    settings_path = _settings_path(tmp_path)
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("{}", encoding="utf-8")
    settings_path.chmod(0)

    try:
        with pytest.raises(InvalidSettingsError) as caught:
            merge_settings(tmp_path, EMPTY_REGISTRY)
    finally:
        settings_path.chmod(0o644)

    assert str(caught.value).startswith(f"{settings_path}: cannot read file: ")


# ----------------------------------------------- a linked .claude directory


def _linked_claude(tmp_path):
    """A project whose `.claude` is a link to a directory outside it, holding invalid JSON."""
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    for name in ("settings.json", "settings.local.json"):
        (outside / name).write_text("{not json", encoding="utf-8")
    (project / ".claude").symlink_to(outside)
    return project, outside


def _outside_state(outside):
    return {p.name: p.read_bytes() for p in sorted(outside.iterdir())}


LOCAL_SETTINGS_CALLS = {
    "set_default_mode": lambda project: settings_module.set_default_mode(project, "auto"),
    "remove_additional_directories": lambda project: settings_module.remove_additional_directories(project, ["/x"]),
    "add_allow_rules": lambda project: settings_module.add_allow_rules(project, ["Read(//x/**)"]),
    "set_auto_compact_window": lambda project: settings_module.set_auto_compact_window(project, 5),
    "read_auto_compact_window": lambda project: settings_module.read_auto_compact_window(project),
}


def test_merge_settings_refuses_a_linked_claude_dir_without_reading_through_it(tmp_path):
    project, outside = _linked_claude(tmp_path)
    before = _outside_state(outside)

    with pytest.raises(InvalidSettingsError, match="refusing a symlinked path") as excinfo:
        merge_settings(project, TWO_ENTRY_REGISTRY)

    assert "invalid JSON" not in str(excinfo.value)
    assert str(project / ".claude") in str(excinfo.value)
    assert _outside_state(outside) == before


@pytest.mark.parametrize("call", LOCAL_SETTINGS_CALLS.values(), ids=LOCAL_SETTINGS_CALLS.keys())
def test_every_local_settings_function_refuses_a_linked_claude_dir_without_reading_through_it(tmp_path, call):
    project, outside = _linked_claude(tmp_path)
    before = _outside_state(outside)

    with pytest.raises(InvalidSettingsError, match="refusing a symlinked path") as excinfo:
        call(project)

    assert "invalid JSON" not in str(excinfo.value)
    assert _outside_state(outside) == before


def test_merge_settings_refuses_a_claude_path_that_is_a_plain_file(tmp_path):
    (tmp_path / ".claude").write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(InvalidSettingsError, match="expected a directory"):
        merge_settings(tmp_path, TWO_ENTRY_REGISTRY)


def test_local_settings_refuse_a_claude_path_that_is_a_plain_file(tmp_path):
    (tmp_path / ".claude").write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(InvalidSettingsError, match="expected a directory"):
        settings_module.set_default_mode(tmp_path, "auto")
