"""The checks that read the color of a wire, or the shop's table of colors.

`ferrule.build` calls them itself, because the other checks don't read the
colors of the shop.
"""

from __future__ import annotations

from collections.abc import Sequence
from difflib import get_close_matches

from ferrule.colors import CIRCUITS, NAMED_HERE, ShopColors
from ferrule.data import nfpa_colors, rows
from ferrule.findings import Finding, Where, finding, site
from ferrule.parts import Source
from ferrule.project import name_order
from ferrule.resolve import Model, ModelWire
from ferrule.volts import spread
from ferrule.wire_colors import WireColor
from ferrule.wire_details import Stated, names_supply, wire_name


def circuit_unnamed(model: Model, shop: ShopColors) -> list[Finding]:
    """Report each line of *shop* whose name is no circuit of ferrule's and that no part of the drawing names.

    The hint suggests a name only when the line is a near match for it, as a typing
    mistake is. The last word of a name, such as `_signal`, is no near match.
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


def green_not_earth(model: Model, shop: ShopColors, colored: Sequence[WireColor]) -> list[Finding]:
    """Report each place that makes a wire green that is not a ground wire.

    NFPA 79 13.2.2.1 reserves green for the ground wires, alone or with
    yellow. *colored* has the color of each wire of *model*. The place is a
    `color=` in the drawing, or a line of *shop* in ferrule.toml. It gets one
    warning, which names the first of its wires.

    A factory lead or a core of a cable gets none, because no place in the
    drawing gives it its color. The first exception of 13.2.2.1 also allows
    green in a multiconductor cable below 50 V. A `color=` on a supply that
    reaches nothing else has its `color-unused` warning.
    """
    ground = next((r for r in rows("nfpa79", "conductor_colors") if r["circuit"] == "earth"), None)
    if ground is None:
        # The `data-file` error reports the problem in the file.
        return []
    earthed = _earthed(model)
    # The wires of each place, and the keyword or the line that gives them the color.
    places: dict[Where, tuple[Stated | str, list[tuple[str, WireColor]]]] = {}
    for wire, has in zip(model.wires, colored, strict=True):
        if has.color is None or not has.color.ground or names_supply(wire):
            continue
        if _is_ground_wire(model, wire, earthed):
            continue
        for by in has.by:
            at = by.where if isinstance(by, Stated) else shop.places.get(by)
            if at is not None:
                places.setdefault(at, (by, []))[1].append((wire_name(model, wire.point), has))
    found = []
    for at, (by, wires) in places.items():
        name, has = min(wires, key=lambda each: (name_order(each[0]), str(each[1].color)))
        problem = (
            f"{name} is {has.text}, and it is not a ground wire. NFPA 79 {ground['source'].edition} "
            f"{ground['section']} reserves green for ground wires."
        )
        if isinstance(by, str):
            usual = nfpa_colors().of(by)
            hint = "write another color" + (f', such as "{usual}"' if usual else "")
            where = site(at)
        else:
            hint = "write another color, or remove color= so that the build picks one"
            if by.line is None:
                hint += ". If this is a ground wire, connect it to an earth rail"
            where = site(at, token="color=")
        found.append(finding("green-not-earth", where, problem=problem, hint=hint, level="warning"))
    return found


def _earthed(model: Model) -> set[int]:
    """Return the index of each point that an earth rail reaches, through any contacts."""
    earth = model.collected.earth
    rails = [point.index for point in model.points if not earth.isdisjoint(point.nodes)]
    return set(spread(model, {index: frozenset({"earth"}) for index in rails}))


def _is_ground_wire(model: Model, wire: ModelWire, earthed: set[int]) -> bool:
    """Say whether *wire* is on an earth rail, bonds a supply to one, or lands on an earth pin.

    An earth pin that is not on an earth rail has an `earth-on-supply` error.
    Green is right on its wire once that is fixed.
    """
    if wire.point in earthed:
        return True
    for index in (wire.connection.a, wire.connection.b):
        node = model.collected.nodes[index]
        if index in model.collected.earth:
            return True
        pin = None if node.device is None else node.device.pins.get(node.pin or "")
        if pin is not None and pin.function == "Earth":
            return True
    return False
