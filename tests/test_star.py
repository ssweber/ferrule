"""Each name that the star import of ferrule gives is one that some drawing writes.

A drawing file starts with `from ferrule import *`. The drawings are the examples, the
Python blocks of each page of the docs, and the drawing files that the tests write. A name
counts only where it stands outside a class, because the body and the bases of a class
belong to a device type, and a file that writes a type imports its primitives by name.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import ferrule

ROOT = Path(__file__).parent.parent
STAR = "from ferrule import *"


def drawings() -> Iterator[str]:
    """Yield the text of each drawing file, or the piece of one, that the repo holds."""
    for path in sorted((ROOT / "examples").rglob("*.py")):
        yield path.read_text(encoding="utf-8")
    for page in sorted((ROOT / "docs").rglob("*.md")):
        blocks = re.findall(r"^```python\n(.*?)^```$", page.read_text("utf-8"), re.M | re.S)
        if any(STAR in block for block in blocks):
            yield "\n".join(blocks)
    for path in sorted(Path(__file__).parent.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path.name == Path(__file__).name or STAR not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield node.value


def written(text: str) -> set[str]:
    """Return the names that *text* writes outside a class.

    A test often writes a drawing in pieces, and a piece may not parse as Python. Then
    each word of the piece counts, except the lines of a class.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set(re.findall(r"\w+", "\n".join(outside_classes(text))))
    return names(tree)


def names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.ClassDef):
        return set()
    found = {node.id} if isinstance(node, ast.Name) else set()
    for child in ast.iter_child_nodes(node):
        found |= names(child)
    return found


def outside_classes(text: str) -> Iterator[str]:
    """Yield the lines of *text* that are not in a class statement or its body."""
    indent: int | None = None
    for line in text.splitlines():
        depth = len(line) - len(line.lstrip())
        if indent is not None and (not line.strip() or depth > indent):
            continue
        indent = None
        if re.match(r"\s*class\s", line):
            indent = depth
            continue
        yield line


def test_every_name_of_the_star_import_is_written_by_a_drawing() -> None:
    used = set().union(*(written(text) for text in drawings()))
    assert [name for name in ferrule.__all__ if name not in used] == []


def test_a_name_in_a_class_is_not_written_by_the_drawing() -> None:
    valve = "class Valve(Device):\n    coil = Load('1', Return('2'))\n"
    drawing = valve + "\nwith panel:\n    v = Valve('SV1').pin(Earth, PE)\n"
    assert written(drawing) == {"panel", "v", "Valve", "Earth", "PE"}
    # The block of a `with` with no body does not parse.
    assert written(valve + "with wire(LS1):") == {"with", "wire", "LS1"}
