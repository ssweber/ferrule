"""Find the loads that one position of the contacts turns on together, with the most current.

`at_once()` splits the loads into groups that share no mover, such as the coil of a relay. In each
group it tries the positions of the mover that the most loads need. The loads that are left can
then fall into groups again, as those of thirty relays behind one master relay do.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from functools import cache
from itertools import chain, product
from operator import le

from ferrule.groups import groups
from ferrule.phasors import Share, angle, plain, rank

Throw = tuple[int, frozenset[int]]
"""The number of a mover, and the positions of it that close a pole (`movers.throw_of()`)."""

Throws = frozenset[Throw]
"""A state of some movers: each has one of the positions in its set. No mover is in it twice."""

States = frozenset[Throws]
"""The states that turn a load on. Each one is enough. An empty state means that the load is on."""

POSITIONS = 2**6
"""The most positions that `at_once()` tries for each load on average, and the most states of a load."""

KEPT = 8
"""How many states of a load `fewest()` keeps beside `ROUGH`, for `surely_on()`."""

ROUGH = Throws({(-1, frozenset({0}))})
"""The state that stands for those that `fewest()` left out. A load that needs it may be off."""


def closed_by(need: Throws, throw: Throw) -> bool:
    """Say whether the poles of *throw* are closed in every position that *need* leaves."""
    mover, spots = throw
    return any(x == mover and left <= spots for x, left in need)


def narrow(need: Throws, *throws: Throw) -> Throws | None:
    """Return *need* with the poles of *throws* closed too, or None when no position closes them all."""
    state = dict(need)
    for mover, spots in throws:
        state[mover] = state.get(mover, spots) & spots
        if not state[mover]:
            return None
    return Throws(state.items())


def either(a: Throws, b: Throws) -> Throws:
    """Return what surely holds when *a* or *b* does."""
    if a == b:
        return a
    of = dict(a)
    return Throws((mover, spots | of[mover]) for mover, spots in b if mover in of)


def both(a: Iterable[Throws], b: Iterable[Throws]) -> States:
    """Return each state in which one of *a* and one of *b* hold."""
    each = (narrow(need, *more) for need, more in product(a, b))
    return fewest(x for x in each if x is not None)


def fewest(states: Iterable[Throws]) -> States:
    """Return *states* without the ones that another state makes unnecessary.

    When more than `POSITIONS` are left, return the first `KEPT` of them and `ROUGH`.
    """
    kept: list[Throws] = []
    for state in sorted(states, key=_order):
        if len(kept) > POSITIONS + KEPT:
            break
        if not any(all(closed_by(state, x) for x in each) for each in kept):
            kept.append(state)
    if len(kept) <= POSITIONS and ROUGH not in kept:
        return States(kept)
    return States({ROUGH, *[x for x in kept if x != ROUGH][:KEPT]})


def _order(state: Throws) -> tuple[int, int, list[tuple[int, list[int]]]]:
    """Return the key that sorts states, with those that need the least first."""
    wide = sum(len(spots) for _, spots in state)
    return len(state), -wide, sorted((mover, sorted(spots)) for mover, spots in state)


def at_once(shares: list[Share], states: list[States]) -> tuple[list[list[Share]], list[Share]]:
    """Return the *shares* that are on in each position of the contacts that can give the most current.

    *states* has the states that turn on each of *shares*. A position is left out when another one
    gives at least as much current in each direction. So one is left when all directions are the same.

    The second result holds loads that are surely on together. It is the first position, unless there
    are too many to try (`POSITIONS`). `surely_on()` then finds those loads, and the current of the
    first result is only an upper limit.
    """
    kinds = [frozenset((angle(at), supply) for at, supply in x.ways) for x in shares]
    left, exact = POSITIONS * len(shares), ROUGH.isdisjoint(chain(*chain(*states)))

    def heaviest(found: list[tuple[int, ...]]) -> list[tuple[int, ...]]:
        if len(found) < 2:
            return found
        kept: dict[tuple[int, ...], list[float]] = {}
        for on in sorted(found, key=lambda on: rank(plain([shares[x] for x in on]))):
            # `plain()` rounds the amps, as the sort does.
            amps = [plain([shares[x] for x in on if kinds[x] == y]).amps for y in {*kinds}]
            if not any(all(map(le, amps, more)) for more in kept.values()):
                kept[on] = amps
        return [*kept]

    def split(needs: Iterable[tuple[int, States]]) -> list[tuple[int, ...]]:
        """Return the heaviest positions for the loads of *needs*, each with its states."""
        nonlocal exact
        needs = [x for x in needs if x[1]]
        spots: dict[int, frozenset[int]] = {}
        for mover, each in chain(*chain(*(x for _, x in needs))):
            spots[mover] = spots.get(mover, each) & each
        # A mover with a position in `spots` stands there.
        rest = dict[int, States]()
        for n, each in needs:
            rest[n] = fewest(Throws(x for x in y if not spots[x[0]]) for y in each)
        near = groups((n, -1 - mover) for n, each in rest.items() for mover, _ in chain(*each))
        parts: dict[int, list[tuple[int, States]]] = {}
        for n, each in sorted(rest.items()):
            parts.setdefault(near(n), []).append((n, each))
        found: list[tuple[int, ...]] = [()]
        for part in parts.values():
            more = tried(frozenset(part)) if len(part) > 1 else [(part[0][0],)]
            found = heaviest([a + b for a in found for b in more])
            if len(found) > POSITIONS:
                found, exact = [tuple(sorted({*chain(*found)}))], False
        return found

    @cache
    def tried(group: frozenset[tuple[int, States]]) -> list[tuple[int, ...]]:
        """Return the heaviest positions of one *group*, after a try of each position of one mover."""
        nonlocal left, exact
        if left <= 0:
            exact = False
            return [tuple(sorted(load for load, _ in group))]
        count = Counter(chain(*({mover for mover, _ in chain(*each)} for _, each in group)))
        mover = min(count, key=lambda x: (-count[x], x))
        throws = {x for _, each in group for x in chain(*each) if x[0] == mover}
        found = []
        for spot in sorted({*chain(*(spots for _, spots in throws))}):
            left -= 1
            shut = {x for x in throws if spot not in x[1]}
            after = ((n, States(x - throws for x in each if not x & shut)) for n, each in group)
            found += split(after)
        return heaviest(found)

    found = [[shares[x] for x in sorted(on)] for on in split(enumerate(states))]
    return found, found[0] if exact else surely_on(shares, states)


def surely_on(shares: list[Share], states: list[States]) -> list[Share]:
    """Return *shares* that are on together in one position, with a large current.

    A short search finds the position, so another one may give more. Of a load with many states it
    knows only the `KEPT` ones. It checks that the contacts agree, and not that the position is free
    of a short. *states* is as in `at_once()`.
    """
    real = [sorted((x for x in each if -1 not in dict(x)), key=_order) for each in states]
    heavy = sorted(range(len(shares)), key=lambda x: rank(plain([shares[x]])))
    best: list[int] = []
    for first in heavy:
        on, need = [], Throws()
        for x in [first, *(x for x in heavy if x != first)]:
            more = next((y for state in real[x] if (y := narrow(need, *state)) is not None), None)
            if more is not None:
                on, need = [*on, x], more
        best = max(best, on, key=lambda on: sum(shares[x].amps for x in on))
    return [shares[x] for x in sorted(best)]
