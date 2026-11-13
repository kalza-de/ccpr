"""The runner's `--allowedTools` rules are exactly what `src/ccpr/data/phases/p5-sprint/build.md` needs.

Every git rule names an exact path (`git -C <path> <subcommand>`); `_matches` is OUR approximation of
Claude Code's Bash rule matching as `claude --help` and its documentation describe it: `Bash(cmd)` matches
exactly `cmd`; a trailing ` *` matches `cmd` and `cmd <anything>` (a word boundary, so `git diff *` does not
match `git diffx`); a `*` elsewhere matches any text. Claude Code additionally splits a compound command
(`&&`, `;`, `|`) and checks each part on its own, which is why the tests look at single commands. If a real
session disagrees, the live smoke test is the judge.
"""

import os
import re

import pytest

from ccpr.engine import sprintrun
from ccpr.paths import data_root

BUILD_MD = data_root() / "phases" / "p5-sprint" / "build.md"
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_PLACEHOLDER = re.compile(r"<[^>\n]+>")
# Negative examples in build.md ("never `git add -A`") are mentioned to be forbidden; the `...` forms
# state the rule about the git form and are no command.
_NEGATIVE_EXAMPLES = {
    "git add -A",
    "git add .",
    "cd <worktree> && git status",
    "git ...",
    "git -C <project root> ...",
    "git -C <worktree> ...",
    "git -C <sprint worktree> ...",
    "git -C <sprint worktree>",
    "git -C <project root>",
}
PROJECT = "/work/proj"
WORKTREE = "/work/proj.worktrees/IC-1"
SPRINT_WORKTREE = "/work/proj.worktrees/software-project-1"
_ITEM = {"project_root": PROJECT, "worktree": WORKTREE}


def _matches(rule, command):
    pattern = rule.removeprefix("Bash(").removesuffix(")")
    if pattern.endswith(" *"):
        base = re.escape(pattern[:-2]).replace(r"\*", ".*")
        return re.fullmatch(base + r"( .*)?", command, re.DOTALL) is not None
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), command, re.DOTALL) is not None


def _allowed(command, rules):
    return any(_matches(rule, command) for rule in rules)


def _item_rules(test_command="pytest -q"):
    return sprintrun.allowed_tools(PROJECT, WORKTREE, test_command, SPRINT_WORKTREE)


def _closing_rules():
    return sprintrun.allowed_tools(PROJECT)


def _build_md_commands():
    """Every command of build.md that a session runs: the `git ...` and `ccpr ...` spans, and the
    commands after `&&` in a `cd <worktree> && ...` span; `<project root>` and `<worktree>` are
    filled with the test's paths (`<sprint worktree>` is a worktree of its own), other placeholders with `x`.
    """
    commands = []
    for span in _CODE_SPAN.findall(BUILD_MD.read_text(encoding="utf-8")):
        if span in _NEGATIVE_EXAMPLES:
            continue
        for part in span.split(" && "):
            part = part.strip().replace("<project root>", PROJECT).replace("<worktree>", WORKTREE)
            part = part.replace("<sprint worktree>", SPRINT_WORKTREE)
            part = _PLACEHOLDER.sub("x", part)
            if part.startswith(("git ", "cd ", "ccpr ")):
                commands.append(part)
    return commands


def test_build_md_still_names_the_git_commands_the_rules_are_derived_from():
    commands = _build_md_commands()

    assert len(commands) >= 15
    assert any(c.startswith(f"git -C {SPRINT_WORKTREE} merge --no-ff") for c in commands)
    assert any(c.startswith(f"git -C {SPRINT_WORKTREE} branch -d") for c in commands)
    assert any(c.startswith(f"git -C {PROJECT} worktree remove") for c in commands)
    assert not any(c.startswith(f"git -C {PROJECT} merge") for c in commands)
    assert not any(
        c.startswith(("git worktree add", "git rebase")) for c in commands
    )  # `ccpr sprint worktree` does these


@pytest.mark.parametrize("command", _build_md_commands())
def test_every_git_command_of_build_md_is_allowed(command):
    assert _allowed(command, _item_rules()), command


