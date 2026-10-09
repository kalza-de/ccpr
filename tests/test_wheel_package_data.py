"""The built wheel ships the runtime data and an installed copy reads it.

These tests build the wheel with `uv build` and install it into an empty
virtual environment, so they need `uv` and network access for the build
backend and PyYAML. Deselect them offline with `-m "not build"`.
"""

import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from ccpr.schema.check import DEFAULT_SCAN_DIRS

REPO_ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.build

_ENVIRONMENT_HINT = (
    "This is an environment problem, not a code defect: the build tests need `uv` on PATH and "
    "network access to fetch the build backend and PyYAML."
)

_LOAD_REGISTRY = """
import json
from ccpr.paths import data_root
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry

result = load_yaml_document(data_root() / "hooks" / "registry.yml", HookRegistry)
assert result.ok, [issue.format() for issue in result.issues]
print(json.dumps([[h.event, h.script, h.matcher] for h in result.document.hooks]))
"""

_EXPECTED_HOOKS = [
    ["PreToolUse", "team_guard.py", "Agent|Task"],
    ["SessionStart", "context/session_start.py", None],
    ["UserPromptSubmit", "context/prompt_status.py", None],
    ["SubagentStart", "context/subagent_start.py", None],
]


def _run_uv(*args, cwd):
    try:
        result = subprocess.run(["uv", *args], cwd=str(cwd), capture_output=True, text=True)
    except FileNotFoundError:
        pytest.fail(f"`uv` was not found on PATH. {_ENVIRONMENT_HINT}")
    if result.returncode != 0:
        pytest.fail(f"`uv {' '.join(args)}` failed. {_ENVIRONMENT_HINT}\nuv stderr:\n{result.stderr}")
    return result


@pytest.fixture(scope="session")
def wheel(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("wheel")
    _run_uv("build", "--wheel", "-o", str(out_dir), cwd=REPO_ROOT)
    return next(out_dir.glob("ccpr-*.whl"))


@pytest.fixture(scope="session")
def installed_venv(wheel, tmp_path_factory):
    venv_dir = tmp_path_factory.mktemp("venv") / "venv"
    _run_uv("venv", str(venv_dir), cwd=venv_dir.parent)
    _run_uv("pip", "install", "--python", str(venv_dir / "bin" / "python"), str(wheel), cwd=venv_dir.parent)
    return venv_dir


def test_wheel_contains_the_orchestrator_brief_and_the_hook_registry(wheel):
    names = zipfile.ZipFile(wheel).namelist()

    assert "ccpr/data/orchestrator/BRIEF.md" in names
    assert "ccpr/data/hooks/registry.yml" in names


def test_installed_wheel_loads_the_hook_registry_through_data_root(installed_venv, tmp_path):
    result = subprocess.run(
        [str(installed_venv / "bin" / "python"), "-I", "-c", _LOAD_REGISTRY],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == _EXPECTED_HOOKS


def test_installed_wheel_passes_ccpr_check(installed_venv, tmp_path):
    result = subprocess.run(
        [str(installed_venv / "bin" / "ccpr"), "check"], cwd=str(tmp_path), capture_output=True, text=True
    )

    shipped = sum(len(list((REPO_ROOT / "src" / "ccpr" / "data" / sub).rglob("*.md"))) for sub in DEFAULT_SCAN_DIRS)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{shipped} file(s) checked, 0 error(s)" in result.stdout
