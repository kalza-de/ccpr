"""The runner's read-only rules for source directories outside the project (`source_read_rules`)."""

import os
from types import SimpleNamespace

from ccpr.engine import sprintrun
from ccpr.resolver import Source


def _resolution(*roots):
    return SimpleNamespace(sources=[Source(str(root), "shared", root) for root in roots])


def _project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    return project


def _rule(directory):
    return f"Read(/{os.path.realpath(directory)}/**)"


def test_a_data_root_outside_the_project_gets_one_read_rule_with_a_double_slash(tmp_path):
    project = _project(tmp_path)
    data = tmp_path / "site" / "ccpr" / "data"
    data.mkdir(parents=True)

    rules = sprintrun.source_read_rules(_resolution(data), project)

    assert rules == [f"Read(/{os.path.realpath(data)}/**)"]
    assert rules[0].startswith("Read(//")


def test_a_source_inside_the_project_gets_no_rule(tmp_path):
    project = _project(tmp_path)
    local = project / ".ccpr-local"
    local.mkdir()

    assert sprintrun.source_read_rules(_resolution(local, project), project) == []


def test_a_recipe_source_next_to_the_project_gets_a_rule_with_its_resolved_path(tmp_path):
    project = _project(tmp_path)
    shared = tmp_path / "shared"
    shared.mkdir()

    rules = sprintrun.source_read_rules(_resolution(project / ".." / "shared"), project)

    assert rules == [_rule(shared)]
    assert ".." not in rules[0]


def test_a_symlink_inside_the_project_gets_the_rule_of_its_target(tmp_path):
    project = _project(tmp_path)
    target = tmp_path / "elsewhere"
    target.mkdir()
    link = project / "recipes-link"
    link.symlink_to(target)

    rules = sprintrun.source_read_rules(_resolution(link), project)

    assert rules == [_rule(target)]
    assert "recipes-link" not in rules[0]


def test_two_sources_resolving_to_one_directory_give_one_rule(tmp_path):
    project = _project(tmp_path)
    shared = tmp_path / "shared"
    shared.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(shared)

    assert sprintrun.source_read_rules(_resolution(shared, link, shared), project) == [_rule(shared)]


def test_the_rules_follow_the_source_order(tmp_path):
    project = _project(tmp_path)
    dirs = [tmp_path / name for name in ("zeta", "alpha", "mid")]
    for directory in dirs:
        directory.mkdir()
    local = project / ".ccpr-local"
    local.mkdir()

    rules = sprintrun.source_read_rules(_resolution(dirs[0], local, dirs[1], dirs[2]), project)

    assert rules == [_rule(d) for d in dirs]


def test_a_sibling_directory_sharing_the_project_name_prefix_gets_a_rule(tmp_path):
    project = _project(tmp_path)
    sibling = tmp_path / "project-shared"
    sibling.mkdir()

    rules = sprintrun.source_read_rules(_resolution(sibling), project)

    assert rules == [f"Read(/{os.path.realpath(sibling)}/**)"]
