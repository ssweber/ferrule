"""The check of the current through an output or a pole that states a rating in amps."""

from __future__ import annotations

import math
from typing import assert_never

from ferrule.checks._common import amps_text, at_least, joined, rating_at
from ferrule.findings import Finding, finding
from ferrule.hints import Code, Hint, spread
from ferrule.phasors import Sum
from ferrule.project import py_name
from ferrule.quantities import VA, Ambiguous, Unusable
from ferrule.rated import Rated, rated
from ferrule.resolve import Model


def rated_current(model: Model) -> list[Finding]:
    """Report each output and each pole whose loads draw more than its rating, at the rating.

    rated.py lists the parts. An output gets `supply-current`, as a power
    supply does, and a pole gets `pole-current`. A current that surely flows
    is an error. A current that depends on which loads are on, on their
    supplies or on their power factors is a warning. A current of 100 % of
    the rating or less gets no finding, because no source in the repo gives a
    lower limit for these parts.

    A load that states no current adds nothing. When a motor states none and
    the rating has no other finding, it gets an info under the same code.

    A rating that can't be given in amps is a `rating-value` error, as it is
    on a fuse. Two ratings on one part are not checked, and the recorder has
    already reported them.
    """
    found: list[Finding] = []
    for part in rated(model):
        code = "supply-current" if part.supplies else "pole-current"
        match part.amps:
            case int() | float() as amps if _over(part.sure.amps, amps):
                label, fix = _too_much(part, part.sure, amps, "")
                found.append(finding(code, rating_at(part.rating, label), hint=fix))
            case int() | float() as amps if _over(part.most.amps, amps):
                label, fix = _too_much(part, part.most, amps, "may ")
                verb = "supplies" if part.supplies else "carries"
                hint = Hint(
                    _reason(part),
                    f". Check the current by hand. If it is too high, {fix}. "
                    f"If {py_name(part.rec.tag)} never {verb} that much, leave it as it is",
                )
                at = rating_at(part.rating, label)
                found.append(finding(code, at, hint=hint, level="warning"))
            case int() | float():
                if part.unstated:
                    motors = joined([x.text for x in part.unstated])
                    one = len(part.unstated) == 1
                    label = (
                        f"{motors} {'states' if one else 'state'} no nameplate current, so the "
                        f"build did not check the rating of {_text(part)} against {'it' if one else 'them'}"
                    )
                    whose = Hint(part.unstated[0].code, "'s") if one else "each"
                    hint = Hint("write the full-load current on ", whose, " nameplate with fla=")
                    at = rating_at(part.rating, label)
                    found.append(finding(code, at, hint=hint, level="info"))
            case Unusable() if isinstance(part.rating.quantity, Ambiguous):
                pass
            case Unusable(reason=reason):
                label = f"the build can't check {_text(part)}'s rating against its loads: {reason}"
                hint = Hint("state ", _code(part), "'s rating in amps, such as amps=10")
                found.append(finding("rating-value", rating_at(part.rating, label), hint=hint))
            case other:
                assert_never(other)
    return found


def _over(amps: float, rating: float) -> bool:
    """Say whether *amps* is over *rating*, by more than the last bit of a sum."""
    return amps > rating and not math.isclose(amps, rating)


def _text(part: Rated) -> str:
    """Return how a finding names the part: the tag when the device has no other part of its kind."""
    rec = part.rec
    return py_name(rec.tag) if _bare(part) else rec.part_text(part.parts[0])


def _code(part: Rated) -> Code:
    """Return `_text()` in the code of a hint, with the name that the drawing file binds."""
    return part.rec.code if _bare(part) else part.rec.part_code(part.parts[0])


def _bare(part: Rated) -> bool:
    """Say whether the device alone names *part*."""
    rec, name = part.rec, part.parts[0]
    if rec.lender is not None:
        return False
    kind = type(rec.parts[name])
    alone = sum(isinstance(x, kind) for x in rec.parts.values()) == 1
    return len(part.parts) > 1 or alone or rec.parts[name].default


def _too_much(part: Rated, current: Sum, rating: float, may: str) -> tuple[str, str]:
    """Return the message that *current* is over *rating*, and what to do about it."""
    tag, loads = py_name(part.rec.tag), joined([x.text for x in current.loads])
    if part.supplies:
        verb, to = "supply" if may else "supplies", "to"
    else:
        verb, to = "carry" if may else "carries", "for"
    enough = f"{at_least(current.amps)} A"
    if isinstance(part.rating.quantity, VA):
        # The drawing states VA, so the hint asks for VA.
        enough = f"{at_least(part.rating.quantity.sealed * current.amps / rating)} VA"
    return (
        f"{_text(part)} {may}{verb} {amps_text(current.amps)} {to} {loads}, "
        f"over its rating of {amps_text(rating)}",
        f"use a {tag} rated {enough} or more, or move loads off {tag}",
    )


def _reason(part: Rated) -> Hint:
    """Return the sentence that says why the current is unsure."""
    loads = spread([x.code for x in part.doubtful], last=" and ")
    match part.doubt:
        case "no supply":
            return Hint(
                "the build finds no supply across ",
                loads,
                ", because it follows no supply through another load",
            )
        case "other supply":
            return Hint(loads, " can also get power another way")
        case "pins":
            return Hint(
                "no load on all three pins of ",
                part.rec.part_code(part.parts[0]),
                " shows that they are three lines, so the build can't tell the current that the "
                "rating allows",
            )
        case "unknown angles":
            return Hint(
                "the build can't tell the angles between the currents of ",
                loads,
                ", so it adds them in full",
            )
        case "voltages":
            return Hint(
                loads,
                " gets several voltages, so the build can't tell the current in each of its leads",
            )
        case "angles":
            them = "both" if len(part.doubtful) == 2 else "all of them"
            return Hint(
                "the currents of ",
                loads,
                f" are not in phase, and the build assumes one power factor for {them}",
            )
        case "together":
            return Hint("the build can't tell whether ", loads, " are on at the same time")
        case other:
            assert_never(other)
