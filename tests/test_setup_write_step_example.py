"""The complete answers-file example in the `write` step of `project-setup`
is fed to the real `ccpr config write --dry-run`, so the doc cannot drift from
the `SetupAnswers` schema.
"""

from ccpr.paths import data_root
import dataclasses
import re
import subprocess
from pathlib import Path

from ccpr.commands import config_cmd
from ccpr.schema.config import SetupAnswers, YouTrackConfig
from ccpr.schema.document import load_yaml_document

REPO_ROOT = Path(__file__).resolve().parent.parent
WRITE_STEP = data_root() / "phases" / "setup" / "write.md"


def _example_answers():
    fences = re.findall(r"```yaml\n(.*?)```", WRITE_STEP.read_text(encoding="utf-8"), re.S)
    assert len(fences) == 1, "write.md must carry exactly one yaml example"
    return fences[0]


def _project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


def test_the_write_step_example_is_accepted_by_config_write_dry_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    answers = tmp_path / "answers.yml"
    answers.write_text(_example_answers(), encoding="utf-8")

    code = config_cmd.run(["write", "--project", str(_project(tmp_path)), "--answers", str(answers), "--dry-run"], REPO_ROOT)

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert not (tmp_path / "project" / "ccpr.config.yml").exists()


def test_the_write_step_example_names_every_answer_key(tmp_path):
    answers = tmp_path / "answers.yml"
    answers.write_text(_example_answers(), encoding="utf-8")

    document = load_yaml_document(answers, SetupAnswers).document

    for field in dataclasses.fields(SetupAnswers):
        assert getattr(document, field.name) is not None, field.name
    # `instance` is the alternative to `base_url` (exactly one), described in the step's prose.
    for field in dataclasses.fields(YouTrackConfig):
        if field.name != "instance":
            assert getattr(document.work_items.youtrack, field.name) is not None, field.name


def test_the_write_step_describes_the_instance_form_of_the_answers():
    text = " ".join(WRITE_STEP.read_text(encoding="utf-8").split())

    assert "instance: <name>" in text
    assert "youtrack_credentials" in text
    assert "base_url" in text.split("instance: <name>", 1)[1]


def test_the_write_step_says_the_example_values_are_examples_not_defaults():
    text = " ".join(WRITE_STEP.read_text(encoding="utf-8").split())

    assert "# example values only, not defaults" in text
