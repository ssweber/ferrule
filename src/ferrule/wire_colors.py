"""Work out the color of each wire.

The first of these that applies is the color of a wire:

1. The color of the conductor that it is, when a maker made that conductor: a
   lead that `leads=` names, a lead of a cordset or a pigtail, or a core of a
   cable. The marking of some of them is no color, such as core 18, and such
   a conductor has no color.
2. The color that a `.pin()` or a row states with `color=`
   (`ferrule.wire_details`).
3. The color of the circuit.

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
- A wire that stays live when the main switch is off is on an outside circuit
  (outside.py). When the build can't tell, the wire has a color only if the
  shop's table gives both answers the same one.
- A `neutral=` rail, or a source that is bonded to earth, is a grounded
  conductor.
- On any other conductor, the loads of the point decide between a power
  circuit and a control circuit (`_kind`). So the line of a supply can be on
  a power circuit, and its wires past a limit switch on a control circuit.
  The type of a load says which of the two it is on (`Load(circuit=)`). What
  switches the load says nothing about that.

A wire has no color when the build can't tell the circuit, and when circuits
of two colors reach it. That is a finding only when two supplies state
colors for the wire and have none in common (`wire_details.conflicts`), or when
the drawing doesn't say which supply comes from another panel
(`supplies_in_doubt()`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, TypeVar

from ferrule.another_panel import Answers, Supply, from_another_panel
from ferrule.circuit import Circuit
from ferrule.colors import CircuitKind, Color, ShopColors
from ferrule.model import Model, ModelPoint
from ferrule.opened import paths_in
from ferrule.outside import outside
from ferrule.parts import Load, LoadCircuit, Source
from ferrule.project import DeviceRec
from ferrule.quantities import HP, Voltage
from ferrule.volts import across, pins_of, points_of, to_neutral, voltages
from ferrule.wire_details import Stated, detailed_wires, of_supplies

T = TypeVar("T")

By = Stated | str
"""What gives a wire its color: a `color=`, or the name of a line in the shop's table."""

_Given = tuple[Color | None, By | None]
"""A color that a wire can have, or None, and what gives it."""

CONTROL_VOLTS = {"ac": 120.0, "dc": 250.0}
"""The highest voltage of a control circuit, on AC and on DC.

NFPA 79 sets the two limits. The numbers are from page 4 of Siemens' white paper
"Panel Building USA, NFPA 79 - changes in edition 2018", May 2018: "According
to NFPA 79, a maximum of 120 V AC or 250 V DC generally applies to control
circuits." Nobody has compared them with the text of the standard itself.
https://assets.new.siemens.com/siemens/assets/api/uuid:98dd9d14-76e5-4a4e-81c3-a843ffdf2f4f/nfpa79-whitepaper-icp-us.pdf
"""


@dataclass(frozen=True)
class _Named:
    """The name of a circuit that a part class states, with a line in the shop's table."""

    circuit: str


_Start = Stated | _Named | CircuitKind | Literal["ac", "dc"] | None
"""What a source says of its circuit: a color, a name, a kind, or only AC or DC. None says nothing."""


@dataclass(frozen=True)
class WireColor:
    """The color of a wire as the wire list prints it, or None when the build can't tell it.

    `stated` is True when a `color=` on a row or on a `.pin()` states it.
    `color` is the color as an object, and `by` holds each thing that gives
    it to the wire. A conductor that a maker made has neither.
    """

    text: str | None = None
    stated: bool = False
    color: Color | None = None
    by: frozenset[By] = frozenset()


def wire_colors(model: Model, shop: ShopColors, answers: Answers | None = None) -> list[WireColor]:
    """Return the color of each wire of *model*, in the order of `model.wires`.

    *answers* says which supplies are from another panel. Without it,
    `from_another_panel()` finds them.
    """
    if answers is None:
        answers = from_another_panel(model, shop)
    circuits = _circuits(model, shop, answers)
    found: list[WireColor] = []
    for index, each in enumerate(detailed_wires(model, "color")):
        if each.made:
            # A conductor of a maker at both ends has the color of each.
            found.append(WireColor(", ".join(dict.fromkeys(map(str, each.made)))))
            continue
        # The `two-colors` check reports two stated colors, and the wire then has none.
        if each.takes_circuit:
            given = circuits[index]
        else:
            given = [_stated(said) for said in each.exceptions]
        color = _only(color for color, _ in given)
        if color is None:
            found.append(WireColor())
            continue
        by = frozenset(by for _, by in given if by is not None)
        found.append(WireColor(str(color), not each.takes_circuit, color, by))
    return found


