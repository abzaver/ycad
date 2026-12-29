"""The rule behind every diff: a change is shown, or at least counted.

Instead of listing the cases we thought of, these tests change every kind
of value a real file holds, one at a time, and expect output each time.
"""

import copy
import xml.etree.ElementTree as ET
import zipfile

import pytest
from helpers import FIXTURES, NICHE, diff_niche, make_doc, obj, tag_of

from ycad.fcstd import load_objects, read_file, read_model
from ycad.output import ARROW, show_changes
from ycad.raw import is_bookkeeping


def different(value: str) -> str:
    """Some other value of the same sort."""
    if value in ("true", "false"):
        return "false" if value == "true" else "true"
    try:
        return str(float(value) + 1)
    except ValueError:
        return value + "_changed"


def every_kind_of_value(objects: list[ET.Element]) -> dict:
    """One example of each (property type, name, tag, attribute) in the file."""
    found = {}
    for o, element in enumerate(objects):
        for p, prop in enumerate(element.findall("Properties/Property")):
            for t, tag in enumerate(prop.iter()):
                if t == 0 or tag.tag == "ElementMap2":  # prop itself; a name cache
                    continue
                for attr in tag.attrib:
                    if not is_bookkeeping(tag, attr):
                        kind = (prop.get("type"), prop.get("name"), tag.tag, attr)
                        found.setdefault(kind, (o, p, t, attr))
    return found


@pytest.mark.parametrize("fixture", ["bracket-v1.FCStd", "bracket-v3-niche.FCStd"])
def test_no_change_goes_unmentioned(capsys, fixture):
    objects, files = load_objects(str(FIXTURES / fixture))
    old = read_model(objects, files)
    silent = []
    kinds = every_kind_of_value(objects)
    for kind, (o, p, t, attr) in kinds.items():
        edited = list(objects)
        edited[o] = copy.deepcopy(objects[o])
        tag = list(edited[o].findall("Properties/Property")[p].iter())[t]
        tag.set(attr, different(tag.get(attr, "")))
        show_changes(old, read_model(edited, files))
        if not capsys.readouterr().out:
            silent.append(kind)
    assert len(kinds) > 100, "the fixture should hold many kinds of values"
    assert not silent


def test_unknown_property_is_reported(capsys):
    def doc(value: str) -> dict:
        prop = (
            '<Property name="Strange" type="My::PropertyStrange">'
            f'<Strange count="1"><Deep><Item odd="{value}"/></Deep></Strange></Property>'
        )
        return read_model(make_doc(obj("Thing", "Thing", prop)))

    show_changes(doc("a"), doc("b"))
    assert "Strange: changed, but ycad can't show how" in capsys.readouterr().out


def constraints_with(orientation: str):
    def edit(data):
        for c in tag_of(data, "Sketch001", "Constraints").findall("Constrain"):
            c.set("MetaData", "")
            c.set("Orientation", orientation)

    return edit


def test_newer_file_format_is_not_a_change(capsys):
    # FreeCAD 26.3 adds both to every constraint when it saves an older file.
    assert diff_niche(capsys, constraints_with("0")) == ""
    assert "Constraints: changed" in diff_niche(capsys, constraints_with("1"))


def test_reordered_features_are_reported(capsys):
    def edit(data):
        group = tag_of(data, "Body", "Group")
        first = group[0]
        group.remove(first)
        group.append(first)

    printed = diff_niche(capsys, edit)
    assert "    Group: order: " in printed
    assert f" {ARROW} " in printed


def test_moving_between_groups_is_reported(capsys):
    def doc(first: str, second: str) -> dict:
        def group(name: str, items: str) -> str:
            links = "".join(f'<Link value="{i}"/>' for i in items.split())
            prop = '<Property name="Group" type="App::PropertyLinkList">'
            return obj(name, name, f"{prop}<LinkList>{links}</LinkList></Property>")

        return read_model(
            make_doc(group("A", first), group("B", second), obj("C", "C"))
        )

    show_changes(doc("C", ""), doc("", "C"))
    assert capsys.readouterr().out == (
        "A\n    Group: moved out: C\n\nB\n    Group: moved in: C\n"
    )


def test_document_settings_are_compared(capsys):
    def doc(**settings: str) -> dict:
        element = ET.Element("Object", name="(document)", type="App::Document")
        props = ET.SubElement(element, "Properties")
        for name, value in settings.items():
            prop = ET.SubElement(
                props, "Property", name=name, type="App::PropertyString"
            )
            ET.SubElement(prop, "String", value=value)
        return read_model([element])

    old = doc(Label="bracket", License="", LastModifiedDate="Monday")
    show_changes(old, doc(Label="bracket", License="MIT", LastModifiedDate="Tuesday"))
    printed = capsys.readouterr().out
    assert printed.startswith("bracket [Document]\n    License: ")
    assert "Not shown: save dates and ids: 1." in printed


def with_shape(path, kind: str, content: str) -> dict:
    """A one-object file whose shape is kept in a separate file, as FreeCAD does."""
    xml = (
        f'<Document><Objects><Object name="Part" type="{kind}"/></Objects><ObjectData>'
        + obj(
            "Part",
            "Part",
            '<Property name="Shape" type="Part::PropertyPartShape">'
            '<Part file="Part.Shape.brp"/></Property>',
        )
        + "</ObjectData></Document>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Document.xml", xml)
        z.writestr("Part.Shape.brp", content)
    return read_file(str(path))


def test_imported_shape_is_reported(capsys, tmp_path):
    old = with_shape(tmp_path / "old.FCStd", "Part::Feature", "one")
    new = with_shape(tmp_path / "new.FCStd", "Part::Feature", "two")
    show_changes(old, new)
    assert "Shape: changed, but" in capsys.readouterr().out


def test_many_imported_shapes_share_a_line(capsys):
    def board(content: str) -> dict:
        shape = '<Property name="Shape" type="Part::PropertyPartShape">'
        parts = make_doc(
            *(
                obj(f"R{n}", f"R{n}", f'{shape}<Part file="{n}"/></Property>')
                for n in range(8)
            )
        )
        for part in parts:
            part.set("type", "Part::Feature")
        return read_model(parts, {str(n): f"{content}{n}" for n in range(8)})

    show_changes(board("a"), board("b"))
    assert capsys.readouterr().out == (
        "Imported shapes changed: 8 (R0, R1, R2, R3, R4...). Use --all to list them.\n"
    )
    show_changes(board("a"), board("b"), show_all=True)
    assert capsys.readouterr().out.count("Shape: changed") == 8


def test_computed_shape_is_only_counted(capsys, tmp_path):
    old = with_shape(tmp_path / "old.FCStd", "PartDesign::Pad", "one")
    new = with_shape(tmp_path / "new.FCStd", "PartDesign::Pad", "two")
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert printed == "Not shown: computed shapes: 1. Use --all to list them.\n"
    show_changes(old, new, show_all=True)
    assert "Shape: changed (computed shapes)" in capsys.readouterr().out


def test_tiny_change_is_counted(capsys):
    def edit(data):
        tag_of(data, "Pad", "Length2").set("value", "10.0001")

    old = tag_of(load_niche(), "Pad", "Length2").get("value")
    assert float(old or 0) == 10
    assert "differences too small to show (see --decimals): 1" in diff_niche(
        capsys, edit
    )


def load_niche() -> ET.Element:
    with zipfile.ZipFile(NICHE) as z:
        data = ET.fromstring(z.read("Document.xml")).find("ObjectData")
    assert data is not None
    return data
