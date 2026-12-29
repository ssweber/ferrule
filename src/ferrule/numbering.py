"""Name each point of a model, and work out which wire numbers the lock then holds.

A point with a rail or a supply output takes that name. Else it takes the
first number that its rows write, else its number in the lock, and else the
next new number, in source order.

The lock lists the ends of each numbered wire: the pins, terminals, banks and
cores on its point. An edit can move some of these ends to other points. So
the build compares each entry with the points of the drawing. Two ends of one
entry that are still on one point are a wire that stayed, and its marker is
still in the panel. One end that is on another point has a new wire. These
rules give each number to one point:

1. An entry with one end comes first. The build lists every end, so a person
   wrote this entry to set the number of the wire.
2. Then comes each point that has two ends or more of an entry, because a wire
   stayed there. When a wire is split and both parts have two ends or more, the
   part with the first listed end keeps the number. When two numbered wires are
   joined, the wire has the number that comes first in the file.
3. Then comes the first listed end that is left, on whatever point it is.
4. Last come the entries of `[removed]`: the wires that an earlier build no
   longer found. Such a wire has its number again when two of its ends are on
   one point that has no other number. One end that comes back on another wire
   brings no number there.

A point takes no number from the lock when a rail or a row names it. When a
wire that stayed gets another number, `Model.renumbered` says so, and a check
reports it, because the markers in the panel are then wrong.

After the build, `[numbers]` lists the numbered wires of the drawing, each with
the ends that its point has now. An end that stays keeps its place in the
entry, and the new ones follow it. An entry that lost its wire goes to
`[removed]` as it was. An entry with one end stays in `[numbers]` when that
end has no wire, or when a rail or a row names the wire. A check reports it,
because it can be a typing mistake.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ferrule.ids import PinId, pin_key
from ferrule.lock import counted

if TYPE_CHECKING:
    from ferrule.collected import Collected
    from ferrule.model import Model, ModelPoint

Entries = Mapping[str, tuple[PinId, ...]]
"""Wire numbers, each with the ends of its wire."""


@dataclass(frozen=True, eq=False)
class Renumbered:
    """Ends that the lock lists under *number*, and that are on *point*, which has another name.

    `kept` is the point that has the number, or None when no point has it.
    """

    number: str
    ends: tuple[PinId, ...]
    point: ModelPoint
    kept: ModelPoint | None


@dataclass(frozen=True, eq=False)
class _Claim:
    """The ends of one entry that are on one point. `alone` says that the entry has one end."""

    number: str
    ends: tuple[PinId, ...]
    point: ModelPoint
    alone: bool

    @property
    def rank(self) -> int:
        """The place of the claim among the rules of the module's docstring."""
        return 1 if self.alone else 2 if len(self.ends) > 1 else 3


def lock_nodes(col: Collected) -> dict[PinId, int]:
    """Return each node that an entry of the lock can list, by the name that the lock gives it.

    The lock writes the text of the end's id, such as "LS3:C" or "TB4:9", and
    reads it back as a `PinId` (`ids.pin_key`), also for a terminal, a bank or
    a core. The text of a pin A:1 of R1 reads back as the pin 1 of R1:A, so
    such an end has no entry here. If a block shows its pins under its host's
    tag, the name has that tag, such as "M1:53". When two ends print one
    name, it means the first one.
    """
    found: dict[PinId, int] = {}
    for node in col.nodes:
        if node.kind not in ("pin", "terminal"):
            continue
        key = pin_key(node.text)
        # An id has its tag and then its name, whatever its class is.
        if key is not None and (key.tag, key.pin) == node.id._values():
            found.setdefault(key, node.index)
    return found


