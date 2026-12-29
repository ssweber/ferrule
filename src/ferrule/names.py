"""Read the source of the statement that is running: `as` targets, call arguments, columns.

Python does not tell a context manager the name its result is bound to, or a
function how its arguments were written. The recorder finds the instruction
the caller's frame is running, reads its source position, and looks up the
node at that position in the file's syntax tree.

A call's position is the span of the call expression. A `with` item's
position is the span of its context expression on Python 3.12 and later. On
3.11 it is the span of the whole `with` statement, which every item of the
statement shares. The compiler emits one BEFORE_WITH per item, in order, so
counting the earlier BEFORE_WITH instructions at that position picks the item.
Run with `-X no_debug_ranges`, positions have lines but no columns, and the
lookup matches on the line.

Python gives columns in UTF-8 bytes. A Where counts them in characters, so
each column is converted with the text of its line.
"""

from __future__ import annotations

import ast
import dis
import io
import linecache
import tokenize
import weakref
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from types import CodeType, FrameType
from typing import Any

from ferrule.findings import Where
from ferrule.project import RecordedProject, SideWord

NOT_FOUND = object()
"""Returned when the source of the running file can't be read or matched."""

_Span = tuple[Any, Any, Any, Any]
_positions: weakref.WeakKeyDictionary[CodeType, list[_Span]] = weakref.WeakKeyDictionary()
_BEFORE_WITH = dis.opmap.get("BEFORE_WITH")
_UNPACK, _UNPACK_STAR = dis.opmap.get("UNPACK_SEQUENCE"), dis.opmap.get("UNPACK_EX")
_EXTENDED_ARG = dis.opmap.get("EXTENDED_ARG")


def _by_line() -> defaultdict[int, list[Any]]:
    return defaultdict(list)


@dataclass
class _Source:
    text: str
    lines: list[str] = field(default_factory=list)
    items: dict[_Span, ast.withitem] = field(default_factory=dict)
    statements: dict[_Span, list[ast.withitem]] = field(default_factory=dict)
    statements_at: defaultdict[int, list[ast.withitem]] = field(default_factory=_by_line)
    items_at: defaultdict[int, list[ast.withitem]] = field(default_factory=_by_line)
    calls: dict[_Span, ast.Call] = field(default_factory=dict)
    calls_end: dict[tuple[Any, Any], ast.Call] = field(default_factory=dict)
    calls_at: defaultdict[int, list[ast.Call]] = field(default_factory=_by_line)
    marked: dict[_Span, ast.Call | ast.Subscript] = field(default_factory=dict)
    """The call or the index on each expression that has one, by the span of the expression."""
    tree: ast.Module | None = None

    @cached_property
    def parents(self) -> dict[ast.AST, ast.AST]:
        """The node that holds each node of the file."""
        nodes = ast.walk(self.tree) if self.tree is not None else ()
        return {child: node for node in nodes for child in ast.iter_child_nodes(node)}

    @cached_property
    def spans(self) -> dict[_Span, ast.expr | ast.stmt]:
        """The innermost node that has each span."""
        # An inner node comes after the node that holds it, so it wins when both have one span.
        return {_span(n): n for n in self.parents if isinstance(n, ast.expr | ast.stmt)}


@dataclass(frozen=True)
class Asked:
    """Where a file asks whether something is true, such as `start and estop.nc`.

    `ops` holds `ast.And`, `ast.Or` and `ast.Not` for each of these words in
    the expression. `test` is True for the test of an `if`, a `while` or a
    comprehension, which loses nothing. `named` is what the names in the
    expression mean, and `call` is the name of the call that the expression
    is an item of, or the keyword that it is for, such as `ret=`. When the source can't be read, only `at` is known.
    """

    at: Where
    ops: frozenset[type[ast.AST]] = frozenset()
    test: bool = False
    named: tuple[Any, ...] = ()
    call: str = ""


@dataclass(frozen=True)
class Written:
    """How a call writes one argument, and where.

    `text` is the source text on one line. `text` and `at` are None when the
    source can't be read. `items` holds the items of an argument that the
    call writes as a tuple or a list. For `CBL2[1, 2, 3]` it holds the place of each
    number, with no text.
    """

    text: str | None = None
    at: Where | None = None
    items: tuple[Written, ...] = ()


