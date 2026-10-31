"""Tests for the `hooks/registry.yml` schema (`ccpr.schema.hook_registry`)."""

from pathlib import Path

from ccpr.paths import data_root

import pytest
import yaml

# Imported via ccpr.hooks.harness on purpose: keeps its re-export of these constants covered.
from ccpr.hooks.harness import DEFAULT_DEADLINE_SECONDS, REGISTERED_HOOK_TIMEOUT_SECONDS
from ccpr.hooknames import HOOK_KINDS, MANDATORY_HOOKS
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
    instance, issues = load_dataclass(VALID_ENTRY, HookRegistryEntry)

    assert issues == []
    assert instance == HookRegistryEntry(event="PreToolUse", name="team-guard", matcher="Bash", timeout=30)


def test_matcher_is_optional():
    entry = {"event": "Stop", "name": "team-guard", "timeout": 60}

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert issues == []
    assert instance.matcher is None


def test_timeout_has_a_default():
    entry = {"event": "Stop", "name": "team-guard"}

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert issues == []
    assert instance.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS


@pytest.mark.parametrize("timeout", [0, -1, -30, 1, DEFAULT_DEADLINE_SECONDS - 1, DEFAULT_DEADLINE_SECONDS])
def test_timeout_not_above_the_harness_deadline_is_rejected(timeout):
    entry = dict(VALID_ENTRY, timeout=timeout)

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    assert any("timeout" in i.reason and "deadline" in i.reason for i in issues), issues


def test_timeout_just_above_the_harness_deadline_is_accepted():
    entry = dict(VALID_ENTRY, timeout=DEFAULT_DEADLINE_SECONDS + 1)

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert issues == []
    assert instance.timeout == DEFAULT_DEADLINE_SECONDS + 1


def test_unknown_field_is_rejected():
    entry = dict(VALID_ENTRY, unexpected="nope")

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    assert any("unknown field" in i.reason for i in issues)


def test_the_old_script_field_is_rejected():
    entry = {"event": "PreToolUse", "script": "team_guard.py"}

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None


def test_missing_required_field_is_rejected():
    entry = {"name": "team-guard"}

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    assert any(i.field_path == "event" for i in issues)


def test_unknown_event_is_rejected():
    entry = dict(VALID_ENTRY, event="NotARealEvent")

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    assert any("event" == i.field_path for i in issues)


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

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    assert any("name" in i.reason for i in issues), issues


def test_a_safe_but_unknown_name_is_rejected_naming_the_known_ones():
    entry = dict(VALID_ENTRY, name="no-such-hook")

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert instance is None
    reasons = " ".join(i.reason for i in issues)
    assert "no-such-hook" in reasons
    for known in HOOK_KINDS:
        assert known in reasons


@pytest.mark.parametrize("name", sorted(HOOK_KINDS))
def test_every_known_hook_name_is_accepted(name):
    entry = dict(VALID_ENTRY, name=name)

    instance, issues = load_dataclass(entry, HookRegistryEntry)

    assert issues == []
    assert instance.name == name


def test_ccpr_root_fixture_registry_is_byte_identical_to_the_shipped_registry():
    fixture = Path(__file__).parent / "fixtures" / "ccpr_root" / "hooks" / "registry.yml"

    assert fixture.read_bytes() == (data_root() / "hooks" / "registry.yml").read_bytes()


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


def _mandatory_entries():
    return [{"event": event, "name": name, "matcher": matcher} for name, event, matcher in MANDATORY_HOOKS]


def _load_registry_file(tmp_path, hooks):
    path = tmp_path / "registry.yml"
    path.write_text(yaml.safe_dump({"hooks": hooks}), encoding="utf-8")
    return load_yaml_document(path, HookRegistry)


def test_a_registry_with_every_mandatory_hook_is_valid(tmp_path):
    result = _load_registry_file(tmp_path, _mandatory_entries())

    assert result.ok, result.issues


def test_an_empty_registry_reports_every_mandatory_hook(tmp_path):
    result = _load_registry_file(tmp_path, [])

    assert not result.ok
    text = " ".join(i.format() for i in result.issues)
    assert len(result.issues) == len(MANDATORY_HOOKS)
    for name, event, _matcher in MANDATORY_HOOKS:
        assert name in text
        assert event in text


@pytest.mark.parametrize("missing", [name for name, _event, _matcher in MANDATORY_HOOKS])
def test_a_registry_without_one_mandatory_hook_names_only_that_hook(tmp_path, missing):
    hooks = [h for h in _mandatory_entries() if h["name"] != missing]

    result = _load_registry_file(tmp_path, hooks)

    assert not result.ok
    assert len(result.issues) == 1
    assert missing in result.issues[0].format()


def _with_changed_entry(name, **changes):
    return [dict(h, **changes) if h["name"] == name else h for h in _mandatory_entries()]


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("team-guard", {"event": "PostToolUse"}),
        ("team-guard", {"matcher": "Agent"}),
        ("team-guard", {"matcher": None}),
        ("session-start", {"matcher": "startup"}),
    ],
    ids=["other-event", "other-matcher", "no-matcher", "context-hook-with-matcher"],
)
def test_a_mandatory_hook_with_other_event_or_matcher_counts_as_missing(tmp_path, name, changes):
    result = _load_registry_file(tmp_path, _with_changed_entry(name, **changes))

    assert not result.ok
    assert name in " ".join(i.format() for i in result.issues)


def test_the_timeout_of_a_mandatory_hook_does_not_matter(tmp_path):
    hooks = [dict(h, timeout=60) for h in _mandatory_entries()]

    result = _load_registry_file(tmp_path, hooks)

    assert result.ok, result.issues
