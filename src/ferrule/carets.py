"""Fill in the source line and the caret of each frame of a finding, and the names in its hint.

A frame arrives with a Where and, when one token on the line is wrong, the
text of that token. `place()` reads the line and finds the caret:

1. When the frame has a token, the caret underlines an expression that is
   written as the token. A token in quotes, such as `"LS1"`, also matches
   the string written with single quotes. An attribute matches by its name
   alone, so `foo` matches the `foo` of `C1.foo`. A token that ends in `=`,
   such as `ends=`, matches the whole keyword argument `ends=(MAIN,)`. When
   the call gets the keyword from a dict, the caret underlines the dict, such
   as `**OVEN`. With several dicts, it underlines the one that has the key, as
   far as the source shows it (`_keys`). In a file that does not parse as
   Python, such as the lock, the token is found as text.
2. When the Where has a column, the copy of the token inside the Where's
   expression counts. If there is none, the first copy after the expression
   on its line counts, such as an `as` name after a call. A keyword argument
   after the expression belongs to another call, so it doesn't count. When
   the expression is the second of two chained calls, as in
   `LS1("1", gauge="14 AWG")(gauge="16 AWG")`, only the keywords of that
   call count. A copy before the expression never counts, so two findings
   about two places on one line keep two carets. If the expression spans
   several lines, the copy may be on a later line, and the frame moves to
   that line. The Where has only the first line of such an expression. So
   when two chained calls that span lines both have the keyword, none counts.
3. Without a token, or when no copy counts, the caret underlines the span
   of the Where, when the Where has a column.
4. Otherwise the frame shows the line with no caret. Its label then becomes
   the finding's problem line, so that the label is still printed.

The code in a hint names a device as the file that the finding points at
names it (`ferrule.hints`).
"""

from __future__ import annotations

import ast
import functools
import os
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path

from ferrule.findings import Finding, Frame, Where, finding, site
from ferrule.hints import Names

Read = Callable[[str], str | None]
# A way to place the nodes of an expression.
_At = Callable[[ast.expr | ast.keyword], Where]
_Spot = tuple[int, int, int, str]  # line, 0-based column, end column (characters), text
# The keywords of each call, each as (line, column, end column). The key is the start of the call and
# its end column, or None when the call spans several lines.
_Calls = dict[tuple[int, int, int | None], list[set[tuple[int, int, int]]]]
_Spots = tuple[dict[int, list[_Spot]], dict[tuple[int, int], tuple[int, int]], _Calls]


def place(
    findings: Iterable[Finding], read: Read, names: Callable[[str], Names] | None = None
) -> list[Finding]:
    """Return *findings* with the source line and caret of each frame filled in.

    *read* returns the text of a file, or None when it can't be read. A frame
    that already has its lines is left as it is. *names* returns the names
    that a file binds, for the code in the hints. Without it, a hint names
    each device by its tag.
    """
    index = _Index(read)
    placed = []
    for found in findings:
        if names is not None and found.fix is not None:
            found = replace(found, hint=found.fix.text(names(found.where.file)))
        placed.append(_place(found, index))
    return placed


def line_of(cls: type, name: str) -> Where | None:
    """Return where the body of *cls* itself assigns *name*, with the span of the name.

    A finding about a fact of a class, such as `part = "RS4N-DE"`, points
    there. Return None when the class's file can't be read or parsed, when
    no class statement in it matches *cls*, or when its body doesn't assign
    *name*. Call it while the class's module is in `sys.modules`.
    """
    found = _assigned(cls, name)
    if found is None:
        return None
    file, lines, target, _ = found
    return Where(
        file, target.lineno, _chars(lines, target.lineno, target.col_offset) + 1, len(name)
    )


def assigned_value(cls: type, name: str) -> tuple[ast.expr, _At] | None:
    """Return the value that the body of *cls* assigns to *name*, and a way to place its nodes.

    The function returned gives the Where of a node of the value, with its
    column and length in characters. A node over several lines runs to the
    end of its first line. Return None when `line_of` finds no assignment,
    or when the body only annotates *name*.
    """
    found = _assigned(cls, name)
    if found is None:
        return None
    file, lines, _, value = found
    return None if value is None else (value, _placed(file, lines))