def with_target(project: RecordedProject, frame: FrameType) -> ast.expr | None | object:
    """Return the `as` target of the `with` item running in *frame*.

    Return None when the item has no `as`, and NOT_FOUND when the source or
    the item can't be found.
    """
    found = _position(project, frame)
    if found is None:
        return NOT_FOUND
    source, positions, index = found
    span = positions[index]
    item = None
    if span[2] is not None:
        item = source.items.get(span)
        candidates = source.statements.get(span)
    else:
        candidates = source.statements_at.get(span[0]) or source.items_at.get(span[0])
    if item is None:
        item = _pick(frame.f_code, positions, index, candidates)
    if item is None:
        return NOT_FOUND
    return item.optional_vars


def call_args(project: RecordedProject, frame: FrameType, name: str) -> list[Written] | None:
    """Return the source text and place of each positional argument of the call in *frame*.

    *name* is the function's name, used to match on the line when positions
    have no columns. Return None when the call can't be found, or when it
    unpacks arguments with `*`.
    """
    found = call_node(project, frame, name)
    if found is None:
        return None
    source, call = found
    if any(isinstance(a, ast.Starred) for a in call.args):
        return None
    file = frame.f_code.co_filename
    return [written_at(source, file, arg) for arg in call.args]


def call_keyword(
    project: RecordedProject, frame: FrameType, name: str, keyword: str
) -> Written | None:
    """Return the source text and place of the *keyword* argument of the call in *frame*.

    Return None when the call can't be found or does not write *keyword*.
    """
    found = call_node(project, frame, name)
    if found is None:
        return None
    source, call = found
    for kw in call.keywords:
        if kw.arg == keyword:
            return written_at(source, frame.f_code.co_filename, kw.value)
    return None


def written_at(source: _Source, file: str, arg: ast.expr) -> Written:
    """Return how the file writes *arg*, on one line, and where."""
    text = ast.get_source_segment(source.text, arg) or ast.unparse(arg)
    written = " ".join(text.split()) if "\n" in text else text
    items: tuple[Written, ...] = ()
    if isinstance(arg, ast.Tuple | ast.List) and not any(
        isinstance(e, ast.Starred) for e in arg.elts
    ):
        items = tuple(written_at(source, file, e) for e in arg.elts)
    elif isinstance(arg, ast.Subscript) and isinstance(arg.slice, ast.Tuple):
        items = tuple(Written(at=node_where(source, file, e)) for e in arg.slice.elts)
    return Written(written, node_where(source, file, arg), items)


def call_node(
    project: RecordedProject, frame: FrameType, name: str
) -> tuple[_Source, ast.Call] | None:
    """Return the source and the node of the call to *name* that *frame* is running.

    Return None when the call can't be found.
    """
    found = _position(project, frame)
    if found is None:
        return None
    source, positions, index = found
    span = positions[index]
    if span[2] is not None:
        # Python 3.12 and later give a method call the span from the method's name
        # to the closing bracket, so a call is also found by where it ends.
        call = source.calls.get(span) or source.calls_end.get((span[1], span[3]))
        if call is not None and _func_name(call) != name:
            call = None
    else:
        named = [c for c in source.calls_at.get(span[0], ()) if _func_name(c) == name]
        call = named[0] if len(named) == 1 else None
    return None if call is None else (source, call)


def call_text(project: RecordedProject, frame: FrameType | None, name: str) -> str | None:
    """Return the call to *name* that *frame* is running as the file writes it, on one line, or None."""
    found = None if frame is None else call_node(project, frame, name)
    if found is None:
        return None
    source, call = found
    text = ast.get_source_segment(source.text, call)
    # A line break in the call can follow a comment, and `unparse` drops both.
    return ast.unparse(call) if text is None or "\n" in text else text


def declared_text(project: RecordedProject, frame: FrameType | None, name: str) -> str | None:
    """Return the call to *name*, which declares a thing, when a hint can repeat it elsewhere.

    The classes in its arguments mean the same all over the file. Any other
    name, such as the variable of a loop or of a function, may not, so the
    result is then None.
    """
    found = None if frame is None else call_node(project, frame, name)
    if frame is None or found is None:
        return None
    for given in (*found[1].args, *found[1].keywords):
        for node in ast.walk(given):
            if isinstance(node, ast.Name) and not isinstance(frame.f_globals.get(node.id), type):
                return None
    return call_text(project, frame, name)


