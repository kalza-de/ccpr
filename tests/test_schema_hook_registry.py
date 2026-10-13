"""Tests for the `hooks/registry.yml` schema (`ccpr.schema.hook_registry`)."""

from ccpr.paths import data_root

import pytest

from ccpr.hooks.harness import REGISTERED_HOOK_TIMEOUT_SECONDS
from ccpr.hooknames import HOOK_KINDS
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry, HookRegistryEntry
from ccpr.schema.loader import load_dataclass


VALID_ENTRY = {
    "event": "PreToolUse",
    "name": "team-guard",
    "matcher": "Bash",
    "timeout": 30,
}


def test_valid_entry_loads_without_issues():
    instance, issues = load_dataclass({"hooks": [VALID_ENTRY]}, HookRegistry)

    assert issues == []
    assert instance.hooks == [
        HookRegistryEntry(event="PreToolUse", name="team-guard", matcher="Bash", timeout=30)
    ]


def test_matcher_is_optional():
    entry = {"event": "Stop", "name": "team-guard", "timeout": 10}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].matcher is None


def test_timeout_has_a_default():
    entry = {"event": "Stop", "name": "team-guard"}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].timeout == 30


@pytest.mark.parametrize("timeout", [0, -1, -30])
def test_non_positive_timeout_is_rejected(timeout):
    entry = dict(VALID_ENTRY, timeout=timeout)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("timeout" in i.reason for i in issues), issues


def test_empty_hooks_list_is_valid():
    instance, issues = load_dataclass({"hooks": []}, HookRegistry)

    assert issues == []
    assert instance.hooks == []


def test_unknown_field_is_rejected():
    entry = dict(VALID_ENTRY, unexpected="nope")

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("unknown field" in i.reason for i in issues)


def test_the_old_script_field_is_rejected():
    entry = {"event": "PreToolUse", "script": "team_guard.py"}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None


def test_missing_required_field_is_rejected():
    entry = {"name": "team-guard"}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any(i.field_path == "hooks[0].event" for i in issues)


def test_unknown_event_is_rejected():
    entry = dict(VALID_ENTRY, event="NotARealEvent")

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("hooks[0].event" == i.field_path for i in issues)


@pytest.mark.parametrize(
    "name",
    [
        "../escape",
        "/etc/passwd",
        'team-guard"; rm -rf ~ #',
        "team-guard; echo hi",
        "team-guard$(whoami)",
        "team-guard`id`",
        "team-guard\nrm -rf /",
        "Team-Guard",
        "team_guard",
        "",
        # `$` matches just before a single trailing "\n", so the pattern must be
        # applied with fullmatch.
        "team-guard\n",
    ],
)
def test_unsafe_or_malformed_name_is_rejected(name):
    entry = dict(VALID_ENTRY, name=name)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("name" in i.reason for i in issues), issues


def test_a_safe_but_unknown_name_is_rejected_naming_the_known_ones():
    entry = dict(VALID_ENTRY, name="no-such-hook")

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    reasons = " ".join(i.reason for i in issues)
    assert "no-such-hook" in reasons
    for known in HOOK_KINDS:
        assert known in reasons


@pytest.mark.parametrize("name", sorted(HOOK_KINDS))
def test_every_known_hook_name_is_accepted(name):
    entry = dict(VALID_ENTRY, name=name)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].name == name


def test_shipped_registry_yml_loads_without_issues():
    result = load_yaml_document(data_root() / "hooks" / "registry.yml", HookRegistry)

    assert result.ok, result.issues
    # Assert on each specific entry, not just "non-empty", so a future
    # accidental drop of an event/matcher/timeout still fails here rather than
    # only surfacing indirectly via ccpr init.
    by_name = {entry.name: entry for entry in result.document.hooks}
    assert set(by_name) == {"team-guard", "session-start", "prompt-status", "subagent-start"}

    team_guard = by_name["team-guard"]
    assert team_guard.event == "PreToolUse"
    assert team_guard.matcher == "Agent|Task"
    assert team_guard.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    for name, event in (
        ("session-start", "SessionStart"),
        ("prompt-status", "UserPromptSubmit"),
        ("subagent-start", "SubagentStart"),
    ):
        entry = by_name[name]
        assert entry.event == event
        assert entry.matcher is None
        assert entry.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS
