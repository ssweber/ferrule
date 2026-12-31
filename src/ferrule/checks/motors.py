"""The motor checks: the phases of each motor, and the contactors and overloads against their motors."""

from __future__ import annotations

import math
from dataclasses import replace

from ferrule.checks._common import (
    amps_text,
    at_least,
    by_hand,
    joined,
    rating_at,
    share_note,
    share_text,
    unsettled_text,
)
from ferrule.circuit import poles_of
from ferrule.currents import STAR, WINDING, unsettled
from ferrule.data import overload_max
from ferrule.findings import Finding, Where, finding, site
from ferrule.model import Model
from ferrule.motors import (
    TABLES,
    MotorLoad,
    column,
    contactor_poles,
    motors,
    motors_on,
    setting,
    share,
)
from ferrule.parts import Through
from ferrule.project import DeviceRec, name_order, py_name
from ferrule.quantities import HP, AmpRange, Value, Voltage

OTHERS = "all others"
"""The row of NEC 430.32(A)(1) that covers every motor that the drawing says nothing more about."""

RAISED = ("service factor 1.15 or more", "temperature rise 40 °C or less")
"""The rows of NEC 430.32(A)(1) that allow a higher setting. The hint of the warning names both."""


def motor_phases(model: Model) -> list[Finding]:
    """Note each motor that states `hp=` while its symbol states no phases, at its declaration.

    The build then can't pick the NEC table of the motor's full-load
    current. The note doesn't depend on what protects or switches the motor.
    A motor on DC gets none. A motor whose voltage the build can't tell may
    be a DC motor, so its hint says what to write for one.
    """
    found = []
    for motor in motors(model):
        if not motor.phases_missing:
            continue
        rec = motor.rec
        # The tag alone is not one motor when the device has several, or when it is the host's.
        alone = len(rec.motors) == 1 and (rec.tagged or rec.named_on is None)
        name = motor.text if alone else rec.part_text(motor.part)
        problem = (
            f"The symbol of {name} doesn't state whether the motor has one phase or three, "
            "so the build can't look up its full-load current in the NEC tables."
        )
        hint = 'write symbol="motor_3ph" or symbol="motor_1ph" on ' + rec.symbol_place(motor.part)
        if motor.volts is None:
            hint += ". For a DC motor, state its DC voltage"
        found.append(finding("motor-phases", rec.where, problem=problem, hint=hint, level="info"))
    return found


def contactor_hp(model: Model) -> list[Finding]:
    """Report each contactor whose horsepower rating is below the motors that it switches.

    The rating is a value of horsepower on the contactor's main poles, such
    as `hp=5`. A rating with no voltage, such as `hp=`, is the rating at the
    voltage of the motors. A rating at a voltage, such as `HP(5,
    volts="480vac")` in a device type, counts only when its voltage falls in
    the column of NEC Table 430.250 or 430.248 that each motor's voltage
    falls in. For a DC motor, it counts only when it states the motor's own
    voltage. The contactor carries every motor that it switches, so their
    horsepowers add up. Motors whose current returns through the contactor
    add up only as `Carried.sums` says, and the check judges each sum alone.
    It reports the first error, or else the first warning, or else the first
    note. A motor counts with 1/√3 of its horsepower when each pole feeds one
    winding of it in delta (`motors.share()`).

    The star contactor of a motor counts a third of its horsepower. A rating
    below that is a warning, because the check depends on which contacts
    are closed. When too many contactors are around a motor whose type pairs
    its windings, the build doesn't know whether they put it in delta. It then
    counts the whole motor. A rating below that is a warning when 1/√3 of the
    motor would fit it.

    When the build can't check a contactor that states a rating, the
    contactor gets the note `contactor-unchecked`. That happens when a motor
    that it switches states no `hp=`, or when no rating applies at the
    voltage of every motor.
    """
    found: list[Finding] = []
    driven = motors(model)
    for rec in model.project.devices:
        ratings = _hp_ratings(rec)
        if not (ratings and rec.contactor):
            continue
        poles = contactor_poles(model, rec)
        star = {m.key for m in driven if share(model, poles, m) == STAR}
        each = [
            _judged(
                model,
                rec,
                ratings,
                [
                    (m, share(model, poles, m))
                    for m in sorted(mine, key=lambda m: name_order(m.text))
                ],
            )
            for keys in (*motors_on(model, poles), star)
            if (mine := [m for m in driven if m.key in keys])
        ]
        said = [x for x in each if x is not None]
        found += sorted(said, key=lambda x: ("error", "warning", "info").index(x.level))[:1]
    return found


