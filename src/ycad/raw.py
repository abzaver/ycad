"""The safety net: every property exactly as the file stores it.

The rest of ycad turns values into readable text, and can only do that for
what it knows. This module keeps the stored form too, so a change that has
no readable text yet is still reported instead of silently dropped.
"""

import xml.etree.ElementTree as ET

from ycad.values import ftm

# Left out on purpose, with the reason that is counted in the output's last
# line. By property type...
HIDDEN_TYPES = {
    "Part::PropertyPartShape": "computed shapes",
    "Spreadsheet::PropertyColumnWidths": "sheet layout",
    "Spreadsheet::PropertyRowHeights": "sheet layout",
}


# ...and by property name.
HIDDEN_NAMES = {
    "Visibility": "visibility",
    "AttacherEngine": "FreeCAD's own bookkeeping",
    # Copies of edges from other features: they follow those features.
    # Which edges are borrowed is ExternalGeometry, and that is compared.
    "ExternalGeo": "computed shapes",
}


# The file's own settings are read as an object with this name.
DOCUMENT = "(document)"


# What FreeCAD stamps on the file at every save.
HIDDEN_ON_DOCUMENT = {
    name: "save dates and ids"
    for name in ("LastModifiedDate", "LastModifiedBy", "CreationDate", "Uid", "Id")
}


# Objects without a recipe: their shape came from outside (a STEP import),
# so it is the design itself, not a computed result.
IMPORTED_KINDS = {"Part::Feature"}


# Attributes FreeCAD rewrites on its own: name caches and file dates.
BOOKKEEPING = {"shadow", "stamp", "ElementMap", "HasherIndex", "SaveHasher"}


# Written to every constraint since FreeCAD 26.3, even when nothing uses them.
# With these values they mean the same as an older file without them.
NEW_DEFAULTS = {"MetaData": "", "Orientation": "0"}


TOO_SMALL = "differences too small to show (see --decimals)"


def exact(value: str) -> str:
    """One stored value, with -0.0 and 0.0 (or 10 and 10.0) written the same."""
    try:
        return repr(float(value) + 0.0)
    except ValueError:
        return value


def is_bookkeeping(tag: ET.Element, attr: str) -> bool:
    """True for values that follow from others, so they are never a change."""
    if attr in ("count", "Count") and len(tag):  # its items are compared
        return True
    if tag.tag == "Constrain" and NEW_DEFAULTS.get(attr) == tag.get(attr):
        return True
    return attr in BOOKKEEPING


def stored_form(tag: ET.Element, files: dict) -> list[tuple[str, str, str]]:
    """Everything inside a property, as (tag, attribute, value).

    A value kept in a separate file of the archive is stood for by that
    file's checksum: its name says nothing about its content.
    """
    form = []
    for part in tag.iter():
        if part is tag or part.tag == "ElementMap2":  # name cache of a shape
            continue
        form.append((part.tag, "", (part.text or "").strip()))
        for attr, value in part.attrib.items():
            if not is_bookkeeping(part, attr):
                shown = files.get(value, value) if attr == "file" else value
                form.append((part.tag, attr, shown))
    return form


def read_raw(objects: list[ET.Element], files: dict | None = None) -> dict:
    """Read the stored form of every property of every object.

    Returns {"Pad": {"Length": {"form": [...], "hidden": None}}}, where hidden
    is the reason a change is left out, or None. An object's own type and
    extensions are included, under names no FreeCAD property can have.
    """
    files = files or {}
    found = {}
    for obj in objects:
        kind = obj.get("type", "")
        props = {"(type)": {"form": [("type", "", kind)], "hidden": None}}
        extensions = obj.find("Extensions")
        if extensions is not None:
            form = stored_form(extensions, files)
            props["(extensions)"] = {"form": form, "hidden": None}
        for prop in obj.findall("Properties/Property"):
            name, ptype = prop.get("name", ""), prop.get("type", "")
            hidden = HIDDEN_NAMES.get(name) or HIDDEN_TYPES.get(ptype)
            if kind == "App::Document":
                hidden = HIDDEN_ON_DOCUMENT.get(name)
            if name == "Shape" and kind in IMPORTED_KINDS:
                hidden = None
            props[name] = {"form": stored_form(prop, files), "hidden": hidden}
        found[obj.get("name", "")] = props
    return found


def is_same(old: dict | None, new: dict | None) -> bool:
    """True when both versions store exactly the same thing."""
    if old is None or new is None:
        return old is new
    return [(t, a, exact(v)) for t, a, v in old["form"]] == [
        (t, a, exact(v)) for t, a, v in new["form"]
    ]


def looks_same(old: dict | None, new: dict | None) -> bool:
    """True when they differ, but not in the decimals that are shown."""
    if old is None or new is None:
        return False
    return [(t, a, ftm(v)) for t, a, v in old["form"]] == [
        (t, a, ftm(v)) for t, a, v in new["form"]
    ]
