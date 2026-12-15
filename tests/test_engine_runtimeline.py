"""The window and the phases of a run, read from the commits the engine made for it."""

import os
import subprocess

import pytest

from ccpr.engine import runtimeline
from ccpr.engine.transcripts import MeasureError

from _engine_test_helpers import init_repo
from _transcript_test_helpers import git_time, ms

RUN = "change-ab12"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    subprocess.run(["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", "initial"], check=True)
    return root


def engine_commit(project, run, event, seconds, body="", *, branch=None):
    message = f"chore(ccpr): {run} {event}" + (f"\n\n{body}" if body else "")
    env = {**os.environ, "GIT_COMMITTER_DATE": git_time(seconds), "GIT_AUTHOR_DATE": git_time(seconds)}
    if branch:
        subprocess.run(["git", "-C", str(project), "checkout", "-q", branch], check=True, env=env)
    subprocess.run(["git", "-C", str(project), "commit", "-q", "--allow-empty", "-m", message], check=True, env=env)


def _segments(timeline):
    return [(segment.name, segment.start_ms, segment.end_ms) for segment in timeline.segments]


def test_the_window_runs_from_the_start_commit_to_the_close_commit(project):
    engine_commit(project, RUN, "start", 10)
    engine_commit(project, RUN, "step-done", 20, "step: plan")
    engine_commit(project, RUN, "close", 90, "recipe: change\nresult: done")

    timeline = runtimeline.run_timeline(project, RUN)

    assert (timeline.start_ms, timeline.end_ms) == (ms(10), ms(90))


