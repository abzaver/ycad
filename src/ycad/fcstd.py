"""Opening a .FCStd file: zip -> Document.xml -> objects, their properties,
and FreeCAD's model tree (which object sits inside which).
"""

import io
import re
import struct
import xml.etree.ElementTree as ET
import zipfile

from ycad.raw import DOCUMENT, HIDDEN_ON_DOCUMENT, read_raw
from ycad.sketch import read_constraints, read_shapes
from ycad.values import (
    UNITS_BY_TYPE,
    read_cells,
    read_enum,
    read_formulas,
    read_placement,
    read_value,
)

# Computed 3D results (stored in separate .brp files), and spreadsheet
# column widths / row heights: layout, not the design recipe.
SKIPPED_TYPES = {
    "Part::PropertyPartShape",
    "Spreadsheet::PropertyColumnWidths",
    "Spreadsheet::PropertyRowHeights",
}


# Settings FreeCAD changes on its own (AttacherEngine flipped from
# "Engine 3D" to "Engine Plane" on a re-save), or display-only settings
# (Visibility = the eye icon). Neither changes the design.
SKIPPED_NAMES = {"Visibility", "AttacherEngine"}


# Properties that hold "what goes inside me", like FreeCAD's model tree.
CONTAINER_PROPS = {"Group", "OriginFeatures", "Origin"}


# The list-type ones: their item count is noise, the tree shows the items.
LIST_CONTAINERS = {"Group", "OriginFeatures"}


class YcadError(Exception):
    """A problem to tell the user in one plain line (no Python traceback)."""


# Lists FreeCAD keeps in a file of their own, and how many numbers make one item.
LIST_FILES = {"FloatList": 1, "VectorList": 3, "PlacementList": 7}


def unpack_lists(root: ET.Element, z: zipfile.ZipFile) -> None:
    """Put lists stored in separate files back into the XML, item by item.

    Such a file is a count, then that many items as plain numbers (single or
    double precision). One that doesn't fit is left alone: its checksum still
    shows that it changed.
    """
    for kind, size in LIST_FILES.items():
        for tag in root.iter(kind):
            name = tag.get("file")
            if not name or name not in z.namelist():
                continue
            data = z.read(name)
            if len(data) < 4:
                continue
            total = struct.unpack_from("<I", data)[0] * size
            code = {4 + 4 * total: "f", 4 + 8 * total: "d"}.get(len(data))
            if not total or code is None:
                continue
            numbers = struct.unpack_from(f"<{total}{code}", data, 4)
            for i in range(0, total, size):
                item = [
                    f"{n:.7g}" if code == "f" else str(n) for n in numbers[i:][:size]
                ]
                if size == 1:
                    ET.SubElement(tag, "Item", value=item[0])
                else:
                    ET.SubElement(tag, "Item", {f"n{k}": n for k, n in enumerate(item)})


def load_objects(
    path: str | io.BytesIO, name: str = ""
) -> tuple[list[ET.Element], dict]:
    """Open a .FCStd file (a path or an in-memory file) and return its objects,
    plus a checksum for each of the other files inside the archive.

    Raises YcadError with a plain explanation if it isn't a usable FreeCAD file.
    """
    name = name or (path if isinstance(path, str) else "file")
    try:
        with zipfile.ZipFile(path) as z:
            source = z.read("Document.xml")
            files = {i.filename: f"{i.CRC:08x}" for i in z.infolist()}
            root = ET.fromstring(source)
            unpack_lists(root, z)
    except FileNotFoundError:
        raise YcadError(f"{name}: no such file") from None
    except IsADirectoryError:
        raise YcadError(f"{name}: is a folder, not a .FCStd file") from None
    except zipfile.BadZipFile:
        raise YcadError(
            f"{name}: not a FreeCAD file (it isn't a zip archive; empty or cut short?)"
        ) from None
    except KeyError:
        raise YcadError(
            f"{name}: not a FreeCAD file (no Document.xml inside)"
        ) from None
    except ET.ParseError as error:
        raise YcadError(f"{name}: Document.xml is damaged ({error})") from None
    # Document.xml lists every object twice: names only in <Objects>, then
    # the real data in <ObjectData>. Only the data matters.
    data = root.find("ObjectData")
    objects = [] if data is None else data.findall("Object")
    # Each object's type (Pad, Pocket, Sketch...) is only written in the
    # names-only list, so copy it onto the data objects.
    listing = root.find("Objects")
    names_only = [] if listing is None else listing.findall("Object")
    types = {o.get("name"): o.get("type", "") for o in names_only}
    for obj in objects:
        obj.set("type", types.get(obj.get("name"), "") or obj.get("type", ""))
    # The file's own settings (author, license, units...) are stored like an
    # object's: treat them as one more object, first in the tree.
    settings = root.find("Properties")
    if settings is not None:
        document = ET.Element("Object", name=DOCUMENT, type="App::Document")
        document.append(settings)
        objects = [document, *objects]
    return objects, files


