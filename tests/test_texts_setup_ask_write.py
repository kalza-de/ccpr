"""The setup `ask` and `write` steps say what the provider and the credentials file do."""

import re
import socket
import subprocess

from ccpr import credentials
from ccpr.commands import config_cmd
from ccpr.paths import data_root
from ccpr.schema.config import SetupAnswers
from ccpr.schema.document import load_yaml_document

WRITE = data_root() / "phases" / "setup" / "write.md"


# -- setup ask / write: the optional login ----------------------------------------------


def test_the_write_example_login_lands_in_the_youtrack_credentials_of_the_parsed_answers(tmp_path):
    text = open(WRITE, encoding="utf-8").read()
    [example] = re.findall(r"```yaml\n(.*?)```", text, re.S)
    answers = tmp_path / "answers.yml"
    answers.write_text(example, encoding="utf-8")

    document = load_yaml_document(answers, SetupAnswers).document

    assert document.youtrack_credentials.login == "your-login"


def _git_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


_YOUTRACK_ANSWERS = (
    "work_items:\n  provider: youtrack\n  youtrack:\n    instance: tracker-1\n    project: DEMO\n"
    "companion_level: phase\n"
    "youtrack_credentials:\n  base_url: https://youtrack.invalid\n  token_env: YOUTRACK_TOKEN\n"
    "  login: jdoe\n"
)


def test_a_login_in_the_answers_goes_to_the_credentials_file_only_and_is_not_checked_against_the_tracker(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))

    def no_network(*args, **kwargs):
        raise AssertionError("config write must not contact the tracker")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    project = _git_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text(_YOUTRACK_ANSWERS, encoding="utf-8")

    code = config_cmd.run(["write", "--project", str(project), "--answers", str(answers)])

    assert code == 0, capsys.readouterr().err
    assert credentials.resolve_login("tracker-1") == "jdoe"
    assert "jdoe" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")


# -- setup ask / write: fewer questions, one confirmation ---------------------------------