@pytest.mark.parametrize("command", _build_md_commands())
def test_no_git_command_of_build_md_is_bare(command):
    assert not command.startswith("git ") or command.startswith("git -C /work/"), command


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git status",
        "git merge item/x",
        "git branch -d item/x",
        "git worktree remove --force x",
        f"git -C {PROJECT} merge item/x",
        f"git -C {PROJECT} merge --abort",
        f"git -C {PROJECT} branch --merged",
        f"git -C {PROJECT} branch -d item/x",
        f"git -C {SPRINT_WORKTREE} push",
        f"git -C {SPRINT_WORKTREE} push status item/X:refs/heads/y",
        f"git -C {SPRINT_WORKTREE} reset --hard",
        f"git -C {SPRINT_WORKTREE} clean -fd",
        f"git -C {SPRINT_WORKTREE} config user.name x",
        f"git -C {SPRINT_WORKTREE} branch -D item/x",
        f"git -C {SPRINT_WORKTREE} worktree prune",
        f"git -C {SPRINT_WORKTREE} worktree remove x",
        f"git -C {SPRINT_WORKTREE} rebase main",
        f"git -C {SPRINT_WORKTREE} checkout main",
        f"git -C {SPRINT_WORKTREE} -c core.pager=cat status",
        f"git -C {SPRINT_WORKTREE}/.. status",
        f"git -C {SPRINT_WORKTREE}x status",
        f"git -C {SPRINT_WORKTREE} add x",
        f"git -C {SPRINT_WORKTREE} commit -m x",
        f"git -C {WORKTREE} push",
        f"git -C {WORKTREE} push origin main",
        f"git -C {WORKTREE} reset --hard",
        f"git -C {WORKTREE} clean -fd",
        f"git -C {WORKTREE} config user.name x",
        f"git -C {WORKTREE} branch -D item/x",
        f"git -C {WORKTREE} worktree prune",
        f"git -C {WORKTREE} merge item/x",
        f"git -C {WORKTREE} rebase main",
        f"git -C {WORKTREE} checkout main",
        f"git -C {WORKTREE} statusx",
        f"git -C {WORKTREE} -c core.pager=cat status",
        f"git -C {WORKTREE} -c core.fsmonitor=x status",
        f"git -C {WORKTREE} --exec-path=x status",
        f"git -C {WORKTREE} push status item/X:refs/heads/y",
        f"git -C {WORKTREE}/.. status",
        f"git -C {WORKTREE}x status",
        "git -C /work/other status",
        f"git -C {PROJECT} -c core.pager=cat status",
        f"git -C {PROJECT} push",
        f"git -C {PROJECT} push status item/X:refs/heads/y",
        f"git -C {PROJECT} reset --hard",
        f"git -C {PROJECT} clean -fd",
        f"git -C {PROJECT} config user.name x",
        f"git -C {PROJECT} branch -D item/x",
        f"git -C {PROJECT} branch --list",
        f"git -C {PROJECT} worktree prune",
        f"git -C {PROJECT} worktree add x y",
        f"git -C {PROJECT} rebase main",
        f"git -C {PROJECT} checkout main",
        f"git -C {PROJECT}/.. status",
        "git rebase main",
        "git stash",
        "git diffx",
        "git rev-parse HEAD",
        "git tag -d x",
        "git remote add x y",
        "rm -rf x",
        "curl x",
    ],
)
def test_nothing_wider_than_the_build_flow_is_allowed(command):
    assert not _allowed(command, _item_rules()), command


def test_the_test_command_is_allowed_exactly_and_with_arguments_and_only_when_configured():
    rules = _item_rules("pytest -q")

    assert _allowed("pytest -q", rules) and _allowed("pytest -q tests/x.py", rules)
    assert not _allowed("pytest", rules)
    assert not any("pytest" in rule for rule in _item_rules(None))
    assert not any("pytest" in rule for rule in _item_rules("  "))


def test_the_ccpr_command_and_cd_are_allowed_in_an_item_session():
    rules = _item_rules()

    for command in ("ccpr item resolve x", "ccpr sprint next-item", f"cd {WORKTREE}"):
        assert _allowed(command, rules), command


_ITEM_PROJECT_SUBCOMMANDS = (
    "status",
    "add",
    "commit",
    "branch --show-current",
    "worktree remove",
)
_SPRINT_WORKTREE_SUBCOMMANDS = (
    "status",
    "diff",
    "log",
    "merge",
    "branch --merged",
    "branch --show-current",
    "branch -d",
)
_WORKTREE_SUBCOMMANDS = ("status", "add", "commit", "diff", "log")
_CLOSING_PROJECT_SUBCOMMANDS = ("status", "log", "diff")