def class_keyword(cls: type, name: str) -> Where | None:
    """Return where the class line of *cls* writes the keyword *name*, or None when it isn't found."""
    found = _statement(cls)
    if found is None:
        return None
    file, lines, stmt = found
    return next((_placed(file, lines)(k) for k in stmt.keywords if k.arg == name), None)


def is_dataclass_statement(cls: type) -> bool:
    """Say whether a `@dataclass` stands above the class statement of *cls* in the source."""
    found = _statement(cls)
    return found is not None and any(
        "dataclass" in ast.unparse(line) for line in found[2].decorator_list
    )


def _placed(file: str, lines: list[str]) -> _At:
    """Return the function that gives the Where of a node in *file*, whose lines are *lines*."""

    def at(node: ast.expr | ast.keyword) -> Where:
        start = _chars(lines, node.lineno, node.col_offset)
        if node.end_lineno == node.lineno and node.end_col_offset is not None:
            stop = _chars(lines, node.lineno, node.end_col_offset)
        else:
            stop = len(lines[node.lineno - 1].rstrip())
        return Where(file, node.lineno, start + 1, max(stop - start, 1))

    return at


def keys_of(cls: type, name: str) -> list[tuple[str, Where]]:
    """Return each key of the dict that the body of *cls* assigns to *name*, and where it is.

    The keys come in the order written, and a key written twice comes
    twice. The span of each key is the key as written, with its quotes, in
    characters. Only a key written as text counts. Return no keys when
    `line_of` finds no assignment, or when the value is not a dict written
    in place.
    """
    value, at = assigned_value(cls, name) or (None, None)
    if at is None or not isinstance(value, ast.Dict):
        return []
    return [
        (key.value, at(key))
        for key in value.keys
        if isinstance(key, ast.Constant) and isinstance(key.value, str)
    ]


# What a key is made of when each read of it gives an equal key.
_STEADY = (
    *(ast.Constant, ast.Name, ast.Tuple, ast.expr_context, ast.JoinedStr, ast.FormattedValue),
    *(ast.BinOp, ast.operator, ast.UnaryOp, ast.USub),
)


def keys_twice(file: str, text: str, tree: ast.Module) -> list[Finding]:
    """Return a `key-twice` error for each key that a dict in *file* writes more than once.

    Python keeps only the last entry of a key, so the earlier ones are lost.
    Only the source, *text*, still shows them. *tree* is its syntax tree. The
    finding points at the last entry, and each lost entry has a frame. It
    does not matter whether the values are equal.

    Two limits:

    - A key counts when it is made of constants, names, tuples, f-strings and
      operators. An attribute such as `.nc`, an index, a call or a lambda can
      give another object each time, so a key that has one never counts.
    - Keys are compared as the file writes them. A key written in two ways,
      such as `K` and `"14"`, is not found.
    """
    at = _placed(file, lines_of(text))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        entries: dict[str, list[tuple[ast.expr, ast.expr]]] = {}
        for key, value in zip(node.keys, node.values, strict=True):
            if key is not None and all(isinstance(n, _STEADY) for n in ast.walk(key)):
                entries.setdefault(ast.dump(key), []).append((key, value))
        for *lost, (key, _) in entries.values():
            if lost:
                gone = " and ".join(f"{_code(text, k)}: {_code(text, v)}" for k, v in lost)
                label = (
                    f"{_code(text, key)} again, and Python keeps only the last entry, so the "
                    f"earlier {gone} {'is' if len(lost) == 1 else 'are'} lost"
                )
                hint = "give each entry a key of its own, or remove one of them"
                frames = (site(at(k), "the lost entry") for k, _ in lost)
                found.append(finding("key-twice", site(at(key), label), *frames, hint=hint))
    return found


