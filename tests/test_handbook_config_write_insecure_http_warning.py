from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _credentials_bullet():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("- A raw `token` in the answers is rejected.")
    end = text.index("\n- `config write` rewrites the whole file", start)
    return " ".join(text[start:end].split())


def test_the_handbook_says_config_write_prints_the_show_warning_and_its_json_key():
    bullet = _credentials_bullet()
    assert "prints the same unencrypted-token warning as `config show`" in bullet
    assert "(`insecure_http_warning` in `--json`, only when set)" in bullet


def test_the_handbook_says_a_dry_run_judges_the_credentials_in_the_answers():
    assert "a dry run judges the `youtrack_credentials` in the answers file" in _credentials_bullet()


def test_the_handbook_names_the_condition_of_the_warning():
    assert (
        "When the entry is plain http to a literal private IP with `allow_insecure_http: true`"
        in _credentials_bullet()
    )


def test_the_handbook_says_without_a_dry_run_the_credentials_file_after_the_write_is_judged():
    assert "otherwise the credentials file after the write is judged" in _credentials_bullet()