def _git_rules(rules):
    return [rule for rule in rules if rule.startswith("Bash(git ")]


def _expected_git_rules(path, subcommands):
    return [rule for sub in subcommands for rule in (f"Bash(git -C {path} {sub})", f"Bash(git -C {path} {sub} *)")]


def test_an_item_session_gets_the_item_sprint_and_project_root_git_rules_bare_and_with_arguments():
    assert _git_rules(_item_rules()) == _expected_git_rules(WORKTREE, _WORKTREE_SUBCOMMANDS) + _expected_git_rules(
        SPRINT_WORKTREE, _SPRINT_WORKTREE_SUBCOMMANDS
    ) + _expected_git_rules(PROJECT, _ITEM_PROJECT_SUBCOMMANDS)


def test_an_item_session_may_merge_in_the_sprint_worktree_but_not_in_the_project_root():
    rules = _item_rules()

    for command in (
        f'git -C {SPRINT_WORKTREE} merge --no-ff -m "feat: x (IC-1)" item/IC-1',
        f"git -C {SPRINT_WORKTREE} merge --abort",
        f"git -C {SPRINT_WORKTREE} branch -d item/IC-1",
        f"git -C {SPRINT_WORKTREE} branch --merged",
    ):
        assert _allowed(command, rules), command
    for command in (f"git -C {PROJECT} merge item/IC-1", f"git -C {PROJECT} branch -d item/IC-1"):
        assert not _allowed(command, rules), command


