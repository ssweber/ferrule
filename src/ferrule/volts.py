"""Work out the voltage at each point, the voltage across each load, and the current it draws.

A point gets its voltage from the rails and supply outputs that feed it:

- The `volts=` of an AC `Rail.supply()` is the voltage between any two of
  its lines. On DC, it is the voltage between the two rails of a supply that
  has two. Three DC rails can be +24 V, 0 V and -24 V, so nothing here tells
  the voltage between two of them.
- The rail that `neutral=` names is the neutral of that supply's lines.
- Rails of two supplies have no voltage between them, even when the
  supplies state the same voltage.
- The two outputs of a supply, such as PWS1's + and -, have the voltage that
  the supply's options state between them.
- One output part can have three pins, such as U, V and W of a drive. The
  build reads them as the three lines of one three-phase supply, so its AC
  voltage is the voltage between any two of them. Only a load on all three
  pins shows that this is right (`Voltages.three_phase`). When the stated
  voltage is a range, the device can be set to any voltage in it.
- A point that has no rail or supply output of its own gets them from each
  point that it reaches through the poles of Through parts. A contact
  carries the voltage of its source whether it is open or closed, so
  nothing here guesses a contact's state.

So two supplies with different voltages can feed one load, each through its
own contacts. `across()` returns each voltage that the load can get.

A rail or a supply output with no stated voltage feeds nothing. Neither
does the output of a device that is not a supply with a stated voltage,
such as an ignition control's valve output. Nothing here reports a
finding. The `volts-mismatch` check (checks/volts.py) reads the loads and
the inputs.
"""

from __future__ import annotations

import math
from collections.abc import Set
from dataclasses import dataclass, replace
from typing import Literal, TypeVar, assert_never

from ferrule.data import nameplate_volts
from ferrule.declare import Rail
from ferrule.hints import Code
from ferrule.model import Model
from ferrule.parts import Input, Load, Part, Resistance, Source, lone_returns
from ferrule.project import BusPower, DeviceRec, py_name
from ferrule.quantities import (
    NUMBERS,
    VA,
    Ambiguous,
    Amps,
    Kind,
    Quantity,
    Unusable,
    Value,
    Voltage,
    Watts,
    Wrong,
    parse,
)
from ferrule.view import Circuit, resistors

T = TypeVar("T")

UNITS = {"watts": "W", "va": "VA", "inrush_va": "VA", "ma": "mA", "amps": "A", "fla": "A"}
"""The unit that each number keyword of a draw or a rating is written in."""


@dataclass(frozen=True)
class Feed:
    """A rail, a neutral or a supply output that a point traces back to.

    `name` is the rail's name or the supply's tag. `node` is the rail, or
    the first pin of the supply output, or of the outputs that the device
    joins inside. `voltage` is a line's voltage to
    another line, or the voltage between a supply's two outputs. It is None
    only on a neutral. `to_neutral` is the line's voltage to the neutral when
    the rail states one. The two outputs of one supply have the same `pair`,
    and `high` is True on the output that the type's voltage keyword lists
    first, which is the + output when the type writes ("pos", "neg"). An
    output of two pairs, such as a center tap, has one feed for each pair.
    A rail has no pair. `supply` names the rails that one `Rail.supply()`
    declares, and is empty on a supply output.

    `line` is True on a pin of an output with three lines, such as a
    drive's. The three pins have the same `pair`, and each has its own `node`.
    """

    name: str
    node: int
    voltage: Voltage | None
    pair: tuple[int, int] | None = None
    high: bool = True
    neutral: bool = False
    to_neutral: Voltage | None = None
    supply: tuple[str, ...] = ()
    line: bool = False


Spot = tuple[tuple[int, int] | tuple[str, ...], tuple[int, int], tuple[str, str]]
"""A supply, as `Feed.pair` or `Feed.supply` writes it, two points that it feeds, and the feeds' names."""


