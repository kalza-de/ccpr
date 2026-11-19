"""The runner's read-only rules for source directories outside the project (`source_read_rules`)."""

import os
from types import SimpleNamespace

from ccpr import resolver
from ccpr.engine import sprintrun
from ccpr.resolver import Source
from ccpr.schema.config import ProjectConfig, WorkItemsConfig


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
    local = project / ".ccpr-custom"
    local.mkdir()

    assert sprintrun.source_read_rules(_resolution(local, project), project) == []


def test_a_recipe_source_next_to_the_project_gets_a_rule_with_its_resolved_path(tmp_path):
    project = _project(tmp_path)
    shared = tmp_path / "shared"
    shared.mkdir()

    rules = sprintrun.source_read_rules(_resolution(project / ".." / "shared"), project)

    assert rules == [_rule(shared)]
    assert ".." not in rules[0]


def test_a_symlink_inside_the_project_to_an_outside_directory_lists_the_resolved_rule_first(tmp_path):
    project = _project(tmp_path)
    target = tmp_path / "elsewhere"
    target.mkdir()
    link = project / "recipes-link"
    link.symlink_to(target)

    rules = sprintrun.source_read_rules(_resolution(link), project)

    assert rules[0] == _rule(target)
    assert "recipes-link" not in rules[0]


def test_sources_naming_one_directory_by_path_and_by_link_give_each_rule_once(tmp_path):
    project = _project(tmp_path)
    shared = tmp_path / "shared"
    shared.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(shared)

    rules = sprintrun.source_read_rules(_resolution(shared, link, shared), project)

    assert rules == [_rule(shared), f"Read(/{os.path.abspath(link)}/**)"]


def test_the_rules_follow_the_source_order(tmp_path):
    project = _project(tmp_path)
    dirs = [tmp_path / name for name in ("zeta", "alpha", "mid")]
    for directory in dirs:
        directory.mkdir()
    local = project / ".ccpr-custom"
    local.mkdir()

    rules = sprintrun.source_read_rules(_resolution(dirs[0], local, dirs[1], dirs[2]), project)

    assert rules == [_rule(d) for d in dirs]


def test_a_sibling_directory_sharing_the_project_name_prefix_gets_a_rule(tmp_path):
    project = _project(tmp_path)
    sibling = tmp_path / "project-shared"
    sibling.mkdir()

    rules = sprintrun.source_read_rules(_resolution(sibling), project)

    assert rules == [f"Read(/{os.path.realpath(sibling)}/**)"]


def _linked_directory(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    return real, link


def test_a_data_root_reached_through_a_symlink_outside_the_project_gets_the_resolved_and_the_link_rule(tmp_path):
    project = _project(tmp_path)
    real, link = _linked_directory(tmp_path)

    rules = sprintrun.source_read_rules(_resolution(link), project)

    assert rules == [f"Read(/{os.path.realpath(real)}/**)", f"Read(/{os.path.abspath(link)}/**)"]


def test_a_source_without_a_symlink_in_its_path_gets_exactly_one_rule(tmp_path):
    project = _project(tmp_path)
    plain = tmp_path / "plain"
    plain.mkdir()
    assert os.path.abspath(plain) == os.path.realpath(plain)

    assert sprintrun.source_read_rules(_resolution(plain), project) == [f"Read(/{os.path.realpath(plain)}/**)"]


def test_a_symlink_inside_the_project_to_an_outside_directory_gets_the_rule_of_its_target_and_of_the_link(tmp_path):
    project = _project(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = project / "inside-link"
    link.symlink_to(real)

    rules = sprintrun.source_read_rules(_resolution(link), project)

    assert rules == [f"Read(/{os.path.realpath(real)}/**)", f"Read(/{os.path.abspath(link)}/**)"]


def test_a_symlink_inside_the_project_to_an_inside_directory_gets_no_rule(tmp_path):
    project = _project(tmp_path)
    real = project / "real"
    real.mkdir()
    link = project / "inside-link"
    link.symlink_to(real)

    assert sprintrun.source_read_rules(_resolution(link), project) == []


def test_a_resolved_project_with_its_data_root_outside_the_project_gets_a_rule_for_the_data_root(tmp_path):
    project = _project(tmp_path)
    data_root = tmp_path / "site" / "ccpr" / "data"
    (data_root / "agents").mkdir(parents=True)
    (data_root / "recipes").mkdir()
    (data_root / "phases").mkdir()

    resolution = resolver.resolve(data_root, project_root=project)

    assert sprintrun.source_read_rules(resolution, project) == [_rule(data_root)]


def test_a_real_recipe_source_next_to_the_project_gets_a_rule(tmp_path):
    project = _project(tmp_path)
    data_root = tmp_path / "site" / "ccpr" / "data"
    for name in ("agents", "recipes", "phases"):
        (data_root / name).mkdir(parents=True)
    shared = tmp_path / "shared"
    shared.mkdir()
    config = ProjectConfig(
        version=1,
        work_items=WorkItemsConfig(provider="files"),
        companion_level="phase",
        recipe_sources=["../shared"],
    )

    resolution = resolver.resolve(data_root, project_root=project, config=config)

    assert [source.name for source in resolution.sources] == ["ccpr", "../shared"]
    assert sprintrun.source_read_rules(resolution, project) == [_rule(data_root), _rule(shared)]
