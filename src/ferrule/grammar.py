"""The block grammar: Sheet, power, wire, load, sense, comment, Or and And.

Each block pushes a record onto the project's stack while its body runs.
`load()` and `sense()` attach to the innermost block. A mistake in how a row
is written becomes a finding. Only a `wire` with no enclosing `power` raises,
because the recorder can't say where such a wire starts.

Each element of a row is recorded at the line where the row names it, and
with the text the row wrote (`P24`, not `PWS1.pos`), read from the source.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Sequence
from typing import Any, Literal

from ferrule.context import current, user_frame, where
from ferrule.declare import Cable, Rail, Strip
from ferrule.device import ROLES, Device, Ref, to_element
from ferrule.findings import RecordError, Where
from ferrule.names import NOT_FOUND, call_args, with_target
from ferrule.parts import Pin, Through
from ferrule.project import (
    Element,
    Endpoint,
    Point,
    PowerBlock,
    RecordedProject,
    SheetBlock,
    Verb,
    WireBlock,
    _Comment,
    py_name,
)

_Arg = tuple[str | None, Where | None]


class And:
    """Contacts in series within one wire header, as in pyrung."""

    def __init__(self, *items: Any) -> None:
        self.where = where()
        project = current()
        args = _args(project, "And", len(items))
        self.items: list[Element | Or | And | Rail | Point] = []
        for i, (item, arg) in enumerate(zip(items, args, strict=True)):
            converted = _header_item(
                project, item, "And", allow_point=i == 0, at=self.where, arg=arg
            )
            if converted is not None:
                self.items.append(converted)

    def __repr__(self) -> str:
        return f"And({', '.join(_text(i) for i in self.items)})"


class Or:
    """Parallel branches within one wire header, as in pyrung.

    A branch may start at a rail or a named point: `Or(Sel.hand, And(FEED, Relay, Sel.auto))`.
    """

    def __init__(self, *branches: Any) -> None:
        self.where = where()
        project = current()
        args = _args(project, "Or", len(branches))
        self.branches: list[Element | Or | And | Rail | Point] = []
        for branch, arg in zip(branches, args, strict=True):
            converted = _header_item(
                project, branch, "Or", allow_point=True, at=self.where, arg=arg
            )
            if converted is not None:
                self.branches.append(converted)

    def __repr__(self) -> str:
        return f"Or({', '.join(_text(b) for b in self.branches)})"


class _Block:
    """Registers each block when it is called, so that one never entered is reported."""

    kind = ""

    def __init__(self) -> None:
        self.where = where()
        self._entered = False
        current()._called.append(self)


class Sheet(_Block):
    """`with Sheet("PLC"):` groups power blocks onto one drawing sheet.

    A sheet is layout only and never changes a connection. `show=` places
    generated drawings of strips and cables. `number=` overrides the number
    the build gives the sheet.
    """

    kind = "Sheet"

    def __init__(
        self, title: str, *, show: Sequence[Strip | Cable] = (), number: int | None = None
    ) -> None:
        super().__init__()
        self.title = title
        self.show = list(show)
        self.number = number

    def __enter__(self) -> Sheet:
        self._entered = True
        project = current()
        _dangling(project, None)
        if project._locations:
            project.report(
                "row-in-location",
                self.where,
                f'Sheet("{self.title}") is inside the Location block for '
                f"{project._locations[-1].name}, and a Location block holds declarations only.",
                "Close the Location block before you open the Sheet.",
            )
        if project._stack:
            project.report(
                "sheet-nested",
                self.where,
                f'Sheet("{self.title}") is inside another block.',
                "Close the enclosing block before you open the Sheet.",
            )
        show: list[Strip | Cable] = []
        for item in self.show:
            if isinstance(item, Strip | Cable):
                show.append(item)
            else:
                project.report(
                    "show-item",
                    self.where,
                    f'Sheet("{self.title}", show=[...]) lists {_text(item)}, '
                    "which is not a strip or a cable.",
                    "List only strips and cables in show=.",
                )
        self._block = SheetBlock(self.title, self.number, show, self.where, project.next_seq())
        project.sheets.append(self._block)
        project._stack.append(self._block)
        return self

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is None:
            _dangling(project, self._block)


class power(_Block):  # noqa: N801 (a word of the drawing language)
    """`with power(P24):` where a circuit starts: rails, supply outputs or named points.

    Three names start three lines. Inside a wire body it starts again from
    some of the lines or from a named point.
    """

    kind = "power"

    def __init__(self, *sources: Any) -> None:
        super().__init__()
        self._sources = sources
        self._args = _args(current(), "power", len(sources))

    def __enter__(self) -> None:
        self._entered = True
        project = current()
        target = with_target(project, sys._getframe(1))
        if target is not None and target is not NOT_FOUND:
            name = ast.unparse(target)  # ty: ignore[invalid-argument-type]
            project.report(
                "power-as",
                self.where,
                f"power() has no end to name, so `as {name}` names nothing.",
                f"Remove `as {name}`. To name the end of a wire, write with wire(...) as {name}:",
            )
        parent = project._stack[-1] if project._stack else None
        if project._locations:
            _in_location(project, "power()", self.where)
        elif parent is None:
            project.report(
                "row-outside-sheet",
                self.where,
                "power() is not inside a Sheet.",
                'Put it in a sheet: with Sheet("Title"): with power(...): ...',
            )
        if not self._sources:
            project.report(
                "power-empty",
                self.where,
                "power() names no starting point.",
                "Give it a rail, a supply output or a named point: power(P24).",
            )
        sources: list[Rail | Point | Element] = []
        for item, arg in zip(self._sources, self._args, strict=True):
            source = _source(project, item, self.where, arg)
            if source is not None:
                sources.append(source)
        block = PowerBlock(
            sources, self.where, project.next_seq(), comment=_take_comment(project, parent)
        )
        if parent is not None:
            parent.body.append(block)
        project._blocks.append(block)
        project._stack.append(block)
        self._block = block

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is not None:
            return
        _dangling(project, self._block)
        if not self._block.body and self._block not in project._tried:
            names = ", ".join(_text(s) for s in self._block.sources) or "nothing"
            project.report(
                "empty-power",
                self.where,
                f"The power block from {names} feeds nothing.",
                "Add a wire, load or sense to its body, or remove the block.",
            )


class wire(_Block):  # noqa: N801 (a word of the drawing language)
    """`with wire(LS1("1")):` the devices that current passes through, in order.

    The body is what the wire feeds. `as NAME` names the point at the end of
    the wire, and `as (A, B, C)` names each line of a three-line wire.
    """

    kind = "wire"

    def __init__(self, *items: Any) -> None:
        super().__init__()
        self._items = items
        self._args = _args(current(), "wire", len(items))

    def __enter__(self) -> Any:
        self._entered = True
        project = current()
        frame = sys._getframe(1)
        parent = project._stack[-1] if project._stack else None
        if not isinstance(parent, PowerBlock | WireBlock):
            raise RecordError(
                self.where,
                "wire() is not inside a power block, so nothing says where its circuit "
                "starts. Put it in one: with power(P24): with wire(...): ...",
            )
        if project._locations:
            _in_location(project, "wire()", self.where)
        if not self._items:
            project.report(
                "wire-empty",
                self.where,
                "wire() names no device.",
                "List the devices the current passes through: wire(LS1).",
            )
        header: list[Element | Or | And] = []
        for item, arg in zip(self._items, self._args, strict=True):
            converted = _header_item(
                project, item, "wire", allow_point=False, at=self.where, arg=arg
            )
            if isinstance(converted, Element | Or | And):
                header.append(converted)
        block = WireBlock(
            header, self.where, project.next_seq(), comment=_take_comment(project, parent)
        )
        parent.body.append(block)
        project._blocks.append(block)
        project._stack.append(block)
        self._block = block
        return self._bind(project, frame)

    def _bind(self, project: RecordedProject, frame: Any) -> Any:
        """Return what `as` binds: a Point, or a tuple shaped like the target."""
        target = with_target(project, frame)
        block = self._block
        if target is None:
            return None
        points: list[Point] = []

        def point(name: str | None) -> Point:
            made = Point(name, block, len(points), self.where)
            points.append(made)
            return made

        if isinstance(target, ast.Name):
            bound: Any = point(target.id)
        elif isinstance(target, ast.Tuple | ast.List) and all(
            isinstance(e, ast.Name) for e in target.elts
        ):
            bound = tuple(point(e.id) for e in target.elts)  # ty: ignore[missing-attribute]
        elif target is NOT_FOUND:
            project.report(
                "no-source",
                self.where,
                "The recorder can't read the source of this file, so it can't see whether "
                "this wire has an `as` name. The wire's end is recorded without a name.",
                "Record the drawing from a file on disk with ferrule.record(path).",
                level="warning",
            )
            bound = point(None)
        else:
            project.report(
                "as-target",
                self.where,
                f"The `as` target of this wire, {ast.unparse(target)}, is not a name "  # ty: ignore[invalid-argument-type]
                "or a tuple of names.",
                "Write `as NAME`, or `as (A, B, C)` to name each line of a three-line wire.",
            )
            # Bind unnamed points in the target's shape, so that unpacking still works.
            bound = _unnamed(target, point)  # ty: ignore[invalid-argument-type]
        block.points = tuple(points)
        project.points.extend(points)
        return bound

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is not None:
            return
        block = self._block
        _dangling(project, block)
        if block.body or block in project._tried:
            return
        if not any(p.name for p in block.points):
            project.report(
                "open-wire",
                self.where,
                f"The wire through {_header_text(block)} has an empty body and no name, "
                "so the circuit stops there.",
                "Add what it feeds to the body, or name its end with `as NAME` and start "
                "from it elsewhere with power(NAME).",
            )


def _unnamed(target: ast.expr, point: Any) -> Any:
    if isinstance(target, ast.Tuple | ast.List):
        out: list[Any] = []
        for elt in target.elts:
            # A starred name takes the rest of the tuple. One point fills it.
            out.append(point(None) if isinstance(elt, ast.Starred) else _unnamed(elt, point))
        return tuple(out)
    return point(None)


def load(*items: Any) -> None:
    """End the row on something that consumes power: a coil, lamp, motor, or a Transform."""
    _endpoint("load", items)


def sense(*items: Any) -> None:
    """End the row on an input that something reads, digital or analog."""
    _endpoint("sense", items)


def comment(text: str) -> None:
    """Describe the next row. The renderer puts it in the row's description column."""
    project = current()
    at = where()
    parent = project._stack[-1] if project._stack else None
    pending = project._comment
    if pending is not None and pending.parent is parent:
        project.report(
            "comment-twice",
            at,
            f"Two comment() calls in a row: {pending.text!r} at {pending.where}, then {text!r}.",
            "Keep one. A comment describes the row after it.",
        )
        return
    project._comment = _Comment(str(text), at, parent)