def _code(text: str, node: ast.expr) -> str:
    """Return *node* as the file *text* writes it, on one line of at most 60 characters."""
    code = ast.get_source_segment(text, node)
    if code is None or "\n" in code:
        code = ast.unparse(node)
    return code if len(code) <= 60 else code[:57] + "..."


def repeated(cls: type) -> list[tuple[str, Where, Where]]:
    """Return each name that the body of *cls* assigns again, with its first place and the later one.

    Python keeps only the last value of the name, so only the source shows the
    earlier one. Return nothing when the class's source can't be found.
    """
    found = _statement(cls)
    if found is None:
        return []
    file, lines, stmt = found
    at = _placed(file, lines)
    places = [(t.id, at(t)) for t, value in _targets(stmt.body) if value is not None]
    first: dict[str, Where] = {}
    return [(name, first[name], at) for name, at in places if first.setdefault(name, at) is not at]


def lines_of(text: str) -> list[str]:
    """Return the lines of *text*, each without its end.

    Only a line break ends a line, as Python and TOML count them.
    `str.splitlines()` also splits at characters that stand inside a line,
    such as a form feed or U+2028.
    """
    *lines, last = re.split(r"\r\n|\n|\r", text)
    return [*lines, last] if last else lines


def _chars(lines: list[str], line: int, col: int) -> int:
    """Return the column in characters of *col*, a column in UTF-8 bytes on *line* of *lines*."""
    return len(lines[line - 1].encode("utf-8")[:col].decode("utf-8", "replace"))


def _assigned(cls: type, name: str) -> tuple[str, list[str], ast.Name, ast.expr | None] | None:
    """Return the file, its lines, the target and the value where the body of *cls* assigns *name*."""
    found = _statement(cls)
    if found is None:
        return None
    file, lines, stmt = found
    targets = _targets(stmt.body)
    return next(((file, lines, t, value) for t, value in targets if t.id == name), None)


def _statement(cls: type) -> tuple[str, list[str], ast.ClassDef] | None:
    """Return the file of *cls*, its lines and its class statement, or None."""
    file = getattr(sys.modules.get(cls.__module__), "__file__", None)
    try:
        lines, classes = _classes(file, os.stat(file).st_mtime_ns) if file else ([], {})
    except OSError:
        return None
    first = getattr(cls, "__firstlineno__", None)  # Python 3.13 and later
    found = [n for n, top in classes.get(cls.__qualname__, ()) if first in (None, top)]
    return (str(file), lines, found[0]) if len(found) == 1 else None


def _targets(stmts: list[ast.stmt]) -> Iterator[tuple[ast.Name, ast.expr | None]]:
    """Yield each name that *stmts* assign, with its value, or None for an annotation alone."""
    for stmt in stmts:
        match stmt:
            case ast.Assign(targets=targets, value=value):
                pass
            case ast.AnnAssign(target=target, value=value):
                targets = [target]
            case _:
                continue
        for t in targets:
            if isinstance(t, ast.Name):
                yield t, value


@functools.lru_cache(maxsize=32)
def _classes(file: str, stamp: int) -> tuple[list[str], dict[str, list[tuple[ast.ClassDef, int]]]]:
    """Return the lines of *file*, and map the qualified name of each class in it to its statements.

    Each statement comes with its first line, which counts its decorators.
    *stamp* is the file's modification time, so an edited file is parsed again.
    """
    try:
        text = Path(file).read_text(encoding="utf-8-sig")
        tree = ast.parse(text)
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return [], {}
    found: dict[str, list[tuple[ast.ClassDef, int]]] = {}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                top = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                found.setdefault(prefix + child.name, []).append((child, top))
                walk(child, f"{prefix}{child.name}.")
            elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                walk(child, f"{prefix}{child.name}.<locals>.")
            else:
                walk(child, prefix)

    walk(tree, "")
    return lines_of(text), found


