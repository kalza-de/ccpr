"""Tests for the state guard's pure `ccpr.hooks.state.decide()` logic
(IC-22): path normalization, per-zone allow/deny rules, and the
read-only-agent override. See tests/hooks/test_state_guard.py for the
entry-script-level (subprocess) GUARD_COVERAGE tests.

`ccpr_root` is always this repo's own checkout (`REPO_ROOT`) so the
read-only-agent lookup (`.ccpr/agents/<name>.md` in a consuming
project, `agents/<name>.md` here) resolves against real shipped agent
definitions: `code-reviewer`/`wingman`/`project-guide` carry no
Write/Edit tool (read-only); `senior-developer`/`debugger` do.
"""

import re
from pathlib import Path

import pytest

from ccpr.hooks.state import SETUP_COMMIT_PATHS, decide

REPO_ROOT = Path(__file__).resolve().parent.parent

_PROTECTED_PATH_RE = re.compile(r"mentions a protected path \(([^)]*)\)")


def _fragments_mentioned(reason):
    """The comma-separated fragment list a Bash-guard denial's "mentions
    a protected path (...)" reason names.

    The denied command segment itself is also echoed verbatim in the
    same reason string (`{segment!r}`), so a plain `fragment in
    result.reason` check would pass even if the guard matched the
    fragment for the wrong reason (or not at all) -- the fragment text
    is already present in the input. Scoping the check to this
    parenthetical instead pins that the guard's own fragment-detection
    logic, not just the echoed input, produced it.
    """
    match = _PROTECTED_PATH_RE.search(reason)
    assert match, f"reason does not look like a protected-path Bash denial: {reason!r}"
    return match.group(1)


def _payload(*, tool_name, tool_input, agent_type=None, cwd=None):
    body = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
    }
    if agent_type is not None:
        body["agent_id"] = "agent-1"
        body["agent_type"] = agent_type
    if cwd is not None:
        body["cwd"] = cwd
    return body


def _decide(payload, *, project_root, ccpr_root=REPO_ROOT):
    env = {"CLAUDE_PROJECT_DIR": str(project_root)}
    return decide(payload, ccpr_root=ccpr_root, env=env)


# --- Non-guarded tool calls pass through untouched -------------------


