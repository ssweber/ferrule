"""Keep the layers of ferrule apart.

- Reading a drawing file only records it, so the modules that record import nothing that resolves or checks.
- The core has no runtime dependencies (AGENTS.md).
- An output reads only the built project.

An import under `if TYPE_CHECKING:` is skipped. Every other import counts, including one inside a function.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from dataclasses import fields
from pathlib import Path

import pytest

from ferrule.flow import Flow

SRC = Path(__file__).resolve().parent.parent / "src" / "ferrule"

# The modules that record a drawing file. They hold no electrical logic. A device type in
# `ferrule.hardware` also defines the check that runs at build time. So it imports the check
# helpers `check_interlock` and `DeviceView`, and the catalog is not a recording module.
RECORDER = {
    "carets",
    "class_facts",
    "colors",
    "contacts",
    "context",
    "declare",
    "details",
    "device",
    "findings",
    "grammar",
    "hints",
    "layouts",
    "markings",
    "mount",
    "names",
    "parts",
    "pictures",
    "positions",
    "printed",
    "project",
    "quantities",
    "record",
    "relays",
    "stacks",
    "strips",
    "truth",
}

# Each layered module, and the ferrule modules it may import. "__init__" is the package root,
# which loads build and checks, so no layered module may import it. The lists of the package
# read the built project, and the ends module says what each end of a wire is. They write CSV
# through the tables module, and sort names with `name_order` from the project module. The
# wire list reads the pages that `ferrule.grid.page` returns, without importing the grid. The
# data files' reader imports only quantities and colors, for the types that it parses each row into.
# The collected module holds the nodes and the connections that the build collects. It may import
# only recording modules, so it can't import the collector or the resolver. The groups module
# joins those nodes into groups. The collector, the resolver and the checks share it.
# The colors module reads the text of a color and imports nothing. The details module reads the
# size and the kind of a wire too. It is the only recording module that imports data, because
# the data files list the wire sizes that exist.
# Quantities imports only recording modules, and they may not import data, so every
# layer can read ratings. The boxes module reads a wire header of the built project as
# series-parallel boxes. The board holds the lines of the figures of one page and imports
# nothing. The coils module reads which contacts each coil moves from the built project, and
# knows no page. The figures module places the figure of each device drawn as a block. It
# reads the built project. It measures text with the fonts module, it takes the types of a box
# and of a text role from the scene, its sizes from the style, the place of a wire's mark from
# the labels and the form of a reference from the xref module. It lays the figures out in the
# room of the frame, in the columns of the shown module. It puts the stubs and the jumpers
# of a page's figures on a board. The under module reads the rating and the positions of a
# selector switch that a part prints with its symbol. It imports quantities for the rating, and
# positions for the type of the positions. The ladder sheet returns a page that the grid draws. The scene
# imports nothing. The pictures module reads the bytes of a picture file and imports nothing. The PDF
# writer asks it which kind of file a picture is. The layouts module reads the drawing that another
# tool returns. Both writers and the page ask it whether a picture is a layout. The picturerow module places boxes. The style reads the scene's role names and the two directions of a page. The
# strokes module reads the scene's role names and the style. It holds the rules of a stroke that
# both writers read. The SVG writer reads the scene, the style and the strokes. The PDF writer
# reads these three, the widths of the fonts, and the data file of the standard PDF fonts. Neither
# writer may import the other. The fonts module measures text from a data
# file, for the grid and the figures, and the symbols module measures the text inside a symbol
# with it. The frame measures the texts of the title band with it, to size the cells of the
# title-block fields. The principles module measures a style against the principles of its look.
# It draws symbols to measure them and reads the stems of the font. The nicknames module
# reads the nickname file of the PLC program and joins it to the channels that the I/O list finds.
# The config module reads the style and the shop colors of a project from a TOML file and reads no
# drawing. The settings module applies the table of that file to a preset and to the colors of
# NFPA 79 in the data files, and knows nothing of the TOML file or of findings. The tomlkeys module finds the place of each key in the text.
#
# The grid package reads a sheet of the built project a second time, as cells. Each of its modules
# is listed by its dotted name, and an import of a sibling counts as "grid". The cells, the pen,
# the screws, the branches, the stamper, the spans, the composer, the asked module, the check, the
# cut and the text form import neither the style nor the symbols. The symbol helper imports both,
# and each other module of the package gets a symbol through it. The layers, the placement and the
# placed module import both too, and the sheet module imports the style. The placed module says where
# everything stands on a placed page. The placement makes that page. The overlaps module finds what
# has no room on it, and imports the symbols and not the style. The drawing imports neither the style
# nor the symbols, and it reads the placed page. The owners module reads only the cells, whose links
# name the wires of each line.
# The flow module says which way the lines of a page run, and reads only the box and the sides of
# the scene. The style names the direction of its pages with it. The drawing module says what
# draws a symbol, and turns it to the flow. The labels module says where each text stands by its
# line or its symbol in each flow. It measures a turned text with the fonts. All three stand
# outside the package, so that the symbols can read them. `GRID` lists every ferrule module that
# each module of the package imports. It shows that none of the first ten imports the layers,
# the placement, the drawing or the sheet module. The lists module lays out the contact list of a
# coil, and the placement puts it on the page. The cut imports findings for the finding of a
# row that is taller or wider than a page. It asks its caller whether a page fits, and the sheet
# module answers from the placement.
LAYERS = {name: RECORDER for name in RECORDER} | {
    "collected": RECORDER,
    "groups": {"collected"},
    "colors": set(),
    "details": {"colors", "data", "findings", "quantities"},
    "tables": {"built"},
    "ends": {"built", "project"},
    "wirelist": {"built", "tables"},
    "terminallist": {"built", "ends", "project", "tables"},
    "fieldlist": {"built", "ends", "project", "tables"},
    "iolist": {"built", "ends", "project", "tables"},
    "nicknames": {"built", "ends", "findings", "iolist", "project"},
    "bom": {"built", "project", "tables"},
    "data": {"colors", "quantities"},
    "scene": set(),
    "pictures": set(),
    "picturerow": {"scene"},
    "flow": {"scene"},
    "drawing": {"flow", "fonts", "scene", "style"},
    "labels": {"drawing", "flow", "fonts", "scene", "style"},
    "style": {"flow", "scene"},
    "strokes": {"scene", "style"},
    "svg": {"layouts", "pictures", "scene", "strokes", "style"},
    "pdf": {"data", "fonts", "layouts", "pictures", "scene", "strokes", "style"},
    "fonts": {"data", "scene", "style"},
    "symbols": {"drawing", "flow", "fonts", "labels", "scene", "style"},
    "principles": {"fonts", "scene", "style", "symbols"},
    "boxes": {"built"},
    "coils": {"built", "ids"},
    "board": set(),
    "frame": {"fonts", "scene", "style", "xref"},
    "rows": {"scene", "style"},
    "shown": {"fonts", "frame", "rows", "scene", "style"},
    "cableends": {"ends"},
    "cablesheet": {
        "built",
        "cableends",
        "ends",
        "fonts",
        "frame",
        "labels",
        "rows",
        "scene",
        "shown",
        "style",
        "symbols",
    },
    "striptable": {
        "built",
        "ends",
        "fonts",
        "frame",
        "rows",
        "scene",
        "shown",
        "style",
        "symbols",
        "terminallist",
    },
    "tomlkeys": set(),
    "settings": {"colors", "data", "style", "tomlkeys"},
    "numberforms": {"style"},
    "wirestarts": {"built", "fonts", "grid", "numberforms", "numbering", "style", "xref"},
    "config": {
        "carets",
        "colors",
        "data",
        "findings",
        "numberforms",
        "settings",
        "style",
        "tomlkeys",
    },
    "figures": {
        "board",
        "built",
        "fonts",
        "frame",
        "labels",
        "scene",
        "shown",
        "style",
        "symbols",
        "xref",
    },
    "under": {"built", "positions", "quantities", "style", "symbols"},
    "xref": {"built", "fonts", "scene", "style"},
    "ladder": {"built", "grid", "scene", "style"},
    "grid": set(),
    "grid.cells": set(),
    "grid.pen": {"grid"},
    "grid.screws": {"boxes", "built"},
    "grid.branches": {"boxes", "built", "grid"},
    "grid.boxed": {"built", "grid", "project"},
    "grid.stamp": {"built", "grid"},
    "grid.claims": {"boxes", "built", "grid"},
    "grid.grounds": {"built"},
    "grid.started": {"built"},
    "grid.joined": {"boxes", "built", "grid"},
    "grid.uses": {"built"},
    "grid.outlets": {"built", "grid"},
    "grid.spans": {"built", "grid"},
    "grid.compose": {"boxes", "built", "grid"},
    "grid.asked": {"built", "grid"},
    "grid.nets": {"built", "grid"},
    "grid.mismatch": {"built", "findings", "grid"},
    "grid.cut": {"built", "findings", "grid"},
    "grid.text": {"grid"},
    "grid.symbol": {"grid", "labels", "style", "symbols"},
    "grid.locations": {"built", "grid"},
    "grid.layers": {"built", "coils", "grid", "style", "symbols", "under"},
    "grid.placed": {"flow", "fonts", "grid", "scene", "style", "symbols"},
    "grid.links": {"fonts", "grid", "scene", "symbols"},
    "grid.lists": {"coils", "fonts", "grid", "labels", "scene", "style", "symbols"},
    "grid.numbers": {"fonts", "grid", "scene", "symbols"},
    "grid.comments": {"fonts", "grid", "labels", "scene", "style"},
    "grid.overlaps": {"fonts", "grid", "scene", "symbols"},
    "grid.place": {"fonts", "frame", "grid", "labels", "scene", "style", "symbols"},
    "grid.draw": {"built", "grid", "scene"},
    "grid.owners": {"grid"},
    "grid.refs": {"built", "coils", "fonts", "grid", "style", "xref"},
    "grid.sheet": {"built", "frame", "grid", "scene", "style"},
    "grid.page": {
        "built",
        "cableends",
        "cablesheet",
        "coils",
        "ends",
        "figures",
        "findings",
        "fonts",
        "frame",
        "grid",
        "layouts",
        "picturerow",
        "principles",
        "rows",
        "scene",
        "shown",
        "striptable",
        "style",
        "symbols",
        "xref",
    },
}
# The ids module holds the typed ids of points, wires and their ends. It imports
# nothing from ferrule, and every layered module may import it.
LAYERS = {name: allowed | {"ids"} for name, allowed in LAYERS.items()} | {"ids": set()}


def module_name(path: Path, root: Path = SRC) -> str:
    """Return the dotted name of *path* inside ferrule, such as "checks.pins"."""
    parts = path.relative_to(root).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or "__init__"


def is_type_checking(node: ast.If) -> bool:
    """Say whether *node* is `if TYPE_CHECKING:`."""
    test = node.test
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def runtime_imports(path: Path, root: Path = SRC) -> set[str]:
    """Return the full name of every module that *path* imports at run time.

    A relative import is resolved against the file's own package. `from ferrule import x`
    counts as importing the module `ferrule.x` when x is a module. When x is a name that the
    package root re-exports, it counts as importing the root, `ferrule`.
    """
    package = ["ferrule", *path.relative_to(root).parts[:-1]]
    found: set[str] = set()

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and is_type_checking(node):
            for child in node.orelse:
                visit(child)
            return
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                full = ".".join([*base, node.module] if node.module else base)
            else:
                full = node.module or ""
            if full == "ferrule":
                for alias in node.names:
                    is_module = (root / f"{alias.name}.py").exists() or (root / alias.name).is_dir()
                    found.add(f"ferrule.{alias.name}" if is_module else "ferrule")
            else:
                found.add(full)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(ast.parse(path.read_text(encoding="utf-8")))
    return found


def ferrule_imports(path: Path, root: Path = SRC) -> set[str]:
    """Return the ferrule modules that *path* imports at run time, by their top name.

    `ferrule.checks.pins` gives "checks". The package root gives "__init__".
    """
    names = set()
    for name in runtime_imports(path, root):
        if name == "ferrule":
            names.add("__init__")
        elif name.startswith("ferrule."):
            names.add(name.split(".")[1])
    return names


FILES = sorted(SRC.rglob("*.py"))


def test_the_source_is_found() -> None:
    assert len(FILES) > 20


# A renderer or an export may load an optional extra. When one does, add an exception for its
# module to this test.
@pytest.mark.parametrize("path", FILES, ids=module_name)
def test_the_core_has_no_dependencies(path: Path) -> None:
    outside = {
        name
        for name in runtime_imports(path)
        if name.split(".")[0] not in sys.stdlib_module_names and name.split(".")[0] != "ferrule"
    }
    assert not outside, (
        f"{module_name(path)} imports {sorted(outside)}; the core has no runtime dependencies"
    )


@pytest.mark.parametrize("name", sorted(LAYERS))
def test_a_layered_module_imports_only_what_its_layer_allows(name: str) -> None:
    path = SRC / f"{name.replace('.', '/')}.py"
    if not path.exists():
        path = SRC / name / "__init__.py"
    beyond = ferrule_imports(path) - LAYERS[name]
    assert not beyond, (
        f"{name} may import only {sorted(LAYERS[name])}, but imports {sorted(beyond)}"
    )


def test_only_the_command_lays_out_pages_to_number_the_wires() -> None:
    """The build gets the numbers from its caller, so it needs no page."""
    assert [module_name(p) for p in FILES if "wirestarts" in ferrule_imports(p)] == ["cli"]


def test_every_module_of_the_grid_package_is_layered() -> None:
    found = {module_name(path) for path in (SRC / "grid").glob("*.py")}
    assert found == {name for name in LAYERS if name.split(".")[0] == "grid"}
    assert found == set(GRID)


# Every ferrule module that each module of the grid package imports. The check reads the built
# project and the cells, and nothing of the composer, so it cannot repeat a mistake of the
# composer. It asks `grid.screws`, which reads only the built project, what a bank is and which
# rows leave the rail of a bank, as the composer does, so the two have one rule for each. The
# cells import nothing.
# The check and the composer both ask `grid.grounds` on which line the wire of a bond is drawn,
# because the build puts that wire on the point of the earth rail. Both also read the build
# through `grid.started`, which takes the sources out of a block that starts no line, and through
# `grid.joined`, which makes one row of the rows that end at one place. The check compares the
# lines with the wires of the build, and no step changes which pins a wire joins.
# `grid.boxed` changes the build before a sheet is composed. When a page has no arrow for a wire
# that needs one, `undrawn_ends()` finds the wire.
# The claims read only the build. The check does not import them, because a mistake in the claims
# would then hide the fault that it makes on a page. `grid.asked` tells the check what a sheet asks
# for, and it does not import them either. It asks for what the build says, and never for a cell.
# The cut reads the cells and the nets, and nothing of the composer either.
GRID = {
    "grid": set(),
    "grid.cells": set(),
    "grid.pen": {"ferrule.grid.cells"},
    "grid.screws": {"ferrule.boxes", "ferrule.built", "ferrule.ids"},
    "grid.claims": {
        "ferrule.boxes",
        "ferrule.built",
        "ferrule.grid.screws",
        "ferrule.ids",
    },
    "grid.grounds": {"ferrule.built"},
    "grid.started": {"ferrule.built", "ferrule.ids"},
    "grid.joined": {
        "ferrule.boxes",
        "ferrule.built",
        "ferrule.grid.cells",
        "ferrule.grid.uses",
        "ferrule.ids",
    },
    "grid.uses": {"ferrule.built", "ferrule.ids"},
    "grid.outlets": {"ferrule.built", "ferrule.grid.uses", "ferrule.ids"},
    "grid.branches": {"ferrule.boxes", "ferrule.built", "ferrule.grid.joined"},
    "grid.boxed": {
        "ferrule.built",
        "ferrule.grid.outlets",
        "ferrule.grid.screws",
        "ferrule.grid.started",
        "ferrule.grid.uses",
        "ferrule.ids",
        "ferrule.project",
    },
    "grid.compose": {
        "ferrule.boxes",
        "ferrule.built",
        "ferrule.grid.boxed",
        "ferrule.grid.branches",
        "ferrule.grid.cells",
        "ferrule.grid.claims",
        "ferrule.grid.grounds",
        "ferrule.grid.joined",
        "ferrule.grid.outlets",
        "ferrule.grid.pen",
        "ferrule.grid.screws",
        "ferrule.grid.spans",
        "ferrule.grid.stamp",
        "ferrule.grid.started",
        "ferrule.grid.uses",
        "ferrule.ids",
    },
    "grid.stamp": {"ferrule.built", "ferrule.grid.cells", "ferrule.ids"},
    "grid.spans": {"ferrule.built", "ferrule.grid.cells", "ferrule.grid.screws", "ferrule.ids"},
    "grid.asked": {
        "ferrule.built",
        "ferrule.grid.joined",
        "ferrule.grid.outlets",
        "ferrule.grid.screws",
        "ferrule.grid.uses",
        "ferrule.ids",
    },
    "grid.nets": {
        "ferrule.built",
        "ferrule.grid.asked",
        "ferrule.grid.boxed",
        "ferrule.grid.cells",
        "ferrule.grid.grounds",
        "ferrule.grid.joined",
        "ferrule.grid.screws",
        "ferrule.grid.started",
        "ferrule.grid.uses",
        "ferrule.ids",
    },
    "grid.mismatch": {
        "ferrule.built",
        "ferrule.findings",
        "ferrule.grid.cells",
        "ferrule.grid.joined",
        "ferrule.grid.nets",
        "ferrule.ids",
    },
    "grid.cut": {"ferrule.built", "ferrule.findings", "ferrule.grid.cells"},
    "grid.text": {"ferrule.grid.cells"},
    "grid.symbol": {"ferrule.grid.cells", "ferrule.labels", "ferrule.style", "ferrule.symbols"},
    "grid.placed": {
        "ferrule.flow",
        "ferrule.fonts",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
        "ferrule.scene",
        "ferrule.style",
        "ferrule.symbols",
    },
    "grid.links": {
        "ferrule.fonts",
        "ferrule.grid.layers",
        "ferrule.grid.placed",
        "ferrule.scene",
        "ferrule.symbols",
    },
    "grid.lists": {
        "ferrule.coils",
        "ferrule.fonts",
        "ferrule.grid.symbol",
        "ferrule.labels",
        "ferrule.scene",
        "ferrule.style",
        "ferrule.symbols",
    },
    "grid.numbers": {
        "ferrule.fonts",
        "ferrule.grid.layers",
        "ferrule.grid.placed",
        "ferrule.scene",
        "ferrule.symbols",
    },
    "grid.comments": {
        "ferrule.fonts",
        "ferrule.grid.lists",
        "ferrule.labels",
        "ferrule.scene",
        "ferrule.style",
    },
    "grid.locations": {"ferrule.built", "ferrule.grid.cells"},
    "grid.layers": {
        "ferrule.built",
        "ferrule.coils",
        "ferrule.grid.cells",
        "ferrule.grid.locations",
        "ferrule.grid.screws",
        "ferrule.grid.symbol",
        "ferrule.ids",
        "ferrule.style",
        "ferrule.symbols",
        "ferrule.under",
    },
    "grid.overlaps": {
        "ferrule.fonts",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
        "ferrule.grid.placed",
        "ferrule.scene",
        "ferrule.symbols",
    },
    "grid.place": {
        "ferrule.fonts",
        "ferrule.frame",
        "ferrule.grid.cells",
        "ferrule.grid.comments",
        "ferrule.grid.layers",
        "ferrule.grid.links",
        "ferrule.grid.lists",
        "ferrule.grid.numbers",
        "ferrule.grid.overlaps",
        "ferrule.grid.placed",
        "ferrule.grid.symbol",
        "ferrule.labels",
        "ferrule.scene",
        "ferrule.style",
        "ferrule.symbols",
    },
    "grid.draw": {
        "ferrule.built",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
        "ferrule.grid.owners",
        "ferrule.grid.placed",
        "ferrule.ids",
        "ferrule.scene",
    },
    "grid.owners": {"ferrule.grid.cells"},
    "grid.refs": {
        "ferrule.built",
        "ferrule.coils",
        "ferrule.fonts",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
        "ferrule.grid.symbol",
        "ferrule.ids",
        "ferrule.style",
        "ferrule.xref",
    },
    "grid.sheet": {
        "ferrule.built",
        "ferrule.frame",
        "ferrule.grid.cells",
        "ferrule.grid.compose",
        "ferrule.grid.cut",
        "ferrule.grid.draw",
        "ferrule.grid.layers",
        "ferrule.grid.place",
        "ferrule.grid.placed",
        "ferrule.grid.refs",
        "ferrule.grid.symbol",
        "ferrule.grid.uses",
        "ferrule.scene",
        "ferrule.style",
    },
    "grid.page": {
        "ferrule.built",
        "ferrule.cableends",
        "ferrule.cablesheet",
        "ferrule.coils",
        "ferrule.ends",
        "ferrule.figures",
        "ferrule.findings",
        "ferrule.fonts",
        "ferrule.frame",
        "ferrule.grid.boxed",
        "ferrule.grid.cells",
        "ferrule.grid.cut",
        "ferrule.grid.draw",
        "ferrule.grid.joined",
        "ferrule.grid.layers",
        "ferrule.grid.mismatch",
        "ferrule.grid.place",
        "ferrule.grid.placed",
        "ferrule.grid.refs",
        "ferrule.grid.sheet",
        "ferrule.grid.symbol",
        "ferrule.grid.uses",
        "ferrule.ids",
        "ferrule.layouts",
        "ferrule.picturerow",
        "ferrule.principles",
        "ferrule.rows",
        "ferrule.scene",
        "ferrule.shown",
        "ferrule.striptable",
        "ferrule.style",
        "ferrule.symbols",
        "ferrule.xref",
    },
}


@pytest.mark.parametrize("name", sorted(GRID))
def test_a_module_of_the_grid_package_imports_exactly_its_list(name: str) -> None:
    path = SRC / f"{name.replace('.', '/')}.py"
    if not path.exists():
        path = SRC / name / "__init__.py"
    assert {n for n in runtime_imports(path) if n.split(".")[0] == "ferrule"} == GRID[name]


# The functions of `ferrule.symbols` that only `ferrule.grid.symbol` calls in the grid package.
# Each passes the text settings of the page's style, which a direct call can leave out.
DRAWN = {"symbol", "spread", "stubs", "picture", "name_mark"}


@pytest.mark.parametrize("path", sorted((SRC / "grid").glob("*.py")), ids=module_name)
def test_a_module_of_the_grid_gets_each_symbol_from_the_grid_helper(path: Path) -> None:
    if module_name(path) == "grid.symbol":
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    called = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "symbols"
    }
    taken = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "ferrule.symbols"
        for alias in node.names
    }
    assert not (called | taken) & DRAWN, f"{module_name(path)} calls ferrule.symbols directly"


# The modules that may ask which way the lines of a page run.
FLOW_HOMES = {"flow", "labels"}


def asks_the_flow(tree: ast.Module) -> set[str]:
    """Return the name of each function of *tree* that asks which way the lines of a page run.

    `Flow` has no public value that says so. So code can
    ask in only a few ways, and each of these is a question:

    - The name `LEVEL` or `UPRIGHT`. Three uses are no question: the
      default of the field `Style.circuits`, a loop over both, and
      `circuits=UPRIGHT` or `foot=FOOT[UPRIGHT]` in a constant of a
      module, such as `PRESETS`. A
      default of a parameter counts as a question. A caller that forgot
      the argument would draw its page one way in every style.
    - The private field `_angle`.
    - A comparison that has a flow, or the side that `flow.face()`
      returns, on either side. A `match` on one of them is a comparison
      too. The flow of another style says which way its pages run, so two
      flows are no exception. A flow has the name `flow` or `circuits`,
      alone or as an attribute, or a local name that the function gives
      it.

    Code outside a function is "<module>". The test reads the source, so
    it can't find every question. `flow.xy(1, 0) == (1, 0)` is one that it
    misses.
    """
    allowed: set[ast.AST | None] = set()
    for top in tree.body:
        match top:
            case ast.ClassDef(name="Style", body=body):
                for node in body:
                    if isinstance(node, ast.AnnAssign) and ast.unparse(node.target) == "circuits":
                        allowed.add(node.value)
            case ast.Assign() | ast.AnnAssign():
                for node in ast.walk(top):
                    match node:
                        case ast.keyword(arg="circuits", value=ast.Name() as way):
                            allowed.add(way)
                        case ast.keyword(
                            arg="foot",
                            value=ast.Subscript(value=ast.Name(id="FOOT"), slice=ast.Name() as way),
                        ):
                            allowed.add(way)
                        case _:
                            pass
            case _:
                pass
    for node in ast.walk(tree):
        match node:
            case ast.For(iter=ast.Tuple(elts=both)) | ast.comprehension(iter=ast.Tuple(elts=both)):
                if {ast.unparse(each) for each in both} == {"LEVEL", "UPRIGHT"}:
                    allowed |= set(both)

    def tells(node: ast.AST, names: set[str]) -> bool:
        """Say whether *node* is a flow, or the side that one of its cells faces."""
        match node:
            case ast.Name(id=name):
                return name in names
            case ast.Attribute(attr="flow" | "circuits"):
                return True
            case ast.Call(func=ast.Attribute(attr="face", value=value)):
                return tells(value, names)
            case _:
                return False

    def asks(scope: ast.AST) -> bool:
        names = {"flow", "circuits"}
        for node in ast.walk(scope):
            match node:
                case ast.Assign(targets=[ast.Name(id=name)], value=value):
                    pass
                case ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value):
                    pass
                case ast.NamedExpr(target=ast.Name(id=name), value=value):
                    pass
                case _:
                    continue
            if tells(value, names):
                names.add(name)
        for node in ast.walk(scope):
            match node:
                case ast.Name(id="LEVEL" | "UPRIGHT") | ast.Attribute(attr="LEVEL" | "UPRIGHT"):
                    if node not in allowed:
                        return True
                case ast.Attribute(attr="_angle"):
                    return True
                case ast.Compare():
                    if any(tells(each, names) for each in (node.left, *node.comparators)):
                        return True
                case ast.Match() if tells(node.subject, names):
                    return True
                case _:
                    pass
        return False

    def scopes(body: list[ast.stmt]) -> Iterator[tuple[str, ast.stmt]]:
        for node in body:
            if isinstance(node, ast.ClassDef):
                yield from scopes(node.body)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                yield node.name, node
            else:
                yield "<module>", node

    return {name for name, scope in scopes(tree.body) if asks(scope)}


@pytest.mark.parametrize("path", FILES, ids=module_name)
def test_only_the_homes_of_the_flow_ask_which_way_a_page_runs(path: Path) -> None:
    name = module_name(path)
    if name in FLOW_HOMES:
        return
    found = asks_the_flow(ast.parse(path.read_text(encoding="utf-8")))
    assert found == set(), (
        f"{name} asks which way the lines run. Count along the lines and across them, and let "
        f"the flow return x and y. A rule about text goes in ferrule.labels"
    )


@pytest.mark.parametrize(
    "body",
    [
        "return flow == LEVEL",
        "return 1 if put.flow is not UPRIGHT else 2",
        "return {LEVEL: 1, UPRIGHT: 2}[flow]",
        "return flow == flows.UPRIGHT",
        "return same(flow, UPRIGHT)",
        "return same(flow, other=UPRIGHT)",
        "return draw(page, flow=UPRIGHT)",
        "return style.circuits == other",
        "return a.flow == b.flow",
        "return a.circuits is PRESETS['iec'].circuits",
        "circuits: Flow = UPRIGHT\n    return circuits",
        "return style == replace(style, circuits=UPRIGHT)",
        "way = style.circuits\n    return way == other",
        "return style.circuits.face('E') == 'right'",
        "def g(page, flow=LEVEL):\n        return page",
        "def g(page, *, circuits=LEVEL):\n        return page",
        "level = LEVEL\n    return flow == level",
        "f = self.flow\n    return f == other",
        "f: Flow = self.flow\n    return f == other",
        "match put.flow:\n        case Flow():\n            return 1",
        "return self.flow._angle == 0",
        "angle = flow._angle\n    return 1 if angle else 2",
        "for f in (UPRIGHT,):\n        draw(page, f)",
        "return flow.face('E') == 'right'",
        "return self.flow.face('E') in ('left', 'right')",
        "side = flow.face('E')\n    return side == 'right'",
        "match flow.face('E'):\n        case 'right':\n            return 1",
    ],
)
def test_a_question_about_the_flow_is_found(body: str) -> None:
    assert asks_the_flow(ast.parse(f"def f(flow):\n    {body}")) == {"f"}


@pytest.mark.parametrize(
    "body",
    [
        "return flow.xy(1, 2)",
        "return LABELS[flow]",
        "return cache[flow]",
        "return flow.along(w, h) > flow.along(a, b)",
        "return flow.turn(180)",
        "bands, _ = flow.xy(columns, tracks)\n    return bands[0]",
        "for flow in (LEVEL, UPRIGHT):\n        draw(page, flow)",
        "return [draw(page, way) for way in (LEVEL, UPRIGHT)]",
        "return kind == 'columns'",
        "return terminal.side == 'left'",
        "return terminal.face(style) == (x, y)",
    ],
)
def test_a_use_of_the_flow_is_no_question(body: str) -> None:
    assert asks_the_flow(ast.parse(f"def f(flow: Flow):\n    {body}")) == set()


def test_a_flow_has_no_public_value_that_says_which_way_the_lines_run() -> None:
    """A module asks a flow for a place, a box or an angle on the page, and never for its way."""
    assert [each.name for each in fields(Flow)] == ["_angle"]
    assert not [name for name, value in vars(Flow).items() if isinstance(value, property)]


def test_a_question_outside_a_function_is_found() -> None:
    for text in (
        "TABLE = {LEVEL: 1}",
        "circuits: Flow = UPRIGHT",
        "class Other:\n    circuits: Flow = LEVEL",
        "PAGE = Page(foot={LEVEL: 0, UPRIGHT: 19})",
        "PAGE = Page(circuits={LEVEL: 1})",
        "PAGE = Page(foot=TABLE[UPRIGHT])",
    ):
        assert asks_the_flow(ast.parse(text)) == {"<module>"}, text


def test_only_the_style_reads_the_table_of_the_foot() -> None:
    """`FOOT[flow] is None` says which way a page runs, so a module of the layout reads `Style.foot`."""
    readers = {
        module_name(path)
        for path in FILES
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Name | ast.alias)
        and "FOOT" in (getattr(node, "id", ""), getattr(node, "name", ""))
    }
    assert readers == {"flow", "style"}


def test_a_style_may_state_its_direction() -> None:
    for text in (
        "class Style:\n    circuits: Flow = LEVEL",
        "PRESETS = {'iec': Style(circuits=UPRIGHT)}",
    ):
        assert asks_the_flow(ast.parse(text)) == set(), text


FORMS = {
    "import ferrule.resolve": {"resolve"},
    "import ferrule.checks.pins": {"checks"},
    "from ferrule.checks import pins": {"checks"},
    "from ferrule import resolve": {"resolve"},
    "from ferrule import Rail": {"__init__"},
    "import ferrule": {"__init__"},
    "from .resolve import resolve": {"resolve"},
    "from . import resolve": {"resolve"},
    "from .checks import pins": {"checks"},
    "def f():\n    from ferrule.view import DeviceView": {"view"},
    "if TYPE_CHECKING:\n    from ferrule.view import DeviceView": set(),
    "if TYPE_CHECKING:\n    pass\nelse:\n    from ferrule.view import DeviceView": {"view"},
}


@pytest.mark.parametrize("source", FORMS)
def test_each_form_of_import_is_found(tmp_path: Path, source: str) -> None:
    root = tmp_path / "ferrule"
    (root / "checks").mkdir(parents=True)
    (root / "resolve.py").write_text("", encoding="utf-8")
    path = root / "device.py"
    path.write_text(source + "\n", encoding="utf-8")
    assert ferrule_imports(path, root) == FORMS[source]