@dataclass(frozen=True)
class Across:
    """The voltage across a part, and the rails or supplies that it comes from, by name.

    `three_phase` is True when three or more of the part's points are fed by an AC line.
    `short_line` names the line when the voltage runs from a short-form line,
    such as "480vac", to a neutral. The build then takes the written voltage
    as the voltage to neutral.

    `pairs` holds the key of each supply output pair that gives the voltage,
    as `Feed.pair` writes it. `rails` holds each `Rail.supply()` that gives
    it, written as the names of its rails. `spots` holds each two points that
    have the voltage between them, with the supply that gives it.

    `settable` is True when `voltage` is the range that a drive can be set to.
    The part then gets one voltage in the range.
    """

    voltage: Voltage
    sources: tuple[str, ...]
    three_phase: bool = False
    short_line: str | None = None
    pairs: frozenset[tuple[int, int]] = frozenset()
    rails: frozenset[tuple[str, ...]] = frozenset()
    spots: frozenset[Spot] = frozenset()
    settable: bool = False


@dataclass(frozen=True)
class Pair:
    """A supply output pair: the two parts of a device that its stated voltage is between.

    `parts` are in the order that the type's voltage keyword lists them, such
    as ("pos", "neg").
    """

    rec: DeviceRec
    parts: tuple[str, str]
    voltage: Voltage


@dataclass(frozen=True)
class Lines:
    """An output with three lines: a Source part of three pins, and the AC voltage between them."""

    rec: DeviceRec
    part: str
    voltage: Voltage


@dataclass(frozen=True)
class LoadVolts:
    """A part of a device, the voltage across it, and the current it draws in amps.

    `pins` are the pins that the voltage is measured on. `each` holds every
    voltage that the part can get, and is empty when the build can't tell
    one. `draw` is the part's first stated draw: the drawing's, or else the
    type's or the part class's. `amps` is None only when the part states no
    draw. When the build can't turn the draw into amps, such as watts on AC,
    `amps` is an `Unusable` with the reason.

    `bus` is set when *part* names a `Bus`, the power that the device takes
    through its host's bus. `pins` is then empty, and `each` holds the
    voltages across the host's part.

    `winding` is True when `amps` is the current of one winding of a part
    in delta, and not that of the whole part (currents.py).

    `counted_at` is `across` with the voltage that the build divides the
    watts or the VA of the part by (`loads()`).
    """

    rec: DeviceRec
    part: str
    pins: tuple[str, ...]
    each: tuple[Across, ...]
    draw: Quantity | None
    amps: float | Unusable | None
    bus: BusPower | None = None
    winding: bool = False
    counted_at: Across | None = None

    @property
    def across(self) -> Across | None:
        """The voltage across the part, or None when the build can't tell one or it can get several."""
        return lone(self.each)

    def misfits(self, fits: Set[Voltage]) -> list[Across]:
        """Return each voltage in `each` that is not in *fits*, with only the supplies that are wrong.

        A part with three or more points gets several voltages from one
        supply at the same time. A 240 VAC heater on L1, L2 and N has
        240 VAC between two of its points and 120 VAC between others. So a
        supply is right when every voltage that it gives between some two
        points is in *fits*. A voltage that only right supplies give is
        left out.
        """
        bad = [x for x in self.each if x.voltage not in fits]
        spoiled = {(supply, at) for x in bad for supply, at, _ in x.spots}
        right = {s for x in self.each for s, at, _ in x.spots if (s, at) not in spoiled}
        found = []
        for x in bad:
            names = {n for supply, _, two in x.spots if supply not in right for n in two}
            if names:
                found.append(replace(x, sources=tuple(sorted(names))))
        return found

    @property
    def mixed(self) -> bool:
        """Whether the part has other voltages between some two of its points than between others.

        A heater on L1, L2 and N has. A motor that gets 460 VAC from a drive
        or 480 VAC from its bypass has not, because it has one of the two
        between any two of its points.
        """
        between: dict[tuple[int, int], set[Voltage]] = {}
        for across in self.each:
            for _, points, _ in across.spots:
                between.setdefault(points, set()).add(across.voltage)
        return len({frozenset(x) for x in between.values()}) > 1

    @property
    def carrier(self) -> tuple[DeviceRec, str] | None:
        """The device and part whose pins carry this draw, or None when no device does.

        It is the part itself, or the host's part for a draw through a bus.
        A draw through a bus has none when the declaration names no host that
        fits.
        """
        return (self.rec, self.part) if self.bus is None else hosted(self.bus)

    @property
    def text(self) -> str:
        """How a finding names this load, as a row would name the part.

        A device's only part, or its default part, is the bare tag, such as
        "SV1". Any other part is "R5_8.coil[1]". The coil of a relay that
        has a name on its module is that name, "R5". A draw through a host's
        bus is never a bare tag, so it reads "AI2.logic". One winding of a
        motor reads "a winding of M1".
        """
        if self.winding:
            return f"a winding of {replace(self, winding=False).text}"
        if (relay := self.rec.relay_of(self.part)) is not None:
            return relay.text
        return py_name(self.rec.tag) if self._bare else self.rec.part_text(self.part)

    @property
    def code(self) -> Code:
        """`text` in the code of a hint, with the name that the drawing file binds."""
        if (relay := self.rec.relay_of(self.part)) is not None:
            return relay.code
        return self.rec.code if self._bare else self.rec.part_code(self.part)

    @property
    def _bare(self) -> bool:
        """Whether the device alone names this load."""
        rec = self.rec
        # A device that borrows its tag is one of several under it, so the tag alone is not it.
        if self.bus is not None or rec.lender is not None:
            return False
        return len(rec.parts) == 1 or rec.parts[self.part].default


