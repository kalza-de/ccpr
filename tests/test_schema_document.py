"""Tests for the per-file document-loading pipeline.

Ties together invisible-character scanning, frontmatter extraction,
YAML parsing and the generic loader, and attaches file/line context to
every issue.
"""

from ccpr.schema.agent import Agent
from ccpr.schema.config import ProjectConfig
from ccpr.schema.document import (
    Issue,
    load_agent_document,
    load_markdown_document,
    load_markdown_text,
    load_step_document,
    load_work_item_document,
    load_yaml_document,
)


def write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_valid_markdown_document_loads(tmp_path):
    path = write(
        tmp_path,
        "review.md",
        "---\nname: code-reviewer\ndescription: Reviews diffs for quality.\n---\nBody prose.\n",
    )

    result = load_markdown_document(path, Agent)

    assert result.ok
    assert result.document.name == "code-reviewer"
    assert result.body.strip() == "Body prose."


def test_load_markdown_text_runs_the_same_pipeline_on_already_read_text():
    # A caller that must read the file itself (e.g. to enforce
    # O_NOFOLLOW) still gets the exact same validation as
    # load_markdown_document() -- it's the one that reads the file.
    raw = "---\nname: code-reviewer\ndescription: Reviews diffs for quality.\n---\nBody prose.\n"

    result = load_markdown_text(raw, Agent, file="review.md")

    assert result.ok
    assert result.document.name == "code-reviewer"
    assert result.body.strip() == "Body prose."


def test_load_markdown_text_reports_issues_with_the_given_file_label():
    raw = "no frontmatter here\n"

    result = load_markdown_text(raw, Agent, file="broken.md")

    assert not result.ok
    assert result.issues[0].file == "broken.md"


def test_missing_frontmatter_is_reported_as_an_issue_not_a_crash(tmp_path):
    path = write(tmp_path, "broken.md", "no frontmatter here at all\n")

    result = load_markdown_document(path, Agent)

    assert not result.ok
    assert len(result.issues) == 1
    assert str(path) in result.issues[0].file


def test_field_issue_gets_a_line_number_when_the_key_is_locatable(tmp_path):
    path = write(
        tmp_path,
        "agent.md",
        "---\nname: demo\ndescription: 5\n---\nbody\n",
    )

    result = load_markdown_document(path, Agent)

    assert not result.ok
    description_issue = next(i for i in result.issues if i.field == "description")
    assert description_issue.line == 3


def test_invisible_character_in_frontmatter_is_reported_before_yaml_parsing(tmp_path):
    path = write(
        tmp_path,
        "agent.md",
        "---\nname: demo\n￼description: x\n---\nbody\n",
    )

    result = load_markdown_document(path, Agent)

    assert not result.ok
    assert "U+FFFC" in result.issues[0].reason


def test_issue_format_includes_path_line_field_and_reason(tmp_path):
    path = write(tmp_path, "agent.md", "---\nname: demo\n---\nbody\n")

    result = load_markdown_document(path, Agent)

    assert not result.ok
    formatted = result.issues[0].format()
    assert formatted.startswith(str(path))
    assert "description" in formatted