def reader(texts: dict[str, str]) -> Read:
    """Return a reader that takes the text of a file from *texts*, else from the disk."""
    cache: dict[str, str | None] = dict(texts)

    def read(file: str) -> str | None:
        if file not in cache:
            try:
                cache[file] = Path(file).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError, ValueError):
                cache[file] = None
        return cache[file]

    return read


def _place(found: Finding, index: _Index) -> Finding:
    frames = []
    problem = found.problem
    for frame in found.frames:
        placed = frame if frame.lines else index.frame(frame)
        if placed.caret is None and placed.label:
            # Without a caret, the label is printed as the problem line.
            problem = problem or placed.label
            placed = replace(placed, label="")
        frames.append(placed)
    return replace(found, frames=tuple(frames), problem=problem)


class _Index:
    """The lines and expressions of each file that a finding points into."""

    def __init__(self, read: Read) -> None:
        self.read = read
        self.lines: dict[str, list[str] | None] = {}
        self.spots: dict[str, _Spots | None] = {}

    def frame(self, frame: Frame) -> Frame:
        where = frame.where
        lines = self._lines(where.file)
        if lines is None or not 0 < where.line <= len(lines):
            return frame
        found = self._token(where, lines, frame.token) if frame.token else None
        if found is None and where.col:
            found = (where.line, where.col - 1, where.length or 1)
        if found is None:
            return replace(frame, lines=(lines[where.line - 1].strip(),))
        line, col, length = found
        text = lines[line - 1].rstrip()
        indent = len(text) - len(text.lstrip())
        if not indent <= col < len(text):
            return replace(frame, lines=(lines[where.line - 1].strip(),))
        length = min(length, len(text) - col)
        return replace(
            frame,
            where=Where(where.file, line, col + 1, length),
            lines=(text[indent:],),
            caret=(0, col - indent, length),
        )

    def _lines(self, file: str) -> list[str] | None:
        if file not in self.lines:
            text = self.read(file)
            self.lines[file] = None if text is None else lines_of(text)
        return self.lines[file]

    def _token(self, where: Where, lines: list[str], token: str) -> tuple[int, int, int] | None:
        """Return the line, 0-based column and length of the copy of *token* that counts.

        Columns and lengths are counted in characters. Return None when no
        copy counts.
        """
        spots = self._spots(where.file)
        line = where.line
        ends: dict[tuple[int, int], tuple[int, int]] = {}
        if spots is None:
            text = lines[line - 1]
            found = [(line, m.start(), m.end(), token) for m in re.finditer(_bounded(token), text)]
        else:
            by_line, ends, _ = spots
            found = [s for s in by_line.get(line, ()) if s[3] == token]
        if not where.col:
            return None if not found else (line, found[0][1], found[0][2] - found[0][1])
        start = (line, where.col - 1)
        end = ends.get(start, (line, where.col - 1 + (where.length or 1)))
        if spots is not None:
            # An expression that runs onto later lines may hold the token there.
            for later in range(line + 1, end[0] + 1):
                found += [s for s in spots[0].get(later, ()) if s[3] == token]
        inside = [s for s in found if start <= (s[0], s[1]) and (s[0], s[2]) <= end]
        after = [s for s in found if (s[0], s[1]) >= end and s[0] in (line, end[0])]
        if spots is not None and token.endswith("="):
            # A keyword argument after the expression belongs to another call.
            after = []
            dicts = [
                s
                for n in range(line, end[0] + 1)
                for s in spots[0].get(n, ())
                if s[3] in ("**", "**" + token) and start <= (s[0], s[1]) and (s[0], s[2]) <= end
            ]
            calls, stop = spots[2], where.col - 1 + (where.length or 1)
            own = calls.get((*start, stop)) or calls.get((*start, None), [])
            own = [keys for keys in own if any(s[:3] in keys for s in inside + dicts)]
            if len(own) > 1:
                return None
            if own:
                inside = [s for s in inside if s[:3] in own[0]]
                dicts = [s for s in dicts if s[:3] in own[0]]
            with_key = [s for s in dicts if s[3] != "**"]
            for each in () if inside else (with_key, dicts):
                if len({s[:3] for s in each}) == 1:
                    inside = each
                    break
        for spot in inside or after:
            return spot[0], spot[1], spot[2] - spot[1]
        return None

    def _spots(self, file: str) -> _Spots | None:
        """Return the expressions of a Python file, or None when it does not parse."""
        if file not in self.spots:
            self.spots[file] = _expressions(self.read(file))
        return self.spots[file]


