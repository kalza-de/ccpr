"""`resolver.load_config()`: the one lookup for `ccpr.config.yml` (project root
only), distinguishing no config from a present-but-invalid one.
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


def test_the_ccpr_root_config_is_never_applied_to_a_project_without_its_own(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (ccpr_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")

    with_project = load_config(ccpr_root, project_root)
    without_project = load_config(ccpr_root, None)

    assert with_project.path is None
    assert with_project.config is None
    assert without_project.path is None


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


# -- a config path that exists but is not a regular file is not "no config" --


def _expect_not_a_regular_file(loaded, path):
    assert loaded.path == path
    assert loaded.config is None
    assert str(path) in loaded.error
    assert "is not a regular file" in loaded.error


def test_a_directory_named_like_the_config_is_an_error_not_an_absent_config(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).mkdir()

    _expect_not_a_regular_file(load_config(ccpr_root, project_root), project_root / CONFIG_FILENAME)


def test_a_fifo_named_like_the_config_is_an_error_without_hanging(tmp_path):
    import os

    ccpr_root, project_root = _dirs(tmp_path)
    os.mkfifo(project_root / CONFIG_FILENAME)

    _expect_not_a_regular_file(load_config(ccpr_root, project_root), project_root / CONFIG_FILENAME)


def test_a_dangling_symlink_named_like_the_config_is_an_error(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).symlink_to(tmp_path / "nowhere.yml")

    _expect_not_a_regular_file(load_config(ccpr_root, project_root), project_root / CONFIG_FILENAME)


def test_a_symlink_to_a_regular_config_still_works(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    real = tmp_path / "real.yml"
    real.write_text(VALID, encoding="utf-8")
    (project_root / CONFIG_FILENAME).symlink_to(real)

    loaded = load_config(ccpr_root, project_root)

    assert loaded.error is None
    assert loaded.config.companion_level == "phase"


def test_a_broken_project_entry_does_not_fall_through_to_the_ccpr_root_config(tmp_path):
    ccpr_root, project_root = _dirs(tmp_path)
    (project_root / CONFIG_FILENAME).mkdir()
    (ccpr_root / CONFIG_FILENAME).write_text(VALID, encoding="utf-8")

    assert load_config(ccpr_root, project_root).config is None
