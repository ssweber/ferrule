"""The checks of the colors that the drawing states with `color=`."""

from __future__ import annotations

from ferrule.findings import Finding, finding, site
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
