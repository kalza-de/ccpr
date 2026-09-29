"""Tests for the `python -m ccpr.schema --write` dev entry point."""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"


def run_schema_module(*args, cwd=None):
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(SCRIPTS_DIR)}
    return subprocess.run(
        [sys.executable, "-m", "ccpr.schema", *args],
        capture_output=True,
        text=True,
        cwd=cwd or REPO_ROOT,
        env=env,
    )


def test_without_write_flag_prints_help_and_exits_zero():
    result = run_schema_module()

    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_write_flag_generates_a_schema_file_per_kind(tmp_path):
    out_dir = tmp_path / "out"

    result = run_schema_module("--write", "--out-dir", str(out_dir))

    assert result.returncode == 0
    generated = sorted(p.name for p in out_dir.glob("*.schema.json"))
    assert generated == [
        "agent.schema.json",
        "config.schema.json",
        "inbox-entry.schema.json",
        "milestones.schema.json",
        "phase-manifest.schema.json",
        "recipe.schema.json",
        "regulatory-pack.schema.json",
        "run.schema.json",
        "sprints.schema.json",
        "step.schema.json",
        "work-item.schema.json",
    ]


def test_generated_file_is_valid_json_with_expected_shape(tmp_path):
    out_dir = tmp_path / "out"

    run_schema_module("--write", "--out-dir", str(out_dir))

    step_schema = json.loads((out_dir / "step.schema.json").read_text(encoding="utf-8"))
    assert step_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert step_schema["additionalProperties"] is False
