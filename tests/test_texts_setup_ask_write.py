"""The setup `ask` and `write` steps say what the provider and the credentials file do."""


import re
import socket
import subprocess

from ccpr import credentials
from ccpr.commands import config_cmd
from ccpr.paths import data_root
from ccpr.schema.config import SetupAnswers
from ccpr.schema.credentials import MAX_LOGIN_LENGTH
from ccpr.schema.document import load_yaml_document

ASK = data_root() / "phases" / "setup" / "ask.md"
WRITE = data_root() / "phases" / "setup" / "write.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = open(path, encoding="utf-8").read()
    assert text.count(start) == 1, f"{path}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def test_ask_says_what_the_provider_needs_to_construct_and_that_a_missing_value_fails_on_use():
    paragraph = _slice(ASK, "Since IC-58", end="`state_map` may")

    assert "needs a `type_map`, `state_map` and `priority_map` (ccpr value -> tracker value) to construct" in paragraph
    assert (
        "`YouTrackWorkItemProvider` refuses a missing map, an empty tracker value or empty list, "
        "and a tracker value under two ccpr values" in paragraph
    )
    assert "The maps need not be complete" in paragraph
    assert "a ccpr value without an entry fails only when it is written" in paragraph
    assert "a tracker value that no ccpr value maps to fails only when an item carrying it is read" in paragraph
    assert "complete" not in paragraph.replace("need not be complete", "")
    assert "before the provider will construct" not in paragraph


def test_ask_maps_paragraph_still_lets_ready_and_resolved_be_missing():
    paragraph = _slice(ASK, "Since IC-58")

    assert "`state_map` may leave `ready` out" in paragraph
    assert "`resolved` may be left out only until the sprint runner is used" in paragraph


# -- setup ask / write: the optional login ----------------------------------------------


def test_ask_asks_youtrack_for_an_optional_login_that_stays_in_the_credentials_file():
    paragraph = _slice(ASK, "For `youtrack`, also ask for the human's own tracker login")

    assert "optional" in paragraph
    assert "Work items are assigned to it when a run starts with `--work-item` (`ccpr runs start`)" in paragraph
    assert "and on `ccpr item set --state in-progress`" in paragraph
    assert "without a login nothing is assigned and those commands print a hint" in paragraph
    assert "Record it as `login` under the answers file's `youtrack_credentials`" in paragraph
    assert "goes only to the user-local credentials file, never to `ccpr.config.yml`" in paragraph
    assert f"at most {MAX_LOGIN_LENGTH} characters" in paragraph
    assert "non-empty without leading or trailing whitespace" in paragraph
    assert "it is not checked against the tracker" in paragraph
    assert "keeps the login already filed for that instance" in paragraph


def test_write_example_carries_an_optional_login_under_the_credentials_answer():
    text = open(WRITE, encoding="utf-8").read()
    [example] = re.findall(r"```yaml\n(.*?)```", text, re.S)

    assert "    login: your-login             # optional: your tracker login" in example
    assert example.index("youtrack_credentials:") < example.index("login: your-login")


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
    "work_items:\n  provider: youtrack\n  youtrack:\n    instance: tracker-1\n    project: CCP\n"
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


