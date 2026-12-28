"""The check for an analog input wired to an output that puts out another signal."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from functools import partial
from typing import assert_never

from ferrule.feeders import Side
from ferrule.findings import Finding, Where, finding, site
from ferrule.parts import Capacitance, Input, Load, Part, Resistance, Source, Through
from ferrule.project import DeviceRec, part_name, py_name
from ferrule.quantities import Signal, UnreadSignal, Unusable, Value
from ferrule.resolve import Model
from ferrule.view import Circuit, through_poles
from ferrule.volts import voltages


def signal_mismatch(model: Model) -> list[Finding]:
    """Report each analog input that a row connects to an output of another signal.

    An `Input` part that states a signal, such as `Input("CH1",
    signal="0..20ma")`, reads that signal on its first pin. A `Source` puts
    its signal out of its first pin, and a `Through` part out of the second
    pin of each pole, such as the - of a loop-powered transmitter. The
    check finds the outputs on the point of the input's pin, and those
    behind parts in series with it (`_in_series`). It reads the build's
    connections, never the drawing's geometry.

    - Fuses and breakers change no signal.
    - A resistor, or any other part that stays closed, doesn't change a
      current. So the check looks past it only from an output in mA to an
      input in mA. A resistor can turn a current into a voltage.
    - An output in mA is right at an input in VDC when a resistor joins the
      input to its common (`_shunted`). The build reads no ohms, so it
      doesn't compare the ranges.
    - An output behind a contact is not checked.

    An output that the check finds gets one of these findings:

    - An output in another unit, such as 0..10 VDC into 0..20 mA, is an
      error.
    - An output in the same unit whose range runs outside the input's, such
      as 0..24 mA into 0..20 mA, is a warning. 4..20 mA into 0..20 mA fits.
    - An input or an output that states no signal is not checked. Nor is a
      signal that does not read, which `rating-value` reports.

    The finding points at the output's `signal=` when the declaration
    states it, and else at the output's declaration. A second frame points
    at the input's declaration.
    """
    outputs = _outputs(model)
    past_fuses, past_all = _in_series(model)
    col = model.collected
    found = []

    def on(points: Iterable[int]) -> dict[tuple[int, str], tuple[DeviceRec, str]]:
        """Return the outputs on *points*. A part with two poles there is one output."""
        return {
            (id(rec), name): (rec, name)
            for at in points
            for node in model.points[at].nodes
            for rec, name in outputs.get(node, ())
        }

    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not isinstance(part, Input):
                continue
            match signal_of(rec, name):
                case Signal() as reads:
                    pass
                case Unusable() | None:
                    continue
                case other:
                    assert_never(other)
            point = model.point_of.get(col.pin(rec, part.pins[0].name))
            if point is None:
                continue
            wired = past_fuses(point)
            near = on(wired)
            far = on(past_all(point)) if reads.unit == "mA" else {}
            for key, (out_rec, out_name) in (near | far).items():
                match signal_of(out_rec, out_name):
                    case Signal() as puts:
                        pass
                    case Unusable() | None:
                        continue
                    case other:
                        assert_never(other)
                if puts.unit == "mA" != reads.unit and _shunted(model, rec, name, wired):
                    continue
                if not reads.holds(puts) and (key in near or puts.unit == "mA"):
                    found.append(_mismatch(rec, name, reads, out_rec, out_name, puts))
    return found


def _shunted(model: Model, rec: DeviceRec, name: str, points: Collection[int]) -> bool:
    """Say whether a resistor joins one of *points* to the common of input *name* of *rec*.

    A point on the line that feeds the signal, such as the + of a loop, is no common.
    """
    fed = voltages(model).feeds
    line = {feed for point in points for feed in fed.get(point, ())}
    pins = (model.collected.pin(rec, pin) for pin in _commons(rec, name))
    commons = {at for pin in pins if (at := model.point_of.get(pin)) is not None}
    commons = {at for at in commons if line.isdisjoint(fed.get(at, ()))}
    for _, (a, b, (index, part, _), _) in through_poles(model):
        shunt = model.project.devices[index].parts[part]
        if isinstance(shunt, Resistance) and not isinstance(shunt, Capacitance):
            if a in points and b in commons or b in points and a in commons:
                return True
    return False


def _commons(rec: DeviceRec, name: str) -> list[str]:
    """Return the pins of *rec* that can be the common of input *name*.

    An input of two pins measures against its second pin, and an input in a
    `Group` against the common of the group. For any other input the type
    states no common. Each pin of the device then counts, except an earth pin,
    another input that reads a signal, and a pin that is on the + side: that
    of a load without the Return function, of a source that is no minus, or
    of a `Through` part.
    """
    stated = [pin.name for pin in rec.parts[name].pins[1:]]
    stated = stated or [x for g in rec.groups.values() if name in g.parts for x in g.common]
    if stated:
        return stated
    others = {pin for pin, each in rec.pins.items() if each.function == "Earth"}
    for other, part in rec.parts.items():
        signal = isinstance(part, Input) and signal_of(rec, other) is not None
        source = isinstance(part, Source) and not part.minus
        if signal or source or isinstance(part, Load | Through):
            others |= {pin.name for pin in part.pins if pin.function != "Return"}
    return [pin for pin in rec.pins if pin not in others]


_Walk = Callable[[int], list[int]]


def _in_series(model: Model) -> tuple[_Walk, _Walk]:
    """Return two functions that list a point and the points behind parts in series with it.

    The first one looks past fuses and breakers (`feeders.Side.carries`), and
    the second one past each resistor, and each part that is `Side.closed`.
    The walk ends at a point with a source, because the signal of a loop goes
    no further than its supply.
    """
    circuit = Circuit.of(model)
    fuses: dict[int, list[int]] = {}
    closed: dict[int, list[int]] = {}
    for a, b, (index, name, nc), _ in circuit.edges:
        side = Side(model.project.devices[index], name, nc)
        passes = side.closed or side.part.resists
        for links in ([fuses] if side.carries else []) + ([closed] if passes else []):
            links.setdefault(a, []).append(b)
            links.setdefault(b, []).append(a)

    def walk(links: dict[int, list[int]], point: int) -> list[int]:
        found = [point]
        for at in found:
            if at not in circuit.sources:
                found += [each for each in dict.fromkeys(links.get(at, ())) if each not in found]
        return found

    return partial(walk, fuses), partial(walk, closed)


def signal_of(rec: DeviceRec, part: str) -> Signal | Unusable | None:
    """Return the signal that *rec* states for *part*, an Unusable when it doesn't read, or None.

    A value that the declaration writes, such as `signal=` on a
    transmitter, comes before one that the type writes on the part.
    """
    stated = [v for v in rec.values if v.kind == "signal" and part in v.parts]
    if not stated:
        return None
    value = min(stated, key=lambda v: v.keyword is None)
    match value.quantity:
        case Signal() as read:
            return read
        case UnreadSignal(reason=reason):
            return Unusable(reason)
        case _:
            return Unusable(f"{type(value.quantity).__name__} is not a signal")


def _outputs(model: Model) -> dict[int, list[tuple[DeviceRec, str]]]:
    """Return each part that states a signal, by the node of each pin that it puts it out of."""
    col = model.collected
    found: dict[int, list[tuple[DeviceRec, str]]] = {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not any(v.kind == "signal" and name in v.parts for v in rec.values):
                continue
            for pin in _out_pins(part):
                found.setdefault(col.pin(rec, pin), []).append((rec, name))
    return found


def _out_pins(part: Part) -> tuple[str, ...]:
    """Return the pins that *part* puts its signal out of: none for a part that is no output."""
    if isinstance(part, Source):
        return (part.pins[0].name,)
    if isinstance(part, Through):
        return tuple(dict.fromkeys(b.name for _, b in part.poles))
    return ()


def _mismatch(
    rec: DeviceRec, name: str, reads: Signal, out: DeviceRec, out_name: str, puts: Signal
) -> Finding:
    """Return the finding for input *name* of *rec*, which reads *reads*, on an output that puts out *puts*."""
    channel, tag = part_name(rec.tag, name), py_name(out.tag)
    value = _written(out, out_name)
    where, token = (out.where, "") if value is None else (Where(value.file, value.line), "signal=")
    other = site(rec.where, f"{channel} reads {reads}")
    if puts.unit != reads.unit:
        label = f"{channel} reads {reads}, and {tag} is set to {puts}"
        hint = (
            f"set {tag} to a range in {reads.unit} within {reads}, or wire {tag} to an input "
            f"that reads {puts.unit}"
        )
        return finding("signal-mismatch", site(where, label, token), other, hint=hint)
    label = f"{tag} is set to {puts}, which runs outside the {reads} that {channel} reads"
    hint = f"set {tag} to a range within {reads}, or wire {tag} to an input that reads {puts}"
    return finding("signal-mismatch", site(where, label, token), other, hint=hint, level="warning")


def _written(rec: DeviceRec, part: str) -> Value | None:
    """Return the `signal=` value that the declaration of *rec* writes for *part*, or None."""
    return next(
        (v for v in rec.values if v.kind == "signal" and part in v.parts and v.keyword), None
    )
