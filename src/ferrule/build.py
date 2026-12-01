"""Build a recorded project: resolve circuit points, number wires, and run the checks.

`build(project)` reads only the recorded project and the lock. It joins pins
into points with a union-find over every pin and rail, in this order:

1. Mounting. A device fitted to a host whose wire part has as many poles
   (an overload on its contactor) has its pole inputs joined to the host's
   pole outputs. The join has no wire. `single_phase=True` adds the jumper
   from the fitted device's second output to the host's third input.
2. Rows, sheet by sheet in source order. Each `power()` starts one line per
   source pin or rail. Each part in a `wire()` header lands the lines on its
   inputs and continues from its outputs. `load()` and `sense()` end them.
3. `.pin()` declarations.

Every join that a row or a declaration asks for is a wire. The build then
names each point (rail, inline number, lock entry, or a new number), checks
it, and returns a BuiltProject. Every mistake becomes a finding.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ferrule.built import BuiltLink, BuiltPoint, BuiltProject, BuiltWire, Numbering
from ferrule.declare import Rail
from ferrule.device import default_part
from ferrule.findings import Finding, Level, Where, count
from ferrule.grammar import And, Or
from ferrule.lock import Lock, add_numbers, lock_path, read_lock
from ferrule.parts import Contact, Load, Part, Through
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

_DIGITS = re.compile(r"\d+")
_Kind = Literal["wire", "jumper", "link"]


def build(project: RecordedProject, lock: str | Path | None = None) -> BuiltProject:
    """Return the built project for *project*, reading the wire numbers in *lock*.

    *lock* defaults to `ferrule.lock` next to the drawing file. A missing lock
    is an empty one. The build writes nothing: `write_lock()` adds the new
    numbers to the lock.
    """
    if lock is None and project.file is not None:
        lock = lock_path(project.file)
    return _Build(project, read_lock(lock)).run()


@dataclass(frozen=True)
class _Line:
    """One line of current: the node it is on, and the end a wire from it starts at.

    `head` is a pin (`"LS1:2"`) or a rail's name. A dead line follows a part
    that the build could not resolve. Pins joined to it count as connected,
    so that one mistake does not repeat as unconnected pins downstream.
    """

    node: int
    head: str
    dead: bool = False


@dataclass
class _Edge:
    kind: _Kind
    a: int
    b: int
    start: str
    end: str
    where: Where
    sheet: str | None


@dataclass
class _Label:
    node: int
    text: str
    where: Where
    supply: bool


@dataclass
class _Named:
    name: str
    origin: Literal["rail", "inline", "lock", "derived"]
    where: Where


class _Build:
    def __init__(self, project: RecordedProject, lock: Lock) -> None:
        self.project = project
        self.lock = lock
        self.findings: list[Finding] = list(project.findings) + list(lock.findings)
        self.parent: list[int] = []
        self.size: list[int] = []
        self.text: list[str] = []
        self.pins: dict[tuple[int, str], int] = {}
        self.node_pin: dict[int, tuple[DeviceRec, str]] = {}
        self.rails: dict[int, int] = {}
        self.node_rail: dict[int, Rail] = {}
        self.root_sources: dict[int, list[int]] = {}
        self.shorts: list[tuple[Where, int, int]] = []
        self.earth: set[int] = set()
        self.bonds: list[tuple[Where, int, int]] = []
        self.bond_edges: set[int] = set()
        self.edges: list[_Edge] = []
        self.edge_keys: set[tuple[str, frozenset[str]]] = set()
        self.labels: list[_Label] = []
        self.point_lines: dict[int, list[_Line]] = {}
        self.used: set[int] = set()
        self.contacts: dict[tuple[int, str, bool], Element] = {}
        self.mounts: dict[tuple[int, int], int] = {}
        self.mount_pairs: set[frozenset[int]] = set()
        self.jumpers: dict[int, tuple[int, int, Where]] = {}
        self.dead_roots: set[int] = set()
        self.declared: dict[tuple[int, str], PinDecl] = {}
        self.link_fed: set[tuple[int, str]] = set()
        self.link_runs: dict[int, tuple[str, list[str]]] = {}
        self.link_decls: dict[tuple[int, str], PinDecl] = {}
        self.fitted_links: set[tuple[int, str, str]] = set()
        self.port_pins: set[tuple[int, str]] = set()
        self.sheet: str | None = None
        for rec in project.devices:
            for name in rec.pins:
                node = self._node(f"{rec.tag}:{name}")
                self.pins[(id(rec), name)] = node
                self.node_pin[node] = (rec, name)
            for part in rec.parts.values():
                if part.role == "Source":
                    for name in part.pin_names:
                        self._source_node(self.pins[(id(rec), name)])
        for rail in project.rails:
            node = self._node(rail.name)
            self.rails[id(rail)] = node
            self.node_rail[node] = rail
            self._source_node(node)
        for decl in project.pin_decls:
            # A rail that an earth pin is pinned to is the earth rail. Joining
            # another source to it bonds that source to earth, which is no short.
            if isinstance(decl.target, Rail) and any(
                decl.device.pins[name].function == "Earth" for name in decl.pins
            ):
                self.earth.add(self.rails[id(decl.target)])

    # ── union-find ──────────────────────────────────────────────────────

    def _node(self, text: str) -> int:
        self.parent.append(len(self.parent))
        self.size.append(1)
        self.text.append(text)
        return len(self.parent) - 1

    def _source_node(self, node: int) -> None:
        self.root_sources[node] = [node]

    def _find(self, node: int) -> int:
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def _union(self, a: int, b: int, where: Where) -> None:
        ra, rb = self._find(a), self._find(b)
        if ra == rb:
            return
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        sa, sb = self.root_sources.get(ra), self.root_sources.get(rb)
        if sa and sb:
            if self._bonding(ra, rb):
                # A bond connects two points without making them one, so the
                # earth wires keep the earth rail's name and the others keep theirs.
                other, earth = (sb, sa) if self._earthed(ra) else (sa, sb)
                self.bonds.append((where, other[0], earth[0]))
                return
            self.shorts.append((where, sa[0], sb[0]))
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]
        if sb:
            self.root_sources.setdefault(ra, []).extend(sb)
            del self.root_sources[rb]
        if rb in self.dead_roots:
            self.dead_roots.discard(rb)
            self.dead_roots.add(ra)

    def _bonding(self, ra: int, rb: int) -> bool:
        """Say whether joining roots *ra* and *rb* would bond a source to earth.

        Both points hold a source and one of them holds an earth rail. No point
        holds an earth rail and another source, because a bond never joins them.
        """
        sa, sb = self.root_sources.get(ra), self.root_sources.get(rb)
        return bool(sa and sb) and (self._earthed(ra) or self._earthed(rb))

    def _earthed(self, root: int) -> bool:
        return any(n in self.earth for n in self.root_sources.get(root, []))

    def _dead(self) -> _Line:
        node = self._node("")
        self.dead_roots.add(node)
        return _Line(node, "", dead=True)

    def _pin(self, rec: DeviceRec, name: str) -> int:
        return self.pins[(id(rec), name)]

    def _edge(self, kind: _Kind, a: int, b: int, start: str, end: str, where: Where) -> None:
        self._union(a, b, where)
        key = (kind, frozenset((start, end)))
        if key in self.edge_keys:
            return
        self.edge_keys.add(key)
        self.edges.append(_Edge(kind, a, b, start, end, where, self.sheet))
        if self._find(a) != self._find(b):
            self.bond_edges.add(len(self.edges) - 1)

    # ── the build ───────────────────────────────────────────────────────

    def run(self) -> BuiltProject:
        project = self.project
        self._prepare_declarations()
        self._mount()
        for sheet in project.sheets:
            self.sheet = sheet.title
            for block in sheet.body:
                self._power(block)
        self.sheet = None
        for a, b, where in self.jumpers.values():
            self._edge("jumper", a, b, self.text[a], self.text[b], where)
        for decl in project.pin_decls:
            self._declaration(decl)
        for cable in project.cables:
            for end in cable.ends or ():
                if isinstance(end, Element) and end.part is not None:
                    self.used.add(id(end.device))
                    for name in end.device.parts[end.part].pin_names:
                        self.port_pins.add((id(end.device), name))
        numbering = project.numbering
        points, names = self._name_points(numbering)
        self._report_shorts()
        spares = self._check_pins()
        built = BuiltProject(
            project=project.name,
            file=project.file,
            numbering=numbering,
            points=points,
            wires=self._wires(names),
            links=self._links(),
            spares=spares,
            lock_file=str(self.lock.path) if self.lock.path else None,
            lock_ok=self.lock.ok,
        )
        built.lock = dict(self.lock.numbers)
        for point in points:
            if point.origin == "derived" and point.anchor and point.name:
                built.new_numbers[point.anchor] = point.name
        built.lock.update(built.new_numbers)
        self._check_lock_layout(built)
        # A source used in several rows can repeat a finding word for word.
        unique = list(dict.fromkeys(self.findings))
        built.findings = sorted(unique, key=lambda f: (f.where.file, f.where.line))
        return built

    def _check_lock_layout(self, built: BuiltProject) -> None:
        """Report a lock that exists and can't take the new numbers without changing its meaning."""
        path = self.lock.path
        if not built.new_numbers or not self.lock.ok or path is None or not path.exists():
            return
        if add_numbers(self.lock.text, built.new_numbers) is not None:
            return
        built.lock_ok = False
        self._report(
            "lock-layout",
            Where(str(path), self.lock.numbers_line),
            f"The build can't add {count(len(built.new_numbers), 'new number')} to {path.name}, "
            "because the file writes its numbers in a form that the build can't add lines to.",
            'Write the numbers as a [numbers] header with one "PIN" = "NUMBER" line under it '
            "for each entry.",
        )

    def _report(
        self, code: str, where: Where, message: str, fix: str, level: Level = "error"
    ) -> None:
        self.findings.append(Finding(code, level, where, message, fix))

    # ── declarations that rows depend on ────────────────────────────────

    def _prepare_declarations(self) -> None:
        """Note which pins a `.pin()` feeds, and which a supplied link feeds instead of a wire."""
        for decl in self.project.pin_decls:
            if decl.target is None:
                continue
            for name in decl.pins:
                self.declared.setdefault((id(decl.device), name), decl)
            if decl.jumpered:
                run = self._link_run(decl)
                if run is not None:
                    self.link_runs[id(decl)] = run
                    feed, order = run
                    for name in order:
                        self.link_decls[(id(decl.device), name)] = decl
                        if name != feed:
                            self.link_fed.add((id(decl.device), name))

    def _link_run(self, decl: PinDecl) -> tuple[str, list[str]] | None:
        """Return the feed pin and the pins in link order of a `jumpered=True` declaration.

        The feed pin is the pin written first. Return None if no supplied link fits.
        """
        rec = decl.device
        name = py_name(rec.tag)
        pins = list(dict.fromkeys(decl.pins))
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
                f"{rec.tag} link {groups}, and none of them covers "
                f"{', '.join(pins)}.",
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
        return pins[0], order

    def _mount(self) -> None:
        """Join each fitted device's pole inputs to its host's pole outputs."""
        for rec in self.project.devices:
            host = rec.host
            if host is None:
                continue
            if rec.location is not host.location:
                self._report(
                    "fitted-location",
                    rec.where,
                    f"{rec.tag} is fitted to {host.tag}, which is mounted in "
                    f"{host.location.name}, and {rec.tag} is declared in "
                    f"{rec.location.name}.",
                    f"Declare {rec.tag} in the same Location block as {host.tag}.",
                )
            host_part, part = _wire_part(host), _wire_part(rec)
            if host_part is None or part is None or len(host_part.poles) != len(part.poles):
                continue
            self.used.add(id(rec))
            for (_, out), (into, _) in zip(host_part.poles, part.poles, strict=True):
                a, b = self._pin(host, out.name), self._pin(rec, into.name)
                self._union(a, b, rec.where)
                self.mount_pairs.add(frozenset((a, b)))
            self.mounts[(id(host), id(rec))] = len(part.poles)
            if host.options.get("single_phase") and len(part.poles) == 3:
                # The jumper is listed with the first row that uses the starter.
                a = self._pin(rec, part.poles[1][1].name)
                b = self._pin(host, host_part.poles[2][0].name)
                self._union(a, b, host.where)
                self.jumpers[id(host)] = (a, b, host.where)
        for rec in self.project.devices:
            if rec.options.get("single_phase") and not self._starter(rec):
                self._report(
                    "single-phase",
                    rec.where,
                    f"{rec.tag} is declared single_phase=True, and no three-pole overload is "
                    f"fitted to it, so the build has nowhere to put the jumper.",
                    "Fit its overload with fitted=[...], or remove single_phase=True.",
                )

    def _starter(self, host: DeviceRec) -> bool:
        return any(h == id(host) and n == 3 for (h, _), n in self.mounts.items())

    # ── rows ────────────────────────────────────────────────────────────

    def _power(self, block: PowerBlock) -> None:
        lines: list[_Line] = []
        for source in block.sources:
            lines += self._source(source)
        self._body(block.body, lines)

    def _body(self, items: Sequence[PowerBlock | WireBlock | Endpoint], lines: list[_Line]) -> None:
        for item in items:
            if isinstance(item, PowerBlock):
                self._power(item)
            elif isinstance(item, WireBlock):
                out = self._series(item.header, lines)
                self._bind(item, out)
                self._body(item.body, out)
            else:
                self._endpoint(item, lines)

    def _source(self, source: Rail | Point | Element) -> list[_Line]:
        if isinstance(source, Rail):
            return [_Line(self.rails[id(source)], source.name)]
        if isinstance(source, Point):
            return list(self.point_lines.get(id(source)) or [self._dead()])
        return self._source_element(source)

    def _source_element(self, el: Element) -> list[_Line]:
        """Return a line for each pin of a Source part, applying its labels."""
        rec = el.device
        self.used.add(id(rec))
        part = rec.parts.get(el.part) if el.part else None
        if part is None or part.role != "Source":
            return [self._dead()]
        pins = part.pin_names
        supply = _is_supply(rec)
        labels = el.labels if self._label_count(el, len(pins)) else ()
        lines = []
        for i, name in enumerate(pins):
            node = self._pin(rec, name)
            text = f"{rec.tag}:{name}"
            label = labels[i] if labels else None
            if label:
                self.labels.append(_Label(node, label, el.where, supply))
            if supply and label:
                # The supply output feeds its rail. Rows wire from the rail.
                self._edge("wire", node, node, text, label, el.where)
                lines.append(_Line(node, label))
            else:
                lines.append(_Line(node, text))
        return lines

    def _series(self, items: Sequence[Any], lines: list[_Line]) -> list[_Line]:
        for item in items:
            if isinstance(item, Element):
                lines = self._through(item, lines)
            elif isinstance(item, Or):
                lines = self._or(item, lines)
            elif isinstance(item, And):
                lines = self._and(item, lines)
            elif isinstance(item, Rail | Point):
                lines = self._source(item)
        return lines

    def _and(self, item: And, lines: list[_Line]) -> list[_Line]:
        return self._series(item.items, lines)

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
                if a.dead or b.dead:
                    self._union(a.node, b.node, item.where)
                else:
                    self._edge("wire", b.node, a.node, b.head, a.head, item.where)
        return first

    def _through(self, el: Element, lines: list[_Line]) -> list[_Line]:
        """Land *lines* on the inputs of a part in a wire header and return its outputs."""
        rec = el.device
        self.used.add(id(rec))
        part = rec.parts.get(el.part) if el.part else None
        if not isinstance(part, Through):
            return self._fail(el, part, lines, len(lines))
        poles = list(part.nc if el.nc else part.poles)
        if not poles:
            return self._fail(el, part, lines, len(lines))
        self._use_contact(el)
        n = len(poles)
        role = self._single_phase_role(rec, el)
        takes = 2 if role is not None else n
        if len(lines) != takes and not _any_dead(lines):
            self._line_count(el, part, takes, len(lines), role)
            return self._fail(el, part, lines, takes)
        if role is not None:
            # Line 2 runs through pole 2, the jumper, and pole 3.
            land, leave = [0, 1], ([0, 1] if role == "host" else [0, 2])
            jumper = self.jumpers.pop(id(rec), None)
            if jumper is not None:
                a, b, _ = jumper
                self._edge("jumper", a, b, self.text[a], self.text[b], el.where)
        else:
            land = leave = list(range(n))
        if part.symmetric:
            poles = [self._fed_side(rec, pole) for pole in poles]
        for line, i in zip(lines, land, strict=False):
            into = poles[i][0].name
            node = self._pin(rec, into)
            if line.dead:
                self._union(line.node, node, el.where)
            elif part.symmetric and not self._fed_from(el, rec, into, line):
                self._union(self._dead().node, node, el.where)
            else:
                self._join(line, rec, into, el.where)
        out = [
            _Line(self._pin(rec, poles[i][1].name), f"{rec.tag}:{poles[i][1].name}") for i in leave
        ]
        if _any_dead(lines):
            for line in out:
                self._union(line.node, self._dead().node, el.where)
            return [self._dead() for _ in out]
        if el.labels and self._label_count(el, len(out)):
            for line, label in zip(out, el.labels, strict=True):
                self.labels.append(_Label(line.node, label, el.where, False))
        return out

    def _endpoint(self, ep: Endpoint, lines: list[_Line]) -> None:
        el = ep.element
        rec = el.device
        self.used.add(id(rec))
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
            if line.dead:
                self._union(line.node, self._pin(rec, name), el.where)
            else:
                self._join(line, rec, name, el.where)

    def _join(self, line: _Line, rec: DeviceRec, name: str, where: Where) -> None:
        """Join *line* to a pin with a wire, unless a supplied link already feeds the pin."""
        node = self._pin(rec, name)
        # Mounting joins a host's output to its fitted device's input with no wire.
        if (id(rec), name) in self.link_fed or frozenset((line.node, node)) in self.mount_pairs:
            self._union(line.node, node, where)
            return
        self._edge("wire", line.node, node, line.head, f"{rec.tag}:{name}", where)

    def _fail(self, el: Element, part: Part | None, lines: list[_Line], count: int) -> list[_Line]:
        """Join a part that could not be resolved to dead lines, and return *count* of them."""
        rec = el.device
        names = part.pin_names if part is not None else ()
        for line in lines:
            self._union(line.node, self._dead().node, el.where)
        for name in names:
            self._union(self._pin(rec, name), self._dead().node, el.where)
        return [self._dead() for _ in range(count)]

    def _bind(self, block: WireBlock, out: list[_Line]) -> None:
        points = block.points
        if not points:
            return
        if len(points) == 1:
            self.point_lines[id(points[0])] = out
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
            line = out[point.line] if point.line < len(out) else self._dead()
            self.point_lines[id(point)] = [line]

    def _use_contact(self, el: Element) -> None:
        key = (id(el.device), el.part or "", el.nc)
        first = self.contacts.get(key)
        if first is None:
            self.contacts[key] = el
            return
        text = el.written or el.text
        self._report(
            "contact-twice",
            el.where,
            f"{text} is already used in the row at {first.where}, and a part of a device can "
            "be in one row only.",
            f"Use another part, or name the point after {text} in the first row with "
            "`as NAME` and start this row from it with power(NAME).",
        )

    def _single_phase_role(self, rec: DeviceRec, el: Element) -> str | None:
        if el.part != default_part(rec, "wire"):
            return None
        if rec.options.get("single_phase") and self._starter(rec):
            return "host"
        host = rec.host
        if host is not None and host.options.get("single_phase") and self._starter(host):
            return "fitted"
        return None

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
        elif given == 2 and takes == 3 and self._starter(rec):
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

    # ── symmetric contacts ──────────────────────────────────────────────

    def _fed_side(self, rec: DeviceRec, pole: tuple[Any, Any]) -> tuple[Any, Any]:
        """Return the pole with its fed side first: the side its declaration pins."""
        a, b = pole
        if (id(rec), b.name) in self.declared and (id(rec), a.name) not in self.declared:
            return (b, a)
        return pole

    def _fed_from(self, el: Element, rec: DeviceRec, name: str, line: _Line) -> bool:
        """Say whether *line* may feed the fed side *name* of a symmetric contact."""
        decl = self.declared.get((id(rec), name))
        if decl is None:
            return True
        node = self._decl_node(decl)
        if node is None or self._find(node) == self._find(line.node):
            return True
        self._report(
            "symmetric-fed",
            el.where,
            f"{el.written or el.text}: the declaration at {decl.where} feeds {rec.tag}:{name} "
            f"from {_target_text(decl)}, and this row feeds it from {line.head}.",
            f"Start the row from {_target_text(decl)}, or pin the contact's other side.",
        )
        return False

    def _decl_node(self, decl: PinDecl) -> int | None:
        target = decl.target
        if isinstance(target, Rail):
            return self.rails[id(target)]
        if isinstance(target, Element) and target.part is not None:
            return self._pin(target.device, target.device.parts[target.part].pin_names[0])
        if isinstance(target, Point):
            lines = self.point_lines.get(id(target))
            return lines[0].node if lines else None
        return None

    # ── .pin() ──────────────────────────────────────────────────────────

    def _declaration(self, decl: PinDecl) -> None:
        rec = decl.device
        self.used.add(id(rec))
        if decl.target is None:
            return
        if isinstance(decl.target, Element):
            self.used.add(id(decl.target.device))
        names = [n for n in decl.pins if not self._overridden(decl, n)]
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
        line = lines[0]
        run = self.link_runs.get(id(decl))
        if run is None:
            for name in names:
                if not self._elsewhere(decl, rec, name, line):
                    self._join(line, rec, name, decl.where)
            return
        feed, order = run
        linked: list[str] = []
        for name in order:
            node = self._pin(rec, name)
            root = self._find(node)
            if self.size[root] > 1 and root != self._find(line.node):
                self._report(
                    "linked-apart",
                    decl.where,
                    f"{py_name(rec.tag)}.pin({decl.what}, ..., jumpered=True) links "
                    f"{rec.tag}:{name} to {_target_text(decl)}, and a row puts "
                    f"{rec.tag}:{name} on another point.",
                    f"Leave {name} out of the jumpered pins, or move the row to "
                    f"{_target_text(decl)}.",
                )
                continue
            linked.append(name)
        if not linked:
            return
        if feed not in linked:
            feed = next(name for name in decl.pins if name in linked)
        self._edge(
            "wire",
            line.node,
            self._pin(rec, feed),
            line.head,
            f"{rec.tag}:{feed}",
            decl.where,
        )
        group = next(g for g in rec.links if linked[0] in g)
        for a, b in zip(linked, linked[1:], strict=False):
            if abs(group.index(a) - group.index(b)) == 1:
                na, nb = self._pin(rec, a), self._pin(rec, b)
                self._edge("link", na, nb, self.text[na], self.text[nb], decl.where)
                self.fitted_links.add((id(rec), a, b))

    def _elsewhere(self, decl: PinDecl, rec: DeviceRec, name: str, line: _Line) -> bool:
        """Report and return True if pin *name* is already on another point than *line*'s.

        Rows run before declarations, so the other point comes from a row, from
        mounting, or from an earlier `.pin()`.
        """
        root = self._find(self._pin(rec, name))
        if self.size[root] == 1 or root == self._find(line.node) or root in self.dead_roots:
            return False
        if self._bonding(root, self._find(line.node)) and _is_source_pin(rec, name):
            # A source's own pin pinned to earth, such as `PWS1.pin("-", PE)`,
            # bonds that source to earth: a fact, not a mistake. Any other pin
            # that a .pin() moves to earth is on two points.
            return False
        node = self._pin(rec, name)
        others = [
            n
            for n in range(len(self.parent))
            if n != node and self.text[n] and self._find(n) == root
        ]
        rails = [self.node_rail[n].name for n in others if n in self.node_rail]
        rails += [x.text for x in self.labels if x.supply and self._find(x.node) == root]
        other = rails[0] if rails else self.text[others[0]]
        device = py_name(rec.tag)
        written = decl.what if name in decl.function_pins else f'"{name}"'
        self._report(
            "pin-two-points",
            decl.where,
            f"{device}.pin({written}, ...) puts {rec.tag}:{name} on {_target_text(decl)}, "
            f"and {rec.tag}:{name} is already connected to {other}.",
            f"Remove {name} from the .pin(), or change the connection to {other}.",
        )
        return True

    def _overridden(self, decl: PinDecl, name: str) -> bool:
        """Say whether another declaration names pin *name* by its label, which overrides a function.

        A label overrides a function only when the function still reaches
        another pin. A label that takes every pin of the function moves what
        *decl* connects, so both declarations stand and the later one is
        reported as a pin on two points.
        """
        if name not in decl.function_pins:
            return False
        labelled = {
            pin
            for other in self.project.pin_decls
            if other is not decl and other.device is decl.device
            for pin in other.pins
            if pin not in other.function_pins
        }
        return name in labelled and not set(decl.function_pins) <= labelled

    # ── points and numbers ──────────────────────────────────────────────

    def _name_points(self, numbering: Numbering) -> tuple[list[BuiltPoint], dict[int, str]]:
        """Name every point, report naming mistakes, and derive the missing numbers."""
        members: dict[int, list[int]] = {}
        for node in range(len(self.parent)):
            members.setdefault(self._find(node), []).append(node)
        first_wire: dict[int, int] = {}
        for i, edge in enumerate(self.edges):
            if edge.kind in ("wire", "jumper"):
                first_wire.setdefault(self._find(edge.a), i)
        labels: dict[int, list[_Label]] = {}
        for label in self.labels:
            labels.setdefault(self._find(label.node), []).append(label)
        lock_hits: dict[int, list[tuple[str, str]]] = {}
        for key, number in self.lock.numbers.items():
            node = self._lock_node(key, number)
            if node is not None:
                lock_hits.setdefault(self._find(node), []).append((key, number))
        roots = [r for r, nodes in members.items() if len(nodes) > 1 or r in labels]
        roots.sort(key=lambda r: (first_wire.get(r, len(self.edges)), r))
        shorted = {self._find(a) for _, a, _ in self.shorts}
        named: dict[int, _Named] = {}
        for root in roots:
            # A lock entry on a pin with no wire is a number left over from a removed row.
            hits = lock_hits.get(root, []) if root in first_wire else []
            found = self._name(root, labels.get(root, []), hits, root in shorted)
            if found is not None:
                named[root] = found
                if found.origin == "inline" and root not in first_wire:
                    self._report(
                        "number-no-wire",
                        found.where,
                        f"The number {found.name} names a point that has no wire, such as "
                        "the point that mounting an overload on its contactor makes.",
                        "Remove the number.",
                        level="warning",
                    )
        self._two_points(named)
        if numbering == "sequential":
            numbers = [label.text for label in self.labels if not label.supply]
            numbers += list(self.lock.numbers.values())
            nxt = 1 + max((int(n) for n in numbers if _DIGITS.fullmatch(n)), default=0)
            for root in roots:
                if root in first_wire and root not in named:
                    named[root] = _Named(str(nxt), "derived", Where("", 0))
                    nxt += 1
        else:
            self._report(
                "numbering",
                self.project.declared_at or Where(self.project.file or "", 0),
                f'numbering="{numbering}" is not built yet, so the build gives no point a '
                "new number.",
                'Use numbering="sequential" for now.',
            )
        points = []
        for root in roots:
            nodes = members[root]
            found = named.get(root)
            anchor = None
            if found is not None and found.origin in ("derived", "lock"):
                anchor = self._anchor(root, first_wire.get(root), lock_hits.get(root, []))
            points.append(
                BuiltPoint(
                    name=found.name if found else None,
                    origin=found.origin if found else None,
                    pins=tuple(self.text[n] for n in nodes if n in self.node_pin),
                    rails=tuple(dict.fromkeys(self._rail_names(root, labels.get(root, [])))),
                    wired=root in first_wire,
                    anchor=anchor,
                )
            )
        return points, {root: found.name for root, found in named.items()}

    def _rail_names(self, root: int, labels: list[_Label]) -> list[str]:
        names = [
            self.node_rail[n].name for n in self.root_sources.get(root, []) if n in self.node_rail
        ]
        return names + [label.text for label in labels if label.supply]

    def _name(
        self,
        root: int,
        labels: list[_Label],
        hits: list[tuple[str, str]],
        shorted: bool,
    ) -> _Named | None:
        rails = [self.node_rail[n] for n in self.root_sources.get(root, []) if n in self.node_rail]
        supplies = [label for label in labels if label.supply]
        numbers = [label for label in labels if not label.supply]
        names: list[tuple[str, Where]] = [(r.name, r.where) for r in rails]
        names += [(label.text, label.where) for label in supplies]
        if names:
            name, where = names[0]
            for other, at in names[1:]:
                if other != name and not shorted:
                    self._report(
                        "two-numbers",
                        at,
                        f"This names the point {other}, and the point is already {name} ({where}).",
                        f"Give the point one name: write {name} at both places.",
                    )
            for label in numbers:
                self._report(
                    "number-on-rail",
                    label.where,
                    f"The number {label.text} is written on a point of the rail {name}, and "
                    "every wire on a rail's point carries the rail's name.",
                    f"Remove the number {label.text}.",
                    level="warning",
                )
            for key, number in hits:
                self._report(
                    "lock-contradicts",
                    self.lock.where(key),
                    f"The lock gives {key} the number {number}, and {key} is on the rail {name}.",
                    f'Delete the entry "{key}" from the lock.',
                )
            return _Named(name, "rail", where)
        if numbers:
            first = numbers[0]
            reported: set[str] = set()
            for label in numbers[1:]:
                if label.text != first.text and label.text not in reported:
                    reported.add(label.text)
                    self._report(
                        "two-numbers",
                        label.where,
                        f"The number {label.text} is written on a point that is already "
                        f"numbered {first.text} ({first.where}).",
                        f"Keep one number for the point: write {first.text} at both places, "
                        "or remove one.",
                    )
            for key, number in hits:
                if number != first.text:
                    # The number in the row names the point. The lock's number stays reserved.
                    self._report(
                        "lock-renumbered",
                        first.where,
                        f"This row numbers the point {first.text}, and the lock numbers it "
                        f"{number} ({self.lock.where(key)}). The point is {first.text}, and "
                        f"{number} stays unused.",
                        f"To keep {number}, remove {first.text} from the row. To free {number}, "
                        f'delete the entry "{key}" from the lock.',
                        level="warning",
                    )
            return _Named(first.text, "inline", first.where)
        if hits:
            hits = sorted(hits, key=lambda h: self.lock.lines.get(h[0], 0))
            key, number = hits[0]
            for other, other_number in hits[1:]:
                if other_number != number:
                    self._report(
                        "two-numbers",
                        self.lock.where(other),
                        f"The lock gives {other} the number {other_number}, and {other} is on "
                        f"the same point as {key}, which the lock numbers {number}.",
                        f'Keep one entry for the point: delete "{other}" or "{key}".',
                    )
            return _Named(number, "lock", self.lock.where(key))
        return None

    def _two_points(self, named: dict[int, _Named]) -> None:
        seen: dict[str, _Named] = {}
        for found in named.values():
            if found.origin == "rail":
                continue
            first = seen.setdefault(found.name, found)
            if first is not found:
                self._report(
                    "number-two-points",
                    found.where,
                    f"The number {found.name} is already on another point ({first.where}), "
                    "so it names two points.",
                    "Give each point its own number. If the two are one point, join them.",
                )

    def _lock_node(self, key: str, number: str) -> int | None:
        tag, _, name = key.rpartition(":")
        rec = next((d for d in self.project.devices if d.tag == tag), None)
        if rec is None or name not in rec.pins:
            what = f"no device {tag} is declared" if rec is None else f"{tag} has no pin {name}"
            self._report(
                "lock-stale",
                self.lock.where(key),
                f"The lock numbers {key}, and {what}. The number {number} stays unused.",
                f'Correct the pin, or delete the entry "{key}" to free the number.',
                level="warning",
            )
            return None
        return self._pin(rec, name)

    def _anchor(self, root: int, first: int | None, hits: list[tuple[str, str]]) -> str | None:
        if hits:
            return sorted(hits, key=lambda h: self.lock.lines.get(h[0], 0))[0][0]
        if first is None:
            return None
        edge = self.edges[first]
        for node in (edge.a, edge.b):
            if node in self.node_pin and self._find(node) == root:
                return self.text[node]
        return None

    def _report_shorts(self) -> None:
        reported: set[int] = set()
        for where, a, b in self.shorts:
            root = self._find(a)
            if root in reported:
                continue
            reported.add(root)
            first, second = self._source_text(a), self._source_text(b)
            self._report(
                "two-sources",
                where,
                f"This connection joins {first} and {second} on one point, which shorts them.",
                "Connect it to one of them only. Each source needs its own point.",
            )
        bonded: set[tuple[int, int]] = set()
        for where, other, earth in self.bonds:
            pair = (self._find(other), self._find(earth))
            if pair in bonded:
                continue
            bonded.add(pair)
            self._report(
                "earth-bond",
                where,
                f"{self._bond_text(other)} is bonded to {self._bond_text(earth)}.",
                "Nothing to do if the bond is meant. If it is not, remove this connection.",
                level="info",
            )

    def _bond_text(self, node: int) -> str:
        if node in self.node_rail:
            return self.node_rail[node].name
        label = next((x.text for x in self.labels if x.node == node and x.supply), None)
        return label or self.text[node]

    def _source_text(self, node: int) -> str:
        if node in self.node_rail:
            return self.node_rail[node].name
        label = next(
            (x.text for x in self.labels if x.node == node and x.supply),
            None,
        )
        return f"{label} ({self.text[node]})" if label else self.text[node]

    # ── pin and device checks ───────────────────────────────────────────

    def _check_pins(self) -> list[str]:
        """Report unconnected pins and pins both used and declared unused. Return the spares."""
        project = self.project
        unused: dict[tuple[int, str], Any] = {}
        for decl in project.unused_decls:
            for name in decl.pins:
                unused.setdefault((id(decl.device), name), decl)
        other_sides: set[tuple[int, str]] = set()
        for (rec_id, part_name, nc), el in self.contacts.items():
            part = el.device.parts.get(part_name)
            if isinstance(part, Contact) and part.poles and part.nc:
                used = {p.name for pole in (part.nc if nc else part.poles) for p in pole}
                other = {p.name for pole in (part.poles if nc else part.nc) for p in pole}
                other_sides.update((rec_id, name) for name in other - used)
        unused_devices = {id(d.device) for d in project.unused_decls}
        spares: list[str] = []
        for rec in project.devices:
            if id(rec) not in self.used and id(rec) not in unused_devices:
                name = py_name(rec.tag)
                self._report(
                    "device-unused",
                    rec.where,
                    f"{rec.tag} is declared, and no row, .pin() or cable uses it.",
                    f"Use it in a row, or declare {name}.unused() if it is fitted and not wired.",
                )
                continue
            for name, pin in rec.pins.items():
                key = (id(rec), name)
                connected = self.size[self._find(self._pin(rec, name))] > 1 or key in self.port_pins
                decl = unused.get(key)
                if decl is not None:
                    if connected:
                        self._report(
                            "unused-connected",
                            decl.where,
                            f"{py_name(rec.tag)}.unused(...) says {rec.tag}:{name} is left "
                            "unconnected, and it is connected.",
                            f"Remove {name} from .unused(), or remove its connection.",
                        )
                    else:
                        spares.append(f"{rec.tag}:{name}")
                elif connected:
                    continue
                elif pin.spare or key in other_sides:
                    spares.append(f"{rec.tag}:{name}")
                else:
                    self._unconnected(rec, name)
        return spares

    def _unconnected(self, rec: DeviceRec, name: str) -> None:
        pin = rec.pins[name]
        device = py_name(rec.tag)
        what = f" ({pin.function})" if pin.function else ""
        port = next(
            (k for k, part in rec.parts.items() if part.role == "Port" and name in part.pin_names),
            None,
        )
        if port is not None:
            fix = (
                f'Connect it with a cable: Cable("name", ends=({device}.{port}, ...)), '
                f'or declare {device}.unused("{name}") if nothing plugs into it.'
            )
        elif pin.function == "Earth":
            fix = f"Connect it: {device}.pin(Earth, PE). An earth pin can't be left unused."
        elif pin.function:
            fix = (
                f"Connect it in a row, or declare it: {device}.pin({pin.function}, point), "
                f'or {device}.unused("{name}") if it stays unwired.'
            )
        else:
            fix = (
                f'Connect it in a row, or declare it: {device}.pin("{name}", point), '
                f'or {device}.unused("{name}") if it stays unwired.'
            )
        self._report("unconnected-pin", rec.where, f"{rec.tag}:{name}{what} is unconnected.", fix)

    # ── outputs ─────────────────────────────────────────────────────────

    def _wires(self, names: dict[int, str]) -> list[BuiltWire]:
        wires = []
        for i, edge in enumerate(self.edges):
            if edge.kind not in ("wire", "jumper"):
                continue
            root = self._find(edge.a)
            if i in self.bond_edges and not self._earthed(root):
                # A bonding wire runs between two points. It is an earth
                # conductor, so it carries the earth rail's name.
                root = self._find(edge.b)
            wires.append(
                BuiltWire(
                    number=names.get(root),
                    start=edge.start,
                    end=edge.end,
                    kind=edge.kind,
                    sheet=edge.sheet,
                    file=edge.where.file,
                    line=edge.where.line,
                )
            )
        return wires

    def _links(self) -> list[BuiltLink]:
        links = []
        for rec in self.project.devices:
            for group in rec.links:
                for a, b in zip(group, group[1:], strict=False):
                    fitted = (id(rec), a, b) in self.fitted_links
                    links.append(BuiltLink(rec.tag, (a, b), fitted))
                    decl = self.link_decls.get((id(rec), a)) or self.link_decls.get((id(rec), b))
                    if not fitted and decl is not None:
                        self._report(
                            "link-left-out",
                            decl.where,
                            f"The build leaves out the supplied link {a}-{b} on {rec.tag}, "
                            f"because {a} and {b} are not jumpered together.",
                            "Leave that link out when you fit the jumpers. If the two pins "
                            "belong together, list both in one jumpered .pin().",
                            level="hint",
                        )
        return links


def _wire_part(rec: DeviceRec) -> Through | None:
    name = default_part(rec, "wire")
    part = rec.parts.get(name) if name else None
    return part if isinstance(part, Through) and not part.nc else None


def _is_supply(rec: DeviceRec) -> bool:
    """Say whether *rec* is a supply: a device with a Transform part, whose labelled outputs name rails."""
    return any(part.role == "Transform" for part in rec.parts.values())


def _any_dead(*groups: Sequence[_Line]) -> bool:
    return any(line.dead for group in groups for line in group)


def _target_text(decl: PinDecl) -> str:
    target = decl.target
    if isinstance(target, Rail):
        return target.name
    if isinstance(target, Element):
        return target.labels[0] if target.labels else (target.written or target.text)
    if isinstance(target, Point):
        return target.name or "the named point"
    return "its point"


def _is_source_pin(rec: DeviceRec, name: str) -> bool:
    """Say whether pin *name* belongs to a Source part of *rec*, such as a supply output."""
    return any(part.role == "Source" and name in part.pin_names for part in rec.parts.values())
