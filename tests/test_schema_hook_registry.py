"""Tests for the `hooks/registry.yml` schema (`ccpr.schema.hook_registry`)."""

from pathlib import Path

import pytest

from ccpr.hooks.harness import REGISTERED_HOOK_TIMEOUT_SECONDS
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry, HookRegistryEntry
from ccpr.schema.loader import load_dataclass

REPO_ROOT = Path(__file__).resolve().parent.parent

VALID_ENTRY = {
    "event": "PreToolUse",
    "script": "some_guard.py",
    "matcher": "Bash",
    "timeout": 30,
}


def test_valid_entry_loads_without_issues():
    instance, issues = load_dataclass({"hooks": [VALID_ENTRY]}, HookRegistry)

    assert issues == []
    assert instance.hooks == [
        HookRegistryEntry(event="PreToolUse", script="some_guard.py", matcher="Bash", timeout=30)
    ]


def test_matcher_is_optional():
    entry = {"event": "Stop", "script": "some_guard.py", "timeout": 10}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].matcher is None


def test_timeout_has_a_default():
    entry = {"event": "Stop", "script": "some_guard.py"}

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


def test_missing_required_field_is_rejected():
    entry = {"script": "some_guard.py"}

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any(i.field_path == "hooks[0].event" for i in issues)


def test_unknown_event_is_rejected():
    entry = dict(VALID_ENTRY, event="NotARealEvent")

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("hooks[0].event" == i.field_path for i in issues)


@pytest.mark.parametrize(
    "script",
    [
        "../escape.py",
        "/etc/passwd",
        "guards/nested.py",
        'foo.py"; rm -rf ~ #',
        "foo.py; echo hi",
        "foo$(whoami).py",
        "foo.py\nrm -rf /",
        "no_extension",
        "",
        # Pentest LOW-003 (IC-58): `$` matches just before a single
        # trailing "\n" at the end of the string, not only at the true
        # end -- "foo.py\n" isn't the exact plain-filename shape this
        # pattern claims to enforce.
        "foo.py\n",
    ],
)
def test_unsafe_or_malformed_script_name_is_rejected(script):
    entry = dict(VALID_ENTRY, script=script)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    # validate()'s cross-field issues are rooted at the entry itself
    # (see ccpr.schema.loader.load_dataclass), not at the individual
    # field -- assert on the reason text instead.
    assert any("script" in i.reason for i in issues), issues


@pytest.mark.parametrize("script", ["some_guard.py", "guard-name_2.py", "A.py"])
def test_safe_plain_filename_script_is_accepted(script):
    entry = dict(VALID_ENTRY, script=script)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].script == script


@pytest.mark.parametrize("script", ["context/session_start.py", "context/prompt_status.py", "context/subagent_start.py", "context/a-b_2.py"])
def test_context_subdirectory_script_is_accepted(script):
    """`context/` is the one, deliberately narrow exception to the
    plain-filename rule (IC-23): context hooks (SessionStart,
    UserPromptSubmit -- never-blocking, see
    ccpr.hooks.context_harness) live under hooks/context/ so the
    guard-coverage meta-test's non-recursive hooks/*.py scan
    (tests/hooks/guard_coverage.py) never mistakes one for a guard
    needing the three mandatory guard test cases.
    """
    entry = dict(VALID_ENTRY, script=script)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert issues == []
    assert instance.hooks[0].script == script


@pytest.mark.parametrize(
    "script",
    [
        "guards/nested.py",  # any OTHER subdirectory stays rejected -- see test above
        "context/../escape.py",
        "context//double-slash.py",
        "sub/context/session_start.py",
        "CONTEXT/session_start.py",  # exact prefix match only, not case-insensitive
    ],
)
def test_non_context_subdirectory_script_stays_rejected(script):
    entry = dict(VALID_ENTRY, script=script)

    instance, issues = load_dataclass({"hooks": [entry]}, HookRegistry)

    assert instance is None
    assert any("script" in i.reason for i in issues), issues


def test_shipped_registry_yml_loads_without_issues():
    result = load_yaml_document(REPO_ROOT / "hooks" / "registry.yml", HookRegistry)

    assert result.ok, result.issues
    # Production guards (team_guard.py, state_guard.py, mcp_guard.py) plus the two
    # context hooks. Assert on each specific entry, not just "non-empty",
    # so a future accidental drop of an event/matcher/timeout still fails
    # here rather than only surfacing indirectly via ccpr init.
    by_script = {entry.script: entry for entry in result.document.hooks}
    assert set(by_script) == {
        "team_guard.py",
        "state_guard.py",
        "context/session_start.py",
        "context/prompt_status.py",
        "context/subagent_start.py",
        "mcp_guard.py",
    }

    team_guard = by_script["team_guard.py"]
    assert team_guard.event == "PreToolUse"
    assert team_guard.matcher == "Agent|Task"
    assert team_guard.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    state_entry = by_script["state_guard.py"]
    assert state_entry.event == "PreToolUse"
    assert state_entry.matcher == "Write|Edit|MultiEdit|NotebookEdit|Bash"
    assert state_entry.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    session_start = by_script["context/session_start.py"]
    assert session_start.event == "SessionStart"
    assert session_start.matcher is None
    assert session_start.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    prompt_status = by_script["context/prompt_status.py"]
    assert prompt_status.event == "UserPromptSubmit"
    assert prompt_status.matcher is None
    assert prompt_status.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    subagent_start = by_script["context/subagent_start.py"]
    assert subagent_start.event == "SubagentStart"
    assert subagent_start.matcher is None
    assert subagent_start.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS

    mcp_guard = by_script["mcp_guard.py"]
    assert mcp_guard.event == "PreToolUse"
    assert mcp_guard.matcher == "mcp__.*"
    assert mcp_guard.timeout == REGISTERED_HOOK_TIMEOUT_SECONDS