def finish(project: RecordedProject) -> None:
    """Report what can only be decided once the whole file has run."""
    if project._comment is not None:
        _report_dangling(project, project._comment)
        project._comment = None
    for block in project._called:
        if not block._entered:
            project.report(
                "not-a-block",
                block.where,
                f"{block.kind}(...) is called without `with`, so it records nothing.",
                f"Write it as a block: with {block.kind}(...): ...",
            )
    used = _used_points(project)
    for wire_block in _wires(project):
        if wire_block.body or not any(p.name for p in wire_block.points):
            continue
        if not any(p in used for p in wire_block.points):
            names = ", ".join(p.name for p in wire_block.points if p.name)
            project.report(
                "unused-point",
                wire_block.where,
                f"{names} names the end of a wire with an empty body, and nothing uses it. "
                "No power() starts from it, and no .pin() connects to it.",
                f"Start a block from it with power({names}), pin a device to it, or give "
                "the wire a body.",
            )


# ── helpers ────────────────────────────────────────────────────────────


def _args(project: RecordedProject, name: str, count: int) -> list[_Arg]:
    """Return the text and position of each argument the running call was given."""
    frame = user_frame()
    found = call_args(project, frame, name) if frame is not None else None
    if frame is None or found is None or len(found) != count:
        return [(None, None)] * count
    file = frame.f_code.co_filename
    return [(text, Where(file, line)) for text, line in found]


