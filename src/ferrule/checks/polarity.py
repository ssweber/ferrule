"""The checks for a part that the rows wire with + and - the other way round."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import NamedTuple

from ferrule.checks._common import joined
from ferrule.circuit import Circuit
from ferrule.declare import Rail
from ferrule.findings import Finding, finding, site
from ferrule.hints import Hint, Words
from ferrule.model import Model
from ferrule.parts import Input, Load, Part, Reference, Source
from ferrule.project import DeviceRec, name_order, part_name
from ferrule.quantities import Voltage
from ferrule.volts import Feed, LoadVolts, Pair, voltages


@dataclass(frozen=True)
class _Wrong:
    """What a reversed part is wired to, as a message names it.

    `low` is the side on the part's + pin, such as "the - output of PWS1",
    and `high` the side on its - pin, such as "its + output". `fix_plus` and
    `fix_minus` say where the hint sends the + pin and the - pin.
    """

    low: str
    high: str
    fix_plus: Words
    fix_minus: Words


class _Polar(NamedTuple):
    """The + pin and the - pin of a polarized part of *rec*. `load` is None for a Reference."""

    rec: DeviceRec
    plus: str
    minus: str
    load: LoadVolts | None = None

    @property
    def text(self) -> str:
        """The name of the load. No row names a Reference, so it has the tag of its device."""
        return self.rec.tag if self.load is None else self.load.text


def _polar(model: Model) -> Iterator[_Polar]:
    """Yield each polarized Load with one + pin and one Return pin, and each Reference with a + pin."""
    for load in voltages(model).loads:
        part = load.rec.parts.get(load.part)
        if isinstance(part, Load) and part.polarized:
            if len(part.ins) == len(part.returns) == 1:
                yield _Polar(load.rec, part.ins[0], part.returns[0], load)
    for rec in model.project.devices:
        for part in rec.parts.values():
            if isinstance(part, Reference) and part.polar is not None:
                yield _Polar(rec, *part.polar)


def polarity(model: Model) -> list[Finding]:
    """Report each polarized part whose + pin is on the - side of a DC voltage.

    A polarized `Load` takes + on its pins without a function and - on its
    Return pins (`Load(polarized=True)`). A `Reference` says with `plus=`
    which of its pins takes +, as on a sourcing output card. Two things give
    a point a side:

    - The outputs of a supply that states a DC voltage between them, such
      as `PWS1.pos()` and `PWS1.neg()`. The check reports a part when the -
      output feeds its + pin, and the + output of the same supply feeds its
      Return pin.
    - The rails of one `Rail.supply()` that states a DC voltage. Its
      neutral is at 0 V and its lines at the stated voltage, so the lines
      are + (Sam, 2026-12-17). So with `P, N = Rail.supply("P",
      neutral="N", volts="24vdc")`, a part with its + pin on N and its
      Return pin on P is reported.

    An AC voltage, a rail that states no voltage, and two rails at one
    voltage give no side, and a part across them is not checked. Nor do
    the rails of two supplies. Two supplies have no common 0 V unless the
    drawing joins them, and a joint drawn in the file merges their points,
    which the supply-output check then sees. Nor is a part with
    more than one + pin or Return pin. The check never reads a
    side from a `power()` and its `ret=`, because a sinking output puts the
    load on the + side.

    The parts that share both points get one finding, with a caret at the
    declaration of each. So a relay's coil and the diode module in its
    socket, wired the wrong way round, give one finding. The finding also
    names each other load across the same two points, such as the coil
    beside the diode of an RS4N-DE: "K.suppressor[2], across K.coil[2],
    takes + on K:6 ...".
    """
    volts = voltages(model)
    col = model.collected
    levels = _rail_levels(model.project.rails)
    found_by: dict[tuple[int, int, object], list[_Polar]] = {}
    wrong_by: dict[object, _Wrong] = {}
    for each in _polar(model):
        plus = model.point_of.get(col.pin(each.rec, each.plus))
        minus = model.point_of.get(col.pin(each.rec, each.minus))
        if plus is None or minus is None:
            continue
        on_plus, on_minus = volts.feeds.get(plus, ()), volts.feeds.get(minus, ())
        for key, wrong in _reversed(on_plus, on_minus, volts.pairs, levels):
            found_by.setdefault((plus, minus, key), []).append(each)
            wrong_by[key] = wrong
    found = []
    for (plus_at, minus_at, key), reversed_parts in found_by.items():
        # Sorted by name, so that the order of the declarations changes no message.
        parts = sorted(reversed_parts, key=lambda x: (x.text, name_order(x.plus)))
        wrong = wrong_by[key]
        plus = joined(list(dict.fromkeys(x.rec.pin_text(x.plus) for x in parts)))
        minus = joined(list(dict.fromkeys(x.rec.pin_text(x.minus) for x in parts)))
        texts = list(dict.fromkeys(x.text for x in parts))
        verb = "takes" if len(texts) == 1 else "take"
        # Any other load across the same two points, such as the coil that a row names, tells
        # the reader which row the finding is about. A card can have every load of its supply there.
        beside = sorted(
            {
                load.text
                for load in volts.loads
                if all(x.load for x in parts)
                and load.text not in texts
                and _points(model, load) == {plus_at, minus_at}
            }
        )
        across = f", across {joined(beside)}," if beside else ""
        label = (
            f"{joined(texts)}{across} {verb} + on {plus} and - on {minus}, but the rows wire "
            f"{plus} to {wrong.low} and {minus} to {wrong.high}"
        )
        recs = list({id(rec): rec for rec in map(_declared, (x.rec for x in parts))}.values())
        frames = [site(rec.where, label if i == 0 else "", rec.type) for i, rec in enumerate(recs)]
        hint = Hint(f"wire {plus} to ", wrong.fix_plus, f", and {minus} to ", wrong.fix_minus)
        found.append(finding("polarity", *frames, hint=hint))
    return found


def source_reversed(model: Model) -> list[Finding]:
    """Warn about each part whose + pin is on the - pin of a source, and whose - pin is on its +.

    The source is a `Source` part with a + and a - pin, such as a
    thermocouple or an analog output (`Source.marks`). The other part is an
    `Input` with such marks, or a polarized `Load`. The wires can pass
    terminals, cables and contacts. A part that contacts can switch to
    either side of the source is not reported.

    It is a warning, because swapped wires damage nothing here, and someone
    can swap an analog output on purpose to turn its sign. The finding
    points at the row that names the part, or at its declaration when no row
    does.
    """
    col = model.collected
    marks: dict[tuple[DeviceRec, str], tuple[str, str]] = {}
    sides: dict[int, set[tuple[DeviceRec, str, bool]]] = {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if isinstance(part, Source) and part.marks is not None:
                marks[rec, name] = part.marks
                for pin, high in zip(part.marks, (True, False), strict=True):
                    if (at := model.point_of.get(col.pin(rec, pin))) is not None:
                        sides.setdefault(at, set()).add((rec, name, high))
    reached = Circuit.of(model).flood({at: frozenset(each) for at, each in sides.items()})
    found = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            pins = _takes(part)
            if pins is None:
                continue
            on_plus, on_minus = (
                reached.get(model.point_of.get(col.pin(rec, pin), -1), frozenset()) for pin in pins
            )
            wrong = {
                (source, output)
                for source, output, high in on_plus
                if not high
                and (source, output, True) not in on_plus
                and (source, output, True) in on_minus
                and (source, output, False) not in on_minus
            }
            plus, minus = map(rec.pin_text, pins)
            for source, output in sorted(wrong, key=lambda x: (x[0].tag, x[1])):
                high, low = map(source.pin_text, marks[source, output])
                text = part_name(rec.tag, name)
                label = (
                    f"{text} takes + on {plus} and - on {minus}, but the rows wire {plus} to "
                    f"{low} and {minus} to {high}"
                )
                rows = (el for el in col.endpoints if el.device is rec and el.part == name)
                use = next(rows, None)
                at = site(rec.where, label, rec.type) if use is None else site(use.where, label)
                hint = f"wire {plus} to {high}, and {minus} to {low}"
                found.append(finding("polarity", at, hint=hint, level="warning"))
    return found


def _takes(part: Part) -> tuple[str, str] | None:
    """Return the + pin and the - pin of *part* when it is an input or a load that has them."""
    if isinstance(part, Input):
        return part.marks
    if isinstance(part, Load) and part.polarized and len(part.ins) == len(part.returns) == 1:
        return part.ins[0], part.returns[0]
    return None


def _declared(rec: DeviceRec) -> DeviceRec:
    """Return the device whose declaration made *rec*: the part that ships it, or *rec* itself."""
    while rec.included_with is not None:
        rec = rec.included_with
    return rec


def _points(model: Model, load: LoadVolts) -> set[int | None]:
    """Return the points of the pins of *load*, when it is a part with two pins, or no points."""
    part = load.rec.parts.get(load.part)
    if not isinstance(part, Load) or len(part.pin_names) != 2:
        return set()
    return {model.point_of.get(model.collected.pin(load.rec, pin)) for pin in part.pin_names}


def _reversed(
    on_plus: Iterable[Feed],
    on_minus: Iterable[Feed],
    pairs: dict[tuple[int, int], Pair],
    levels: dict[str, tuple[float, tuple[str, ...]]],
) -> list[tuple[object, _Wrong]]:
    """Return each way that the feeds of a part's + point and - point wire it the wrong way round.

    Each way comes with a key, so that the parts wired the same way share a
    finding.
    """
    on_plus, on_minus = list(on_plus), list(on_minus)
    found: list[tuple[object, _Wrong]] = []
    # A contact can feed a point from either output of a supply. Such a point has no side.
    low = _sides(on_plus, False) - _sides(on_plus, True)
    high = _sides(on_minus, True) - _sides(on_minus, False)
    for key in sorted(low & high):
        if _dc(pairs[key].voltage):
            rec = pairs[key].rec
            if sum(pair.rec is rec for pair in pairs.values()) > 1:
                # A supply with a plus, a common and a minus has no one - output.
                plus, minus = (part_name(rec.tag, part) for part in pairs[key].parts)
                fixes = (rec.part_code(part) for part in pairs[key].parts)
                found.append((key, _Wrong(minus, plus, *fixes)))
                continue
            minus_out, plus_out = f"the - output of {rec.tag}", f"the + output of {rec.tag}"
            found.append((key, _Wrong(minus_out, "its + output", plus_out, "its - output")))
    # Each rail that can feed the + point is below each rail that can feed the - point, and
    # all of them are rails of one supply, so that one 0 V measures each level.
    below = {f.name: levels[f.name] for f in on_plus if f.pair is None and f.name in levels}
    above = {f.name: levels[f.name] for f in on_minus if f.pair is None and f.name in levels}
    supplies = {supply for _, supply in [*below.values(), *above.values()]}
    low_level = max((level for level, _ in below.values()), default=None)
    high_level = min((level for level, _ in above.values()), default=None)
    if (
        len(supplies) == 1
        and low_level is not None
        and high_level is not None
        and (low_level < high_level)
    ):
        low_rails, high_rails = joined(sorted(below)), joined(sorted(above))
        key = (tuple(sorted(below)), tuple(sorted(above)))
        found.append((key, _Wrong(low_rails, high_rails, high_rails, low_rails)))
    return found


def _sides(feeds: Iterable[Feed], high: bool) -> set[tuple[int, int]]:
    """Return the supply output pairs whose + output (*high*) or - output feeds a point."""
    return {f.pair for f in feeds if f.pair is not None and f.high == high}


def _dc(voltage: Voltage) -> bool:
    """Say whether *voltage* is DC only, so that its two ends are + and -."""
    return voltage.dc and not voltage.ac


def _rail_levels(rails: Iterable[Rail]) -> dict[str, tuple[float, tuple[str, ...]]]:
    """Return the DC voltage of each rail that states one, and the names of its supply's rails.

    A line of a `Rail.supply()` that states one DC voltage is at that
    voltage. The neutral of such a supply is at 0 V. Only `Rail.supply()`
    states a voltage, so each rail here has a supply.
    """
    rails = list(rails)
    levels: dict[str, tuple[float, tuple[str, ...]]] = {}
    for rail in rails:
        voltage = rail.voltage
        if voltage is not None and _dc(voltage) and voltage.low == voltage.high:
            levels[rail.name] = (voltage.high, rail.supply_names)
    for rail in rails:
        lines = [other for other in rails if other.name in rail.supply_names and other is not rail]
        if rail.neutral and lines and all(line.name in levels for line in lines):
            levels[rail.name] = (0.0, rail.supply_names)
    return levels
