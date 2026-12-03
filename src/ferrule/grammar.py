"""The block grammar: Sheet, power, wire, load, sense, feed, comment, Or and And.

Each block pushes a record onto the project's stack while its body runs.
`load()`, `sense()` and `feed()` attach to the innermost block. A mistake in how a row
is written becomes a finding. Only a `wire` with no enclosing `power` raises,
because the recorder can't say where such a wire starts.

Each element of a row is recorded at the line where the row names it, and
with the text the row wrote (`DC_24V`, not `PWS1.pos`), read from the source.
Each use of a part in a row is an Element of its own. A file can name one
`And` or `Or` in several rows, so each use gets copies of its Elements.
"""

from __future__ import annotations

import ast
import copy
import sys
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, Literal, Self

from ferrule.context import _active, current, user_frame, where
from ferrule.declare import Cable, Rail, Strip
from ferrule.device import ROLES, Device, Ref, RefList, family_members, to_element
from ferrule.findings import RecordError, Where, site
from ferrule.names import NOT_FOUND, call_args, call_keyword, with_target
from ferrule.parts import Part, Pin, Terminal, Through
from ferrule.project import (
    DeviceRec,
    Element,
    Endpoint,
    Point,
    PowerBlock,
    RecordedProject,
    SheetBlock,
    Verb,
    WireBlock,
    _Comment,
    part_name,
    py_name,
)

_Arg = tuple[str | None, Where | None]


class _Group:
    """What `And` and `Or` share: `~` and a wire number belong on a contact, not on a group."""

    def __invert__(self) -> Self:
        current().report(
            "nc-point",
            site(where(), "~ on a group of contacts"),
            hint="write ~ on each contact that is normally closed, such as Or(~LS1, ~LS2)",
        )
        return self

    def __call__(self, *labels: object) -> Self:
        current().report(
            "label-point",
            site(where(), "wire number on a group of contacts"),
            hint='number the wire where it leaves a contact, such as Or(LS1("1"), LS2)',
        )
        return self


class And(_Group):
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


