"""The note on each part that states no rating: what its load needs."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import replace
from typing import Literal

from ferrule.capacity import LeftOut
from ferrule.checks._common import (
    amps_text,
    at_least,
    joined,
    left_texts,
    pair_text,
    share_note,
)
from ferrule.circuit import poles_of
from ferrule.findings import Finding, finding
from ferrule.hints import Hint, Words, spread
from ferrule.model import Model
from ferrule.motors import (
    TABLES,
    MotorLoad,
    contactor_poles,
    main_poles,
    motors,
    setting,
    share,
)
from ferrule.opened import Carried, by_name, carried_by
from ferrule.parts import Through, replaces
from ferrule.project import DeviceRec, py_name
from ferrule.protection import FACTOR, Protection, protections, standard_rating
from ferrule.quantities import Amps, Unusable, Voltage
from ferrule.totals import SupplyTotal, supply_totals
from ferrule.volts import UNITS, LoadVolts, keywords_for


def rating_missing(model: Model) -> list[Finding]:
    """Note what each part that states no rating needs, at its declaration.

    The parts are each supply output pair, each protective part, each
    contactor and overload that carries a motor. The current of a breaker or
    a fuse comes from the totals that the other checks read. Which loads a
    part carries comes from opened.py. A part that carries nothing has
    no note. A load that the build can't count is named, and the note gives
    no number when it can count none of them.

    The check runs only on a build with no error (`ADVICE`), so a rating
    that the build can't use has its own finding, and no note.
    """
    found = [_supply(model, total) for total in supply_totals(model)]
    found += [_protection(model, x) for x in protections(model) if not _rated(x.rec, (x.part,))]
    for rec in model.project.devices:
        if rec.contactor and not any(_rated(rec, (pole,)) for pole in main_poles(rec)):
            found.append(_contactor(model, rec))
        if setting(rec) is None:
            found.append(_overload(model, rec))
    return [each for each in found if each is not None]


def _rated(rec: DeviceRec, parts: tuple[str, ...]) -> bool:
    """Say whether *rec* states a rating for *parts*, or for one of them."""
    ratings = [v.parts for v in rec.values if v.kind == "rating"]
    return any(replaces(rec.parts, "rating", on, parts) for on in ratings)


def _supply(model: Model, total: SupplyTotal) -> Finding | None:
    """Return the note for a supply output pair, or None when it states a rating or carries nothing."""
    rec, parts, volts = total.pair.rec, total.pair.parts, total.pair.voltage
    left = [x for x in total.left if x.why != "other source"]
    if _rated(rec, parts) or not (total.counted or left):
        return None
    tag = py_name(rec.tag)
    lead = [f"{pair_text(model, total.pair)} states no rating."]
    words = keywords_for(rec, "rating", parts, total.unit, volts)
    keyword, scale = words[0] if words else (None, 1.0)
    unit = total.unit if keyword is None else UNITS[keyword]
    write = _write(rec, keyword, parts)
    if total.total <= 0:
        return _note(rec, lead, left, False, _state_draws(tag, left, total.unit, volts, write))
    lead.append(f"Its loads add up to {amps_text(total.total / scale, unit)}.")
    need = at_least(FACTOR * total.total / scale)
    return _note(rec, lead, left, True, f"pick one rated {need} {unit} or more{write}")


def _protection(model: Model, guard: Protection) -> Finding | None:
    """Return the note for a protective part with no rating, or None when it carries nothing."""
    rec, part = guard.rec, guard.rec.parts[guard.part]
    # Each pole lists a load of its own, so a load on three poles is here once.
    left = {
        (id(x.rec), x.part): x
        for pole in guard.poles
        for x in pole.left
        if x.rec is not rec or x.part != guard.part
    }
    each = [carried_by(model, [pole]) for pole in poles_of(rec, [guard.part])]
    found = Carried(
        by_name(x for pole in each for x in pole.off),
        by_name(x for pole in each for x in pole.unsure),
        by_name(x for pole in each for x in pole.dead),
        by_name(x for pole in each for x in pole.passed),
        any(pole.returns for pole in each),
    )
    found = _settled(guard, found)
    # The test of the poles can't judge a load with no pin to count its draw through.
    judged = {_key(x) for x in (*found.off, *found.unsure, *found.dead, *found.passed)}
    unjudged = [x for x in left.values() if x.load is not None and _key(x.load) not in judged]
    if not (found.off or unjudged or found.unsure or found.dead):
        return None
    protective = [p for p in rec.parts.values() if isinstance(p, Through) and p.protects]
    alone = len(protective) == 1
    subject = guard.text if alone else rec.part_text(guard.part)
    code = rec.code if alone else rec.part_code(guard.part)
    words = keywords_for(rec, "rating", (guard.part,), "A", None)
    keyword, scale = words[0] if words else (None, 1.0)
    write = _write(rec, keyword, (guard.part,))
    lead = [f"{subject} states no rating."]
    opened = subject if len(each) == 1 else f"a pole of {subject}"
    doubts = _doubts(subject, opened, found, found.off)
    driven = [x for x in found.off if _motor(x)]
    if driven:
        known = {(id(m.rec), m.part): m for m in motors(model)}
        names = spread([x.code for x in driven], last=" and ")
        rest = [x.text for x in found.off if not _motor(x)]
        lead.append(f"It feeds {joined([*(x.text for x in driven), *rest])}.")
        lead += doubts
        poles = poles_of(rec, [guard.part])
        for x in driven:
            motor = known.get(_key(x))
            lead.append(_full_load(x, motor))
            if motor is not None and (part_of := share(model, poles, motor)) < 1:
                lead.append(share_note(subject, x.text, part_of, _amps(motor)))
        lead.append("The build sizes no breaker or fuse for a motor.")
        hint = Hint("size ", code, " for ", names, f" by NEC 430.52{write}")
        return _note(rec, lead, unjudged, False, hint)
    if not found.plain:
        if found.off:
            lead.append(f"It is in the circuit of {joined([x.text for x in found.off])}.")
        if found.returns:
            lead.append("Current can return through it, so this note gives no rating.")
        lead += doubts
        told = [x for x in left.values() if x.why == "not told"]
        return _note(rec, lead, told, False, Hint("pick ", code, f" by hand{write}"))
    if guard.minimum is None:
        hint = _state_draws(code, left.values(), "A", None, write)
        return _note(rec, lead, left.values(), False, hint)
    worst = max(guard.poles, key=lambda p: p.amps)
    lead.append(f"It carries {amps_text(worst.amps)} to {joined([x.text for x in worst.counted])}.")
    standard = standard_rating(guard.minimum, isinstance(part, Through) and part.protects == "fuse")
    unit = "A" if keyword is None else UNITS[keyword]
    hint = f"pick one rated {at_least(guard.minimum / scale)} {unit} or more{write}"
    if standard is not None:
        hint += f". The next standard rating is {standard / scale:g} {unit} (NEC Table 240.6(A))"
    return _note(rec, lead, left.values(), True, hint)


def _settled(guard: Protection, found: Carried) -> Carried:
    """Return *found* with each motor that *guard* surely feeds moved from `unsure` to `off`.

    opened.py counts every contact as closed, so the star contactor of a
    motor gives the motor a second path there. currents.py knows which
    contacts never close together. A motor counts here when no pole of
    *guard* that feeds it has a second path beside it (`Carries.alone`).
    """
    alone, doubtful = set(), set()
    for pole in guard.carries:
        keys = {_key(x) for x in pole.alone}
        alone |= keys
        doubtful |= {_key(x) for x in pole.loads} - keys
    sure = [x for x in found.unsure if _motor(x) and _key(x) in alone - doubtful]
    moved = {_key(x) for x in sure}
    left = tuple(x for x in found.unsure if _key(x) not in moved)
    return replace(found, off=by_name([*found.off, *sure]), unsure=left)


def _driven(model: Model, found: Carried) -> tuple[list[MotorLoad], Carried]:
    """Return the motors that a part with the loads *found* is sized for, and its other loads.

    The motors are those that go off when the part opens. A motor that keeps
    its supply is one too when the part may carry no other motor. The
    contactors of a reversing starter are an example.
    """
    known = {(id(m.rec), m.part): m for m in motors(model)}
    every = [x for x in (*found.off, *found.unsure, *found.dead) if _motor(x)]
    sure = found.off if len(every) > 1 else (*found.off, *found.unsure)
    mine = [known[_key(x)] for x in sure if _key(x) in known]
    keys = {_key(m) for m in mine}
    off, unsure = (
        tuple(x for x in loads if _key(x) not in keys) for loads in (found.off, found.unsure)
    )
    return mine, replace(found, off=off, unsure=unsure)


def _contactor(model: Model, rec: DeviceRec) -> Finding | None:
    """Return the note for a contactor, or None when it carries no motor."""
    poles = contactor_poles(model, rec)
    mine, found = _driven(model, carried_by(model, poles))
    parts = {_key(m): share(model, poles, m) for m in mine}
    doubtful = [*found.unsure, *found.dead]
    unknown = any(_motor(x) for x in doubtful)
    if not (mine or unknown):
        return None
    tag = py_name(rec.tag)
    every = joined([m.text for m in mine])
    sized = [m for m in mine if m.horsepower is not None]
    unsized = joined([m.text for m in mine if m.horsepower is None])
    state = "states" if len(mine) - len(sized) == 1 else "state"
    others = joined([x.text for x in found.off])
    also = [f"It switches {others}{' too' if mine else ''}."] if others else []
    also += _doubts(tag, tag, found, [*mine, *found.off])
    takes = any(k == "hp" and kind == "rating" for k, (kind, _) in rec.takes.items())
    write = _write(rec, "hp" if takes else None, main_poles(rec))
    lead = [f"{tag} states no horsepower rating."]
    if not mine:
        return _note(rec, [*lead, *also], [], False, f"pick {tag} by hand{write}")
    if not sized:
        lead.append(f"It switches {every}, which {state} no hp=.")
        hint = f"write the horsepower on {mine[0].text}'s nameplate with hp="
        return _note(rec, [*lead, *also], [], False, hint)
    # Makers rate a contactor for fewer horsepower on one phase than on three.
    for m in sized:
        if m.phases_missing:
            lead.append(f"It switches {every}.")
            lead.append(f"Nothing states whether {m.text} has one phase or three.")
            return _note(rec, [*lead, *also], [], False, f"pick {tag} by hand{write}")
    names = joined([m.text for m in sized])
    kinds: dict[str, list[str]] = {}
    for m in sized:
        kinds.setdefault(_kind(m), []).append(m.text)
    if len(kinds) > 1:
        each = [f"{joined(on)} {'is' if len(on) == 1 else 'are'} {k}" for k, on in kinds.items()]
        lead.append(f"It switches {every}.")
        lead.append(f"{joined(each)}, so their horsepower does not add up.")
        return _note(rec, [*lead, *also], [], False, f"pick {tag} by hand{write}")
    whole = sum(m.horsepower or 0 for m in sized)
    total = sum((m.horsepower or 0) * parts[_key(m)] for m in sized)
    size = f"is {whole:g} hp" if len(sized) == 1 else f"are {whole:g} hp together"
    if unsized:
        lead.append(f"It switches {every}. {names} {size}.")
        lead.append(f"{unsized} {state} no hp=, so the total can be higher.")
    else:
        lead.append(f"It switches {names}, which {size}.")
    lead += [share_note(tag, m.text, part, _amps(m)) for m in sized if (part := parts[_key(m)]) < 1]
    lead += also
    if unknown:
        return _note(rec, lead, [], False, f"pick {tag} by hand{write}")
    if out := by_name([*found.off, *doubtful]):
        lead.append(f"The horsepower does not include {joined([x.text for x in out])}.")
    volts = {m.volts for m in sized}
    one = next(iter(volts)) if len(volts) == 1 else None
    at = f" at {one}" if one is not None else f" at the voltage of {names}"
    if "single-phase" in kinds:
        at = f" for single-phase motors{at}"
    return _note(rec, lead, [], False, f"pick one rated {at_least(total)} hp or more{at}{write}")


def _kind(motor: MotorLoad) -> str:
    """Return the kind of supply that *motor* runs on, which its horsepower rating is for."""
    if motor.volts is None:
        return "on a voltage that the build can't tell"
    if motor.volts.dc:
        return "DC"
    return "single-phase" if motor.phases == 1 else "three-phase"


def _overload(model: Model, rec: DeviceRec) -> Finding | None:
    """Return the note for an overload, or None when it carries no motor or *rec* is not one."""
    ranges = [(k, parts) for k, (kind, parts) in rec.takes.items() if kind == "setting"]
    if not ranges:
        return None
    keyword, parts = ranges[0]
    poles = poles_of(rec, parts)
    mine, found = _driven(model, carried_by(model, poles))
    if not (mine or any(_motor(x) for x in (*found.unsure, *found.dead))):
        return None
    tag = py_name(rec.tag)
    carried = [*mine, *found.off]
    doubts = _doubts(tag, tag, found, carried)
    names = joined([x.text for x in carried])
    write = f"and write its range with {keyword}="
    lead = [f"{tag} states no range."]
    if len(mine) == len(carried) == 1 and not doubts:
        motor = mine[0]
        if motor.fla is not None:
            current = amps_text(motor.fla)
            lead.append(f"It protects {names}, whose nameplate current is {current}.")
            if (part := share(model, poles, motor)) < 1:
                lead.append(share_note(tag, names, part, motor.fla))
            hint = f"pick one whose range holds {at_least(motor.fla * part)} A, {write}"
            return _note(rec, lead, [], False, hint)
        lead.append(f"It protects {names}, which states no nameplate current.")
        if words := motor.current_keywords:
            hint = f"write the full-load current on {names}'s nameplate with {words}"
            return _note(rec, lead, [], False, hint)
    elif carried:
        lead.append(f"It protects {names}.")
    if len(carried) > 1:
        lead.append("The build sizes an overload for one motor only.")
    return _note(rec, [*lead, *doubts], [], False, f"pick {tag} by hand, {write}")


def _doubts(
    subject: str, opened: str, found: Carried, known: Iterable[LoadVolts | MotorLoad]
) -> list[str]:
    """Return a sentence for each reason why *subject* may carry a load, or may not.

    *opened* names what opens: the part, or one pole of it. *known* holds
    the loads that the note already says *subject* carries.
    """
    sure = {_key(x) for x in known}
    said = []
    for loads, live in ((found.unsure, True), (found.dead, False)):
        if not loads:
            continue
        names = joined([x.text for x in loads])
        keep = "keeps" if len(loads) == 1 else "keep"
        why = f"{names} {keep} a supply when {opened} opens, so the build"
        if not live:
            why = f"The build finds no supply across {names}, so it"
        what = f"whether {subject} {'also ' if sure else ''}carries {names}"
        if any(_key(x) in sure for x in loads):
            what = f"what {subject} carries"
        said.append(f"{why} can't tell {what}.")
    return said


def _key(load: LoadVolts | MotorLoad) -> tuple[int, str]:
    """Return what tells the part that *load* is from every other part."""
    return id(load.rec), load.part


def _note(
    rec: DeviceRec, lead: list[str], left: Collection[LeftOut], counted: bool, hint: Words
) -> Finding:
    """Return the note at the declaration of *rec*, with a sentence for each reason in *left*.

    *counted* says whether the note gives a number that the loads in *left*
    could raise.
    """
    effect = "the total can be higher" if counted else "the build can't work out the rating"
    problem = " ".join([*lead, *left_texts(left, effect)])
    return finding("rating-missing", rec.where, problem=problem, hint=hint, level="info")


def _motor(load: LoadVolts) -> bool:
    """Say whether *load* is a motor: its type takes its size as `hp=` or its draw as `fla=`."""
    kind, parts = load.rec.takes.get("fla", (None, ()))
    return load.part in load.rec.motors or (kind == "draw" and load.part in parts)


def _full_load(load: LoadVolts, motor: MotorLoad | None) -> str:
    """Return the text that gives the full-load current of *load*, and where it comes from.

    *motor* is None for a type that takes no `hp=`, which no NEC table covers.
    A motor whose phases are missing gets the reason after its nameplate
    current, because stating them can give the current of the table.
    """
    if motor is not None and motor.phases is not None and isinstance(motor.flc, int | float):
        where = f"in NEC {TABLES[motor.phases]}"
        return f"{load.text}'s full-load current is {amps_text(motor.flc)} {where}."
    if isinstance(load.draw, Amps) and load.draw.amps is not None:
        said = f"{load.text}'s full-load current is {amps_text(load.draw.amps)} on its nameplate."
        if motor is not None and motor.phases_missing and isinstance(motor.flc, Unusable):
            said += f" The build can't tell the current in the NEC tables: {motor.flc.reason}."
        return said
    if motor is not None and isinstance(motor.flc, Unusable):
        return f"The build can't tell {load.text}'s full-load current: {motor.flc.reason}."
    return f"{load.text} states {'' if motor is None else 'no hp= and '}no nameplate current."


def _amps(motor: MotorLoad) -> float | None:
    """Return the nameplate current of *motor*, or else the one of the NEC table, or None."""
    if motor.fla is not None or not isinstance(motor.flc, int | float):
        return motor.fla
    return motor.flc


def _state_draws(
    source: Words,
    left: Iterable[LeftOut],
    unit: Literal["A", "VA"],
    volts: Voltage | None,
    write: str,
) -> Hint:
    """Return the hint for a part whose loads all give no number: state a draw, or else a rating."""
    for x in left:
        if x.load is None or x.why not in ("no draw", "unusable draw"):
            continue
        rec, part, across = x.load.rec, x.load.part, x.load.across
        at = volts if volts is not None or across is None else across.voltage
        if words := [f"{k}=" for k, _ in keywords_for(rec, "draw", (part,), unit, at)]:
            hint = Hint("write what ", x.load.code, f" draws with {' or '.join(words)}")
            stated = next((v for v in rec.values if v.kind == "draw" and part in v.parts), None)
            if stated is None:
                return hint
            return Hint(hint, f", in place of {stated.keyword or 'draw'}=")
    return Hint("pick ", source, f" by hand{write}")


def _write(rec: DeviceRec, keyword: str | None, parts: Iterable[str]) -> str:
    """Return the end of a hint: the keyword that states the rating, or that the type has none."""
    if keyword is None:
        return f". {rec.type} has no keyword for the rating of {joined(list(parts))} alone"
    return f", and write its rating with {keyword}="