def lone(each: tuple[Across, ...]) -> Across | None:
    """Return the only voltage in *each*, or None when there is none or more than one."""
    return each[0] if len(each) == 1 else None


def hosted(bus: BusPower) -> tuple[DeviceRec, str] | None:
    """Return the host and the host's part that carry *bus*, or None when no host fits."""
    match bus.host:
        case DeviceRec() as host:
            return host, bus.part
        case Unusable():
            return None
        case other:
            assert_never(other)


@dataclass(frozen=True)
class Untold:
    """A supply that can feed a load, while the build can't tell the voltage between its outputs.

    That is a `Rail.supply()` that states no voltage, two of three DC rails,
    or a device with no stated voltage between the two outputs. An example
    is X1 and X2 of a transformer that states only X1-X0 and X2-X0. `names`
    are the names of the two rails, or the tag of the device. `voltage` is
    what the drawing states for the supply, if it does: "24vdc" on three DC
    rails says that the supply is DC. It is None for a device that states
    both AC and DC. `fix` is the advice that lets the build tell the voltage,
    or empty when nothing does.
    """

    names: tuple[str, ...]
    voltage: Voltage | None
    fix: str


@dataclass(frozen=True)
class Voltages:
    """The feeds of each point, by the point's index, and the loads in declaration order.

    `pairs` maps the key of each supply output pair, as `Feed.pair` writes
    it, to the pair, in declaration order. `lines` does the same for each
    output with three pins.

    `inputs` holds each input, such as a PLC's. An input is in `loads` too
    only when something states its draw, so no total lists the others as a
    load with no draw.
    """

    feeds: dict[int, frozenset[Feed]]
    loads: list[LoadVolts]
    inputs: list[LoadVolts]
    pairs: dict[tuple[int, int], Pair]
    lines: dict[tuple[int, int], Lines]

    @property
    def three_phase(self) -> frozenset[tuple[int, int]]:
        """The outputs in `lines` that a load on all three pins shows to be three-phase."""
        found = {k for load in self.loads for x in load.each if x.three_phase for k in x.pairs}
        return frozenset(found & self.lines.keys())

    @property
    def checked(self) -> list[LoadVolts]:
        """The parts that `volts-mismatch` checks: each load and each input, once."""
        return [
            x for x in self.loads if not isinstance(x.rec.parts.get(x.part), Input)
        ] + self.inputs


def voltages(model: Model) -> Voltages:
    """Return the voltages of *model*. The first call works them out and keeps them on the model."""
    if model.voltages is None:
        stated, lines = supply_pairs(model), supply_lines(model)
        fed = feeds(model, stated, lines)
        model.voltages = Voltages(fed, loads(model, fed), inputs(model, fed), stated, lines)
    return model.voltages