def name_points(model: Model) -> None:
    """Name each point of *model*, and store what the lock holds after the build.

    It fills `numbers`, `removed`, `renumbered`, `unmatched` and
    `highest_used` of *model*, and the name of each point.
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
    # number of the earlier builds, because a row or the lock may not have it any more.
    highest = max(map(counted, [*written, *lock.numbers, *lock.removed]), default=0)
    highest = max(lock.highest_used, highest)
    model.highest_used = highest
    ends = _ends(model)
    for point in model.points:
        if point.wired and point.name is None:
            highest += 1
            while str(highest) in names:
                highest += 1
            point.name, point.origin, point.where = str(highest), "derived", None
            if ends.get(point.index):
                # The lock can't hold a number with no end, so each build derives it again.
                # If the lock counted it, the number would rise at each build.
                model.highest_used = highest
                given[point.name] = point
    known = {**lock.numbers, **{n: e for n, e in lock.removed.items() if n not in lock.numbers}}
    for number, point in given.items():
        on_point = ends.get(point.index, ())
        listed = [e for e in known.get(number, ()) if _point(model, e) is point]
        point.locked = (*listed, *(e for e in on_point if e not in listed))
    # When a person set two numbers for one wire, the second one is out of use. If its entry
    # stayed, it would come before the other one in the next build, which has all its ends by then.
    beaten = {x.number for x in model.renumbered if x.point.origin == "lock"}
    model.unmatched = [
        n for n, e in lock.numbers.items() if len(e) == 1 and n not in given.keys() | beaten
    ]
    kept = given.keys() | {*model.unmatched}
    model.numbers = {n: given[n].locked if n in given else known[n] for n in known if n in kept}
    model.numbers |= {n: point.locked for n, point in given.items() if n not in known}
    model.removed = {n: e for n, e in known.items() if n not in kept}


def _from_lock(model: Model, taken: set[str]) -> dict[str, ModelPoint]:
    """Name the points that have a number in the lock, and return the point of each such number.

    *taken* holds the names of the rails and the numbers that the rows write.
    No entry of `[removed]` brings one of them back.
    """
    lock = model.lock
    # The sort is stable, so claims of one rank keep the order of the file and of the ends.
    claims = sorted(_claims(model, lock.numbers), key=lambda claim: claim.rank)
    # A number that a row writes on a point of its own entry stays on that point.
    given = {
        c.number: c.point for c in claims if c.point.origin == "inline" and c.point.name == c.number
    }
    by_hand = {id(c.point) for c in claims if c.alone}
    old = {n: e for n, e in lock.removed.items() if n not in taken and n not in lock.numbers}
    back = [c for c in _claims(model, old) if c.rank == 2]
    for claim in (*claims, *back):
        point = claim.point
        if claim.number not in given and point.name is None:
            given[claim.number] = point
            point.name, point.origin = claim.number, "lock"
            table = "removed" if claim.number in old else "numbers"
            point.where = lock.where(table, claim.number)
    for claim in claims:
        kept = given.get(claim.number)
        if kept is None or kept is claim.point:
            claim.point.hits += (claim.number,)
        if kept is claim.point or claim.rank == 3:
            continue
        # A person who sets the number of a wire knows that its marker changes.
        if claim.alone or id(claim.point) not in by_hand or claim.point.origin != "lock":
            model.renumbered.append(Renumbered(claim.number, claim.ends, claim.point, kept))
    return given


def _claims(model: Model, entries: Entries) -> Iterator[_Claim]:
    """Yield the ends of each entry of *entries* that are on one point with a wire, in order."""
    for number, listed in entries.items():
        on: dict[int, list[PinId]] = {}
        for end in listed:
            point = _point(model, end)
            if point is not None and point.wired:
                on.setdefault(point.index, []).append(end)
        for index, ends in on.items():
            yield _Claim(number, tuple(ends), model.points[index], len(listed) == 1)


def _point(model: Model, end: PinId) -> ModelPoint | None:
    """Return the point that has the end *end* of a lock entry, or None when the drawing has none."""
    node = model.lock_nodes.get(end)
    index = None if node is None else model.point_of.get(node)
    return None if index is None else model.points[index]


def _ends(model: Model) -> dict[int, tuple[PinId, ...]]:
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
    return {
        index: tuple(names[node] for node in nodes if node in names)
        for index, nodes in found.items()
    }