def _element(
    project: RecordedProject, item: Ref | Device, verb: Verb, at: Where, arg: _Arg
) -> Element:
    text, arg_at = arg
    element = to_element(item, verb, at=arg_at or at, written=text)
    check_element(project, element, verb)
    return element


def _endpoint(verb: Literal["load", "sense"], items: tuple[Any, ...]) -> None:
    project = current()
    at = where()
    args = _args(project, verb, len(items))
    parent = project._stack[-1] if project._stack else None
    if isinstance(parent, PowerBlock | WireBlock):
        # Whatever goes wrong below, the row tried to feed this block.
        project._tried.add(parent)
    if project._locations:
        _in_location(project, f"{verb}()", at)
        return
    if not isinstance(parent, PowerBlock | WireBlock):
        project.report(
            "endpoint-outside-row",
            at,
            f"{verb}() is not inside a power or wire block.",
            f"Put it in the body of the block that feeds it: with power(P24): {verb}(...).",
        )
        return
    if len(items) != 1:
        project.report(
            "endpoint-count",
            at,
            f"{verb}() was given {len(items)} items, and a row ends on one.",
            f"Write one {verb}() for each, each in the body of the block that feeds it.",
        )
        return
    item = items[0]
    if not isinstance(item, Ref | Device):
        _bad_item(project, verb, item, at)
        return
    element = _element(project, item, verb, at, args[0])
    parent.body.append(
        Endpoint(verb, element, at, project.next_seq(), comment=_take_comment(project, parent))
    )


