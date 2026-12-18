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
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "ferrule"

# The modules that record a drawing file. They hold no electrical logic. A device type in
# `ferrule.hardware` also defines the check that runs at build time. So it imports the check
# helpers `check_interlock` and `DeviceView`, and the catalog is not a recording module.
RECORDER = {
    "carets",
    "context",
    "declare",
    "device",
    "findings",
    "grammar",
    "markings",
    "mount",
    "names",
    "parts",
    "project",
    "quantities",
    "record",
    "strips",
}

# Each layered module, and the ferrule modules it may import. "__init__" is the package root,
# which loads build and checks, so no layered module may import it. The lists of the package
# read the built project, and the ends module says what each end of a wire is. They write CSV
# through the tables module, and sort names with `name_order` from the project module. The
# wire list reads the pages that `ferrule.grid.page` returns, without importing the grid. The
# data files' reader imports only quantities, for the types that it parses each row into
# (#124). Quantities imports only recording modules, and they may not import data, so every
# layer can read ratings. The boxes module reads a wire header of the built project as
# series-parallel boxes. The board holds the lines of the figures of one page and imports
# nothing. The figures module places the figure of each device drawn as a block (#158). It
# reads the built project. It measures text with the fonts module, it takes the types of a box
# and of a text role from the scene, its sizes from the style and the form of a reference from
# the xref module. It puts the stubs and the jumpers of a page's figures on a board. The under
# module reads the rating and the description that a part prints under its symbol. It imports
# quantities for the rating. The ladder sheet returns a page that the grid draws. The scene
# imports nothing. The style reads only the scene's role names, and the SVG writer reads only
# the scene and the style. The fonts module measures text from a data file, for the grid and
# the figures, and the symbols module measures the text inside a symbol with it. The frame
# measures the texts of the title band with it, to size the cells of the title-block fields. The
# principles module measures a style against the principles of its look (#184). It draws
# symbols to measure them and reads the stems of the font. The nicknames module reads the
# nickname file of the PLC program and joins it to the channels that the I/O list finds. The
# config module reads the style preset from a TOML file and reads no drawing.
#
# The grid package reads a sheet of the built project a second time, as cells. Each of its modules
# is listed by its dotted name, and an import of a sibling counts as "grid". The cells, the pen,
# the screws, the stamper, the composer, the check, the cut and the text form import neither the
# style nor the symbols. The symbol helper imports both, and each other module of the package gets
# a symbol through it. The layers and the placement import both too, and the sheet module imports
# the style. The drawing imports neither, and it reads the placement. The owners module reads only
# the cells, whose links name the wires of each line.
# The flow module says which way the lines of a page run. It reads only the box and the sides of
# the scene. The drawing module says what draws a symbol, and turns it to the flow. The labels
# module says where each text stands by its line or its symbol in each flow. It measures a turned
# text with the fonts. All three stand outside the package, so that the symbols can read them.
# `GRID` lists every ferrule module that each module of the package imports. It shows that none of
# the first eight imports the layers, the placement, the drawing or the sheet module. The cut
# imports findings for the finding of a row that is taller or wider than a page. It asks its
# caller whether a page fits, and the sheet module answers from the placement.
LAYERS = {name: RECORDER for name in RECORDER} | {
    "tables": {"built"},
    "ends": {"built", "project"},
    "wirelist": {"built", "tables"},
    "terminallist": {"built", "ends", "project", "tables"},
    "fieldlist": {"built", "ends", "project", "tables"},
    "iolist": {"built", "ends", "project", "tables"},
    "nicknames": {"built", "ends", "findings", "iolist", "project"},
    "bom": {"built", "project", "tables"},
    "data": {"quantities"},
    "scene": set(),
    "flow": {"scene"},
    "drawing": {"flow", "fonts", "scene", "style"},
    "labels": {"drawing", "flow", "fonts", "scene", "style"},
    "style": {"scene"},
    "svg": {"scene", "style"},
    "fonts": {"data", "scene", "style"},
    "symbols": {"drawing", "flow", "fonts", "labels", "scene", "style"},
    "principles": {"fonts", "scene", "style", "symbols"},
    "boxes": {"built"},
    "board": set(),
    "frame": {"fonts", "scene", "style", "xref"},
    "config": {"carets", "findings", "style"},
    "figures": {"board", "built", "fonts", "scene", "style", "symbols", "xref"},
    "under": {"built", "quantities", "style", "symbols"},
    "xref": {"built", "fonts", "scene", "style"},
    "ladder": {"built", "grid", "scene", "style"},
    "grid": set(),
    "grid.cells": set(),
    "grid.pen": {"grid"},
    "grid.screws": {"built"},
    "grid.stamp": {"built", "grid"},
    "grid.compose": {"boxes", "built", "grid"},
    "grid.nets": {"built", "grid"},
    "grid.cut": {"built", "findings", "grid"},
    "grid.text": {"grid"},
    "grid.symbol": {"flow", "grid", "style", "symbols"},
    "grid.layers": {"built", "grid", "style", "symbols", "under"},
    "grid.place": {"flow", "fonts", "frame", "grid", "labels", "scene", "style", "symbols"},
    "grid.draw": {"built", "grid", "scene"},
    "grid.owners": {"grid"},
    "grid.refs": {"built", "fonts", "grid", "style", "xref"},
    "grid.sheet": {"built", "flow", "frame", "grid", "scene", "style"},
    "grid.page": {
        "built",
        "figures",
        "findings",
        "flow",
        "fonts",
        "frame",
        "grid",
        "principles",
        "scene",
        "style",
        "symbols",
        "xref",
    },
}
# The ids module holds the typed ids of points, wires and their ends (decisions #208). It imports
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


