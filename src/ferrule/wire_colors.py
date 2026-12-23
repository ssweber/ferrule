"""Work out the color of each wire.

The first of these that applies is the color of a wire:

1. The color of the conductor that it is, when a maker made that conductor: a
   lead that `leads=` names, a lead of a cordset or a pigtail, or a core of a
   cable. The marking of some of them is no color, such as core 18.
2. The color that `color=` states on the `.pin()` that makes the wire. It
   covers no other wire.
3. The color that `color=` states beside the wire number, or on a contact
   whose number the build picks. It covers every wire with that number. When
   a rail or a supply names the point, it covers only the wires at the
   contact's own screw. The rest of the supply keeps its color.
4. The color of the circuit. A conductor of a maker never gets this one,
   because the build doesn't know its color.

The colors of 2 and 3 are the exceptions. The pages print them, and no other
color. `_exceptions()` is the only place that decides which wires an exception
covers.

A circuit starts at a rail or at a supply output, and it goes on through the
poles of Through parts, as the voltage does (volts.py). It never goes into a
point with a source of its own, such as the output of a power supply. When
`color=` states a color for the supply, the whole circuit has it. Otherwise
each point has the shop's color (`ShopColors`) for the kind of circuit that
it is on:

- A rail of `Rail.earth()` is earth.
- A Source part can name the kind of circuit that starts there, as in
  `Source("DCM", circuit="drive_signal")`. When the shop's table has a line of
  that name, the circuit has its color. Otherwise the name changes nothing. On
  a point that another source is on too, such as a drive's common that a
  `.pin()` ties to the 0 V rail, the build can't tell which circuit the wires
  belong to.
- A `neutral=` rail, or a source that is bonded to earth, is a grounded
  conductor.
- On any other conductor, the loads of the point decide between a power
  circuit and a control circuit (`_kind`). So the line of a supply can be on
  a power circuit, and its wires past a limit switch on a control circuit.
  The type of a load says which of the two it is on (`Load(circuit=)`). What
  switches the load says nothing about that.

A wire has no color when the build can't tell the circuit, and when circuits
of two colors reach it. That is no finding, because the build never guesses a
color.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, TypeVar

from ferrule.colors import Circuit, Color, ShopColors
from ferrule.connect import Connection
from ferrule.findings import Where
from ferrule.ids import CoreId
from ferrule.opened import paths_in
from ferrule.parts import Load, LoadCircuit, Source
from ferrule.project import DeviceRec, PinDecl, is_supply
from ferrule.quantities import HP, Voltage
from ferrule.resolve import Model, ModelPoint, ModelWire
from ferrule.volts import across, pins_of, points_of, spread, to_neutral, voltages

T = TypeVar("T")

CONTROL_VOLTS = {"ac": 120.0, "dc": 250.0}
"""The highest voltage of a control circuit, on AC and on DC.

