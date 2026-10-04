"""Unit tests for the context-hook execution harness
(`ccpr.hooks.context_harness`).

Context hooks (SessionStart, UserPromptSubmit) are NOT guards: they
must never block the user, so `run_context_hook()` always returns exit
code 0 -- on any internal failure it degrades to a single warning
line instead of failing closed. See `ccpr.hooks.harness` for the
guard harness this deliberately does not share exit-code semantics
with.

Subprocess-level deadline coverage (a genuinely stalled stdin read or
a hung `build()`) lives in tests/test_hook_context_deadline.py, the
same split `ccpr.hooks.harness`'s own tests use (see
tests/test_hook_deadline.py) -- an in-memory `io.StringIO` double
can't reproduce a real blocking OS read.
"""

import io
import json

from ccpr.hooks.context_harness import ContextResult, run_context_hook


def _stdin(obj_or_text):
    text = obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text)
    return io.StringIO(text)


def test_normal_text_is_printed_and_exit_code_is_zero():
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text=f"[ccpr] hello {payload['session_id']}")

    exit_code = run_context_hook(
        build, name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout
    )

    assert exit_code == 0
    assert stdout.getvalue().strip() == "[ccpr] hello abc"


def test_plain_string_return_is_accepted_like_a_contextresult():
    stdout = io.StringIO()

    exit_code = run_context_hook(
        lambda payload: "[ccpr] plain string", name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout
    )

    assert exit_code == 0
    assert stdout.getvalue().strip() == "[ccpr] plain string"


def test_empty_text_prints_nothing_but_still_exits_zero():
    stdout = io.StringIO()

    exit_code = run_context_hook(
        lambda payload: ContextResult(text=""), name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout
    )

    assert exit_code == 0
    assert stdout.getvalue() == ""


def test_build_exception_degrades_to_a_warning_line_and_exit_zero():
    stdout = io.StringIO()

    def build(payload):
        raise RuntimeError("boom")

    exit_code = run_context_hook(build, name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout)

    assert exit_code == 0
    assert stdout.getvalue().strip() == "[ccpr] fixture unavailable: unhandled RuntimeError: boom"


def test_degrade_to_stderr_keeps_stdout_empty_on_failure():
    stdout, stderr = io.StringIO(), io.StringIO()

    def build(payload):
        raise RuntimeError("boom")

    exit_code = run_context_hook(
        build, name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout, stderr=stderr, degrade_to_stderr=True
    )

    assert exit_code == 0
    assert stdout.getvalue() == ""
    assert stderr.getvalue().strip() == "[ccpr] fixture unavailable: unhandled RuntimeError: boom"


def test_broken_json_stdin_degrades_to_a_warning_line_and_exit_zero():
    stdout = io.StringIO()

    exit_code = run_context_hook(lambda payload: "unreachable", name="fixture", stdin=_stdin("not json"), stdout=stdout)

    assert exit_code == 0
    assert "unavailable" in stdout.getvalue()
    assert "invalid JSON" in stdout.getvalue()


def test_empty_stdin_degrades_to_a_warning_line_and_exit_zero():
    stdout = io.StringIO()

    exit_code = run_context_hook(lambda payload: "unreachable", name="fixture", stdin=_stdin(""), stdout=stdout)

    assert exit_code == 0
    assert "unavailable" in stdout.getvalue()


def test_missing_required_field_degrades_to_a_warning_line_and_exit_zero():
    stdout = io.StringIO()

    exit_code = run_context_hook(
        lambda payload: "unreachable",
        name="fixture",
        stdin=_stdin({}),
        stdout=stdout,
        required_fields={"session_id": str},
    )

    assert exit_code == 0
    assert "unavailable" in stdout.getvalue()
    assert "session_id" in stdout.getvalue()


def test_oversized_payload_degrades_to_a_warning_line_and_exit_zero():
    stdout = io.StringIO()
    huge = json.dumps({"session_id": "x" * 1000})

    exit_code = run_context_hook(
        lambda payload: "unreachable", name="fixture", stdin=_stdin(huge), stdout=stdout, max_payload_bytes=10
    )

    assert exit_code == 0
    assert "unavailable" in stdout.getvalue()


def test_non_contextresult_non_str_return_degrades_to_a_warning_line():
    stdout = io.StringIO()

    exit_code = run_context_hook(lambda payload: 42, name="fixture", stdin=_stdin({"session_id": "abc"}), stdout=stdout)

    assert exit_code == 0
    assert "unavailable" in stdout.getvalue()


def test_env_updates_are_appended_to_claude_env_file_as_export_lines(tmp_path):
    env_file = tmp_path / "env.sh"
    env_file.write_text("# pre-existing\n", encoding="utf-8")
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", env_updates={"CCPR_SESSION_ID": payload["session_id"]})

    exit_code = run_context_hook(
        build,
        name="fixture",
        stdin=_stdin({"session_id": "sess-123"}),
        stdout=stdout,
        env={"CLAUDE_ENV_FILE": str(env_file)},
    )

    assert exit_code == 0
    content = env_file.read_text(encoding="utf-8")
    assert content == "# pre-existing\nexport CCPR_SESSION_ID=sess-123\n"


