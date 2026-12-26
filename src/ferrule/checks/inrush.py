"""The note on each transformer that feeds coils: what it gives for a moment while they close."""

from __future__ import annotations

import math

from ferrule.checks._common import amps_text, at_least, joined, left_texts, pair_text
from ferrule.coils import COILS
from ferrule.findings import Finding, finding
from ferrule.project import name_order, py_name
from ferrule.quantities import VA
from ferrule.resolve import Model
from ferrule.totals import Inrush, SupplyTotal, supply_totals
from ferrule.volts import LoadVolts


def coil_inrush(model: Model) -> list[Finding]:
    """Note what the coils on each transformer take for a moment, at its declaration.

    The note gives two figures (`Inrush`): one coil closing with everything
    else on, and all coils at once. It is a warning when the first one is over
    the transformer's `inrush_va=`. The second figure never makes it one,
    because a drawing doesn't say which coils close together. A transformer
    with no `inrush_va=` gets the note and no warning.

    A transformer whose coils state no inrush gets no note. When one of them
    states an inrush, the note names each coil that states none, and each load
    that the build can't count.

    The check runs only on a build with no error (`ADVICE`), because an error
    can leave a load out of the figures.
    """
    return [_note(model, x, x.inrush) for x in supply_totals(model) if x.inrush is not None]


def _note(model: Model, total: SupplyTotal, inrush: Inrush) -> Finding:
    rec, one, limit = total.pair.rec, inrush.one, inrush.limit
    tag, output = py_name(rec.tag), pair_text(model, total.pair)
    every = [*total.counted, *(x.load for x in total.left if x.load and x.why == "apart")]
    rest = ", with everything else on" if len(every) > 1 else ""
    said = [
        f"{output}: one coil closing takes {amps_text(one, 'VA')} for a moment "
        f"({inrush.closing.text}{rest})."
    ]
    if inrush.coils > 1:
        said.append(f"All coils at once take {amps_text(inrush.every, 'VA')}.")
    if limit is not None:
        said.append(f"{output} can give {amps_text(limit, 'VA')} for a moment.")
    left = [x for x in total.left if x.why != "other source"]
    missing = left_texts(left)
    if silent := sorted((x.text for x in every if _is_silent(x)), key=name_order):
        state = "states" if len(silent) == 1 else "state"
        missing.insert(0, f"{joined(silent)} {state} no inrush.")
    if missing:
        figures = "both figures" if inrush.coils > 1 else "the figure"
        said += [*missing, f"So {figures} can be higher."]
    over = limit is not None and one > limit and not math.isclose(one, limit)
    if over:
        hint = f"use a {tag} with an inrush rating of {at_least(one)} VA or more"
    elif limit is None and "inrush_va" in rec.takes:
        hint = (
            f"write the inrush VA from the maker's table for {tag} with inrush_va=, "
            f"and the build compares the {amps_text(one, 'VA')} with it"
        )
    elif limit is None:
        hint = (
            f"compare the {amps_text(one, 'VA')} with the inrush VA in the maker's table for {tag}"
        )
    elif silent or any(x.why == "no draw" for x in left):
        hint = (
            "state each draw that is missing, such as draw=VA(sealed=7, inrush=70) "
            "on the coil in its part class"
        )
    else:
        counted = " for the loads that the build counts" if missing else ""
        hint = f"nothing to change{counted}, because {tag} can give the {amps_text(one, 'VA')}"
    level = "warning" if over else "info"
    return finding("coil-inrush", rec.where, problem=" ".join(said), hint=hint, level=level)


def _is_silent(load: LoadVolts) -> bool:
    """Say whether *load* is a coil or a solenoid valve whose draw states no inrush."""
    if load.bus is not None or load.rec.parts[load.part].symbol not in COILS | {"valve"}:
        return False
    return not isinstance(load.draw, VA) or load.draw.inrush is None
