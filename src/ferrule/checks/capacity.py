"""The capacity check: each output of a group, each common and each supply against its rating."""

from __future__ import annotations

import math
from typing import assert_never

from ferrule.built import BuiltCurrent, BuiltLimit
from ferrule.capacity import GroupCurrents, group_currents
from ferrule.checks._common import joined
from ferrule.checks.volts import part_text
from ferrule.findings import Finding, Frame, Level, Where, finding, site
from ferrule.project import Element, part_name, py_name
from ferrule.quantities import VA, Ambiguous, Amps, Unusable, Value, Watts
from ferrule.resolve import Model
from ferrule.totals import SupplyTotal, supply_totals

MARGIN = 0.8
"""Above this share of a rating is a warning. A part sized at 1.25 times its load carries 80 %."""


def capacity(model: Model) -> list[Finding]:
    """Report each output, common or supply that carries more than its rating, or more than 80 % of it.

    Over the rating is an error, and above 80 % of it is a warning. An
    output with no rating per point, a common with no rating per common,
    and a supply with no rating are not checked. A load that states no
    current adds nothing. A supply rating that can't be given in the unit
    of its total, such as watts on AC, is a `rating-value` error. So is a
    group's rating that can't be given in amps. A supply with two ratings
    on one pair is not checked, and the recorder has already reported it.
    """
    col = model.collected
    rows = sorted(
        [*col.uses, *col.starts, *col.endpoints],
        key=lambda el: (el.where.file, el.where.line, el.where.col),
    )
    found: list[Finding] = []
    for group in group_currents(model):
        match group.per_point:
            case BuiltLimit() as per_point:
                for current in group.currents:
                    level = _level(current.amps, per_point.amps)
                    if level is not None:
                        found.append(_point(group, current, per_point, level, rows))
            case Unusable(reason=reason):
                found.append(_unusable_limit(group, "point", reason))
            case None:
                pass
            case other:
                assert_never(other)
        match group.per_common:
            case BuiltLimit() as per_common:
                if group.common is not None:
                    level = _level(group.common.amps, per_common.amps)
                    if level is not None:
                        found.append(_common(group, group.common, per_common, level))
            case Unusable(reason=reason):
                found.append(_unusable_limit(group, "common", reason))
            case None:
                pass
            case other:
                assert_never(other)
    for total in supply_totals(model):
        if total.rating is None:
            continue
        match total.limit:
            case int() | float() as limit:
                level = _level(total.total, limit)
                if level is not None:
                    found.append(_supply(total, total.rating, limit, level))
            case Unusable() if isinstance(total.rating.quantity, Ambiguous):
                # The recorder reported the two ratings at the declaration.
                pass
            case Unusable(reason=reason):
                found.append(_unchecked(total, total.rating, reason))
            case None:
                pass
            case other:
                assert_never(other)
    return found


def _level(amps: float, rating: float) -> Level | None:
    """Return "error" over *rating*, "warning" above 80 % of it, and None otherwise.

    A sum such as 6 × 0.1 A may differ from 0.6 A in its last bit, so a
    current that is close to a bound counts as on it.
    """
    if amps > rating and not math.isclose(amps, rating):
        return "error"
    if amps > MARGIN * rating and not math.isclose(amps, MARGIN * rating):
        return "warning"
    return None


def _amps(amps: float, unit: str = "A") -> str:
    return f"{round(amps, 4):g} {unit}"


def _share(amps: float, rating: float) -> str:
    return f"{round(100 * amps / rating):g}%"


def _loads(group: GroupCurrents, current: BuiltCurrent) -> str:
    """Return the loads that *current* counts, as rows name them: "SV1 and R5_8.coil[1]"."""
    loads = [group.loads[text] for text in current.counted]
    return joined([part_text(load.rec, load.part) for load in loads])


