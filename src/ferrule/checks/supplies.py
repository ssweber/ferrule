"""The checks for a load or an input whose two sides are on one supply, or on two that no wire joins."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence, Set
from dataclasses import dataclass

from ferrule.bonds import is_bond
from ferrule.checks._common import connection_at, joined, shorted, source_text, target_at
from ferrule.circuit import Circuit, resistors, through_poles
from ferrule.currents import net_in
from ferrule.feeders import supply_of
from ferrule.findings import Finding, Level, Where, finding, site
from ferrule.groups import groups
from ferrule.hints import Code, Hint, Words, spread
from ferrule.model import Model
from ferrule.opened import paths_in
from ferrule.parts import Load, Part, Source, Through, own_power
from ferrule.project import DeviceRec, name_order, py_name

Nodes = tuple[int, ...]


def same_supply(model: Model) -> list[Finding]:
    """Report each Load or Transform part whose pins all reach one supply, and no other.

    The check counts every contact as closed, and it lets current pass through
    every other part. So no switch position can put a voltage across a part
    that it reports. It skips a part when a pin may reach something that the
    drawing does not show. The finding is a warning when a pin reaches a
    terminal or core before it reaches the supply, because that place may lead
    off the drawing. A Reference part carries no current, so the walk does
    not pass through it. Nor does it pass through a device's own power, such
    as a sensor's Load from BN to BU: the sensor's supply is not a path for
    the current of what it switches.

    The loads under one tag whose pins are on the same points get one
    finding that names each of them. A relay's coil and the diode module in
    its socket are such loads.
    """
    col = model.collected
    parts = {
        (id(rec), name): tuple(col.pin(rec, pin) for pin in part.pin_names)
        for rec in model.project.devices
        for name, part in rec.parts.items()
        if part.role not in ("Port", "Reference")
    }
    plugged = {
        (id(socket), pin) for rec in model.project.devices for socket, pin in rec.seats.values()
    }
    loose = [_loose(model, rec, plugged) for rec in model.project.devices]
    powers = {
        parts[id(rec), name]
        for rec in model.project.devices
        for name, part in rec.parts.items()
        if own_power(part, rec.pins)
    }
    on: dict[int, list[Nodes]] = {}
    for nodes in [*(n for n in parts.values() if n not in powers), *loose]:
        for node in nodes:
            on.setdefault(node, []).append(nodes)
    unsure = _unsure(model)

    def places(nodes: Nodes) -> frozenset[int]:
        return frozenset(model.point_of.get(node, -1 - node) for node in nodes)

    # The loads on each set of points. A load in parallel with this one leads the walk only
    # back to this load's own points, so the walk does not pass through it either.
    loads_at: dict[frozenset[int], set[Nodes]] = {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if isinstance(part, Load):
                nodes = parts[id(rec), name]
                loads_at.setdefault(places(nodes), set()).add(nodes)
    groups: dict[tuple[str, frozenset[int], int, str], list[NamedLoad]] = {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not isinstance(part, Load):
                continue
            pins = _needed(model, rec, part)
            own = loads_at[places(parts[id(rec), name])]
            passed: set[int] = set()
            reached = {_supplies(model, pin, own, on, unsure, passed) for pin in pins}
            supplies = next(iter(reached), frozenset())
            if len(pins) < 2 or len(reached) > 1 or len(supplies) != 1:
                continue
            point = model.points[next(iter(supplies))]
            # The earth-rail-circuit error already reports a load on the earth rail.
            if not set(point.nodes) & col.earth:
                supply = col.nodes[(point.rails or point.sources)[0]].text
                warned = not passed.isdisjoint(col.terminals)
                # The loads under one tag on the same points are one mistake, such as a coil
                # and the diode beside it, so they share a finding.
                key = (rec.tag, places(tuple(pins)), len(pins), supply)
                groups.setdefault(key, []).append(NamedLoad(rec, name, pins, warned))
    found = [_found(model, loads, supply) for (_, _, _, supply), loads in groups.items()]
    said = {(id(load.rec), load.name) for loads in groups.values() for load in loads}
    return found + _line_twice(model, said, unsure) + _inputs(model, parts, loose, on, unsure)


def _line_twice(model: Model, said: Set[tuple[int, str]], unsure: set[int]) -> list[Finding]:
    """Report each load on three AC lines that has two pins which only one line can reach.

    No position of the contacts gives such a load its three lines. *said*
    holds the loads that have a finding already. The check skips a load that
    a short or a node of *unsure* can reach. It misses a line that is on two
    pins in some positions only. `contactors.motor_lines` reports the case where only one of two
    contactors does this.
    It is an error behind a terminal too. While the contacts on the way are
    closed, another line that arrives there from off the drawing would short
    the line that the pin has. A three-phase load that is strapped for one
    phase on purpose gets the error as well.
    """
    at, closed, found = model.point_of, paths_in(model).closed, list[Finding]()
    lines = {x for x in net_in(model).lines if x.kind != "minus"}
    # With a resistor in one line ahead of two reversing contactors, another line gets behind it
    # when both are closed. So the resistor is no path there, and the load behind it isn't sure.
    # One across a contact has the same line at both ends, and one between two pins of a load
    # is a snubber. Neither says anything about the lines.
    poles = [{*pole.ends} for pole in resistors(model).beside]
    loads = [
        {at.get(model.collected.pin(rec, pin)) for pin in part.pin_names}
        for rec in model.project.devices
        for part in rec.parts.values()
        if poles and isinstance(part, Load)
    ]
    behind = {
        x
        for ends in poles
        if len({closed.get(x) for x in ends}) > 1 and not any(ends <= load for load in loads)
        for x in ends
    }
    bad = (
        p
        for p in model.points
        if shorted(model, p) or not p.sources and (unsure & {*p.nodes} or p.index in behind)
    )
    doubtful = Circuit.of(model).flood({p.index: frozenset({p.index}) for p in bad})
    for rec in model.project.devices:
        for name in (n for n, x in rec.parts.items() if on_three_lines(x)):
            pins = [model.collected.pin(rec, x) for x in rec.parts[name].pin_names]
            doubt = unsure.intersection(pins) or doubtful.keys() & {at.get(pin) for pin in pins}
            if (id(rec), name) in said or doubt:
                continue
            reached = [closed.get(at.get(pin, -1), frozenset()) & lines for pin in pins]
            for line in lines:
                twice = [pin for pin, on in zip(pins, reached, strict=True) if on == {line}]
                if len(twice) > 1:
                    load = NamedLoad(rec, name, twice, False)
                    found.append(_found(model, [load], supply_text(model, line.number)))
    return found


def on_three_lines(part: Part) -> bool:
    """Say whether *part* is a load whose three pins have the marks of three lines.

    The marks are L1 L2 L3, T1 T2 T3, and U V W with or without a number.
    Three pins alone don't say it: an actuator can have OPN, CLS and COM.
    """
    if not isinstance(part, Load) or any(pin.function for pin in part.pins):
        return False
    names = sorted(pin.name for pin in part.pins)
    letters = sorted(name.strip("0123456789") for name in names)
    return letters == ["U", "V", "W"] or names in (["L1", "L2", "L3"], ["T1", "T2", "T3"])


def _inputs(
    model: Model,
    parts: Mapping[tuple[int, str], Nodes],
    loose: Sequence[Nodes],
    on: Mapping[int, Sequence[Nodes]],
    unsure: set[int],
) -> list[Finding]:
    """Report each input in a group with a common whose pin and common reach the same supply.

    Such an input never sees a voltage, whatever switches it. A PNP sensor
    on an input whose common is on the + of its supply is one, and so is an
    NPN sensor on an input whose common is on the -. The walk leaves out
    every part of the input's own device, so it does not pass from the
    input to its common inside the device. The finding is a warning when
    either walk reaches a terminal or a core first.
    """
    col = model.collected
    found: list[Finding] = []
    for rec, own_loose in zip(model.project.devices, loose, strict=True):
        own = {nodes for (key, _), nodes in parts.items() if key == id(rec)} | {own_loose}
        for group in rec.groups.values():
            if group.output:
                continue
            passed: set[int] = set()
            commons = {
                _supplies(model, col.pin(rec, pin), own, on, unsure, passed) for pin in group.common
            }
            common = next(iter(commons), frozenset())
            if len(commons) != 1 or len(common) != 1:
                continue
            for name in group.parts:
                part = rec.parts[name]
                if part.role != "Input" or len(part.pins) != 1:
                    continue
                node = col.pin(rec, part.pins[0].name)
                walked = set(passed)
                if _supplies(model, node, own, on, unsure, walked) != common:
                    continue
                point = model.points[next(iter(common))]
                if set(point.nodes) & col.earth:
                    continue
                supply = supply_text(model, point.index)
                warned = not walked.isdisjoint(col.terminals)
                other = _other_side(model, rec, point.index)
                found.append(
                    _input_found(model, rec, name, node, group.common, supply, other, warned)
                )
    return found


def supply_text(model: Model, index: int) -> str:
    """Return the name of the supply point *index*: its rail, else its first source."""
    point = model.points[index]
    return model.collected.nodes[(point.rails or point.sources)[0]].text


def _other_side(model: Model, rec: DeviceRec, index: int) -> str | None:
    """Return the name of the one other supply point that a pin of *rec* is on, if there is one.

    A PLC's own supply pins, such as V1 on 24 V and 0V on 0 V, name the
    other side of the supply that its input and common share at *index*.
    The earth rail is not a side.
    """
    col = model.collected
    found = set()
    for pin in rec.pins:
        at = model.point_of.get(col.pin(rec, pin))
        if at is None or at == index:
            continue
        point = model.points[at]
        if point.sources and not set(point.nodes) & col.earth:
            found.add(at)
    return supply_text(model, found.pop()) if len(found) == 1 else None


def _input_found(
    model: Model,
    rec: DeviceRec,
    name: str,
    node: int,
    common: Sequence[str],
    supply: str,
    other: str | None,
    warned: bool,
) -> Finding:
    """Return the finding for input *name* of *rec*, at the first wire to its pin *node*.

    The hint names *other*, the other side of the supply, when the device
    shows it.
    """
    text = rec.part_text(name)
    pins = joined(list(common))
    to_pin = [c for c in model.connections if node in (c.a, c.b)]
    first = min(to_pin, key=lambda c: c.order, default=None)
    where = rec.where
    if first is not None:
        where = target_at(first.decl) if first.decl is not None else connection_at(first)
    label = f"{text} and its common {pins} are both on {supply}, so the input never turns on"
    switch = Hint(", or switch ", rec.part_code(name), " from ")
    if other is None:
        side = f"wire {pins} to the other side of the supply of {supply}"
        hint = Hint(side, switch, "that other side")
    else:
        hint = Hint(f"wire {pins} to {other}", switch, f"{other} instead of {supply}")
    level: Level = "warning" if warned else "error"
    if warned:
        hint = Hint(hint, _LEADS_OFF)
    return finding("same-supply", site(where, label), hint=hint, level=level)


_LEADS_OFF = "; this is a warning because a terminal or core may lead off the drawing"


def _needed(model: Model, rec: DeviceRec, part: Part) -> list[int]:
    """Return the pins that *part* needs, with the Return pins last.

    Earth and shield pins do not count. Nor does an unconnected pin that the
    device type or the drawing leaves open on purpose.
    """
    pins = []
    for pin in sorted(part.pins, key=lambda p: p.function == "Return"):
        node = model.collected.pin(rec, pin.name)
        # A relay's pin is left open when the drawing leaves the screw under it unused.
        screw = model.collected.pin(*rec.screw(pin.name))
        marked = node in model.spared or screw in model.spared
        left_open = node not in model.point_of and (pin.spare or marked)
        if pin.function not in ("Earth", "Shield") and not left_open:
            pins.append(node)
    return pins


def _loose(model: Model, rec: DeviceRec, plugged: set[tuple[int, str]]) -> Nodes:
    """Return the pins of *rec* that the check treats as one more part.

    They are the pins that no part connects to another pin, the Supply pins,
    and every pin of a Through part that has a Supply pin. The device connects
    them inside, and its type does not say how. A PLC input reaches the common.
    The output of an NPN sensor reaches its return. A Reference part pairs no
    pins, because it carries no current. A socket pin that holds a plug pin,
    one of *plugged*, is paired by the parts of the plug's device, such as
    the coil of a relay in a base.
    """
    paired = {
        pin
        for part in rec.parts.values()
        if part.role != "Reference" and (len(part.pins) > 1 or part.role in ("Source", "Port"))
        for pin in part.pin_names
    } | {name for name in rec.pins if (id(rec), name) in plugged}
    pins = [p for p in rec.pins.values() if p.function not in ("Earth", "Shield")]
    if all(p.name in paired for p in pins):
        return ()
    fed = {
        pin
        for part in rec.parts.values()
        if isinstance(part, Through)
        and any(rec.pins[name].function == "Supply" for name in part.pin_names)
        for pin in part.pin_names
    }
    loose = [p for p in pins if p.name not in paired or p.function == "Supply" or p.name in fed]
    return tuple(model.collected.pin(rec, p.name) for p in loose)


def _unsure(model: Model) -> set[int]:
    """Return the nodes that may connect to anything: cable ports, and the places of mistakes.

    Other checks report those mistakes. They are unresolved and contested pins,
    the two ends of each left-out connection, and unconnected pins.
    """
    col = model.collected
    unsure = model.unresolved | col.ports
    for conflict in model.conflicts:
        unsure |= {conflict.pin, conflict.pin if conflict.asked is None else conflict.asked}
    wanted = [c for c in col.connections if not is_bond(col, c)]
    for c in [*wanted, *(c for apart in model.ret_apart for c in apart.connections)]:
        # The build left this connection out.
        if c.a not in model.point_of or model.point_of[c.a] != model.point_of.get(c.b):
            unsure |= {c.a, c.b}
    spares = set(model.spares)
    pins = {n.index for n in col.nodes if n.kind == "pin"}
    open_pins = pins - model.connected - set(model.spared)
    return unsure | {node for node in open_pins if model.id(node) not in spares}


def _supplies(
    model: Model,
    start: int,
    own: Set[Nodes],
    on: Mapping[int, Sequence[Nodes]],
    unsure: set[int],
    passed: set[int],
) -> frozenset[int]:
    """Return the points with a source that *start* reaches without passing through *own*.

    *own* holds the load and each load in parallel with it.

    The set is empty when *start* may reach anything. The nodes on the way are
    added to *passed*, but not those of a point with a source.
    """
    found: set[int] = set()
    seen = {start}
    queue = [start]
    for node in queue:
        index = model.point_of.get(node)
        point = None if index is None else model.points[index]
        if node in unsure or (point is not None and shorted(model, point)):
            return frozenset()
        if point is not None and point.sources:
            found.add(point.index)
            continue
        nodes = (node,) if point is None else point.nodes
        if unsure.intersection(nodes):
            return frozenset()
        seen.update(nodes)
        passed.update(nodes)
        for part in (part for n in nodes for part in on.get(n, ()) if part not in own):
            if len(part) == 1:
                # Its other side is not in the drawing.
                return frozenset()
            queue += [n for n in part if n not in seen]
            seen.update(part)
    return frozenset(found)


@dataclass(frozen=True)
class NamedLoad:
    """A load that a finding names. For `supplies_apart()` it can also be an input.

    `pins` are the nodes of the pins that it needs, with the Return pins
    last. For a load on three lines, they can be the two pins that share a
    line. `warned` is True when a pin reaches a terminal or a core before the
    supply.
    """

    rec: DeviceRec
    name: str
    pins: Sequence[int]
    warned: bool

    @property
    def text(self) -> str:
        """How a finding names the part: the bare tag when the device has no other load."""
        return py_name(self.rec.tag) if self._alone else self.rec.part_text(self.name)

    @property
    def code(self) -> Code:
        """`text` in the code of a hint, with the name that the drawing file binds."""
        return self.rec.code if self._alone else self.rec.part_code(self.name)

    @property
    def _alone(self) -> bool:
        """Whether the device alone names the part."""
        loads = [name for name, part in self.rec.parts.items() if isinstance(part, Load)]
        # A device that borrows its tag shares it with its lender, so the tag alone names the
        # lender.
        return loads == [self.name] and self.rec.lender is None


def _found(model: Model, loads: Sequence[NamedLoad], supply: str) -> Finding:
    """Return one finding for *loads*, at the wire that puts their return on the supply.

    The loads share their points and their tag. A part with no Return pin
    has its finding at the wire to its last pin. The finding is a warning
    when any of the loads reaches a terminal or a core first.
    """
    # Sorted by name, so that the order of the declarations changes no message.
    loads = sorted(loads, key=lambda load: load.text)
    where, change = _wired_at(model, loads[0].rec, {load.pins[-1] for load in loads})
    text = joined(list(dict.fromkeys(load.text for load in loads)))
    codes = spread(list({load.text: load.code for load in loads}.values()), last=" and ")
    many = len(loads) > 1
    pins = [str(model.collected.nodes[pin].pin) for pin in loads[0].pins]
    if len(pins) == 2 and not on_three_lines(loads[0].rec.parts[loads[0].name]):
        label = f"{text} {'have' if many else 'has'} {supply} on both sides"
        are, its = ("are", "their") if many else ("is", "its")
        hint: Words = Hint(
            f"change {change} so that ", codes, f" {are} between the two sides of {its} supply"
        )
    else:
        on = f"both {joined(pins)}" if len(pins) == 2 else "every pin"
        label = f"{text} {'have' if many else 'has'} {supply} on {on}"
        hint = Hint(f"change {change} so that the pins of ", codes, " are on different lines")
    level: Level = "warning" if any(load.warned for load in loads) else "error"
    if level == "warning":
        hint = Hint(hint, _LEADS_OFF)
    return finding("same-supply", site(where, label), hint=hint, level=level)


def _wired_at(model: Model, rec: DeviceRec, ends: Set[int]) -> tuple[Where, str]:
    """Return where the first wire to one of the pins *ends* of *rec* is written, and what to change there."""
    tied = ("mount", "jumper", "join")
    wires = [c for c in model.connections if ends & {c.a, c.b}]
    first = min(wires, key=lambda c: (c.kind in tied, c.order), default=None)
    if first is None:
        return rec.where, "power()"
    where = target_at(first.decl) if first.decl is not None else connection_at(first)
    ways = {"ret": "power() or ret=", "pin": "power() or the .pin()"}
    return where, ways.get(first.kind, "power()")


def supplies_apart(model: Model) -> list[Finding]:
    """Warn about each load or input whose two sides are on supplies that no wire joins.

    A neutral can be grounded outside the drawing, so the build can't know whether the ground
    joins the two. The finding says what happens in either case.

    The sides of a load are the pins that it needs, and those of an input are its pin and its
    common. A side is on each source that it reaches through contacts, open or closed. The
    check skips loads in series, and a part with a side that reaches no source, the earth
    rail, a mistake that another finding covers, or a source with no other side in the
    drawing. An output of a PLC is checked as the contact that feeds its load. Parts between
    the same sources share a finding, because one wire can be the cause of them all.
    """
    col, unsure = model.collected, _unsure(model)
    joint = _joint_supplies(model)
    sources = {model.joined.get(n.index, n.index) for n in col.nodes if n.source} - col.earth
    count = Counter(joint(n) for n in sources)
    poles: dict[int, list[Nodes]] = {}
    for pole in through_poles(model):
        for node in pole.nodes:
            poles.setdefault(node, []).append(tuple(pole.nodes))

    def reached(pin: int) -> set[int]:
        """Return the sources that *pin* reaches, or nothing when in doubt."""
        points = _supplies(model, pin, set(), poles, unsure, set())
        found = {n for at in points for n in model.points[at].sources}
        return set() if any(n in col.earth or count[joint(n)] < 2 for n in found) else found

    apart: dict[tuple[str, str], list[tuple[NamedLoad, Where]]] = {}
    for rec in model.project.devices:
        commons = {name: g.common for g in rec.groups.values() for name in g.parts}
        for name, part in rec.parts.items():
            at = ""
            if isinstance(part, Load):
                pins = _needed(model, rec, part)
            elif part.role == "Input" and len(part.pins) == 1 and name in commons:
                pins = [col.pin(rec, pin) for pin in (*part.pin_names, *commons[name])]
                at = f" at {joined([rec.pin_text(pin) for pin in commons[name]])}"
            else:
                continue
            sides = [reached(pin) for pin in pins]
            # Two commons of one input may be on two supplies, so only its own pin counts.
            for i, side in enumerate(sides[:1] if at else sides):
                rest = set[int]().union(*sides[:i], *sides[i + 1 :])
                if rest and all(sides) and {*map(joint, side)}.isdisjoint(map(joint, rest)):
                    one, two = (
                        joined(sorted({source_text(model, n) for n in x})) for x in (side, rest)
                    )
                    where, _ = _wired_at(model, rec, {pins[0 if at else -1]})
                    load = NamedLoad(rec, name, pins, False)
                    apart.setdefault((one, two + at), []).append((load, where))
                    break
    return [_apart_found(parts, *key) for key, parts in apart.items()]


def _apart_found(parts: Sequence[tuple[NamedLoad, Where]], one: str, two: str) -> Finding:
    """Return the finding for *parts*, with one side on *one* and the other on *two*."""
    loads = sorted((load for load, _ in parts), key=lambda load: name_order(load.text))
    by_text = {load.text: load.code for load in loads}
    has, it_gets, its = "has", "it gets", "its"
    if len(by_text) > 1:
        has, it_gets, its = "have", "they get", "their"
    label = (
        f"{joined([*by_text])} {has} {one} on one side and {two} on the other, and no wire joins "
        f"the two supplies, so {it_gets} no current, or {its} current returns through the ground"
    )
    hint = Hint(
        "wire ",
        spread([*by_text.values()], last=" and "),
        " between the two sides of one supply. If the two are meant to be one supply, tie the "
        "minus outputs of the two power supplies with a wire, or declare the rails in one "
        "Rail.supply()",
    )
    places = sorted({where for _, where in parts}, key=lambda x: (x.file, x.line, x.col))
    frames = [site(where, "" if i else label) for i, where in enumerate(places)]
    return finding("supplies-apart", *frames, hint=hint, level="warning")


def _joint_supplies(model: Model) -> Callable[[int], int]:
    """Return a function that maps a source to its group of joined supplies.

    A wire and a contact, open or closed, join two supplies, and a bond to earth does not. A
    device with a Source part, such as a drive, joins the pins of its Load and Source parts, its
    Return pins, the commons of its inputs, and each pin that is in no part and is no other
    common, except Earth and Shield. So the common of its relays joins nothing. A type with
    `groundable = True`, such as a power supply, isolates its output.
    """
    col = model.collected
    links = [(point.nodes[0], n) for point in model.points for n in point.nodes]
    links += model.joined.items()
    links += [(min(x.nodes), max(x.nodes)) for x in through_poles(model)]
    first: dict[Hashable, int] = {}
    sources = [n for n in col.nodes if n.source and n.index not in col.earth]
    links += [(first.setdefault(supply_of(n), n.index), n.index) for n in sources]
    for rec in model.project.devices:
        if not rec.groundable and any(isinstance(part, Source) for part in rec.parts.values()):
            inside = {p for p, pin in rec.pins.items() if pin.function == "Return"}
            apart = {p for p, pin in rec.pins.items() if pin.function in ("Earth", "Shield")}
            for part in rec.parts.values():
                (inside if isinstance(part, Load | Source) else apart).update(part.pin_names)
            for group in rec.groups.values():
                fed = any(rec.parts[name].role == "Input" for name in group.parts)
                (inside if fed else apart).update(group.common)
            pins = [col.pin(rec, p) for p in rec.pins if p in inside or p not in apart]
            links += [(pins[0], pin) for pin in pins]
    return groups(links)