NFPA 79 sets the two limits. The numbers are from page 4 of Siemens' white paper
"Panel Building USA, NFPA 79 - changes in edition 2018", May 2018: "According
to NFPA 79, a maximum of 120 V AC or 250 V DC generally applies to control
circuits." Nobody has compared them with the text of the standard itself.
https://assets.new.siemens.com/siemens/assets/api/uuid:98dd9d14-76e5-4a4e-81c3-a843ffdf2f4f/nfpa79-whitepaper-icp-us.pdf
"""

_Start = Color | Circuit | Literal["ac", "dc"] | None
"""What a source says of its circuit: a color, a kind, or only AC or DC. None says nothing."""


@dataclass(frozen=True)
class WireColor:
    """The color of a wire as the wire list prints it, or None when the build can't tell it.

    `mark` holds the words that a page prints beside the wire. It is empty
    unless `color=` states an exception for the wire.
    """

    text: str | None = None
    mark: tuple[str, ...] = ()


@dataclass(frozen=True)
class Stated:
    """A color that a `color=` states, the call that states it, and the `.pin()` when it is one."""

    color: Color
    where: Where
    decl: PinDecl | None = None


@dataclass
class _Exception:
    """An exception, and the wires that it covers, by their index in `Model.wires`.

    `nodes` are the places that its wires are on, and `name` is how a
    finding names those wires at the start of a sentence.
    """

    said: Stated
    wires: set[int]
    nodes: set[int]
    name: str


@dataclass(frozen=True)
class _Wire:
    """A wire, and each thing that says its color.

    `own` holds the ends of the wire that are a conductor of a maker, with
    the conductor's color, or None when its marking is no color. `pinned`
    is what the `.pin()`s that make the wire state, and `numbered` what
    a row states for it beside a number or on a contact.
    """

    wire: ModelWire
    own: dict[int, Color | None]
    pinned: list[Stated]
    numbered: list[Stated]

    @property
    def colors(self) -> list[Color]:
        """The colors of the conductors of a maker that the wire is."""
        return [color for color in self.own.values() if color is not None]

    @property
    def exceptions(self) -> list[Stated]:
        """The exceptions that the wire takes. Two of them have two colors only by mistake."""
        return [] if self.colors else self.pinned or self.numbered


def wire_colors(model: Model, shop: ShopColors) -> list[WireColor]:
    """Return the color of each wire of *model*, in the order of `model.wires`."""
    circuits = _circuits(model, shop)
    found: list[WireColor] = []
    for each in _wires(model):
        if each.colors:
            # A conductor of a maker at both ends has the color of each.
            found.append(WireColor(", ".join(dict.fromkeys(map(str, each.colors)))))
            continue
        # The `two-colors` check reports two stated colors, and the wire then has none.
        stated = _only(said.color for said in each.exceptions)
        color = stated if each.exceptions or each.own else circuits.get(each.wire.point)
        mark = () if stated is None else (str(stated),)
        found.append(WireColor(None if color is None else str(color), mark))
    return found


def conflicts(model: Model) -> list[tuple[str, Stated, Stated]]:
    """Return each two places that state different colors for one thing, with the name of the thing.

    The first place comes first. The color of a row is an exception to the
    color of the supply, and a color on a `.pin()` is an exception to both,
    so two of different kinds never conflict.
    """
    groups = [(_name(model, index), group) for index, group in _of_supplies(model).items()]
    for each in _wires(model):
        name = _name(model, each.wire.point)
        groups += [(name, each.numbered), (name, each.pinned)]
    found: dict[tuple[str, Stated, Stated], None] = {}
    for name, group in groups:
        seen = {said.color for said in group[:1]}
        for other in group[1:]:
            if other.color not in seen:
                seen.add(other.color)
                # Two places can state colors for many wires of one number. That is one conflict.
                found[name, group[0], other] = None
    return list(found)


def unused(model: Model) -> list[tuple[Stated, str]]:
    """Return each exception that no wire takes, with a sentence that says why."""
    wires = _wires(model)
    found: list[tuple[Stated, str]] = []
    for each in _exceptions(model):
        said, on = each.said, [wires[index] for index in sorted(each.wires)]
        if not model.unresolved.isdisjoint(each.nodes):
            continue
        if any(said in wire.exceptions or said.color in wire.colors for wire in on):
            continue
        why = f"No wire is {said.color}, because this place asks for no wire."
        for wire in on[:1]:
            node = next((node for node, color in wire.own.items() if color is not None), None)
            if node is None:
                has, reason = wire.pinned[0].color, "a .pin() states another color for it"
            else:
                kind = "core" if isinstance(model.id(node), CoreId) else "lead"
                has, reason = wire.own[node], f"it is the {kind} {model.text(node)}"
            why = f"{each.name} is {has} and not {said.color}, because {reason}."
        found.append((said, why))
    return found


def _wires(model: Model) -> list[_Wire]:
    """Return each wire of *model* with what says its color, in the order of `model.wires`."""
    col = model.collected
    own = {
        col.pin(rec, pin): color
        for rec in (*model.project.devices, *(cable._rec for cable in model.project.cables))
        for pin, color in rec.conductors.items()
    }
    pinned: dict[int, list[Stated]] = {}
    numbered: dict[int, list[Stated]] = {}
    for each in _exceptions(model):
        states = numbered if each.said.decl is None else pinned
        for index in each.wires:
            states.setdefault(index, []).append(each.said)
    return [
        _Wire(
            wire,
            {n: own[n] for n in (wire.connection.a, wire.connection.b) if n in own},
            pinned.get(index, []),
            numbered.get(index, []),
        )
        for index, wire in enumerate(model.wires)
    ]


def _exceptions(model: Model) -> list[_Exception]:
    """Return each exception of *model* with the wires that it covers, in the order of the file.

    A `.pin()` covers the wires that it asks for. A row covers every wire
    with the number of its point. When the point belongs to a supply
    (`_on_supply`), the row covers only the wires that the drawing asks for
    at the screw where the line leaves the contact.
    """
    col = model.collected
    found: dict[tuple[Stated, int | None], _Exception] = {}
    for painted in col.painted:
        if painted.source or painted.node not in model.point_of:
            continue
        point = model.points[model.point_of[painted.node]]
        if _on_supply(model, point):
            nodes = {painted.node}
            on = {index for c, index in model.wire_of if painted.node in (c.a, c.b)}
            name = f"The wire on {model.text(painted.node)}"
        else:
            nodes = set(point.nodes)
            on = {index for index, wire in enumerate(model.wires) if wire.point == point.index}
            name = _name(model, point.index)
        said = Stated(painted.color, painted.where)
        each = found.setdefault((said, point.index), _Exception(said, set(), set(), name))
        each.wires |= on
        each.nodes |= nodes
    for decl in model.project.pin_decls:
        said = _stated(decl)
        pins = [col.pin(decl.device, name) for name in col.effective[id(decl)]]
        if said is not None and pins:
            on = {index for c, index in model.wire_of if _asked_by(c) is decl}
            name = f"The wire on {model.text(pins[0])}"
            found[said, None] = _Exception(said, on, set(pins), name)
    return sorted(found.values(), key=lambda each: _place(each.said))


def _on_supply(model: Model, point: ModelPoint) -> bool:
    """Say whether *point* belongs to a supply, so that no row can color all of it.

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


