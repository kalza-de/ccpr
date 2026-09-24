"""Tests for `ccpr check` running the resolver's cross-file checks when
invoked with no explicit path arguments.

The real `bin/ccpr` entry point derives its own root from its file
location (see `bin/ccpr` and `scripts/ccpr/cli.py`), so exercising it
against a *different* ccpr root than this repo's own means giving it
its own copy of the engine (`bin/` + `scripts/`) alongside a fixture
`playbooks/`, `phases/` and `agents/` tree -- a real subprocess run of
`ccpr check` from that copied root, not a mock.
"""

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_ccpr_root(tmp_path):
    """A tmp_path laid out as a standalone ccpr checkout: this repo's
    own bin/ + scripts/ (the engine), ready for fixture playbooks/
    phases/agents to be added alongside.
    """
    shutil.copytree(REPO_ROOT / "bin", tmp_path / "bin")
    shutil.copytree(REPO_ROOT / "scripts", tmp_path / "scripts")
    return tmp_path


def _run_ccpr_check(root, *args):
    return subprocess.run(
        [sys.executable, str(root / "bin" / "ccpr"), "check", *args],
        capture_output=True,
        text=True,
    )


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_check_with_no_paths_reports_a_resolver_cross_file_error():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp))

        # Individually valid files, but the phase manifest's team
        # references an agent that doesn't exist anywhere -- a
        # cross-file error only the resolver can catch.
        _write(
            root / "phases" / "p1" / "manifest.md",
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

        result = _run_ccpr_check(root)

        assert result.returncode == 1
        assert "ghost-agent" in result.stdout
        assert str(root / "phases" / "p1" / "manifest.md") in result.stdout


def test_check_with_no_paths_and_no_cross_file_errors_exits_zero():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp))

        _write(
            root / "agents" / "dev.md",
            """---
name: dev
description: Fixture dev agent.
---
Fixture dev agent.
""",
        )
        _write(
            root / "phases" / "p1" / "manifest.md",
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
            root / "playbooks" / "pb.md",
            """---
id: pb
version: 1
title: PB
summary: Fixture playbook with no cross-file errors.
work_item:
  mode: none
phases:
  - use: p1
---
# PB
""",
        )

        result = _run_ccpr_check(root)

        assert result.returncode == 0
        assert "0 error(s)" in result.stdout


def test_check_with_explicit_path_does_not_run_the_resolver():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp))

        # A playbook referencing a phase that doesn't exist anywhere --
        # a resolver-level error -- but the file is individually valid
        # per-schema, so checking it explicitly must stay exit 0.
        playbook_path = root / "playbooks" / "pb.md"
        _write(
            playbook_path,
            """---
id: pb
version: 1
title: PB
summary: Fixture playbook referencing a phase that doesn't exist.
work_item:
  mode: none
phases:
  - use: nonexistent-phase
---
# PB
""",
        )

        result = _run_ccpr_check(root, str(playbook_path))

        assert result.returncode == 0
        assert "1 file(s) checked, 0 error(s)" in result.stdout


def test_check_with_no_paths_does_not_double_report_a_per_file_schema_error():
    # The resolver re-loads ccpr's own playbooks/phases/agents as part
    # of building its cross-source view -- a schema issue the per-file
    # loop already found and printed must not be printed/counted again
    # just because the resolver's own loading pass finds it too.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = _make_ccpr_root(Path(tmp))

        _write(
            root / "playbooks" / "broken.md",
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

        result = _run_ccpr_check(root)

        assert result.returncode == 1
        assert "1 file(s) checked, 1 error(s)" in result.stdout
        assert result.stdout.count("summary") == 1


def test_check_detects_project_root_from_a_dot_ccpr_submodule_layout():
    # The normal deployment shape: ccpr checked out at <project>/.ccpr/,
    # with .ccpr-local/ living next to it at the project root, not
    # inside .ccpr/ itself. Project-root detection and the resulting
    # .ccpr-local lookup are both project-root-relative -- proven here
    # by an error that only surfaces if a playbook from that
    # project-root-relative .ccpr-local/ was actually loaded and
    # cross-checked.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        project_root = Path(tmp)
        ccpr_dir = project_root / ".ccpr"
        _make_ccpr_root(ccpr_dir)

        _write(
            ccpr_dir / "phases" / "p1" / "manifest.md",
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

        local_playbook = project_root / ".ccpr-local" / "playbooks" / "local-pb.md"
        _write(
            local_playbook,
            """---
id: local-pb
version: 1
title: Local PB
summary: Fixture playbook added via the project's .ccpr-local override.
work_item:
  mode: none
phases:
  - use: nonexistent-phase
---
# Local PB
""",
        )

        result = _run_ccpr_check(ccpr_dir)

        assert result.returncode == 1
        assert "nonexistent-phase" in result.stdout
        assert str(local_playbook) in result.stdout
