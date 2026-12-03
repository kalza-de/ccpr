"""`ccpr check` (no paths) loads the project's own agents from `.ccpr-custom/agents/`:
a recipe may name them in a team and as a step agent; a refused file or a judge
role is reported with file and field. Own agent files are not counted in
`N file(s) checked`. Each test works in a throwaway git project that is also the
working directory.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    return root


def _write_agent(project, name, extra=""):
    path = project / ".ccpr-custom" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\ndescription: Own agent.\n{extra}---\nOwn prompt.\n", encoding="utf-8")
    return path


def _write_recipe(project, agent, *, gate_by=None):
    phase_dir = project / ".ccpr-custom" / "phases" / "own"
    phase_dir.mkdir(parents=True, exist_ok=True)
    gate_line = f"gate_by: {gate_by}\n" if gate_by else ""
    (phase_dir / "manifest.md").write_text(
        f"---\nid: own\ntitle: Own\ntags:\n  - build\nteam:\n  - {agent}\n{gate_line}inputs: []\noutputs: []\n"
        'steps:\n  - work\nexit:\n  - type: manual\n    check: "done"\n---\n# Own\n',
        encoding="utf-8",
    )
    (phase_dir / "work.md").write_text(f"---\nid: work\nagent: {agent}\n---\nDo the work.\n", encoding="utf-8")
    recipes = project / ".ccpr-custom" / "recipes"
    recipes.mkdir(parents=True, exist_ok=True)
    (recipes / "own-recipe.md").write_text(
        "---\nid: own-recipe\nversion: 1\ntitle: Own\nsummary: Own recipe.\nwork_item:\n  mode: none\n"
        "phases:\n  - use: own\n---\n# Own recipe\n",
        encoding="utf-8",
    )


def _checked_count(out):
    return int(out.splitlines()[-1].split(" file(s) checked")[0])


def test_check_passes_a_recipe_naming_a_project_agent_and_does_not_count_the_agent_file(project, capsys):
    cli.main(["check"])
    baseline = _checked_count(capsys.readouterr().out)
    _write_agent(project, "mobile-dev", extra="tools: Read, Write\n")
    _write_recipe(project, "mobile-dev")

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert _checked_count(out) == baseline


def test_check_refuses_a_recipe_naming_a_project_agent_whose_file_is_missing(project, capsys):
    _write_recipe(project, "mobile-dev")

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "unknown agent 'mobile-dev'" in out


def test_check_prints_each_refused_project_agent_with_file_and_field(project, capsys):
    clash = _write_agent(project, "general-purpose")
    mode = _write_agent(project, "mobile-dev", extra="permissionMode: plan\n")

    exit_code = cli.main(["check"])

    lines = capsys.readouterr().out.splitlines()
    assert exit_code == 1
    assert any(line.startswith(f"{clash}: name:") and "built-in" in line for line in lines)
    assert any(line.startswith(f"{mode}: permissionMode:") for line in lines)
    assert lines[-1].endswith("2 error(s)")


def test_check_refuses_a_project_agent_as_gate_by(project, capsys):
    _write_agent(project, "mobile-dev")
    _write_agent(project, "tax-reviewer")
    _write_recipe(project, "mobile-dev", gate_by="tax-reviewer")

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "gate_by: project agent 'tax-reviewer' cannot judge" in out


def test_check_of_one_project_agent_file_checks_the_schema_only(project, capsys):
    path = _write_agent(project, "general-purpose")

    exit_code = cli.main(["check", str(path)])

    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert out.splitlines()[-1] == "1 file(s) checked, 0 error(s)"


def test_check_of_one_agent_file_refuses_a_small_auto_compact_window(project, capsys):
    path = _write_agent(project, "mobile-dev", extra="autoCompactWindow: 99999\n")

    exit_code = cli.main(["check", str(path)])

    out = capsys.readouterr().out
    assert exit_code == 1
    [line] = [line for line in out.splitlines() if "autoCompactWindow" in line]
    assert line.startswith(f"{path}: autoCompactWindow:")
    assert line.endswith("must be at least 100000, got 99999")
