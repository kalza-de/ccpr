"""An existing but invalid `ccpr.config.yml` must stop every engine command: with
the config ignored, `ccpr gate` silently dropped the regulatory criteria and
could pass without them. `ccpr config` (the repair tooling) and `ccpr check`
must keep working on such a file.
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, ccpr_data_dir, make_project, run_ccpr

PACK = """\
---
id: test-pack
title: Test pack
criteria:
  - tags: [triage]
    criterion:
      type: manual
      check: the pack criterion is satisfied
---
# Test pack
"""

CONFIG_WITH_PACK = DEFAULT_CONFIG + "regulatory: [test-pack]\n"
INVALID_SUFFIX = "bogus_field: true\n"


def _project_at_the_triage_gate(tmp_path):
    project_root = make_project(tmp_path, config=CONFIG_WITH_PACK)
    (ccpr_data_dir(project_root) / "regulatory").mkdir()
    (ccpr_data_dir(project_root) / "regulatory" / "test-pack.md").write_text(PACK, encoding="utf-8")
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    return project_root


def _corrupt_config(project_root):
    config_path = project_root / "ccpr.config.yml"
    config_path.write_text(config_path.read_text(encoding="utf-8") + INVALID_SUFFIX, encoding="utf-8")
    return config_path


def test_with_a_valid_config_the_gate_includes_the_regulatory_criterion(tmp_path):
    project_root = _project_at_the_triage_gate(tmp_path)

    result = run_ccpr(project_root, "gate", "--json")

    assert result.returncode == 0
    ids = [criterion["id"] for criterion in json.loads(result.stdout)["criteria"]]
    assert ids == ["exit[0]", "regulatory:test-pack[0]", "unchanged"]


def test_gate_refuses_an_invalid_config_instead_of_dropping_its_regulatory_criteria(tmp_path):
    project_root = _project_at_the_triage_gate(tmp_path)
    config_path = _corrupt_config(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 1
    assert str(config_path) in result.stderr
    assert "bogus_field" in result.stderr
    assert result.stdout == ""


def test_every_engine_command_refuses_an_invalid_config(tmp_path):
    project_root = _project_at_the_triage_gate(tmp_path)
    _corrupt_config(project_root)

    for args in (["status"], ["next"], ["runs"], ["item", "list"], ["inbox"]):
        result = run_ccpr(project_root, *args)

        assert result.returncode == 1, args
        assert "bogus_field" in result.stderr, args


def test_a_missing_config_is_still_fine(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / "ccpr.config.yml").unlink()

    assert run_ccpr(project_root, "runs").returncode == 0


def test_ccpr_config_show_still_reports_the_issue_on_an_invalid_config(tmp_path):
    project_root = make_project(tmp_path)
    _corrupt_config(project_root)

    result = run_ccpr(project_root, "config", "show")

    assert result.returncode == 1
    assert "bogus_field" in result.stderr


def test_ccpr_check_still_reports_the_issue_on_an_invalid_config(tmp_path):
    project_root = make_project(tmp_path)
    config_path = _corrupt_config(project_root)

    result = run_ccpr(project_root, "check", str(config_path))

    assert result.returncode == 1
    assert "bogus_field" in result.stdout + result.stderr


def test_gate_refuses_a_config_path_that_is_a_dangling_symlink(tmp_path):
    project_root = _project_at_the_triage_gate(tmp_path)
    config_path = project_root / "ccpr.config.yml"
    config_path.unlink()
    config_path.symlink_to(tmp_path / "nowhere.yml")

    result = run_ccpr(project_root, "gate", "--json")

    assert result.returncode == 1
    assert "is not a regular file" in result.stderr