def supply_pairs(model: Model) -> dict[tuple[int, int], Pair]:
    """Return each supply output pair with a stated voltage, keyed by its device's and value's index."""
    stated: dict[tuple[int, int], Pair] = {}
    for index, rec in enumerate(model.project.devices):
        for number, value in enumerate(rec.values):
            if value.kind == "volts" and len(value.parts) == 2:
                if isinstance(value.quantity, Voltage):
                    parts = (value.parts[0], value.parts[1])
                    stated[(index, number)] = Pair(rec, parts, value.quantity)
    return stated


def has_lines(part: Part | None) -> bool:
    """Say whether *part* is an output with three lines: a Source of three pins with no function."""
    return (
        isinstance(part, Source)
        and len(part.pins) == 3
        and all(pin.function is None for pin in part.pins)
    )


def supply_lines(model: Model) -> dict[tuple[int, int], Lines]:
    """Return each output with three lines that states an AC voltage, keyed as `supply_pairs()` keys a pair.

    A DC voltage gives nothing. As with three DC rails, the build can't tell
    the voltage between two of the pins.
    """
    stated: dict[tuple[int, int], Lines] = {}
    for index, rec in enumerate(model.project.devices):
        for number, value in enumerate(rec.values):
            if value.kind != "volts" or len(value.parts) != 1:
                continue
            (name,) = value.parts
            volts = value.quantity
            if isinstance(volts, Voltage) and volts.ac and not volts.dc:
                if has_lines(rec.parts.get(name)):
                    stated[(index, number)] = Lines(rec, name, volts)
    return stated


def untold(model: Model) -> list[tuple[Untold, ...]]:
    """Return the supplies that `Untold` describes, for each part in `Voltages.checked`."""
    col = model.collected
    outputs = _outputs(model, voltages(model).pairs, voltages(model).lines)
    # The pairs that shared outputs link, such as those of each tap of one winding.
    linked: list[set[tuple[int, int] | None]] = []
    for found in outputs.values():
        pairs = {f.pair for f in found}
        met = [group for group in linked if group & pairs]
        linked = [group for group in linked if not group & pairs] + [pairs.union(*met)]
    reached = spread(model, {p.index: frozenset(p.sources) for p in model.points if p.sources})

    def supply(a: int, b: int) -> Untold | None:
        """Return the one supply that has *a* and *b* as two outputs, or None."""
        x, y = col.nodes[a], col.nodes[b]
        if x.rail is not None and y.rail is not None:
            one, two = _rail_feed(x.rail, a), _rail_feed(y.rail, b)
            if a == b or not one.supply or one.supply != two.supply or between(one, two):
                return None
            names = tuple(sorted((one.name, two.name)))
            volts = one.voltage or two.voltage
            fix = (
                "" if volts else f"write volts= in the Rail.supply() that declares {one.supply[0]}"
            )
            return Untold(names, volts, fix)
        a, b = model.joined.get(a, a), model.joined.get(b, b)
        if x.device is None or x.device is not y.device or a == b:
            return None
        one, two = ({f.pair for f in outputs.get(n, ())} for n in (a, b))
        # Two outputs of one pair have its voltage. Two of different pairs have a voltage between
        # them only when shared outputs link the pairs, and no keyword states how much.
        if one & two or (one and two and not any(one & p and two & p for p in linked)):
            return None
        rec = x.device
        parts = {n for n, part in rec.parts.items() if {x.pin, y.pin} & {*part.pin_names}}
        on_parts = [v.quantity for v in rec.values if v.kind == "volts" and parts & {*v.parts}]
        stated = [q for q in on_parts if isinstance(q, Voltage)]
        volts = stated[0] if len({(q.ac, q.dc) for q in stated}) == 1 else None
        # A keyword that names one part gives a voltage only between three lines, as a drive's does.
        pairs = [
            k
            for k, (kind, on) in rec.takes.items()
            if kind == "volts"
            and (
                len(on) == 2 == len({*on} & parts) or {*on} == parts and has_lines(rec.parts[on[0]])
            )
        ]
        fix = f"write {pairs[0]}= on {py_name(rec.tag)}" if pairs and not stated else ""
        return Untold((rec.tag,), volts, fix)

    found = []
    for load in voltages(model).checked:
        carrier = load.carrier
        pins = () if carrier is None else load.pins or pins_of(*carrier)
        points = [] if carrier is None else points_of(model, carrier[0], pins)
        met = {
            supply(x, y)
            for i, a in enumerate(points)
            for b in points[i + 1 :]
            for x in reached.get(a, ())
            for y in reached.get(b, ())
        }
        named = [x for x in met if x is not None]
        found.append(tuple(sorted(named, key=lambda x: (x.names, x.fix, str(x.voltage)))))
    return found


