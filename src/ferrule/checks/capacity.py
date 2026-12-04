"""The capacity check: each output of a group, and each common, against its rating."""

from __future__ import annotations

import math

from ferrule.built import BuiltCurrent, BuiltLimit
from ferrule.capacity import GroupCurrents, group_currents
from ferrule.checks._common import joined
from ferrule.checks.volts import part_text
from ferrule.findings import Finding, Level, finding, site
from ferrule.project import Element, part_name, py_name
from ferrule.resolve import Model

MARGIN = 0.8
"""Above this share of a rating is a warning. A part sized at 1.25 times its load carries 80 %."""


def capacity(model: Model) -> list[Finding]:
    """Report each output and each common that carries more than its rating, or more than 80 % of it.

    Over the rating is an error, and above 80 % of it is a warning. An
    output with no rating per point, or a common with no rating per common,
    is not checked. A load that states no current adds nothing.
    """
    col = model.collected
    rows = sorted(
        [*col.uses, *col.starts, *col.endpoints],
        key=lambda el: (el.where.file, el.where.line, el.where.col),
    )
    found: list[Finding] = []
    for group in group_currents(model):
        if group.per_point is not None:
            for current in group.currents:
                level = _level(current.amps, group.per_point.amps)
                if level is not None:
                    found.append(_point(group, current, group.per_point, level, rows))
        if group.per_common is not None and group.common is not None:
            level = _level(group.common.amps, group.per_common.amps)
            if level is not None:
                found.append(_common(group, group.common, group.per_common, level))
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


def _amps(amps: float) -> str:
    return f"{round(amps, 4):g} A"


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
