"""Tests for `ccpr.install.atomic` -- the shared atomic-write helper.

Extracted after a security review of IC-9 found `.gitignore` was
written with a plain truncating `write_text()` (crash-unsafe) while
`.claude/settings.json` already had its own tmp-file+replace logic
with a *fixed* tmp filename (unsafe under concurrent `ccpr init` runs
against the same project). Both callers now share this one, harder
helper instead of each re-implementing (or half-implementing) it.
"""

import sys

import pytest

from ccpr.install.atomic import write_atomic


def test_overwrites_existing_content(tmp_path):
    target = tmp_path / "out.txt"
    target.write_text("old\n", encoding="utf-8")

    write_atomic(target, "new\n")

    assert target.read_text(encoding="utf-8") == "new\n"


def test_leaves_no_temp_file_behind(tmp_path):
    target = tmp_path / "out.txt"

    write_atomic(target, "hello\n")
    write_atomic(target, "hello again\n")

    assert [p.name for p in tmp_path.iterdir()] == ["out.txt"]


def test_two_concurrent_style_calls_use_different_temp_filenames(tmp_path, monkeypatch):
    # Not a true concurrency test (this process is single-threaded
    # here), but pins the *mechanism* that makes concurrent runs safe:
    # each call must pick an unpredictable, non-reused temp name
    # rather than a fixed one both processes could collide on.
    seen_tmp_names = []

    import ccpr.install.atomic as atomic_mod

    real_replace = atomic_mod.Path.replace

    def spying_replace(self, target):
        seen_tmp_names.append(self.name)
        return real_replace(self, target)

    monkeypatch.setattr(atomic_mod.Path, "replace", spying_replace)

    write_atomic(tmp_path / "out.txt", "a\n")
    write_atomic(tmp_path / "out.txt", "b\n")

    assert len(seen_tmp_names) == 2
    assert seen_tmp_names[0] != seen_tmp_names[1]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_mode_is_applied_to_the_file_from_creation_not_via_a_later_chmod(tmp_path, monkeypatch):
    # A caller that needs strict permissions (ccpr.credentials, a
    # secrets file) must never have a window where the file exists on
    # disk with looser permissions -- so this must not rely on a
    # chmod() call after the write. Fail the test hard if one happens.
    import os

    def _forbidden_chmod(*args, **kwargs):
        raise AssertionError("write_atomic(mode=...) must not call os.chmod()")

    monkeypatch.setattr(os, "chmod", _forbidden_chmod)
    target = tmp_path / "secret.yml"

    write_atomic(target, "content\n", mode=0o600)

    assert target.read_text(encoding="utf-8") == "content\n"
    assert (target.stat().st_mode & 0o777) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_mode_none_keeps_default_permissive_behaviour_unchanged(tmp_path):
    # `mode=None` must not accidentally inherit the strict-mode caller's
    # 0o600 behaviour -- it should keep going through `write_text()`,
    # i.e. the umask-governed default (here forced to a known umask so
    # the assertion isn't at the mercy of the test runner's umask).
    import os

    target = tmp_path / "out.txt"
    previous_umask = os.umask(0o022)
    try:
        write_atomic(target, "hello\n")
    finally:
        os.umask(previous_umask)

    assert target.read_text(encoding="utf-8") == "hello\n"
    assert (target.stat().st_mode & 0o777) == 0o644