def _stated(said: Stated) -> _Given:
    """Return the color that *said* states, with *said* as what gives it."""
    assert isinstance(said.value, Color), said
    return said.value, said


def supplies_in_doubt(model: Model, shop: ShopColors) -> tuple[Supply, ...]:
    """Return the supplies that the build asks about, because each can come from another panel.

    The result is empty when the answer changes the color of no wire.
    """
    answers = from_another_panel(model, shop)
    asked = tuple(supply for supply, answer in answers.items() if answer is None)
    if not asked:
        return ()
    no, yes = (
        [each.text for each in wire_colors(model, shop, answers | dict.fromkeys(asked, live))]
        for live in (False, True)
    )
    return () if no == yes else asked


# ── The color of a circuit ─────────────────────────────────────────────


@dataclass(frozen=True)
class _Fed:
    """A feed that starts a circuit whose color the voltage decides, and not its name."""

    ac: bool
    grounded: bool


def _circuits(model: Model, shop: ShopColors, answers: Answers) -> list[list[_Given]]:
    """Return each color that a circuit gives each wire, in the order of `model.wires`."""
    fed = voltages(model).feeds
    stated = of_supplies(model, "color")
    grounded = {bond.other for bond in model.bonds}
    stays = outside(model, answers)
    volts = {rail.name: rail.voltage for rail in model.project.rails}
    starts: dict[int, frozenset[_Start | _Fed]] = {}
    for point in model.points:
        if not point.sources:
            continue
        found: set[_Start | _Fed] = set(stated.get(point.index, ()))
        if not found and not model.collected.earth.isdisjoint(point.sources):
            found = {"earth"}
        if not found:
            found |= _named(model, point, shop)
        for feed in () if found else fed.get(point.index, ()):
            # A neutral has no voltage of its own, so its lines say whether it is AC.
            volt = next((v for name in feed.supply if (v := volts.get(name))), feed.voltage)
            if volt is None or volt.ac == volt.dc:
                found.add(None)
                continue
            found.add(_Fed(volt.ac, feed.neutral or point.index in grounded))
        starts[point.index] = frozenset(found or {None})
    loads = _loads(model)

    def kinds(start: _Start | _Fed, wire: int) -> list[_Start]:
        if not isinstance(start, _Fed):
            return [start]
        ac = start.ac
        ordinary: _Start = "ac" if ac else "dc"
        hot: _Start = "outside_ac" if ac else "outside_dc"
        if start.grounded:
            ordinary, hot = "neutral" if ac else "grounded_dc", "outside_neutral"
        # When the build can't tell, both kinds count, and two colors give the wire none.
        answer = stays.wires.get(wire, False)
        return [ordinary, hot] if answer is None else [hot if answer else ordinary]

    def color(start: _Start, index: int) -> _Given:
        if isinstance(start, Stated):
            return _stated(start)
        if isinstance(start, _Named):
            return shop.of(start.circuit), start.circuit
        if start == "ac" or start == "dc":
            start = _kind(start, loads.get(index, set()))
        return (None, None) if start is None else (shop.of(start), start)

    circuit = Circuit.of(model)
    reached = circuit.flood(starts)
    if stays.opened:
        # Only the supplies that keep a wire live give it a color. The main switches are open for them.
        live = {index: starts[index] for index in starts.keys() & stays.live}
        reached |= circuit.flood(live, lambda pole: pole.key not in stays.opened)
    return [
        [
            color(kind, wire.point)
            for start in reached.get(wire.point, ())
            for kind in kinds(start, index)
        ]
        for index, wire in enumerate(model.wires)
    ]


def _named(model: Model, point: ModelPoint, shop: ShopColors) -> set[_Start]:
    """Return the circuits that the sources on *point* name.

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
                    found.add(_Named(part.circuit))
    if not any(named.values()):
        return set()
    return {start for found in named.values() for start in found or {None}}


def _kind(current: Literal["ac", "dc"], loads: set[LoadCircuit]) -> CircuitKind | None:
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
