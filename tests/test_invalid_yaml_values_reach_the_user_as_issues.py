"""A YAML value that PyYAML cannot construct (an impossible date, nesting deeper
than the recursion limit) is reported like a syntax error: one `invalid YAML`
line and exit 1, never an `unexpected ...` crash line.
"""

import pytest

from _cli_engine_test_helpers import DEFAULT_CONFIG, make_project, use_copy_data
from ccpr import cli

INVALID_DATE = "2026-13-45"
DEEP = "[" * 1000 + "]" * 1000

BROKEN_VALUES = [
    pytest.param(INVALID_DATE, "invalid YAML: month must be in 1..12", id="invalid-date"),
    pytest.param(DEEP, "invalid YAML: maximum recursion depth exceeded", id="deep-nesting"),
]


def _first_stderr_line(err):
    return next(line for line in err.splitlines() if line.strip())


@pytest.mark.parametrize("value, expected", BROKEN_VALUES)
def test_status_over_a_config_with_an_unconstructable_value_is_an_invalid_yaml_error(
    tmp_path, monkeypatch, capsys, value, expected
):
    project_root = make_project(tmp_path, config=DEFAULT_CONFIG + f"extra: {value}\n")
    use_copy_data(monkeypatch, project_root)

    code = cli.main(["status", "--project", str(project_root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "unexpected" not in err
    assert expected in _first_stderr_line(err)


@pytest.mark.parametrize("value, expected", BROKEN_VALUES)
def test_milestone_list_over_a_milestones_file_with_an_unconstructable_value_is_an_invalid_yaml_error(
    tmp_path, monkeypatch, capsys, value, expected
):
    project_root = make_project(tmp_path)
    use_copy_data(monkeypatch, project_root)
    state = project_root / ".ccpr-state"
    state.mkdir()
    (state / "milestones.yml").write_text(f"milestones:\n  - name: m1\n    target: {value}\n", encoding="utf-8")

    code = cli.main(["milestone", "list", "--project", str(project_root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "unexpected" not in err
    assert "invalid YAML" in _first_stderr_line(err)
