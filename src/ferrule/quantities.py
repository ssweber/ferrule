"""What a load draws and what a part is rated for, as a device type or a drawing states it.

A device type writes a quantity on a part:

    coil  = Load("A1", Return("A2"), draw=VA(sealed=7, inrush=70))
    poles = Through(*POLES, rating=HP(5, volts="480vac"))

A drawing that has no `part=` writes a keyword on the declaration instead,
such as `GasValve("SV1", va=10)`. The type's `takes` says what kind of value
the keyword gives and which part it describes. So `va=10` gives the same
value as `draw=VA(10)` on the coil. A voltage is text, such as "24vac".
The recorder keeps each quantity with the line that states it, as a
`Value`. Nothing here calculates with them.

Each value is checked once, when the recorder takes it in. `number()` is the
only check of a number, and `voltage()` is the only reader of a voltage.
"""

from __future__ import annotations

import math
import numbers
import os
import re
import reprlib
import sys
from collections.abc import Callable
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Literal, TypeVar

from ferrule.findings import Where, site

Kind = Literal["draw", "rating", "volts"]
T = TypeVar("T")


@dataclass(frozen=True)
class Wrong:
    """A value that doesn't parse: the message, the hint, and the text that the caret marks."""

    message: str
    hint: str
    token: str


def accepted(read: T | Wrong, at: Where | None = None) -> T | None:
    """Return *read*. If it is Wrong, report it as `rating-value` and return None.

    While a file records, the finding points at *at*, or at the call that is
    running. Outside a recording, a Wrong raises TypeError.
    """
    if not isinstance(read, Wrong):
        return read
    # context.py imports project.py, which imports parts.py, which imports this module.
    # So the import waits until a mistake needs it.
    from ferrule.context import _active, where

    project = _active.get()
    if project is None:
        raise TypeError(f"{read.message}. Hint: {read.hint}.")
    project.report("rating-value", site(at or where(), read.message, read.token), hint=read.hint)
    return None


class _Short(reprlib.Repr):
    def repr_int(self, x: int, level: int) -> str:
        # Python refuses to turn a whole number of more than 4300 digits into text.
        # On it, 3.11 raises, and 3.13 shows an address that changes from run to run.
        try:
            str(x)
        except ValueError:
            return "<int too long to show>"
        return super().repr_int(x, level)

    def repr_instance(self, x: object, level: int) -> str:
        # When repr() raises, the base class shows an address that changes from run to run.
        try:
            repr(x)
        except Exception:
            return f"<{type(x).__name__}>"
        return super().repr_instance(x, level)


_SHORT = _Short()


def shown(value: object) -> str:
    """Return *value* as short text for a message. This never raises."""
    try:
        return _SHORT.repr(value)
    except Exception:  # a __repr__ in a drawing that raises
        return f"<{type(value).__name__}>"


def number(name: str, given: object, scale: float = 1.0) -> float | Wrong:
    """Return *given* times *scale* as a finite float above 0, or say why it isn't one.

    *scale* converts the unit first, as 0.001 does for milliamps. So the
    check sees the number that is stored.
    """
    problem = "is not a number"
    # Decimal is a number but not a numbers.Real.
    if isinstance(given, numbers.Real | Decimal) and not isinstance(given, bool):
        try:
            written = float(given)
        except OverflowError:
            problem = "is too large"
        except (TypeError, ValueError):
            pass
        else:
            value = written * scale
            if value > 0 and math.isfinite(value):
                return value
            if not math.isfinite(value):
                problem = "is not a finite number"
            else:
                problem = "is too small" if written > 0 else "is not above 0"
    return Wrong(f"{name}={shown(given)} {problem}", f"give {name}= a number above 0", f"{name}=")


@dataclass(frozen=True)
class Quantity:
    """Base for Watts, VA, Amps, HP and Voltage.

    A quantity that you write, such as `VA(sealed=7)`, holds the numbers just
    as you wrote them. `quantity()` checks them and makes a new quantity.
    """


@dataclass(frozen=True)
class Watts(Quantity):
    """What a load draws in watts: `Watts(1.5)`."""

    watts: float


@dataclass(frozen=True)
class VA(Quantity):
    """What an AC load draws in volt-amps: `VA(sealed=7, inrush=70)` for a coil."""

    sealed: float
    inrush: float | None = None


@dataclass(frozen=True)
class Amps(Quantity):
    """A current: what a load draws, or what a part carries.

    `Amps(0.5)` is one current. `Amps(per_point=0.1, per_common=0.6)` is the
    most that each output and each common of a group carries.
    """

    amps: float | None = None
    per_point: float | None = None
    per_common: float | None = None


@dataclass(frozen=True)
class HP(Quantity):
    """Horsepower, at a voltage: a motor's size, or `HP(5, volts="480vac")` on a contactor's poles.

    You write `volts=` as text. The part that takes the HP in reads it as a Voltage.
    """

    hp: float
    volts: Voltage | str | None = None