def _expressions(text: str | None) -> _Spots | None:
    """Return the one-line expressions of *text* by line, where each longer one ends, and the calls.

    The second dict maps the start of each expression that spans several
    lines to its end. Both are (line, column), with columns in characters.
    The third has the keywords of each call (`_Calls`).
    """
    if text is None:
        return None
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    lines = lines_of(text)

    def chars(line: int, col: int) -> int:
        return _chars(lines, line, col)

    named = _dicts(tree)
    out: dict[int, list[_Spot]] = {}
    ends: dict[tuple[int, int], tuple[int, int]] = {}
    calls: _Calls = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.expr | ast.keyword):
            continue
        line, last = node.lineno, node.end_lineno
        if last is None or node.end_col_offset is None or not 0 < line <= last <= len(lines):
            continue
        start, end = chars(line, node.col_offset), chars(last, node.end_col_offset)
        starts = [(line, start)]
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.end_lineno and func.end_col_offset:
                # A method call's own span starts at the method's name (names.span).
                name_end = chars(func.end_lineno, func.end_col_offset)
                starts.append((func.end_lineno, name_end - len(func.attr)))
            keywords = {
                (k.lineno, chars(k.lineno, k.col_offset), chars(k.lineno, k.end_col_offset or 0))
                for k in node.keywords
            }
            for key in starts:
                stop = end if key[0] == last else None
                calls.setdefault((*key, stop), []).append(keywords)
        if line != last:
            for key in starts:
                ends[key] = max(ends.get(key, (last, end)), (last, end))
            continue
        spots = out.setdefault(line, [])
        spots.append((line, start, end, lines[line - 1][start:end]))
        if isinstance(node, ast.Attribute):
            spots.append((line, end - len(node.attr), end, node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            spots.append((line, start, end, '"' + node.value + '"'))
        elif isinstance(node, ast.keyword) and node.arg is not None:
            spots.append((line, start, end, node.arg + "="))
        elif isinstance(node, ast.keyword):
            spots.append((line, start, end, "**"))
            keys = _keys(node.value, named)
            spots += [(line, start, end, f"**{key}=") for key in sorted(keys)]
    for spots in out.values():
        spots.sort(key=lambda s: (s[1], -s[2]))
    return out, ends, calls


def _dicts(tree: ast.Module) -> dict[str, ast.expr]:
    """Return the value of each name that *tree* assigns once, such as `OVEN = dict(...)`."""
    values: dict[str, list[ast.expr]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    values.setdefault(target.id, []).append(node.value)
    return {name: found[0] for name, found in values.items() if len(found) == 1}


def _keys(value: ast.expr, named: Mapping[str, ast.expr]) -> set[str]:
    """Return the keys that the source shows for the dict *value*, or none when it shows none.

    It reads `dict(gauge="14 AWG")`, `{"gauge": "14 AWG"}` and a name of
    *named* that has one of the two.
    """
    if isinstance(value, ast.Name):
        value = named.get(value.id, value)
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "dict":
        return {word.arg for word in value.keywords if word.arg is not None}
    if isinstance(value, ast.Dict):
        return {
            key.value
            for key in value.keys
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
    return set()


def _bounded(token: str) -> str:
    """Return a pattern for *token* that does not match inside a longer word."""
    before = r"(?<!\w)" if token[:1].isalnum() or token[:1] == "_" else ""
    after = r"(?!\w)" if token[-1:].isalnum() or token[-1:] == "_" else ""
    return before + re.escape(token) + after
