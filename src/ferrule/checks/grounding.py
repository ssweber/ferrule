"""What a panel may connect to earth, and when a ground shorts a supply."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from itertools import combinations, product

from ferrule.bonds import groundable
from ferrule.checks._common import sources_at
from ferrule.collected import Connection
from ferrule.connect import groups
from ferrule.declare import Rail
from ferrule.parts import Source
from ferrule.resolve import Bond, Model

# The hints for a ground that has no row to give, because the row depends on what the user means.
ONE_LINE = (
    "ground only one line of a supply: end the row of that line with feed() on the earth rail, "
    "and take the other lines off earth. Remove the row to this terminal if nothing else uses it"
)
ONE_FEED = (
    "feed this terminal from one line only. To ground that line, pass its row through the "
    "terminal, and end the row with feed() on the earth rail"
)


def lines_to_ground(model: Model, rows: Sequence[Connection]) -> tuple[Rail, list[int]] | None:
    """Return the earth rail among the sources of *rows*, and the other sources, in order of name.

    It is None when no row comes from an earth rail, when all do, or when a
    panel may not ground one of the other sources.
    """
    nodes = model.collected.nodes
    sources = frozenset().union(*(sources_at(model, c.a) for c in rows))
    earth = sources & model.collected.earth
    others = sorted(sources - earth, key=lambda n: nodes[n].key)
    if not earth or not others or not all(groundable(nodes[n]) for n in others):
        return None
    rail = nodes[min(earth, key=lambda n: nodes[n].key)].rail
    assert rail is not None
    return rail, others


def shorted_bonds(model: Model) -> list[list[Bond]]:
    """Return the bonds of each supply that has two outputs on earth, in the order of the outputs."""
    screw = screws(model)
    bonds = _bonds(model, screw)
    found: dict[frozenset[int], list[Bond]] = {}
    for a, b in _pairs(model):
        one, two = bonds.get(screw(a), []), bonds.get(screw(b), [])
        # Outputs that are on one point have a `two-sources` finding of that point.
        if one and two and {b.other for b in one}.isdisjoint(b.other for b in two):
            found.setdefault(frozenset(b.other for b in one + two), one + two)
    return list(found.values())


def shorts_on_earth(model: Model, outputs: Iterable[int]) -> bool:
    """Say whether a supply is shorted once *outputs* are on earth beside what the drawing bonds."""
    screw = screws(model)
    added = {screw(n) for n in outputs}
    earth = added | _bonds(model, screw).keys()
    pairs = ({screw(a), screw(b)} for a, b in _pairs(model))
    return any(len(pair) == 2 and pair <= earth and pair & added for pair in pairs)


def serves_only_earth(model: Model, node: int, without: Iterable[Connection]) -> bool:
    """Say whether the terminal *node* leads only to earth pins, shield pins and the earth rail.

    The connections *without* are the ones that a hint takes off the
    terminal. A terminal that serves anything else, such as the `ret=` of a
    load, needs the line of a supply.
    """
    col = model.collected
    left = {c.order for c in without}
    # A row to the earth rail leads to every other ground, so the search ends there.
    place = groups(
        [
            (c.a, c.b)
            for c in (*col.connections, *(ret.connection for ret in col.rets))
            if c.order not in left and col.earth.isdisjoint((c.a, c.b))
        ]
    )
    return all(
        n.device is not None
        and n.pin is not None
        and n.device.pins[n.pin].function in ("Earth", "Shield")
        for n in col.nodes
        if n.index not in col.terminals and place(n.index) == place(node)
    )


def screws(model: Model) -> Callable[[int], int]:
    """Return a function that maps a pin to the first of the pins that a `Joins` puts it with."""
    return groups([(c.a, c.b) for c in model.collected.connections if c.kind == "join"])


def _bonds(model: Model, screw: Callable[[int], int]) -> dict[int, list[Bond]]:
    """Return the bonds of each output that is on earth, keyed by its *screw*."""
    found: dict[int, list[Bond]] = {}
    for bond in model.bonds:
        for output in {screw(n) for n in (*model.points[bond.other].sources, bond.other_node)}:
            found.setdefault(output, []).append(bond)
    return found


def _pairs(model: Model) -> list[tuple[int, int]]:
    """Return each two output pins of one device that have a voltage between them.

    The two parts that a voltage of the type is between are a pair
    (`Device.takes`). Between two windings there is none, so a panel may
    ground one end of each. For parts that no such voltage names, a minus and
    any other output are a pair. The two pins of one part are none, because
    the secondary of an unused current transformer has to be shorted.
    """
    pairs: list[tuple[int, int]] = []
    for rec in model.project.devices:
        outputs = {
            name: [model.collected.pin(rec, pin) for pin in part.pin_names]
            for name, part in rec.parts.items()
            if isinstance(part, Source)
        }
        stated: set[str] = set()
        for kind, names in rec.takes.values():
            if kind == "volts" and len(names) == 2 and outputs.keys() >= set(names):
                stated |= set(names)
                pairs.append((outputs[names[0]][0], outputs[names[1]][0]))
        minus = {name for name in outputs if model.collected.nodes[outputs[name][0]].minus}
        for a, b in combinations(outputs, 2):
            if not {a, b} <= stated and (a in minus) != (b in minus):
                pairs += product(outputs[a], outputs[b])
    return pairs
