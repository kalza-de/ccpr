"""The handbook sentences on `ccpr gate --list` and on the early manual refusal.

The behaviour each claim states is pinned in `test_cli_engine_gate_list.py`:
- one line `<id> <type>`: `test_gate_list_prints_one_line_per_criterion_without_evaluating`
- a list of `{id, type}` with `--json`: `test_gate_list_json_is_a_list_of_id_and_type_without_evaluating`
- runs nothing: the `evaluate_calls == []` assert of both tests above
- with `--judge` exit 2, nothing recorded: `test_gate_list_together_with_judge_is_a_usage_error_and_records_nothing`
- manual refusal before any criterion runs: `test_gate_refuses_a_judgement_for_a_manual_criterion_before_evaluating_anything`
"""

from pathlib import Path

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _handbook():
    return " ".join(COMMANDS_HANDBOOK.read_text(encoding="utf-8").split())


def test_handbook_documents_gate_list():
    assert (
        "| `--list` | Print one line `<id> <type>` for each criterion of the due gate "
        "(with `--json`, a list of `{id, type}`) and run nothing. "
        "With `--judge` it is a usage error: exit `2`, nothing recorded. |"
    ) in _handbook()
    assert "[--list]" in _handbook()


def test_handbook_says_the_manual_judge_refusal_comes_before_any_criterion_runs():
    assert (
        "`--judge` on a `manual` criterion is a judge error that names `ccpr gate-manual`; "
        "it is refused before any criterion runs."
    ) in _handbook()
