"""A refusal for the old project file layout (ADR 0014) moves nothing."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def test_a_refusal_for_the_old_layout_moves_nothing(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    old = project_root / "docs" / "reviews" / f"{run_id}-review.md"
    old.parent.mkdir(parents=True)
    old.write_text("x\n", encoding="utf-8")

    refused = run_ccpr(project_root, "step", "done", "investigate")

    assert (
        refused.returncode == 1
        and "git mv" not in refused.stderr
        and "`mkdir -p .ccpr-docs/reviews && mv " in (refused.stderr)
    )
    assert old.is_file() and not (project_root / ".ccpr-docs").exists()
