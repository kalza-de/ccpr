"""`find_block` of tests/_text_pins.py: a pin names the start of a block's first line, not the whole line."""

from _text_pins import find_block


def test_a_block_is_found_by_the_start_of_its_first_line(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "| `alpha` | The first column and a long description that may be reworded later. |\n"
        "| `beta` | Another row. |\n",
        encoding="utf-8",
    )

    block = find_block(doc, "| `alpha` | The first column")

    assert block == "| `alpha` | The first column and a long description that may be reworded later. |"


def test_the_nth_line_with_that_start_is_taken(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("| `row` | one |\n| `row` | two |\n", encoding="utf-8")

    assert find_block(doc, "| `row`", 1) == "| `row` | two |"


def test_a_list_marker_is_not_part_of_the_start(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("- Item that starts here and goes on\n  and wraps.\n", encoding="utf-8")

    assert find_block(doc, "Item that starts") == "Item that starts here and goes on and wraps."