def test_every_module_of_the_grid_package_is_layered() -> None:
    found = {module_name(path) for path in (SRC / "grid").glob("*.py")}
    assert found == {name for name in LAYERS if name.split(".")[0] == "grid"}
    assert found == set(GRID)


# Every ferrule module that each module of the grid package imports. The check reads the built
# project and the cells, and nothing of the composer, so it cannot repeat a mistake of the
# composer. It asks `grid.screws`, which reads only the built project, what a bank is, as the
# composer does, so the two have one rule for it (decisions #197). The cells import nothing.
# The cut reads the cells and the nets, and nothing of the composer either.
GRID = {
    "grid": set(),
    "grid.cells": set(),
    "grid.pen": {"ferrule.grid.cells"},
    "grid.screws": {"ferrule.built", "ferrule.ids"},
    "grid.compose": {
        "ferrule.boxes",
        "ferrule.built",
        "ferrule.grid.cells",
        "ferrule.grid.pen",
        "ferrule.grid.screws",
        "ferrule.grid.stamp",
        "ferrule.ids",
    },
    "grid.stamp": {"ferrule.built", "ferrule.grid.cells", "ferrule.ids"},
    "grid.nets": {
        "ferrule.built",
        "ferrule.grid.cells",
        "ferrule.grid.screws",
        "ferrule.ids",
    },
    "grid.cut": {"ferrule.built", "ferrule.findings", "ferrule.grid.cells"},
    "grid.text": {"ferrule.grid.cells"},
    "grid.symbol": {"ferrule.flow", "ferrule.grid.cells", "ferrule.style", "ferrule.symbols"},
    "grid.layers": {
        "ferrule.built",
        "ferrule.grid.cells",
        "ferrule.grid.screws",
        "ferrule.grid.symbol",
        "ferrule.ids",
        "ferrule.style",
        "ferrule.symbols",
        "ferrule.under",
    },
    "grid.place": {
        "ferrule.flow",
        "ferrule.fonts",
        "ferrule.frame",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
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
        "ferrule.grid.place",
        "ferrule.ids",
        "ferrule.scene",
    },
    "grid.owners": {"ferrule.grid.cells"},
    "grid.refs": {
        "ferrule.built",
        "ferrule.fonts",
        "ferrule.grid.cells",
        "ferrule.grid.layers",
        "ferrule.ids",
        "ferrule.style",
        "ferrule.xref",
    },
    "grid.sheet": {
        "ferrule.built",
        "ferrule.flow",
        "ferrule.frame",
        "ferrule.grid.cells",
        "ferrule.grid.compose",
        "ferrule.grid.cut",
        "ferrule.grid.draw",
        "ferrule.grid.layers",
        "ferrule.grid.place",
        "ferrule.grid.refs",
        "ferrule.grid.symbol",
        "ferrule.scene",
        "ferrule.style",
    },
    "grid.page": {
        "ferrule.built",
        "ferrule.figures",
        "ferrule.findings",
        "ferrule.flow",
        "ferrule.fonts",
        "ferrule.frame",
        "ferrule.grid.cells",
        "ferrule.grid.cut",
        "ferrule.grid.draw",
        "ferrule.grid.layers",
        "ferrule.grid.place",
        "ferrule.grid.refs",
        "ferrule.grid.sheet",
        "ferrule.grid.symbol",
        "ferrule.ids",
        "ferrule.principles",
        "ferrule.scene",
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
DRAWN = {"symbol", "spread", "stubs", "name_mark"}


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


# The modules that may ask which way the lines of a page run (#240, #241).
FLOW_HOMES = {"flow", "labels"}


# The sides of a page. A cell names its own sides "N", "E", "S" and "W".
PAGE_SIDES = {"left", "right", "top", "bottom"}


def asks_the_flow(tree: ast.Module) -> set[str]:
    """Return the name of each function of *tree* that asks which way the lines of a page run.

    Each of these is a question:

    - `LEVEL` or `UPRIGHT`, but for the default of a parameter or of a
      field.
    - `.side_by_side` or `.stacked` of any object, but for an argument of
      a call. A call such as `found.bands(flow.side_by_side)` passes the
      kind of band on, and compares nothing.
    - A flow in a comparison or a branch. A flow has the name `flow`,
      alone or as an attribute.
    - The `.angle` of a flow, or a call of `.face()`, in a comparison, a
      branch or a subscript.
    - A comparison of the `.side` of any object, such as a pin, with a
      side of the page. The bottom of a symbol is the side across its
      lines only on a level page.

    Code outside a function is "<module>". The test reads the source, so
    it can't find every question. `flow.xy(1, 0) == (1, 0)` is one that it
    misses.
    """
    allowed: set[ast.AST | None] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arguments):
            allowed |= {*node.defaults, *node.kw_defaults}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.value, ast.Name):
            allowed.add(node.value)
        elif isinstance(node, ast.Call):
            allowed |= {*node.args, *(keyword.value for keyword in node.keywords)}

    def compared(node: ast.AST) -> list[ast.AST]:
        match node:
            case ast.Compare() | ast.Subscript():
                return [node]
            case ast.If() | ast.IfExp() | ast.While():
                return [node.test]
            case ast.BoolOp():
                return [*node.values]
            case ast.UnaryOp(op=ast.Not()):
                return [node.operand]
            case ast.Match():
                return [node.subject, *(case.pattern for case in node.cases)]
            case _:
                return []

    def is_flow(node: ast.AST) -> bool:
        match node:
            case ast.Name(id="flow") | ast.Attribute(attr="flow"):
                return True
            case _:
                return False

    def asks(node: ast.AST) -> bool:
        match node:
            case ast.Name(id="LEVEL" | "UPRIGHT") | ast.Attribute(attr="LEVEL" | "UPRIGHT"):
                return node not in allowed
            case ast.Attribute(attr="side_by_side" | "stacked"):
                return node not in allowed
        found = compared(node)
        if any(map(is_flow, found)):
            return True
        if isinstance(node, ast.Compare) and any(map(is_flow, [node.left, *node.comparators])):
            return True
        inside = [each for part in found for each in ast.walk(part)]
        for each in inside:
            match each:
                case ast.Attribute(attr="angle", value=value) if is_flow(value):
                    return True
                case ast.Call(func=ast.Attribute(attr="face")):
                    return True
        sides = any(isinstance(n, ast.Attribute) and n.attr == "side" for n in inside)
        named = any(isinstance(n, ast.Constant) and n.value in PAGE_SIDES for n in inside)
        return sides and named

    def scopes(body: list[ast.stmt]) -> Iterator[tuple[str, ast.stmt]]:
        for node in body:
            if isinstance(node, ast.ClassDef):
                yield from scopes(node.body)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                yield node.name, node
            else:
                yield "<module>", node

    return {name for name, scope in scopes(tree.body) if any(map(asks, ast.walk(scope)))}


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
        "return self.flow.angle == 0",
        "if flow.angle:\n        return 1",
        "return not placed.flow.angle",
        "return flow.side_by_side == 'tracks'",
        "beside = self.flow.side_by_side\n    return 1 if beside == 'columns' else 2",
        "return {'columns': a, 'tracks': b}[flow.side_by_side]",
        "beside: BandKind = flow.side_by_side\n    return beside == 'columns'",
        "self.beside = flow.side_by_side",
        "return way.side_by_side == 'columns'",
        "return flow.face('E') == 'right'",
        "return flow.angle % 180 == 0",
        "return (a, b)[flow.angle // 90]",
        "match flow.stacked:\n        case 'columns':\n            return 1",
        "return pin.side == 'bottom'",
        "return pin.side not in ('top', 'bottom')",
        "match pin.side:\n        case 'top' | 'bottom':\n            return 1",
    ],
)
def test_a_question_about_the_flow_is_found(body: str) -> None:
    assert asks_the_flow(ast.parse(f"def f(flow):\n    {body}")) == {"f"}


@pytest.mark.parametrize(
    "body",
    [
        "return flow.xy(1, 2)",
        "return LABELS[flow]",
        "return flow.along(w, h) > flow.along(a, b)",
        "return flow.angle + 180",
        "return found.bands(flow.side_by_side)",
        "return kind == 'columns'",
        "return WAY[pin.side]",
        "return line.side == 'E'",
        "return a.side == b.side",
    ],
)
def test_a_use_of_the_flow_is_no_question(body: str) -> None:
    assert asks_the_flow(ast.parse(f"def f(flow: Flow = LEVEL):\n    {body}")) == set()


def test_a_question_outside_a_function_is_found() -> None:
    assert asks_the_flow(ast.parse("TABLE = {LEVEL: 1}")) == {"<module>"}


FORMS = {
    "import ferrule.resolve": {"resolve"},
    "import ferrule.checks.pins": {"checks"},
    "from ferrule.checks import pins": {"checks"},
    "from ferrule import resolve": {"resolve"},
    "from ferrule import check_interlock": {"__init__"},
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