def test_a_session_of_a_run_without_a_sprint_worktree_gets_the_sprint_rules_on_the_project_root():
    rules = sprintrun.allowed_tools(PROJECT, WORKTREE, "pytest -q")

    for command in (
        f"git -C {PROJECT} merge --no-ff -m x item/IC-1",
        f"git -C {PROJECT} merge --abort",
        f"git -C {PROJECT} branch --merged",
        f"git -C {PROJECT} branch -d item/IC-1",
        f"git -C {PROJECT} worktree remove --force {WORKTREE}",
    ):
        assert _allowed(command, rules), command
    assert sorted(_git_rules(rules)) == sorted(
        _expected_git_rules(WORKTREE, _WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(PROJECT, [*_SPRINT_WORKTREE_SUBCOMMANDS, "add", "commit", "worktree remove"])
    )
    assert len(rules) == len(set(rules))


def test_the_closing_session_gets_no_sprint_worktree_rule_even_when_one_is_named():
    rules = sprintrun.allowed_tools(PROJECT, None, "pytest -q", SPRINT_WORKTREE)

    assert _git_rules(rules) == _expected_git_rules(PROJECT, _CLOSING_PROJECT_SUBCOMMANDS)
    assert not any(SPRINT_WORKTREE in rule for rule in rules)


def test_the_closing_session_gets_read_only_git_on_the_project_root_and_no_worktree_rule():
    rules = _closing_rules()

    assert _git_rules(rules) == _expected_git_rules(PROJECT, _CLOSING_PROJECT_SUBCOMMANDS)
    assert "Bash(ccpr)" in rules and "Bash(ccpr *)" in rules
    assert not any(" worktrees" in rule or ".worktrees" in rule for rule in rules)


def test_the_closing_session_has_no_cd_no_test_command_and_no_writing_git():
    rules = sprintrun.allowed_tools(PROJECT, None, "pytest -q")

    assert not any(rule.startswith(("Bash(cd", "Bash(pytest")) for rule in rules)
    for command in (
        f"git -C {PROJECT} add x",
        f"git -C {PROJECT} commit -m x",
        f"git -C {PROJECT} merge item/x",
        f"git -C {PROJECT} branch -d item/x",
        f"git -C {PROJECT} worktree remove x",
        f"git -C {WORKTREE} status",
        f"git -C {PROJECT} -c core.pager=cat status",
        "git status",
    ):
        assert not _allowed(command, rules), command
    for command in (f"git -C {PROJECT} status", f"git -C {PROJECT} log --oneline", f"git -C {PROJECT} diff HEAD"):
        assert _allowed(command, rules), command


def test_the_bare_git_forms_are_not_allowed_in_any_session():
    for rules in (_item_rules(), _closing_rules()):
        for command in ("git status", "git diff", "git log", "git add x", "git commit -m x", "git merge x"):
            assert not _allowed(command, rules), command


_GIT_RULE = re.compile(r"Bash\(git -C (/[^ *]+) ([a-z][a-z -]*?)( \*)?\)")


@pytest.mark.parametrize("rules", [_item_rules(), _closing_rules()], ids=["item", "closing"])
def test_no_git_rule_has_a_star_before_the_subcommand(rules):
    git_rules = _git_rules(rules)

    assert git_rules
    for rule in git_rules:
        match = _GIT_RULE.fullmatch(rule)
        assert match, rule  # `git -C <absolute path> <subcommand>`, a `*` only as the trailing argument wildcard
        assert match.group(1) in (PROJECT, WORKTREE, SPRINT_WORKTREE), rule


def test_a_symlinked_project_gets_the_rules_for_the_path_as_given_and_for_its_realpath(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    project = str(link / "proj")
    worktree = str(link / "proj.worktrees" / "IC-1")
    sprint_worktree = str(link / "proj.worktrees" / "software-project-1")
    real_project = os.path.realpath(project)
    real_worktree = os.path.realpath(worktree)
    real_sprint_worktree = os.path.realpath(sprint_worktree)
    assert real_project != project and real_worktree != worktree and real_sprint_worktree != sprint_worktree

    rules = sprintrun.allowed_tools(project, worktree, None, sprint_worktree)

    for path in (project, real_project, worktree, real_worktree, sprint_worktree, real_sprint_worktree):
        assert _allowed(f"git -C {path} status", rules), path
    assert _allowed(f"git -C {real_sprint_worktree} merge item/x", rules)
    assert not _allowed(f"git -C {real_sprint_worktree} -c x=y status", rules)
    assert not _allowed(f"git -C {real_project} merge item/x", rules)
    assert _git_rules(rules) == (
        _expected_git_rules(worktree, _WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(real_worktree, _WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(sprint_worktree, _SPRINT_WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(real_sprint_worktree, _SPRINT_WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(project, _ITEM_PROJECT_SUBCOMMANDS)
        + _expected_git_rules(real_project, _ITEM_PROJECT_SUBCOMMANDS)
    )


def test_a_project_that_is_its_own_realpath_gets_each_rule_once(tmp_path):
    project = str(tmp_path.resolve() / "proj")
    worktree = str(tmp_path.resolve() / "proj.worktrees" / "IC-1")
    sprint_worktree = str(tmp_path.resolve() / "proj.worktrees" / "software-project-1")

    rules = sprintrun.allowed_tools(project, worktree, None, sprint_worktree)

    assert len(rules) == len(set(rules))
    assert _git_rules(rules) == (
        _expected_git_rules(worktree, _WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(sprint_worktree, _SPRINT_WORKTREE_SUBCOMMANDS)
        + _expected_git_rules(project, _ITEM_PROJECT_SUBCOMMANDS)
    )


def test_a_symlinked_project_closing_session_gets_both_forms_of_the_project_root_only(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    project = str(link / "proj")

    rules = sprintrun.allowed_tools(project)

    assert _git_rules(rules) == _expected_git_rules(project, _CLOSING_PROJECT_SUBCOMMANDS) + _expected_git_rules(
        os.path.realpath(project), _CLOSING_PROJECT_SUBCOMMANDS
    )


def test_every_rule_is_used_by_a_command_named_in_build_md():
    """The item session's rules except the test command (it is appended from the config; covered by
    `test_the_test_command_is_allowed_exactly_and_with_arguments_and_only_when_configured`).
    """
    named = _build_md_commands()

    bases = dict.fromkeys(rule.removesuffix(" *)").removesuffix(")") for rule in _item_rules(None))
    for base in bases:
        pair = (f"{base})", f"{base} *)")
        assert any(_matches(rule, command) for rule in pair for command in named), base


def test_the_deny_list_of_the_earlier_runner_is_gone():
    assert not hasattr(sprintrun, "disallowed_tools")
    assert not hasattr(sprintrun, "_DENIED_GIT_C_SUBCOMMANDS")


def test_the_worktree_path_of_an_item_is_next_to_the_project_root():
    assert sprintrun.item_worktree("/work/proj", "IC-1") == "/work/proj.worktrees/IC-1"


# -- paths the shell quotes -----------------------------------------------------

_QUOTED_GIT_RULE = re.compile(r"""Bash\(git -C (?:"[^"*]+"|'[^'*]+') ([a-z][a-z -]*?)( \*)?\)""")


def test_a_path_with_a_space_also_gets_its_git_rules_in_double_and_single_quotes():
    project = "/my work/proj"
    worktree = "/my work/proj.worktrees/IC-1"
    sprint_worktree = "/my work/proj.worktrees/software-project-1"

    rules = sprintrun.allowed_tools(project, worktree, None, sprint_worktree)

    for path in (project, worktree, sprint_worktree):
        assert f"Bash(git -C {path} status)" in rules
        for quote in ('"', "'"):
            assert f"Bash(git -C {quote}{path}{quote} status)" in rules
            assert f"Bash(git -C {quote}{path}{quote} status *)" in rules
    assert _allowed(f'git -C "{project}" status --short', rules)
    assert _allowed(f"git -C '{sprint_worktree}' merge item/x", rules)
    assert _allowed(f'git -C "{sprint_worktree}" branch -d item/x', rules)
    assert _allowed(f'git -C "{worktree}" commit -m x', rules)
    assert not _allowed(f'git -C "{project}" push', rules)
    assert not _allowed(f'git -C "{project}" -c x=y status', rules)
    assert not _allowed('git -C "/my work/other" status', rules)


def test_the_closing_session_gets_the_quoted_forms_of_a_path_with_a_space_too():
    rules = sprintrun.allowed_tools("/my work/proj")

    assert _allowed('git -C "/my work/proj" log --oneline', rules)
    assert _allowed("git -C '/my work/proj' diff", rules)
    assert not _allowed('git -C "/my work/proj" commit -m x', rules)


def test_a_path_that_needs_no_quoting_gets_no_quoted_rule():
    rules = _item_rules()

    assert not any('"' in rule or "'" in rule for rule in rules)


def test_every_symlink_form_of_a_path_with_a_space_gets_its_quoted_rules(tmp_path):
    real = tmp_path / "real dir"
    real.mkdir()
    link = tmp_path / "link dir"
    link.symlink_to(real)
    project = str(link / "proj")
    real_project = os.path.realpath(project)
    assert real_project != project

    rules = sprintrun.allowed_tools(project)

    for path in (project, real_project):
        assert _allowed(f'git -C "{path}" status', rules), path
        assert _allowed(f"git -C '{path}' status", rules), path


@pytest.mark.parametrize(
    "rules",
    [
        sprintrun.allowed_tools(
            "/my work/proj", "/my work/proj.worktrees/IC-1", None, "/my work/proj.worktrees/software-project-1"
        )
    ],
)
def test_no_quoted_git_rule_has_a_star_before_the_subcommand(rules):
    quoted = [rule for rule in _git_rules(rules) if '"' in rule or "'" in rule]

    assert quoted
    for rule in quoted:
        assert _QUOTED_GIT_RULE.fullmatch(rule), rule  # the only `*` is the trailing argument wildcard


def test_a_path_with_a_single_quote_gets_only_the_double_quoted_form():
    path = "/it's/proj"

    rules = sprintrun.allowed_tools(path)

    assert _allowed(f'git -C "{path}" status', rules)
    assert not _allowed(f"git -C '{path}' status", rules)
    assert not any(rule.count("'") > 1 for rule in rules)


def test_a_path_with_a_double_quote_gets_only_the_single_quoted_form():
    path = '/say "hi"/proj'

    rules = sprintrun.allowed_tools(path)

    assert _allowed(f"git -C '{path}' status", rules)
    assert not _allowed(f'git -C "{path}" status', rules)


@pytest.mark.parametrize("char", ["$", "`", "\\"])
def test_a_path_with_a_character_the_shell_expands_inside_double_quotes_gets_no_double_quoted_form(char):
    path = f"/odd {char}/proj"

    rules = sprintrun.allowed_tools(path)

    assert _allowed(f"git -C '{path}' status", rules)
    assert not _allowed(f'git -C "{path}" status', rules)
