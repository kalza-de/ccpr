"""The built wheel ships the runtime data and an installed copy reads it.

The wheel is built from the checkout and from the sdist, whose content is an explicit allowlist.
These tests build with `uv build` and install the wheel into an empty
virtual environment, so they need `uv` and network access for the build
backend and PyYAML. Deselect them offline with `-m "not build"`.
"""

import json
import subprocess
import tarfile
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
def sdist(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("sdist")
    _run_uv("build", "--sdist", "-o", str(out_dir), cwd=REPO_ROOT)
    return next(out_dir.glob("ccpr-*.tar.gz"))


@pytest.fixture(scope="session", params=["source", "sdist"])
def wheel(request, tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("wheel")
    if request.param == "source":
        # The route git installs take: the backend builds the wheel straight from the checkout.
        _run_uv("build", "--wheel", "-o", str(out_dir), cwd=REPO_ROOT)
    else:
        sdist = request.getfixturevalue("sdist")
        result = _run_uv("build", "--wheel", str(sdist), "-o", str(out_dir), cwd=REPO_ROOT)
        assert "source distribution" in result.stderr, result.stderr
    return next(out_dir.glob("ccpr-*.whl"))


@pytest.fixture(scope="session")
def installed_venv(wheel, tmp_path_factory):
    venv_dir = tmp_path_factory.mktemp("venv") / "venv"
    _run_uv("venv", str(venv_dir), cwd=venv_dir.parent)
    _run_uv("pip", "install", "--python", str(venv_dir / "bin" / "python"), str(wheel), cwd=venv_dir.parent)
    return venv_dir


def _archive_entries(sdist, below=""):
    with tarfile.open(sdist) as archive:
        root = archive.getnames()[0].split("/")[0]
        prefix = f"{root}/{below}".rstrip("/") + "/"
        return {
            name[len(prefix) :].split("/")[0]
            for name in archive.getnames()
            if name.startswith(prefix) and name != prefix.rstrip("/")
        }


def test_sdist_contains_only_the_allowlisted_top_level_entries(sdist):
    assert _archive_entries(sdist) == {
        ".gitignore",
        "PKG-INFO",
        "pyproject.toml",
        "README.md",
        "CONTRIBUTING.md",
        "src",
        "docs",
    }
    assert _archive_entries(sdist, "docs") == {"adr", "handbook", "concept.md"}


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