def _judged(
    model: Model,
    rec: DeviceRec,
    ratings: list[Value],
    switched: list[tuple[MotorLoad, float]],
) -> Finding | None:
    """Return what `contactor_hp` reports when the contactor *rec* switches the motors *switched*.

    With each motor comes the share of its horsepower that counts.
    """
    tag = py_name(rec.tag)
    mine = [m for m, _ in switched]
    unsized = [m for m in mine if m.horsepower is None]
    if unsized:
        first = unsized[0].text
        label = f"{first} states no hp=, so the build did not check the rating of {tag}"
        hint = f"write the horsepower on {first}'s nameplate with hp="
        return _unchecked(ratings[0], label, hint)
    rating = next((r for r in ratings if all(_at_voltage(r, m) for m in mine)), None)
    if rating is None:
        return _off_column(tag, ratings[0], mine)
    assert isinstance(rating.quantity, HP)
    total = sum((m.horsepower or 0) * part for m, part in switched)
    rated = rating.quantity.hp
    if total > rated and not math.isclose(total, rated):
        found = _under(rec, rating, rated, switched, total)
        unsure = [m for m in mine if unsettled(model, m.rec, m.part)]
        least = sum((m.horsepower or 0) * (WINDING if m in unsure else x) for m, x in switched)
        return found if least > rated else _by_hand(found, unsure, tag)
    return None


def _by_hand(found: Finding, unsure: list[MotorLoad], tag: str) -> Finding:
    """Return the error *found* as a warning, because *tag* may feed one winding of each of *unsure*."""
    hint = by_hand(unsettled_text([m.text for m in unsure]), found.hint, f"{tag} never carries")
    return replace(found.hinted(hint), level="warning")


def _hp_ratings(rec: DeviceRec) -> list[Value]:
    """Return each horsepower rating of *rec*'s main poles, in the order that *rec* lists them."""
    poles = {n for n, p in rec.parts.items() if isinstance(p, Through) and not p.contact}
    return [
        v
        for v in rec.values
        if v.kind == "rating" and isinstance(v.quantity, HP) and set(v.parts) <= poles
    ]


def _unchecked(rating: Value, label: str, hint: str) -> Finding:
    """Return the note that the build did not check the contactor whose rating is *rating*."""
    return finding("contactor-unchecked", rating_at(rating, label), hint=hint, level="info")


def _off_column(tag: str, rating: Value, mine: list[MotorLoad]) -> Finding:
    """Return the note for a contactor that states no rating at the voltage of one of its motors."""
    motor = next(m for m in mine if not _at_voltage(rating, m))
    where = (
        None if motor.volts is None or motor.phases is None else column(motor.phases, motor.volts)
    )
    if motor.phases is None or where is None:
        why = f"the build can't tell the column of {motor.text} in the NEC tables, so it"
        if motor.phases_missing:
            why = f"nothing states whether {motor.text} has one phase or three, so the build"
        hint = f"check by hand that {tag} can switch {motor.text}"
        return _unchecked(rating, f"{why} did not check the rating of {tag}", hint)
    heading, _ = where
    label = (
        f"{tag} states no rating at {heading} V, the column of {motor.text} in NEC "
        f"{TABLES[motor.phases]}, so the build did not check the rating of {tag}"
    )
    hint = f"write hp= with the rating of {tag} at {heading} V"
    return _unchecked(rating, label, hint)


def _at_voltage(value: Value, motor: MotorLoad) -> bool:
    """Say whether *rating* applies at the voltage of *motor*.

    A rating with no voltage applies at any. A rating at a voltage applies
    when it falls in the column of the NEC table that the motor's voltage
    falls in. DC has no column, so there it applies only when it states the
    motor's own voltage.
    """
    rating = value.quantity
    if not isinstance(rating, HP):
        return False
    if rating.volts is None:
        return True
    if not isinstance(rating.volts, Voltage) or motor.volts is None:
        return False
    if motor.volts.dc:
        return rating.volts == motor.volts
    if motor.phases is None:
        return False
    mine = column(motor.phases, motor.volts)
    return mine is not None and column(motor.phases, rating.volts) == mine


def _under(
    rec: DeviceRec,
    rating: Value,
    rated: float,
    switched: list[tuple[MotorLoad, float]],
    total: float,
) -> Finding:
    """Return the finding for a contactor rated below the horsepower of the motors that it switches.

    It is an error, or a warning for a star contactor.
    """
    tag = py_name(rec.tag)
    mine = [m for m, _ in switched]
    names = joined([m.text for m in mine])
    inside = any(part < 1 for _, part in switched)
    verb = "count as" if inside else "are"
    # A share is no round number. Rounded down, it would not be over a rating of the same number.
    size = at_least(total) if inside else f"{total:g}"
    which = f"which {verb} {size} hp together"
    if len(mine) == 1:
        which = f"which {'counts as' if inside else 'is'} {size} hp"
    frames = [rating_at(rating, f"rated {rated:g} hp")]
    for m in mine:
        if m.hp is not None:
            frames.append(site(Where(m.hp.file, m.hp.line), f"{m.horsepower:g} hp", "hp="))
    return finding(
        "contactor-hp",
        *frames,
        problem=f"{tag} is rated {rated:g} hp, and it switches {names}, {which}."
        + "".join(f" {share_note(tag, m.text, part)}" for m, part in switched if part < 1),
        hint=f"use a {tag} rated {at_least(total)} hp or more",
        level="warning" if any(part == STAR for _, part in switched) else "error",
    )


