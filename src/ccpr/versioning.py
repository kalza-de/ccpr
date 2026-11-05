"""The installed ccpr version, its comparison with a pinned version, and the
message parts that name versions.

A version message names the expected and the installed version only. The only
command it may contain is the way out of its refusal, a ccpr subcommand with
placeholders (`ccpr config pin-version` for a pin, `ccpr runs abandon` for a
run); it never names a source, a URL or an install command.
"""

import importlib.metadata

from packaging.version import InvalidVersion, Version

UNKNOWN_VERSION = "0+unknown"
PIN_VERSION_COMMAND = "ccpr config pin-version"

NEWER = "newer"
OLDER = "older"
SAME = "same"


def installed_version():
    try:
        return importlib.metadata.version("ccpr")
    except importlib.metadata.PackageNotFoundError:
        return UNKNOWN_VERSION


def invalid_version_reason(value):
    """Why `value` is not a PEP 440 version, or `None` when it is one."""
    try:
        Version(value)
    except InvalidVersion:
        return f"{value!r} is not a PEP 440 version"
    return None


def normalised(value):
    """The PEP 440 spelling of the valid version `value`: `v1.0` and `01.0` give `1.0`, `1.0.0` stays."""
    return str(Version(value))


def classify(installed, expected):
    """Whether `installed` is NEWER, OLDER or the SAME as `expected` (PEP 440 order).

    An unknown installed version (`0+unknown`) is older than every pin.
    """
    installed_parsed, expected_parsed = Version(installed), Version(expected)
    if installed_parsed > expected_parsed:
        return NEWER
    if installed_parsed < expected_parsed:
        return OLDER
    return SAME


def newer_warning(expected, installed):
    return f"ccpr {installed} is installed, newer than the expected {expected}"


def older_refusal(expected, installed):
    return (
        f"ccpr {installed} is installed, older than the expected {expected}; "
        f"`{PIN_VERSION_COMMAND}` sets the expected version"
    )


def older_than_run_refusal(run_id, run_version, installed, abandon_command):
    return (
        f"run {run_id} needs ccpr >= {run_version}, installed is {installed}; "
        f"a human ends it with `{abandon_command}`"
    )