def _point(
    group: GroupCurrents,
    current: BuiltCurrent,
    rating: BuiltLimit,
    level: Level,
    rows: list[Element],
) -> Finding:
    """Return the finding for one output, at the first row that names it."""
    rec = group.rec
    part = current.part or ""
    text = part_name(rec.tag, part)
    used = next((el for el in rows if el.device is rec and el.part == part), None)
    loads = _loads(group, current)
    carries = f"{text} carries {_amps(current.amps)} to {loads}"
    per = f"{_amps(rating.amps)} per point"
    if level == "error":
        label = f"{carries}, over its rating of {per}"
        hint = f"drive {loads} through an interposing relay"
    else:
        label = f"{carries}, {_share(current.amps, rating.amps)} of its rating of {per}"
        hint = f"drive {loads} through an interposing relay to stay under 80% of the rating"
    if used is None:
        at = site(rec.where, label)
    else:
        at = site(used.where, label, text)
    return finding("point-current", at, hint=hint, level=level)


def _common(
    group: GroupCurrents, current: BuiltCurrent, rating: BuiltLimit, level: Level
) -> Finding:
    """Return the finding for the common of *group*, at the device's declaration."""
    rec = group.rec
    carries = f"{py_name(rec.tag)}'s {group.name} carry {_amps(current.amps)} together"
    per = f"{_amps(rating.amps)} per common"
    if level == "error":
        label = f"{carries}, over their rating of {per}"
    else:
        label = f"{carries}, {_share(current.amps, rating.amps)} of their rating of {per}"
    hint = "move a load to an output on another common, or drive loads through interposing relays"
    return finding("common-current", site(rec.where, label), hint=hint, level=level)


def _written(rating: Value) -> tuple[float, str]:
    """Return the number of *rating* and its unit as the drawing writes them: (10.0, "W").

    Only a rating that `normalize()` gave a number reaches here, so it is
    VA, watts, or amps with a current. `Quantity` is an open base class, so
    ty can't prove that with `assert_never`. Any other quantity is a bug in
    the build, and it raises TypeError.
    """
    match rating.quantity:
        case VA(sealed=sealed):
            return sealed, "VA"
        case Watts(watts=watts):
            return watts, "W"
        case Amps(amps=int() | float() as amps):
            return amps, "A"
        case other:
            raise TypeError(f"a supply rating of {type(other).__name__} has no written form")


def _supply(total: SupplyTotal, rating: Value, limit: float, level: Level) -> Finding:
    """Return the finding for one supply output pair, at the keyword that states its rating.

    The message gives the total and the rating in the unit that the rating
    is written in, so `amps=1` on a 24 VAC pair reads in amps.
    """
    rec = total.pair.rec
    tag = py_name(rec.tag)
    written, unit = _written(rating)
    scale = written / limit
    loads = joined([part_text(x.rec, x.part) for x in total.counted.values()])
    carries = f"{tag} supplies {_amps(total.total * scale, unit)} to {loads}"
    of = f"its rating of {_amps(written, unit)}"
    if level == "error":
        label = f"{carries}, over {of}"
    else:
        label = f"{carries}, {_share(total.total, limit)} of {of}"
    hint = f"use a {tag} with a larger rating, or move loads off {tag}"
    if level == "warning":
        hint += " to stay under 80% of the rating"
    code = f"supply-{'va' if total.unit == 'VA' else 'current'}"
    return finding(code, _at(rating, label), hint=hint, level=level)


def _unchecked(total: SupplyTotal, rating: Value, reason: str) -> Finding:
    """Return the `rating-value` finding for a rating that can't be given in the pair's unit."""
    tag = py_name(total.pair.rec.tag)
    label = f"the build can't check {tag}'s rating against its total in {total.unit}: {reason}"
    if total.pair.voltage.low != total.pair.voltage.high:
        hint = f"give {tag} one voltage"
    else:
        hint = f"state {tag}'s rating in {'VA or amps' if total.unit == 'VA' else 'amps or watts'}"
    return finding("rating-value", _at(rating, label), hint=hint)


def _unusable_limit(group: GroupCurrents, each: str, reason: str) -> Finding:
    """Return the `rating-value` finding for a group's rating that can't be given in amps."""
    tag = py_name(group.rec.tag)
    label = f"the build can't check {tag}'s {group.name} per {each}: {reason}"
    hint = f"state the rating per {each} in amps, such as per_{each}=Amps(0.5)"
    return finding("rating-value", site(group.rec.where, label), hint=hint)


def _at(rating: Value, label: str) -> Frame:
    token = f"{rating.keyword}=" if rating.keyword is not None else ""
    return site(Where(rating.file, rating.line), label, token)
