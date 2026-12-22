"""Paste the code of a hint into a drawing, as a reader does, and build the drawing again.

A hint can hold code for more than one place: a value for the words under the
caret, a statement of its own, or two statements that go together. `ways()`
gives the drawing with the code at each place that fits it.
"""

from __future__ import annotations

import ast
import itertools
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import ferrule
from ferrule.findings import Finding, Frame

# A hint of plain text that is nothing but a value to write, such as `write "24vdc"`.
_VALUE = re.compile(r'write (\w+="[^"]*"|"[^"]*")(?: or ("[^"]*"))?')


def codes_of(found: Finding) -> list[str]:
    """Return each piece of code in the hint of *found*, as the hint prints it."""
    if found.fix is None:
        value = _VALUE.fullmatch(found.hint)
        return [code for code in value.groups() if code] if value else []
    texts, rest = [], found.hint
    # The words between the pieces are the same before and after the names are filled in.
    parts = found.fix.parts
    for i, part in enumerate(parts):
        if isinstance(part, str):
            rest = rest.removeprefix(part)
            continue
        after = next((p for p in parts[i + 1 :] if isinstance(p, str)), None)
        assert after is not None or i == len(parts) - 1, (
            f"two pieces of code with no words: {parts}"
        )
        text = rest if after is None else rest[: rest.index(after)]
        rest = rest.removeprefix(text)
        texts.append(text)
    return texts


def parses(code: str) -> bool:
    """Say whether *code* is Python: a statement, an expression, or an argument of a call."""
    for text in (code, f"f({code})"):
        try:
            ast.parse(text)
        except SyntaxError:
            continue
        return True
    return False


def loose_names(codes: list[str], text: str) -> set[str]:
    """Return the names that *codes* read, and that neither they nor the drawing *text* bind."""
    spaces: dict[str, object] = {}
    exec("\n".join(_imports(text)), spaces)
    trees = []
    for code in codes:
        try:
            trees.append(ast.parse(code))
        except SyntaxError:
            trees.append(ast.parse(f"f({code})"))
    names = [node for tree in trees for node in ast.walk(tree) if isinstance(node, ast.Name)]
    bound = {node.id for node in names if isinstance(node.ctx, ast.Store)}
    drawing = {node.id for node in _bound(text)} | {
        node.name for node in ast.parse(text).body if isinstance(node, ast.ClassDef)
    }
    return {node.id for node in names} - bound - drawing - spaces.keys() - {"f"}


def tags_as_code(findings: list[Finding], tags: set[str]) -> list[str]:
    """Return each hint of plain text that writes one of *tags* where code goes, such as `C1.aux`.

    That is a tag with `.`, `[` or `(` after it. The hint must hold a `Code` for it, because
    the drawing file can bind the device to any name.
    """
    names = "|".join(sorted(map(re.escape, tags), key=len, reverse=True)) or "(?!)"
    code = re.compile(rf"(?<![\w\"'])(?:{names})(?:\.\w|[\[(])")
    return [found.hint for found in findings if found.fix is None and code.search(found.hint)]


def _imports(text: str) -> list[str]:
    body = ast.parse(text).body
    return [ast.unparse(node) for node in body if isinstance(node, ast.Import | ast.ImportFrom)]


def renamed(text: str) -> str:
    """Return *text* with each of its things bound to a snake_case name that is not its tag.

    `MTR1 = Motor("MTR1")` becomes `my_mtr1 = Motor("MTR1")`, and each use of the name follows.
    """
    ours = {node.id for node in _bound(text)}
    lines = text.splitlines(keepends=True)
    uses = [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Name) and n.id in ours]
    for node in sorted(uses, key=lambda n: (n.lineno, n.col_offset), reverse=True):
        line = lines[node.lineno - 1]
        at = node.col_offset
        name = f"my_{node.id.lower()}"
        lines[node.lineno - 1] = line[:at] + name + line[at + len(node.id) :]
    return "".join(lines)


def _bound(text: str) -> list[ast.Name]:
    """Return the names that the statements of *text* bind with `=` or `as`, also inside a block."""
    found: list[ast.Name] = []
    left: list[ast.stmt] = list(ast.parse(text).body)
    while left:
        node = left.pop()
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.With):
            targets = [item.optional_vars for item in node.items if item.optional_vars]
        if isinstance(node, ast.With | ast.For | ast.If):
            left += node.body
        found += [n for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)]
    return found


