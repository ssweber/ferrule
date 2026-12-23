"""The protection checks: each protective part against its load, and each `gauge=` against its protection."""

from __future__ import annotations

import math
from typing import assert_never

from ferrule.checks._common import (
    amps_text,
    by_hand,
    doubt_text,
    joined,
    load_level,
    rating_at,
    share_text,
)
from ferrule.data import Source, awg_order, protection_max
from ferrule.details import Gauge
from ferrule.findings import Finding, Level, Where, finding, site
from ferrule.hints import Hint, spread
from ferrule.phasors import largest
from ferrule.protection import (
    Protection,
    covered_sizes,
    needed_gauge,
    protections,
    rating_amps,
    thinnest,
    thinnest_electronic,
)
from ferrule.quantities import Ambiguous, Unusable, Value
from ferrule.resolve import Model
from ferrule.wire_details import Stated, place, settled


def protection_current(model: Model) -> list[Finding]:
    """Report each protective part whose load is over its rating, or over 80 % of it.

    A current above 80 % of the rating is a warning, so the rating is at
    least 1.25 times the load. A current that surely flows is an error when
    it is over the rating. A current that depends on which loads are on, on
    their supplies or on their power factors stays a warning.
    checks/rated.py does the same for its poles. The finding gives the
    largest current of one pole. Its hint gives the largest sure current
    too, when that one makes it an error.

    A part with no stated rating is not checked. A rating that can't be
    given in amps is a `rating-value` error. Two ratings on one part are not
    checked, and the recorder has already reported them.
    """
    found: list[Finding] = []
    for guard in protections(model):
        rating = guard.rating
        match guard.amps:
            case int() | float() as amps if rating is not None:
                if load_level(guard.most, amps) is not None:
                    found.append(_over(guard, rating, amps))
            case Unusable() if rating is not None and isinstance(rating.quantity, Ambiguous):
                pass
            case Unusable(reason=reason) if rating is not None:
                label = f"the build can't check {guard.text}'s rating against its load: {reason}"
                hint = f"state {guard.text}'s rating in amps, such as amps=10"
                found.append(finding("rating-value", rating_at(rating, label), hint=hint))
            case int() | float() | Unusable() | None:
                pass
            case other:
                assert_never(other)
    return found


def _over(guard: Protection, rating: Value, amps: float) -> Finding:
    """Return the finding for a protective part whose load is over 80 % of its rating, at the rating."""
    tag = guard.text
    sure = largest(x.sure for x in guard.carries)
    most = next(x for x in guard.carries if x.most.amps == guard.most)
    is_sure = math.isclose(sure.amps, guard.most)
    current = sure if is_sure else most.most
    level: Level = "error" if load_level(sure.amps, amps) == "error" else "warning"
    label = (
        f"{tag} {'carries' if is_sure else 'may carry'} {amps_text(current.amps)} "
        f"for {joined([x.text for x in current.loads])}, "
    )
    if load_level(current.amps, amps) == "error":
        label += f"over its rating of {amps_text(amps)}"
    else:
        label += f"{share_text(current.amps, amps)} of its rating of {amps_text(amps)}"
    hint = (
        f"use a {tag} rated {amps_text(guard.minimum or 0.0)} or more, "
        f"which is 125% of its load, or move loads off {tag}"
    )
    if not is_sure and level == "error":
        alone = spread([x.code for x in sure.loads], last=" and ")
        hint = Hint(f"{tag} carries {amps_text(sure.amps)} for ", alone, f" alone, so {hint}")
    elif not is_sure:
        hint = by_hand(doubt_text(most.doubt, most.doubtful), hint, f"{tag} never carries")
    return finding("protection-current", rating_at(rating, label), hint=hint, level=level)