def _outputs(
    model: Model, stated: dict[tuple[int, int], Pair], lines: dict[tuple[int, int], Lines]
) -> dict[int, set[Feed]]:
    """Return the feeds of each supply output in *stated* and *lines*, by the output's pin.

    An output has one feed for each pair that it is in.
    """
    col = model.collected
    outputs: dict[int, set[Feed]] = {}
    for key, pair in stated.items():
        for name in pair.parts:
            pins = [col.pin(pair.rec, pin) for pin in pair.rec.parts[name].pin_names]
            nodes = [model.joined.get(n, n) for n in pins]
            feed = Feed(pair.rec.tag, nodes[0], pair.voltage, key, name == pair.parts[0])
            for node in nodes:
                outputs.setdefault(node, set()).add(feed)
    for key, output in lines.items():
        for pin in output.rec.parts[output.part].pin_names:
            node = col.pin(output.rec, pin)
            node = model.joined.get(node, node)
            feed = Feed(output.rec.tag, node, output.voltage, key, line=True)
            outputs.setdefault(node, set()).add(feed)
    return outputs


def _rail_feed(rail: Rail, node: int) -> Feed:
    """Return the feed of *rail*, which is *node*."""
    return Feed(
        rail.name,
        node,
        rail.voltage,
        neutral=rail.neutral,
        to_neutral=rail.to_neutral,
        supply=rail.supply_names,
    )


def feeds(
    model: Model, stated: dict[tuple[int, int], Pair], lines: dict[tuple[int, int], Lines]
) -> dict[int, frozenset[Feed]]:
    """Return the rails and the supply outputs in *stated* and *lines* that feed each point, by its index.

    A point that traces to no stated voltage and no neutral is left out.
    """
    col = model.collected
    outputs = _outputs(model, stated, lines)
    fed: dict[int, frozenset[Feed]] = {}
    for point in model.points:
        found = set()
        for node in point.sources:
            rail = col.nodes[node].rail
            if rail is not None and (rail.voltage is not None or rail.neutral):
                found.add(_rail_feed(rail, node))
            else:
                found |= outputs.get(model.joined.get(node, node), set())
        if found:
            fed[point.index] = frozenset(found)
    return spread(model, fed)


def pole_links(model: Model, opened: Set[frozenset[int]] = frozenset()) -> dict[int, set[int]]:
    """Return the points that each point feeds through one pole of a Through part.

    Every pole carries, except the poles in *opened*, each written as its two
    pins. A point with a source of its own takes nothing through a pole.
    """
    circuit = Circuit.of(model, opened)
    links: dict[int, set[int]] = {}
    for a, b, *_ in circuit.edges:
        for at, to in ((a, b), (b, a)):
            if to not in circuit.sources:
                links.setdefault(at, set()).add(to)
    return links


