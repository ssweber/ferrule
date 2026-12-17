"""The check for a polarized part that the rows wire with + and - the other way round."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ferrule.checks._common import joined
from ferrule.declare import Rail
from ferrule.findings import Finding, finding, site
from ferrule.parts import Load
from ferrule.project import DeviceRec
from ferrule.quantities import Voltage
from ferrule.resolve import Model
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
    fix_plus: str
    fix_minus: str


def polarity(model: Model) -> list[Finding]:
    """Report each polarized part whose + pin is on the - side of a DC voltage.

    A polarized `Load` takes + on its pins without a function and - on its
    Return pins (`Load(polarized=True)`). Two things give a point a side:

    - The outputs of a supply that states a DC voltage between them, such
      as `PWS1.pos()` and `PWS1.neg()`. The check reports a part when the -
      output feeds its + pin, and the + output of the same supply feeds its
      Return pin.
    - Rails that state a DC voltage. Between two of them, the one with the
      higher voltage is +. The neutral of a DC `Rail.supply()` is at 0 V.
      So with `P, N = Rail.supply("P", neutral="N", volts="24vdc")`, a part
      with its + pin on N and its Return pin on P is reported (Sam,
      2026-12-17).

    An AC voltage, a rail that states no voltage, and two rails at one
    voltage give no side, and a part across them is not checked. Nor is a
    part with more than one + pin or Return pin. The check never reads a
    side from a `power()` and its `ret=`, because a sinking output puts the
    load on the + side.

    The parts that share both points get one finding, with a caret at the
    declaration of each. So a relay's coil and the diode module in its
    socket, wired the wrong way round, give one finding.
    """
    volts = voltages(model)
    col = model.collected
    levels = _rail_levels(model.project.rails)
    found_by: dict[tuple[int, int, object], list[LoadVolts]] = {}
    wrong_by: dict[object, _Wrong] = {}
    for load in volts.loads:
        part = load.rec.parts.get(load.part)
        if not isinstance(part, Load) or not part.polarized:
            continue
        if len(part.ins) != 1 or len(part.returns) != 1:
            continue
        plus = model.point_of.get(col.pin(load.rec, part.ins[0]))
        minus = model.point_of.get(col.pin(load.rec, part.returns[0]))
        if plus is None or minus is None:
            continue
        on_plus, on_minus = volts.feeds.get(plus, ()), volts.feeds.get(minus, ())
        for key, wrong in _reversed(on_plus, on_minus, volts.pairs, levels):
            found_by.setdefault((plus, minus, key), []).append(load)
            wrong_by[key] = wrong
    found = []
    for (_, _, key), found_loads in found_by.items():
        # Sorted by name, so that the order of the declarations changes no message (#201).
        loads = sorted(found_loads, key=lambda load: load.text)
        wrong = wrong_by[key]
        pins = [_pins(load) for load in loads]
        plus = joined(list(dict.fromkeys(p for p, _ in pins)))
        minus = joined(list(dict.fromkeys(m for _, m in pins)))
        texts = [load.text for load in loads]
        verb = "takes" if len(texts) == 1 else "take"
        label = (
            f"{joined(texts)} {verb} + on {plus} and - on {minus}, but the rows wire "
            f"{plus} to {wrong.low} and {minus} to {wrong.high}"
        )
        recs = list({id(rec): rec for rec in map(_declared, (load.rec for load in loads))}.values())
        frames = [site(rec.where, label if i == 0 else "", rec.type) for i, rec in enumerate(recs)]
        hint = f"wire {plus} to {wrong.fix_plus}, and {minus} to {wrong.fix_minus}"
        found.append(finding("polarity", *frames, hint=hint))
    return found


def _declared(rec: DeviceRec) -> DeviceRec:
    """Return the device whose declaration made *rec*: the part that ships it, or *rec* itself."""
    while rec.included_with is not None:
        rec = rec.included_with
    return rec


def _pins(load: LoadVolts) -> tuple[str, str]:
    """Return how a message names the + pin and the - pin of *load*, such as "CR1:A1"."""
    part = load.rec.parts[load.part]
    assert isinstance(part, Load)
    return load.rec.pin_text(part.ins[0]), load.rec.pin_text(part.returns[0])


def _reversed(
    on_plus: Iterable[Feed],
    on_minus: Iterable[Feed],
    pairs: dict[tuple[int, int], Pair],
    levels: dict[str, float],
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
            supply = pairs[key].rec.tag
            minus_out, plus_out = f"the - output of {supply}", f"the + output of {supply}"
            found.append((key, _Wrong(minus_out, "its + output", plus_out, "its - output")))
    # Each rail that can feed the + point is below each rail that can feed the - point.
    below = {f.name: levels[f.name] for f in on_plus if f.pair is None and f.name in levels}
    above = {f.name: levels[f.name] for f in on_minus if f.pair is None and f.name in levels}
    if below and above and max(below.values()) < min(above.values()):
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


def _rail_levels(rails: Iterable[Rail]) -> dict[str, float]:
    """Return the DC voltage of each rail that states one, by the rail's name.

    A line of a `Rail.supply()` that states one DC voltage is at that
    voltage. The neutral of such a supply is at 0 V.
    """
    rails = list(rails)
    levels: dict[str, float] = {}
    for rail in rails:
        voltage = rail.voltage
        if voltage is not None and _dc(voltage) and voltage.low == voltage.high:
            levels[rail.name] = voltage.high
    for rail in rails:
        lines = [other for other in rails if other.name in rail.supply_names and other is not rail]
        if rail.neutral and lines and all(line.name in levels for line in lines):
            levels[rail.name] = 0.0
    return levels
