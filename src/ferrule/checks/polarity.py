"""The check for a polarized part that the rows wire with + and - the other way round."""

from __future__ import annotations

from collections.abc import Iterable

from ferrule.checks._common import joined
from ferrule.findings import Finding, finding, site
from ferrule.parts import Load
from ferrule.resolve import Model
from ferrule.volts import Feed, LoadVolts, voltages


def polarity(model: Model) -> list[Finding]:
    """Report each polarized part whose + pin is on the - output of a supply.

    A polarized `Load` takes + on its pins without a function and - on its
    Return pins (`Load(polarized=True)`). The check reads the supply outputs
    that feed each point (`ferrule.volts.feeds`). It reports a part when the
    - output of a supply feeds its + pin, and the + output of the same
    supply feeds its Return pin. A rail that no supply output feeds has no
    side, so a part across it is not checked. A part with more than one +
    pin or Return pin is not checked either.

    The parts that share both points get one finding, with a caret at the
    declaration of each. So a relay's coil and the diode module in its
    socket, wired the wrong way round, give one finding.
    """
    volts = voltages(model)
    col = model.collected
    reversed_: dict[tuple[int, int, tuple[int, int]], list[LoadVolts]] = {}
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
        # A contact can feed a point from either output of a supply. Such a point has no side.
        low = _sides(volts.feeds.get(plus, ()), False) - _sides(volts.feeds.get(plus, ()), True)
        high = _sides(volts.feeds.get(minus, ()), True) - _sides(volts.feeds.get(minus, ()), False)
        for pair in sorted(low & high):
            reversed_.setdefault((plus, minus, pair), []).append(load)
    found = []
    for (_, _, pair), found_loads in reversed_.items():
        # Sorted by name, so that the order of the declarations changes no message (#201).
        loads = sorted(found_loads, key=lambda load: load.text)
        first = loads[0]
        part = first.rec.parts[first.part]
        assert isinstance(part, Load)
        plus = first.rec.pin_text(part.ins[0])
        minus = first.rec.pin_text(part.returns[0])
        supply = volts.pairs[pair].rec.tag
        texts = [load.text for load in loads]
        verb = "takes" if len(texts) == 1 else "take"
        label = (
            f"{joined(texts)} {verb} + on {plus} and - on {minus}, but the rows wire "
            f"{plus} to the - output of {supply} and {minus} to its + output"
        )
        recs = list({id(load.rec): load.rec for load in loads}.values())
        frames = [site(rec.where, label if i == 0 else "", rec.type) for i, rec in enumerate(recs)]
        hint = f"wire {plus} to the + output of {supply}, and {minus} to its - output"
        found.append(finding("polarity", *frames, hint=hint))
    return found


def _sides(feeds: Iterable[Feed], high: bool) -> set[tuple[int, int]]:
    """Return the supply output pairs whose + output (*high*) or - output feeds a point."""
    return {f.pair for f in feeds if f.pair is not None and f.high == high}
