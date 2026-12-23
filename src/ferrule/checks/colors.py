"""The checks of the colors that the drawing states with `color=`, and of the shop's table of colors."""

from __future__ import annotations

from difflib import get_close_matches

from ferrule.colors import CIRCUITS, NAMED_HERE, ShopColors
from ferrule.findings import Finding, finding, site
from ferrule.parts import Source
from ferrule.resolve import Model
from ferrule.wire_colors import conflicts, unused


def two_colors(model: Model) -> list[Finding]:
    """Report each two places that state different colors for one thing with `color=`.

    The thing is a wire number, a supply output, or the wire of two
    `.pin()`s. The two colors can't both be right, so the wire list has no
    color for it.
    """
    return [
        finding(
            "two-colors",
            site(other.where, token="color="),
            site(first.where, token="color="),
            problem=f"{name} is {other.color} at one place and {first.color} at another.",
            hint=f'keep one color: write color="{first.color}" at both places, or remove one',
            level="warning",
        )
        for name, first, other in conflicts(model)
    ]


def circuit_unnamed(model: Model, shop: ShopColors) -> list[Finding]:
    """Report each line of *shop* whose name is no circuit of ferrule's and that no part of the drawing names.

    The hint suggests a name only when the line is a near match for it, as a typing
    mistake is. The last word of a name, such as `_signal`, is no near match.

    `ferrule.build` calls this check itself, because the other checks don't
    read the colors of the shop.
    """
    parts = [part for rec in model.project.devices for part in rec.parts.values()]
    named = {part.circuit for part in parts if isinstance(part, Source) and part.circuit}
    known = [*CIRCUITS, *NAMED_HERE, *sorted(named.difference(CIRCUITS, NAMED_HERE))]
    found = []
    for name, where in shop.places.items():
        if name in known:
            continue
        near = get_close_matches(name.lower(), known, 1, cutoff=0.8)
        hint = f"write `{near[0]}` if that is what you mean" if near else "check the name"
        found.append(
            finding(
                "config-key",
                site(where, f"no part of the drawing names the circuit {name!r}"),
                hint=f"{hint}. The line can stay when another drawing uses it. A part class "
                "names a circuit with circuit= on a Source",
                level="warning",
            )
        )
    return found


def color_unused(model: Model) -> list[Finding]:
    """Report each `color=` beside a wire number or on a `.pin()` that no wire takes."""
    return [
        finding(
            "color-unused",
            site(said.where, token="color="),
            problem=why,
            hint="remove color=, or state it where the drawing asks for the wire that has it",
            level="warning",
        )
        for said, why in unused(model)
    ]