class Or(_Group):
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
            if converted is not None and _holds_terminal(converted):
                project.report(
                    "terminal-in-or",
                    site((arg[1] or self.where), "a terminal inside an Or"),
                    hint="end the branch at the terminal and name that point: "
                    "with wire(PB, TB[3]) as B: ..., then Or(C1.aux, B)",
                )
                converted = _drop_terminals(converted)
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
                site(self.where, f"inside the Location block for {project._locations[-1].name}"),
                hint="close the Location block before you open the Sheet",
            )
        if project._stack:
            project.report(
                "sheet-nested",
                site(self.where, "inside another block"),
                hint="close the enclosing block before you open the Sheet",
            )
        show: list[Strip | Cable] = []
        for item in self.show:
            if isinstance(item, Strip | Cable):
                show.append(item)
            else:
                project.report(
                    "show-item",
                    site(self.where, "not a strip or a cable", _text(item)),
                    hint="list only strips and cables in show=",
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
    """`with power(DC_24V):` where a circuit starts: rails, supply outputs or named points.

    A part that a row feeds can start a circuit too, from its load side. So
    can a terminal or a bank that a row lands on.
    Three names start three lines. Inside a wire body it starts again from
    some of the lines or from a named point. `ret=DC_0V` names the return
    rail of the block. When a row in the block ends on a part, the build
    lands that part's Return pins on it. A nested `power(..., ret=...)` names
    its own.
    """

    kind = "power"

    def __init__(self, *sources: Any, ret: Any = None) -> None:
        super().__init__()
        self._sources = sources
        self._ret = ret
        project = current()
        self._args = _args(project, "power", len(sources))
        self._ret_arg: _Arg = (None, None)
        frame = user_frame()
        if ret is not None and frame is not None:
            self._ret_arg = call_keyword(project, frame, "power", "ret") or (None, None)

    def __enter__(self) -> None:
        self._entered = True
        project = current()
        target = with_target(project, sys._getframe(1))
        if target is not None and target is not NOT_FOUND:
            name = ast.unparse(target)  # ty: ignore[invalid-argument-type]
            project.report(
                "power-as",
                site(self.where, "power() has no end to name", name),
                hint=f"remove `as {name}`, or name the end of a wire: with wire(...) as {name}:",
            )
        parent = project._stack[-1] if project._stack else None
        if project._locations:
            _in_location(project, "power()", self.where)
        elif parent is None:
            project.report(
                "row-outside-sheet",
                site(self.where, "not inside a Sheet"),
                hint='put it in a sheet: with Sheet("Title"): with power(...): ...',
            )
        if not self._sources:
            project.report(
                "power-empty",
                site(self.where, "no starting point"),
                hint="give it a rail, a supply output or a named point, such as power(DC_24V)",
            )
        sources: list[Rail | Point | Element] = []
        for item, arg in zip(self._sources, self._args, strict=True):
            source = _source(project, item, self.where, arg)
            if source is not None:
                sources.append(source)
        block = PowerBlock(
            sources, self.where, project.next_seq(), comment=_take_comment(project, parent)
        )
        if self._ret is not None:
            block.ret_at = self._ret_arg[1] or self.where
            block.ret = _ret(project, self._ret, self.where, self._ret_arg)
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
            project.report(
                "empty-power",
                site(self.where, "feeds nothing"),
                hint="add a wire, load, sense or feed to its body, or remove the block",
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
                "wire-outside-power",
                self.where,
                "not inside a power block, so nothing says where the circuit starts",
                "put it in one: with power(DC_24V): with wire(...): ...",
            )
        if project._locations:
            _in_location(project, "wire()", self.where)
        if not self._items:
            project.report(
                "wire-empty",
                site(self.where, "names no device"),
                hint="list the devices that the current passes through, such as wire(LS1)",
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
                problem="The recorder can't read this file, so this wire's end has no `as` name.",
                hint="record the drawing from a file on disk with ferrule.record(path)",
                level="warning",
            )
            bound = point(None)
        else:
            project.report(
                "as-target",
                site(
                    self.where,
                    "not a name or a tuple of names",
                    ast.unparse(target),  # ty: ignore[invalid-argument-type]
                ),
                hint="write `as NAME`, or `as (A, B, C)` to name each line of a three-line wire",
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
                site(self.where, "empty body and no name, so the circuit stops here"),
                hint="add what it feeds to the body, or name its end with `as NAME` and start "
                "from it with power(NAME)",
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


def feed(*items: Any) -> None:
    """End the row on a terminal, or on the line side of a part that passes the power on.

    `power()` on the part starts from its load side. A terminal or a bank is
    one point, so `power()` on it starts from the same point.
    """
    _endpoint("feed", items)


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
            pending.where,
            problem="Two comment() calls describe one row.",
            hint="keep one",
            level="warning",
        )
        return
    project._comment = _Comment(str(text), at, parent)


def _in_two_stacks(rec: DeviceRec) -> bool:
    """Say whether block *rec* is in the stack of more than one device.

    It is when more than one device lists it, or when it is fitted to a
    block that is.
    """
    if not rec.parts_on_host or not rec.hosts:
        return False
    return len(rec.hosts) > 1 or _in_two_stacks(rec.hosts[0])


def finish(project: RecordedProject) -> None:
    """Report what can only be decided once the whole file has run."""
    if project._comment is not None:
        _report_dangling(project, project._comment)
        project._comment = None
    for block in project._called:
        if not block._entered:
            project.report(
                "not-a-block",
                site(block.where, "called without `with`, so it records nothing"),
                hint=f"write it as a block: with {block.kind}(...): ...",
            )
    for rec in project.devices:
        if _in_two_stacks(rec):
            # No single device shows the block's parts, so findings use the block's own tag.
            rec.named_on = None
            rec.named_as = {}
            rec.shown_on = None
    used = _used_points(project)
    for wire_block in _wires(project):
        if wire_block.body or not any(p.name for p in wire_block.points):
            continue
        if not any(p in used for p in wire_block.points):
            named = [p.name for p in wire_block.points if p.name]
            names = ", ".join(named)
            project.report(
                "unused-point",
                site(
                    wire_block.where,
                    f"nothing uses {names}",
                    named[0] if len(named) == 1 else "",
                ),
                hint=f"start a block from it with power({names}), pin a device to it, or give "
                "the wire a body",
            )


# ── helpers ────────────────────────────────────────────────────────────


def _args(project: RecordedProject, name: str, count: int) -> list[_Arg]:
    """Return the text and position of each argument the running call was given."""
    frame = user_frame()
    found = call_args(project, frame, name) if frame is not None else None
    if frame is None or found is None or len(found) != count:
        return [(None, None)] * count
    return [(text, at) for text, at in found]


_BARE = {
    "power": "names a strip, and a circuit starts from one terminal",
    "feed": "names a strip, and a row ends on one terminal",
}
"""What `bare-strip` says about a verb that accepts no bare strip."""


def _element(
    project: RecordedProject, item: Ref | Device | Strip, verb: Verb, at: Where, arg: _Arg
) -> Element:
    text, arg_at = arg
    if isinstance(item, Strip):
        if verb != "wire" or not item._rec.separate:
            project.report(
                "bare-strip",
                site(arg_at or at, _BARE.get(verb, "names a strip with no separate terminal")),
                hint=item._use(),
            )
        return to_element(Ref(item, None), verb, at=arg_at or at, written=text)
    element = to_element(item, verb, at=arg_at or at, written=text)
    check_element(project, element, verb)
    return element


def _endpoint(verb: Literal["load", "sense", "feed"], items: tuple[Any, ...]) -> None:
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
            site(at, "not inside a power or wire block"),
            hint=f"put it in the body of the block that feeds it: with power(DC_24V): {verb}(...)",
        )
        return
    if len(items) != 1:
        project.report(
            "endpoint-count",
            site(at, f"{len(items)} items, and a row ends on one"),
            hint=f"write one {verb}() for each, in the body of the block that feeds it",
        )
        return
    item = items[0]
    if not isinstance(item, Ref | Device | Strip):
        _bad_item(project, verb, item, args[0][1] or at)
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
    if isinstance(item, Ref | Device | Strip):
        return _element(project, item, "power", at, arg)
    _bad_item(project, "power", item, arg[1] or at)
    return None


