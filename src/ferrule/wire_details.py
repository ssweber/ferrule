"""Work out which wires each `color=`, `gauge=` and `kind=` of the drawing covers.

A detail is a color, a size or a kind (`ferrule.details`). The first of these
that states a detail decides it for a wire, and each detail is decided on its own:

1. A `.pin()` that makes the wire. It covers no other wire.
2. A row, beside the wire number or on a contact whose number the build
   picks. It covers every wire with that number. When a rail or a supply
   names the point, it covers only the wires at the contact's own screw. The
   rest of the supply stays as it is.
3. A rail or a supply output, for its whole circuit. The circuit goes on
   through the poles of Through parts and never into a point with a source of
   its own, as the voltage does (volts.py). A supply that states nothing says
   nothing about the wire, so where two circuits meet, the wire takes what
   one of them states. `conflicts()` reports two circuits that clash
   (`_clashes`).

None of the three covers a conductor that a maker made, such as a lead or a
core of a cable, because no drawing chooses that wire
(`DetailedWire.exceptions`). The class of a cable can state the size of its
cores, and a wire on a core has that size.

The details of 1 and 2 are the exceptions. The pages print them, and no
others. `reaches()` is the only place that decides which wires an exception
covers.

`settled()` is the only place that says the size and the kind of a wire. The
wire list, the pages and the checks of a fuse or a breaker all read it. The
color of a wire has more sources, such as the marking of a lead and the shop's
table, so `ferrule.wire_colors` works it out.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ferrule.collected import Connection, SupplyLine
from ferrule.details import DETAILS, Detail, LineValues, Value
from ferrule.findings import Where
from ferrule.ids import CoreId
from ferrule.project import DeviceRec, PinDecl, is_supply, name_order
from ferrule.resolve import Model, ModelPoint, ModelWire
from ferrule.volts import spread


@dataclass(frozen=True)
class Stated:
    """A detail that the drawing states, the keyword that states it, and the `.pin()` when it is one.

    `line` is the line of the supply that states it for its whole circuit.
    `cable` is the cable whose class states it for its cores, and `where` is
    then the declaration of the cable. An exception has neither.
    """

    detail: Detail
    value: Value
    written: LineValues
    decl: PinDecl | None = None
    line: SupplyLine | None = None
    cable: DeviceRec | None = None

    @property
    def where(self) -> Where:
        """The call that states the detail."""
        return self.written.where

    @property
    def exception(self) -> bool:
        """Whether a row or a `.pin()` states the detail."""
        return self.line is None and self.cable is None


@dataclass
class Reach:
    """An exception, and the wires that it covers, by their index in `Model.wires`.

    `nodes` are the places that its wires are on, and `name` is how a
    finding names those wires at the start of a sentence.
    """

    said: Stated
    wires: set[int]
    nodes: set[int]
    name: str


@dataclass(frozen=True)
class DetailedWire:
    """A wire, and each thing that states one detail of it.

    `own` holds the ends of the wire that are a conductor of a maker, with
    the value that the conductor has. That is the color that its marking
    names, or the size that the class of its cable states. It is None when
    the maker's part states none. `pinned` is what
    the `.pin()`s that make the wire state, and `numbered` what a row states
    for it beside a number or on a contact.
    """

    wire: ModelWire
    own: dict[int, Value | None]
    pinned: list[Stated]
    numbered: list[Stated]

    @property
    def made(self) -> list[Value]:
        """The values of the conductors of a maker that the wire is."""
        return [value for value in self.own.values() if value is not None]

    @property
    def exceptions(self) -> list[Stated]:
        """The exceptions that the wire takes. Two of them have two values only by mistake.

        A conductor of a maker takes none, also when its marking is no color.
        """
        return [] if self.own else self.pinned or self.numbered

    @property
    def takes_circuit(self) -> bool:
        """Whether the wire takes the detail of its circuit."""
        return not self.own and not self.exceptions


def settled(model: Model, detail: Literal["gauge", "kind"]) -> list[tuple[Stated, ...]]:
    """Return what states the *detail* of each wire of *model*, in the order of `model.wires`.

    When several places state one value, it is the first of them in the
    file. When they state different values, it is empty, and `two_details()`
    in checks/details.py reports them. A wire that ends on the cores of two
    cables has what the class of each one states.
    """
    circuits = _circuits(model, of_supplies(model, detail))
    cores = core_sizes(model) if detail == "gauge" else {}
    found: list[tuple[Stated, ...]] = []
    for each in detailed_wires(model, detail):
        if each.own:
            found.append(tuple(dict.fromkeys(cores[node] for node in each.own if node in cores)))
            continue
        one = _one(circuits.get(each.wire.point, ()) if each.takes_circuit else each.exceptions)
        found.append(() if one is None else (one,))
    return found


def _records(model: Model) -> list[DeviceRec]:
    """Return the record of each device and of each cable of *model*."""
    return [*model.project.devices, *(cable._rec for cable in model.project.cables)]


def core_sizes(model: Model) -> dict[int, Stated]:
    """Return the size of each core whose cable's class states one, by the core's node.

    A screw of a pre-made cable is none (`DeviceRec.cores`).
    """
    found: dict[int, Stated] = {}
    for rec in _records(model):
        if (size := rec.gauge) is not None:
            said = Stated("gauge", size, LineValues((size,), str(size), rec.where), cable=rec)
            cores = rec.cores if rec.premade else rec.conductors or rec.pins
            found |= {model.collected.pin(rec, pin): said for pin in cores}
    return found


def _circuits(model: Model, stated: Mapping[int, Sequence[Stated]]) -> dict[int, frozenset[Stated]]:
    """Return what the supplies of the circuits on each point state, by its index.

    *stated* has what the supplies on each point state. A supply that states
    nothing adds nothing.
    """
    starts = {index: frozenset(said) for index, said in stated.items()}
    return spread(model, starts) if starts else {}


def _one(found: Collection[Stated]) -> Stated | None:
    """Return the first of *found* in the file, or None when two of them clash."""
    return min(found, key=place) if found and not _clashes(found) else None


def _clashes(stated: Collection[Stated]) -> list[tuple[Stated, Stated]]:
    """Return each two of *stated* that can't both be right for one wire, in the order of the file.

    `settled()` and `conflicts()` both ask this function, so a size or a kind
    that the wire list leaves out always has a finding.

    Two different values clash, with one exception. A supply can state a
    color for each of its lines, and two of those lines can meet, as they do
    behind a reversing contactor. So two lines of one supply never clash over
    a color. Two supplies clash when the colors that they state here have
    none in common.
    """
    ordered = sorted(stated, key=place)
    colors: dict[tuple[str, ...], set[Value]] = {}
    for each in ordered:
        if each.line is not None and each.detail == "color":
            colors.setdefault(each.line.supply, set()).add(each.value)

    def clash(one: Stated, two: Stated) -> bool:
        if one.value == two.value or one.line is None or two.line is None or not colors:
            return one.value != two.value
        if one.line.supply == two.line.supply:
            return one.line == two.line
        return colors[one.line.supply].isdisjoint(colors[two.line.supply])

    found: dict[frozenset[Value], tuple[Stated, Stated]] = {}
    for index, other in enumerate(ordered):
        first = next((each for each in ordered[:index] if clash(each, other)), None)
        if first is not None:
            found.setdefault(frozenset((first.value, other.value)), (first, other))
    return list(found.values())


@dataclass(frozen=True)
class Conflict:
    """Two places that state different values for one thing. *first* comes first in the file.

    `name` is how a finding names the thing. `meet` is True when two
    supplies state the values, and their circuits meet on the wire.
    """

    name: str
    first: Stated
    other: Stated
    meet: bool = False


def conflicts(model: Model) -> list[Conflict]:
    """Return each two places that state different values for one thing.

    A detail of a row is an exception to the detail of the supply, and one
    on a `.pin()` is an exception to both, so two of different kinds never
    conflict. Two supplies conflict on each wire that takes the detail of its
    circuit. They get one finding, for the first of those wires by its name.
    A wire that a maker made takes no detail, so nothing conflicts on it.
    """
    # Two places can state values for many wires of one number. That is one conflict.
    found: dict[Conflict, None] = {}
    met: dict[tuple[Detail, frozenset[tuple[str, ...]]], Conflict] = {}
    for detail in DETAILS:
        supplies = _said_by_supplies(model, detail)
        groups = list(supplies.items())
        fed: set[int] = set()
        for each in detailed_wires(model, detail):
            if not each.own:
                groups += [(each.wire.point, each.numbered), (each.wire.point, each.pinned)]
            if each.takes_circuit:
                fed.add(each.wire.point)
        clashes = [(point, two) for point, group in groups for two in _clashes(group)]
        found |= dict.fromkeys(Conflict(wire_name(model, point), *two) for point, two in clashes)
        # A supply output that states two values has its finding already.
        known = {two for _, two in clashes}
        circuits = _circuits(model, supplies)
        for point in sorted(fed, key=lambda index: name_order(wire_name(model, index))):
            for first, other in _clashes(circuits.get(point, ())):
                if (first, other) not in known:
                    pair = frozenset(each.line.supply for each in (first, other) if each.line)
                    conflict = Conflict(wire_name(model, point), first, other, meet=True)
                    met.setdefault((detail, pair), conflict)
    return [*found, *met.values()]


@dataclass(frozen=True)
class Unused:
    """A detail that no wire takes, and a sentence that says why.

    `made` is True when a maker made the wire, so that no place in the
    drawing can state the detail for it.
    """

    said: Stated
    why: str
    made: bool


def unused(model: Model) -> list[Unused]:
    """Return each exception that no wire takes, and then each detail of a supply that none can take."""
    wires = {detail: detailed_wires(model, detail) for detail in DETAILS}
    found: list[Unused] = []
    for each in reaches(model):
        said = each.said
        on = [wires[said.detail][index] for index in sorted(each.wires)]
        if not model.unresolved.isdisjoint(each.nodes):
            continue
        # A wire that has the same value from another place is right too.
        taken = {each.value for wire in on for each in wire.exceptions}
        if said.value in taken.union(*(wire.made for wire in on)):
            continue
        why = f"No wire is {said.value}, because this place asks for no wire."
        for wire in on[:1]:
            if wire.own:
                # The end whose marking names a color comes first.
                node = min(wire.own, key=lambda node: (wire.own[node] is None, node))
                kind = "core" if isinstance(model.id(node), CoreId) else "lead"
                has, reason = wire.own[node], f"it is the {kind} {model.text(node)}"
            else:
                has = wire.pinned[0].value
                reason = f"a .pin() states another {said.detail} for it"
            instead = "" if has is None else f"{has} and "
            why = f"{each.name} is {instead}not {said.value}, because {reason}."
        found.append(Unused(said, why, any(wire.own for wire in on[:1])))
    return found + [each for detail in DETAILS for each in _unused_of_supplies(model, detail)]


def _unused_of_supplies(model: Model, detail: Detail) -> list[Unused]:
    """Return each *detail* of a supply whose circuit reaches only conductors that a maker made.

    One call can state a detail for several lines, or for several supplies in
    a loop. It is unused only when no line can use it. A call whose
    circuit has no wire is not listed, and neither is one that `conflicts()`
    reports. The wire from the output of a power supply to the name of the
    output doesn't count, because it ends on no other device.
    """
    circuits = _circuits(model, _said_by_supplies(model, detail))
    if not circuits:
        return []
    # What each call states, with a wire that its circuit reaches.
    reached: dict[Where, list[tuple[Stated, DetailedWire]]] = {}
    for wire in detailed_wires(model, detail):
        if names_supply(wire.wire):
            continue
        for said in circuits.get(wire.wire.point, ()):
            reached.setdefault(said.where, []).append((said, wire))
    found: list[Unused] = []
    for where, on in reached.items():
        if not all(wire.own for _, wire in on):
            continue
        if any(said.value in wire.made for said, wire in on):
            continue
        points = [i for i, each in circuits.items() if any(s.where == where for s in each)]
        nodes = {node for index in points for node in model.points[index].nodes}
        clashes = [each for each in conflicts(model) if each.first.detail == detail]
        if not model.unresolved.isdisjoint(nodes) or any(
            where in (each.first.where, each.other.where) for each in clashes
        ):
            continue
        first = min((said for said, _ in on), key=place)
        lines = sorted({said.line.name for said, _ in on if said.line}, key=name_order)
        made = min((model.text(node) for _, wire in on for node in wire.own), key=name_order)
        why = (
            f"{' and '.join(lines)} {'reaches' if len(lines) == 1 else 'reach'} only factory "
            f"leads and cable cores, such as {made}, so {first.written.code(detail)} has no "
            "effect."
        )
        found.append(Unused(first, why, True))
    return found


def names_supply(wire: ModelWire) -> bool:
    """Say whether *wire* runs from the output of a power supply to the name of that output."""
    return wire.connection.kind == "supply"


def detailed_wires(model: Model, detail: Detail) -> list[DetailedWire]:
    """Return each wire of *model* with what states its *detail*, in the order of `model.wires`."""
    col = model.collected
    own: dict[int, Value | None] = {
        col.pin(rec, pin): color if detail == "color" else None
        for rec in _records(model)
        for pin, color in rec.conductors.items()
    }
    if detail == "gauge":
        own |= {node: said.value for node, said in core_sizes(model).items()}
    pinned: dict[int, list[Stated]] = {}
    numbered: dict[int, list[Stated]] = {}
    for each in reaches(model):
        if each.said.detail == detail:
            states = numbered if each.said.decl is None else pinned
            for index in each.wires:
                states.setdefault(index, []).append(each.said)
    return [
        DetailedWire(
            wire,
            {n: own[n] for n in (wire.connection.a, wire.connection.b) if n in own},
            pinned.get(index, []),
            numbered.get(index, []),
        )
        for index, wire in enumerate(model.wires)
    ]


def reaches(model: Model) -> list[Reach]:
    """Return each exception of *model* with the wires that it covers, in the order of the file.

    A `.pin()` covers the wires that it asks for. A row covers every wire
    with the number of its point. When the point belongs to a supply
    (`_on_supply`), the row covers only the wires that the drawing asks for
    at the screw where the line leaves the contact.

    The first call works them out and keeps them on the model.
    """
    if model.reaches is None:
        model.reaches = _reaches(model)
    return model.reaches


def _reaches(model: Model) -> list[Reach]:
    col = model.collected
    found: dict[tuple[Stated, int | None], Reach] = {}
    for each in col.detailed:
        if each.line is not None or each.node not in model.point_of:
            continue
        point = model.points[model.point_of[each.node]]
        if _on_supply(model, point):
            nodes = {each.node}
            on = {index for c, index in model.wire_of if each.node in (c.a, c.b)}
            name = f"The wire on {model.text(each.node)}"
        else:
            nodes = set(point.nodes)
            on = {index for index, wire in enumerate(model.wires) if wire.point == point.index}
            name = wire_name(model, point.index)
        said = Stated(each.detail, each.value, each.written)
        reach = found.setdefault((said, point.index), Reach(said, set(), set(), name))
        reach.wires |= on
        reach.nodes |= nodes
    for decl in model.project.pin_decls:
        pins = [col.pin(decl.device, name) for name in col.effective[id(decl)]]
        for said in _stated(decl) if pins else ():
            on = {index for c, index in model.wire_of if _asked_by(c) is decl}
            name = f"The wire on {model.text(pins[0])}"
            found[said, None] = Reach(said, on, set(pins), name)
    return sorted(found.values(), key=lambda each: place(each.said))


def _on_supply(model: Model, point: ModelPoint) -> bool:
    """Say whether *point* belongs to a supply, so that no row can state a detail of all of it.

    A rail or the name of a supply output names such a point. An output
    that the drawing gives no name is on one too, unless a row writes a wire
    number there.
    """
    if point.origin in ("rail", "inline"):
        return point.origin == "rail"
    owners = [model.collected.nodes[node].device for node in point.sources]
    return any(rec is not None and is_supply(rec) for rec in owners)


def _asked_by(connection: Connection) -> PinDecl | None:
    """Return the `.pin()` that asks for *connection*, or None when something else does.

    A `.pin()` through contacts asks for the wire to each contact too. The
    wire from the output of a supply to its name belongs to the supply.
    """
    place = connection.place
    return None if place is None or connection.kind == "supply" else place.decl


def _stated(decl: PinDecl) -> list[Stated]:
    """Return what *decl* states for its wires. A list of colors states none, and a finding says so."""
    return [
        Stated(detail, value, values, decl)
        for detail, values in decl.details.stated
        for value in values.of(1) or ()
        if value is not None
    ]


def of_supplies(model: Model, detail: Detail) -> dict[int, list[Stated]]:
    """Return the *detail* that the supplies on each point give their circuits, by its index.

    A detail that no wire can take (`unused()`) is not in it, so the wire
    from the output of a power supply to its name doesn't have it either.
    """
    idle = {each.said.where for each in _unused_of_supplies(model, detail)}
    return {
        index: used
        for index, on in _said_by_supplies(model, detail).items()
        if (used := [said for said in on if said.where not in idle])
    }


def _said_by_supplies(model: Model, detail: Detail) -> dict[int, list[Stated]]:
    """Return the *detail* that the supplies on each point state, by its index, in file order."""
    col = model.collected
    said = [
        (each.node, Stated(detail, each.value, each.written, line=each.line))
        for each in col.detailed
        if each.line is not None and each.detail == detail
    ]
    neutrals = {rail.name for rail in model.project.rails if rail.neutral}
    for node in col.nodes:
        if (rail := node.rail) is not None and detail in rail.details:
            names = rail.supply_names
            line = SupplyLine(rail.name, names, not neutrals.isdisjoint(names))
            said.append((node.index, Stated(detail, *rail.details[detail], line=line)))
    found: dict[int, list[Stated]] = {}
    for node, one in said:
        if node in model.point_of:
            on = found.setdefault(model.point_of[node], [])
            if one not in on:
                on.append(one)
    return {index: sorted(on, key=place) for index, on in sorted(found.items())}


def place(said: Stated) -> tuple[str, int, int, str, str]:
    """Return a sort key that puts what the drawing states in the order of the file.

    One call in a loop can state several details, for several supplies. The
    value and the name of the line give those an order.
    """
    line = "" if said.line is None else said.line.name
    return (said.where.file, said.where.line, said.where.col, str(said.value), line)


def wire_name(model: Model, index: int) -> str:
    """Return how a finding names the wires on the point *index*, at the start of a sentence."""
    name = model.points[index].name
    return f"Wire {name}" if name else "One wire"
