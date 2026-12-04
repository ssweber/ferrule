"""Work out the voltage at each point, the voltage across each load, and the current it draws.

A point gets its voltage from the rails and supply outputs that feed it:

- The `volts=` of a `Rail.supply()` is the voltage between any two of its
  lines (decisions #117, #119).
- The rail that `neutral=` names is the neutral of that supply's lines.
- Rails of two supplies have no voltage between them, even when the
  supplies state the same voltage.
- The two outputs of a supply, such as PWS1's + and -, have the voltage that
  the supply's options state between them.
- A point that has no rail or supply output of its own gets them from each
  point that it reaches through the poles of Through parts. A contact
  carries the voltage of its source whether it is open or closed, so
  nothing here guesses a contact's state.

A rail or a supply output with no stated voltage feeds nothing. Neither
does the output of a device that is not a supply with a stated voltage,
such as an ignition control's valve output. Nothing here reports a
finding. The `volts-mismatch` check (checks/volts.py) reads the loads.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ferrule.data import ratings
from ferrule.parts import Load
from ferrule.project import DeviceRec
from ferrule.quantities import VA, Amps, Quantity, Voltage, Watts
from ferrule.resolve import Model
from ferrule.view import Circuit


@dataclass(frozen=True)
class Feed:
    """A rail, a neutral or a supply output that a point traces back to.

    `name` is the rail's name or the supply's tag. `node` is the rail, or
    the first pin of the supply output. `voltage` is a line's voltage to
    another line, or the voltage between a supply's two outputs. It is None
    only on a neutral. `to_neutral` is the line's voltage to the neutral when
    the rail states one. The two outputs of one supply have the same `pair`,
    and `high` is True on the + output. A rail has no pair. `supply` names
    the rails that one `Rail.supply()` declares, and is empty on a supply
    output.
    """

    name: str
    node: int
    voltage: Voltage | None
    pair: tuple[int, int] | None = None
    high: bool = True
    neutral: bool = False
    to_neutral: Voltage | None = None
    supply: tuple[str, ...] = ()


@dataclass(frozen=True)
class Across:
    """The voltage across a part, and the rails or supplies that it comes from, by name.

    `three_phase` is True when three or more of the part's points are fed by a line.
    `short_line` names the line when the voltage runs from a short-form line,
    such as "480vac", to a neutral. The build then takes the written voltage
    as the voltage to neutral (decisions #117).
    """

    voltage: Voltage
    sources: tuple[str, ...]
    three_phase: bool = False
    short_line: str | None = None


@dataclass(frozen=True)
class LoadVolts:
    """A part of a device, the voltage across it, and the current it draws in amps.

    `pins` are the pins that the voltage is measured on. `across` is None
    when the build can't tell the voltage. `draw` is the part's first stated
    draw, or else the draw that its part number's data row gives. `amps` is
    None when the part has no draw. It is None too when
    the draw is in watts or VA and the build can't tell the voltage.
    """

    rec: DeviceRec
    part: str
    pins: tuple[str, ...]
    across: Across | None
    draw: Quantity | None
    amps: float | None


@dataclass(frozen=True)
class Voltages:
    """The feeds of each point, by the point's index, and the loads in declaration order."""

    feeds: dict[int, frozenset[Feed]]
    loads: list[LoadVolts]


def voltages(model: Model) -> Voltages:
    """Return the voltages of *model*. The first call works them out and keeps them on the model."""
    if model.voltages is None:
        fed = feeds(model)
        model.voltages = Voltages(fed, loads(model, fed))
    return model.voltages


def feeds(model: Model) -> dict[int, frozenset[Feed]]:
    """Return the rails and supply outputs that feed each point, by the point's index.

    A point that traces to no stated voltage and no neutral is left out.
    """
    col = model.collected
    outputs: dict[int, Feed] = {}
    for index, rec in enumerate(model.project.devices):
        for number, value in enumerate(rec.values):
            if value.kind != "volts" or len(value.parts) != 2:
                continue
            if not isinstance(value.quantity, Voltage):
                continue
            for name in value.parts:
                nodes = [col.pin(rec, pin) for pin in rec.parts[name].pin_names]
                feed = Feed(
                    rec.tag, nodes[0], value.quantity, (index, number), name == value.parts[0]
                )
                outputs |= {model.joined.get(n, n): feed for n in nodes}
    fed: dict[int, frozenset[Feed]] = {}
    for point in model.points:
        found = set()
        for node in point.sources:
            rail = col.nodes[node].rail
            if rail is not None and (rail.voltage is not None or rail.neutral):
                found.add(
                    Feed(
                        rail.name,
                        node,
                        rail.voltage,
                        neutral=rail.neutral,
                        to_neutral=rail.to_neutral,
                        supply=rail.supply_names,
                    )
                )
            elif model.joined.get(node, node) in outputs:
                found.add(outputs[model.joined.get(node, node)])
        if found:
            fed[point.index] = frozenset(found)
    # A point with a source of its own takes nothing through a pole.
    links: dict[int, set[int]] = {}
    for a, b, _ in Circuit.of(model).edges:
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    sourced = {p.index for p in model.points if p.sources}
    reached: dict[int, set[Feed]] = {}
    for start, found in fed.items():
        seen = {start}
        queue = [start]
        for at in queue:
            for nxt in links.get(at, ()):
                if nxt not in seen and nxt not in sourced:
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
    the voltage as written, so "120vac" gives 120 VAC (decisions #117).
    """
    return line.to_neutral or line.voltage


def between(a: Feed, b: Feed) -> Voltage | None:
    """Return the voltage between *a* and *b*, or None when the build can't tell it.

    - The two outputs of one supply have the supply's voltage between them.
    - Two AC lines of one `Rail.supply()` have its voltage between them.
    - An AC line and the neutral of its own supply have the line's voltage
      to neutral between them.
    """
    if a.pair is not None and a.pair == b.pair and a.high != b.high:
        return a.voltage
    if a.pair is not None or b.pair is not None or a.node == b.node:
        return None
    if not a.supply or a.supply != b.supply:
        return None
    line, other = (b, a) if a.neutral else (a, b)
    if line.voltage is None or not line.voltage.ac or line.voltage.dc:
        return None
    return to_neutral(line) if other.neutral else line.voltage


def pins_of(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the pins that the voltage across part *name* of *rec* is measured on.

    When the part has no Return pin, such as a prox's path, the build also
    uses the device's Return pins that no other part has.
    """
    part = rec.parts[name]
    pins = list(part.pin_names)
    if not any(p.function == "Return" for p in part.pins):
        held = {pin for p in rec.parts.values() for pin in p.pin_names}
        pins += [p.name for p in rec.pins.values() if p.function == "Return" and p.name not in held]
    return tuple(pins)


def across(
    model: Model, fed: dict[int, frozenset[Feed]], rec: DeviceRec, pins: tuple[str, ...]
) -> Across | None:
    """Return the voltage between the points of *pins* of *rec*, or None when the build can't tell it.

    Every pair of points that gives a voltage must give the same one. The
    part is three-phase when three or more of its points are fed by a line.
    Counting points, not line names, keeps a coil across two reversing motor
    leads single-phase, although one lead carries L1 or L3.
    """
    nodes = [model.collected.pin(rec, pin) for pin in pins]
    points = sorted({model.point_of[n] for n in nodes if n in model.point_of})
    found: dict[Voltage, set[str]] = {}
    short: set[str] = set()
    for i, a in enumerate(points):
        for b in points[i + 1 :]:
            for fa in fed.get(a, ()):
                for fb in fed.get(b, ()):
                    volts = between(fa, fb)
                    if volts is None:
                        continue
                    found.setdefault(volts, set()).update((fa.name, fb.name))
                    # A short-form line to a neutral: the written voltage stands in for it.
                    for x, y in ((fa, fb), (fb, fa)):
                        if y.neutral and x.to_neutral is None:
                            short.add(x.name)
    if len(found) != 1:
        return None
    ((volts, names),) = found.items()
    lined = [p for p in points if any(f.pair is None and not f.neutral for f in fed.get(p, ()))]
    return Across(volts, tuple(sorted(names)), len(lined) >= 3, min(short) if short else None)


def current(draw: Quantity, volts: Across | None) -> float | None:
    """Return the amps that *draw* takes across *volts*, or None when the build can't tell them.

    Watts need one DC voltage, and VA one AC voltage. On a three-phase part,
    VA give I = VA ÷ (V × √3). Amps, such as `ma=` or `fla=`, are a current
    already, so they need no voltage. *volts* is None when the build can't
    tell the voltage.
    """
    if isinstance(draw, Amps):
        return draw.amps
    if volts is None:
        return None
    v = volts.voltage
    if v.low != v.high:
        return None
    if isinstance(draw, Watts) and v.dc:
        return draw.watts / v.low
    if isinstance(draw, VA) and v.ac:
        return draw.sealed / (v.low * (math.sqrt(3) if volts.three_phase else 1))
    return None


def data_draw(rec: DeviceRec, name: str) -> Quantity | None:
    """Return the draw of part *name* of *rec* that a data row gives, or None.

    The row is `<family>_draw` of the device's part number, such as
    `coil_draw` for `coil[2]` of an RS4N-DE. A row in W or mW gives `Watts`,
    and a row in A or mA gives `Amps`.
    """
    if rec.part is None:
        return None
    family = name.split("[", 1)[0]
    row = next((r for r in ratings(rec.part) if r.name == f"{family}_draw"), None)
    if row is not None and row.base_unit == "W":
        return Watts(row.base)
    if row is not None and row.base_unit == "A":
        return Amps(row.base)
    return None


def loads(model: Model, fed: dict[int, frozenset[Feed]]) -> list[LoadVolts]:
    """Return each Load part, and each other part with a voltage or draw, in declaration order.

    A draw that the drawing or the device type states comes first. Otherwise
    the part has the draw of its part number's data row (`data_draw`).
    """
    found = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            own = [v for v in rec.values if v.parts == (name,) and v.kind in ("volts", "draw")]
            draw = next((v.quantity for v in own if v.kind == "draw"), None)
            if draw is None:
                draw = data_draw(rec, name)
            if not isinstance(part, Load) and not own and draw is None:
                continue
            pins = pins_of(rec, name)
            volts = across(model, fed, rec, pins)
            amps = None if draw is None else current(draw, volts)
            found.append(LoadVolts(rec, name, pins, volts, draw, amps))
    return found
