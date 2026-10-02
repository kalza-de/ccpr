"""`resolver.load_config()`: the one lookup for `ccpr.config.yml` (project root
first, then `ccpr_root` for a standalone checkout), distinguishing no config
from a present-but-invalid one.
"""

from ccpr.resolver import load_config
from ccpr.schema.check import CONFIG_FILENAME

VALID = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
INVALID = "version: 1\nbogus_field: true\n"


def _dirs(tmp_path):
    ccpr_root = tmp_path / "ccpr"
    project_root = tmp_path / "project"
    ccpr_root.mkdir()
    project_root.mkdir()
    return ccpr_root, project_root


def test_no_config_anywhere_is_neither_a_config_nor_an_error(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)

    loaded = load_config(ccpr_root, project_root)

    assert loaded.path is None
    assert loaded.config is None
    assert loaded.error is None


def test_a_valid_project_config_is_loaded(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")

    loaded = load_config(ccpr_root, project_root)

    assert loaded.path == project_root / CONFIG_FILENAME
    assert loaded.config.companion_level == "phase"
    assert loaded.error is None


def test_the_project_config_wins_over_the_ccpr_root_one(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")
    (ccpr_root / CONFIG_FILENAME).write_text(VALID.replace("phase", "step"), encoding="utf-8")

    assert load_config(ccpr_root, project_root).config.companion_level == "phase"


def test_a_standalone_checkout_falls_back_to_the_ccpr_root_config(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (ccpr_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")

    assert load_config(ccpr_root, project_root).path == ccpr_root / CONFIG_FILENAME
    assert load_config(ccpr_root, None).path == ccpr_root / CONFIG_FILENAME


def test_an_invalid_config_has_no_config_but_names_the_file_and_the_error(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).write_text(INVALID, encoding="utf-8")

    loaded = load_config(ccpr_root, project_root)

    assert loaded.config is None
    assert loaded.path == project_root / CONFIG_FILENAME
    assert str(loaded.path) in loaded.error
    assert "bogus_field" in loaded.error


def test_an_invalid_project_config_does_not_fall_through_to_the_ccpr_root_one(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).write_text(INVALID, encoding="utf-8")
    (ccpr_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")

    loaded = load_config(ccpr_root, project_root)

    assert loaded.config is None
    assert loaded.error is not None
