"""A new sketch is summed up when it is long."""

from helpers import FIXTURES, LINE, make_sketch_with

from ycad.fcstd import read_file, read_model
from ycad.output import show_changes


def test_long_new_sketch_is_summed_up(capsys):
    sketch = make_sketch_with(*[LINE.format(x=n) for n in range(1, 21)])
    show_changes(read_model([]), read_model(sketch))
    printed = capsys.readouterr().out
    assert "+ Line × 20" in printed
    assert "Line 7" not in printed
    show_changes(read_model([]), read_model(sketch), show_all=True)
    assert "+ Line 7: from" in capsys.readouterr().out


def test_dimensions_of_a_long_new_sketch_are_kept(capsys):
    show_changes(read_model([]), read_file(str(FIXTURES / "bracket-v3-niche.FCStd")))
    assert "Radius (Circle 1): 6.5 mm" in capsys.readouterr().out