def wire_gauge(model: Model) -> list[Finding]:
    """Report each `gauge=` that is too thin for the part that protects its wires.

    The checks assume copper wire. NEC 240.4(D) gives the largest rating
    that may protect a copper wire of 18 AWG to 10 AWG. Each part with a
    rating in amps that protects a wire with a stated gauge gets one finding
    at most for each point and size, at the first place that states the size
    there. A place that states it for several points gets one finding too:

    - `wire-gauge`, an error, when the part's rating is over the limit of
      the gauge;
    - `gauge-unchecked`, a note, when the gauge is thicker than 240.4(D)
      covers, so the build can't check it.

    A gauge thinner than the thinnest control wire of NFPA 79 §12.6 is a
    `thin-gauge` warning, whatever protects the wire. A wire that no part with
    a rating protects is not checked against its protection.

    When the build can't read 240.4(D) from the data files, it checks no
    gauge against its protection. When it can't read the thinnest control
    wire, it reports no `thin-gauge`. The `data-file` error reports the
    problem.
    """
    # The points that each place covers with one size. All the lines of a supply have one place.
    stated: dict[tuple[Where, str], tuple[Stated, set[int]]] = {}
    for wire, said in zip(model.wires, settled(model, "gauge"), strict=True):
        if said is not None:
            stated.setdefault((said.where, str(said.value)), (said, set()))[1].add(wire.point)
    if not stated:
        return []
    guards = protections(model) if covered_sizes() else []
    least = thinnest()
    floor = None if least is None else awg_order(least[0])
    found: list[Finding] = []
    # The points that an earlier finding of the part covers, by the part's place and the size.
    done: dict[tuple[int, str], set[int]] = {}
    for said, on in sorted(stated.values(), key=lambda each: place(each[0])):
        assert isinstance(said.value, Gauge), said
        gauge = said.value.awg
        thin = floor is not None and awg_order(gauge) > floor
        if least is not None and thin:
            found.append(_thin(said, gauge, least))
        limit = protection_max(gauge)
        for index, guard in enumerate(guards):
            amps, rating = rating_amps(guard), guard.rating
            covered = done.setdefault((index, gauge), set())
            points = on.intersection(guard.points) - covered
            if not points or amps is None or rating is None:
                continue
            covered |= points
            if limit is not None and load_level(amps, limit[0]) == "error":
                found.append(_too_thin(guard, rating, amps, said, gauge, limit[0]))
            elif limit is None and not thin:
                found.append(_unchecked(guard, amps, said, gauge))
    return found


def _too_thin(
    guard: Protection, rating: Value, amps: float, said: Stated, gauge: str, limit: float
) -> Finding:
    """Return the finding for a stated gauge that *guard*'s rating is too large for.

    The hint offers the gauge that the rating needs, when NEC 240.4(D)
    gives one. It offers a smaller rating when 125 % of the load fits under
    the gauge's limit.
    """
    fixes: list[str] = []
    match needed_gauge(amps):
        case str() as needed:
            fixes.append(f'write gauge="{needed} AWG"')
        case Unusable():
            pass
        case other:
            assert_never(other)
    if guard.minimum is None or load_level(guard.minimum, limit) != "error":
        fixes.append(f"use a {guard.text} rated {amps_text(limit)} or less")
    if not fixes:
        fixes.append(
            f"move loads off {guard.text}, and use a {guard.text} rated {amps_text(limit)} or less"
        )
    return finding(
        "wire-gauge",
        site(said.where, f"{gauge} AWG", "gauge="),
        rating_at(rating, f"{guard.text} is rated {amps_text(amps)}"),
        problem=f"{guard.text} protects {gauge} AWG wire at {amps_text(amps)}, and NEC 240.4(D) "
        f"allows {amps_text(limit)} at most on {gauge} AWG copper.",
        hint=", or ".join(fixes),
    )


def _unchecked(guard: Protection, amps: float, said: Stated, gauge: str) -> Finding:
    """Return the note for a stated gauge that NEC 240.4(D) has no limit for."""
    sizes = joined(list(covered_sizes()))
    return finding(
        "gauge-unchecked",
        site(said.where, f"{gauge} AWG", "gauge="),
        problem=f"{guard.text} protects {gauge} AWG wire at {amps_text(amps)}. The build checks "
        f"a wire against its protection only for {sizes} AWG copper, under NEC 240.4(D), so it "
        "did not check this wire.",
        hint=f"check by hand that {gauge} AWG wire may be protected at {amps_text(amps)}",
        level="info",
    )


def _thin(said: Stated, gauge: str, least: tuple[str, str, Source]) -> Finding:
    """Return the warning for a stated gauge thinner than the thinnest control wire.

    *least* is the thinnest control wire, as `thinnest()` returns it. The
    build can't tell an electronic I/O circuit, whose wire may be thinner,
    so the hint offers to keep the gauge there.
    """
    floor, section, source = least
    hint = (
        f'write gauge="{floor} AWG" (NFPA 79 {source.edition} {section}, '
        "control wire in an enclosure)"
    )
    electronic = thinnest_electronic()
    if electronic is not None and awg_order(gauge) <= awg_order(electronic[0]):
        smallest, io_section, _ = electronic
        hint += (
            f", or keep {gauge} AWG only on electronic I/O, which {io_section} allows "
            f"down to {smallest} AWG"
        )
    return finding(
        "thin-gauge",
        site(said.where, f"{gauge} AWG is thinner than {floor} AWG", "gauge="),
        hint=hint,
        level="warning",
    )
