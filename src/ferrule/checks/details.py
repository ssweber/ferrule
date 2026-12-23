"""The checks of what the drawing states of its wires with `color=`, `gauge=` and `kind=`."""

from __future__ import annotations

from ferrule.colors import Color, ShopColors
from ferrule.findings import Finding, finding, site
from ferrule.resolve import Model
from ferrule.wire_details import Conflict, Stated, conflicts, unused


def two_details(model: Model) -> list[Finding]:
    """Report each two places that state different colors, sizes or kinds for one thing.

    The thing is a wire number, a supply output, the wire of two `.pin()`s,
    or a wire where the circuits of two supplies meet. The two values can't
    both be right, so the wire list has neither. Two sizes are an error,
    because no check then reads the size of the wire. Two colors or two kinds
    are a warning.
    """
    return [_two(each) for each in conflicts(model)]


def _two(conflict: Conflict) -> Finding:
    """Return the finding for *conflict*. One line in a loop or a function can state both values."""
    detail, first, other = conflict.first.detail, conflict.first, conflict.other
    places = dict.fromkeys((other.where, first.where))
    if len(places) == 1:
        problem = f"{conflict.name} is {first.value} and also {other.value}, from one call."
    else:
        problem = f"{conflict.name} is {other.value} at one place and {first.value} at another."
    return finding(
        f"two-{detail}s",
        *(site(where, token=f"{detail}=") for where in places),
        problem=problem,
        hint=_keep_one(conflict),
        level="error" if detail == "gauge" else "warning",
    )


def _keep_one(conflict: Conflict) -> str:
    """Return the hint for *conflict*.

    It prints the keyword of the first place as the file writes it, with a
    whole list of colors. It does so only when the same keyword is right at
    the other place (`_fits()`), and never when one of the colors is green.
    Green is right only on a ground wire, and a conflict doesn't say whether
    the wire is one.
    """
    detail, first, other = conflict.first.detail, conflict.first, conflict.other
    green = any(isinstance(e.value, Color) and e.value.ground for e in (first, other))
    fits = _fits(first) == _fits(other) and not green
    same = f"write {first.written.code(detail)}" if fits else f"state the same {detail} for it"
    if first.line is not None and other.line is not None and conflict.meet:
        return (
            f"two supplies feed this wire, {first.line.name} and {other.line.name}, so {same} on "
            f"both. Or write {detail}= beside the number of this wire and of each wire after it"
        )
    where = "for both" if first.where == other.where else "at both places"
    return f"keep one {detail}: {same} {where}, or remove one"


def _fits(stated: Stated) -> tuple[int, int, bool]:
    """Return what two places have the same of when one list of values is right at both.

    That is the length of the list, the position in it of the wire's line, and whether the list
    ends with the color of a neutral. A list with one value is right at every place.
    """
    values, line = stated.written.values, stated.line
    if len(values) == 1:
        return 1, 0, False
    if line is None:
        return len(values), values.index(stated.value), False
    neutral = line.neutral and len(values) == len(line.supply)
    return len(values), line.supply.index(line.name), neutral


def detail_unused(model: Model, shop: ShopColors) -> list[Finding]:
    """Report each detail that no wire takes.

    It stands beside a wire number, on a `.pin()`, or on a supply that
    reaches only factory leads and cable cores. A `Rail.supply()` with an outside
    color of *shop* gets no warning, because that color can say that it comes
    from another panel (`ferrule.another_panel`). A color that *shop* also gives to an
    ordinary circuit can't say that.

    `ferrule.build` calls this check itself, because the other checks don't read
    the colors of the shop.
    """
    outside = {shop.outside_ac, shop.outside_dc, shop.outside_neutral} - shop.ordinary
    rails = {rail.supply_names for rail in model.project.rails}
    return [
        finding(
            f"{each.said.detail}-unused",
            site(each.said.where, token=f"{each.said.detail}="),
            problem=each.why,
            hint=f"remove {each.said.detail}="
            + (
                ""
                if each.made
                else ", or write it on the contact or the .pin() that makes the wire"
            ),
            level="warning",
        )
        for each in unused(model)
        if each.said.line is None
        or each.said.line.supply not in rails
        or each.said.value not in outside
    ]
