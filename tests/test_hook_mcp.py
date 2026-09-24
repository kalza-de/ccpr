"""Tests for the MCP tool guard's pure pattern-matching logic
(`ccpr.hooks.mcp.matches_mcp_tool`). See tests/hooks/test_mcp_guard.py
for the entry-script-level (subprocess) GUARD_COVERAGE tests, which
exercise `decide()` end to end against real temp git projects; this
module only needs the matching predicate itself, exhaustively, without
paying for a subprocess or a resolver run per case.
"""

from ccpr.hooks.mcp import matches_mcp_tool


def test_exact_match_is_allowed():
    assert matches_mcp_tool("mcp__github__create_issue", ["mcp__github__create_issue"])


def test_glob_suffix_wildcard_matches_any_tool_from_that_server():
    assert matches_mcp_tool("mcp__github__create_issue", ["mcp__github__*"])
    assert matches_mcp_tool("mcp__github__close_issue", ["mcp__github__*"])


def test_non_matching_tool_is_denied():
    assert not matches_mcp_tool("mcp__slack__post", ["mcp__github__*"])


def test_empty_pattern_list_denies_every_tool():
    assert not matches_mcp_tool("mcp__github__create_issue", [])


def test_matching_is_case_sensitive_even_on_a_case_insensitive_platform():
    """fnmatch.fnmatch() (not fnmatchcase()) folds case via
    os.path.normcase, which is a no-op on POSIX but lowercases both
    sides on Windows -- a guard that used the case-folding variant
    would let 'MCP__GITHUB__CREATE_ISSUE' slip past a lowercase-only
    allowlist on some platforms and not others. matches_mcp_tool()
    must use the case-preserving comparison unconditionally, so this
    stays denied everywhere.
    """
    assert not matches_mcp_tool("MCP__GITHUB__CREATE_ISSUE", ["mcp__github__create_issue"])
    assert not matches_mcp_tool("mcp__github__create_issue", ["MCP__GITHUB__CREATE_ISSUE"])


def test_a_pattern_does_not_cross_a_server_name_boundary():
    """A pattern scoped to one server (e.g. 'mcp__a__*') must not
    accidentally also grant a differently-named server whose name
    happens to share a prefix ('mcp__ab__...') -- the double
    underscore is a literal part of the pattern, not a wildcard
    boundary fnmatch treats specially, so this holds as long as the
    pattern includes the trailing '__' before its own wildcard.
    """
    assert not matches_mcp_tool("mcp__ab__some_tool", ["mcp__a__*"])


def test_multiple_patterns_are_or_combined():
    patterns = ["mcp__github__*", "mcp__youtrack__get_issue"]

    assert matches_mcp_tool("mcp__youtrack__get_issue", patterns)
    assert not matches_mcp_tool("mcp__youtrack__create_issue", patterns)