def _stated(decl: PinDecl | None) -> Stated | None:
    """Return the color that *decl* states for its wires, or None when it states none."""
    if decl is None or decl.color is None or (colors := decl.color.of(1)) is None:
        return None
    return None if colors[0] is None else Stated(colors[0], decl.color.where, decl)


def _of_supplies(model: Model) -> dict[int, list[Stated]]:
    """Return the colors that the supplies on each point state, by its index, in file order."""
    col = model.collected
    painted = [(each.node, each.color, each.where) for each in col.painted if each.source]
    painted += [
        (node.index, node.rail.color, node.rail.where)
        for node in col.nodes
        if node.rail is not None and node.rail.color is not None
    ]
    found: dict[int, list[Stated]] = {}
    for node, color, where in painted:
        if node in model.point_of:
            said = found.setdefault(model.point_of[node], [])
            if (one := Stated(color, where)) not in said:
                said.append(one)
    return {index: sorted(said, key=_place) for index, said in sorted(found.items())}


def _place(said: Stated) -> tuple[str, int, int, str]:
    """Return a sort key that puts what the drawing states in the order of the file."""
    return (said.where.file, said.where.line, said.where.col, str(said.color))


def _name(model: Model, index: int) -> str:
    """Return how a finding names the wires on the point *index*, at the start of a sentence."""
    name = model.points[index].name
    return f"Wire {name}" if name else "One wire"


# ── The color of a circuit ─────────────────────────────────────────────


def _circuits(model: Model, shop: ShopColors) -> dict[int, Color | None]:
    """Return the color that the circuits on each point give its wires, by the point's index."""
    fed = voltages(model).feeds
    stated = _of_supplies(model)
    grounded = {bond.other for bond in model.bonds}
    volts = {rail.name: rail.voltage for rail in model.project.rails}
    starts: dict[int, frozenset[_Start]] = {}
    for point in model.points:
        if not point.sources:
            continue
        found: set[_Start] = {said.color for said in stated.get(point.index, ())}
        if not found and not model.collected.earth.isdisjoint(point.sources):
            found = {"earth"}
        if not found:
            found = _named(model, point, shop)
        for feed in () if found else fed.get(point.index, ()):
            # A neutral has no voltage of its own, so its lines say whether it is AC.
            volt = next((v for name in feed.supply if (v := volts.get(name))), feed.voltage)
            if volt is None or volt.ac == volt.dc:
                found.add(None)
            elif feed.neutral or point.index in grounded:
                found.add("neutral" if volt.ac else "grounded_dc")
            else:
                found.add("ac" if volt.ac else "dc")
        starts[point.index] = frozenset(found or {None})
    loads = _loads(model)

    def color(start: _Start, index: int) -> Color | None:
        if isinstance(start, Color) or start is None:
            return start
        if start == "ac" or start == "dc":
            kind = _kind(start, loads.get(index, set()))
            return None if kind is None else shop.of(kind)
        return shop.of(start)

    return {
        index: _only(color(start, index) for start in reached)
        for index, reached in spread(model, starts).items()
    }


