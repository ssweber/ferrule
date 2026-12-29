"""The checks of what a part class states against the drawing and against other part classes."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import fields
from functools import partial
from typing import Literal

from ferrule.checks._common import amps_text, joined
from ferrule.data import with_tolerances
from ferrule.declare import Cable
from ferrule.findings import Finding, Frame, Where, finding, site
from ferrule.model import Model
from ferrule.parts import replaces
from ferrule.project import DeviceRec, name_order
from ferrule.quantities import HP, VA, Amps, Quantity, TableTolerance, Value, Watts
from ferrule.strips import Strip
from ferrule.volts import Across, current, voltages


def class_names(model: Model) -> dict[str, str]:
    """Map the key of each part class in *model* to the name that a message gives it.

    The name is the class's own name, such as "RS4N_DE". When two part
    classes in two modules share it, each message gives the key, with the
    module, so that the reader can tell which class it means.
    """
    return _short_names(_device_classes(model))


def _device_classes(model: Model) -> set[str]:
    """Return the key of each part class that a device of *model* or one of its values names."""
    devices = model.project.devices
    keys = {rec.part_class for rec in devices}
    keys |= {v.part_class for rec in devices for v in (*rec.values, *rec.ratings)}
    return {key for key in keys if key is not None}


def rating_differs(model: Model) -> list[Finding]:
    """Warn where a declaration states a value that differs from the value of its part class.

    A part class states facts about its part, such as `volts = "24vdc"` or
    `draw=Watts(0.2)` on a coil. A keyword of the
    declaration may state the same kind of value for one of the same
    parts. When it replaces the value of the class (`replaces()`) and the
    two differ, one of them is wrong, so the check warns.

    Two values of one type differ when a number or a flag differs. A draw
    in another unit is compared in amps, at the voltage that the part's
    current counts at (`LoadVolts.counted_at`), with √3 on a three-phase part (`volts.current()`). When the build can't
    give both in amps, the check reports nothing.
    """
    across = {(id(load.rec), load.part): load.counted_at for load in voltages(model).loads}
    names = class_names(model)
    found = []
    for rec in model.project.devices:
        if rec.part_class is None:
            continue
        for value in with_tolerances(rec.values):
            if value.keyword is None or value.part_class is not None:
                continue
            for rating in with_tolerances(rec.ratings):
                if rating.kind != value.kind:
                    continue
                if not replaces(rec.parts, value.kind, value.parts, rating.parts):
                    continue
                if rating.keyword in ("per_point", "per_common"):
                    continue
                shared = next(p for p in rating.parts if p in value.parts)
                load = across.get((id(rec), shared))
                compared = _compared(value.quantity, rating.quantity, load, rec.resistive)
                if compared is not None:
                    found.append(_differs(rec, value, rating, compared, load, names))
    return found


def _compared(
    stated: Quantity, rated: Quantity, load: Across | None, resistive: bool
) -> tuple[float, float] | tuple[()] | None:
    """Return how *stated* and *rated* differ, or None when they are equal or can't be compared.

    Two values of one type are compared field by field. When they differ,
    the result is an empty tuple. Two draws in other units are compared in
    amps across *load*. When they differ, the result holds the two currents.
    """
    if type(stated) is type(rated):
        unequal = any(
            _unequal(getattr(stated, f.name), getattr(rated, f.name)) for f in fields(stated)
        )
        return () if unequal else None
    if not all(isinstance(q, Watts | VA | Amps) for q in (stated, rated)):
        return None
    a, b = current(stated, load, resistive), current(rated, load, resistive)
    if not isinstance(a, float | int) or not isinstance(b, float | int) or _close(a, b):
        return None
    return float(a), float(b)


def _unequal(a: object, b: object) -> bool:
    if isinstance(a, float | int) and isinstance(b, float | int):
        return not _close(a, b)
    return a != b


def _close(a: float, b: float) -> bool:
    """Say whether *a* and *b* agree to 1 part in 1000.

    A drawing may round a value that it converts from another unit, such as
    1202.8 mA for 1000 VA across 480 VAC on three phases. The message gives
    currents to 4 digits, so two values closer than that would read the same.
    """
    return math.isclose(a, b, rel_tol=1e-3)


def _differs(
    rec: DeviceRec,
    value: Value,
    rating: Value,
    compared: tuple[float, float] | tuple[()],
    load: Across | None,
    names: dict[str, str],
) -> Finding:
    keyword = f"{value.keyword}="
    name = names[rating.part_class or ""]
    stated, rated = _text(value.quantity), _text(rating.quantity)
    if compared and load is not None:
        # Two draws in other units are compared in amps, so the message gives each current.
        if not isinstance(value.quantity, Amps):
            stated += f" ({amps_text(compared[0])} at {load.voltage})"
        if not isinstance(rating.quantity, Amps):
            rated += f" ({amps_text(compared[1])} at {load.voltage})"
    parts = joined(list(value.parts))
    label = f"{rec.tag}'s {keyword} gives {stated} for {parts}, but {name} states {rated}"
    hint = (
        f"the build reads the drawing's value; remove {keyword} to use the value of "
        f"{name}, or correct {name} if the part's sheet gives the drawing's value"
    )
    at = site(Where(value.file, value.line), label, keyword)
    label = f"{name} states {_text(rating.quantity)}"
    if rating.keyword is None:
        # A value on a part points at its keyword in the class, such as draw=.
        there = site(Where(rating.file, rating.line), label, f"{rating.kind}=")
    elif (line := rec.facts_at.get(rating.keyword)) is not None:
        # A keyword value points at its name in the class body, such as volts = "24vdc".
        there = site(line, label)
    else:
        # A class name is not an expression, so a frame at the class statement has no
        # caret, and a label there would replace the problem line.
        there = site(Where(rating.file, rating.line))
    return finding("rating-differs", at, there, hint=hint, level="warning")


def _part_site(rec: DeviceRec, label: str) -> Frame:
    """Return the frame at the `part = "..."` line of *rec*'s part class, else at *rec*'s type."""
    line = rec.facts_at.get("part")
    return site(line, label) if line is not None else site(rec.where, label, rec.type)


def _text(quantity: Quantity) -> str:
    """Return *quantity* as a message writes it, such as "0.2 W" or "24 VDC"."""
    match quantity:
        case Watts(watts=watts):
            return f"{watts:g} W"
        case VA(sealed=sealed, inrush=None):
            return f"{sealed:g} VA"
        case VA(sealed=sealed, inrush=inrush):
            return f"{sealed:g} VA sealed, {inrush:g} VA inrush"
        case Amps(amps=amps) if amps is not None:
            return f"{amps:g} A"
        case HP(hp=hp):
            return f"{hp:g} hp"
        case TableTolerance(kind=kind):
            return f'tolerance_of("{kind}")'
        case _:
            return str(quantity)


def part_twice(model: Model) -> list[Finding]:
    """Warn where two part classes state the same part number.

    A part number names one part that you can buy, so one class describes
    it. Two classes may state other ratings or other text for it, and the
    BOM puts both on one line when they are of one kind. A subclass that
    keeps its parent's part number is the same part class, so it is not
    reported. The finding has a site at the `part = "..."` line of each
    class, in the order of the class names. When the line can't be found,
    the site is the first declaration of the class. When the classes are
    of two kinds, such as a device and a terminal, the hint asks for a
    part number for each, because one can't be a subclass of the other.

    A subclass that keeps the part number and writes a rating on a part
    describes that part a second time, so it gets the warning too, once
    for each rating (`_kept`).
    """
    classes = _part_classes(model)
    names = _short_names(
        _device_classes(model) | {key for first in classes.values() for key in first}
    )
    found = []
    for part, first in classes.items():
        if len(first) < 2:
            continue
        keys = sorted(first, key=lambda key: (names[key], key))
        sites = [first[key][1](f"{names[key]} states part number {part}") for key in keys]
        shown = [names[key] for key in keys]
        if len({first[key][0] for key in keys}) == 1:
            hint = (
                f"keep one class for {part}: declare these items with one of "
                f"{joined(shown)}, or make the others subclasses of it that leave out part"
            )
        else:
            # A part class of terminals can't be a subclass of a device's class. One class can't
            # serve both.
            hint = f"give each of {joined(shown)} its own part number, from the part's sheet"
        found.append(finding("part-twice", *sites, hint=hint, level="warning"))
    return found + _kept(model, names)


# What a part class is a part class of: one of these words. Classes of two kinds can't share
# one class, so the hint of `part-twice` differs.
_Kind = Literal["device", "strip", "terminals", "cable"]


def _part_classes(model: Model) -> dict[str, dict[str, tuple[_Kind, Callable[[str], Frame]]]]:
    """Map each part number to the part classes that state it, each with its kind and site maker.

    The classes are those of devices, of strips, of the terminals on a
    strip and of cables. The site maker takes a label and
    returns the frame at the class's `part = "..."` line, or at the first
    declaration that uses the class when that line can't be found.
    """
    classes: dict[str, dict[str, tuple[_Kind, Callable[[str], Frame]]]] = {}

    def add(part: str, key: str, kind: _Kind, at: Callable[[str], Frame]) -> None:
        classes.setdefault(part, {}).setdefault(key, (kind, at))

    for rec in sorted(model.project.devices, key=lambda r: name_order(r.tag)):
        if rec.part is not None and rec.part_class is not None:
            add(rec.part, rec.part_class, "device", partial(_part_site, rec))
    owners: list[Strip | Cable] = [*model.project.strips, *model.project.cables]
    for owner in sorted(owners, key=lambda o: name_order(o.tag)):
        stated = type(owner)._part_line
        kind: _Kind = "strip" if isinstance(owner, Strip) else "cable"
        if stated is not None:
            at = partial(_line_site, stated.part_at, owner, type(owner).__name__)
            add(stated.part, stated.part_class, kind, at)
        if not isinstance(owner, Strip):
            continue
        rated = [*owner._terminal_parts.values(), *(b.part for b in owner._banks)]
        for part in rated:
            if part is not None:
                token = part.part_class.rsplit(".", 1)[-1]
                at = partial(_line_site, part.part_at, owner, token)
                add(part.part, part.part_class, "terminals", at)
    return classes


def _line_site(at: Where | None, owner: Strip | Cable, token: str, label: str) -> Frame:
    """Return the frame at *at*, else at the declaration of *owner* under *token*."""
    return site(at, label) if at is not None else site(owner.where, label, token)


def _short_names(keys: set[str]) -> dict[str, str]:
    """Map each class key to its class name, or to the key when two keys share the name."""
    short = {key: key.rsplit(".", 1)[-1] for key in keys}
    names = list(short.values())
    return {key: key if names.count(name) > 1 else name for key, name in short.items()}


def _kept(model: Model, names: dict[str, str]) -> list[Finding]:
    """Warn at each rating that a subclass which keeps its parent's part number writes on a part.

    The finding has a site at the rating, and one at the `part = "..."`
    line of the part class. Each limit of a `Group` gets a finding of its
    own, which names its keyword, such as `per_point=0.2 A`.
    """
    found = []
    seen: set[tuple[str, int, str, tuple[str, ...], str | None]] = set()
    for rec in sorted(model.project.devices, key=lambda r: name_order(r.tag)):
        # The warning is about where a rating is written, so it reads no data file.
        for rating in rec.ratings:
            key = (rating.file, rating.line, rating.kind, rating.parts, rating.keyword)
            if rating.part_class in (None, rec.part_class) or rec.part_class is None or key in seen:
                continue
            seen.add(key)
            owner, stater = names[rating.part_class or ""], names[rec.part_class]
            stated = _text(rating.quantity)
            if rating.keyword is not None:
                stated = f"{rating.keyword}={stated}"
            label = (
                f"{owner} keeps part number {rec.part} from {stater}, "
                f"but states {stated} for {joined(list(rating.parts))}"
            )
            at = site(Where(rating.file, rating.line), label, f"{rating.keyword or rating.kind}=")
            hint = (
                f"state the rating in {stater}, or give {owner} a part number of its own; "
                f"the build reads the rating of {owner}"
            )
            there = _part_site(rec, f"{stater} states part number {rec.part}")
            found.append(finding("part-twice", at, there, hint=hint, level="warning"))
    return found