def test_agent_name_must_equal_filename_stem(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: wrong-name\ndescription: x\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert not result.ok
    assert any("senior-developer" in i.reason for i in result.issues)


def test_agent_name_matching_stem_passes(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: senior-developer\ndescription: x\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert result.ok


def test_agent_auto_compact_window_below_minimum_is_refused(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: senior-developer\ndescription: x\nautoCompactWindow: 99999\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert not result.ok
    assert [issue.format() for issue in result.issues] == [
        f"{path}: autoCompactWindow: must be at least 100000, got 99999"
    ]


def test_agent_auto_compact_window_at_minimum_passes(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: senior-developer\ndescription: x\nautoCompactWindow: 100000\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert result.ok
    assert result.document.autoCompactWindow == 100000


def test_agent_name_and_window_issues_are_both_reported(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: wrong-name\ndescription: x\nautoCompactWindow: 5\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert [issue.field for issue in result.issues] == ["name", "autoCompactWindow"]


def test_agent_with_string_window_is_refused_with_file_and_field(tmp_path):
    path = write(
        tmp_path,
        "senior-developer.md",
        "---\nname: senior-developer\ndescription: x\nautoCompactWindow: 200k\n---\nbody\n",
    )

    result = load_agent_document(path)

    assert [(issue.file, issue.field) for issue in result.issues] == [(str(path), "autoCompactWindow")]


def test_step_body_must_not_be_empty(tmp_path):
    path = write(tmp_path, "implement.md", "---\nid: implement\nagent: senior-developer\n---\n\n\n")

    result = load_step_document(path)

    assert not result.ok
    assert any("body" in i.field.lower() for i in result.issues)


def test_step_with_prompt_body_passes(tmp_path):
    path = write(
        tmp_path,
        "implement.md",
        "---\nid: implement\nagent: senior-developer\n---\nImplement the feature.\n",
    )

    result = load_step_document(path)

    assert result.ok


def test_a_step_is_attended_unless_it_declares_unattended(tmp_path):
    plain = load_step_document(write(tmp_path, "one.md", "---\nid: one\nagent: orchestrator\n---\nDo it.\n"))
    declared = load_step_document(
        write(tmp_path, "two.md", "---\nid: two\nagent: orchestrator\nunattended: true\n---\nDo it.\n")
    )

    assert plain.ok and plain.document.unattended is False
    assert declared.ok and declared.document.unattended is True


def test_only_a_step_of_the_orchestrator_may_be_unattended(tmp_path):
    # An unattended run is one headless session, which is the orchestrator.
    path = write(tmp_path, "one.md", "---\nid: one\nagent: senior-developer\nunattended: true\n---\nDo it.\n")

    result = load_step_document(path)

    assert not result.ok
    assert any("unattended" in i.reason and "orchestrator" in i.reason for i in result.issues)


def test_unattended_must_be_a_boolean(tmp_path):
    path = write(tmp_path, "one.md", "---\nid: one\nagent: orchestrator\nunattended: sometimes\n---\nDo it.\n")

    assert not load_step_document(path).ok


def test_step_id_must_equal_filename_stem(tmp_path):
    path = write(tmp_path, "implement.md", "---\nid: other\nagent: senior-developer\n---\nImplement.\n")

    result = load_step_document(path)

    assert not result.ok
    assert any(i.field == "id" and "filename stem 'implement'" in i.reason for i in result.issues)


def test_work_item_id_must_equal_filename_stem(tmp_path):
    path = write(
        tmp_path,
        "wi-a1b2c3.md",
        "---\nid: wi-wrongid\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nbody\n",
    )

    result = load_work_item_document(path)

    assert not result.ok
    assert any("wi-a1b2c3" in i.reason for i in result.issues)


def test_work_item_id_matching_stem_passes(tmp_path):
    path = write(
        tmp_path,
        "wi-a1b2c3.md",
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nbody\n",
    )

    result = load_work_item_document(path)

    assert result.ok
    assert result.document.id == "wi-a1b2c3"


def test_load_work_item_document_refuses_a_symlinked_file(tmp_path):
    real = write(
        tmp_path,
        "real.md",
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nbody\n",
    )
    link = tmp_path / "wi-a1b2c3.md"
    link.symlink_to(real)

    result = load_work_item_document(link)

    assert not result.ok
    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_markdown_document_follows_a_symlink_by_default(tmp_path):
    # Every other document kind (recipes, agents, ...) keeps today's
    # behaviour -- only load_work_item_document()/load_yaml_document()
    # for the milestones file opt in to refusing a symlink.
    real = write(
        tmp_path,
        "real.md",
        "---\nname: code-reviewer\ndescription: Reviews diffs for quality.\n---\nBody prose.\n",
    )
    link = tmp_path / "code-reviewer.md"
    link.symlink_to(real)

    result = load_agent_document(link)

    assert result.ok


def test_load_yaml_document_refuses_a_symlinked_file_when_asked(tmp_path):
    real = write(tmp_path, "real.yml", "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n")
    link = tmp_path / "ccpr.config.yml"
    link.symlink_to(real)

    result = load_yaml_document(link, ProjectConfig, no_follow_symlink=True)

    assert not result.ok
    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_yaml_document_follows_a_symlink_by_default(tmp_path):
    real = write(tmp_path, "real.yml", "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n")
    link = tmp_path / "ccpr.config.yml"
    link.symlink_to(real)

    result = load_yaml_document(link, ProjectConfig)

    assert result.ok


def test_yaml_document_has_no_frontmatter_fences(tmp_path):
    path = write(
        tmp_path,
        "ccpr.config.yml",
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
    )

    result = load_yaml_document(path, ProjectConfig)

    assert result.ok
    assert result.document.version == 1


def test_yaml_document_invisible_character_check_covers_whole_file(tmp_path):
    path = write(
        tmp_path,
        "ccpr.config.yml",
        "version: 1\nwork_items:\n￼  provider: files\ncompanion_level: phase\n",
    )

    result = load_yaml_document(path, ProjectConfig)

    assert not result.ok
    assert "U+FFFC" in result.issues[0].reason


def test_issue_is_a_plain_dataclass_with_expected_fields():
    issue = Issue(file="a.md", field="name", reason="unknown field", line=3)

    assert issue.format() == "a.md:3: name: unknown field"


def test_load_work_item_document_rejects_a_fifo_without_hanging(tmp_path):
    import os
    import signal

    fifo_path = tmp_path / "wi-fifo.md"
    os.mkfifo(fifo_path)

    def _raise(signum, frame):
        raise AssertionError("open() blocked on a FIFO")

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.alarm(10)
    try:
        result = load_work_item_document(fifo_path)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)

    assert not result.ok
    assert any("not a regular file" in i.reason for i in result.issues)


def test_unattended_yes_is_rejected_it_must_be_a_real_boolean(tmp_path):
    path = write(tmp_path, "one.md", '---\nid: one\nagent: orchestrator\nunattended: "yes"\n---\nDo it.\n')

    assert not load_step_document(path).ok