def _named(model: Model, point: ModelPoint, shop: ShopColors) -> set[_Start]:
    """Return the colors of the circuits that the sources on *point* name.

    A name with no line in the table doesn't count. The result is empty when no
    source has a name that counts. Otherwise each source without one adds None.
    Pins that a device joins inside are one source.
    """
    named: dict[int, set[_Start]] = {}
    for index in point.nodes:
        node = model.collected.nodes[index]
        if not node.source:
            continue
        found = named.setdefault(model.joined.get(index, index), set())
        for part in () if node.device is None else node.device.parts.values():
            if isinstance(part, Source) and node.pin in part.pin_names:
                if part.circuit is not None and shop.has(part.circuit):
                    found.add(shop.of(part.circuit))
    if not any(named.values()):
        return set()
    return {color for found in named.values() for color in found or {None}}


def _kind(current: Literal["ac", "dc"], loads: set[LoadCircuit]) -> Circuit | None:
    """Return the kind of circuit of an ungrounded conductor that feeds *loads*.

    A conductor that feeds a power load is on a power circuit, also when it
    feeds control loads too. The control circuit starts at the first point
    that feeds control loads only. A conductor that feeds no load has no kind.
    """
    if "power" in loads:
        return "power"
    if loads:
        return "ac_control" if current == "ac" else "dc_control"
    return None


def _loads(model: Model) -> dict[int, set[LoadCircuit]]:
    """Return the kinds of the loads that each point feeds, by the point's index.

    A point feeds a load when it is on a way from the load to a source,
    through any contacts (opened.py). A way ends at the first source, so
    the output of a power supply feeds its own loads and the line before
    the power supply does not.
    """
    on: dict[int, set[LoadCircuit]] = {}
    for rec, pins, kind in _consumers(model):
        for point in points_of(model, rec, pins):
            on.setdefault(point, set()).add(kind)
    found = {point: set(kinds) for point, kinds in on.items()}
    for pole, points in paths_in(model).behind.items():
        kinds = {kind for point in points for kind in on.get(point, ())}
        for point in pole:
            found.setdefault(point, set()).update(kinds)
    return found


def _consumers(model: Model) -> list[tuple[DeviceRec, tuple[str, ...], LoadCircuit]]:
    """Return each part that draws current or reads a signal, with its pins and its circuit.

    A load is on the circuit that its type states (`Load.circuit`). A motor
    is on a power circuit: a part that `hp=` describes, or whose draw is in
    horsepower. Everything else is on a control circuit, such as a coil, a
    PLC input or the supply of a sensor, unless its voltage is too high for
    one (`_above_control`).
    """
    motors = {
        (id(load.rec), load.part) for load in voltages(model).loads if isinstance(load.draw, HP)
    }
    motors |= {(id(rec), name) for rec in model.project.devices for name in rec.motors}
    found: list[tuple[DeviceRec, tuple[str, ...], LoadCircuit]] = []

    def add(rec: DeviceRec, pins: tuple[str, ...], stated: LoadCircuit | None = None) -> None:
        high = stated is None and _above_control(model, rec, pins)
        found.append((rec, pins, stated or ("power" if high else "control")))

    for rec in model.project.devices:
        held: set[str] = set()
        for name, part in rec.parts.items():
            if part.role not in ("Load", "Transform", "Input", "Reference"):
                continue
            pins = pins_of(rec, name)
            held.update(pins)
            stated = part.circuit if isinstance(part, Load) else None
            add(rec, pins, stated or ("power" if (id(rec), name) in motors else None))
        commons = {pin for group in rec.groups.values() if not group.output for pin in group.common}
        add(
            rec,
            tuple(
                name
                for name, pin in rec.pins.items()
                if name not in held and (pin.function in ("Supply", "Return") or name in commons)
            ),
        )
    return found


def _above_control(model: Model, rec: DeviceRec, pins: tuple[str, ...]) -> bool:
    """Say whether *pins* of *rec* have a voltage that no control circuit can have.

    That is a voltage between two of the pins that is above `CONTROL_VOLTS`.
    A drive's output can go up to the high end of its range, so that end counts.
    When the build can't tell one, such as on a load whose other side is not
    wired, the line that feeds a pin decides, by its voltage to the neutral.
    """

    def above(volts: Voltage) -> bool:
        return volts.high > CONTROL_VOLTS["ac" if volts.ac else "dc"]

    fed = voltages(model).feeds
    if each := across(model, fed, rec, pins):
        return any(above(one.voltage) for one in each)
    lines = [
        volts
        for point in points_of(model, rec, pins)
        for feed in fed.get(point, ())
        if not feed.neutral and (volts := to_neutral(feed)) is not None
    ]
    return any(above(volts) for volts in lines)


def _only(items: Iterable[T | None]) -> T | None:
    """Return the only one of *items*, or None when there is another number of them."""
    each = set(items)
    return each.pop() if len(each) == 1 else None