def overload_range(model: Model) -> list[Finding]:
    """Report each overload whose range does not suit the nameplate current of the motor that it protects.

    The range is the value that states the currents that the overload can
    be set to, such as `amps=(2.5, 4)`. NEC 430.32(A)(1) bases the setting
    on the motor's nameplate full-load current (FLA), such as `fla=`:

    - A range whose top is below the FLA is `overload-range`, an error. It is
      a warning when the build doesn't know whether the motor is in delta, and
      the range reaches the current of a winding.
    - A range whose bottom is above the percent of the FLA that 430.32(A)(1)
      allows on any motor, 115 %, is `overload-range` too. It is a warning
      up to the highest percent that the section allows, 125 %, because a
      motor with a service factor of 1.15 or more, or a temperature rise of
      40 °C or less, may take it. Above that, it is an error.
    - 430.32(A)(1) covers motors over 1 hp. A motor that states `hp=` of 1
      or less gets only the first check.

    When the motor states no FLA, the overload gets the note
    `overload-unchecked`. An overload that protects more than one motor is
    not checked. When each pole of the overload feeds one winding of a motor in
    delta, the current of a winding counts in place of the FLA. A range whose
    bottom is too high for it is then a warning, because that depends on the
    contacts that are closed. A motor whose current returns through the overload counts
    only when the overload feeds no motor. When the build can't read the
    430.32(A)(1) table from `nec.toml`, it makes only the first check. The
    table must have the rows of `OTHERS` and `RAISED` (`ferrule.data.RULES`).
    """
    found: list[Finding] = []
    driven = motors(model)
    rows = overload_max()
    others = next((percent for motor, percent, _ in rows if motor == OTHERS), None)
    most = max((percent for motor, percent, _ in rows if motor in RAISED), default=None)
    for rec in model.project.devices:
        stated = setting(rec)
        if stated is None or not isinstance(stated.quantity, AmpRange):
            continue
        poles = poles_of(rec, stated.parts)
        fed, *back = motors_on(model, poles)
        keys = fed or set().union(*back)
        mine = [m for m in driven if m.key in keys]
        if len(mine) != 1:
            continue
        (motor,) = mine
        tag = py_name(rec.tag)
        span = stated.quantity
        fla = motor.fla
        if fla is None:
            label = (
                f"{motor.text} states no nameplate current, so the build did not check "
                f"the range of {tag}"
            )
            hint = f"write the full-load current on {motor.text}'s nameplate with fla="
            found.append(
                finding("overload-unchecked", rating_at(stated, label), hint=hint, level="info")
            )
            continue
        nameplate = f"{motor.text}'s nameplate current of {amps_text(fla)}"
        part = share(model, poles, motor)
        if part < 1:
            fla *= part
            nameplate = f"the {at_least(fla)} A in each winding of {motor.text} in delta"
        fix = f"use an overload whose range holds {at_least(fla)} A"
        if span.high < fla and not math.isclose(span.high, fla):
            label = f"{tag} can be set to {amps_text(span.high)} at most, below {nameplate}"
            low = finding("overload-range", rating_at(stated, label), hint=fix)
            unsure = unsettled(model, motor.rec, motor.part) and span.high >= fla * WINDING
            found.append(_by_hand(low, mine, tag) if unsure else low)
            continue
        hp = motor.horsepower
        if hp is not None and (hp < 1 or math.isclose(hp, 1)):
            continue
        if others is None or most is None:
            continue
        low = span.low
        if low < fla * others / 100 or math.isclose(low, fla * others / 100):
            continue
        percent = share_text(low, fla)
        caret = rating_at(stated, f"can't be set below {amps_text(low)}")
        problem = f"{tag} can't be set below {amps_text(low)}. That is {percent} of {nameplate}"
        if low < fla * most / 100 or math.isclose(low, fla * most / 100):
            hint = (
                f"{fix}. NEC 430.32(A)(1) allows {percent} only when {motor.text}'s nameplate "
                "gives a service factor of 1.15 or more, or a temperature rise of 40 °C or less"
            )
            found.append(
                finding("overload-range", caret, problem=f"{problem}.", hint=hint, level="warning")
            )
        else:
            problem += f", and NEC 430.32(A)(1) allows {most:g}% at most."
            level = "warning" if part < 1 else "error"
            found.append(finding("overload-range", caret, problem=problem, hint=fix, level=level))
    return found
