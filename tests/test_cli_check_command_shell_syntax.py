"""`ccpr check ccpr.config.yml` warns about shell syntax in `commands.<name>` entries.

Entries run without a shell, so `cd`, `&&`, a pipe, `;`, a redirect or a `VAR=value` prefix does not work. The
warning goes to stderr like the resolver warnings: not counted, exit code unchanged. Only the named form looks at
the config; the plain `ccpr check` does not.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

CONFIG_HEAD = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
WORK_ITEM = "---\nid: wi-b2c3d4\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nBody.\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    return root


def _write_config(project, commands_yaml, head=CONFIG_HEAD):
    path = project / "ccpr.config.yml"
    path.write_text(head + commands_yaml, encoding="utf-8")
    return path


def _stderr_lines(capsys):
    captured = capsys.readouterr()
    return captured.out, captured.err.splitlines()


def test_check_config_warns_on_stderr_for_cd_and_and_and_exits_0(project, capsys):
    path = _write_config(project, 'commands:\n  setup: "cd sub && tool install"\n')

    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert out == "1 file(s) checked, 0 error(s)\n"
    assert len(err) == 1
    assert err[0].startswith("ccpr check: warning: ")
    assert "commands.setup" in err[0]
    assert "without a shell" in err[0]
    assert "a leading cd" in err[0]
    assert "sh -c '...'" in err[0]
    assert "Makefile target or a script" in err[0]


@pytest.mark.parametrize(
    ("entry", "construct"),
    [
        ("tool a | tool b", "a shell operator"),
        ("tool a; tool b", "a shell operator"),
        ("tool > out.txt", "a redirect"),
        ("DEBUG=1 tool", "a VAR=value prefix"),
    ],
)
def test_check_config_warns_for_pipe_semicolon_redirect_and_var_prefix(project, capsys, entry, construct):
    path = _write_config(project, f"commands:\n  lint: '{entry}'\n")

    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert out == "1 file(s) checked, 0 error(s)\n"
    assert len(err) == 1
    assert "commands.lint" in err[0]
    assert construct in err[0]


def test_check_config_warns_once_per_entry_with_shell_syntax(project, capsys):
    path = _write_config(project, "commands:\n  setup: cd a && b\n  tests: pytest -q\n  lint: x | y\n")

    exit_code = cli.main(["check", str(path)])

    _, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert len(err) == 2
    assert "commands.setup" in err[0]
    assert "commands.lint" in err[1]


@pytest.mark.parametrize("entry", ["pytest -q", "sh -c 'a && b'", "echo 'a;b' c", "pip install foo>=1.0"])
def test_check_config_gives_no_warning_for_wrapped_and_plain_commands(project, capsys, entry):
    path = _write_config(project, f'commands:\n  setup: "{entry}"\n')

    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert out == "1 file(s) checked, 0 error(s)\n"
    assert err == []


def test_the_way_out_in_the_warning_gives_a_check_without_warning(project, capsys):
    path = _write_config(project, 'commands:\n  setup: "cd sub && tool install"\n')
    assert cli.main(["check", str(path)]) == 0
    assert "sh -c" in capsys.readouterr().err

    _write_config(project, "commands:\n  setup: \"sh -c 'cd sub && tool install'\"\n")
    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert err == []


def test_check_config_without_commands_prints_no_warning_and_no_traceback(project, capsys):
    path = _write_config(project, "")

    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert out == "1 file(s) checked, 0 error(s)\n"
    assert err == []


def test_check_config_with_schema_error_prints_error_and_no_shell_warning(project, capsys):
    path = _write_config(project, 'commands:\n  setup: "cd sub && tool install"\n', head=CONFIG_HEAD + "bogus: 1\n")

    exit_code = cli.main(["check", str(path)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 1
    assert "bogus" in out
    assert "1 error(s)" in out
    assert err == []


def test_check_work_item_named_alone_gives_no_traceback_and_no_warning(project, capsys):
    items = project / ".ccpr-state" / "workitems"
    items.mkdir(parents=True)
    item = items / "wi-b2c3d4.md"
    item.write_text(WORK_ITEM, encoding="utf-8")

    exit_code = cli.main(["check", str(item)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 0
    assert out == "1 file(s) checked, 0 error(s)\n"
    assert err == []


def test_check_without_path_does_not_read_config_commands(project, capsys):
    _write_config(project, 'commands:\n  setup: "cd sub && tool install"\n')

    cli.main(["check"])

    _, err = _stderr_lines(capsys)
    assert not any("commands.setup" in line for line in err)


def test_check_warning_does_not_change_exit_code_or_count_with_a_real_error(project, capsys):
    config = _write_config(project, 'commands:\n  setup: "cd sub && tool install"\n')
    items = project / ".ccpr-state" / "workitems"
    items.mkdir(parents=True)
    bad = items / "wi-b2c3d4.md"
    bad.write_text(WORK_ITEM.replace("state: open", "state: nonsense"), encoding="utf-8")

    exit_code = cli.main(["check", str(config), str(bad)])

    out, err = _stderr_lines(capsys)
    assert exit_code == 1
    assert out.splitlines()[-1] == "2 file(s) checked, 1 error(s)"
    assert len(err) == 1
    assert "commands.setup" in err[0]


def test_check_help_names_the_shell_syntax_warning(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", "--help"])

    assert stop.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "ccpr.config.yml named as a path also gets a warning" in help_text
    assert "shell syntax in a `commands` entry" in help_text