_RET_FIX = "give ret= one rail, supply output, terminal, bank or named point, such as ret=DC_0V"


def _ret(
    project: RecordedProject, item: Any, at: Where, arg: _Arg
) -> Rail | Point | Element | None:
    """Return the point that `ret=` names, or None after reporting a value that is not one."""
    text, arg_at = arg
    place = arg_at or at
    if isinstance(item, Rail | Point):
        return item
    if not isinstance(item, Ref | Device):
        if isinstance(item, RefList):
            _bare_family(project, item, place)
        else:
            project.report(
                "bad-item", site(place, "not a rail, supply output or point"), hint=_RET_FIX
            )
        return None
    element = to_element(item, "power", at=place, written=text)
    role = element.device.parts[element.part].role if element.part is not None else None
    if role not in (None, "Source", "Terminal"):
        project.report(
            "not-source",
            site(
                place,
                f"a {role} part, and ret= accepts only a Source, a rail, a terminal or a named point",
            ),
            hint=_RET_FIX,
        )
        return None
    check_element(project, element, "power")
    return element


def _header_item(
    project: RecordedProject, item: Any, where_in: str, *, allow_point: bool, at: Where, arg: _Arg
) -> Element | Or | And | Rail | Point | None:
    if isinstance(item, Ref | Device | Strip):
        return _element(project, item, "wire", at, arg)
    if isinstance(item, Or):
        return _fresh(item)
    if isinstance(item, And):
        first = item.items[0] if item.items else None
        if isinstance(first, Rail | Point) and where_in != "Or":
            _point_in_header(project, first, at, _text(first))
        return _fresh(item)
    if isinstance(item, Rail | Point) and allow_point:
        return item
    if isinstance(item, Rail | Point):
        text, arg_at = arg
        _point_in_header(project, item, arg_at or at, text or _text(item))
        return None
    _bad_item(project, where_in, item, arg[1] or at)
    return None


def _fresh(item: Or | And) -> Or | And:
    """Return a copy of *item* that shares no Element with it, at any depth."""

    def each(inner: Element | Or | And | Rail | Point) -> Element | Or | And | Rail | Point:
        if isinstance(inner, Element):
            return replace(inner)
        return _fresh(inner) if isinstance(inner, And | Or) else inner

    made = copy.copy(item)
    if isinstance(made, And):
        made.items = [each(i) for i in made.items]
    else:
        made.branches = [each(b) for b in made.branches]
    return made


def _holds_terminal(item: Element | Or | And | Rail | Point) -> bool:
    """Say whether *item*, a branch of an Or, names a terminal at any depth."""
    if isinstance(item, Element):
        if item.part is None:
            # The build picks a terminal for a bare strip.
            return bool(item.device.separate)
        return isinstance(item.device.parts[item.part], Terminal)
    if isinstance(item, And):
        return any(_holds_terminal(i) for i in item.items)
    return False