def unpacking(frame: FrameType) -> tuple[int, bool] | None:
    """Return how many names *frame* is unpacking a value into, and whether one more has a `*`.

    It is (4, False) for `R5, R6, R7, R8 = module.relays`, and (1, True) for
    `R5, *rest = module.relays`. An `__iter__` calls it with the frame that
    called it. Return None when that frame iterates for another reason, such
    as a `for` or a `list()`. The instruction tells the count, so the source
    is not needed.
    """
    raw, at = frame.f_code.co_code, frame.f_lasti
    if at < 0 or raw[at] not in (_UNPACK, _UNPACK_STAR):
        return None
    count, before, shift = raw[at + 1], at - 2, 8
    while before >= 0 and raw[before] == _EXTENDED_ARG:
        count |= raw[before + 1] << shift
        before, shift = before - 2, shift + 8
    if raw[at] == _UNPACK:
        return count, False
    # The low byte counts the names before the `*`, and the rest counts the names after it.
    return (count & 0xFF) + (count >> 8), True


def receiver_text(project: RecordedProject, frame: FrameType) -> str | None:
    """Return what the file writes the `~`, dot, call or index on that *frame* is running.

    Return None when the source can't be read or the expression has several lines.
    """
    found, place = _position(project, frame), span(project, frame)
    if found is None or place is None:
        return None
    source, positions, index = found
    line, col, length = place
    text = source.lines[line - 1][col - 1 : col - 1 + length]
    call = source.calls_end.get((positions[index][1], positions[index][3]))
    node: ast.expr | None = None
    if call is not None and not text.startswith(("~", "not ", "not(")):
        # Python 3.12 and later give the call of `TB1.P("7")` a span that starts at `P`.
        return ast.get_source_segment(source.text, call.func)
    try:
        node = ast.parse(text, mode="eval").body
    except SyntaxError:
        return None
    match node:
        case ast.UnaryOp(operand=on) | ast.Subscript(value=on) | ast.Attribute(value=on):
            return ast.get_source_segment(text, on)
        case _:
            return None


def marked_text(project: RecordedProject, frame: FrameType) -> str | None:
    """Return the expression that *frame* is running, with each call and index that follows it.

    It is `C1.nc.aux[2]("5")` while the `.aux` runs. Return None when the source can't be read.
    """
    found = _position(project, frame)
    if found is None:
        return None
    source, positions, index = found
    node = source.marked.get(positions[index])
    while node is not None and (after := source.marked.get(_span(node))) is not None:
        node = after
    if node is not None:
        return ast.get_source_segment(source.text, node)
    place = span(project, frame)
    if place is None:
        return None
    line, col, length = place
    return source.lines[line - 1][col - 1 : col - 1 + length]


def truth_test(project: RecordedProject, frame: FrameType) -> Asked | None:
    """Return the expression whose truth *frame* asks for, or None when it can't be read."""
    if (found := _position(project, frame)) is None:
        return None
    source, positions, index = found
    if (node := source.spans.get(positions[index])) is None:
        return None
    # Python 3.11 gives the span of the whole `if`, and later versions that of the test.
    test = isinstance(node, _TESTS)
    node = getattr(node, "test", node)
    while _word(parent := source.parents[node]):
        node = parent
    held = (getattr(parent, "test", None), getattr(parent, "guard", None))
    test = test or node in (*held, *getattr(parent, "ifs", ()))
    assert isinstance(node, ast.expr)
    ops, left = set(), [node]
    for one in left:
        if word := _word(one):
            ops.add(type(word))
            left += [each for each in ast.iter_child_nodes(one) if isinstance(each, ast.expr)]
    names = [one.id for one in ast.walk(node) if isinstance(one, ast.Name)]
    named = tuple(frame.f_locals.get(name, frame.f_globals.get(name)) for name in names)
    at = node_where(source, frame.f_code.co_filename, node)
    call = _func_name(parent) if isinstance(parent, ast.Call) else None
    if isinstance(parent, ast.keyword):
        call = f"{parent.arg}="
    return Asked(at, frozenset(ops), test, named, call or "")


_TESTS = (
    *(ast.If, ast.While, ast.IfExp, ast.Assert),
    *(ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
)


def _word(node: ast.AST) -> ast.boolop | ast.Not | None:
    """Return the `and`, the `or` or the `not` that *node* is, or None."""
    if isinstance(node, ast.BoolOp):
        return node.op
    return node.op if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) else None


def with_side(text: str, side: SideWord) -> str | None:
    """Return *text*, which names a contact, with *side* in its place: `C1.aux[2].nc("5")`.

    The place is after the last part or index, and before the wire number.
    *text* can have `~` or `not` before the name, or a side in another place.
    Return None when *text* is no name of a contact, or is on several lines.
    """
    named = _contact_name(text)
    return None if named is None else f"{named[0]}.{side}{named[1]}"


