"""The runner's `--allowedTools` rules are exactly what `src/ccpr/data/phases/p5-sprint/build.md` needs.

`_matches` is OUR approximation of Claude Code's Bash rule matching as `claude --help` and
its documentation describe it: `Bash(cmd)` matches exactly `cmd`; a trailing ` *` matches
`cmd` and `cmd <anything>` (a word boundary, so `git diff *` does not match `git diffx`);
a `*` elsewhere matches any text. Claude Code additionally splits a compound command
(`&&`, `;`, `|`) and checks each part on its own, which is why the tests look at single
commands. If a real session disagrees, the live smoke test is the judge.
"""

import re

import pytest

from ccpr.engine import sprintrun
from ccpr.paths import data_root

BUILD_MD = data_root() / "phases" / "p5-sprint" / "build.md"
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_PLACEHOLDER = re.compile(r"<[^>\n]+>")
# Negative examples in build.md ("never `git add -A`"): mentioned to be forbidden.
_NEGATIVE_EXAMPLES = {"git add -A", "git add ."}


def _matches(rule, command):
    pattern = rule.removeprefix("Bash(").removesuffix(")")
    if pattern.endswith(" *"):
        base = re.escape(pattern[:-2]).replace(r"\*", ".*")
        return re.fullmatch(base + r"( .*)?", command, re.DOTALL) is not None
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), command, re.DOTALL) is not None


def _allowed(command, rules):
    return any(_matches(rule, command) for rule in rules)


def _build_md_commands():
    """Every command of build.md that a session runs: the `git ...` and `ccpr ...` spans, and the
    commands after `&&` in a `cd <worktree> && ...` span, placeholders filled in.
    """
    commands = []
    for span in _CODE_SPAN.findall(BUILD_MD.read_text(encoding="utf-8")):
        if span in _NEGATIVE_EXAMPLES:
            continue
        for part in span.split(" && "):
            part = _PLACEHOLDER.sub("x", part.strip())
            if part.startswith(("git ", "cd ", "ccpr ")):
                commands.append(part)
    return commands


def test_build_md_still_names_the_git_commands_the_rules_are_derived_from():
    commands = _build_md_commands()

    assert len(commands) >= 15
    assert any(c.startswith("git merge --no-ff") for c in commands)
    assert any(c.startswith("git worktree remove") for c in commands)
    assert not any(
        c.startswith(("git worktree add", "git rebase")) for c in commands
    )  # `ccpr sprint worktree` does these


@pytest.mark.parametrize("command", _build_md_commands())
def test_every_git_command_of_build_md_is_allowed(command):
    assert _allowed(command, sprintrun.allowed_tools("pytest -q")), command


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin main",
        "git push --force",
        "git reset --hard",
        "git reset --hard HEAD~1",
        "git clean -fd",
        "git config user.name x",
        "git config --global x y",
        "git branch -D item/x",
        "git branch -f main HEAD~1",
        "git branch -m a b",
        "git worktree prune",
        "git worktree lock x",
        "git -C x push",
        "git -C x push origin main",
        "git -C x reset --hard",
        "git -C x reset --hard HEAD~1",
        "git -C x clean -fd",
        "git -C x config user.name x",
        "git -C x config --global x y",
        "git -C x branch -D item/x",
        "git -C x worktree prune",
        "git -C x merge item/x",
        "git -C x rebase main",
        "git -C x checkout main",
        "git -C x statusx",
        "git rebase main",
        "git branch --list",
        "git worktree add x y",
        "git worktree list",
        "git checkout main",
        "git stash",
        "git diffx",
        "git statusx",
        "git rev-parse HEAD",
        "git merge-base a b",
        "git tag -d x",
        "git remote add x y",
        "rm -rf x",
        "curl x",
    ],
)
def test_nothing_wider_than_the_build_flow_is_allowed(command):
    assert not _allowed(command, sprintrun.allowed_tools("pytest -q")), command


def test_the_test_command_is_allowed_exactly_and_with_arguments_and_only_when_configured():
    rules = sprintrun.allowed_tools("pytest -q")

    assert _allowed("pytest -q", rules) and _allowed("pytest -q tests/x.py", rules)
    assert not _allowed("pytest", rules)
    assert not any("pytest" in rule for rule in sprintrun.allowed_tools(None))
    assert not any("pytest" in rule for rule in sprintrun.allowed_tools("  "))


