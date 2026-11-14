"""A tracked path that is not valid UTF-8 shows in the `unchanged` detail
without making the gate report print crash on a UTF-8 stdout.
"""

import subprocess
from types import SimpleNamespace

from ccpr.commands import gate_cmd
from ccpr.engine import gate

from _engine_test_helpers import commit_all, init_repo


def _tree_with_byte_0xff_path(root):
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"], cwd=root, input=b"x\n", capture_output=True, check=True
    ).stdout.strip()
    entry = b"100644 " + blob + b"\t" + b"a\xffb.txt\n"
    subprocess.run(["git", "update-index", "--index-info"], cwd=root, input=entry, check=True)
    tree = subprocess.run(["git", "write-tree"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "read-tree", "HEAD"], cwd=root, check=True)
    return tree


def test_gate_report_prints_a_non_utf8_changed_path_escaped(tmp_path, capsys):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    base = _tree_with_byte_0xff_path(root)
    result = gate._evaluate_unchanged("c", "unchanged", base, ["."], root)
    report = SimpleNamespace(
        recipe="r",
        scope="s",
        phase="p",
        attempt=1,
        criteria=[result],
        verdict="failed",
        inbox={"open": 0, "high": 0, "new": 0},
        closed=False,
    )

    gate_cmd._print_report(report, as_json=False)

    out = capsys.readouterr().out
    assert result.status == "fail"
    assert "a\\xffb.txt" in out
