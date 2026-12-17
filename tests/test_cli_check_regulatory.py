"""`ccpr check` (no paths) validates the packs in the project's
`.ccpr-custom/regulatory/`, whether or not `ccpr.config.yml` names them, and
does not count them in `N file(s) checked`. `ccpr check <path>` on one pack
file checks its schema only. Each test works in a throwaway git project that
is also the working directory.
"""

import pytest

from ccpr import cli, paths

from _cli_engine_test_helpers import init_repo


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    return root


def _pack_text(pack_id, *, by=None):
    criterion = "type: manual\n      check: audit trail\n"
    if by is not None:
        criterion = f"type: review\n      by: {by}\n      check: audit trail\n"
    return f"---\nid: {pack_id}\ntitle: Pack\ncriteria:\n  - tags: [security]\n    criterion:\n      {criterion}---\n# Pack\n"


def _write_pack(project, name, text):
    path = project / ".ccpr-custom" / "regulatory" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _checked_count(out):
    return int(out.splitlines()[-1].split(" file(s) checked")[0])


def test_check_passes_a_valid_project_pack_and_does_not_count_it(project, capsys):
    cli.main(["check"])
    baseline = _checked_count(capsys.readouterr().out)
    _write_pack(project, "nis2", _pack_text("nis2", by="security-master"))

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert _checked_count(out) == baseline


def test_check_reports_a_project_pack_with_a_shipped_id_naming_both_files(project, capsys):
    path = _write_pack(project, "gdpr", _pack_text("gdpr"))

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert str(path) in out
    assert str(paths.data_root() / "regulatory" / "gdpr.md") in out


def test_check_reports_schema_error_unknown_judge_and_id_mismatch_with_the_file_path(project, capsys):
    schema = _write_pack(project, "aaa-schema", "---\nid: aaa-schema\ntitle: Pack\n---\n# Pack\n")
    judge = _write_pack(project, "bbb-judge", _pack_text("bbb-judge", by="auditor-of-nis2"))
    mismatch = _write_pack(project, "ccc-id", _pack_text("other"))

    exit_code = cli.main(["check"])

    lines = capsys.readouterr().out.splitlines()
    assert exit_code == 1
    assert any(line.startswith(str(schema)) and "criteria" in line for line in lines)
    assert any(line.startswith(str(judge)) and "auditor-of-nis2" in line for line in lines)
    assert any(line.startswith(str(mismatch)) and "'other'" in line for line in lines)
    assert lines[-1].endswith("3 error(s)")


def test_check_reports_a_pack_file_not_named_in_the_config(project, capsys):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: step\n", encoding="utf-8"
    )
    path = _write_pack(project, "nis2", _pack_text("gobd"))

    exit_code = cli.main(["check"])

    assert exit_code == 1
    assert str(path) in capsys.readouterr().out


def test_check_refuses_a_project_agent_as_pack_judge(project, capsys):
    agent = project / ".ccpr-custom" / "agents" / "tax-reviewer.md"
    agent.parent.mkdir(parents=True)
    agent.write_text("---\nname: tax-reviewer\ndescription: Own agent.\n---\nPrompt.\n", encoding="utf-8")
    pack = _write_pack(project, "nis2", _pack_text("nis2", by="tax-reviewer"))

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert f"{pack}: criteria: review judge 'tax-reviewer' is not a shipped agent" in out


def test_check_of_one_pack_file_checks_the_schema_only(project, capsys):
    clash = _write_pack(project, "gdpr", _pack_text("gdpr", by="auditor-of-nis2"))

    exit_code = cli.main(["check", str(clash)])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert out.splitlines()[-1] == "1 file(s) checked, 0 error(s)"


CONFIG_HEAD = "version: 1\nwork_items:\n  provider: files\ncompanion_level: step\n"


def _write_config(root, regulatory_lines):
    path = root / "ccpr.config.yml"
    path.write_text(CONFIG_HEAD + regulatory_lines, encoding="utf-8")
    return path


def test_check_of_a_config_names_an_unknown_regulatory_pack(project, capsys):
    config = _write_config(project, "regulatory:\n  - nosuchpack\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    lines = capsys.readouterr().out.splitlines()
    assert exit_code == 1
    assert len([line for line in lines if "nosuchpack" in line]) == 1
    assert any(line.startswith(f"{config.name}: regulatory: ") and "nosuchpack" in line for line in lines)
    assert lines[-1] == "1 file(s) checked, 1 error(s)"


def test_check_of_a_config_by_absolute_path_from_a_subdirectory_names_the_unknown_pack(project, capsys, monkeypatch):
    config = _write_config(project, "regulatory:\n  - nosuchpack\n")
    sub = project / "sub"
    sub.mkdir()
    monkeypatch.chdir(sub)

    exit_code = cli.main(["check", str(config)])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert f"{config}: regulatory: " in out
    assert "nosuchpack" in out


def test_check_of_a_config_names_only_the_unresolvable_packs(project, capsys):
    _write_config(project, "regulatory:\n  - gdpr\n  - nosuchpack\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "nosuchpack" in out
    assert "gdpr" not in out
    assert out.splitlines()[-1] == "1 file(s) checked, 1 error(s)"


def test_check_of_a_config_names_an_invalid_project_pack_once(project, capsys):
    pack = _write_pack(project, "badpack", "---\nid: badpack\ntitle: Pack\n---\n# Pack\n")
    _write_config(project, "regulatory:\n  - badpack\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert out.count(str(pack)) == 1
    assert "ccpr.config.yml: regulatory: " in out
    assert out.splitlines()[-1] == "1 file(s) checked, 1 error(s)"


def test_check_of_a_config_names_a_clash_with_a_shipped_pack_with_both_files(project, capsys):
    clash = _write_pack(project, "gdpr", _pack_text("gdpr"))
    _write_config(project, "regulatory:\n  - gdpr\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert str(clash) in out
    assert str(paths.data_root() / "regulatory" / "gdpr.md") in out


def test_check_of_a_config_passes_a_shipped_and_a_project_pack(project, capsys):
    _write_pack(project, "mine", _pack_text("mine"))
    _write_config(project, "regulatory:\n  - gdpr\n  - mine\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert out.splitlines()[-1] == "1 file(s) checked, 0 error(s)"


def test_check_of_a_config_takes_the_project_packs_from_the_directory_the_config_lies_in(project, tmp_path, capsys):
    other = tmp_path / "other"
    other.mkdir()
    _write_pack(other, "mine", _pack_text("mine"))
    config = _write_config(other, "regulatory:\n  - mine\n")

    exit_code = cli.main(["check", str(config)])

    out = capsys.readouterr().out
    assert exit_code == 0, out

    _write_config(project, "regulatory:\n  - mine\n")
    exit_code = cli.main(["check", "ccpr.config.yml"])
    assert exit_code == 1
    assert "mine" in capsys.readouterr().out


def test_check_of_a_config_with_a_schema_error_reports_only_the_schema_errors(project, capsys):
    _write_config(project, "regulatory:\n  - nosuchpack\nbogus_field: true\n")

    exit_code = cli.main(["check", "ccpr.config.yml"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "bogus_field" in out
    assert "nosuchpack" not in out
    assert "regulatory: " not in out


def test_plain_check_does_not_look_at_the_regulatory_names_of_the_config(project, capsys):
    _write_config(project, "regulatory:\n  - nosuchpack\n")

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert "nosuchpack" not in out
