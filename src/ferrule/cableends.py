"""Say at which end of its cable each wire of a core is.

A core runs from one location of `ends=` to the other. The build has the wires on a core, and not
the end that each of them is at. Two facts settle it, and `cable_ends()` reads both from the build:

1. The far end of a wire has a location, such as a terminal in the panel. When it is one of the
   two locations of the cable, the wire is at that end. A core of another cable is where the two
   cables meet, so it is at the location that they share, when they share one.
2. A wire where a row lands on the core and a wire where a row leaves it are at opposite ends
   (`BuiltWire.ways`). In `power(P), wire(W1[1], W2[1]): load(H1)`, with P in the panel, W1:1 meets
   W2:1 at the machine. The join of an `Or` leaves each core that it joins. The locations can show
   that a row lands on a core and leaves it at one end. Then this fact settles nothing at that core.

Fact 2 uses what the two facts settle for other wires, and passes from cable to cable. Nothing else
settles a wire. Two feeds of one core can both be in the panel, and a `.pin()` is no row. Where
nothing settles a wire, or where the facts settle it at both ends, the wire has no entry. No order
of the file and no order in `ends=` settles one.
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping
from typing import TypeAlias

from ferrule.ends import Ends, other_end
from ferrule.ids import CoreId, WireId

CableEnds: TypeAlias = Mapping[tuple[CoreId, WireId], str]
"""The location of the end of the cable where a wire is on a core, by the core and the wire."""


def cable_ends(ends: Ends) -> CableEnds:
    """Return the end of the cable that each wire of a core is at. A wire that nothing settles is left out."""
    # The wires of each core where a row lands on it, and those where a row leaves it. A wire
    # between two cores is at one spot, so it has one key for both. When the cables share no
    # location, it has one for each core.
    cores: dict[CoreId, tuple[list[Hashable], list[Hashable]]] = {}
    keys: dict[tuple[CoreId, WireId], Hashable] = {}
    known: dict[Hashable, str] = {}
    for cable in ends.cables.values():
        if cable.ends is None or cable.link or cable.ends[0] == cable.ends[1]:
            continue
        for name in cable.cores:
            core = CoreId(cable.tag, name)
            landing, leaving = cores.setdefault(core, ([], []))
            for wire in ends.wires_at(core):
                far = other_end(wire, core)
                if isinstance(far, CoreId):
                    places = [p for p in cable.ends if p in (ends.cables[far.tag].ends or ())]
                    key = wire.id if places else (core, wire.id)
                else:
                    places = [p for p in cable.ends if p == ends.location(far)]
                    key = (core, wire.id)
                keys[core, wire.id] = key
                way = wire.ways[0 if wire.start == core else 1]
                if way is not None:
                    (landing if way == "lands" else leaving).append(key)
                if len(places) == 1:
                    known[key] = places[0]
    # Each place that the facts give a wire. It only grows, so the order of the steps decides nothing.
    found: dict[Hashable, set[str]] = {key: {place} for key, place in known.items()}
    for core, (landing, leaving) in cores.items():
        if {known[k] for k in landing if k in known} & {known[k] for k in leaving if k in known}:
            # Fact 2 is not true of this core. Its other wires can be at both ends, so they and the
            # wires that they settle get no entry.
            for key in (*landing, *leaving):
                if key not in known:
                    found[key] = set(ends.cables[core.tag].ends or ())
    grows = True
    while grows:
        grows = False
        for core, (landing, leaving) in cores.items():
            first, last = ends.cables[core.tag].ends or ("", "")
            for here, there in ((landing, leaving), (leaving, landing)):
                at = {place for key in there for place in found.get(key, ())}
                across = {b for a, b in ((first, last), (last, first)) if a in at}
                for key in here:
                    if key not in known and not across <= found.get(key, set()):
                        found.setdefault(key, set()).update(across)
                        grows = True
    return {
        place: next(iter(found[key])) for place, key in keys.items() if len(found.get(key, ())) == 1
    }
