"""Collect every connection that a recorded project asks for, as plain data.

`collect(project)` is the build's first pass. It walks mounting, the rows
sheet by sheet, the `.pin()` declarations and the cables, and returns the
nodes and the connections between them. A node is a device pin, a rail, or
the name of a labelled supply output. A connection joins two nodes and says
what asked for it: a row, a `.pin()`, a supplied link, mounting, or a device
option such as `single_phase=True`.

Collecting joins nothing and decides nothing about points. The order of the
rows changes only the order of the list, which numbering and findings use.
The pass reports the mistakes it finds while it turns rows into
connections: a row that brings the wrong number of lines or numbers to a
part, a number on the part that ends a row, and a jumpered `.pin()` that
the device's links can't join.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from ferrule.declare import Rail
from ferrule.device import default_part
from ferrule.findings import Finding, Level, Where
from ferrule.grammar import And, Or
from ferrule.parts import Load, Part, Through
from ferrule.project import (
    DeviceRec,
    Element,
    Endpoint,
    PinDecl,
    Point,
    PowerBlock,
    RecordedProject,
    WireBlock,
    py_name,
)

NodeKind = Literal["pin", "rail", "supply"]
Kind = Literal["row", "or", "supply", "pin", "feed", "link", "mount", "jumper"]

DRAWN: frozenset[Kind] = frozenset({"row", "or", "supply", "mount", "jumper"})
"""The kinds of connection that the drawing makes itself, as opposed to a `.pin()`."""


@dataclass(frozen=True, eq=False)
class Node:
    """A place where a connection can end.

    `kind` is `"pin"` for a device pin, `"rail"` for a Rail, and `"supply"`
    for the name of a labelled supply output, such as 24vdc on PWS1:+. `text`
    is how the wire list writes the node. `source` is True for a rail and for
    a pin of a Source part. A supply node is not a source itself, because the
    pin it names is one. `supply_of` is that pin's node. `where` is the
    rail's declaration, or the first place in the files that names the supply.
    """

    index: int
    kind: NodeKind
    text: str
    device: DeviceRec | None = None
    pin: str | None = None
    rail: Rail | None = None
    source: bool = False
    supply_of: int | None = None
    where: Where | None = None

    @property
    def key(self) -> tuple[int, int, str]:
        """A sort key that does not depend on the order of the rows."""
        if self.supply_of is not None:
            return (self.supply_of, 1, self.text)
        return (self.index, 0, self.text)


@dataclass(frozen=True, eq=False)
class Connection:
    """Two nodes that something in the drawing file joins.

    `kind` says what asked for the connection:

    - `"row"`: a row lands a line on a pin.
    - `"or"`: an `Or` joins the end of a later branch to the end of the first.
    - `"supply"`: a labelled supply output feeds its supply node.
    - `"pin"`: a `.pin()` connects a pin to its point.
    - `"feed"` and `"link"`: a `jumpered=True` declaration's feed wire, and a
      supplied link between two adjacent pins.
    - `"mount"`: a fitted device's input sits on its host's output.
    - `"jumper"`: a jumper that a device option adds, such as `single_phase=True`.

    A wire runs from `a` to `b`. `order` is the position in source order.
    `decl` is the `.pin()` that asked for a pin, feed or link connection.
    `fed` is True for a row that lands on the fed side of a symmetric
    contact, when a `.pin()` chose that side. `element` is the part that a
    row lands on.
    """

    kind: Kind
    a: int
    b: int
    where: Where
    sheet: str | None
    order: int
    decl: PinDecl | None = None
    fed: bool = False
    element: Element | None = None


@dataclass(frozen=True)
class Label:
    """A wire number written on a part, on the node of the line that leaves it."""

    node: int
    text: str
    where: Where
    order: int


@dataclass(frozen=True, eq=False)
class Run:
    """The pins of a `jumpered=True` declaration that its supplied links join.

    `pins` are in link order. `feed` is the pin the feed wire lands on: the
    pin written first. `group` is the device's link group that holds them.
    """

    decl: PinDecl
    target: int
    feed: str
    pins: tuple[str, ...]
    group: tuple[str, ...]
    order: int


@dataclass
class Collected:
    """Everything the first pass collected.

    `pins` maps a device and pin name to its node. `bound` lists each name
    that `as` gave a line, with the node of that line. `uses` lists the
    Through parts that rows use, in source order. `used` holds the ids of the
    devices that a row, a `.pin()`, a cable or mounting uses. `ports` holds
    the pin nodes that a cable joins. `unresolved` holds the pin nodes next to
    a part that the pass could not resolve, so that one mistake is not
    reported again as unconnected pins. `earth` holds the earth rails: the
    rail nodes that an earth pin is pinned to and no supply feeds. `effective` maps a declaration's id to the pins
    it connects once labels have overridden its pin functions.
    """

    nodes: list[Node] = field(default_factory=list)
    pins: dict[tuple[int, str], int] = field(default_factory=dict)
    connections: list[Connection] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    bound: list[tuple[Point, int]] = field(default_factory=list)
    uses: list[Element] = field(default_factory=list)
    used: set[int] = field(default_factory=set)
    ports: set[int] = field(default_factory=set)
    unresolved: set[int] = field(default_factory=set)
    earth: set[int] = field(default_factory=set)
    effective: dict[int, tuple[str, ...]] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def pin(self, rec: DeviceRec, name: str) -> int:
        """Return the node of pin *name* of *rec*."""
        return self.pins[(id(rec), name)]


def collect(project: RecordedProject) -> Collected:
    """Return every node and connection that *project* asks for, in source order."""
    return _Collector(project).run()


# A line is the node that current is on, or None after a part that the pass
# could not resolve.
_Line = int | None
_Item = PowerBlock | WireBlock | Endpoint


class _Collector:
    def __init__(self, project: RecordedProject) -> None:
        self.project = project
        self.out = Collected()
        self.sheet: str | None = None
        self.order = 0
        self.lines: dict[int, list[_Line]] = {}
        self.supplies: dict[tuple[int, str], int] = {}
        self.jumpers: dict[int, tuple[int, int]] = {}
        self.pending: list[tuple[_Item, list[_Line], str | None]] = []
        out = self.out
        for rec in project.devices:
            sources = {
                n for part in rec.parts.values() if part.role == "Source" for n in part.pin_names
            }
            for name in rec.pins:
                node = self._node(
                    "pin", f"{rec.tag}:{name}", device=rec, pin=name, source=name in sources
                )
                out.pins[(id(rec), name)] = node
        self.rails: dict[int, int] = {}
        for rail in project.rails:
            self.rails[id(rail)] = self._node(
                "rail", rail.name, rail=rail, source=True, where=rail.where
            )
        for decl in project.pin_decls:
            out.effective[id(decl)] = effective_pins(project, decl)
        self.declared = {
            (id(decl.device), name)
            for decl in project.pin_decls
            if decl.target is not None
            for name in out.effective[id(decl)]
        }

    def run(self) -> Collected:
        project = self.project
        self._mount()
        for sheet in project.sheets:
            self.sheet = sheet.title
            self._body(sheet.body, [])
        self._drain()
        self.sheet = None
        for host, (a, b) in self.jumpers.items():
            # No row uses the starter, so the jumper is listed with its declaration.
            rec = next(d for d in project.devices if id(d) == host)
            self._connect("jumper", a, b, rec.where)
        for decl in project.pin_decls:
            self._declaration(decl)
        for cable in project.cables:
            for end in cable.ends or ():
                if isinstance(end, Element) and end.part is not None:
                    self.out.used.add(id(end.device))
                    for name in end.device.parts[end.part].pin_names:
                        self.out.ports.add(self.out.pin(end.device, name))
        self.out.earth = self._earth()
        return self.out

    def _earth(self) -> set[int]:
        """Return the earth rails: the rails that earth pins are pinned to and no supply feeds.

        A rail that a pin function other than Earth is pinned to carries a
        supply, such as a 0 V rail that coils return to. An earth pin pinned
        to it is on a supply, which a check reports.
        """
        project = self.project
        earth: set[int] = set()
        fed: set[int] = set()
        for decl in project.pin_decls:
            if not isinstance(decl.target, Rail):
                continue
            rail = self.rails[id(decl.target)]
            pins = decl.device.pins
            if any(pins[name].function == "Earth" for name in decl.pins):
                earth.add(rail)
            if any(pins[name].function != "Earth" for name in decl.function_pins):
                fed.add(rail)
        return earth - fed

    # ── nodes and connections ───────────────────────────────────────────

    def _node(self, kind: NodeKind, text: str, **fields: Any) -> int:
        index = len(self.out.nodes)
        self.out.nodes.append(Node(index, kind, text, **fields))
        return index

    def _supply(self, pin: int, text: str, where: Where) -> int:
        """Return the supply node that names the output *pin* as *text*."""
        key = (pin, text)
        if key not in self.supplies:
            self.supplies[key] = self._node("supply", text, supply_of=pin, where=where)
        node = self.out.nodes[self.supplies[key]]
        if node.where is None or (where.file, where.line) < (node.where.file, node.where.line):
            # The first place in the files, so that the order of the rows does not matter.
            self.out.nodes[node.index] = replace(node, where=where)
        return self.supplies[key]

    def _connect(
        self,
        kind: Kind,
        a: int,
        b: int,
        where: Where,
        decl: PinDecl | None = None,
        fed: bool = False,
        element: Element | None = None,
    ) -> None:
        if a == b:
            return
        self.order += 1
        self.out.connections.append(
            Connection(kind, a, b, where, self.sheet, self.order, decl, fed, element)
        )

    def _report(
        self, code: str, where: Where, message: str, fix: str, level: Level = "error"
    ) -> None:
        self.out.findings.append(Finding(code, level, where, message, fix))

    def _unresolved(self, nodes: Sequence[_Line]) -> None:
        self.out.unresolved.update(n for n in nodes if n is not None)

    # ── mounting ────────────────────────────────────────────────────────

    def _mount(self) -> None:
        """Connect each fitted device's pole inputs to its host's pole outputs."""
        out = self.out
        for rec in self.project.devices:
            host = rec.host
            if host is None:
                continue
            pairs = mount_pairs(host, rec)
            if not pairs:
                continue
            out.used.add(id(rec))
            for host_pin, pin in pairs:
                self._connect("mount", out.pin(host, host_pin), out.pin(rec, pin), rec.where)
            jumper = single_phase_jumper(host, rec)
            if jumper is not None:
                (fitted, a), (owner, b) = jumper
                self.jumpers[id(host)] = (out.pin(fitted, a), out.pin(owner, b))

    # ── rows ────────────────────────────────────────────────────────────

    def _body(self, items: Sequence[_Item], lines: list[_Line]) -> None:
        for item in items:
            if self._ready(item):
                self._item(item, lines)
            else:
                # A named point that this block uses is bound by a block
                # further on. Collect this one once the point is known.
                self.pending.append((item, lines, self.sheet))

    def _drain(self) -> None:
        while self.pending:
            ready = [p for p in self.pending if self._ready(p[0])]
            batch = ready[:1] or self.pending[:1]
            for entry in batch:
                self.pending.remove(entry)
                item, lines, self.sheet = entry
                self._item(item, lines)

    def _ready(self, item: _Item) -> bool:
        """Say whether every named point that *item* starts from is already bound."""
        if isinstance(item, PowerBlock):
            return all(id(s) in self.lines for s in item.sources if isinstance(s, Point))
        if isinstance(item, WireBlock):
            return all(id(p) in self.lines for p in _header_points(item.header))
        return True

    def _item(self, item: _Item, lines: list[_Line]) -> None:
        if isinstance(item, PowerBlock):
            starts: list[_Line] = []
            for source in item.sources:
                starts += self._source(source)
            self._body(item.body, starts)
        elif isinstance(item, WireBlock):
            out = self._series(item.header, lines)
            self._bind(item, out)
            self._body(item.body, out)
        else:
            self._endpoint(item, lines)

    def _source(self, source: Rail | Point | Element) -> list[_Line]:
        if isinstance(source, Rail):
            return [self.rails[id(source)]]
        if isinstance(source, Point):
            return list(self.lines.get(id(source)) or [None])
        return self._source_element(source)

    def _source_element(self, el: Element) -> list[_Line]:
        """Return a line for each pin of a Source part, and record its labels."""
        rec = el.device
        self.out.used.add(id(rec))
        part = rec.parts.get(el.part) if el.part else None
        if part is None or part.role != "Source":
            return [None]
        pins = part.pin_names
        supply = is_supply(rec)
        labels = el.labels if self._label_count(el, len(pins)) else ()
        lines: list[_Line] = []
        for i, name in enumerate(pins):
            node = self.out.pin(rec, name)
            label = labels[i] if labels else None
            if supply and label:
                # The supply output feeds its supply node. Rows wire from that node.
                named = self._supply(node, label, el.where)
                self._connect("supply", node, named, el.where)
                lines.append(named)
                continue
            if label:
                self._label(node, label, el.where)
            lines.append(node)
        return lines

    def _label(self, node: int, text: str, where: Where) -> None:
        self.order += 1
        self.out.labels.append(Label(node, text, where, self.order))

    def _series(self, items: Sequence[Any], lines: list[_Line]) -> list[_Line]:
        for item in items:
            if isinstance(item, Element):
                lines = self._through(item, lines)
            elif isinstance(item, Or):
                lines = self._or(item, lines)
            elif isinstance(item, And):
                lines = self._series(item.items, lines)
            elif isinstance(item, Rail | Point):
                lines = self._source(item)
        return lines

    def _or(self, item: Or, lines: list[_Line]) -> list[_Line]:
        outs = [self._series([branch], lines) for branch in item.branches]
        if not outs:
            return lines
        first = outs[0]
        for other in outs[1:]:
            if len(other) != len(first) and not _any_dead(first, other):
                self._report(
                    "line-count",
                    item.where,
                    f"The branches of this Or end on {len(first)} and {len(other)} lines, "
                    "and parallel branches must end on the same number of lines.",
                    "Give every branch the same number of lines.",
                )
                continue
            for a, b in zip(first, other, strict=False):
                if a is None or b is None:
                    self._unresolved((a, b))
                else:
                    self._connect("or", b, a, item.where)
        return first

    def _through(self, el: Element, lines: list[_Line]) -> list[_Line]:
        """Land *lines* on the inputs of a part in a wire header and return its outputs."""
        rec = el.device
        out = self.out
        out.used.add(id(rec))
        part = rec.parts.get(el.part) if el.part else None
        if not isinstance(part, Through):
            return self._fail(el, part, lines, len(lines))
        poles = list(part.nc if el.nc else part.poles)
        if not poles:
            return self._fail(el, part, lines, len(lines))
        out.uses.append(el)
        n = len(poles)
        role = single_phase_role(rec, el)
        takes = 2 if role is not None else n
        if len(lines) != takes and not _any_dead(lines):
            self._line_count(el, part, takes, len(lines), role)
            return self._fail(el, part, lines, takes)
        if role is not None:
            # Line 2 runs through pole 2, the jumper, and pole 3.
            land, leave = [0, 1], ([0, 1] if role == "host" else [0, 2])
            jumper = self.jumpers.pop(id(rec), None)
            if jumper is not None:
                self._connect("jumper", *jumper, el.where)
        else:
            land = leave = list(range(n))
        if part.symmetric:
            poles = [self._fed_side(rec, pole) for pole in poles]
        for line, i in zip(lines, land, strict=False):
            into = poles[i][0].name
            node = out.pin(rec, into)
            if line is None:
                out.unresolved.add(node)
            else:
                fed = part.symmetric and (id(rec), into) in self.declared
                self._connect("row", line, node, el.where, fed=fed, element=el)
        ends: list[_Line] = [out.pin(rec, poles[i][1].name) for i in leave]
        if _any_dead(lines):
            self._unresolved(ends)
            return [None for _ in ends]
        if el.labels and self._label_count(el, len(ends)):
            for node, label in zip(ends, el.labels, strict=True):
                if node is not None:
                    self._label(node, label, el.where)
        return ends

    def _fed_side(self, rec: DeviceRec, pole: tuple[Any, Any]) -> tuple[Any, Any]:
        """Return the pole with its fed side first: the side that a `.pin()` connects."""
        a, b = pole
        if (id(rec), b.name) in self.declared and (id(rec), a.name) not in self.declared:
            return (b, a)
        return pole

    def _endpoint(self, ep: Endpoint, lines: list[_Line]) -> None:
        el = ep.element
        rec = el.device
        self.out.used.add(id(rec))
        part = rec.parts.get(el.part) if el.part else None
        roles = ("Load", "Transform") if ep.verb == "load" else ("Input",)
        if part is None or part.role not in roles:
            self._fail(el, part, lines, 0)
            return
        ins = part.ins if isinstance(part, Load) else part.pin_names
        if el.labels:
            written = el.written or el.text
            self._report(
                "label-endpoint",
                el.where,
                f"{ep.verb}({written}): a wire number goes on the part that the wire leaves, "
                f"and {ep.verb}() ends the row.",
                "Move the number to the last part of the wire header, or to the source in power().",
            )
        if len(lines) != len(ins) and not _any_dead(lines):
            self._line_count(el, part, len(ins), len(lines), None)
            self._fail(el, part, lines, 0)
            return
        for line, name in zip(lines, ins, strict=False):
            node = self.out.pin(rec, name)
            if line is None:
                self.out.unresolved.add(node)
            else:
                self._connect("row", line, node, el.where, element=el)

    def _fail(self, el: Element, part: Part | None, lines: list[_Line], count: int) -> list[_Line]:
        """Mark the nodes around a part that could not be resolved, and return *count* dead lines."""
        self._unresolved(lines)
        if part is not None:
            self._unresolved([self.out.pin(el.device, name) for name in part.pin_names])
        return [None for _ in range(count)]

    def _bind(self, block: WireBlock, out: list[_Line]) -> None:
        points = block.points
        if not points:
            return
        if len(points) == 1:
            self.lines[id(points[0])] = out
            self.out.bound += [(points[0], n) for n in out if n is not None]
            return
        if len(points) != len(out) and not _any_dead(out):
            names = ", ".join(p.name or "_" for p in points)
            self._report(
                "line-count",
                block.where,
                f"This wire ends on {len(out)} lines, and `as ({names})` names {len(points)}.",
                "Name one point per line, or name the whole end with `as NAME`.",
            )
        for point in points:
            line = out[point.line] if point.line < len(out) else None
            self.lines[id(point)] = [line]
            if line is not None:
                self.out.bound.append((point, line))

    def _line_count(
        self, el: Element, part: Part, takes: int, given: int, role: str | None
    ) -> None:
        rec = el.device
        written = el.written or el.text
        name = py_name(rec.tag)
        what = f"{takes} poles" if isinstance(part, Through) else f"{takes} lines"
        message = f"{written} takes {what}, and the row brings {given} lines to it."
        if role is not None:
            message = (
                f"{written} is part of a single-phase starter, which takes 2 lines, and the "
                f"row brings {given}."
            )
            fix = "Start the row from two lines, such as power(L1, N)."
        elif given == 2 and takes == 3 and is_starter(rec):
            fix = (
                f"If a single-phase motor runs through {rec.tag}, declare it with "
                f'single_phase=True: {rec.type}("{rec.tag}", ..., single_phase=True).'
            )
        else:
            fix = f"Start the row from {takes} lines, or use a part of {name} that takes {given}."
        self._report("line-count", el.where, message, fix)

    def _label_count(self, el: Element, lines: int) -> bool:
        if not el.labels or len(el.labels) == lines:
            return True
        written = el.written or el.text
        self._report(
            "label-count",
            el.where,
            f"{written} has {len(el.labels)} wire numbers for {lines} lines.",
            "Write one number per line that leaves the part, separated by commas.",
        )
        return False

    # ── .pin() ──────────────────────────────────────────────────────────

    def _declaration(self, decl: PinDecl) -> None:
        rec = decl.device
        out = self.out
        out.used.add(id(rec))
        if decl.target is None:
            return
        if isinstance(decl.target, Element):
            out.used.add(id(decl.target.device))
        names = out.effective[id(decl)]
        if not names:
            return
        lines = self._source(decl.target)
        if len(lines) != 1:
            self._report(
                "line-count",
                decl.where,
                f"{py_name(rec.tag)}.pin({decl.what}, ...): the point given has "
                f"{len(lines)} lines, and .pin() connects to one.",
                "Give one line: name each line with `as (A, B, C)` and pin to one of them.",
            )
            return
        target = lines[0]
        if target is None:
            out.unresolved.update(out.pin(rec, name) for name in names)
            return
        run = self._link_run(decl, names, target) if decl.jumpered else None
        if run is None:
            for name in names:
                self._connect("pin", target, out.pin(rec, name), decl.where, decl=decl)
            return
        out.runs.append(run)
        for connection in run_connections(out, run, run.pins):
            self.order = max(self.order, connection.order)
            out.connections.append(connection)

    def _link_run(self, decl: PinDecl, names: tuple[str, ...], target: int) -> Run | None:
        """Return the run of a `jumpered=True` declaration, or None if no supplied link fits it."""
        rec = decl.device
        name = py_name(rec.tag)
        pins = list(dict.fromkeys(names))
        if not rec.links:
            self._report(
                "jumper-span",
                decl.where,
                f"{name}.pin({decl.what}, ..., jumpered=True) asks for supplied jumpers, and "
                f"{rec.tag} ({rec.type}) comes with none.",
                "Remove jumpered=True, so that each pin gets its own wire.",
            )
            return None
        group = next((g for g in rec.links if set(pins) <= set(g)), None)
        if group is None:
            groups = "; ".join("-".join(g) for g in rec.links)
            self._report(
                "jumper-span",
                decl.where,
                f"{name}.pin({decl.what}, ..., jumpered=True): the jumpers supplied with "
                f"{rec.tag} link {groups}, and none of them covers {', '.join(pins)}.",
                "Name pins that one jumper bar links, and wire the others with their own .pin().",
            )
            return None
        order = sorted(pins, key=group.index)
        spots = [group.index(p) for p in order]
        missing = [group[i] for i in range(spots[0], spots[-1] + 1) if group[i] not in pins]
        if missing:
            self._report(
                "jumper-span",
                decl.where,
                f"{name}.pin({decl.what}, ..., jumpered=True): the supplied jumpers link "
                f"adjacent pins only, so {order[0]} and {order[-1]} can't be linked without "
                f"{', '.join(missing)}.",
                f"Add {', '.join(missing)} to the pins, or wire the pins with their own .pin().",
            )
            return None
        self.order += 1
        return Run(decl, target, pins[0], tuple(order), tuple(group), self.order)


def run_connections(collected: Collected, run: Run, pins: Sequence[str]) -> list[Connection]:
    """Return the feed wire and the links that join *pins* of *run*.

    The feed lands on the run's feed pin, or on the first pin written in the
    declaration when the feed pin is not among *pins*. A link joins two pins
    only where they are next to each other in the device's link group.
    """
    decl = run.decl
    rec = decl.device
    if not pins:
        return []
    feed = run.feed if run.feed in pins else next(n for n in decl.pins if n in pins)
    where, order = decl.where, run.order
    out = [Connection("feed", run.target, collected.pin(rec, feed), where, None, order, decl=decl)]
    ordered = sorted(pins, key=run.group.index)
    for a, b in zip(ordered, ordered[1:], strict=False):
        if abs(run.group.index(a) - run.group.index(b)) == 1:
            na, nb = collected.pin(rec, a), collected.pin(rec, b)
            out.append(Connection("link", na, nb, where, None, order, decl=decl))
    return out


def effective_pins(project: RecordedProject, decl: PinDecl) -> tuple[str, ...]:
    """Return the pins that *decl* connects, without those that a label elsewhere overrides.

    Another declaration that names a pin by its label overrides *decl*'s pin
    function for that pin, if the function still reaches another pin. A label
    that takes every pin of the function overrides nothing.
    """
    labelled = {
        pin
        for other in project.pin_decls
        if other is not decl and other.device is decl.device
        for pin in other.pins
        if pin not in other.function_pins
    }
    if set(decl.function_pins) <= labelled:
        return decl.pins
    return tuple(n for n in decl.pins if n not in decl.function_pins or n not in labelled)


def wire_part(rec: DeviceRec) -> Through | None:
    """Return the part that a bare device name means in `wire()`, if it is a plain Through part."""
    name = default_part(rec, "wire")
    part = rec.parts.get(name) if name else None
    return part if isinstance(part, Through) and not part.nc else None


def mount_pairs(host: DeviceRec, rec: DeviceRec) -> list[tuple[str, str]]:
    """Return each (host output, fitted input) pair that mounting *rec* on *host* joins.

    The list is empty unless both devices' wire parts have the same number of poles.
    """
    host_part, part = wire_part(host), wire_part(rec)
    if host_part is None or part is None or len(host_part.poles) != len(part.poles):
        return []
    return [
        (out.name, into.name)
        for (_, out), (into, _) in zip(host_part.poles, part.poles, strict=True)
    ]


def is_starter(host: DeviceRec) -> bool:
    """Say whether *host* has a three-pole device fitted on its three poles."""
    return any(len(mount_pairs(host, rec)) == 3 for rec in host.fitted)


def single_phase_jumper(
    host: DeviceRec, rec: DeviceRec
) -> tuple[tuple[DeviceRec, str], tuple[DeviceRec, str]] | None:
    """Return the ends of the jumper that `single_phase=True` adds, or None.

    The jumper runs from the fitted device's second output to the host's third input.
    """
    host_part, part = wire_part(host), wire_part(rec)
    if not host.options.get("single_phase") or host_part is None or part is None:
        return None
    if len(mount_pairs(host, rec)) != 3:
        return None
    return (rec, part.poles[1][1].name), (host, host_part.poles[2][0].name)


def single_phase_role(rec: DeviceRec, el: Element) -> str | None:
    """Return "host" or "fitted" when *el* is the wire part of a single-phase starter."""
    if el.part != default_part(rec, "wire"):
        return None
    if rec.options.get("single_phase") and is_starter(rec):
        return "host"
    host = rec.host
    if host is not None and host.options.get("single_phase") and is_starter(host):
        return "fitted"
    return None


def is_supply(rec: DeviceRec) -> bool:
    """Say whether *rec* is a supply: a device with a Transform part, whose labelled outputs name rails."""
    return any(part.role == "Transform" for part in rec.parts.values())


def _header_points(items: Sequence[Any]) -> list[Point]:
    found: list[Point] = []
    for item in items:
        if isinstance(item, Point):
            found.append(item)
        elif isinstance(item, Or):
            found += _header_points(item.branches)
        elif isinstance(item, And):
            found += _header_points(item.items)
    return found


def _any_dead(*groups: Sequence[_Line]) -> bool:
    return any(line is None for group in groups for line in group)