# Properties listed item by item instead (see read_shapes / read_constraints),
# so their raw counts would only repeat what's shown.
LISTED_ELSEWHERE = {
    ("Geometry", "Part::PropertyGeometryList"),
    ("Constraints", "Sketcher::PropertyConstraintList"),
}


def read_properties(objects: list[ET.Element]) -> dict:
    """Read every property of every object.

    Returns e.g. {"Pad": {"Length": ("10.0", "mm"), "Reversed": ("false", "")}}.
    """
    return {
        name: {key: value for part in parts.values() for key, value in part.items()}
        for name, parts in read_parts(objects).items()
    }


def read_parts(objects: list[ET.Element]) -> dict:
    """The same, but still grouped by the property each value came from.

    One property can give several values: {"Placement": {"Placement x": ...}}.
    """
    found = {}
    for obj in objects:
        kind = type_name(obj.get("type", ""))
        found[obj.get("name", "")] = {
            prop.get("name", ""): read_property(prop, kind)
            for prop in obj.findall("Properties/Property")
        }
    return found


def read_property(prop: ET.Element, kind: str) -> dict:
    """One property's readable values, or {} if it is skipped or listed elsewhere."""
    name = prop.get("name", "")
    ptype = prop.get("type", "")  # "" if missing, so it is always text
    skip = name in SKIPPED_NAMES or name in LIST_CONTAINERS
    if kind == "Document" and name in HIDDEN_ON_DOCUMENT:
        return {}
    if ptype in SKIPPED_TYPES or (name, ptype) in LISTED_ELSEWHERE or skip:
        return {}
    tag = prop.find("*")  # "*" = its first child tag
    if tag is not None and tag.tag == "PropertyPlacement":
        return read_placement(name, tag)
    if tag is not None and tag.tag == "ExpressionEngine":
        return read_formulas(tag)
    if tag is not None and tag.tag == "Cells":
        return read_cells(tag)
    if tag is not None and ptype == "App::PropertyEnumeration":
        return {name: (read_enum(prop, kind, name), "")}
    return {name: (read_value(tag), UNITS_BY_TYPE.get(ptype, ""))}


def read_tree(objects: list[ET.Element]) -> dict:
    """Work out FreeCAD's model tree: which object sits inside which.

    Returns {parent: [children]} in build order. The key "" holds the
    top-level objects. A Pad or Pocket holds the sketch it is built from
    (its Profile), just like in FreeCAD's tree panel.
    """
    names = [obj.get("name", "") for obj in objects]
    parent = {}
    for obj in objects:
        for prop in obj.findall("Properties/Property"):
            tag = prop.find("*")
            if tag is None:
                continue
            links = [tag.get("value")] + [x.get("value") for x in tag.iter("Link")]
            links = [link for link in links if link]  # drop None and ""
            if prop.get("name") in CONTAINER_PROPS:
                for link in links:
                    parent.setdefault(link, obj.get("name", ""))
            elif prop.get("name") == "Profile" and links:
                # The sketch moves under the feature built from it.
                parent[links[0]] = obj.get("name", "")
    tree = {name: [] for name in [*names, ""]}
    for name in names:  # build order = the order objects appear in the file
        tree[parent.get(name, "") if parent.get(name) in tree else ""].append(name)
    return tree


def read_file(path: str | io.BytesIO, name: str = "") -> dict:
    """Read everything ycad compares from a .FCStd file."""
    objects, files = load_objects(path, name)
    return read_model(objects, files)


def read_model(objects: list[ET.Element], files: dict | None = None) -> dict:
    """Combine properties, shapes, constraints and the tree into one model."""
    return {
        "props": read_properties(objects),
        "parts": read_parts(objects),
        "raw": read_raw(objects, files),
        "shapes": read_shapes(objects),
        "constraints": read_constraints(objects),
        "tree": read_tree(objects),
        "types": {o.get("name", ""): type_name(o.get("type", "")) for o in objects},
    }


def type_name(kind: str) -> str:
    """'PartDesign::Pad' -> 'Pad', 'Sketcher::SketchObject' -> 'Sketch'."""
    short = kind.split("::")[-1]
    if short.endswith("Object") and short != "Object":
        short = short[: -len("Object")]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", short)
