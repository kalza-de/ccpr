"""Shared pytest fixtures/setup.

Tests import the package by adding src/ to
sys.path, whether or not ccpr is also installed.
"""

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


@pytest.fixture(autouse=True)
def _isolate_ccpr_config_dir(monkeypatch, tmp_path):
    """Points `CCPR_CONFIG_DIR` at a fresh per-test tmp directory by
    default, for every single test in the suite -- a security review
    (IC-45 follow-up) found nothing previously stopped a test that
    forgot its own `credentials_dir`-style fixture from silently
    reading/writing the real `~/.config/ccpr` (or `%APPDATA%\\ccpr`).

    A test that deliberately exercises the platform-default location
    (see `test_credentials_dir_defaults_to_dot_config_ccpr_on_linux`)
    still works: it calls `monkeypatch.delenv("CCPR_CONFIG_DIR", ...)`
    itself, on the same per-test `monkeypatch` instance this fixture
    already used, which simply undoes this fixture's `setenv` again.
    A test with its own `credentials_dir`-style fixture also still
    works: fixture teardown/setup order runs this autouse fixture
    first, so a later, more specific `setenv` call from the test's own
    fixture wins.
    """
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / ".ccpr-config-dir-autouse"))
    # An ambient session id (a test run started from inside a Claude Code
    # session) must not leak into the CLI subprocesses of tests that pass no env.
    monkeypatch.delenv("CCPR_SESSION_ID", raising=False)


_GIT_CONFIG_TEXT = "[init]\n\tdefaultBranch = main\n[user]\n\tname = Test User\n\temail = test-user@example.invalid\n"
_session_dirs = []


def pytest_configure(config):
    """Applies the env isolation once per process (the controller and every
    xdist worker), before any test module is imported. Modules that copy
    `os.environ` at import time (`CCPR_ENV = ccpr_env(...)`) then carry it too;
    the per-test fixtures below only change `os.environ` while a test runs.
    Each process makes its own directory, overriding any value inherited from
    the controller, and removes only that one."""
    directory = Path(tempfile.mkdtemp(prefix="ccpr-test-session-"))
    _session_dirs.append(directory)
    git_config = directory / "gitconfig"
    git_config.write_text(_GIT_CONFIG_TEXT)
    os.environ["GIT_CONFIG_GLOBAL"] = str(git_config)
    os.environ["GIT_CONFIG_SYSTEM"] = os.devnull
    os.environ["CCPR_CONFIG_DIR"] = str(directory / "ccpr-config-dir")
    os.environ.pop("CCPR_SESSION_ID", None)


def pytest_unconfigure(config):
    for directory in _session_dirs:
        shutil.rmtree(directory, ignore_errors=True)
    _session_dirs.clear()


@pytest.fixture(scope="session")
def _pinned_git_config_file():
    """The global git config file `pytest_configure` made for this process."""
    return Path(os.environ["GIT_CONFIG_GLOBAL"])


@pytest.fixture(autouse=True)
def _pin_global_git_config(monkeypatch, _pinned_git_config_file):
    """Makes every test see the same global git config instead of the
    machine's own, so a test passes on a box with no git identity and on one
    with commit signing or another default branch. Local repository config a
    test sets itself still wins."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(_pinned_git_config_file))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


@pytest.fixture(autouse=True)
def _isolate_project_root_sources(monkeypatch, tmp_path):
    """Starts every test in an empty, non-git tmp directory with no
    `CLAUDE_PROJECT_DIR`, so an implicit project root can never resolve to
    this repository (whose `ccpr.config.yml` names a real tracker instance).
    A test that needs another working directory or project passes it
    explicitly (absolute path, `--project`, or its own `monkeypatch`).
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)


_WATCHDOG_FINISH_BOUND_SECONDS = 10


class ExitRecorder(list):
    """The `os._exit` codes seen so far; `fired` is set on every call, and
    `watchdogs` holds every `Watchdog` created while the fixture was active,
    `threads` every thread started through `start_thread`."""

    def __init__(self):
        super().__init__()
        self.fired = threading.Event()
        self.watchdogs = []
        self.threads = []

    def start_thread(self, target):
        """Starts a daemon thread that the fixture joins at teardown, so a thread
        still inside `Watchdog._fire` cannot reach the real `os._exit`."""
        thread = threading.Thread(target=target, daemon=True)
        self.threads.append(thread)
        thread.start()
        return thread

    def all_timers_disarmed(self):
        return all(watchdog._timer.finished.is_set() for watchdog in self.watchdogs)


COMMON_TOOLS = ("pytest", "ruff", "python3", "npm", "go", "cargo", "mvn")


class FakeTools:
    """A tmp directory that is the whole `PATH` of the test: only the tools
    installed here (plus a `git` wrapper, which detection needs) resolve.
    """

    def __init__(self, directory):
        self.directory = directory

    def install(self, *names):
        for name in names:
            self._write(name, "#!/bin/sh\nexit 0\n")

    def _write(self, name, text):
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)


@pytest.fixture
def fake_tools(monkeypatch, tmp_path_factory):
    directory = tmp_path_factory.mktemp("fake-bin")
    tools = FakeTools(directory)
    real_git = shutil.which("git")
    tools._write("git", f'#!/bin/sh\nexec "{real_git}" "$@"\n')
    monkeypatch.setenv("PATH", str(directory))
    return tools


@pytest.fixture
def exit_recorder(monkeypatch):
    """Replaces `os._exit` with a recorder and keeps it replaced until every
    `Watchdog` created and every thread started through `start_thread` is done.

    At teardown each timer is cancelled (a timer that never fired is disarmed)
    and joined, and so is each tracked thread, so a timer or thread that is
    already firing finishes against the recorder and not against the real
    `os._exit`. A watchdog or thread still running after the bound fails the
    test and the recorder stays installed: the process must never be killed by
    a stray timer.
    """
    from ccpr.hooks import _watchdog

    recorder = ExitRecorder()

    def record_exit(code):
        recorder.append(code)
        recorder.fired.set()

    real_exit = os._exit
    os._exit = record_exit

    real_init = _watchdog.Watchdog.__init__

    def tracking_init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        recorder.watchdogs.append(self)

    monkeypatch.setattr(_watchdog.Watchdog, "__init__", tracking_init)

    yield recorder

    for watchdog in recorder.watchdogs:
        watchdog._timer.cancel()
    running = [watchdog._timer for watchdog in recorder.watchdogs] + recorder.threads
    for thread in running:
        thread.join(_WATCHDOG_FINISH_BOUND_SECONDS)
    if any(thread.is_alive() for thread in running):
        pytest.fail(
            "a Watchdog timer or thread is still running after the test; os._exit stays replaced so it cannot kill the process"
        )
    os._exit = real_exit