def test_the_ccpr_command_and_cd_are_allowed():
    rules = sprintrun.allowed_tools()

    for command in ("ccpr item resolve x", "ccpr sprint next-item", "cd ../project.worktrees/x"):
        assert _allowed(command, rules), command


@pytest.mark.parametrize(
    "command",
    [
        "git -C x status",
        "git -C x status --short",
        "git -C ../proj.worktrees/IC-1 add src/a.py tests/test_a.py",
        "git -C x commit -m 'fix: x'",
        "git -C x diff main...item/x",
        "git -C x log main..item/x",
    ],
)
def test_the_worktree_git_forms_of_the_step_4_briefing_are_allowed(command):
    assert _allowed(command, sprintrun.allowed_tools("pytest -q")), command


def test_every_rule_but_the_test_command_is_used_by_a_command_named_in_build_md():
    """`ccpr` and `cd` are used by the `ccpr ...` spans and the `cd <worktree> && ...` span of
    build.md; the test command is not in `_ALLOWED_COMMANDS` (it is appended from the config,
    and `test_the_test_command_is_allowed_exactly_and_with_arguments_and_only_when_configured`
    covers it), so it is not part of this check.
    """
    named = _build_md_commands()

    for entry in sprintrun._ALLOWED_COMMANDS:
        rules = (f"Bash({entry})", f"Bash({entry} *)")
        assert any(_matches(rule, command) for rule in rules for command in named), entry


_DENIED_SUBCOMMANDS = (
    "push",
    "reset",
    "clean",
    "config",
    "checkout",
    "restore",
    "switch",
    "branch -D",
    "worktree prune",
    "rebase",
    "merge",
    "remote",
    "fetch",
    "pull",
    "gc",
    "update-ref",
    "filter-branch",
)


def _denied(command):
    return _allowed(command, sprintrun.disallowed_tools())


def test_the_deny_list_is_exactly_each_listed_subcommand_bare_and_with_arguments_in_the_git_c_form():
    expected = [rule for sub in _DENIED_SUBCOMMANDS for rule in (f"Bash(git -C * {sub})", f"Bash(git -C * {sub} *)")]

    assert sprintrun.disallowed_tools() == expected
    assert len(expected) == 34


@pytest.mark.parametrize("sub", _DENIED_SUBCOMMANDS)
def test_every_listed_subcommand_is_denied_bare_and_with_arguments(sub):
    assert _denied(f"git -C x {sub}"), sub
    assert _denied(f"git -C ../proj.worktrees/IC-1 {sub} --flag value"), sub


def test_the_push_trick_through_a_word_spanning_star_is_denied_though_an_allow_rule_matches_it():
    command = "git -C x push status item/X:refs/heads/y"

    assert _allowed(command, sprintrun.allowed_tools("pytest -q"))  # `git -C * status` spans "push"
    assert _denied(command)  # a deny rule wins over the allow rule in Claude Code


@pytest.mark.parametrize("command", _build_md_commands())
def test_no_deny_rule_matches_a_command_build_md_names(command):
    assert not _denied(command), command


@pytest.mark.parametrize(
    "command",
    [
        "git -C x status",
        "git -C x status --short",
        "git -C x add src/a.py tests/test_a.py",
        "git -C x commit -m 'add d2'",
        "git -C x commit -F ../proj.worktrees/IC-1.commit-msg",
        "git -C x diff main...item/x",
        "git -C x log main..item/x",
    ],
)
def test_the_worktree_git_forms_of_the_step_4_briefing_are_not_denied(command):
    assert not _denied(command), command


def test_a_commit_message_containing_a_denied_word_is_denied_known_false_positive_commit_with_dash_f_instead():
    assert _denied("git -C x commit -m 'fix: reset the parser'")
    assert not _denied("git -C x commit -F ../proj.worktrees/IC-1.commit-msg")


@pytest.mark.parametrize(
    "command",
    [
        "git merge --no-ff -m 'merge item/x' item/x",
        "git merge item/x",
        "git branch -d item/x",
        "git branch --merged",
        "git worktree remove --force x",
        "git commit -m 'docs: sprint record for x' -- docs/project/sprint.md",
    ],
)
def test_the_plain_main_checkout_forms_are_allowed_and_not_denied(command):
    assert _allowed(command, sprintrun.allowed_tools("pytest -q")), command
    assert not _denied(command), command
