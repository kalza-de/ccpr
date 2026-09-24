"""Tests for the Python-version guard in bin/ccpr.

bin/ccpr has no .py suffix (it is a script, not a package module) so it
is loaded via importlib.util.spec_from_file_location. Only the pure
version-comparison helper is exercised here with fake version tuples --
we cannot spawn a real Python < 3.10 interpreter in this environment to
test the subprocess path end-to-end.
"""

import importlib.util
import io
from contextlib import redirect_stderr
from importlib.machinery import SourceFileLoader
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_BIN = REPO_ROOT / "bin" / "ccpr"


def _load_bin_ccpr_module():
    # bin/ccpr has no .py suffix, so spec_from_file_location needs an
    # explicit loader to recognize it as Python source.
    loader = SourceFileLoader("ccpr_bin_entrypoint", str(CCPR_BIN))
    spec = importlib.util.spec_from_loader("ccpr_bin_entrypoint", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_supported_python_version_passes_guard():
    module = _load_bin_ccpr_module()

    assert module._check_python_version((3, 10, 0)) is True
    assert module._check_python_version((3, 12, 3)) is True


def test_unsupported_python_version_fails_guard_with_stderr_message():
    module = _load_bin_ccpr_module()
    stderr = io.StringIO()

    with redirect_stderr(stderr):
        result = module._check_python_version((3, 9, 0))

    assert result is False
    assert "3.10" in stderr.getvalue()
