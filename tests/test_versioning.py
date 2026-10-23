"""Version comparison and the message parts that name versions."""

import re

import pytest

from ccpr import versioning
from ccpr.versioning import (
    NEWER,
    OLDER,
    SAME,
    classify,
    installed_version,
    newer_warning,
    older_refusal,
    older_than_run_refusal,
)

PIN_VERSION_COMMAND = "ccpr config pin-version"
ABANDON_COMMAND = "ccpr runs abandon run-1 --reason <why>"


def _write_fake_dist_info(site_dir, version):
    dist_info = site_dir / f"ccpr-{version}.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: ccpr\nVersion: {version}\n")
    return dist_info


def test_installed_version_reads_the_dist_info_found_on_sys_path(tmp_path, monkeypatch):
    _write_fake_dist_info(tmp_path / "site", "0.4.1")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))

    assert installed_version() == "0.4.1"


def test_installed_version_is_0_plus_unknown_without_a_dist_info(monkeypatch):
    def not_found(name):
        raise versioning.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(versioning.importlib.metadata, "version", not_found)

    assert installed_version() == "0+unknown"


@pytest.mark.parametrize(
    ("installed", "pin", "expected"),
    [
        ("0.4.1", "0.4.0", NEWER),
        ("0.3.9", "0.4.0", OLDER),
        ("0.4.0", "0.4.0", SAME),
        ("0.10.0", "0.9.0", NEWER),
        ("0+unknown", "0.4.0", OLDER),
        ("0+unknown", "0.1.0", OLDER),
        ("0.4.1.dev3+gabc123", "0.4.0", NEWER),
        ("0.4.1.dev3+gabc123", "0.4.1", OLDER),
    ],
)
def test_classify_orders_installed_against_the_pin(installed, pin, expected):
    assert classify(installed, pin) == expected


def test_classify_reads_the_installed_version_from_a_fake_dist_info(tmp_path, monkeypatch):
    _write_fake_dist_info(tmp_path / "site", "0.4.1")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))

    assert classify(installed_version(), "0.4.0") == NEWER
    assert classify(installed_version(), "0.4.2") == OLDER


def test_newer_warning_names_both_versions():
    message = newer_warning(expected="0.4.0", installed="0.4.1")

    assert "0.4.0" in message
    assert "0.4.1" in message


def test_older_refusal_names_both_versions_and_the_pin_version_way_out():
    message = older_refusal(expected="0.4.0", installed="0.3.9")

    assert "0.4.0" in message
    assert "0.3.9" in message
    assert PIN_VERSION_COMMAND in message


def test_older_than_run_refusal_names_the_run_both_versions_and_the_abandon_way_out():
    message = older_than_run_refusal("run-1", run_version="0.4.1", installed="0.4.0", abandon_command=ABANDON_COMMAND)

    assert message == (
        "run run-1 needs ccpr >= 0.4.1, installed is 0.4.0; "
        "a human ends it with `ccpr runs abandon run-1 --reason <why>`"
    )
    assert "pin-version" not in message


_SOURCE_URL_OR_INSTALL = re.compile(
    r"://|git\+|\.git\b|@|\bgithub\b|\b(pip|pipx|uv|uvx|git|curl|npm)\b|install(?!ed)|upgrade|update",
    re.IGNORECASE,
)


@pytest.mark.parametrize(
    "message",
    [
        newer_warning(expected="0.4.0", installed="0.4.1"),
        older_refusal(expected="0.4.0", installed="0.3.9"),
        older_refusal(expected="0.4.0", installed="0+unknown"),
        older_than_run_refusal("run-1", run_version="0.4.1", installed="0.4.0", abandon_command=ABANDON_COMMAND),
    ],
)
def test_no_version_message_contains_a_source_url_or_install_command(message):
    leftover = message.replace(PIN_VERSION_COMMAND, "")

    assert not _SOURCE_URL_OR_INSTALL.search(leftover), message


def test_the_source_url_and_install_pattern_catches_what_it_guards_against():
    for bad in ["pip install ccpr", "uv tool install ccpr", "see https://example.org", "git+ssh://x/y", "run upgrade"]:
        assert _SOURCE_URL_OR_INSTALL.search(bad), bad

