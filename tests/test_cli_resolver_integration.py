"""Tests for `ccpr check` running the resolver's cross-file checks when
invoked with no explicit path arguments.

The real ccpr entry point derives its own root from the location of the
imported package (see `src/ccpr/cli.py`), so exercising it
against a *different* ccpr root than this repo's own means giving it
its own copy of the engine (`src/`) alongside a fixture
`recipes/`, `phases/` and `agents/` tree -- a real subprocess run of
`ccpr check` from that copied root, not a mock.
"""

import shutil
import subprocess
from pathlib import Path

from _cli_engine_test_helpers import _ignore_packaged_data, ccpr_argv, ccpr_env, init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_ccpr_root(tmp_path):
    """A tmp_path laid out as a standalone ccpr checkout: this repo's
    own src/ (the engine, without its shipped data), ready for
    fixture recipes/phases/agents to be added under `_data(root)`.
    """
    shutil.copytree(REPO_ROOT / "src", tmp_path / "src", ignore=_ignore_packaged_data)
    return tmp_path


def _data(root):
    return root / "src" / "ccpr" / "data"


def _run_ccpr_check(root, *args, cwd=None):
    return subprocess.run(
        ccpr_argv("check", *args),
        capture_output=True,
        text=True,
        cwd=cwd,
        env=ccpr_env(root / "src"),
    )


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_check_with_no_paths_reports_a_resolver_cross_file_error():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp) / "ccpr")
        project = init_repo(Path(tmp) / "project")

        # Individually valid files, but the phase manifest's team
        # references an agent that doesn't exist anywhere -- a
        # cross-file error only the resolver can catch.
        _write(
            _data(root) / "phases" / "p1" / "manifest.md",
            """---
id: p1
title: P1
tags: []
team:
  - ghost-agent
inputs: []
outputs: []
steps: []
exit: []
---
# P1
""",
        )

        result = _run_ccpr_check(root, cwd=project)

        assert result.returncode == 1
        assert "ghost-agent" in result.stdout
        assert str(_data(root) / "phases" / "p1" / "manifest.md") in result.stdout


def test_check_with_no_paths_and_no_cross_file_errors_exits_zero():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp) / "ccpr")
        project = init_repo(Path(tmp) / "project")

        _write(
            _data(root) / "agents" / "dev.md",
            """---
name: dev
description: Fixture dev agent.
---
Fixture dev agent.
""",
        )
        _write(
            _data(root) / "phases" / "p1" / "manifest.md",
            """---
id: p1
title: P1
tags: []
team:
  - dev
inputs: []
outputs: []
steps: []
exit: []
---
# P1
""",
        )
        _write(
            _data(root) / "recipes" / "pb.md",
            """---
id: pb
version: 1
title: PB
summary: Fixture recipe with no cross-file errors.
work_item:
  mode: none
phases:
  - use: p1
---
# PB
""",
        )

        result = _run_ccpr_check(root, cwd=project)

        assert result.returncode == 0
        assert "0 error(s)" in result.stdout


def test_check_with_explicit_path_does_not_run_the_resolver():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp))

        # A recipe referencing a phase that doesn't exist anywhere --
        # a resolver-level error -- but the file is individually valid
        # per-schema, so checking it explicitly must stay exit 0.
        recipe_path = _data(root) / "recipes" / "pb.md"
        _write(
            recipe_path,
            """---
id: pb
version: 1
title: PB
summary: Fixture recipe referencing a phase that doesn't exist.
work_item:
  mode: none
phases:
  - use: nonexistent-phase
---
# PB
""",
        )

        result = _run_ccpr_check(root, str(recipe_path))

        assert result.returncode == 0
        assert "1 file(s) checked, 0 error(s)" in result.stdout


def test_check_with_no_paths_does_not_double_report_a_per_file_schema_error():
    # The resolver re-loads ccpr's own recipes/phases/agents as part
    # of building its cross-source view -- a schema issue the per-file
    # loop already found and printed must not be printed/counted again
    # just because the resolver's own loading pass finds it too.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp) / "ccpr")
        project = init_repo(Path(tmp) / "project")

        _write(
            _data(root) / "recipes" / "broken.md",
            """---
id: broken
version: 1
title: Broken
work_item:
  mode: none
phases:
  - use: p1
---
# Broken

Missing the required `summary` field.
""",
        )

        result = _run_ccpr_check(root, cwd=project)

        assert result.returncode == 1
        assert "1 file(s) checked, 1 error(s)" in result.stdout
        assert result.stdout.count("summary") == 1


def test_check_finds_the_project_root_from_a_subdirectory_of_the_project():
    # The project root is found from the working directory (here a
    # subdirectory), not from where ccpr's code lives; `.ccpr-custom/` is
    # project-root-relative -- proven here by an error that only surfaces if
    # a recipe from the project root's `.ccpr-custom/` was actually loaded and
    # cross-checked.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        project_root = init_repo(Path(tmp) / "project")
        (project_root / "sub").mkdir()
        ccpr_dir = Path(tmp) / "ccpr"
        _make_ccpr_root(ccpr_dir)

        _write(
            _data(ccpr_dir) / "phases" / "p1" / "manifest.md",
            """---
id: p1
title: P1
tags: []
team: []
inputs: []
outputs: []
steps: []
exit: []
---
# P1
""",
        )

        local_recipe = project_root / ".ccpr-custom" / "recipes" / "local-pb.md"
        _write(
            local_recipe,
            """---
id: local-pb
version: 1
title: Local PB
summary: Fixture recipe added via the project's .ccpr-custom override.
work_item:
  mode: none
phases:
  - use: nonexistent-phase
---
# Local PB
""",
        )

        result = _run_ccpr_check(ccpr_dir, cwd=project_root / "sub")

        assert result.returncode == 1
        assert "nonexistent-phase" in result.stdout
        assert str(local_recipe) in result.stdout


def test_check_in_a_project_whose_config_has_no_commands_yet_exits_zero():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        project = init_repo(Path(tmp) / "project")
        root = _make_ccpr_root(Path(tmp) / "ccpr")
        _write(project / "ccpr.config.yml", "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n")
        # `commands` stays empty until the planning phase writes it, so a
        # phase that runs the `tests` command must not fail the check.
        _write(
            _data(root) / "phases" / "p1" / "manifest.md",
            """---
id: p1
title: P1
tags: []
team: []
inputs: []
outputs: []
steps: []
exit:
  - type: command
    run: tests
---
# P1
""",
        )

        result = _run_ccpr_check(root, cwd=project)

        assert result.returncode == 0, result.stdout
        assert "0 error(s)" in result.stdout
