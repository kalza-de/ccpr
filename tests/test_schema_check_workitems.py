"""Tests for the work-item/milestone side of `ccpr.schema.check`:
per-file structural validation (`check_file()`, reused by `ccpr check
<path>`) and the cross-file rules only visible across the whole store
(`load_work_items()`, backing both `ccpr check`'s default scan and the
`files` work-item provider's "validate on every read").
"""

from ccpr.schema.check import check_file, load_work_items


def _write_item(
    directory, item_id, *, type="task", parent=None, milestone=None, state="open", sprint=None, depends_on=None
):
    directory.mkdir(parents=True, exist_ok=True)
    lines = [f"id: {item_id}", "title: Demo item", f"type: {type}", f"state: {state}", "priority: medium"]
    if parent is not None:
        lines.append(f"parent: {parent}")
    if milestone is not None:
        lines.append(f"milestone: {milestone}")
    if sprint is not None:
        lines.append(f"sprint: {sprint}")
    if depends_on:
        lines.append("depends_on: [" + ", ".join(depends_on) + "]")
    (directory / f"{item_id}.md").write_text("---\n" + "\n".join(lines) + "\n---\nBody.\n", encoding="utf-8")


def _write_milestones(project_root, names_with_targets):
    lines = ["milestones:"]
    for name, target in names_with_targets:
        lines.append(f"  - name: {name}")
        if target is not None:
            lines.append(f"    target: {target}")
    (project_root / ".ccpr-state").mkdir(parents=True, exist_ok=True)
    (project_root / ".ccpr-state" / "milestones.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_sprints(project_root, names):
    lines = ["sprints:", *[f"  - name: {name}" for name in names]]
    (project_root / ".ccpr-state").mkdir(parents=True, exist_ok=True)
    (project_root / ".ccpr-state" / "sprints.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _items_dir(project_root):
    return project_root / ".ccpr-state" / "workitems"


# -- check_file(): structural only -----------------------------------


def test_check_file_on_a_valid_work_item_has_no_issues(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3")

    path = _items_dir(tmp_path) / "wi-a1b2c3.md"
    assert check_file(path) == []


def test_check_file_on_a_work_item_with_unknown_field_reports_an_issue(tmp_path):
    directory = _items_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: Demo\ntype: task\nstate: open\npriority: medium\nassignee: olli\n---\nBody.\n",
        encoding="utf-8",
    )

    issues = check_file(directory / "wi-a1b2c3.md")

    assert any(i.field == "assignee" for i in issues)


def test_check_file_does_not_see_a_dangling_parent_reference_on_its_own(tmp_path):
    # A single file's own schema has no notion of "does this parent id
    # exist" -- that's exactly what load_work_items() checks across the
    # whole store, tested below.
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", parent="wi-000000")

    path = _items_dir(tmp_path) / "wi-a1b2c3.md"
    assert check_file(path) == []


def test_check_file_on_a_valid_milestones_file_has_no_issues(tmp_path):
    _write_milestones(tmp_path, [("Sprint 24", None), ("Sprint 25", "2026-10-14")])

    assert check_file(tmp_path / ".ccpr-state" / "milestones.yml") == []


# -- load_work_items(): cross-file rules -------------------------------


def test_load_work_items_on_an_empty_store_is_empty(tmp_path):
    result = load_work_items(tmp_path)

    assert result.items == {}
    assert result.milestones == []
    assert result.issues == []


def test_load_work_items_collects_every_valid_item(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", type="epic")
    _write_item(_items_dir(tmp_path), "wi-b2c3d4", parent="wi-a1b2c3")

    result = load_work_items(tmp_path)

    assert result.issues == []
    assert set(result.items) == {"wi-a1b2c3", "wi-b2c3d4"}
    assert result.bodies["wi-b2c3d4"].strip() == "Body."


def test_load_work_items_flags_a_dangling_parent_reference(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-b2c3d4", parent="wi-000000")

    result = load_work_items(tmp_path)

    assert any("wi-000000" in i.reason for i in result.issues)


def test_load_work_items_flags_a_parent_that_is_not_an_epic(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", type="task")
    _write_item(_items_dir(tmp_path), "wi-b2c3d4", parent="wi-a1b2c3")

    result = load_work_items(tmp_path)

    assert any("not an epic" in i.reason for i in result.issues)


def test_load_work_items_flags_a_dangling_milestone_reference(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", milestone="Sprint 99")

    result = load_work_items(tmp_path)

    assert any("Sprint 99" in i.reason for i in result.issues)


def test_load_work_items_accepts_a_milestone_that_exists(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", milestone="Sprint 24")
    _write_milestones(tmp_path, [("Sprint 24", None)])

    result = load_work_items(tmp_path)

    assert result.issues == []


def test_load_work_items_flags_a_duplicate_milestone_name(tmp_path):
    _write_milestones(tmp_path, [("Sprint 24", None), ("Sprint 24", "2026-10-14")])

    result = load_work_items(tmp_path)

    assert any("duplicate" in i.reason.lower() for i in result.issues)


def test_load_work_items_reports_an_id_not_matching_its_filename(tmp_path):
    directory = _items_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-wrongid\ntitle: Demo\ntype: task\nstate: open\npriority: medium\n---\nBody.\n",
        encoding="utf-8",
    )

    result = load_work_items(tmp_path)

    assert result.items == {}
    assert any("wi-a1b2c3" in i.reason for i in result.issues)


def test_discover_work_item_files_on_a_project_with_no_state_yet_is_empty(tmp_path):
    from ccpr.schema.check import discover_work_item_files

    assert discover_work_item_files(tmp_path) == []


# -- symlink refusal (pentest M1) ---------------------------------------


def test_check_file_refuses_a_symlinked_work_item_file(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3")
    real = _items_dir(tmp_path) / "wi-a1b2c3.md"
    link = _items_dir(tmp_path) / "wi-b2c3d4.md"
    link.symlink_to(real)

    issues = check_file(link)

    assert any("symlink" in i.reason.lower() for i in issues)


def test_check_file_refuses_a_symlinked_milestones_file(tmp_path):
    _write_milestones(tmp_path, [("Sprint 24", None)])
    real = tmp_path / ".ccpr-state" / "milestones.yml"
    renamed = tmp_path / ".ccpr-state" / "real-milestones.yml"
    real.rename(renamed)
    real.symlink_to(renamed)

    issues = check_file(real)

    assert any("symlink" in i.reason.lower() for i in issues)


def test_discover_work_item_files_refuses_a_symlinked_workitems_directory(tmp_path):
    from ccpr.schema.check import discover_work_item_files

    real_dir = tmp_path / "elsewhere"
    _write_item(real_dir, "wi-a1b2c3")
    (tmp_path / ".ccpr-state").mkdir()
    (tmp_path / ".ccpr-state" / "workitems").symlink_to(real_dir)

    # Never traverses into the symlinked directory -- a reader must
    # not silently accept whatever it points at as the real backlog.
    assert discover_work_item_files(tmp_path) == []


def test_load_work_items_flags_a_symlinked_workitems_directory(tmp_path):
    real_dir = tmp_path / "elsewhere"
    _write_item(real_dir, "wi-a1b2c3")
    (tmp_path / ".ccpr-state").mkdir()
    (tmp_path / ".ccpr-state" / "workitems").symlink_to(real_dir)

    result = load_work_items(tmp_path)

    assert result.items == {}
    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_work_items_flags_a_symlinked_work_item_file(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3")
    real = _items_dir(tmp_path) / "wi-a1b2c3.md"
    renamed = _items_dir(tmp_path) / "real.md"
    real.rename(renamed)
    real.symlink_to(renamed)

    result = load_work_items(tmp_path)

    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_work_items_flags_a_symlinked_milestones_file(tmp_path):
    _write_milestones(tmp_path, [("Sprint 24", None)])
    real = tmp_path / ".ccpr-state" / "milestones.yml"
    renamed = tmp_path / ".ccpr-state" / "real-milestones.yml"
    real.rename(renamed)
    real.symlink_to(renamed)

    result = load_work_items(tmp_path)

    assert any("symlink" in i.reason.lower() for i in result.issues)


# -- symlinked .ccpr-state itself (IC-61: ancestor-level pinning) ----------


def test_discover_work_item_files_refuses_a_symlinked_dot_ccpr_state(tmp_path):
    from ccpr.schema.check import discover_work_item_files

    real_dir = tmp_path / "elsewhere"
    _write_item(real_dir / "workitems", "wi-a1b2c3")
    (tmp_path / ".ccpr-state").symlink_to(real_dir)

    assert discover_work_item_files(tmp_path) == []


def test_load_work_items_flags_a_symlinked_dot_ccpr_state(tmp_path):
    real_dir = tmp_path / "elsewhere"
    _write_item(real_dir / "workitems", "wi-a1b2c3")
    (tmp_path / ".ccpr-state").symlink_to(real_dir)

    result = load_work_items(tmp_path)

    assert result.items == {}
    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_work_items_flags_a_symlinked_dot_ccpr_state_for_milestones_too(tmp_path):
    real_dir = tmp_path / "elsewhere"
    real_dir.mkdir()
    (real_dir / "milestones.yml").write_text("milestones:\n  - name: Sprint 24\n", encoding="utf-8")
    (tmp_path / ".ccpr-state").symlink_to(real_dir)

    result = load_work_items(tmp_path)

    assert result.milestones == []
    assert any("symlink" in i.reason.lower() for i in result.issues)


def test_load_work_items_does_not_double_report_a_symlinked_dot_ccpr_state(tmp_path):
    real_dir = tmp_path / "elsewhere"
    _write_item(real_dir / "workitems", "wi-a1b2c3")
    (real_dir / "milestones.yml").write_text("milestones:\n  - name: Sprint 24\n", encoding="utf-8")
    (tmp_path / ".ccpr-state").symlink_to(real_dir)

    result = load_work_items(tmp_path)

    assert len(result.issues) == 1


# -- sprints ---------------------------------------------------------------


def test_check_file_on_a_valid_sprints_file_has_no_issues(tmp_path):
    _write_sprints(tmp_path, ["APP Sprint 1", "APP Sprint 2"])

    assert check_file(tmp_path / ".ccpr-state" / "sprints.yml") == []


def test_load_work_items_flags_a_dangling_sprint_reference(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", sprint="APP Sprint 9")

    result = load_work_items(tmp_path)

    assert any("APP Sprint 9" in i.reason for i in result.issues)


def test_load_work_items_accepts_a_sprint_that_exists(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", sprint="APP Sprint 1")
    _write_sprints(tmp_path, ["APP Sprint 1"])

    result = load_work_items(tmp_path)

    assert result.issues == []
    assert [s.name for s in result.sprints] == ["APP Sprint 1"]


def test_load_work_items_flags_a_duplicate_sprint_name(tmp_path):
    _write_sprints(tmp_path, ["APP Sprint 1", "APP Sprint 1"])

    result = load_work_items(tmp_path)

    assert any("duplicate" in i.reason.lower() for i in result.issues)


def test_load_work_items_flags_a_symlinked_sprints_file(tmp_path):
    _write_sprints(tmp_path, ["APP Sprint 1"])
    real = tmp_path / ".ccpr-state" / "sprints.yml"
    renamed = tmp_path / ".ccpr-state" / "real-sprints.yml"
    real.rename(renamed)
    real.symlink_to(renamed)

    result = load_work_items(tmp_path)

    assert result.issues
    assert result.sprints == []


# -- depends_on ---------------------------------------------------------


def test_load_work_items_reports_a_dependency_on_an_unknown_item(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", depends_on=["wi-000000"])

    issues = load_work_items(tmp_path).issues

    assert len(issues) == 1
    assert issues[0].field == "depends_on" and "wi-000000" in issues[0].reason
    assert issues[0].file.endswith("wi-a1b2c3.md")


def test_load_work_items_reports_a_dependency_cycle_once_on_its_first_member(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", depends_on=["wi-b2c3d4"])
    _write_item(_items_dir(tmp_path), "wi-b2c3d4", depends_on=["wi-a1b2c3"])

    issues = load_work_items(tmp_path).issues

    assert len(issues) == 1
    assert issues[0].field == "depends_on" and "cycle" in issues[0].reason
    assert issues[0].file.endswith("wi-a1b2c3.md")


def test_load_work_items_accepts_a_dependency_across_epics(tmp_path):
    _write_item(_items_dir(tmp_path), "wi-0000e1", type="epic")
    _write_item(_items_dir(tmp_path), "wi-0000e2", type="epic")
    _write_item(_items_dir(tmp_path), "wi-a1b2c3", parent="wi-0000e1")
    _write_item(_items_dir(tmp_path), "wi-b2c3d4", parent="wi-0000e2", depends_on=["wi-a1b2c3"])

    assert load_work_items(tmp_path).issues == []


def test_load_work_items_flags_a_ready_item_that_still_has_open_questions(tmp_path):
    directory = _items_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text(
        "---\nid: wi-a1b2c3\ntitle: T\ntype: task\nstate: ready\npriority: low\n---\n"
        "Body.\n\n## Open Questions\n\n- 2026-10-04: Which?\n",
        encoding="utf-8",
    )
    (directory / "wi-b2c3d4.md").write_text(
        "---\nid: wi-b2c3d4\ntitle: T\ntype: task\nstate: ready\npriority: low\n---\n"
        "Body.\n\n## Answered Questions\n\n- 2026-10-04: Which? -- Answer: this\n",
        encoding="utf-8",
    )
    (directory / "wi-c3d4e5.md").write_text(
        "---\nid: wi-c3d4e5\ntitle: T\ntype: task\nstate: open\npriority: low\n---\n"
        "Body.\n\n## Open Questions\n\n- 2026-10-04: Which?\n",
        encoding="utf-8",
    )

    issues = load_work_items(tmp_path).issues

    assert len(issues) == 1
    assert issues[0].file.endswith("wi-a1b2c3.md") and issues[0].field == "state"
    assert "'ready' but has 1 open question" in issues[0].reason