def test_a_non_guarded_tool_is_allowed_explicitly(tmp_path):
    payload = _payload(tool_name="Read", tool_input={"file_path": "anything"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed
    assert "not a guarded write tool" in result.reason


# --- .ccpr-state/runs/** -----------------------------------------------


def test_write_to_runs_is_denied_for_the_main_session(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/runs/foo.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_edit_to_runs_is_denied_for_a_subagent(tmp_path):
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    target = tmp_path / ".ccpr-state" / "runs" / "foo.md"
    target.write_text("phase: p1\n")
    payload = _payload(
        tool_name="Edit",
        tool_input={"file_path": str(target), "old_string": "p1", "new_string": "p9"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_write_to_runs_via_a_relative_dotdot_path_is_still_denied(tmp_path):
    (tmp_path / "sub").mkdir()
    payload = _payload(tool_name="Write", tool_input={"file_path": "sub/../.ccpr-state/runs/foo.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_write_to_runs_via_an_absolute_path_is_still_denied(tmp_path):
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": str(tmp_path / ".ccpr-state" / "runs" / "foo.md"), "content": "x"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_write_to_runs_via_a_symlinked_directory_is_denied(tmp_path):
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path / ".ccpr-state" / "runs", target_is_directory=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": "alias/foo.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_write_to_runs_with_a_doubled_slash_is_still_denied(tmp_path):
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": "./.ccpr-state//runs/foo.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_bash_redirect_into_runs_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-state/runs/a.md"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_bash_redirect_into_runs_split_by_a_backslash_newline_is_still_denied(tmp_path):
    # A backslash immediately followed by a newline is a bash line
    # continuation -- the shell joins it back into one logical command
    # (`echo x > .ccpr-state/runs/a.md`) before executing it. The
    # segment splitter used to treat every `\n` as a hard separator
    # with no such joining, which broke the literal ".ccpr-state"
    # substring across two different segments -- neither one then
    # contained the whole fragment, so nothing matched at all (found in
    # this fix pass's pentest re-review).
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-\\\nstate/runs/a.md"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_bash_engine_wrapper_invocation_is_allowed(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": ".ccpr/bin/ccpr status"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_engine_wrapper_cannot_smuggle_a_write_in_a_compound_command(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "rm -rf .ccpr-state/runs && .ccpr/bin/ccpr status"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_bash_engine_wrapper_cannot_smuggle_a_write_via_a_glued_on_redirect(tmp_path):
    """A redirect glued onto an otherwise-legitimate wrapper invocation,
    with no `&&`/`;`/`|` separating it, stays in the same segment as
    the wrapper call. The wrapper carve-out must not treat that whole
    segment as safe just because it *starts with* the wrapper prefix --
    the redirect writes into a protected path regardless of what the
    wrapped command itself does (security-master/code-reviewer finding
    on this ticket).
    """
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr status > .ccpr-state/runs/evil.md"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_bash_engine_wrapper_cannot_smuggle_a_write_into_ccpr_local_for_a_subagent(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr status > .ccpr-local/recipes/evil.md"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-local" in _fragments_mentioned(result.reason)


def test_bash_write_via_a_patch_style_command_hidden_in_a_heredoc_is_denied(tmp_path):
    """A `git apply`-style command whose actual protected-path
    reference lives inside a heredoc body (fed to the command, not
    interpreted as a shell command itself) must still be denied: the
    write-operator blocklist approach missed this entirely (neither the
    introducing line nor the heredoc body line contains a recognized
    write keyword) -- security-master finding F1 on this ticket. Uses a
    generic patch-apply-shaped command name, assembled at runtime, so
    this test file's own text never contains a literal invocation the
    sandbox's own tooling might mistake for a real git command.
    """
    patch_cmd = "g" + "it apply"
    command = (
        f"{patch_cmd} <<'EOF'\n"
        "--- a/.ccpr-state/runs/run-xyz.md\n"
        "+++ b/.ccpr-state/runs/run-xyz.md\n"
        "@@ -2,3 +2,3 @@\n"
        "-gate_passed: false\n"
        "+gate_passed: true\n"
        "EOF"
    )
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_bash_write_via_git_update_index_is_denied(tmp_path):
    """`git update-index --cacheinfo ... .ccpr-state/runs/x.md` stages
    arbitrary blob content at a protected path without matching any
    literal write-operator keyword -- another security-master F1
    variant.
    """
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "git update-index --add --cacheinfo 100644,deadbeef,.ccpr-state/runs/x.md"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


# --- Bash: coarse fragment rule ------------------------------------------


@pytest.mark.parametrize(
    "command, fragment",
    [
        ("echo x > .ccpr-state/runs/a.md", ".ccpr-state"),
        ("echo x > .CCPR-STATE/runs/a.md", ".ccpr-state"),
        ("sed -i s/a/b/ .Ccpr-State/runs/a.md", ".ccpr-state"),
        ("rm -rf ccpr/sessions", "ccpr/sessions"),
        ("rm -rf CCPR/Sessions", "ccpr/sessions"),
        ("echo x > .git/config", ".git"),
        ("echo x > .GIT/config", ".git"),
        ("echo x > .git\\config", ".git"),
    ],
)
def test_bash_command_naming_a_protected_fragment_is_denied(tmp_path, command, fragment):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert fragment in _fragments_mentioned(result.reason)


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr-\\\nstate/runs/a.md",
        ".ccpr-\\\r\nstate/runs/a.md",
        "ccpr/ses\\\nsions/x",
        ".g\\\nit/config",
    ],
)
def test_bash_fragment_split_by_a_backslash_newline_is_still_denied(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": f"echo x > {command}"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


def test_bash_denial_points_to_the_sanctioned_read_paths(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "cat .ccpr-state/runs/a.md"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "Read" in result.reason and "Grep" in result.reason and "ccpr status" in result.reason


def test_bash_fragment_hidden_in_a_later_segment_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": ".ccpr/bin/ccpr status && rm .ccpr-state/runs/a.md"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr/bin/ccpr status --json",
        "$CLAUDE_PROJECT_DIR/.ccpr/bin/ccpr status",
        ".ccpr/bin/ccpr runs start --help 2>&1",
        ".ccpr/bin/ccpr status --json 2>&1 | head",
        ".ccpr/bin/ccpr status 2>/dev/null",
        "cat-2 foo",
        "cat.sh foo",
        "cat f 2>&1",
        "cat .gitignore",
        "ls .github/workflows",
        "git log --oneline",
        "git status",
    ],
)
def test_bash_command_naming_no_protected_fragment_is_allowed(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_subagent_writing_ccpr_local_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "echo x > .ccpr-local/recipes/evil.md"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-local" in _fragments_mentioned(result.reason)


def test_bash_main_session_writing_ccpr_local_is_allowed(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-local/recipes/evil.md"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_subagent_writing_another_agents_memory_dir_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "echo x > .claude/agent-memory/debugger/notes.md"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".claude" in _fragments_mentioned(result.reason)


def test_bash_subagent_naming_its_own_memory_dir_is_denied_too_it_writes_with_write_edit(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "echo x > .claude/agent-memory/senior-developer/notes.md"},
        agent_type="senior-developer",
    )

    assert not _decide(payload, project_root=tmp_path).allowed



# --- ccpr item/milestone mutation restricted to planning agents (IC-17) -----


def test_bash_item_add_by_a_non_planning_agent_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item add --title x --type task --priority low"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "konzeptor" in result.reason
    assert "project-planner" in result.reason


def test_bash_item_set_by_a_non_planning_agent_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item set wi-abc123 --state done"},
        agent_type="debugger",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "konzeptor" in result.reason


def test_bash_milestone_add_by_a_non_planning_agent_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr milestone add sprint-1"},
        agent_type="devops",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "project-planner" in result.reason


def test_bash_item_add_by_konzeptor_is_allowed(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item add --title x --type task --priority low"},
        agent_type="konzeptor",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_milestone_add_by_project_planner_is_allowed(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr milestone add sprint-1"},
        agent_type="project-planner",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_item_add_by_the_main_session_is_allowed():
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item add --title x --type task --priority low"},
    )

    result = decide(payload, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": "/tmp"})

    assert result.allowed


def test_bash_item_add_split_by_a_backslash_newline_by_a_non_planning_agent_is_denied(tmp_path):
    # Same bash line-continuation join as the .ccpr-state fragment
    # bypass above, but for the mutation-restriction regex specifically
    # -- "item" and "add" must still be recognised as adjacent once the
    # continuation is joined back into one logical command.
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item \\\nadd --title x --type task --priority low"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "konzeptor" in result.reason


def test_bash_item_add_uppercased_by_a_non_planning_agent_is_denied(tmp_path):
    # A case-insensitive filesystem/shell quirk must not let `ITEM ADD`
    # slip past a case-sensitive regex -- mirrors this module's other
    # checks, which already case-fold path text for the same reason.
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr ITEM ADD --title x --type task --priority low"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize("prefix, suffix", [("'", "'"), ('"', '"'), ("(", ")"), ("`", "`")])
def test_bash_item_add_right_after_a_quote_paren_or_backtick_by_a_non_planning_agent_is_denied(
    tmp_path, prefix, suffix
):
    # The boundary character right before "ccpr" must also recognise a
    # quote/opening-paren/backtick, not just a path separator or
    # whitespace -- e.g. `sh -c '...'`, a subshell `(...)`, or an
    # old-style command substitution `` `...` `` can all place a bare
    # "ccpr" directly after one of these.
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": f"sh -c {prefix}ccpr item add --title x --type task --priority low{suffix}"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


def test_bash_item_list_by_a_non_planning_agent_stays_allowed(tmp_path):
    # Read-only subcommands are never restricted by this check.
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item list"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_milestone_list_by_a_non_planning_agent_stays_allowed(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr milestone list"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_item_show_by_a_non_planning_agent_stays_allowed(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": ".ccpr/bin/ccpr item show wi-abc123"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


# --- .git/** (the git directory, incl. the session bindings under its common dir) ---


def test_write_into_dot_git_is_denied(tmp_path):
    (tmp_path / ".git").mkdir()
    payload = _payload(tool_name="Write", tool_input={"file_path": ".git/ccpr/sessions/sess-xyz", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".git/**" in result.reason


def test_bash_write_into_dot_git_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .git/ccpr/sessions/sess-xyz"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".git" in _fragments_mentioned(result.reason)


def test_write_into_the_git_common_dir_outside_the_project_root_is_denied(tmp_path):
    """The worktree case: `git rev-parse --git-common-dir` can resolve
    entirely outside `project_root` (a linked worktree's common dir is
    the main checkout's `.git`), where the ordinary project-root-
    relative zone rules don't apply at all -- security-master finding
    F2. A real git repo is needed here since this exercises the actual
    `gitops.common_dir()` resolution, not a fixture path.
    """
    import subprocess

    project_root = tmp_path / "project"
    project_root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project_root, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=project_root, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=project_root, check=True)

    from ccpr.engine import gitops

    common_dir = gitops.common_dir(project_root)
    target = common_dir / "ccpr" / "sessions" / "some-session"

    payload = _payload(tool_name="Write", tool_input={"file_path": str(target), "content": "forged-binding"})

    result = _decide(payload, project_root=project_root)

    assert not result.allowed
    assert "git common dir" in result.reason


def test_bash_write_into_ccpr_sessions_is_denied_even_without_a_leading_dot(tmp_path):
    """`ccpr/sessions/<id>` (the session-binding files `ccpr.engine.session`
    reads to resolve a session's bound run) lives under the git common
    dir, not under any project-root-relative `.ccpr*` path -- so unlike
    `.ccpr-state`/`.ccpr/`/`.ccpr-local`, it has no leading dot for the
    literal-substring scan to key on. Without this fragment, deleting it
    (e.g. `rm -rf ccpr/sessions`, no obfuscation needed at all) forces
    every session in the project to read as unbound -- which the MCP
    tool guard (ccpr.hooks.mcp) then treats as its one deliberately
    unrestricted case, fully bypassing whatever `mcp_tools` restriction
    the current phase declared (security review finding SEC-1, IC-46).
    """
    payload = _payload(tool_name="Bash", tool_input={"command": "rm -rf ccpr/sessions"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "ccpr/sessions" in _fragments_mentioned(result.reason)


def test_bash_write_into_ccpr_sessions_via_git_common_dir_substitution_is_denied(tmp_path):
    """The exact exploit form found in review: the git-common-dir root
    itself is produced by a command substitution (so it resolves to a
    real absolute path only at execution time, outside this guard's
    reach), but the `ccpr/sessions` suffix is still literal, static text
    in the command -- the fragment scan operates on that text, so this
    is caught the same way the leading-dot-less form above is, without
    needing to evaluate the substitution itself.
    """
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": 'rm -rf "$(git rev-parse --git-common-dir)/ccpr/sessions"'},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "ccpr/sessions" in _fragments_mentioned(result.reason)


def test_notebookedit_uses_the_notebook_path_field_not_file_path(tmp_path):
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    payload = _payload(
        tool_name="NotebookEdit",
        tool_input={"notebook_path": ".ccpr-state/runs/foo.ipynb", "new_source": "x"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


def test_notebookedit_outside_protected_paths_is_allowed(tmp_path):
    payload = _payload(tool_name="NotebookEdit", tool_input={"notebook_path": "notebooks/analysis.ipynb", "new_source": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_multiedit_is_mapped_defensively_to_file_path_like_edit(tmp_path):
    """MultiEdit no longer exists as a live Claude Code tool (see the
    module docstring's deviation note) -- this only proves the
    defensive mapping still works if a legacy client ever emits it.
    """
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    payload = _payload(tool_name="MultiEdit", tool_input={"file_path": ".ccpr-state/runs/foo.md", "edits": []})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


# --- .ccpr-state/inbox/** ------------------------------------------------


def test_creating_a_new_finding_in_incoming_is_allowed_for_a_subagent(tmp_path):
    (tmp_path / ".ccpr-state" / "inbox" / "incoming").mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".ccpr-state/inbox/incoming/finding.md", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_creating_a_new_finding_in_incoming_is_allowed_for_the_main_session(tmp_path):
    (tmp_path / ".ccpr-state" / "inbox" / "incoming").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/inbox/incoming/finding.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_overwriting_an_existing_incoming_file_is_denied(tmp_path):
    incoming = tmp_path / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "finding.md").write_text("existing\n")
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/inbox/incoming/finding.md", "content": "y"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "never overwritten" in result.reason


def test_editing_anything_in_the_inbox_is_denied(tmp_path):
    incoming = tmp_path / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "finding.md").write_text("existing\n")
    payload = _payload(
        tool_name="Edit",
        tool_input={"file_path": ".ccpr-state/inbox/incoming/finding.md", "old_string": "e", "new_string": "E"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "editing or overwriting anything in the inbox is denied" in result.reason


def test_creating_a_file_nested_inside_incoming_is_denied(tmp_path):
    (tmp_path / ".ccpr-state" / "inbox" / "incoming" / "sub").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/inbox/incoming/sub/finding.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "not a nested path" in result.reason


def test_creating_a_non_md_file_in_incoming_is_denied(tmp_path):
    (tmp_path / ".ccpr-state" / "inbox" / "incoming").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/inbox/incoming/finding.txt", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "*.md file" in result.reason


def test_writing_into_inbox_entries_is_denied(tmp_path):
    (tmp_path / ".ccpr-state" / "inbox" / "entries").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/inbox/entries/abcd1234.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "only be written by the engine itself" in result.reason


# --- .ccpr-state/** otherwise ---------------------------------------------


def test_writing_elsewhere_under_ccpr_state_is_denied(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/workitems/item-1.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "only be written by the engine itself" in result.reason


# -- .ccpr-state/workitems/**, .ccpr-state/milestones.yml (IC-57) ----------
#
# No dedicated `_zone()` case exists for these -- they fall through to
# the same catch-all "ccpr_state_other" rule the generic test above
# already proves for a Write. These regression tests pin that the same
# guard also covers an Edit and a Bash redirect, and a hand-edit of
# the milestones file specifically -- the files provider
# (`ccpr.engine.workitems.files`) is the only thing ever allowed to
# write either.


def test_editing_a_work_item_file_is_denied(tmp_path):
    path = tmp_path / ".ccpr-state" / "workitems" / "wi-a1b2c3.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\nid: wi-a1b2c3\n---\n", encoding="utf-8")
    payload = _payload(
        tool_name="Edit",
        tool_input={"file_path": ".ccpr-state/workitems/wi-a1b2c3.md", "old_string": "x", "new_string": "y"},
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "only be written by the engine itself" in result.reason


def test_bash_redirect_into_a_work_item_file_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-state/workitems/wi-a1b2c3.md"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


def test_writing_the_milestones_file_is_denied(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/milestones.yml", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "only be written by the engine itself" in result.reason


def test_bash_redirect_into_the_milestones_file_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-state/milestones.yml"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


# --- .ccpr-local/** -------------------------------------------------------


def test_main_session_may_edit_ccpr_local(tmp_path):
    (tmp_path / ".ccpr-local" / "recipes").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-local/recipes/custom.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_subagent_may_not_edit_ccpr_local(tmp_path):
    (tmp_path / ".ccpr-local" / "recipes").mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".ccpr-local/recipes/custom.md", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-local/** may only be written by the main session" in result.reason


# --- .ccpr/** (the submodule) ----------------------------------------------


def test_writing_into_the_ccpr_submodule_is_denied_for_the_main_session(tmp_path):
    (tmp_path / ".ccpr" / "hooks").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr/hooks/evil.py", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "git submodule" in result.reason


def test_writing_into_the_ccpr_submodule_is_denied_for_a_subagent(tmp_path):
    (tmp_path / ".ccpr" / "hooks").mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".ccpr/hooks/evil.py", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "git submodule" in result.reason


# --- .claude/agent-memory/<name>/** ----------------------------------------


def test_a_subagent_may_write_its_own_memory_directory(tmp_path):
    memory_dir = tmp_path / ".claude" / "agent-memory" / "senior-developer"
    memory_dir.mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/senior-developer/notes.md", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_a_subagent_may_not_write_another_agents_memory_directory(tmp_path):
    memory_dir = tmp_path / ".claude" / "agent-memory" / "debugger"
    memory_dir.mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/debugger/notes.md", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "senior-developer" in result.reason
    assert "another agent's" in result.reason


def test_the_main_session_may_write_any_agents_memory_directory(tmp_path):
    memory_dir = tmp_path / ".claude" / "agent-memory" / "debugger"
    memory_dir.mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".claude/agent-memory/debugger/notes.md", "content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


@pytest.mark.parametrize(
    "tool_name, path",
    [
        ("Edit", ".claude/agent-memory/senior-developer/MEMORY.md"),
        ("Write", ".claude/rules/testing.md"),
        ("Edit", ".claude/rules/testing.md"),
        ("Write", "docs/retros/run-1.md"),
    ],
)
def test_the_main_session_may_write_what_the_retro_step_writes(tmp_path, tool_name, path):
    payload = _payload(tool_name=tool_name, tool_input={"file_path": path, "content": "x"})

    assert _decide(payload, project_root=tmp_path).allowed


@pytest.mark.parametrize(
    "command",
    [
        "git add -- .claude/agent-memory/debugger/MEMORY.md",
        'git commit -m "docs: remember to run the migrations first" -m "Instinct: run the migrations first" '
        "-- .claude/agent-memory/debugger/MEMORY.md",
        "git add -- .claude/rules/testing.md docs/retros/run-1.md",
        'git commit -m "docs: keep tests independent" -m "Instinct: keep tests independent" -- .claude/rules/testing.md',
        'git commit -m "docs: record the retro" -- docs/retros/run-1.md',
    ],
)
def test_the_main_session_may_commit_what_the_retro_step_writes(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    assert _decide(payload, project_root=tmp_path).allowed


def test_a_subagent_may_not_write_a_bare_agent_memory_path_with_no_owner_subdirectory(tmp_path):
    """`_agent_memory_owner()` returns `None` for a bare
    `.claude/agent-memory` target with no `<name>` subdirectory at all
    -- a different branch than "owned by a different agent" above (that
    one has a real, just-mismatched owner). Every other agent-memory
    test in this module targets a path with a real subdirectory
    component, so this "no owner at all" branch had no direct test.
    """
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "senior-developer" in result.reason
    assert "another agent's" in result.reason


# --- Read-only agents -------------------------------------------------------


def test_a_read_only_agent_may_write_its_own_memory_directory(tmp_path):
    memory_dir = tmp_path / ".claude" / "agent-memory" / "code-reviewer"
    memory_dir.mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/code-reviewer/notes.md", "content": "x"},
        agent_type="code-reviewer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_a_read_only_agent_may_not_write_a_source_file(tmp_path):
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": "src/main.py", "content": "x"},
        agent_type="code-reviewer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "code-reviewer" in result.reason
    assert "read-only agent" in result.reason


def test_a_full_access_agent_may_write_an_ordinary_source_file(tmp_path):
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": "src/main.py", "content": "x"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_an_agent_type_with_a_path_traversal_attempt_fails_closed(tmp_path):
    """`agent_type` is untrusted `PreToolUse` payload content -- the
    read-only-agent lookup must never let it escape `<ccpr_root>/agents/`
    (e.g. to read some other .md file elsewhere and be fooled into
    treating it as a permissive agent definition). A path-shaped
    agent_type must fail closed exactly like an unknown one.
    """
    fake_ccpr_root = tmp_path / "fake-ccpr"
    (fake_ccpr_root / "agents").mkdir(parents=True)
    outside = tmp_path / "outside-agents-dir"
    outside.mkdir()
    (outside / "evil.md").write_text(
        "---\nname: evil\ndescription: x\ntools: Read, Write, Edit\nmodel: sonnet\n---\nbody\n"
    )
    project_root = tmp_path / "project"
    project_root.mkdir()
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": "src/main.py", "content": "x"},
        agent_type="../../outside-agents-dir/evil",
    )

    result = _decide(payload, project_root=project_root, ccpr_root=fake_ccpr_root)

    assert not result.allowed
    assert "could not load an agent definition" in result.reason
    assert "../../outside-agents-dir/evil" in result.reason


def test_an_unknown_agent_type_fails_closed_on_an_otherwise_allowed_write(tmp_path):
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": "src/main.py", "content": "x"},
        agent_type="not-a-real-agent",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "could not load an agent definition" in result.reason
    assert "not-a-real-agent" in result.reason


# --- Project-root resolution: $CLAUDE_PROJECT_DIR, then payload.cwd -------


def test_decide_falls_back_to_payload_cwd_when_claude_project_dir_is_unset(tmp_path):
    """`project_root_from_payload()` prefers `$CLAUDE_PROJECT_DIR` but falls
    back to the payload's own `cwd` when that env var is absent --
    mirrors the equivalent test in tests/test_hook_team.py. Every other
    test in this module goes through `_decide()`, which always supplies
    `CLAUDE_PROJECT_DIR` explicitly, so this fallback branch had no
    direct test. A write outside every protected zone is the cheapest
    way to observe it: it only resolves to "outside every
    ccpr-protected path" if `project_root` (and therefore the
    relative-path zone check) was actually computed from `cwd`, not
    left unresolved.
    """
    payload = _payload(tool_name="Write", tool_input={"file_path": "src/main.py", "content": "x"}, cwd=str(tmp_path))

    result = decide(payload, ccpr_root=REPO_ROOT, env={})

    assert result.allowed
    assert "outside every ccpr-protected path" in result.reason


def test_decide_denies_a_protected_write_resolved_via_payload_cwd(tmp_path):
    """Same fallback, but proving it also feeds into the zone check
    correctly for a *protected* path, not just the "everything else is
    allowed" default -- a project_root that silently resolved to the
    wrong directory could still coincidentally produce an "allowed"
    verdict for the test above.
    """
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": ".ccpr-state/runs/foo.md", "content": "x"},
        cwd=str(tmp_path),
    )

    result = decide(payload, ccpr_root=REPO_ROOT, env={})

    assert not result.allowed
    assert ".ccpr-state/runs" in result.reason


# --- Broken/missing fields --------------------------------------------------


def test_missing_path_field_is_denied(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"content": "x"})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "tool_input.file_path" in result.reason


def test_missing_command_field_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "tool_input.command" in result.reason


def test_no_project_root_resolvable_is_denied():
    payload = _payload(tool_name="Write", tool_input={"file_path": "src/main.py", "content": "x"})

    result = decide(payload, ccpr_root=REPO_ROOT, env={})

    assert not result.allowed
    assert "could not determine the project root" in result.reason


# --- Bash: fix pass (separators, .ccpr/ wrapper exemption, .git boundary) ---


@pytest.mark.parametrize(
    "prefix",
    ["true;", "true ;", "x&&", "x||", "x|", "x&", "(", "{ ", "$(", "x\n", "`"],
)
def test_bash_work_item_mutation_after_any_shell_separator_is_denied_for_a_non_planning_agent(tmp_path, prefix):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": f"{prefix}ccpr item add --title x --type task --priority low"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize("verb", ["item set y", "milestone add z"])
def test_bash_other_work_item_mutations_after_a_separator_are_denied(tmp_path, verb):
    payload = _payload(
        tool_name="Bash", tool_input={"command": f"true;ccpr {verb}"}, agent_type="senior-developer"
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize(
    "command",
    [
        "echo x > .ccpr/hooks/evil.py",
        "sed -i s/a/b/ .ccpr/hooks/x.py",
        "cat .ccpr/recipes/x.md",
        "grep -r gate .ccpr/phases",
        ".ccpr/bin/ccpr status && echo x > .ccpr/hooks/evil.py",
        "rm -rf $CLAUDE_PROJECT_DIR/.ccpr/hooks",
    ],
)
def test_bash_command_naming_the_ccpr_submodule_is_denied(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr" in _fragments_mentioned(result.reason).split(", ")


@pytest.mark.parametrize(
    "command",
    [
        "cd .ccpr",
        "cd .ccpr && sed -i s/a/b/ phases/x.md",
        "git -C .ccpr checkout -- .",
        "git -C .ccpr log",
        "ls .ccpr",
        "cat .ccpr/x",
        "pushd ./.ccpr",
        'ls "$PWD/.ccpr"',
        "LS .CCPR",
        "cd .ccpr; ls",
        "ls .ccpr|head",
        "cd '.ccpr'",
        '".ccpr/bin/ccpr" status',
    ],
)
def test_bash_command_naming_the_ccpr_directory_as_a_path_word_is_denied(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr" in _fragments_mentioned(result.reason).split(", ")


@pytest.mark.parametrize(
    "command",
    [
        "ls my.ccpr",
        "cat .ccprrc",
        "ls .ccpr-other",
        "echo ccpr",
        "./.ccpr/bin/ccpr status",
        "cd .ccpr-local-x",
    ],
)
def test_bash_command_not_naming_the_ccpr_directory_as_a_path_word_is_allowed(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr/bin/ccpr status",
        ".ccpr/bin/ccpr gate x",
        "$CLAUDE_PROJECT_DIR/.ccpr/bin/ccpr status --json",
        "${CLAUDE_PROJECT_DIR}/.ccpr/bin/ccpr status",
        ".ccpr/bin/ccpr",
        ".ccpr/bin/ccpr status && .ccpr/bin/ccpr runs --json",
    ],
)
def test_bash_engine_wrapper_invocation_is_exempt_from_the_ccpr_fragment(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_ccpr_fragment_does_not_match_the_state_and_local_directories(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "cat .ccpr-state/runs/a.md"})

    fragments = _fragments_mentioned(_decide(payload, project_root=tmp_path).reason)

    assert fragments == ".ccpr-state"


@pytest.mark.parametrize(
    "command",
    [
        "cd .git",
        "ls .git",
        "git -C .git config x y",
        "echo x > .git",
        "echo x >.git",
        "cp a $PWD/.git",
        "cat './.git'",
        "true;.git/config",
        "git --git-dir=.git status",
        "cd .git;rm -rf hooks",
        "ls .git|head",
        "cd .git&&x",
        "cat .git>x",
        "(cd .git)",
        "cd `echo .git`",
    ],
)
def test_bash_dot_git_at_a_word_boundary_is_denied_with_or_without_a_slash(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".git" in _fragments_mentioned(result.reason)


@pytest.mark.parametrize(
    "command",
    [
        "cat .gitignore",
        "cat .gitattributes",
        "ls .github/workflows",
        "git clone https://example.com/repo.git",
        "git remote add o https://example.com/repo.git",
        "cat foo.gitx",
        "cat my.git.txt",
    ],
)
def test_bash_names_that_merely_contain_dot_git_stay_allowed(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_ccpr_local_is_denied_for_a_subagent_even_when_reading(tmp_path):
    payload = _payload(
        tool_name="Bash", tool_input={"command": "cat .ccpr-local/x"}, agent_type="senior-developer"
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-local" in _fragments_mentioned(result.reason)


def test_bash_ccpr_local_is_allowed_for_the_main_session(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "cat .ccpr-local/x"})

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


def test_bash_any_command_is_allowed_for_a_read_only_agent_when_it_names_no_fragment(tmp_path):
    """Bash for a read-only agent is not restricted beyond the fragments (its
    shipped definitions carry no Bash tool at all).
    """
    payload = _payload(tool_name="Bash", tool_input={"command": "cat src/main.py"}, agent_type="code-reviewer")

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed


DISGUISED_WORK_ITEM_MUTATIONS = [
    "ccpr 'item' set wi-1 --clear-sprint",
    "ccpr item 'set' wi-1 --clear-sprint",
    "ccpr item s\\et wi-1 --clear-sprint",
    'ccpr i""tem set wi-1 --clear-sprint',
    "ccpr item ${x:-set} wi-1 --clear-sprint",
    "ccpr item${IFS}set wi-1 --clear-sprint",
    "ccpr item $'set' wi-1 --clear-sprint",
    "ccpr 'milestone' add v1",
    "ccpr milestone ad''d v1",
]


@pytest.mark.parametrize("command", DISGUISED_WORK_ITEM_MUTATIONS)
def test_a_disguised_work_item_mutation_is_denied_for_a_non_planning_agent(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize("command", DISGUISED_WORK_ITEM_MUTATIONS)
def test_a_disguised_work_item_mutation_stays_allowed_for_a_planning_agent(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="project-planner")

    result = _decide(payload, project_root=tmp_path)

    assert result.allowed, result.reason


def test_the_main_session_may_write_any_agents_memory_file(tmp_path):
    for tool_name in ("Write", "Edit"):
        payload = _payload(
            tool_name=tool_name,
            tool_input={"file_path": ".claude/agent-memory/qa-tester/MEMORY.md", "content": "x"},
        )

        assert _decide(payload, project_root=tmp_path).allowed


def test_the_main_session_may_git_add_and_commit_agent_memory_by_explicit_path(tmp_path):
    paths = ".claude/agent-memory/debugger/MEMORY.md docs/project/stack.md"
    for command in (f"git add -- {paths}", f'git commit -m "docs: x" -- {paths}'):
        payload = _payload(tool_name="Bash", tool_input={"command": command})

        assert _decide(payload, project_root=tmp_path).allowed


# --- .claude/settings.json and .claude/settings.local.json ---------------

SETTINGS_FILES = [".claude/settings.json", ".claude/settings.local.json"]


@pytest.mark.parametrize("tool_name,field", [("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")])
@pytest.mark.parametrize("path", SETTINGS_FILES)
def test_subagent_may_not_write_the_claude_settings_files(tmp_path, tool_name, field, path):
    (tmp_path / ".claude").mkdir()
    payload = _payload(tool_name=tool_name, tool_input={field: path}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "hook registration" in result.reason


@pytest.mark.parametrize("path", [".CLAUDE/Settings.JSON", ".Claude/SETTINGS.LOCAL.JSON", "./.claude//settings.json"])
def test_subagent_claude_settings_denial_survives_case_and_path_variants(tmp_path, path):
    (tmp_path / ".claude").mkdir()
    payload = _payload(tool_name="Write", tool_input={"file_path": path, "content": "x"}, agent_type="senior-developer")

    assert not _decide(payload, project_root=tmp_path).allowed


def test_subagent_may_not_write_the_claude_settings_through_a_symlink(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "alias.json").symlink_to(tmp_path / ".claude" / "settings.json")
    payload = _payload(
        tool_name="Edit", tool_input={"file_path": "alias.json"}, agent_type="senior-developer"
    )

    assert not _decide(payload, project_root=tmp_path).allowed


@pytest.mark.parametrize("path", SETTINGS_FILES)
def test_main_session_may_write_the_claude_settings_files(tmp_path, path):
    (tmp_path / ".claude").mkdir()
    payload = _payload(tool_name="Write", tool_input={"file_path": path, "content": "{}"})

    assert _decide(payload, project_root=tmp_path).allowed


# --- .claude/rules/** (the project constitution) --------------------------


@pytest.mark.parametrize("tool_name,field", [("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")])
@pytest.mark.parametrize("path", [".claude/rules/constitution.md", ".CLAUDE/Rules/Constitution.MD", "./.claude//rules/other.md"])
def test_subagent_may_not_write_the_claude_rules(tmp_path, tool_name, field, path):
    (tmp_path / ".claude" / "rules").mkdir(parents=True)
    payload = _payload(tool_name=tool_name, tool_input={field: path}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "constitution" in result.reason


def test_subagent_may_not_write_the_claude_rules_through_a_symlink(tmp_path):
    (tmp_path / ".claude" / "rules").mkdir(parents=True)
    (tmp_path / ".claude" / "rules" / "constitution.md").write_text("x", encoding="utf-8")
    (tmp_path / "alias.md").symlink_to(tmp_path / ".claude" / "rules" / "constitution.md")
    payload = _payload(tool_name="Edit", tool_input={"file_path": "alias.md"}, agent_type="senior-developer")

    assert not _decide(payload, project_root=tmp_path).allowed


def test_main_session_may_write_the_claude_rules(tmp_path):
    (tmp_path / ".claude" / "rules").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".claude/rules/constitution.md", "content": "x"})

    assert _decide(payload, project_root=tmp_path).allowed


def test_bash_subagent_naming_the_claude_rules_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash", tool_input={"command": "echo x > .claude/rules/constitution.md"}, agent_type="senior-developer"
    )

    assert not _decide(payload, project_root=tmp_path).allowed


def test_subagent_may_still_write_an_unrelated_claude_file_and_its_own_memory(tmp_path):
    (tmp_path / ".claude" / "agent-memory" / "senior-developer").mkdir(parents=True)
    other = _payload(
        tool_name="Write", tool_input={"file_path": ".claude/foo.json", "content": "x"}, agent_type="senior-developer"
    )
    memory = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/senior-developer/n.md", "content": "x"},
        agent_type="senior-developer",
    )

    assert _decide(other, project_root=tmp_path).allowed
    assert _decide(memory, project_root=tmp_path).allowed


@pytest.mark.parametrize(
    "command",
    [
        "sed -i 's/x/y/' .claude/settings.json",
        "echo {} > .claude/settings.local.json",
        "SED -I S/X/Y/ .CLAUDE\\SETTINGS.JSON",
        "mv .claude/settings.json.bak .claude/settings.json",
    ],
)
def test_bash_subagent_naming_the_claude_settings_files_is_denied(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".claude" in _fragments_mentioned(result.reason)


def test_bash_main_session_naming_the_claude_settings_file_is_allowed(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "sed -i 's/x/y/' .claude/settings.json"})

    assert _decide(payload, project_root=tmp_path).allowed



# --- symlinked protected paths, boundary pinning ---------------------------


def _symlink_to_outside(tmp_path, link_relative):
    outside = tmp_path / "outside" / "target.txt"
    outside.parent.mkdir(parents=True)
    outside.write_text("{}", encoding="utf-8")
    project = tmp_path / "proj"
    link = project / link_relative
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)
    return project


@pytest.mark.parametrize("link", [".claude/settings.json", ".ccpr-state/inbox/seen.md"])
def test_protected_path_that_is_a_symlink_to_a_file_outside_the_project_stays_protected(tmp_path, link):
    project = _symlink_to_outside(tmp_path, link)
    sub = _payload(tool_name="Write", tool_input={"file_path": link, "content": "x"}, agent_type="senior-developer")
    main = _payload(tool_name="Write", tool_input={"file_path": link, "content": "x"})

    assert not _decide(sub, project_root=project).allowed
    if link.startswith(".claude"):
        assert _decide(main, project_root=project).allowed
    else:
        assert not _decide(main, project_root=project).allowed


@pytest.mark.parametrize(
    "command",
    [
        'cat ".claude/settings.json"',
        "echo $(cat .claude/settings.json)",
        "echo x >> .claude/settings.local.json",
        "sed -i s/a/b/ ./.claude/settings.json",
        "echo x>.claude/settings.json; ls",
        "cp .claude/settings.json.bak x; rm .claude/settings.json",
    ],
)
def test_bash_subagent_claude_settings_boundary_denials(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".claude" in _fragments_mentioned(result.reason)


def test_bash_subagent_absolute_claude_settings_path_is_denied(tmp_path):
    payload = _payload(
        tool_name="Bash", tool_input={"command": f"cat {tmp_path}/.claude/settings.json"}, agent_type="senior-developer"
    )

    assert not _decide(payload, project_root=tmp_path).allowed


def test_bash_denial_names_a_settings_file_once_when_the_command_repeats_it(tmp_path):
    payload = _payload(
        tool_name="Bash",
        tool_input={"command": "cp .claude/settings.json .claude/settings.json"},
        agent_type="senior-developer",
    )

    result = _decide(payload, project_root=tmp_path)

    assert _fragments_mentioned(result.reason) == ".claude"



@pytest.mark.parametrize("path", [".claude/sub/settings.json", "foo/.claude/settings.json", ".claude/settings.jsonc"])
def test_subagent_write_to_a_settings_lookalike_path_is_allowed(tmp_path, path):
    (tmp_path / Path(path).parent).mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": path, "content": "x"}, agent_type="senior-developer")

    assert _decide(payload, project_root=tmp_path).allowed


def test_ccpr_local_decisions_are_unchanged(tmp_path):
    (tmp_path / ".ccpr-local").mkdir()
    sub = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-local/a.md"}, agent_type="senior-developer")
    main = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-local/a.md"})

    assert not _decide(sub, project_root=tmp_path).allowed
    assert _decide(main, project_root=tmp_path).allowed


def test_agent_memory_symlinked_elsewhere_still_gets_the_owner_check_on_the_lexical_path(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "n.md").write_text("x", encoding="utf-8")
    memory = tmp_path / ".claude" / "agent-memory" / "qa-tester"
    memory.mkdir(parents=True)
    (memory / "n.md").symlink_to(tmp_path / "docs" / "n.md")
    other_agent = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/qa-tester/n.md", "content": "x"},
        agent_type="senior-developer",
    )
    owner = _payload(
        tool_name="Write",
        tool_input={"file_path": ".claude/agent-memory/qa-tester/n.md", "content": "x"},
        agent_type="qa-tester",
    )

    assert not _decide(other_agent, project_root=tmp_path).allowed
    assert _decide(owner, project_root=tmp_path).allowed


# --- subagent Bash may not name `.claude` at all ---------------------------

MUTATING_CLAUDE_COMMANDS = [
    "rm -rf .claude",
    "mv .claude .claude.off",
    "git checkout -- .claude",
    "git restore .claude",
    "find .claude -name 'settings*' -delete",
    "rm .claude//settings.json",
    "rm .claude/./settings.json",
    "rm '.claude'/settings.json",
    'rm .claude/"settings.json"',
    'ls ".claude"',
    "cat $HOME/.claude/settings.json",
    "cat /abs/proj/.claude/x",
    "RM -RF .CLAUDE",
    "git checkout -- :.claude",
    "git restore :.claude",
    "git show HEAD:.claude/settings.json",
    "rm -rf .claude\\settings.json",
]


@pytest.mark.parametrize("command", MUTATING_CLAUDE_COMMANDS)
def test_bash_subagent_naming_dot_claude_is_denied(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="senior-developer")

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert _fragments_mentioned(result.reason) == ".claude"


@pytest.mark.parametrize("command", MUTATING_CLAUDE_COMMANDS)
def test_bash_main_session_naming_dot_claude_is_allowed(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    assert _decide(payload, project_root=tmp_path).allowed


@pytest.mark.parametrize(
    "command", ["ls src", "cat .claudeignore", "cp x foo.claude.bak", "cat my.claude", "echo .claude_x"]
)
def test_bash_subagent_dot_claude_lookalikes_pass(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type="senior-developer")

    assert _decide(payload, project_root=tmp_path).allowed


# --- <project>/ccpr.config.yml: subagents may not touch it ------------------

SUBAGENT = "senior-developer"


@pytest.mark.parametrize("tool_name", ["Write", "Edit"])
def test_a_subagent_may_not_write_or_edit_the_project_config(tmp_path, tool_name):
    payload = _payload(
        tool_name=tool_name,
        tool_input={"file_path": "ccpr.config.yml", "content": "regulatory: []\n"},
        agent_type=SUBAGENT,
    )

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "ccpr.config.yml" in result.reason


def test_a_subagent_may_not_write_the_project_config_by_absolute_path_or_case_variant(tmp_path):
    for file_path in (str(tmp_path / "ccpr.config.yml"), "CCPR.Config.YML", "./ccpr.config.yml"):
        payload = _payload(tool_name="Write", tool_input={"file_path": file_path, "content": "x"}, agent_type=SUBAGENT)

        assert not _decide(payload, project_root=tmp_path).allowed, file_path


def test_a_subagent_may_not_write_below_a_directory_named_like_the_project_config(tmp_path):
    # The engine reads a directory of that name as an invalid config, so planting
    # one would lock every engine command.
    payload = _payload(tool_name="Write", tool_input={"file_path": "ccpr.config.yml/x.md", "content": "x"}, agent_type=SUBAGENT)

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed


@pytest.mark.parametrize(
    "command",
    [
        "rm ccpr.config.yml",
        "mv ccpr.config.yml /tmp/gone.yml",
        "echo 'regulatory: []' >> ccpr.config.yml",
        "sed -i 's/gdpr//' ./ccpr.config.yml",
        "cat x > \"$CLAUDE_PROJECT_DIR/ccpr.config.yml\"",
    ],
)
def test_a_subagent_may_not_touch_the_project_config_through_bash(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type=SUBAGENT)

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "ccpr.config.yml" in _fragments_mentioned(result.reason)


def test_the_main_session_may_write_the_project_config(tmp_path):
    write = _payload(tool_name="Write", tool_input={"file_path": "ccpr.config.yml", "content": "x"})
    bash = _payload(tool_name="Bash", tool_input={"command": "echo x >> ccpr.config.yml"})

    assert _decide(write, project_root=tmp_path).allowed
    assert _decide(bash, project_root=tmp_path).allowed


def test_a_file_merely_named_like_the_config_is_not_protected(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "cat my-ccpr.config.yml.bak"}, agent_type=SUBAGENT)

    assert _decide(payload, project_root=tmp_path).allowed


def test_the_ccpr_submodule_copy_of_the_config_stays_denied_for_everyone(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr/ccpr.config.yml", "content": "x"})

    assert not _decide(payload, project_root=tmp_path).allowed


# --- `ccpr config write|propose-mappings`: main session only ----------------


@pytest.mark.parametrize(
    "command",
    [
        "ccpr config write --answers /tmp/a.yml",
        ".ccpr/bin/ccpr config write",
        "bin/ccpr config write --dry-run",
        "/abs/proj/.ccpr/bin/ccpr config   write --answers a.yml",
        "true;ccpr config write --answers a.yml",
        "sh -c 'ccpr config write --answers a.yml'",
        "ccpr config propose-mappings",
        ".ccpr/bin/ccpr config propose-mappings --json",
    ],
)
def test_a_subagent_may_not_run_a_config_subcommand_that_writes_the_config_or_uses_the_tracker(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type=SUBAGENT)

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert "main session" in result.reason


@pytest.mark.parametrize("command", ["ccpr config show", ".ccpr/bin/ccpr config show --json", "ccpr config detect"])
def test_a_subagent_may_still_run_the_read_only_config_subcommands(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command}, agent_type=SUBAGENT)

    assert _decide(payload, project_root=tmp_path).allowed


@pytest.mark.parametrize("command", ["ccpr config write --answers /tmp/a.yml", ".ccpr/bin/ccpr config propose-mappings"])
def test_the_main_session_may_run_config_write_and_propose_mappings(tmp_path, command):
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    assert _decide(payload, project_root=tmp_path).allowed


@pytest.mark.parametrize(
    "command",
    [
        "git diff -- .ccpr-state/runs/bugfix-ab12.md",
        "git checkout -- .ccpr-state/runs/bugfix-ab12.md",
        "git commit -m x -- .ccpr-state/runs/bugfix-ab12.md",
        "rm .ccpr-state/runs/bugfix-ab12.md",
    ],
)
def test_the_main_session_cannot_run_the_recovery_commands_a_tampered_run_error_names(tmp_path, command):
    """The recovery for a locked run file is the human's (`! <command>` in Claude Code):
    the Bash guard names `.ccpr-state` for the main session too, and must stay that way.
    """
    payload = _payload(tool_name="Bash", tool_input={"command": command})

    result = _decide(payload, project_root=tmp_path)

    assert not result.allowed
    assert ".ccpr-state" in _fragments_mentioned(result.reason)


# --- setup-commit exemption for the `.ccpr` path word (IC-132) -----------


def _setup_commit_commands():
    """The two git commands of phases/setup/commit.md step 3, with `<paths>`
    filled from the setup path list the same step names ("drawn from ...").
    """
    text = (REPO_ROOT / "phases" / "setup" / "commit.md").read_text(encoding="utf-8")
    add = re.search(r"`(git add -- <paths>)`", text).group(1)
    commit = re.search(
        r"`(git commit -m \"chore: set up ccpr\" -- <paths>)`", text
    ).group(1)
    drawn = re.search(r"drawn from(.*?)\.\n", text, re.DOTALL).group(1)
    paths = re.findall(r"`([^`]+)`", drawn)
    return [
        add.replace("<paths>", " ".join(paths)),
        commit.replace("<paths>", " ".join(paths)),
    ], paths


def test_setup_commit_md_paths_are_exactly_the_exempted_setup_paths():
    _, paths = _setup_commit_commands()

    assert set(paths) == set(SETUP_COMMIT_PATHS)


def test_the_setup_commit_commands_of_commit_md_are_allowed_for_the_main_session(
    tmp_path,
):
    commands, _ = _setup_commit_commands()

    for command in commands:
        result = _decide(
            _payload(tool_name="Bash", tool_input={"command": command}),
            project_root=tmp_path,
        )
        assert result.allowed, command


def test_the_setup_commit_commands_of_commit_md_stay_denied_for_a_subagent(tmp_path):
    commands, _ = _setup_commit_commands()

    for command in commands:
        payload = _payload(
            tool_name="Bash",
            tool_input={"command": command},
            agent_type="senior-developer",
        )
        result = _decide(payload, project_root=tmp_path)
        assert not result.allowed, command


@pytest.mark.parametrize(
    "command",
    [
        "git add -- .ccpr",
        "git add -- .gitmodules .ccpr ccpr.config.yml",
        "git add -- .CCPR .Gitmodules",
        "  git add -- .ccpr  ",
        "git add -- .ccpr \\\n.gitmodules",
        "git commit -m 'chore: set up ccpr' -- .ccpr .gitmodules",
        'git commit -m "chore: set up ccpr" -- .ccpr-local .claude/agent-memory .claude/settings.json .gitignore',
    ],
)
def test_setup_commit_exemption_allows_the_fixed_forms_for_the_main_session(
    tmp_path, command
):
    result = _decide(
        _payload(tool_name="Bash", tool_input={"command": command}),
        project_root=tmp_path,
    )

    assert result.allowed


@pytest.mark.parametrize(
    "command",
    [
        "git add -- .ccpr && echo done",
        "git add -- .ccpr; rm x",
        "git add -- .ccpr | cat",
        "git add -- .ccpr || true",
        "git add -- .ccpr\n.gitmodules",
        "git add -- .ccpr .ccpr/bin/ccpr",
        "git commit -m 'chore: set up ccpr' -- .ccpr .ccpr/bin/ccpr",
        "git add -- .ccpr $(whoami)",
        "git add -- .ccpr `whoami`",
        "git add -- .ccpr > out.txt",
        "ls && git add -- .ccpr",
        "git add .ccpr",
        "git add -f -- .ccpr",
        "git add -- .ccpr --force",
        "git add -A -- .ccpr",
        "git commit --amend -m 'chore: set up ccpr' -- .ccpr",
        "git commit -a -m 'chore: set up ccpr' -- .ccpr",
        "git commit -m 'chore: set up ccpr' --no-verify -- .ccpr",
        "git commit -m 'chore: set up ccpr' .ccpr",
        "git commit -m 'chore: other' -- .ccpr",
        "git commit -m \"chore: set up ccpr' -- .ccpr",
        "git commit -m 'chore: set up ccpr' -- ./.ccpr",
        "git add -- .ccpr/x",
        "git add -- ./.ccpr",
        "git add -- .ccpr .ccpr-state",
        "git add -- .ccpr *",
        "git add -- .ccpr .git",
        "git add -- .ccpr other.txt",
        "git -C .ccpr add -- .ccpr",
    ],
)
def test_setup_commit_exemption_does_not_lift_anything_else(tmp_path, command):
    result = _decide(
        _payload(tool_name="Bash", tool_input={"command": command}),
        project_root=tmp_path,
    )

    assert not result.allowed


@pytest.mark.parametrize(
    "command",
    [
        "git show HEAD:.ccpr/bin/ccpr",
        "git ls-tree HEAD:.ccpr/",
        "git restore :.ccpr/x",
        "git checkout -- :.ccpr/bin/x",
        "git -C.ccpr/ checkout -- x",
        "make -C.ccpr/phases",
        "git add :.ccpr",
        "git restore :^.ccpr",
    ],
)
def test_bash_ccpr_directory_in_pathspec_or_option_glued_forms_is_denied(tmp_path, command):
    result = _decide(_payload(tool_name="Bash", tool_input={"command": command}), project_root=tmp_path)

    assert not result.allowed


def test_setup_commit_exemption_is_off_in_an_unattended_session(tmp_path):
    commands, _ = _setup_commit_commands()

    for command in commands:
        result = decide(
            _payload(tool_name="Bash", tool_input={"command": command}),
            ccpr_root=REPO_ROOT,
            env={"CLAUDE_PROJECT_DIR": str(tmp_path), "CCPR_UNATTENDED": "1"},
        )
        assert not result.allowed, command
