"""Lists FreeCAD keeps in files of their own, like a pattern's spacings."""

import struct
import zipfile

from ycad.fcstd import read_file
from ycad.output import show_changes


def pattern(path, data: bytes) -> dict:
    """A file whose object keeps its spacings in a separate file."""
    xml = (
        '<Document><Objects><Object name="P" type="PartDesign::LinearPattern"/></Objects>'
        '<ObjectData><Object name="P"><Properties>'
        '<Property name="Spacings" type="App::PropertyFloatList">'
        '<FloatList file="Spacings"/></Property></Properties></Object></ObjectData></Document>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Document.xml", xml)
        z.writestr("Spacings", data)
    return read_file(str(path))


def test_list_in_its_own_file_shows_its_items(capsys, tmp_path):
    for code in "fd":  # FreeCAD writes single or double precision
        old = pattern(tmp_path / "a", struct.pack(f"<I2{code}", 2, 10, 12.5))
        new = pattern(tmp_path / "b", struct.pack(f"<I2{code}", 2, 10, 14.5))
        show_changes(old, new)
        printed = capsys.readouterr().out
        assert "[10, 12.5]" in printed
        assert "[10, 14.5]" in printed


def test_unreadable_list_is_still_reported(capsys, tmp_path):
    show_changes(pattern(tmp_path / "a", b"?"), pattern(tmp_path / "b", b"!"))
    assert "Spacings: changed" in capsys.readouterr().out
