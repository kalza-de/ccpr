"""The built wheel and sdist ship the runtime data and an installed copy reads it.

The wheel is built from the checkout and from the sdist, whose content
is an explicit allowlist.
These tests build with `uv build` and install the wheel into an empty
virtual environment, so they need `uv` and network access for the build
backend and PyYAML. Deselect them offline with `-m "not build"`.
"""

import json
import os
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from ccpr.schema.check import DEFAULT_SCAN_DIRS

from _cli_engine_test_helpers import init_repo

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
print(json.dumps([[h.event, h.name, h.matcher] for h in result.document.hooks]))
"""

_EXPECTED_HOOKS = [
    ["PreToolUse", "team-guard", "Agent|Task"],
    ["SessionStart", "session-start", None],
    ["UserPromptSubmit", "prompt-status", None],
    ["SubagentStart", "subagent-start", None],
]


# Longest measured uv call of these fixtures: 0.6 s with a warm cache, 4.7 s with a cold cache while
# the full suite ran in parallel. 300 s is over 60 times that, so it is no new flake, yet a hang ends.
_UV_TIMEOUT_SECONDS = 300


def _run_uv(*args, cwd, cache_dir, timeout=_UV_TIMEOUT_SECONDS):
    command = f"uv {' '.join(args)}"
    env = {**os.environ, "UV_CACHE_DIR": str(cache_dir)}
    try:
        result = subprocess.run(["uv", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        pytest.fail(f"`uv` was not found on PATH. {_ENVIRONMENT_HINT}")
    except subprocess.TimeoutExpired:
        pytest.fail(f"`{command}` timed out after {timeout} seconds. {_ENVIRONMENT_HINT}")
    if result.returncode != 0:
        pytest.fail(f"`{command}` failed. {_ENVIRONMENT_HINT}\nuv stderr:\n{result.stderr}")
    return result


@pytest.fixture(scope="session")
def uv_cache_dir(tmp_path_factory):
    """One uv cache for the whole session, so no build reads or fills the cache of whoever runs the tests."""
    return tmp_path_factory.mktemp("uv-cache")


@pytest.fixture(scope="session")
def sdist(tmp_path_factory, uv_cache_dir):
    out_dir = tmp_path_factory.mktemp("sdist")
    _run_uv("build", str(REPO_ROOT), "--sdist", "-o", str(out_dir), cwd=out_dir, cache_dir=uv_cache_dir)
    return next(out_dir.glob("ccpr-*.tar.gz"))


@pytest.fixture(scope="session", params=["source", "sdist"])
def wheel(request, tmp_path_factory, uv_cache_dir):
    out_dir = tmp_path_factory.mktemp("wheel")
    if request.param == "source":
        # The route git installs take: the backend builds the wheel straight from the checkout.
        _run_uv("build", str(REPO_ROOT), "--wheel", "-o", str(out_dir), cwd=out_dir, cache_dir=uv_cache_dir)
    else:
        sdist = request.getfixturevalue("sdist")
        _run_uv("build", "--wheel", str(sdist), "-o", str(out_dir), cwd=out_dir, cache_dir=uv_cache_dir)
    return next(out_dir.glob("ccpr-*.whl"))


@pytest.fixture(scope="session")
def installed_venv(wheel, tmp_path_factory, uv_cache_dir):
    venv_dir = tmp_path_factory.mktemp("venv") / "venv"
    _run_uv("venv", str(venv_dir), cwd=venv_dir.parent, cache_dir=uv_cache_dir)
    _run_uv(
        "pip",
        "install",
        "--python",
        str(venv_dir / "bin" / "python"),
        str(wheel),
        cwd=venv_dir.parent,
        cache_dir=uv_cache_dir,
    )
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
        "LICENSE",
        "PKG-INFO",
        "pyproject.toml",
        "README.md",
        "CONTRIBUTING.md",
        "src",
        "docs",
    }
    assert _archive_entries(sdist, "docs") == {"adr", "handbook", "concept.md"}


def _wheel_metadata(wheel):
    archive = zipfile.ZipFile(wheel)
    dist_info = next(name.split("/")[0] for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
    return archive, dist_info, archive.read(f"{dist_info}/METADATA").decode("utf-8")


def test_wheel_ships_the_licence_and_declares_it_in_the_metadata(wheel):
    archive, dist_info, metadata = _wheel_metadata(wheel)

    assert f"{dist_info}/licenses/LICENSE" in archive.namelist()
    assert archive.read(f"{dist_info}/licenses/LICENSE").decode("utf-8").startswith("MIT License")
    assert "License-Expression: MIT" in metadata.splitlines()
    assert "License-File: LICENSE" in metadata.splitlines()


def test_wheel_metadata_carries_the_readme_as_long_description(wheel):
    _, _, metadata = _wheel_metadata(wheel)

    assert "Description-Content-Type: text/markdown" in metadata.splitlines()
    assert (REPO_ROOT / "README.md").read_text(encoding="utf-8").strip() in metadata


def test_wheel_metadata_requires_python_3_12_or_newer(wheel):
    _, _, metadata = _wheel_metadata(wheel)

    assert "Requires-Python: >=3.12" in metadata.splitlines()


def test_wheel_contains_the_orchestrator_brief_and_the_hook_registry(wheel):
    names = zipfile.ZipFile(wheel).namelist()

    assert "ccpr/data/orchestrator/BRIEF.md" in names
    assert "ccpr/data/hooks/registry.yml" in names
    assert "ccpr/data/baseline/rules.md" in names
    assert "ccpr/data/baseline/findings.md" in names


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
        [str(installed_venv / "bin" / "ccpr"), "check"],
        cwd=str(init_repo(tmp_path / "project")),
        capture_output=True,
        text=True,
    )

    shipped = sum(len(list((REPO_ROOT / "src" / "ccpr" / "data" / sub).rglob("*.md"))) for sub in DEFAULT_SCAN_DIRS)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{shipped} file(s) checked, 0 error(s)" in result.stdout


def test_installed_wheel_delivers_the_baseline_rules_to_a_subagent(installed_venv, tmp_path):
    project = init_repo(tmp_path / "project")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))

    result = subprocess.run(
        [str(installed_venv / "bin" / "ccpr"), "hook", "subagent-start"],
        cwd=str(project),
        input=json.dumps({"session_id": "s1", "hook_event_name": "SubagentStart"}),
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    additional = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "B1: No token, token source or other secret appears in a committed file or commit message." in additional
    assert (
        "B2: Personal data such as tracker logins stays in user-local files, never in committed config or state."
        in additional
    )
    assert "baseline rules unavailable" not in additional


def _put_fake_uv_on_path(monkeypatch, tmp_path):
    shim = tmp_path / "bin" / "uv"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\nexec sleep 30\n")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim.parent}:/usr/bin:/bin")


def test_run_uv_fails_with_the_environment_hint_when_uv_hangs(monkeypatch, tmp_path):
    # Not marked for uv or network use, but it lives in this module and so carries the module's marker.
    _put_fake_uv_on_path(monkeypatch, tmp_path)

    with pytest.raises(pytest.fail.Exception) as raised:
        _run_uv("build", "--wheel", cwd=tmp_path, cache_dir=tmp_path / "cache", timeout=1)

    message = str(raised.value)
    assert "`uv build --wheel` timed out after 1 seconds" in message
    assert _ENVIRONMENT_HINT in message


def test_run_uv_passes_the_default_timeout_to_subprocess(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    _run_uv("venv", cwd=tmp_path, cache_dir=tmp_path / "cache")

    assert seen["timeout"] == _UV_TIMEOUT_SECONDS == 300


def test_run_uv_launches_uv_with_the_given_cache_dir_over_the_one_in_the_environment(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "the-users-cache"))

    _run_uv("venv", cwd=tmp_path, cache_dir=tmp_path / "isolated")

    assert seen["env"]["UV_CACHE_DIR"] == str(tmp_path / "isolated")