def _drop_terminals(
    item: Element | Or | And | Rail | Point,
) -> Element | Or | And | Rail | Point | None:
    """Return *item* without the terminals in it. A finding already reports them."""
    if isinstance(item, And):
        kept = [_drop_terminals(i) for i in item.items]
        item.items = [i for i in kept if i is not None]
        return item if item.items else None
    return None if _holds_terminal(item) else item


def _point_in_header(project: RecordedProject, item: Rail | Point, at: Where, text: str) -> None:
    project.report(
        "point-in-header",
        site(at, f"a {'rail' if isinstance(item, Rail) else 'named point'}, not a device", text),
        hint=f"start from it with power({text}), or make it the first element of an Or branch",
    )


_BAD_ITEM_FIX = {
    "power": "start from a rail, a supply output or a named point, such as power(DC_24V)",
    "load": "name one device or part, such as load(C1.coil)",
    "sense": "name one device part, such as sense(PLC1.x[1])",
    "feed": "name one part that passes the power on, such as feed(C1.poles)",
}


def _bad_item(project: RecordedProject, verb: str, item: Any, at: Where) -> None:
    if isinstance(item, RefList):
        _bare_family(project, item, at)
        return
    hint = _BAD_ITEM_FIX.get(verb, "name a device or one of its parts, such as wire(LS1)")
    project.report("bad-item", site(at, "not a device or one of its parts"), hint=hint)


def _bare_family(project: RecordedProject, item: RefList, at: Where) -> None:
    """Report a family of parts written without an index, such as `M1.aux` for two aux contacts."""
    name = py_name(item.device.tag)
    keys = family_members(item.device, item.name)
    members = [f"{name}.{key}" for key in keys]
    # The row names no part, so the family's pins are left to this finding.
    rec = item.device._rec
    for key in keys:
        owner, part = rec.names.get(key, (rec, key))
        project.covered += [(owner, pin) for pin in owner.parts[part].pin_names]
    if len(members) > 4:
        listed = f"{members[0]} to {members[-1]}"
    else:
        listed = " or ".join(
            [", ".join(members[:-1]), members[-1]] if len(members) > 1 else members
        )
    project.report(
        "bare-family",
        site(at, f"{name}.{item.name} names {len(members)} parts"),
        hint=f"name one of them: {listed}",
    )


_PART_TYPE_FIX = {
    "Load": "in a row, write load({x})",
    "Transform": "in a row, write load({x})",
    "Input": "in a row, write sense({x})",
    "Source": "in a row, write power({x})",
    "Through": "in a row, write wire({x})",
    "Port": 'join its port to another with a Cable: Cable("eth1", ends=({x}, ...))',
    "Pin": "in a row, write wire({x}), load({x}) or sense({x}), by what {x} does",
}


def part_type(kind: str, role: str, items: Sequence[Any], index: int, inner: object = None) -> None:
    """Report a part type called on something that is not a pin name, such as Load(R1).

    *kind* is the name of the part type that was called, and *role* is its role,
    or "Pin". *items* are the arguments of the call, and the one at *index* is
    not a pin. *inner* is the item inside that argument that is not a pin, when
    the argument is a pole written as a tuple, such as R1 in `("1L1", R1)`.
    While a file records, this adds a finding at the call and the run goes on.
    Outside a recording it raises TypeError.
    """
    bad = items[index] if inner is None else inner
    project = _active.get()
    if project is None:
        raise TypeError(f"{kind}() accepts pin names, not {_text(bad)}.")
    at = where()
    if inner is None:
        args = _args(project, kind, len(items))
        text = args[index][0] or _text(bad)
    else:
        text = _text(bad)
    parent = project._stack[-1] if project._stack else None
    if isinstance(parent, PowerBlock | WireBlock):
        # The row tried to feed this block, so the block is not reported as empty.
        project._tried.add(parent)
        hint = _PART_TYPE_FIX[role].format(x=text)
    else:
        hint = f'give pin names as strings, such as {kind}("A1")'
    project.report(
        "part-type",
        site(at, f"{kind} declares a part of a device type, and accepts only pin names"),
        hint=hint,
    )


