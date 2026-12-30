"""Lining up two versions of a spreadsheet, so that inserting or deleting a
row doesn't make every row below it look changed.
"""

import re
from difflib import SequenceMatcher

CELL = re.compile(r"Cell ([A-Z]+)(\d+)( \(.*\))?$")


def reading_order(key: str) -> tuple:
    """Sort properties by name, but cells as you read them: A2 before A10."""
    if cell := CELL.match(key.replace("Old cell", "Cell")):
        return (key.split(" ")[0], int(cell[2]), len(cell[1]), cell[1])
    return (key, 0, 0, "")


def with_row_name(key: str, props: dict) -> str:
    """Say which dimension a cell without an alias belongs to.

    A note next to a value has only an address: "Cell C10" becomes
    "Cell C10 (Pin_D_Small)" when that is the one alias in its row.
    """
    cell = CELL.match(key)
    if not cell or cell[3]:
        return key
    aliases = [
        other[3]
        for other in map(CELL.match, props)
        if other and other[2] == cell[2] and other[3]
    ]
    return key + aliases[0] if len(aliases) == 1 else key


def rows_of(props: dict) -> dict[int, tuple]:
    """What identifies each row: its aliases, or its text if it has none."""
    aliases: dict[int, list] = {}
    texts: dict[int, list] = {}
    for key, (content, _) in props.items():
        if cell := CELL.match(key):
            row = int(cell[2])
            texts.setdefault(row, []).append((cell[1], content))
            if cell[3]:
                aliases.setdefault(row, []).append((cell[1], cell[3]))
    return {r: tuple(aliases.get(r) or texts[r]) for r in sorted(texts)}


def line_up(before: dict, after: dict) -> dict:
    """Return `before` with its cells renamed to where their rows are now.

    A row that is gone keeps its number, marked "Old", as another row may
    have taken its place.
    """
    old_rows, new_rows = rows_of(before), rows_of(after)
    if not old_rows or old_rows == new_rows:
        return before
    old_numbers, new_numbers = list(old_rows), list(new_rows)
    moved = {}
    matcher = SequenceMatcher(
        None, list(old_rows.values()), list(new_rows.values()), autojunk=False
    )
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        # Rows edited in place have no equal text, but as many of them stand
        # between the same neighbours: pair those one by one.
        if kind == "equal" or i2 - i1 == j2 - j1:
            moved |= zip(old_numbers[i1:i2], new_numbers[j1:j2], strict=True)
    # An alias names its row wherever it went.
    by_alias = {row: n for n, row in new_rows.items() if row[0][1].startswith(" (")}
    named = {n: by_alias[row] for n, row in old_rows.items() if row in by_alias}
    # Two rows must never land on the same number, or one would be lost.
    taken = set(named.values())
    moved = {n: new for n, new in moved.items() if new not in taken} | named
    result = {}
    for key, value in before.items():
        if cell := CELL.match(key):
            row = moved.get(int(cell[2]))
            where = f"{cell[1]}{row or cell[2]}{cell[3] or ''}"
            key = f"Cell {where}" if row else f"Old cell {where}"
        result[key] = value
    return result
