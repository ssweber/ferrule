"""Find the supplies that come from another panel.

The build needs this only for a drawing with no main switch. A switch that says
`main=True` counts once it has a wire. In a drawing with none, a supply from another
panel counts as live, so its wires have an outside color (`ferrule.outside`).

The location or the color of a supply says whether it is from another panel. When
neither does, the answer is None. The colors that depend on it are then empty, and the
`outside-unknown` info asks.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from ferrule.colors import CircuitKind, Color, ShopColors
from ferrule.declare import Location, Rail
from ferrule.model import Model

Supply = tuple[str, ...]
"""A `Rail.supply()`, as the names of its rails."""

Answers = Mapping[Supply, bool | None]
"""Whether each supply is from another panel, or None when the drawing doesn't say."""


def rails_of(model: Model) -> dict[Supply, dict[int, Rail]]:
    """Return the rails of each `Rail.supply()` by their nodes: the lines, then the neutral.

    The supplies are in the order of their names, so the order of the file changes
    no finding.
    """
    found: dict[Supply, dict[int, Rail]] = {}
    rails = [
        (n, node.rail)
        for n, node in enumerate(model.collected.nodes)
        if node.rail is not None and not node.rail.is_earth
    ]
    for n, rail in sorted(
        rails, key=lambda at: (at[1].supply_names, at[1].supply_names.index(at[1].name))
    ):
        found.setdefault(rail.supply_names, {})[n] = rail
    return found


def came_from(model: Model, supply: Supply) -> Location | None:
    """Return the location that *supply* is declared under, or None when it has none."""
    return next(iter(rails_of(model)[supply].values())).location


def outside_kinds(rails: Iterable[Rail]) -> tuple[CircuitKind, ...]:
    """Return the kinds of outside circuit that the ungrounded lines in *rails* can be on.

    There are two when the supply doesn't state whether it is AC or DC.
    """
    volts = next((rail.voltage for rail in rails if rail.voltage is not None), None)
    if volts is None or volts.ac == volts.dc:
        return ("outside_ac", "outside_dc")
    return ("outside_ac",) if volts.ac else ("outside_dc",)


def telling(shop: ShopColors, kind: CircuitKind) -> Color | None:
    """Return the color of the outside circuit *kind*, or None when it doesn't tell such a circuit apart.

    That is when *shop* gives the kind no color, or the color of an ordinary circuit.
    """
    color = shop.of(kind)
    return None if color in shop.ordinary else color


def from_another_panel(model: Model, shop: ShopColors) -> dict[Supply, bool | None]:
    """Say of each supply whether it is from another panel, or None when the drawing doesn't say.

    This panel is the location of a supply that has devices in it. Supplies in one
    location are all of this panel, and so is a supply that is alone. The result leaves
    out a supply that has no location and that no row uses.
    """
    bonded = {bond.other for bond in model.bonds}
    answers: dict[Supply, bool | None] = {}
    for supply, rails in rails_of(model).items():
        on = {n: model.point_of.get(n, -1) for n in rails}
        used = any(at >= 0 and len(model.points[at].nodes) > 1 for at in on.values())
        if used or came_from(model, supply) is not None:
            lines = [r for n, r in rails.items() if not r.neutral and on[n] not in bonded]
            answers[supply] = _said(lines, shop)
    if len(answers) == 1:
        # The color of the only supply says nothing about what it feeds.
        return dict.fromkeys(answers, False)
    rest = {supply: came_from(model, supply) for supply, live in answers.items() if not live}
    places = {id(at) for at in rest.values() if at is not None}
    if len(rest) == 1 or (None not in rest.values() and len(places) == 1):
        return answers | dict.fromkeys(rest, False)
    homes = places & {id(rec.location) for rec in model.project.devices}
    if len(homes) == 1:
        answers |= {supply: id(at) not in homes for supply, at in rest.items() if at is not None}
    return answers


def panels(model: Model, shop: ShopColors) -> tuple[str, ...]:
    """Return the name of each location that is this panel, sorted.

    These are the locations that have both a supply and a device, except where the
    supply is from another panel. A location with a supply and no device is where the
    power comes from. When the drawing doesn't say which of two supplies is from another
    panel, the result holds the locations of both. It is empty when no location has both,
    because the drawing then doesn't say which location is the panel.
    """
    holding = {id(rec.location) for rec in model.project.devices}
    homes = {
        at.name
        for supply, live in from_another_panel(model, shop).items()
        if not live and (at := came_from(model, supply)) is not None and id(at) in holding
    }
    return tuple(sorted(homes))


def _said(lines: list[Rail], shop: ShopColors) -> bool | None:
    """Say whether the colors of *lines*, the ungrounded lines of one supply, say that it stays live.

    It does when each line has the outside color. It doesn't when each line has
    some other color. The result is None when the colors don't say. That is so
    when a line has no color. It is so too when only some lines have an outside color, because
    "BRN,ORG,YEL" is a usual way to tell three phases apart. An outside color
    that *shop* also gives to an ordinary circuit says nothing either.

    One of the lines can have the color of a grounded conductor, such as the 0 V
    rail of a DC supply that is bonded to earth in the other panel.
    """
    stated = [line.details["color"][0] for line in lines if "color" in line.details]
    if not lines or len(stated) < len(lines):
        return None
    kinds = outside_kinds(lines)
    found = {telling(shop, kind) for kind in kinds} - {None}
    if not found.isdisjoint(stated) and {*stated} <= found | {shop.outside_neutral}:
        return True
    return False if {shop.of(kind) for kind in kinds}.isdisjoint(stated) else None
