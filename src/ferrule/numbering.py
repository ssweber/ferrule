"""Name each point of a model, and work out which wire numbers the lock then holds.

A point with a rail or a supply output takes that name. Else it takes the
first number that its rows write, else its number in the lock, and else the
next new number, in source order.

The lock lists the ends of each numbered wire: the pins, terminals, banks and
cores on its point. An edit can move some of these ends to other points. So
the build compares each entry with the points of the drawing. Two ends of one
entry that are still on one point are a wire that stayed, and its marker is
still in the panel. One end that is on another point has a new wire. Ends
with no wire between them count as one: pins that a device joins inside, pins of
a part that is mounted on another one, and terminals on one bar. The entries
give their numbers to the points in this order (`Claim.rank`):

1. An entry with one end. A person wrote it to set the number of the wire,
   because `ferrule lock` lists every end.
2. An entry of `[numbers]` with two ends or more on the point: a wire that
   stayed. When a wire is split and both parts have two ends or more, the part
   with the first listed end keeps the number. When two numbered wires are
   joined, the wire has the number that comes first in the file.
3. An entry of `[removed]` with two ends or more on the point: a wire that is
   back. When several entries have such a wire, it has the number that was
   removed last, because that one is on its marker. One end that comes back on
   another wire brings no number there.
4. An entry of `[numbers]` with one of its ends left on the point.

A point takes no number from the lock when a rail or a row names it. This
module reports nothing. `checks.names.lock_renumbered()` compares each claim
with the number that its point has in the end.

After `ferrule lock`, `[numbers]` lists the numbered wires of the drawing, each
with the ends that its point has now. An end that stays keeps its place in the
entry, and the new ones follow it. An entry that lost its wire goes to
`[removed]` as it was, unless it lists a pin for which a person wrote another
number. The person gave the old number up, so its entry leaves the lock, and
`highest_used` keeps the number from being used again. An entry with one end
stays in `[numbers]` when that end has no wire, or when a rail or a row names
the wire. A check reports it, because it can be a typing mistake.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ferrule.groups import UnionFind
from ferrule.ids import PinId, pin_key
from ferrule.lock import counted

if TYPE_CHECKING:
    from ferrule.collected import Collected
    from ferrule.model import Model, ModelPoint


@dataclass(frozen=True, eq=False)
class Claim:
    """The ends that the entry of *number* has on *point*.

    `rank` is the place of the claim in the order of the module's docstring.
    """

    number: str
    ends: tuple[PinId, ...]
    point: ModelPoint
    rank: int


def lock_nodes(col: Collected) -> dict[PinId, int]:
    """Return each node that an entry of the lock can list, by the name that the lock gives it.

    The lock writes the text of the end's id, such as "LS3:C" or "TB4:9", and
    reads it back as a `PinId` (`ids.pin_key`), also for a terminal, a bank or
    a core. The pin A:1 of R1 is "R1:A:1" there, which reads back as the pin 1
    of R1:A. So the names here are the ones that are read back. If a block
    shows its pins under its host's tag, the name has that tag, such as
    "M1:53". When two ends print one name, it means the first one, and no entry
    lists the other one.
    """
    found: dict[PinId, int] = {}
    for node in col.nodes:
        key = pin_key(str(node.id)) if node.kind in ("pin", "terminal") else None
        if key is not None:
            found.setdefault(key, node.index)
    return found


def name_points(model: Model) -> None:
    """Name each point of *model*, and store what the lock that fits it holds.

    It fills `numbers`, `removed`, `claims`, `unmatched` and `highest_used` of
    *model*, and the name of each point.
    """
    nodes = model.collected.nodes
    for point in model.points:
        rails = [nodes[n] for n in point.rails]
        if rails:
            first = min(rails, key=lambda n: (n.kind != "rail", n.key))
            point.name, point.origin, point.where = first.text, "rail", first.where
        elif point.numbers:
            label = point.numbers[0]
            point.name, point.origin, point.where = label.text, "inline", label.where
    # The page prints the name of a rail and of a supply output on its wires, as it prints a number.
    names = {node.text for node in nodes if node.kind in ("rail", "supply")}
    written = {label.text for label in model.collected.labels}
    given = _from_lock(model, names | written)
    lock = model.lock
    # A number is never used again, and a gap is never filled. Otherwise one number could
    # stand on the markers of two wires in the history of one panel. The lock has the highest
    # number that was in use, because a row or the lock may not have it any more.
    highest = max(map(counted, [*written, *lock.numbers, *lock.removed]), default=0)
    model.highest_used = highest = max(lock.highest_used, highest)
    ends = _ends(model)
    for point in model.points:
        if point.wired and point.name is None:
            highest += 1
            while str(highest) in names:
                highest += 1
            point.name, point.origin, point.where = str(highest), "derived", None
            if ends[point.index]:
                # The lock can't hold a number with no end, so each build derives it again.
                # If the lock counted it, the number would rise at each `ferrule lock`.
                model.highest_used = highest
                given[point.name] = point
    known = {**lock.removed, **lock.numbers}
    for number, point in given.items():
        listed = [e for e in known.get(number, ()) if _point(model, e) is point]
        point.locked = tuple(dict.fromkeys([*listed, *ends[point.index]]))
        model.numbers[number] = point.locked
    for number, listed in lock.numbers.items():
        point = _point(model, listed[0])
        # When a person set two numbers for one wire, the second one is out of use.
        beaten = point is not None and point.origin == "lock"
        if len(listed) == 1 and number not in given and not beaten:
            model.unmatched.append(number)
            model.numbers[number] = listed
    # `ferrule lock` never lists one end alone, or in two entries of [numbers]. So a person wrote
    # a number for each of these ends.
    times = Counter(end for listed in lock.numbers.values() for end in listed)
    by_hand = {
        end
        for listed in lock.numbers.values()
        for end in listed
        if len(listed) == 1 or times[end] > 1
    }
    gone = {n: e for n, e in known.items() if n not in model.numbers}
    model.removed = {n: e for n, e in gone.items() if by_hand.isdisjoint(e)}


def _from_lock(model: Model, taken: set[str]) -> dict[str, ModelPoint]:
    """Name the points that have a number in the lock, and return the point of each such number.

    *taken* holds the names of the rails and the numbers that the rows write.
    No entry of `[removed]` brings one of them back.
    """
    lock = model.lock
    # The sort is stable, so claims of one rank keep the order of `_claims()`.
    claims = sorted(_claims(model, taken), key=lambda claim: claim.rank)
    # A number that a row writes on a point of its own entry stays on that point.
    given = {
        c.number: c.point for c in claims if c.point.origin == "inline" and c.point.name == c.number
    }
    for claim in claims:
        point = claim.point
        if claim.number not in given and point.name is None:
            given[claim.number] = point
            point.name, point.origin = claim.number, "lock"
            point.where = lock.where("removed" if claim.rank == 3 else "numbers", claim.number)
    for claim in claims:
        if claim.rank != 3 and given.get(claim.number, claim.point) is claim.point:
            claim.point.hits += (claim.number,)
    model.claims = claims
    return given


def _claims(model: Model, taken: set[str]) -> Iterator[Claim]:
    """Yield a claim for each point with a wire that has an end of an entry of the lock.

    The entries of `[numbers]` come in the order of the file, and those of
    `[removed]` from the last one back. The points of one entry come in the
    order of its ends. An entry of `[removed]` with one end on a point claims
    nothing there, and neither does one whose number is in *taken* or in `[numbers]`.
    """
    lock = model.lock
    connections = model.collected.connections
    # A jumper that a device type declares is a wire with markers, so it isn't here.
    tied = UnionFind({}, [c for c in connections if c.kind in ("join", "mount", "bar")])
    back = {n: e for n, e in lock.removed.items() if n not in taken and n not in lock.numbers}
    for number, listed in [*lock.numbers.items(), *reversed(back.items())]:
        on: dict[int, list[PinId]] = {}
        for end in listed:
            point = _point(model, end)
            if point is not None and point.wired:
                on.setdefault(point.index, []).append(end)
        for index, ends in on.items():
            stayed = len({tied.find(model.lock_nodes[end]) for end in ends}) > 1
            if number not in back:
                rank = 1 if len(listed) == 1 else 2 if stayed else 4
            elif stayed:
                rank = 3
            else:
                continue
            yield Claim(number, tuple(ends), model.points[index], rank)


def _point(model: Model, end: PinId) -> ModelPoint | None:
    """Return the point that has the end *end* of a lock entry, or None when the drawing has none."""
    node = model.lock_nodes.get(end)
    index = None if node is None else model.point_of.get(node)
    return None if index is None else model.points[index]


def _ends(model: Model) -> dict[int, list[PinId]]:
    """Return the ends that the lock lists for each point with a wire, by the point's index.

    The ends of the point's wires come first, in the order of the wires. The
    other nodes on the point follow, such as a pin that only a mount
    connects. A wire that ends on a terminal of a bank has the bank as its
    end, because a point lists a bank as a whole.
    """
    names = {node: end for end, node in model.lock_nodes.items()}
    found: dict[int, dict[int, None]] = {p.index: {} for p in model.points if p.wired}
    for wire in model.wires:
        for node in (wire.connection.a, wire.connection.b):
            bar = model.collected.bar(node)
            index = model.point_of.get(bar)
            if index in found:
                found[index][bar] = None
    for index, nodes in found.items():
        nodes |= dict.fromkeys(model.points[index].nodes)
    return {index: [names[n] for n in nodes if n in names] for index, nodes in found.items()}
