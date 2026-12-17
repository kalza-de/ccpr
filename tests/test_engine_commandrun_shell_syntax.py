"""`shell_syntax_in_command` names the first shell construct of a `commands.<name>` entry, which runs without a shell."""

import pytest

from ccpr.engine.commandrun import shell_syntax_in_command

OPERATOR = "a shell operator"
REDIRECT = "a redirect"
LEADING_CD = "a leading cd"
VAR_ASSIGNMENT = "a VAR=value prefix"


@pytest.mark.parametrize(
    "command",
    [
        "a && b",
        "a&&b",
        "a; b",
        "a;b",
        "a | b",
        "a|b",
        "a || b",
        "a & ",
        "a &",
        "echo 'a;b' ; c",
        'echo "a|b" | c',
        "echo 'a\\' ; c",
    ],
)
def test_shell_operator_is_found(command):
    assert shell_syntax_in_command(command) == OPERATOR


@pytest.mark.parametrize("command", ["a > file", "a >file", "a >> file", "a < file", "a 2>&1", "a 2> err"])
def test_redirect_is_found(command):
    assert shell_syntax_in_command(command) == REDIRECT


@pytest.mark.parametrize("command", ["cd sub", "cd", "cd sub && tool install"])
def test_leading_cd_is_found(command):
    assert shell_syntax_in_command(command) == LEADING_CD


@pytest.mark.parametrize("command", ["VAR=value cmd", "A_1=x", "_x=1 cmd arg"])
def test_var_assignment_prefix_is_found(command):
    assert shell_syntax_in_command(command) == VAR_ASSIGNMENT


@pytest.mark.parametrize(
    "command",
    [
        "make test",
        "pytest -q",
        "sh -c 'a && b'",
        'bash -lc "a | b"',
        'pytest -k "a and not b|c"',
        "pytest -k 'x;y'",
        "grep 'a|b' f",
        "grep a\\|b f",
        "curl http://h/p?a=1&b=2",
        "pip install foo>=1.0",
        "find . -exec rm {} \\;",
        "env A=1 cmd",
        "python -c 'print(1>0)'",
        'echo "a\\"b;c" d',
        "echo 'a\\'b",
        "a $(x)",
        "a `x`",
        "ls *.py",
        "ls ~",
        "cd_tool run",
    ],
)
def test_no_shell_syntax_in_plain_wrapped_and_quoted_commands(command):
    assert shell_syntax_in_command(command) is None


@pytest.mark.parametrize("command", ["a 'unbalanced", 'a "unbalanced && b', "a \\", "a && 'b", 'a ; "b'])
def test_unbalanced_quote_gives_no_shell_syntax_finding(command):
    assert shell_syntax_in_command(command) is None


@pytest.mark.parametrize("command", ["", "   "])
def test_empty_entry_gives_no_finding(command):
    assert shell_syntax_in_command(command) is None
