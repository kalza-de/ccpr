"""`ccpr config write` says when it prints the credentials binding."""


import json
import subprocess

from ccpr import credentials
from ccpr.commands import config_cmd

CONFIG_CMD = config_cmd.__file__


def _git_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


_YOUTRACK_ANSWERS = (
    "work_items:\n  provider: youtrack\n  youtrack:\n    instance: tracker-1\n    project: CCP\n"
    "companion_level: phase\n"
    "youtrack_credentials:\n  base_url: https://youtrack.invalid\n  token_env: YOUTRACK_TOKEN\n"
    "  login: jdoe\n"
)


def _config_text():
    doc = config_cmd.__doc__
    start = doc.index("An answers file's `youtrack_credentials`")
    return " ".join(doc[start : doc.index("Exit codes as in")].split())


def _comment_before_the_binding_print():
    source = open(CONFIG_CMD, encoding="utf-8").read()
    stop = source.index("login_part =")
    start = source.rindex("if credentials_path is not None:\n", 0, stop)
    return " ".join(line.strip().lstrip("# ") for line in source[start:stop].splitlines())


def test_the_docstring_says_when_the_binding_is_stated_in_a_real_write_and_in_a_dry_run():
    text = _config_text()

    assert (
        "In a real write the binding is stated right after the config and the credentials file "
        "are written" in text
    )
    assert "with `--dry-run` it is stated without writing either, so it can be read before confirming" in text
    assert "before touching the token" not in text


def test_the_comment_says_when_the_binding_is_printed_in_a_real_write_and_in_a_dry_run():
    comment = _comment_before_the_binding_print()

    assert "Printed right after the config and the credentials file are written" in comment
    assert "with `--dry-run` it is printed without writing either" in comment
    assert "before it is written" not in comment


def test_a_real_write_prints_the_binding_after_the_config_and_the_credentials_are_written(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    events = []
    real_upsert = credentials.upsert_credential
    real_print = print

    def spy_upsert(*args, **kwargs):
        events.append(("credentials", (tmp_path / "project" / "ccpr.config.yml").is_file()))
        return real_upsert(*args, **kwargs)

    def spy_print(*args, **kwargs):
        if args and str(args[0]).startswith("binding "):
            events.append(("binding", credentials.credentials_path().is_file()))
        real_print(*args, **kwargs)

    monkeypatch.setattr(credentials, "upsert_credential", spy_upsert)
    monkeypatch.setattr("builtins.print", spy_print)
    project = _git_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text(_YOUTRACK_ANSWERS, encoding="utf-8")

    code = config_cmd.run(["write", "--project", str(project), "--answers", str(answers)])

    out = capsys.readouterr().out
    assert code == 0
    assert events == [("credentials", True), ("binding", True)]
    assert "binding $YOUTRACK_TOKEN to https://youtrack.invalid (instance 'tracker-1') in" in out
    assert credentials.has_credential("tracker-1") == (True, "$YOUTRACK_TOKEN")


def test_a_dry_run_prints_the_binding_and_writes_neither_the_config_nor_changes_the_credentials(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    project = _git_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text(_YOUTRACK_ANSWERS, encoding="utf-8")
    first = config_cmd.run(["write", "--project", str(project), "--answers", str(answers)])
    capsys.readouterr()
    assert first == 0
    config_before = (project / "ccpr.config.yml").read_bytes()
    credentials_before = credentials.credentials_path().read_bytes()
    answers.write_text(
        _YOUTRACK_ANSWERS.replace("https://youtrack.invalid", "https://other.invalid").replace("jdoe", "other"),
        encoding="utf-8",
    )

    code = config_cmd.run(["write", "--project", str(project), "--answers", str(answers), "--dry-run"])

    out = capsys.readouterr().out
    assert code == 0
    assert "binding $YOUTRACK_TOKEN to https://other.invalid (instance 'tracker-1') in" in out
    assert (project / "ccpr.config.yml").read_bytes() == config_before
    assert credentials.credentials_path().read_bytes() == credentials_before




def test_json_output_carries_the_binding_as_credentials_fields_in_a_dry_run_and_a_real_write(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    project = _git_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text(_YOUTRACK_ANSWERS, encoding="utf-8")
    base = ["write", "--project", str(project), "--answers", str(answers), "--json"]

    assert config_cmd.run([*base, "--dry-run"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert config_cmd.run(base) == 0
    real = json.loads(capsys.readouterr().out)

    for payload in (dry, real):
        assert payload["credentials_source"] == "$YOUTRACK_TOKEN"
        assert payload["credentials_base_url"] == "https://youtrack.invalid"
        assert payload["credentials_instance"] == "tracker-1"
    assert (dry["written"], dry["credentials_written"]) == (False, False)
    assert (real["written"], real["credentials_written"]) == (True, True)
