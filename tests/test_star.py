"""Each name that the star import of ferrule gives is one that some drawing writes.

A drawing file starts with `from ferrule import *`. The drawings are the examples, the
Python blocks of each page of the docs, and the drawing files that the tests write. A test
writes a drawing as string constants, and a constant counts when it parses as Python and
uses a word of the language, a declaration or a type that ferrule ships. A docstring, a
message or a hint does not.

A name counts only where the drawing uses it and does not define it: an import, a class, an
assignment or an `as` defines a name. A name in a class or a function does not count either.
A class is a device type. A function in a drawing builds the parts of a type. A file that
writes a type imports its primitives by name.
"""

from __future__ import annotations

import ast
import re
import textwrap
import warnings
from collections.abc import Iterator
from pathlib import Path

import ferrule
from ferrule.hardware import automationdirect, generic

ROOT = Path(__file__).parent.parent
STAR = "from ferrule import *"
# The words that make a string of a test a piece of a drawing. A message or a hint calls none.
DRAWING_WORDS = {"Location", "Rail", "Sheet", "Strip", "Cable", "Project"}
DRAWING_WORDS |= {"power", "wire", "load", "sense", "feed"}
DRAWING_CALLS = {"pin", "spare", "mount"}
# A declaration of a type that ferrule ships, such as GasValve("SV1"), is drawing text too.
WORDS = DRAWING_WORDS | set(generic.__all__) | set(automationdirect.__all__)
# Names that only a device type, a check or a calculation writes. Each was in the star import
# before #278.
MOVED = ("REQUIRED", "Device", "Each", "PartOption", "Ref")
MOVED += ("Attach", "Bus", "Connector", "Contact", "Decl", "Faces", "Group", "Input", "Joins")
MOVED += ("Jumper", "Load", "Pin", "Port", "Reference", "Source", "Through", "Transform")
MOVED += ("HP", "VA", "Amps", "Watts", "DeviceView", "PartView", "Finding", "finding", "site")
MOVED += ("Host", "Where", "check_interlock")


def parsed(text: str) -> ast.Module | None:
    """Return the tree of *text*, dedented, or None when it is no Python."""
    with warnings.catch_warnings():
        # A message with a backslash or a number in it is no drawing, and its warning is noise.
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            return ast.parse(textwrap.dedent(text))
        except (SyntaxError, UnicodeEncodeError):
            # A text with half of a surrogate pair in it can't be encoded.
            return None


def drawings() -> Iterator[ast.Module]:
    """Yield the tree of each drawing file, or of each piece of one, that the repo holds."""
    for path in sorted((ROOT / "examples").rglob("*.py")):
        if path.name.startswith("test_"):
            continue
        tree = parsed(path.read_text(encoding="utf-8"))
        assert tree is not None, path
        yield tree
    for page in sorted((ROOT / "docs").rglob("*.md")):
        blocks = re.findall(r"^```python\n(.*?)^```$", page.read_text("utf-8"), re.M | re.S)
        if any(STAR in block for block in blocks):
            for block in blocks:
                tree = parsed(block)
                assert tree is not None, f"{page.name}: a Python block does not parse"
                yield tree
    for path in sorted(Path(__file__).parent.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path.name == Path(__file__).name or STAR not in text:
            continue
        docs = docstrings(ast.parse(text))
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                tree = None if node.lineno in docs else parsed(node.value)
                if tree is not None and is_drawing(tree):
                    yield tree


def docstrings(tree: ast.Module) -> set[int]:
    """Return the first line of each docstring in *tree*."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(body[0].lineno)
    return found


def is_drawing(tree: ast.Module) -> bool:
    """Return True when *tree* uses a word of the language, a declaration or a shipped type."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "ferrule":
            return True
        # A word counts where the text calls it, or reads from it as in Rail.supply. A header
        # of a CSV that names the column Sheet is no drawing.
        named = node.func if isinstance(node, ast.Call) else None
        if isinstance(node, ast.Attribute):
            if node.attr in DRAWING_CALLS:
                return True
            named = node.value
        if isinstance(named, ast.Name) and named.id in WORDS:
            return True
    return False


def written(tree: ast.Module) -> set[str]:
    """Return the names that *tree* uses outside a class or a function and does not define."""
    used: set[str] = set()
    defined: set[str] = set()
    walk(tree, used, defined)
    return used - defined


def walk(node: ast.AST, used: set[str], defined: set[str]) -> None:
    if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
        defined.add(node.name)
        return
    if isinstance(node, ast.Set) and all(isinstance(e, ast.Name) for e in node.elts):
        # A field of a template that the test fills with str.format, such as {motor}.
        return
    if isinstance(node, ast.Import | ast.ImportFrom):
        defined.update((a.asname or a.name).split(".")[0] for a in node.names)
    elif isinstance(node, ast.Name):
        (used if isinstance(node.ctx, ast.Load) else defined).add(node.id)
    for child in ast.iter_child_nodes(node):
        walk(child, used, defined)


def names_used() -> set[str]:
    return set().union(*(written(tree) for tree in drawings()))


def test_every_name_of_the_star_import_is_written_by_a_drawing() -> None:
    used = names_used()
    assert [name for name in ferrule.__all__ if name not in used] == []


def test_a_name_that_only_a_type_writes_is_written_by_no_drawing() -> None:
    # Each of these would pass the test above if it went back into ferrule.__all__.
    assert sorted(names_used() & set(MOVED)) == []


def test_a_name_in_a_class_a_function_or_a_definition_is_not_written_by_the_drawing() -> None:
    text = (
        "from ferrule.parts import Load\n"
        "class Valve(Device):\n    coil = Load('1', Return('2'))\n"
        "def coil(draw):\n    return Load('1', Return('2'), draw=draw)\n"
        "VA, = Rail.supply('A')\n"
        "with panel:\n    v = Valve('SV1').pin(Earth, VA)\n"
        "with wire({motor}): load(v)\n"
    )
    tree = parsed(text)
    assert tree is not None
    assert written(tree) == {"Rail", "panel", "Earth", "wire", "load"}


def test_a_message_or_a_docstring_is_no_drawing() -> None:
    texts = ("per_point=Amps(-1)", "Load(R1)", "HP gives no current", "50 VA")
    for text in (*texts, "Wire,From,To,Color,Gauge,Kind,Sheet,Source"):
        tree = parsed(text)
        assert tree is None or not is_drawing(tree), text
    assert docstrings(ast.parse('"""Each Device."""\ndef f():\n    """A site."""\n')) == {1, 3}
