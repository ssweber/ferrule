"""The protection checks: each protective part against its load, and each locked gauge against its protection."""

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
from ferrule.findings import Finding, Level, finding, site
from ferrule.hints import Hint, spread
from ferrule.ids import PinId
from ferrule.phasors import largest
from ferrule.protection import (
    Protection,
    covered_sizes,
    needed_gauge,
    point_gauges,
    protections,
    rating_amps,
    thinnest,
    thinnest_electronic,
)
from ferrule.quantities import Ambiguous, Unusable, Value
from ferrule.resolve import Model, lock_miss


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
    """Report each locked gauge that is too thin for the part that protects its point.

    The checks assume copper wire. NEC 240.4(D) gives the largest rating
    that may protect a copper wire of 18 AWG to 10 AWG. Each part with a
    rating in amps that protects a point gets one finding at most for the
    point, at the first entry that the finding is about:

    - `wire-gauge`, an error, when the part's rating is over the limit of
      an entry's gauge;
    - `gauge-unchecked`, a note, when an entry's gauge is thicker than
      240.4(D) covers, so the build can't check it.

    A gauge thinner than the thinnest control wire of NFPA 79 §12.6 is a
    `thin-gauge` warning at its entry, whatever protects the point. A point
    that no part with a rating protects is not checked against its
    protection. Two entries that set different gauges on one point are a
    `two-gauges` error, and an entry whose pin is on no point is a
    `lock-stale` warning.

    When the build can't read 240.4(D) from the data files, it checks no
    gauge against its protection. When it can't read the thinnest control
    wire, it reports no `thin-gauge`. The `data-file` error reports the
    problem.
    """
    lock = model.lock
    on, stale = point_gauges(model)
    found: list[Finding] = [_stale(model, key) for key in stale]
    guards = protections(model) if covered_sizes() else []
    least = thinnest()
    floor = None if least is None else awg_order(least[0])
    for point, entries in on.items():
        if least is not None and floor is not None:
            found += [_thin(model, k, g, least) for k, g in entries if awg_order(g) > floor]
        key, size = entries[0]
        for other, other_size in entries[1:]:
            if other_size != size:
                found.append(
                    finding(
                        "two-gauges",
                        site(lock.gauge_where(other), token=str(other)),
                        site(lock.gauge_where(key), token=str(key)),
                        problem=f"The lock sets one point to {other_size} AWG and {size} AWG.",
                        hint=f'keep one entry for the point: delete "{other}" or "{key}"',
                    )
                )
        for guard in guards:
            amps = rating_amps(guard)
            rating = guard.rating
            if point not in guard.points or amps is None or rating is None:
                continue
            thin = next(
                (
                    (entry, gauge, row[0])
                    for entry, gauge in entries
                    for row in (protection_max(gauge),)
                    if row is not None and load_level(amps, row[0]) == "error"
                ),
                None,
            )
            unchecked = next(
                (
                    (entry, gauge)
                    for entry, gauge in entries
                    if protection_max(gauge) is None
                    and (floor is None or awg_order(gauge) <= floor)
                ),
                None,
            )
            if thin is not None:
                found.append(_too_thin(model, guard, rating, amps, *thin))
            elif unchecked is not None:
                found.append(_unchecked(model, guard, amps, *unchecked))
    return found


def _too_thin(
    model: Model,
    guard: Protection,
    rating: Value,
    amps: float,
    key: PinId,
    gauge: str,
    limit: float,
) -> Finding:
    """Return the finding for a locked gauge that *guard*'s rating is too large for.

    The hint offers the gauge that the rating needs, when NEC 240.4(D)
    gives one. It offers a smaller rating when 125 % of the load fits under
    the gauge's limit.
    """
    fixes: list[str] = []
    match needed_gauge(amps):
        case str() as needed:
            fixes.append(f'change the entry to "{key}" = "{needed} AWG"')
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
        site(model.lock.gauge_where(key), f"{gauge} AWG", str(key)),
        rating_at(rating, f"{guard.text} is rated {amps_text(amps)}"),
        problem=f"{guard.text} protects {gauge} AWG wire at {amps_text(amps)}, and NEC 240.4(D) "
        f"allows {amps_text(limit)} at most on {gauge} AWG copper.",
        hint=", or ".join(fixes),
    )


def _unchecked(model: Model, guard: Protection, amps: float, key: PinId, gauge: str) -> Finding:
    """Return the note for a locked gauge that NEC 240.4(D) has no limit for, at the entry."""
    sizes = joined(list(covered_sizes()))
    return finding(
        "gauge-unchecked",
        site(model.lock.gauge_where(key), f"{gauge} AWG", str(key)),
        problem=f"{guard.text} protects {gauge} AWG wire at {amps_text(amps)}. The build checks "
        f"a wire against its protection only for {sizes} AWG copper, under NEC 240.4(D), so it "
        "did not check this wire.",
        hint=f"check by hand that {gauge} AWG wire may be protected at {amps_text(amps)}",
        level="info",
    )


def _thin(model: Model, key: PinId, gauge: str, least: tuple[str, str, Source]) -> Finding:
    """Return the warning for a locked gauge thinner than the thinnest control wire, at the entry.

    *least* is the thinnest control wire, as `thinnest()` returns it. The
    build can't tell an electronic I/O circuit, whose wire may be thinner,
    so the hint offers to keep the gauge there.
    """
    floor, section, source = least
    hint = (
        f'change the entry to "{key}" = "{floor} AWG" (NFPA 79 {source.edition} {section}, '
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
        site(model.lock.gauge_where(key), f"{gauge} AWG is thinner than {floor} AWG", str(key)),
        hint=hint,
        level="warning",
    )


def _stale(model: Model, key: PinId) -> Finding:
    """Return the `lock-stale` warning for a gauge entry whose pin is on no point."""
    if key in model.printed:
        what, fix = f"nothing is wired to {key}", "correct the pin"
    else:
        what, fix = lock_miss(model.project, key)
    return finding(
        "lock-stale",
        site(model.lock.gauge_where(key), f"{what}, so the gauge sets no wire", str(key)),
        hint=f'{fix}, or delete the entry "{key}"',
        level="warning",
    )