def without_side(text: str) -> str | None:
    """Return *text*, which names a contact, without each `.nc`, `.no`, `~` and `not`: `C1.aux("5")`.

    Return None when *text* has none of them. A variable can stand for the
    contact and its side, as in `stop = PB1.contact.nc`.
    """
    named = _contact_name(text)
    return None if named is None or not named[2] else named[0] + named[1]


def number_of(text: str) -> str:
    """Return the wire number after the contact that *text* names, such as `("5")`, or nothing."""
    named = _contact_name(text)
    return "" if named is None else named[1]


def with_part(text: str, family: str | None, spot: str) -> str | None:
    """Return *text*, which names a contact, with *spot* in place of its last part: `mode.off_auto("5")`.

    *spot* is the dot and the name, such as ".off_auto", and *family* the part
    that *text* names now. It is None when *text* names a device alone. The
    result has no side and keeps the wire number. Return None when *text* is
    no name of a contact, or ends in a variable that stands for the part.
    """
    if (named := _contact_name(text)) is None:
        return None
    name, number, _ = named
    if family is None:
        return name + spot + number
    node = ast.parse(name, mode="eval").body
    if isinstance(node, ast.Subscript):
        node = node.value
    if not isinstance(node, ast.Attribute) or node.attr != family:
        return None
    return f"{ast.get_source_segment(name, node.value)}{spot}{number}"


def _contact_name(text: str) -> tuple[str, str, bool] | None:
    """Return the name of the contact that *text* writes, its wire number, and if it has a mark.

    A mark is `.nc`, `.no`, `~` or `not`. Return None when *text* is no name
    of a contact, or is on several lines.
    """
    try:
        node = ast.parse(text, mode="eval").body
    except SyntaxError:
        return None

    def code(part: ast.AST) -> str:
        return ast.get_source_segment(text, part) or ast.unparse(part)

    after: list[str] = []
    calls: list[str] = []
    marked = False
    while not isinstance(node, ast.Name):
        match node:
            case (
                ast.UnaryOp(op=ast.Invert() | ast.Not(), operand=on)
                | ast.Attribute(value=on, attr="nc" | "no")
            ):
                marked = True
            case ast.Attribute(value=on, attr=name):
                after.append(f".{name}")
            case ast.Subscript(value=on, slice=index):
                after.append(f"[{code(index)}]")
            case ast.Call(func=ast.Name(id="And" | "Or")):
                return None
            case ast.Call(func=on, args=args, keywords=keywords):
                call = f"({', '.join(map(code, [*args, *keywords]))})"
                # A call before the last part is no wire number, as in `relay("R1").contact`.
                sided = isinstance(on, ast.Attribute) and on.attr in ("nc", "no")
                numbered = sided or not after
                (calls if numbered else after).append(call)
            case _:
                return None
        node = on
    name, number = "".join([node.id, *reversed(after)]), "".join(reversed(calls))
    return None if "\n" in name + number else (name, number, marked)


def span(project: RecordedProject, frame: FrameType) -> tuple[int, int, int] | None:
    """Return the line, 1-based column and length of the expression that *frame* is running.

    The column and the length are counted in characters on the first line of
    the expression. Return None when the source or the column can't be found.
    """
    found = _position(project, frame)
    if found is None:
        return None
    source, positions, index = found
    line, end_line, col, end_col = positions[index]
    if col is None or end_col is None:
        return None
    call = source.calls.get(positions[index])
    func = call.func if call is not None else None
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call):
        if func.end_lineno is not None and func.end_col_offset is not None:
            # Python 3.11 gives every call in a chain such as `R1.pin(...).spare(...)`
            # a span from the start of the chain, so two calls would share one start.
            # A call whose receiver is a call starts at its method's name instead.
            line, col = func.end_lineno, func.end_col_offset - len(func.attr.encode("utf-8"))
    return _chars(source, line, end_line, col, end_col)


def node_where(source: _Source, file: str, node: ast.expr | ast.keyword) -> Where:
    """Return the place of *node*, with its column and length in characters."""
    line = node.lineno
    found = _chars(source, line, node.end_lineno, node.col_offset, node.end_col_offset)
    return Where(file, line) if found is None else Where(file, *found)


def _chars(
    source: _Source, line: int, end_line: int | None, col: int, end_col: int | None
) -> tuple[int, int, int] | None:
    """Return the line, 1-based column and length in characters of a span given in bytes."""
    if not source.lines:
        source.lines = source.text.splitlines()
    if not 0 < line <= len(source.lines):
        return None
    raw = source.lines[line - 1].encode("utf-8")
    start = len(raw[:col].decode("utf-8", "replace"))
    if end_line == line and end_col is not None:
        stop = len(raw[:end_col].decode("utf-8", "replace"))
    else:
        stop = _code_end(source.lines[line - 1])
    return line, start + 1, max(stop - start, 1)


