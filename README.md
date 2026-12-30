# ycad

git diff for FreeCAD: see exactly what changed in a design, in plain language.

[![CI](https://github.com/carascoy/ycad/actions/workflows/ci.yml/badge.svg)](https://github.com/carascoy/ycad/actions/workflows/ci.yml)

A FreeCAD file (`.FCStd`) is a zip archive, so plain `git diff` can only tell you `Binary files differ`. ycad ("why-cad") opens both versions and shows what actually changed: features, dimensions, sketch shapes, formulas and materials, laid out like FreeCAD's own model tree.

![ycad showing what changed in a bracket](docs/demo.svg)

## Install

You need [uv](https://docs.astral.sh/uv/). It fetches the right Python by itself.

```bash
uv tool install git+https://github.com/carascoy/ycad
```

That installs `ycad` and `git-ycad`. Git finds `git-ycad` on its own, so `git ycad` works in any repository.

## Usage

| Command | What it does |
| --- | --- |
| `git ycad diff part.FCStd` | what changed since the last commit |
| `git ycad old.FCStd new.FCStd` | compare any two files |
| `git ycad diff --decimals 4 part.FCStd` | show more (or fewer) decimals this once |
| `git ycad diff --all part.FCStd` | also list what is normally only counted |
| `git config ycad.decimals 3` | save a decimals setting for this repo (add `--global` for every repo) |

### Plain `git diff`, between any two commits

Tell git once to use ycad for FreeCAD files:

```bash
git config --global diff.ycad.command "git-ycad driver"
echo "*.FCStd diff=ycad" >> .gitattributes
```

Then git picks the versions, and ycad shows them:

| Command | What it compares |
| --- | --- |
| `git diff` | the last `git add` with the files on disk |
| `git diff --staged` | the last commit with what is staged |
| `git diff v1 v2 -- part.FCStd` | any two commits, tags or branches |
| `git show --ext-diff <commit>` | what one commit changed |
| `git log -p --ext-diff part.FCStd` | the whole history of a design |

To list what is normally only counted, put the setting before the command: `git -c ycad.all=true diff`.

`git show` and `git log` need `--ext-diff`: git leaves outside tools off there by default.

Numbers show 2 decimals by default, like FreeCAD's display.

**Tip:** FreeCAD writes a `.FCBak` backup next to every file it saves. Add `*.FCBak` to your `.gitignore`.

## What it shows

- **The model tree, in build order.** Each Pad or Pocket holds the sketch it was built from, inside its Body, the way FreeCAD's tree panel shows it. Only what changed is printed.
- **Your names**, with FreeCAD's type in brackets (`Base plate [Pad]`), and renames called out.
- **Every sketch shape by name.** Lines, arcs, circles, ellipses, B-splines and points, tracked by FreeCAD's permanent geometry ids, so deleting one shape doesn't rename the others.
- **Dimensions and constraints**, named by what they hold together: `Radius (Circle 1)` with `Value: 6.5 → 8 mm` under it, or `Coincident (Line 1 end, Line 2 start)`.
- **Formulas and spreadsheets.** `Length (formula): Params.plate_t`, `Cell B1 (plate_t): 12 mm → 14 mm`.
- **Readable values.** Dropdowns by name (`ThroughAll`, `M5x0.8`), materials by name (`Aluminum 6061-T6`), colours as hex, angles in degrees, links as the faces and edges they point at.
- **Rows, not row numbers.** Insert a spreadsheet row and only that row shows, not everything below it.
- **What new features are set to.** A new Fillet shows its radius and edges, a new Hole its thread.
- **Never silent.** A change ycad has no readable text for still gets a line (`Template: changed, but ycad can't show how`), and what is left out on purpose, like computed shapes, is counted at the end. `--all` lists it.
- **Short where it can be.** A long new sketch is summed up with its dimensions, and a re-exported board is one line, not a thousand. `--all` has the rest.
- **The file's own settings.** Author, license and unit system, under `[Document]`.
- **No noise.** Values are compared the way they're displayed, so `0.0` vs `-0.0` and settings FreeCAD flips on its own never show up.
- **New and deleted files work like git.** A file that isn't committed yet shows as all new, a deleted one as all removed.

## Tech stack

| | |
| --- | --- |
| **Language** | Python 3.14, standard library only (`zipfile`, `xml.etree`, `subprocess`), no dependencies |
| **Git integration** | a `git-ycad` command, which git runs as `git ycad` |
| **Tooling** | uv (packaging), Ruff (lint + format), Pyright (types), pytest |
| **CI** | GitHub Actions: lint, format check and tests on every push |
| **FreeCAD data** | dropdown lists, constraint types and material names taken from FreeCAD 1.1.4's source |

## How it fits together

```mermaid
flowchart LR
    A["git ycad diff part.FCStd"] --> B["cli.py<br/>last commit (git show)<br/>+ file on disk"]
    B --> C["fcstd.py<br/>unzip → Document.xml<br/>objects + model tree"]
    C --> D["values.py<br/>each value → readable text"]
    C --> E["sketch.py<br/>shapes + constraints"]
    D --> F["output.py<br/>compare + print the tree"]
    E --> F
```

An `.FCStd` file is a zip. Inside, `Document.xml` is the design recipe: every object, its properties, sketch geometry and constraints. The 3D shapes are stored separately and FreeCAD recomputes them, so ycad compares the recipe and ignores the shapes.

## Tests

```bash
uv sync
uv run pytest                                  # 89 tests
uv run ruff check . && uv run ruff format --check .
```

The tests cover the parts where a mistake would hide a real change: shapes and constraints, values and units, the tree output, the command and its settings, and broken input. Some run on a file saved by real FreeCAD 1.1.4 with uncommon features (a spreadsheet driving a formula, a threaded Hole, a Revolution, a suppressed Mirrored, a Fillet, an ellipse and a B-spline), edited in memory to check each kind of change. GitHub Actions runs lint, the format check and the tests on every push.

## Project layout

```
src/ycad/
    cli.py            the git ycad command, settings, error messages
    fcstd.py          opens a .FCStd: zip -> Document.xml -> objects + model tree
    values.py         turns each stored value into readable text
    sketch.py         shapes and constraints inside sketches
    cells.py          lines up spreadsheet rows between versions
    raw.py            the safety net: finds changes nothing else printed
    output.py         prints the diff as a tree
    freecad_lists.py  dropdown + constraint lists from FreeCAD 1.1.4
    materials.py      material names by id
tests/
    conftest.py       shared setup for every test
    helpers.py        fake FreeCAD documents, a throwaway git repo
    fixtures/         real .FCStd files
    test_*.py         one file per topic
docs/demo.svg         the picture at the top
.github/workflows/ci.yml
```

## What's next

- `git ycad log` to see a design's history
- More CAD formats and file types beyond FreeCAD's `.FCStd`, so ycad works for more people
- Stable edge names, so a fillet's edges don't seem to change when an earlier feature does

---

Built by [carascoy](https://github.com/carascoy). MIT licensed, see [LICENSE](LICENSE). Not affiliated with the FreeCAD project.