def test_env_updates_are_skipped_when_claude_env_file_is_not_set():
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", env_updates={"CCPR_SESSION_ID": "sess-123"})

    # No exception, no env writing -- just proceeds without it.
    exit_code = run_context_hook(build, name="fixture", stdin=_stdin({"session_id": "sess-123"}), stdout=stdout, env={})

    assert exit_code == 0
    assert stdout.getvalue().strip() == "[ccpr] ok"


def test_a_failing_env_file_write_still_prints_text_and_exits_zero(tmp_path):
    stdout = io.StringIO()
    unwritable_dir_as_file = tmp_path / "not-a-dir-env-file" / "env.sh"  # parent dir doesn't exist

    def build(payload):
        return ContextResult(text="[ccpr] ok despite env failure", env_updates={"X": "1"})

    exit_code = run_context_hook(
        build,
        name="fixture",
        stdin=_stdin({"session_id": "sess-123"}),
        stdout=stdout,
        env={"CLAUDE_ENV_FILE": str(unwritable_dir_as_file)},
    )

    assert exit_code == 0
    assert "[ccpr] ok despite env failure" in stdout.getvalue()


def test_env_updates_reject_an_unsafe_variable_name_but_still_print_text(tmp_path):
    """`env_updates` is currently only ever populated by one caller
    with one fixed literal key ("CCPR_SESSION_ID"), but the name isn't
    otherwise validated -- defense in depth against a future caller
    building it from something less fixed. An unsafe name (shell
    metacharacters, not a valid identifier) must not reach the export
    line unescaped; the whole write is skipped rather than partially
    applied, same "best-effort, never costs the text" contract as any
    other env-file failure.
    """
    env_file = tmp_path / "env.sh"
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", env_updates={"NOT VALID; rm -rf /": "x"})

    exit_code = run_context_hook(
        build, name="fixture", stdin=_stdin({"session_id": "sess-123"}), stdout=stdout, env={"CLAUDE_ENV_FILE": str(env_file)}
    )

    assert exit_code == 0
    assert "[ccpr] ok" in stdout.getvalue()
    assert not env_file.exists() or "rm -rf" not in env_file.read_text(encoding="utf-8")


def test_env_updates_reject_a_trailing_newline_variable_name(tmp_path):
    """Pentest LOW-003 (IC-58): Python's `$` matches just before a
    single trailing "\\n" at the end of a string, so a naive
    `^[A-Za-z_][A-Za-z0-9_]*$` shape check let "CCPR_SESSION_ID\\n"
    through even though it isn't the exact identifier shape the check
    claims to enforce -- the embedded newline would otherwise land
    mid-line in the exported `export NAME=value` text. Same
    fail-closed contract as an unsafe name: the whole write is
    skipped, never partially applied.
    """
    env_file = tmp_path / "env.sh"
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", env_updates={"CCPR_SESSION_ID\n": "x"})

    exit_code = run_context_hook(
        build, name="fixture", stdin=_stdin({"session_id": "sess-123"}), stdout=stdout, env={"CLAUDE_ENV_FILE": str(env_file)}
    )

    assert exit_code == 0
    assert "[ccpr] ok" in stdout.getvalue()
    assert not env_file.exists()


def test_env_updates_never_follow_a_symlinked_claude_env_file(tmp_path):
    real_target = tmp_path / "real-target.sh"
    real_target.write_text("# should stay untouched\n", encoding="utf-8")
    env_file_link = tmp_path / "env.sh"
    env_file_link.symlink_to(real_target)
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", env_updates={"CCPR_SESSION_ID": "sess-123"})

    exit_code = run_context_hook(
        build,
        name="fixture",
        stdin=_stdin({"session_id": "sess-123"}),
        stdout=stdout,
        env={"CLAUDE_ENV_FILE": str(env_file_link)},
    )

    assert exit_code == 0
    assert "[ccpr] ok" in stdout.getvalue()
    assert real_target.read_text(encoding="utf-8") == "# should stay untouched\n"


def test_path_prepend_is_appended_to_claude_env_file_as_a_quoted_path_export(tmp_path):
    env_file = tmp_path / "env.sh"
    stdout = io.StringIO()
    odd_dir = "/opt/my tools/it's/bin"

    def build(payload):
        return ContextResult(text="[ccpr] ok", path_prepend=(odd_dir,))

    exit_code = run_context_hook(
        build,
        name="fixture",
        stdin=_stdin({"session_id": "sess-123"}),
        stdout=stdout,
        env={"CLAUDE_ENV_FILE": str(env_file)},
    )

    assert exit_code == 0
    assert env_file.read_text(encoding="utf-8") == "export PATH='/opt/my tools/it'\"'\"'s/bin':\"$PATH\"\n"
    assert stdout.getvalue().strip() == "[ccpr] ok"


def test_path_prepend_is_skipped_when_claude_env_file_is_not_set():
    stdout = io.StringIO()

    def build(payload):
        return ContextResult(text="[ccpr] ok", path_prepend=("/x/bin",))

    exit_code = run_context_hook(build, name="fixture", stdin=_stdin({"session_id": "s"}), stdout=stdout, env={})

    assert exit_code == 0
    assert stdout.getvalue().strip() == "[ccpr] ok"