def ways(text: str, found: Finding) -> Iterator[str]:
    """Yield *text* with the code of the hint of *found* at each place where a reader can put it."""
    codes = codes_of(found)
    for frame in found.frames:
        spans = list(_spans(text, frame))
        for code in codes:
            for start, stop in spans:
                yield text[:start] + code + text[stop:]
                yield from _in_call(text, start, stop, code)
    statements = [code for code in codes if _is_statement(code)]
    lines = text.splitlines()
    first, last = _statement(text, found.where.line)
    start = re.match(r"\s*", lines[first - 1])
    indent = start[0] if start else ""
    for group in dict.fromkeys([*((code,) for code in statements), tuple(statements)]):
        if not group:
            continue
        inner = [indent + code for code in group]
        yield "\n".join([*lines[: first - 1], *inner, *lines[last:]]) + "\n"
        yield "\n".join([*lines[:last], *inner, *lines[last:]]) + "\n"
        yield "\n".join([*lines[: first - 1], *inner, *lines[first - 1 :]]) + "\n"
        yield "\n".join([*lines, *group]) + "\n"


def _in_call(text: str, start: int, stop: int, code: str) -> Iterator[str]:
    """Yield *text* with *code* written into the call or the declaration from *start* to *stop*.

    A reader keeps what the hint does not show. `M1.pin(Earth, PE)` replaces only the last call
    of `M1 = Motor("M1").spare("PE")`, and `Strip("TB1")` only the tag of `Strip("TB:1", T=...)`.
    A declaration in the hint keeps the `.pin()` that follows the marked call.
    """
    head, dot, call = code.partition(".")
    chained = re.fullmatch(r"(.*)\.\w+\([^()]*\)", text[start:stop], re.DOTALL)
    if dot and head.isidentifier() and chained is not None:
        yield text[:start] + chained[1] + "." + call + text[stop:]
    whole = re.fullmatch(r"([\w.\[\]]+\()[^()]*\)", text[start:stop])
    if whole is not None:
        yield text[:start] + whole[1] + code + ")" + text[stop:]
    shown = re.fullmatch(r"(\w+\()(.*)\)", code)
    first = re.match(r'(\w+\()"[^"]*"', text[start:stop])
    if shown is not None and first is not None and shown[1] == first[1]:
        yield text[:start] + shown[1] + shown[2] + text[start + first.end() :]
    line = text.rfind("\n", 0, start) + 1
    bound = re.fullmatch(r"\s*\w+\s*=\s*", text[line:start])
    if bound is not None:
        yield text[:line] + code + text[stop:]


def _is_statement(code: str) -> bool:
    try:
        (node,) = ast.parse(code).body
    except (SyntaxError, ValueError):
        return False
    value = node.value if isinstance(node, ast.Expr) else None
    return value is None or isinstance(value, ast.Call)


def _spans(text: str, frame: Frame) -> Iterator[tuple[int, int]]:
    """Yield the words under the caret of *frame*, then each item, call and statement around them."""
    if frame.caret is None:
        return
    lines = text.splitlines(keepends=True)
    starts = list(itertools.accumulate(map(len, lines), initial=0))
    at, col, length = frame.caret
    line = frame.where.line - 1 + at
    # A frame shows its lines without the indent that they share.
    col += max(lines[line].find(frame.lines[at]), 0)
    first = starts[line] + col
    yield first, first + length
    around = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.expr | ast.stmt | ast.keyword):
            assert node.end_lineno is not None and node.end_col_offset is not None
            # The drawings of the tests are ASCII, so a column in bytes is one in characters.
            start = starts[node.lineno - 1] + node.col_offset
            stop = starts[node.end_lineno - 1] + node.end_col_offset
            if start <= first and first + length <= stop:
                around.add((start, stop))
    yield from sorted(around, key=lambda span: span[1] - span[0])


def _statement(text: str, line: int) -> tuple[int, int]:
    """Return the first and the last line of the innermost statement around *line*."""
    around = [
        (node.lineno, node.end_lineno or node.lineno)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.stmt) and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]
    return max(around, key=lambda span: (span[0], -span[1]), default=(line, line))


def build(path: Path, text: str) -> list[Finding]:
    """Return the findings of the drawing *text*, built as the file *path*."""
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path)).findings


def clears(path: Path, text: str, found: Finding) -> str | None:
    """Return the drawing in which the code of the hint of *found* clears it, or None.

    The drawing may not have an error that *text* does not have.
    """
    before = _count(build(path, text))
    this = (found.code, found.level, found.message)
    for pasted in dict.fromkeys(ways(text, found)):
        try:
            after = _count(build(path, pasted))
        except Exception:  # the code is at a place where it doesn't fit
            continue
        added = [kind for kind in after - before if kind[1] == "error"]
        if after[this] < before[this] and not added:
            return pasted
    return None


def _count(findings: list[Finding]) -> Counter[tuple[str, str, str]]:
    # Two devices can have findings with one message, and the pasted line moves the lines after it.
    return Counter((f.code, f.level, f.message) for f in findings)