def test_phases_follow_the_gate_pass_commits(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: build -> review")
    engine_commit(project, RUN, "gate-pass", 30, "phase: review -> retro")
    engine_commit(project, RUN, "gate-pass", 60, "phase: retro (final)")
    engine_commit(project, RUN, "close", 100)

    timeline = runtimeline.run_timeline(project, RUN)

    assert _segments(timeline) == [
        ("build", ms(0), ms(10)),
        ("review", ms(10), ms(30)),
        ("retro", ms(30), ms(100)),
    ]


def test_a_failed_gate_a_step_and_a_gate_decision_do_not_move_a_boundary(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "step-done", 5, "step: a")
    engine_commit(project, RUN, "gate-fail", 10, "phase: build\nattempt: 1")
    engine_commit(project, RUN, "gate-decision", 20, "decision: decision-1 -> retry")
    engine_commit(project, RUN, "outcome", 25, "outcome: bug")
    engine_commit(project, RUN, "close", 100)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [("build", ms(0), ms(100))]


def test_a_decision_that_advances_the_phase_moves_the_boundary(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "decision", 40, "decision: decision-1 -> phase-complete\nphase: sprint -> review")
    engine_commit(project, RUN, "decision", 50, "decision: decision-2 -> next-iteration\niteration: 1")
    engine_commit(project, RUN, "close", 100)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [
        ("sprint", ms(0), ms(40)),
        ("review", ms(40), ms(100)),
    ]


def test_a_phase_that_is_entered_twice_has_two_segments(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: a -> b")
    engine_commit(project, RUN, "gate-pass", 20, "phase: b -> a")
    engine_commit(project, RUN, "close", 30)

    assert [segment.name for segment in runtimeline.run_timeline(project, RUN).segments] == ["a", "b", "a"]


def test_a_run_that_ended_in_its_first_phase_without_a_gate_pass_is_that_phase(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "close", 50, "recipe: change\nresult: done\nphase: plan\noutcome: bug -> end:done")

    assert _segments(runtimeline.run_timeline(project, RUN)) == [("plan", ms(0), ms(50))]


def test_a_run_without_any_phase_line_is_one_segment_without_a_phase_name(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "abandon", 50, "recipe: change\nresult: abandoned\nreason: x")

    assert _segments(runtimeline.run_timeline(project, RUN)) == [(runtimeline.NO_PHASE, ms(0), ms(50))]


def test_an_abandoned_run_ends_at_the_abandon_commit(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: a -> b")
    engine_commit(project, RUN, "abandon", 70, "result: abandoned")

    timeline = runtimeline.run_timeline(project, RUN)

    assert timeline.end_ms == ms(70)
    assert _segments(timeline) == [("a", ms(0), ms(10)), ("b", ms(10), ms(70))]


def test_commits_on_a_deleted_run_branch_are_found_through_the_merge(project):
    subprocess.run(["git", "-C", str(project), "checkout", "-q", "-b", "run/x"], check=True)
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: a (final)")
    engine_commit(project, RUN, "close", 20)
    subprocess.run(["git", "-C", str(project), "checkout", "-q", "-"], check=True)
    subprocess.run(["git", "-C", str(project), "merge", "-q", "--no-ff", "-m", f"Merge {RUN}", "run/x"], check=True)
    subprocess.run(["git", "-C", str(project), "branch", "-q", "-D", "run/x"], check=True)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [("a", ms(0), ms(20))]


def test_commits_on_a_branch_that_was_never_merged_are_found(project):
    engine_commit(project, "other-0000", "start", 0)
    subprocess.run(["git", "-C", str(project), "checkout", "-q", "-b", "run/abandoned"], check=True)
    engine_commit(project, RUN, "start", 5)
    engine_commit(project, RUN, "abandon", 15)
    subprocess.run(["git", "-C", str(project), "checkout", "-q", "-"], check=True)

    assert runtimeline.run_timeline(project, RUN).end_ms == ms(15)


def test_commits_of_another_run_with_a_longer_id_are_not_mixed_in(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, f"{RUN}3", "start", 1)
    engine_commit(project, f"{RUN}3", "gate-pass", 2, "phase: x -> y")
    engine_commit(project, f"{RUN}3", "close", 3)
    engine_commit(project, RUN, "close", 50)

    timeline = runtimeline.run_timeline(project, RUN)

    assert (timeline.start_ms, timeline.end_ms) == (ms(0), ms(50))
    assert [segment.name for segment in timeline.segments] == [runtimeline.NO_PHASE]


def test_a_commit_that_only_mentions_the_run_in_its_message_is_not_an_event(project):
    engine_commit(project, RUN, "start", 0)
    subprocess.run(
        [
            "git",
            "-C",
            str(project),
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            f"docs: notes\n\nchore(ccpr): {RUN} note\nphase: zzz -> yyy",
        ],
        check=True,
        env={**os.environ, "GIT_COMMITTER_DATE": git_time(5)},
    )
    engine_commit(project, RUN, "close", 50)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [(runtimeline.NO_PHASE, ms(0), ms(50))]


def test_a_final_phase_line_names_the_phase_when_it_is_the_only_one(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: only (final)")
    engine_commit(project, RUN, "close", 50)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [("only", ms(0), ms(50))]


def test_an_engine_commit_before_the_start_commit_is_outside_the_window(project):
    engine_commit(project, RUN, "gate-pass", -10, "phase: zz -> yy")
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "close", 50)

    assert _segments(runtimeline.run_timeline(project, RUN)) == [(runtimeline.NO_PHASE, ms(0), ms(50))]


def test_an_engine_commit_after_the_close_commit_is_outside_the_window(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "close", 50)
    engine_commit(project, RUN, "gate-pass", 80, "phase: a -> b")

    assert _segments(runtimeline.run_timeline(project, RUN)) == [(runtimeline.NO_PHASE, ms(0), ms(50))]


def test_a_run_without_a_start_commit_is_refused(project):
    engine_commit(project, RUN, "close", 50)

    with pytest.raises(MeasureError, match=f"no start commit of run {RUN}"):
        runtimeline.run_timeline(project, RUN)


def test_a_run_without_a_close_or_abandon_commit_is_refused(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: a -> b")

    with pytest.raises(MeasureError, match=f"no close or abandon commit of run {RUN}"):
        runtimeline.run_timeline(project, RUN)


def test_a_close_commit_older_than_the_start_commit_is_refused(project):
    engine_commit(project, RUN, "start", 50)
    engine_commit(project, RUN, "close", 10)

    with pytest.raises(MeasureError, match="older than its start commit"):
        runtimeline.run_timeline(project, RUN)


def test_phase_changes_committed_in_the_same_second_keep_their_history_order(project):
    engine_commit(project, RUN, "start", 0)
    engine_commit(project, RUN, "gate-pass", 10, "phase: build -> review")
    engine_commit(project, RUN, "gate-pass", 10, "phase: review -> retro")
    engine_commit(project, RUN, "close", 100)

    timeline = runtimeline.run_timeline(project, RUN)

    assert _segments(timeline) == [
        ("build", ms(0), ms(10)),
        ("review", ms(10), ms(10)),
        ("retro", ms(10), ms(100)),
    ]


# -- the git configuration of the user does not change what is read ------------------------------------


def _config(project, key, value):
    subprocess.run(["git", "-C", str(project), "config", key, value], check=True)


def _a_run_with_a_start_and_a_close(project, *, close_body="recipe: change\nresult: done"):
    engine_commit(project, RUN, "start", 10)
    engine_commit(project, RUN, "close", 90, close_body)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("grep.patternType", "extended"),
        ("grep.patternType", "perl"),
        ("grep.extendedRegexp", "true"),
    ],
)
def test_a_grep_setting_that_reads_the_parentheses_of_the_subject_as_a_group_changes_nothing(project, key, value):
    _a_run_with_a_start_and_a_close(project)
    _config(project, key, value)

    timeline = runtimeline.run_timeline(project, RUN)

    assert (timeline.start_ms, timeline.end_ms) == (ms(10), ms(90))


@pytest.mark.parametrize("encoding_key", ["i18n.logOutputEncoding", "i18n.commitEncoding"])
def test_an_output_encoding_setting_does_not_garble_a_non_ascii_message(project, encoding_key):
    _a_run_with_a_start_and_a_close(project, close_body="recipe: change\nnote: café\nresult: done")
    _config(project, encoding_key, "ISO-8859-1")

    timeline = runtimeline.run_timeline(project, RUN)

    assert (timeline.start_ms, timeline.end_ms) == (ms(10), ms(90))


@pytest.mark.skipif(os.name == "nt", reason="the fake gpg is a shell script")
def test_a_signature_check_that_prints_into_the_log_changes_nothing(project, tmp_path):
    fake_gpg = tmp_path / "fake-gpg.sh"
    fake_gpg.write_text(
        "#!/bin/sh\n"
        'for argument in "$@"; do\n'
        '  if [ "$argument" = --verify ]; then\n'
        '    echo "gpg: Good signature from fake" >&2\n'
        '    echo "[GNUPG:] GOODSIG AAAA fake" >&2\n'
        '    echo "[GNUPG:] VALIDSIG AAAA 2026-01-01 1 0 4 0 1 8 00 AAAA" >&2\n'
        "    exit 0\n"
        "  fi\n"
        "done\n"
        "cat >/dev/null\n"
        'echo "[GNUPG:] SIG_CREATED D 1 8 00 1 AAAA" >&2\n'
        "printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nZmFrZQ==\\n-----END PGP SIGNATURE-----\\n'\n"
    )
    fake_gpg.chmod(0o755)
    _config(project, "gpg.program", str(fake_gpg))
    _config(project, "commit.gpgsign", "true")
    _a_run_with_a_start_and_a_close(project)
    _config(project, "log.showSignature", "true")

    timeline = runtimeline.run_timeline(project, RUN)

    assert (timeline.start_ms, timeline.end_ms) == (ms(10), ms(90))