def _code_end(text: str) -> int:
    """Return the column, in characters, where the code on the line *text* ends.

    A comment at the end of the line is not code. The line may open a
    bracket that a later line closes.
    """
    end = len(text.rstrip())
    last = 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(text.strip() + "\n").readline):
            if token.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE):
                continue
            if token.start[0] == 1 and token.type != tokenize.ENDMARKER:
                last = token.end[1]
    except (tokenize.TokenError, SyntaxError):
        pass
    if not last:
        return end
    return len(text) - len(text.lstrip()) + last


def _position(
    project: RecordedProject, frame: FrameType
) -> tuple[_Source, list[_Span], int] | None:
    code = frame.f_code
    positions = _positions.get(code)
    if positions is None:
        positions = _positions[code] = list(code.co_positions())
    index = frame.f_lasti // 2
    if not 0 <= index < len(positions) or positions[index][0] is None:
        return None
    source = _source(project, code.co_filename, frame)
    if source is None:
        return None
    return source, positions, index


def _pick(
    code: CodeType, positions: list[_Span], index: int, items: list[ast.withitem] | None
) -> ast.withitem | None:
    if not items:
        return None
    # When no item has an `as`, it makes no difference which one runs.
    if len(items) == 1 or all(item.optional_vars is None for item in items):
        return items[0]
    raw = code.co_code
    if _BEFORE_WITH is None or raw[2 * index] != _BEFORE_WITH:
        return None
    span = positions[index]
    earlier = sum(
        1 for unit in range(index) if raw[2 * unit] == _BEFORE_WITH and positions[unit] == span
    )
    return items[earlier] if earlier < len(items) else None


def _func_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _span(node: ast.expr | ast.stmt) -> _Span:
    return (node.lineno, node.end_lineno, node.col_offset, node.end_col_offset)


def _source(project: RecordedProject, filename: str, frame: FrameType) -> _Source | None:
    if filename in project._with_items:
        return project._with_items[filename]
    text = project._sources.get(filename)
    if text is None:
        # A sheet file may have changed since an earlier record read it.
        linecache.checkcache(filename)
        text = "".join(linecache.getlines(filename, frame.f_globals))
    source = None
    tree = None
    if text:
        try:
            tree = ast.parse(text, filename)
        except SyntaxError:
            tree = None
    if tree is not None:
        source = _Source(text, tree=tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.With | ast.AsyncWith):
                source.statements[
                    (node.lineno, node.end_lineno, node.col_offset, node.end_col_offset)
                ] = node.items
                source.statements_at[node.lineno].extend(node.items)
                for item in node.items:
                    source.items[_span(item.context_expr)] = item
                    source.items_at[item.context_expr.lineno].append(item)
            elif isinstance(node, ast.Call):
                source.calls[_span(node)] = node
                source.calls_end[(node.end_lineno, node.end_col_offset)] = node
                source.calls_at[node.lineno].append(node)
                source.marked[_span(node.func)] = node
            elif isinstance(node, ast.Subscript):
                source.marked[_span(node.value)] = node
    project._with_items[filename] = source
    return source


_REPEATS = (
    *(ast.For, ast.AsyncFor, ast.While),
    *(ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
    *(ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda),
)
"""The nodes whose names can mean one thing after another while the file runs."""


def bindings(tree: ast.Module) -> Counter[str]:
    """Return how often the file *tree* binds each name. `from x import *` binds none here.

    A name that a loop or a function binds counts twice, because both can run more than once.
    """
    found: Counter[str] = Counter()
    left: list[tuple[ast.AST, int]] = [(tree, 1)]
    while left:
        node, times = left.pop()
        name: str | None = None
        match node:
            case (
                ast.Name(id=name, ctx=ast.Store()) | ast.arg(arg=name) | ast.alias(asname=str(name))
            ):
                pass
            case ast.alias(name=dotted):
                name = dotted.partition(".")[0]
            case (
                ast.FunctionDef(name=name)
                | ast.AsyncFunctionDef(name=name)
                | ast.ClassDef(name=name)
                | ast.ExceptHandler(name=name)
                | ast.MatchAs(name=name)
                | ast.MatchStar(name=name)
                | ast.MatchMapping(rest=name)
            ):
                pass
        if name is not None:
            found[name] += times
        times = 2 if isinstance(node, _REPEATS) else times
        left += [(child, times) for child in ast.iter_child_nodes(node)]
    return found
