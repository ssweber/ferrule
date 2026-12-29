"""Random drawings of two supplies, compared with a brute force over every position of the contacts.

A drawing has changeovers, terminals between, `.pin()` wires, `Or`s, and rows that no supply
reaches. The brute force opens and closes the contacts, and follows each supply along the rows. A
place where the two supplies meet first, in any position, must have a finding that names it.

The brute force follows the current from the start of a row to its end. A contact can also carry
current backward, from one load to the next, when nothing else feeds the point between them. The
rule doesn't look for that, and neither does this test.
"""

from __future__ import annotations

from itertools import product
from pathlib import Path
from random import Random

import pytest
from crossed import HYPOTHESIS
from test_supplies_meet import HEAD

import ferrule

# The contacts that each position of a device closes.
MOVERS: dict[str, list[list[str]]] = {
    **{f"LS{n}": [[], [f"LS{n}.no"]] for n in range(1, 9)},
    "S1": [["S1.hand"], ["S1.auto"]],
    "S2": [["S2.hand[1]", "S2.hand[2]"], ["S2.auto"]],
    "K1": [["K1.contact[2].nc"], ["K1.contact[1]", "K1.contact[3]", "K1.contact[4]"]],
    "K2": [["K2.contact[2].nc", "K2.contact[3].nc"], ["K2.contact[1]"]],
    "K3": [["K3.contact[2].nc", "K3.contact[3].nc"], ["K3.contact[1]"]],
}
# How a row ends at each place, and the name of the place in a finding.
ENDS = {
    "feed(TB[1])": "TB:1",
    "feed(TB[2])": "TB:2",
    "feed(W1[1])": "W1:1",
    "feed(TB[3])": "TB:3",
    "load(R7)": "R7:A1",
    "sense(PLC1.x[1])": "PLC1:X1",
    "load(K1)": "K1:A1",
}
Way = tuple[str, list[str], str]
"""Where a way starts, the contacts on it, and the place where it ends."""


def drawing(seed: int) -> tuple[list[str], list[Way], list[str]]:
    """Return the rows of a random drawing, its ways, and the devices whose contacts it can use."""
    pick = Random(seed)
    used = pick.sample([*MOVERS], 5)
    free = [contact for name in used for spot in MOVERS[name] for contact in spot]
    pick.shuffle(free)
    pinned = [name for name in MOVERS if name.startswith("LS") and name not in used]
    rows: list[str] = []
    ways: list[Way] = []

    def add(start: str, parts: list[str], end: str) -> None:
        header = f", wire({', '.join(parts)})" if parts else ""
        rows.append(f"with power({start}){header}: {end}")
        ways.append((start, parts, ENDS[end]))

    def take(most: int) -> list[str]:
        return [free.pop() for _ in range(min(len(free), pick.randint(0, most)))]

    ends = sorted(pick.sample([*ENDS], pick.randint(1, 4)), key=[*ENDS].index)
    names = {"P": "P", "P2": "P2", "TB[7]": "TB:7"}
    for k, end in enumerate(ends):
        between = [each[5:-1] for each in ends[:k] if each.startswith("feed")]
        names |= {each: ENDS[f"feed({each})"] for each in between}
        starts = ["P", "P2", "P", "P2", *between, *between, "TB[7]"]
        for _ in range(pick.randint(1, 3)):
            start, other, kind = pick.choice(starts), pick.choice(starts), pick.random()
            throws = [
                (a, b) for a in free for b in free if any(a in x and b in y for x, y in OPPOSITE)
            ]
            if kind < 0.15 and "TB" in end and pinned:
                used.append(tag := pinned.pop())
                rows.append(f'{tag}.pin("13", {start}).pin("14", {end[5:-1]})')
                ways.append((start, [f"{tag}.no"], ENDS[end]))
            elif kind < 0.3 and throws:
                for supply, contact in zip(("P", "P2"), pick.choice(throws), strict=True):
                    free.remove(contact)
                    add(supply, [contact], end)
            elif kind < 0.45 and len(free) > 2:
                one, two, after = [free.pop()], [free.pop()], take(1)
                n = len(rows)
                rows.append(f"with power({start}), wire({one[0]}) as A{n}: ...")
                rows.append(f"with power({other}), wire({two[0]}) as B{n}: ...")
                items = ", ".join([f"Or(A{n}, B{n})", *after])
                rows.append(f"with power(P), wire({items}): {end}")
                at = f"this Or, {n}"
                ways += [(start, one, at), (other, two, at), (at, after, ENDS[end])]
            else:
                add(start, take(2), end)
    return rows, [(names.get(a, a), parts, b) for a, parts, b in ways], used


OPPOSITE = [(x, y) for spots in MOVERS.values() for x in spots for y in spots if x is not y]


def first_meetings(ways: list[Way], used: list[str]) -> dict[tuple[str, ...], bool]:
    """Return each place where P and P2 meet first in some position of the contacts.

    Terminals that a row joins are one place, and the key has the names of
    them all. The value is True when both supplies reach the place in every
    position.
    """
    group: dict[str, tuple[str, ...]] = {x: (x,) for a, _, b in ways for x in (a, b)}
    for start, parts, end in ways:
        if not parts and start[:2] in ("TB", "W1") and end[:2] in ("TB", "W1"):
            both = tuple(sorted({*group[start], *group[end]}))
            group |= dict.fromkeys(both, both)
    positions = [{c for spot in each for c in spot} for each in product(*(MOVERS[x] for x in used))]
    first: set[tuple[str, ...]] = set()
    reached: list[set[tuple[str, ...]]] = []
    for closed in positions:
        live = [(group[a], group[b]) for a, parts, b in ways if closed.issuperset(parts)]
        live = [(start, end) for start, end in live if start != end]
        on: dict[tuple[str, ...], set[str]] = {("P",): {"P"}, ("P2",): {"P2"}}
        for _ in live:
            for start, end in live:
                on.setdefault(end, set()).update(on.get(start, set()))
        reached.append({place for place, supplies in on.items() if len(supplies) > 1})
        behind = {end for start, end in live if start in reached[-1]}
        first |= reached[-1] - behind
    return {place: all(place in each for each in reached) for place in first}


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(25, 1000, 25))]
)
def test_no_two_supplies_that_can_meet_are_silent(tmp_path: Path, first: int) -> None:
    codes = {"supplies-meet", "rows-joined", "two-sources", "bypassed"}
    path = tmp_path / "panel.py"
    met = 0
    for seed in range(first, first + 25):
        rows, ways, used = drawing(seed)
        path.write_text(HEAD + "".join(f"    {row}\n" for row in rows), encoding="utf-8")
        project = ferrule.record(path)
        assert project.findings == [], seed
        built = ferrule.build(project)
        said = [f.message for f in built.findings if f.code in codes]
        joined = {f.code for f in built.errors} & {"two-sources", "rows-joined", "bypassed"}
        for place, always in first_meetings(ways, used).items():
            met += 1
            # When wires alone join the supplies, the error can be at another place, where the
            # build left out one of the wires.
            names = [name.split(",")[0] for name in place]
            named = any(name in text for name in names for text in said)
            assert named or (always and joined), (seed, place, rows)
    assert met > 10