_ROLE_FIX = {
    "Through": "put it in a wire() header, with wire({x}): ..., or end the row on it with feed({x})",
    "Load": "end the row on it with load({x})",
    "Transform": "end the row on it with load({x})",
    "Input": "end the row on it with sense({x})",
    "Source": "start from it with power({x})",
    "Terminal": "end the row on it with feed({x})",
    "Port": 'join it to another port with a Cable: Cable("eth1", ends=({x}, ...))',
}
_VERB_TAKES = {
    "wire": "a wire() header takes only parts that current passes through",
    "power": "power() starts only from a Source, a rail, a named point, a terminal or a part that "
    "a row feeds",
    "load": "load() takes only a Load or a Transform",
    "sense": "sense() takes only an Input",
    "feed": "feed() takes only a part that passes the power on",
}
_ROLE_CODE = {
    "wire": "not-through",
    "power": "not-source",
    "load": "wrong-verb",
    "sense": "wrong-verb",
    "feed": "wrong-verb",
}


def _named_part(rec: DeviceRec, name: str) -> Part:
    """Return the part that *name* names on *rec*, a block's part included."""
    owner, key = rec.names.get(name, (rec, name))
    return owner.parts[key]


def check_element(project: RecordedProject, element: Element, verb: Verb) -> None:
    """Report a part that *verb* doesn't take, a misused `~`, or an empty label."""
    rec = element.device
    text = element.written or element.text
    name = py_name(rec.tag)
    if element.via is None and rec.named_on is not None and element.part in rec.named_as:
        nc = "~" if element.nc else ""
        project.report(
            "unknown-part",
            site(element.where, f"{rec.tag} adds its parts to {rec.named_on.tag}"),
            hint=f"write {nc}{rec.part_text(element.part)}",
        )
        element.reported = True
        return
    if element.part is None:
        names = list(rec.names) or list(rec.parts)
        fitting = [n for role in ROLES[verb] for n in names if _named_part(rec, n).role == role]
        example = f"{name}.{fitting[0]}" if fitting else f"{name}.<part>"
        project.report(
            "no-default",
            site(element.where, f"{rec.type} has no default part for {verb}()"),
            hint=f"name the part, such as {example}; its parts are {', '.join(names)}",
        )
        return
    part = rec.parts[element.part]
    if element.via is not None:
        plain = element.via
    else:
        plain = part_name(rec.tag, element.part) if not element.bare else name
    if part.role not in ROLES[verb]:
        project.report(
            _ROLE_CODE[verb],
            site(element.where, f"a {part.role} part, and {_VERB_TAKES[verb]}"),
            hint=_ROLE_FIX[part.role].format(x=text),
        )
    elif isinstance(part, Through):
        if element.nc and not part.contact:
            project.report(
                "no-nc",
                site(element.where, "not a contact, so it has no normally closed side"),
                hint=f"remove the ~ and write {plain}",
            )
        elif element.nc and not part.nc:
            project.report(
                "no-nc",
                site(element.where, "no normally closed side"),
                hint=f"write {plain} for its normally open side, or use a contact with an NC side",
            )
        elif not element.nc and not part.poles:
            project.report(
                "no-no",
                site(element.where, "normally closed only"),
                hint=f"write ~{plain}",
            )
    elif element.nc:
        project.report(
            "no-nc",
            site(element.where, "~ on a part that is not a contact"),
            hint=f"remove the ~ and write {verb}({plain})",
        )
    if any(label == "" for label in element.labels):
        project.report(
            "label-empty",
            site(element.where, "empty wire number"),
            hint='write one number per line, separated by commas, such as C1("L4,L5,L6")',
        )


def _in_location(project: RecordedProject, what: str, at: Where) -> None:
    project.report(
        "row-in-location",
        site(at, f"{what} inside the Location block for {project._locations[-1].name}"),
        hint="close the Location block, and put the row in a Sheet",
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
        site(pending.where, "no row after it"),
        hint="put it directly above the power, wire, load, sense or feed that it describes",
        level="warning",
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
            used.update(s for s in [*block.sources, block.ret] if isinstance(s, Point))
        else:
            header(block.header)
    # A power() written without `with` names its points too. A finding says so,
    # and calling those points unused as well would only confuse.
    for called in project._called:
        if isinstance(called, power) and not called._entered:
            used.update(s for s in [*called._sources, called._ret] if isinstance(s, Point))
    used.update(d.target for d in project.pin_decls if isinstance(d.target, Point))
    return used


def _wires(project: RecordedProject) -> list[WireBlock]:
    return [b for b in project._blocks if isinstance(b, WireBlock)]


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