@dataclass(frozen=True)
class Voltage(Quantity):
    """A voltage or a range of voltages, read from text by `voltage()`.

    "24vac" gives low = high = 24 and ac only. "100..240vac" gives a range.
    "24vac/dc" sets both ac and dc.
    """

    low: float
    high: float
    ac: bool
    dc: bool


_NUMBER = r"\d+(?:\.\d+)?"
_VOLTAGE = re.compile(rf"({_NUMBER})(?:\.\.({_NUMBER}))?(vac/dc|vac|vdc)")
# A number with no unit, or a unit cut short, such as "24" or "24v".
_NO_UNIT = re.compile(rf"({_NUMBER})(?:v[a-z/]*)?")


def voltage(name: str, given: object) -> Voltage | Wrong:
    """Read the text *given*, written as `name=`, as a voltage, or say why it isn't one.

    The text is a number or a range `lo..hi`, then vac, vdc or vac/dc. Case
    and spaces don't matter: "24vac", "24 VAC", "13.8vdc", "100..240vac".
    Anything but a str is not a voltage.
    """
    text = re.sub(r"\s", "", given).lower() if isinstance(given, str) else ""
    found = _VOLTAGE.fullmatch(text)
    if found:
        # The pattern allows only digits and a point, so float() reads each end.
        low, high = (number(name, float(end)) for end in (found[1], found[2] or found[1]))
        if isinstance(low, float) and isinstance(high, float) and low <= high:
            return Voltage(low, high, ac=found[3] != "vdc", dc=found[3] != "vac")
        hint = 'write a voltage above 0, with the low end first, such as "100..240vac"'
    else:
        # Build the hint from the number that was written, as in "24v" or 24.
        written = _NO_UNIT.fullmatch(text or shown(given))
        hint = (
            f'write "{written[1]}vac" or "{written[1]}vdc"'
            if written and len(written[1]) <= 15
            else 'write a voltage such as "24vac" or "24vdc"'
        )
    return Wrong(f"{name}={shown(given)} is not a voltage", hint, f"{name}=")


def quantity(keyword: Kind, given: object, kinds: tuple[type[Quantity], ...]) -> Quantity | Wrong:
    """Read *given*, written as `keyword=` on a part, as one of *kinds*, or say why it isn't one.

    This returns a new quantity, made from the checked numbers and voltage.
    """
    if not isinstance(given, kinds):
        names = [k.__name__ for k in kinds]
        allowed = f"{', '.join(names[:-1])} or {names[-1]}"
        return Wrong(
            f"{keyword}={shown(given)} is not {allowed}",
            f"write {keyword}= as {allowed}",
            f"{keyword}=",
        )
    read: dict[str, object] = {}
    for f in fields(given):
        raw = getattr(given, f.name)
        if raw is not None:
            value = voltage(f.name, raw) if f.name == "volts" else number(f.name, raw)
            if isinstance(value, Wrong):
                return value
            read[f.name] = value
    if not read:
        # Only Amps has no number that must be given.
        return Wrong("Amps() has no current", "write a current, such as Amps(0.5)", "Amps(")
    return type(given)(**read)


# How each number keyword becomes a quantity, and the scale to the quantity's unit.
NUMBERS: dict[str, tuple[Callable[[float], Quantity], float]] = {
    "watts": (Watts, 1.0),
    "va": (VA, 1.0),
    "ma": (Amps, 0.001),
    "hp": (HP, 1.0),
    "fla": (Amps, 1.0),
    "amps": (Amps, 1.0),
}
# `volts=` is the one keyword that is text.
KEYWORDS = (*NUMBERS, "volts")


def parse(name: str, given: object) -> Quantity | Wrong:
    """Read *given* as the quantity of the number keyword *name*, or else as a voltage."""
    if name not in NUMBERS:
        return voltage(name, given)
    make, scale = NUMBERS[name]
    read = number(name, given, scale)
    return read if isinstance(read, Wrong) else make(read)


@dataclass(frozen=True)
class Value:
    """One quantity that a device type or a drawing states, and the line that states it.

    `parts` are the parts that the quantity describes: `("coil",)`, or a
    supply's output pair. A pair lists the high side first, as in
    `("pos", "neg")`.

    `kind` is one of:

    - "draw", what the part draws;
    - "rating", what the part carries or supplies;
    - "volts", the part's voltage, as a Voltage. On an output pair, it is
      the voltage between the two outputs.

    `keyword` is the keyword or the option that wrote the value, such as
    "ma" or "volts_out". It is None for `draw=` and `rating=`. `ma=15`
    gives `Amps(0.015)`, with the keyword "ma".
    """

    parts: tuple[str, ...]
    kind: Kind
    quantity: Quantity
    file: str
    line: int
    keyword: str | None = None


_PARTS_FILE = os.path.normcase(os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts.py"))


def written_at() -> Where:
    """Return the line that declares the part being made, outside parts.py."""
    frame = sys._getframe(1)
    while frame.f_back is not None and (
        os.path.normcase(os.path.abspath(frame.f_code.co_filename)) == _PARTS_FILE
    ):
        frame = frame.f_back
    return Where(frame.f_code.co_filename, frame.f_lineno or 0)
