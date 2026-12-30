"""Spreadsheets: a row is followed by its alias or text, not by its number."""

from helpers import make_doc, obj

from ycad.fcstd import read_model
from ycad.output import show_changes

ROWS = ["Width | 10 | w", "Holes", "Depth | 5 | d", "Height | 7 | h"]


def sheet(rows: list[str]) -> dict:
    """A sheet from "text | value | alias" rows."""
    cells = ""
    for n, row in enumerate(rows, start=1):
        text, *rest = row.split(" | ")
        cells += f'<Cell address="A{n}" content="{text}"/>'
        if rest:
            cells += f'<Cell address="B{n}" content="{rest[0]}" alias="{rest[1]}"/>'
    prop = '<Property name="cells" type="Spreadsheet::PropertySheet">'
    return read_model(
        make_doc(obj("Params", "Params", f"{prop}<Cells>{cells}</Cells></Property>"))
    )


def diff(capsys, rows: list[str]) -> str:
    show_changes(sheet(ROWS), sheet(rows))
    text = capsys.readouterr().out
    for color in ("\033[31m", "\033[32m", "\033[0m"):
        text = text.replace(color, "")
    return text


def test_deleted_row_is_the_only_change(capsys):
    printed = diff(capsys, [ROWS[0], *ROWS[2:]])
    assert printed == "Params\n    Old cell A2: Holes → (none)\n"


def test_inserted_row_is_the_only_change(capsys):
    printed = diff(capsys, [ROWS[0], "Angle | 45 | a", *ROWS[1:]])
    assert printed.splitlines()[1:] == [
        "    Cell A2 (a): (none) → Angle",
        "    Cell B2 (a): (none) → 45",
    ]


def test_value_changed_in_a_row_that_moved(capsys):
    printed = diff(capsys, ["Holes", "Depth | 6 | d", "Height | 7 | h", ROWS[0]])
    assert printed == "Params\n    Cell B2 (d): 5 → 6\n"


def test_no_row_is_lost_when_places_are_swapped(capsys):
    # Depth takes the place of Holes, and Holes' own text is gone.
    printed = diff(capsys, [ROWS[0], ROWS[2], "Notes", ROWS[3]])
    assert "Holes → (none)" in printed
    assert "(none) → Notes" in printed


def test_edited_text_stays_one_change(capsys):
    printed = diff(capsys, [ROWS[0], "Bores", *ROWS[2:]])
    assert printed == "Params\n    Cell A2: Holes → Bores\n"


def test_cells_come_in_reading_order(capsys):
    rows = [f"text {n}" for n in range(1, 12)]
    show_changes(sheet(rows), sheet([row.upper() for row in rows]))
    printed = capsys.readouterr().out.splitlines()[1:]
    assert [line.split(":")[0].strip() for line in printed] == [
        f"Cell A{n}" for n in range(1, 12)
    ]


def test_note_is_named_after_its_row(capsys):
    printed = diff(capsys, ["Breadth | 10 | w", *ROWS[1:]])
    assert printed == "Params\n    Cell A1 (w): Width → Breadth\n"


def test_moved_row_is_counted(capsys):
    printed = diff(capsys, [*ROWS[2:], *ROWS[:2]])
    assert printed == (
        "Not shown: spreadsheet rows that only moved: 1. Use --all to list them.\n"
    )