def spread(
    model: Model, fed: dict[int, frozenset[T]], opened: Set[frozenset[int]] = frozenset()
) -> dict[int, frozenset[T]]:
    """Return *fed* with each point that its points reach through the poles of Through parts.

    `pole_links()` says which poles carry, with those in *opened* open.
    """
    links = pole_links(model, opened)
    reached: dict[int, set[T]] = {}
    for start, found in fed.items():
        seen = {start}
        queue = [start]
        for at in queue:
            for nxt in links.get(at, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
                    reached.setdefault(nxt, set()).update(found)
    return fed | {index: frozenset(found) for index, found in reached.items()}


def point_voltage(found: frozenset[Feed]) -> Voltage | None:
    """Return the voltage that every feed in *found* states, or None when they differ.

    A neutral states no voltage, so a point on the neutral has none.
    """
    stated = {feed.voltage for feed in found}
    return next(iter(stated)) if len(stated) == 1 else None


def to_neutral(line: Feed) -> Voltage | None:
    """Return the voltage from *line* to the neutral.

    A long form states it: "480y/277vac" gives 277 VAC. A short form gives
    the voltage as written, so "120vac" gives 120 VAC.
    """
    return line.to_neutral or line.voltage


def tells(line: Feed) -> bool:
    """Return whether the build can tell the voltage from rail *line* to the other rails of its supply.

    It can for an AC line, and for a line of a DC supply that has two rails.
    It can't for a neutral or an earth rail, which state no voltage.
    """
    if line.voltage is None or line.voltage.ac == line.voltage.dc:
        return False
    return line.voltage.ac or len(line.supply) == 2


def between(a: Feed, b: Feed) -> Voltage | None:
    """Return the voltage between *a* and *b*, or None when the build can't tell it.

    - The two outputs of one supply have the supply's voltage between them,
      and so do any two lines of one output with three.
    - Two AC lines of one `Rail.supply()` have its voltage between them.
    - The two rails of a DC `Rail.supply()` have its voltage between them,
      whichever is positive. Three or more DC rails give none.
    - An AC line and the neutral of its own supply have the line's voltage
      to neutral between them.
    """
    if a.pair is not None and a.pair == b.pair and a.node != b.node:
        return a.voltage
    if a.pair is not None or b.pair is not None or a.node == b.node:
        return None
    if not a.supply or a.supply != b.supply:
        return None
    line, other = (b, a) if a.neutral else (a, b)
    if not tells(line):
        return None
    return to_neutral(line) if other.neutral else line.voltage


def pins_of(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the pins that the voltage across part *name* of *rec* is measured on.

    When the part has no Return pin, such as a sensor's output, the build
    also uses the device's Return pins that `lone_returns` lists.
    """
    part = rec.parts[name]
    pins = list(part.pin_names)
    if not any(p.function == "Return" for p in part.pins):
        pins += lone_returns(rec.parts, rec.pins)
    return tuple(pins)


def commons_of(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the pins that the type states as the common of input *name* of *rec*.

    An input of two pins measures against its second pin, and an input in a
    `Group` against the common of the group. For any other input the type
    states no common, and the result is empty.
    """
    stated = tuple(pin.name for pin in rec.parts[name].pins[1:])
    return stated or tuple(x for g in rec.groups.values() if name in g.parts for x in g.common)


def points_of(model: Model, rec: DeviceRec, pins: tuple[str, ...]) -> list[int]:
    """Return the points that *pins* of *rec* are on."""
    nodes = [model.collected.pin(rec, pin) for pin in pins]
    return sorted({model.point_of[n] for n in nodes if n in model.point_of})


def across(
    model: Model, fed: dict[int, frozenset[Feed]], rec: DeviceRec, pins: tuple[str, ...]
) -> tuple[Across, ...]:
    """Return each voltage between the points of *pins* of *rec*, from the lowest to the highest.

    The result is empty when the build can't tell a voltage. The part is
    three-phase when three or more of its points are fed by an AC line.
    Counting points, not line names, keeps a coil across two reversing motor
    leads single-phase, although one lead carries L1 or L3.
    """
    points = points_of(model, rec, pins)
    lined = [
        p
        for p in points
        if any(f.line or (f.pair is None and not f.neutral) for f in fed.get(p, ()))
    ]
    found: dict[Voltage, list[tuple[Feed, Feed, tuple[int, int]]]] = {}
    for i, a in enumerate(points):
        for b in points[i + 1 :]:
            for fa in fed.get(a, ()):
                for fb in fed.get(b, ()):
                    volts = between(fa, fb)
                    if volts is not None:
                        found.setdefault(volts, []).append((fa, fb, (a, b)))
    each = []
    for volts in sorted(found, key=lambda v: (v.low, v.high, v.ac, v.dc)):
        met = found[volts]
        # A short-form line to a neutral: the written voltage stands in for it.
        short = {
            x.name
            for fa, fb, _ in met
            for x, y in ((fa, fb), (fb, fa))
            if y.neutral and x.to_neutral is None
        }
        # between() gives a voltage only within one pair or one Rail.supply(), so fa names it.
        each.append(
            Across(
                volts,
                tuple(sorted({feed.name for fa, fb, _ in met for feed in (fa, fb)})),
                volts.ac and len(lined) >= 3,
                min(short) if short else None,
                frozenset(fa.pair for fa, _, _ in met if fa.pair is not None),
                frozenset(fa.supply for fa, _, _ in met if fa.pair is None),
                frozenset((fa.pair or fa.supply, at, (fa.name, fb.name)) for fa, fb, at in met),
                volts.low != volts.high and all(fa.line for fa, _, _ in met),
            )
        )
    return tuple(each)


def rated_for(own: Voltage, system: Voltage) -> bool:
    """Say whether makers rate a load for *own*, or for a range up to it, on an AC *system*.

    The data files list the pairs, such as 230 V on a 240 V system
    (`nameplate_volts()`). A nameplate can print a range, as in "208-230V".
    Only the top of a range can be the voltage of a pair.
    """
    if not (own.ac and system.ac) or system.low != system.high:
        return False
    return (system.low, own.high) in (nameplate_volts() or ())


def current(draw: Quantity, volts: Across | None, resistive: bool = False) -> float | Unusable:
    """Return the amps that *draw* takes across *volts*, or why the build can't tell them.

    Watts need one DC voltage, and VA one AC voltage. The watts of a
    *resistive* load are its VA too. On a three-phase part, VA give
    I = VA ÷ (V × √3). Amps, such as `ma=` or `fla=`, are a current
    already, so they need no voltage. *volts* is None when the build can't
    tell the voltage.
    """
    v = None if volts is None else volts.voltage
    return normalize(draw, "A", v, volts is not None and volts.three_phase, resistive)


def normalize(
    stated: Quantity,
    unit: Literal["A", "VA"],
    volts: Voltage | None,
    three_phase: bool = False,
    resistive: bool = False,
) -> float | Unusable:
    """Return *stated*, a draw or a rating, in *unit* at *volts*, or an Unusable with the reason.

    This is the one place where a draw or a rating changes unit. Amps stay
    amps, and VA stay their sealed VA. Otherwise:

    - watts give amps on DC: I = W ÷ V;
    - VA give amps on AC: I = VA ÷ V, or VA ÷ (V × √3) when *three_phase*;
    - amps give VA: VA = A × V;
    - watts give VA on DC, where a watt is a volt-amp.

    Watts on AC give no current and no VA, because the power factor is not
    known. The power factor of a *resistive* load is 1, so its watts are its
    VA. VA on DC give neither. Each conversion needs one voltage, so a range
    gives a reason too. *volts* is None when the build can't tell the
    voltage. A reason names *unit*: "current" for amps, and "VA" for VA.
    An `Ambiguous` value, two keywords for one draw or rating, gives its
    own reason at any voltage.
    """
    what = "current" if unit == "A" else "VA"
    if isinstance(stated, Ambiguous):
        return Unusable(stated.reason)
    if resistive and isinstance(stated, Watts) and volts is not None and not volts.dc:
        stated = VA(sealed=stated.watts)
    if unit == "VA" and isinstance(stated, VA):
        return float(stated.sealed)
    if isinstance(stated, Amps) and stated.amps is not None:
        if unit == "A":
            return float(stated.amps)
    elif not isinstance(stated, Watts | VA):
        return Unusable(f"{type(stated).__name__} gives no {what}")
    if volts is None:
        return Unusable("the build can't tell the voltage")
    if isinstance(stated, Watts) and not volts.dc:
        return Unusable(f"watts on AC give no {what}, so state VA or amps")
    if isinstance(stated, VA) and not volts.ac:
        return Unusable(f"VA on DC give no {what}, so state watts or amps")
    if volts.low != volts.high:
        return Unusable(f"the voltage is a range, {volts}, so the build can't convert it")
    v = volts.low
    if isinstance(stated, Watts):
        return stated.watts / v if unit == "A" else float(stated.watts)
    if isinstance(stated, VA):
        return stated.sealed / (v * (math.sqrt(3) if three_phase else 1))
    return (stated.amps or 0.0) * v


def keywords_for(
    rec: DeviceRec,
    kind: Kind,
    parts: tuple[str, ...],
    unit: Literal["A", "VA"],
    volts: Voltage | None,
) -> list[tuple[str, float]]:
    """Return each keyword that states a *kind* of *parts* of *rec*, with 1 of it in *unit* at *volts*.

    A keyword that `normalize()` can't give in *unit*, such as `watts=` on
    AC, is left out. So is one that rates other outputs with a pair.
    """
    found = []
    for keyword, (each, on) in rec.takes.items():
        same = set(on) == set(parts) or (len(parts) == 1 and parts[0] in on)
        if each != kind or not same or keyword not in NUMBERS:
            continue
        one = parse(keyword, 1.0, kind)
        resistive = kind == "draw" and rec.resistive
        scale = None
        if not isinstance(one, Wrong):
            scale = normalize(one, unit, volts, resistive=resistive)
        if isinstance(scale, float):
            found.append((keyword, scale))
    return found


def loads(model: Model, fed: dict[int, frozenset[Feed]]) -> list[LoadVolts]:
    """Return each Load part, each other part with a voltage or draw, and each `Bus`.

    A resistor is a load too when different sources feed its two ends.
    The voltage of a Source is what it supplies, so it makes the part no load.
    An Input with a voltage is no load either, unless something states its
    draw. `inputs()` returns it.
    They come in declaration order. A device's Bus draws come after its
    parts. A part's draw is the first one that the drawing, the device type
    or the part class states for it. The voltages across a Bus draw are the
    voltages across its host's part.

    The current of a draw in watts or VA counts at the voltage across the
    part. A part that states one voltage of a pair (`rated_for()`) counts at
    that voltage, because its nameplate gives the draw there. So a 1150 W
    heater for 230 V counts 5.0 A on 240 V, and not 4.79 A. A part that
    states a range or no voltage counts at the voltage across it.
    """

    def stated(rec: DeviceRec, name: str) -> tuple[list[Value], Quantity | None]:
        own = [v for v in rec.values if v.parts == (name,) and v.kind in ("volts", "draw")]
        return own, next((v.quantity for v in own if v.kind == "draw"), None)

    found, dropped = [], resistors(model).dropped
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            own, draw = stated(rec, name)
            if isinstance(part, Resistance):
                poles = [points_of(model, rec, (a.name, b.name)) for a, b in part.poles]
                if all(len({*map(fed.get, ends)}) < 2 for ends in poles):
                    continue
            elif (
                not isinstance(part, Load)
                and draw is None
                and (not own or isinstance(part, Source | Input))
            ):
                continue
            pins = pins_of(rec, name)
            each = across(model, fed, rec, pins)
            on = lone(each)
            volts = next((v.quantity for v in own if isinstance(v.quantity, Voltage)), None)
            # Behind a resistor, the load gets the voltage that it is made for.
            if (
                on
                and volts
                and volts.low == volts.high
                and (dropped & {*points_of(model, rec, pins)} or rated_for(volts, on.voltage))
            ):
                on = replace(on, voltage=replace(on.voltage, low=volts.low, high=volts.high))
            amps = None if draw is None else current(draw, on, rec.resistive)
            found.append(LoadVolts(rec, name, pins, each, draw, amps, counted_at=on))
        for name, bus in rec.bus.items():
            _, draw = stated(rec, name)
            carrier = hosted(bus)
            each = () if carrier is None else across(model, fed, carrier[0], pins_of(*carrier))
            on = lone(each)
            amps = None if draw is None else current(draw, on)
            found.append(LoadVolts(rec, name, (), each, draw, amps, bus, counted_at=on))
    return found


def inputs(model: Model, fed: dict[int, frozenset[Feed]]) -> list[LoadVolts]:
    """Return each Input part with each voltage that it can get between its first pin and a common.

    When the type states no common (`commons_of()`), the other pins of
    `pins_of()` stand in for it. No voltage between two commons counts,
    because the input doesn't get it.
    """
    found = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not isinstance(part, Input):
                continue
            pin, *others = pins_of(rec, name)
            commons = commons_of(rec, name) or tuple(others)
            # Two commons can give the same voltage from the same supply. It is kept once.
            each: dict[Across, Across] = {}
            for common in commons:
                for x in across(model, fed, rec, (pin, common)):
                    same = replace(x, spots=frozenset())
                    each[same] = replace(x, spots=x.spots | each.get(same, x).spots)
            found.append(LoadVolts(rec, name, (pin, *commons), tuple(each.values()), None, None))
    return found