def _source(
    project: RecordedProject, item: Any, at: Where, arg: _Arg
) -> Rail | Point | Element | None:
    if isinstance(item, Rail | Point):
        return item
    if isinstance(item, Ref | Device):
        return _element(project, item, "power", at, arg)
    _bad_item(project, "power", item, at)
    return None


def _header_item(
    project: RecordedProject, item: Any, where_in: str, *, allow_point: bool, at: Where, arg: _Arg
) -> Element | Or | And | Rail | Point | None:
    if isinstance(item, Ref | Device):
        return _element(project, item, "wire", at, arg)
    if isinstance(item, Or):
        return item
    if isinstance(item, And):
        first = item.items[0] if item.items else None
        if isinstance(first, Rail | Point) and where_in != "Or":
            _point_in_header(project, first, where_in, at)
        return item
    if isinstance(item, Rail | Point) and allow_point:
        return item
    if isinstance(item, Rail | Point):
        _point_in_header(project, item, where_in, at)
        return None
    _bad_item(project, where_in, item, at)
    return None


def _point_in_header(
    project: RecordedProject, item: Rail | Point, where_in: str, at: Where
) -> None:
    name = _text(item)
    project.report(
        "point-in-header",
        at,
        f"{where_in}({name}, ...): {name} is a point, and a wire header lists only the "
        "devices that current passes through.",
        f"Start from it with power({name}), or make it the first element of an Or branch.",
    )


_BAD_ITEM_FIX = {
    "power": "Start from a rail, a supply output or a named point: power(P24).",
    "load": "Name one device or part: load(C1.coil).",
    "sense": "Name one device part: sense(PLC1.x[1]).",
}


def _bad_item(project: RecordedProject, verb: str, item: Any, at: Where) -> None:
    fix = _BAD_ITEM_FIX.get(verb, "Name a device or one of its parts: wire(LS1).")
    project.report(
        "bad-item",
        at,
        f"{verb}() was given {_text(item)}, which is not a device or one of its parts.",
        fix,
    )


_ROLE_FIX = {
    "Through": "Put it in a wire() header: with wire({x}): ...",
    "Load": "End the row on it with load({x}).",
    "Transform": "End the row on it with load({x}).",
    "Input": "End the row on it with sense({x}).",
    "Source": "Start from it with power({x}).",
    "Port": 'Join it to another port with a Cable: Cable("eth1", ends=({x}, ...)).',
}
_VERB_TAKES = {
    "wire": "a wire() header lists only parts that current passes through",
    "power": "power() starts only from a Source, a rail or a named point",
    "load": "load() ends a row only on a Load or a Transform",
    "sense": "sense() ends a row only on an Input",
}
_ROLE_CODE = {
    "wire": "not-through",
    "power": "not-source",
    "load": "wrong-verb",
    "sense": "wrong-verb",
}


def check_element(project: RecordedProject, element: Element, verb: Verb) -> None:
    """Report a part that *verb* doesn't take, a misused `~`, or an empty label."""
    rec = element.device
    text = element.written or element.text
    name = py_name(rec.tag)
    if element.part is None:
        fitting = [n for n, p in rec.parts.items() if p.role in ROLES[verb]]
        example = f"{name}.{fitting[0]}" if fitting else f"{name}.<part>"
        project.report(
            "no-default",
            element.where,
            f"{verb}({text}) names the whole device, and {rec.type} has no default part "
            f"for {verb}().",
            f"Name the part, such as {example}. {name}'s parts: {', '.join(rec.parts)}.",
        )
        return
    part = rec.parts[element.part]
    plain = f"{name}.{element.part}" if not element.bare else name
    if part.role not in ROLES[verb]:
        project.report(
            _ROLE_CODE[verb],
            element.where,
            f"{verb}({text}): {plain} is a {part.role} part, and {_VERB_TAKES[verb]}.",
            _ROLE_FIX[part.role].format(x=text),
        )
    elif verb == "wire" and isinstance(part, Through):
        if element.nc and not part.contact:
            project.report(
                "no-nc",
                element.where,
                f"wire({text}): {plain} is not a contact, so it has no normally closed side.",
                f"Remove the ~ and write {plain}.",
            )
        elif element.nc and not part.nc:
            project.report(
                "no-nc",
                element.where,
                f"wire({text}): {plain} has no normally closed side.",
                f"Write {plain} for its normally open side, or use a contact with an NC side.",
            )
        elif not element.nc and not part.poles:
            project.report(
                "no-no",
                element.where,
                f"wire({text}): {plain} is normally closed only, and the plain name means the "
                "normally open side.",
                f"Write ~{plain}.",
            )
    elif element.nc:
        project.report(
            "no-nc",
            element.where,
            f"{verb}({text}): ~ marks the normally closed side of a contact in a wire() "
            f"header, and {verb}() takes no contact.",
            f"Remove the ~ and write {verb}({plain}).",
        )
    if any(label == "" for label in element.labels):
        project.report(
            "label-empty",
            element.where,
            f'{plain}("{",".join(element.labels)}") has an empty wire number.',
            'Write one number per line, separated by commas: C1("L4,L5,L6").',
        )


def _in_location(project: RecordedProject, what: str, at: Where) -> None:
    project.report(
        "row-in-location",
        at,
        f"{what} is inside the Location block for {project._locations[-1].name}, "
        "and a Location block holds declarations only.",
        "Close the Location block, and put the row in a Sheet.",
    )


def _take_comment(project: RecordedProject, parent: object) -> str | None:
    pending = project._comment
    if pending is not None and pending.parent is parent:
        project._comment = None
        return pending.text
    return None


def _dangling(project: RecordedProject, parent: object) -> None:
    pending = project._comment
    if pending is not None and pending.parent is parent:
        _report_dangling(project, pending)
        project._comment = None


def _report_dangling(project: RecordedProject, pending: _Comment) -> None:
    project.report(
        "comment-dangling",
        pending.where,
        f"comment({pending.text!r}) has no row after it.",
        "Put it directly above the power, wire, load or sense that it describes.",
    )


def _used_points(project: RecordedProject) -> set[Point]:
    used: set[Point] = set()

    def header(items: Sequence[Any]) -> None:
        for item in items:
            if isinstance(item, Point):
                used.add(item)
            elif isinstance(item, Or):
                header(item.branches)
            elif isinstance(item, And):
                header(item.items)

    # Every block, including one outside a sheet (a finding already says so).
    for block in project._blocks:
        if isinstance(block, PowerBlock):
            used.update(s for s in block.sources if isinstance(s, Point))
        else:
            header(block.header)
    # A power() written without `with` names its points too. A finding says so,
    # and calling those points unused as well would only confuse.
    for called in project._called:
        if isinstance(called, power) and not called._entered:
            used.update(s for s in called._sources if isinstance(s, Point))
    used.update(d.target for d in project.pin_decls if isinstance(d.target, Point))
    return used


def _wires(project: RecordedProject) -> list[WireBlock]:
    return [b for b in project._blocks if isinstance(b, WireBlock)]


def _header_text(block: WireBlock) -> str:
    return ", ".join(_text(i) for i in block.header) or "nothing"


def _text(item: Any) -> str:
    if isinstance(item, Element):
        return item.written or item.text
    if isinstance(item, Ref):
        return item.text
    if isinstance(item, Rail):
        return item.name
    if isinstance(item, Point):
        return item.name or "an unnamed point"
    if isinstance(item, Device):
        return py_name(item.tag)
    if isinstance(item, Strip | Cable):
        return item.tag
    if isinstance(item, Pin):
        return f"the pin {item.name}"
    return repr(item)
