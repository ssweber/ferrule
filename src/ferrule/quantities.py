"""What a load draws and what a part is rated for, as a device type or a drawing states it.

A device type writes a quantity on a part:

    coil  = Load("A1", Return("A2"), draw=VA(sealed=7, inrush=70))
    poles = Through(*POLES, rating=HP(5, volts="480vac"))

A drawing can write a keyword on the declaration instead, such as
`GasValve("SV1", va=10)`. The type's `takes` says what kind of value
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
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Any, Literal, TypeVar

from ferrule.findings import Where, site

# What a file that writes its own device type imports from this module. `ferrule` exports
# tolerance_of, because a declaration may write it as its tolerance=.
__all__ = ["HP", "VA", "Amps", "Watts"]

Kind = Literal[
    "draw", "rating", "inrush", "size", "setting", "range", "ratio", "volts", "tolerance", "signal"
]
T = TypeVar("T")


@dataclass(frozen=True)
class Wrong:
    """A value that doesn't parse: the message, the hint, and the text that the caret marks."""

    message: str
    hint: str
    token: str = ""


@dataclass(frozen=True)
class Unusable:
    """A stated draw or rating that a calculation can't use, and the reason.

    The reason reads after the value's name, such as "watts on AC give no
    current, so state VA or amps".
    """

    reason: str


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
    def repr_set(self, x: set[object], level: int) -> str:
        return super().repr_set(self._ordered(x, level), level)

    def repr_frozenset(self, x: frozenset[object], level: int) -> str:
        return super().repr_frozenset(self._ordered(x, level), level)

    def _ordered(self, x: Iterable[object], level: int) -> Any:
        # The base class sorts only values that Python can compare, such as numbers. The order
        # of other values in a set, such as Locations, changes from run to run.
        return sorted(x, key=lambda each: self.repr1(each, level - 1))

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
            text = repr(x)
        except Exception:
            return f"<{type(x).__name__}>"
        if not re.search(_ADDRESS, text):
            return super().repr_instance(x, level)
        # The base class cuts out the middle of a long text, so the address has to go first.
        text = re.sub(_ADDRESS, "", text)
        half = (self.maxother - 3) // 2
        return text if len(text) <= self.maxother else f"{text[:half]}...{text[-half:]}"


_SHORT = _Short()
# The address in the repr of an object that has no text of its own. It changes from run to run.
_ADDRESS = r" at 0x[0-9A-Fa-f]+"


def shown(value: object) -> str:
    """Return *value* as short text for a message. This never raises."""
    try:
        return _SHORT.repr(value)
    except Exception:  # a __repr__ in a drawing that raises
        return f"<{type(value).__name__}>"


def one_line(value: object) -> str:
    """Return the text of *value*, and `shown()` of a value that is neither text nor a number.

    The text of a device or a strip has a line for each part, so a name that
    a drawing builds from one by mistake would run over several lines.
    """
    return str(value) if isinstance(value, str | int | float) else shown(value)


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
    """A current: what a load draws, or what a part carries, such as `Amps(0.5)`."""

    amps: float | None = None


@dataclass(frozen=True)
class HP(Quantity):
    """Horsepower, at a voltage: a motor's size, or `HP(5, volts="480vac")` on a contactor's poles.

    You write `volts=` as text. The part that takes the HP in reads it as a Voltage.
    """

    hp: float
    volts: Voltage | str | None = None


@dataclass(frozen=True)
class AmpRange(Quantity):
    """The currents that a part can be set to trip at, or those that a sensor measures.

    An overload relay's `amps=(2.5, 4)` is a "setting" in the `takes` of its
    type. A part with one setting, such as `amps=4`, has `low` equal to
    `high`. A current switch's `amps=(0, 50)` is a "range", and its `low`
    can be 0.
    """

    low: float
    high: float

    def __str__(self) -> str:
        """Return the range as a message writes it: "2.5..4 A", or "4 A" for one setting."""
        if self.low == self.high:
            return f"{self.low:g} A"
        return f"{self.low:g}..{self.high:g} A"


@dataclass(frozen=True)
class Ratio(Quantity):
    """The ratio of a current transformer, read from text by `ratio()`: 100 A gives 5 A in "100:5"."""

    primary: float
    secondary: float

    def __str__(self) -> str:
        """Return the ratio as a nameplate prints it: "100:5"."""
        return f"{self.primary:g}:{self.secondary:g}"


@dataclass(frozen=True)
class Ambiguous(Quantity):
    """A draw or a rating that two or more keywords state at once, such as `va=` and `ma=` on one coil.

    The recorder makes it, and reports a `rating-value` finding at the
    declaration, because the build can't tell which value the drawing
    means. It stays a stated value, so no reader falls back to the draw of
    the type or the part class. `volts.normalize()` gives it no number and
    returns `reason`, such as "states two draws, va= and ma=". A drawing
    never writes one.
    """

    keywords: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Voltage(Quantity):
    """One voltage or a range of voltages, read from text by `voltage()`.

    "24vac" gives low = high = 24 and ac only. "100..240vac" gives a range.
    "24vac/dc" sets both ac and dc.
    """

    low: float
    high: float
    ac: bool
    dc: bool

    def __str__(self) -> str:
        """Return the voltage as a message writes it: "24 VAC" or "100..240 VDC"."""
        unit = "VAC/DC" if self.ac and self.dc else "VAC" if self.ac else "VDC"
        if self.low == self.high:
            return f"{self.low:g} {unit}"
        return f"{self.low:g}..{self.high:g} {unit}"


@dataclass(frozen=True)
class Tolerance(Quantity):
    """How far below and above its own voltage a part may run, as fractions of that voltage.

    `Tolerance(0.15, 0.10)` is -15 % and +10 %. `Tolerance(0, 0)` means the
    part is exact.
    """

    minus: float
    plus: float

    def __str__(self) -> str:
        """Return the tolerance as a message writes it: "±10%" or "-15%/+10%"."""
        minus, plus = (f"{round(end * 100, 2):g}%" for end in (self.minus, self.plus))
        return f"±{plus}" if minus == plus else f"-{minus}/+{plus}"


@dataclass(frozen=True)
class TableTolerance(Quantity):
    """The tolerance in the row of `kind`, such as "motor", of a tolerances table in the data files.

    `tolerance_of()` makes one. It holds no number. The build looks the
    number up in the data files (`ferrule.data.with_tolerances()`).
    """

    kind: str


@dataclass(frozen=True)
class UnreadTolerance(Quantity):
    """A `tolerance=` on a declaration that does not read, such as `tolerance=1.5`.

    The recorder reports it as `rating-value` and keeps this in its place,
    so the type's tolerance doesn't stand in for it. The build lists no
    tolerance for the part. The `volts-mismatch` check gives the part the
    widest tolerance that reads. A drawing never writes one.
    """


def tolerance_of(kind: str) -> TableTolerance:
    """Return the tolerance in the row of *kind*, such as "motor", of a tolerances table.

    A type writes it on a part: `Load("T1", "T2", "T3", tolerance=tolerance_of("motor"))`.
    The build looks the number up. A *kind* that is not text gives a `Wrong`,
    and the part or the declaration that states it reports it. Outside a
    recording it raises TypeError.
    """
    if not isinstance(kind, str) or not kind.strip():
        problem = f"tolerance_of({shown(kind)}) names no tolerance"
        hint = 'name the row of a tolerances table in quotes, such as "motor"'
        wrong = Wrong(problem, hint, "tolerance=")
        # context.py imports this module, as in accepted().
        from ferrule.context import recording

        if recording() is None:
            accepted(wrong)
        return wrong  # ty: ignore[invalid-explicit-return]
    return TableTolerance(kind)


def tolerance(name: str, given: object) -> Tolerance | TableTolerance | Wrong:
    """Read *given*, written as `name=`, as a Tolerance, or say why it isn't one.

    A number is the same fraction both ways, so 0.10 is ±10 %. A tuple of
    two is (below, above), so (0.15, 0.10) is -15 % and +10 %. Each
    fraction must be from 0 to 1. A `TableTolerance` from `tolerance_of()`
    is returned as it is, and so is a `Wrong` from it.
    """
    if isinstance(given, TableTolerance | Wrong):
        return given
    pair = given if isinstance(given, tuple) and len(given) == 2 else (given, given)
    ends = []
    for end in pair:
        # number() checks every number, and it refuses 0, so 0 is let through here first.
        zero = isinstance(end, int | float) and not isinstance(end, bool) and end == 0
        read = 0.0 if zero else number(name, end)
        if isinstance(read, Wrong) or read > 1:
            return Wrong(
                f"{name}={shown(given)} is not a tolerance",
                f"write a fraction from 0 to 1, such as {name}=0.10 for ±10%, "
                f"or {name}=(0.15, 0.10) for -15% and +10%",
                f"{name}=",
            )
        ends.append(read)
    return Tolerance(*ends)


@dataclass(frozen=True)
class Signal(Quantity):
    """The range of an analog signal, in mA or in VDC, read from text by `signal()`.

    "4..20ma" gives `Signal(4, 20, "mA")`, and "0..10vdc" gives
    `Signal(0, 10, "VDC")`. An analog input states the range that it
    reads, and a transmitter the range that it puts out.
    """

    low: float
    high: float
    unit: Literal["mA", "VDC"]

    def __str__(self) -> str:
        """Return the signal as a message writes it: "4..20 mA" or "0..10 VDC"."""
        return f"{self.low:g}..{self.high:g} {self.unit}"

    def holds(self, other: Signal) -> bool:
        """Say whether *other* has this signal's unit and lies within its range."""
        return other.unit == self.unit and self.low <= other.low and other.high <= self.high


@dataclass(frozen=True)
class UnreadSignal(Quantity):
    """A `signal=` on a declaration or a part that does not read, such as `signal="0..10v"`.

    The recorder reports it as `rating-value` and keeps this in its place,
    so the build knows that the part states a signal. `reason` is the
    message of that finding. The `signal-mismatch` check reads it as an
    `Unusable` and does not check the part. A drawing never writes one.
    """

    reason: str


_END = r"-?\d+(?:\.\d+)?"
# One number or a range, then any unit, such as "20ma", "0..10v" or "0..10vac".
_SIGNAL = re.compile(rf"({_END})(?:\.\.({_END}))?([a-z/]*)")
# A range written with a dash, such as "4-20ma", as a data sheet often prints it.
_DASHED = re.compile(rf"({_END})-({_END})([a-z/]*)")


def signal(name: str, given: object) -> Signal | Wrong:
    """Read the text *given*, written as `name=`, as an analog signal, or say why it isn't one.

    The text is a range `lo..hi`, then ma or vdc. Case and spaces don't
    matter: "4..20ma", "4..20 mA", "0..10vdc", "-10..10vdc". The low end
    comes first. Anything but a str is not a signal. The hint keeps the
    numbers as written: "0..10v" gets `write "0..10vdc"`, and "4-20ma" gets
    `write "4..20ma"`. A current in amps gets the numbers in mA.
    """
    written = f"{name}={shown(given)}"
    found = _SIGNAL.fullmatch(_text(given)) if isinstance(given, str) else None
    if found is None:
        hint = 'write a range and a unit, such as "4..20ma" or "0..10vdc"'
        dashed = _DASHED.fullmatch(_text(given))
        if dashed is not None:
            # "4-20ma" gets the same range with two dots, or the hint for that text.
            dotted = f"{dashed[1]}..{dashed[2]}{dashed[3]}"
            read = signal(name, dotted)
            hint = f'write "{dotted}"' if isinstance(read, Signal) else read.hint
        return Wrong(f"{written} is not a signal", hint, f"{name}=")
    low, high, unit = found[1], found[2], found[3]
    if high is None:
        return Wrong(
            f"{written} is one value, and a signal is a range",
            'write the range from the low end to the high end, such as "4..20ma" or "0..10vdc"',
            f"{name}=",
        )
    span = f"{low}..{high}"
    if not all(math.isfinite(float(end)) for end in (low, high)):
        return Wrong(
            f"{written} is too large",
            "write each end as a number of usual size, such as 20",
            f"{name}=",
        )
    if unit in ("ma", "vdc"):
        if float(low) < float(high):
            return Signal(float(low), float(high), "mA" if unit == "ma" else "VDC")
        hint = f'write the low end first: "{high}..{low}{unit}"'
        if float(low) == float(high):
            hint = 'write the range from the low end to the high end, such as "4..20ma"'
        return Wrong(f"{written} is not a range", hint, f"{name}=")
    if unit == "v":
        return Wrong(f"{written} is not a signal", f'write "{span}vdc"', f"{name}=")
    if unit == "a":
        # A range below 1 A is a current in amps, so the hint gives it in mA. A larger range,
        # such as "4..20a", is most likely "4..20ma" with the m left out.
        milli = f"{float(low) * 1000:g}..{float(high) * 1000:g}ma"
        hint = f'write "{milli}"' if float(high) < 1 else f'write "{span}ma"'
        return Wrong(f"{written} is not a signal", hint, f"{name}=")
    if unit.startswith("v"):
        return Wrong(
            f"{written} is not a signal, because an analog signal is DC",
            f'write "{span}vdc", or the range in ma for a current',
            f"{name}=",
        )
    return Wrong(f"{written} is not a signal", f'write "{span}ma" or "{span}vdc"', f"{name}=")


@dataclass(frozen=True)
class RailVoltage:
    """The voltage of an incoming line, read from text by `rail_voltage()`.

    `line` is the voltage between two lines. `neutral` is the voltage from
    a line to the neutral. Only a long form gives it, such as "480y/277vac"
    for a three-phase wye or "120/240vac" for split phase. It is None when
    the text gives one voltage, such as "480vac".
    """

    line: Voltage
    neutral: Voltage | None = None


_NUMBER = r"\d+(?:\.\d+)?"

TimeUnit = Literal["ms", "s", "min", "h"]
_TIME_UNITS: dict[str, TimeUnit] = {
    **dict.fromkeys(("ms", "msec", "msecs"), "ms"),
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), "s"),
    **dict.fromkeys(("min", "mins", "minute", "minutes"), "min"),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), "h"),
}
# One number or a range, then any unit. A dial prints its range as "0-30 s".
_TIME = re.compile(rf"({_NUMBER})\s*(?:(?:-|\.\.)\s*({_NUMBER})\s*)?([a-z]*)\.?")


@dataclass(frozen=True)
class Delay(Quantity):
    """The delay of a timed contact, read from text by `delay()`.

    `way` is "on" when the contact moves late after its coil turns on, and
    "off" when it moves back late after the coil turns off. `low` and
    `high` are the time in `unit`. They are equal for a set time, such as
    "30 s", and the ends of the dial for a range, such as "0-30 s". They
    are decimals, so the page prints each digit that the drawing states.
    """

    way: Literal["on", "off"]
    low: Decimal
    high: Decimal
    unit: TimeUnit

    @property
    def seconds(self) -> Decimal:
        """The time in seconds, or the longest one of a range."""
        return self.high * {"ms": Decimal("0.001"), "s": 1, "min": 60, "h": 3600}[self.unit]

    def __str__(self) -> str:
        """Return the delay as a message writes it: "off delay 30 s" or "on delay 0-30 s"."""
        time = f"{self.high:f}" if self.low == self.high else f"{self.low:f}-{self.high:f}"
        return f"{self.way} delay {time} {self.unit}"


def delay(name: str, given: object, way: Literal["on", "off"]) -> Delay | Wrong:
    """Read the text *given*, written as `name=`, as the time of a delay, or say why it isn't one.

    The text is a number or a range, then a unit: "30 s", "0.5 s", "5 min",
    "0-30 s". Case doesn't matter, and "sec" and "30 seconds" read too.
    Spaces matter only inside a number. A range may start at 0, and its low
    end comes first.
    """
    written = f"{name}={shown(given)}"
    text = given.strip().lower() if isinstance(given, str) else ""
    found = _TIME.fullmatch(text or shown(given))
    unit = _TIME_UNITS.get(found[3]) if found else None
    ends = [Decimal(end) for end in (found[1], found[2] or found[1])] if found else []
    if not all(map(math.isfinite, ends)):
        return Wrong(f"{written} is too large", 'write a time such as "30 s"', f"{name}=")
    if found is None or unit is None or not text:
        # A number with no unit, such as 30 or "30", gets the hint in seconds.
        bare = found is not None and not found[3] and len(found[0]) <= 15
        hint = f'write "{found[0]} s"' if found and bare else 'write a time such as "30 s"'
        if not (found and bare and found[2]):
            hint += ' or the range of the dial, such as "0-30 s"'
        return Wrong(f"{written} is not a time", hint, f"{name}=")
    low, high = ends
    if high == 0:
        return Wrong(f"{written} is no delay", "write a time above 0", f"{name}=")
    if low > high:
        turned = f'write the low end first: "{high:f}-{low:f} {unit}"'
        return Wrong(f"{written} counts down", turned, f"{name}=")
    return Delay(way, low, high, unit)


_VOLTAGE = re.compile(rf"({_NUMBER})(?:\.\.({_NUMBER}))?(vac/dc|vac|vdc)")
# A three-phase wye: line to line, then line to neutral.
_WYE = re.compile(rf"({_NUMBER})y/({_NUMBER})vac")
# Two numbers with a slash: a wye in either order, or split phase, such as "120/240vac".
_SPLIT = re.compile(rf"({_NUMBER})/({_NUMBER})vac")
# A number with no unit, or a unit cut short, such as "24" or "24v".
_NO_UNIT = re.compile(rf"({_NUMBER})(?:v[a-z/]*)?")


def _text(given: object) -> str:
    """Return *given* without spaces and in lower case, or "" when it is not a str."""
    return re.sub(r"\s", "", given).lower() if isinstance(given, str) else ""


def voltage(name: str, given: object) -> Voltage | Wrong:
    """Read the text *given*, written as `name=`, as a voltage, or say why it isn't one.

    The text is a number or a range `lo..hi`, then vac, vdc or vac/dc. Case
    and spaces don't matter: "24vac", "24 VAC", "13.8vdc", "100..240vac".
    Anything but a str is not a voltage. A long form, such as "480y/277vac",
    gives two voltages, and only a rail accepts it (`rail_voltage()`).
    """
    text = _text(given)
    if two := _WYE.fullmatch(text) or _SPLIT.fullmatch(text):
        # In every long form, the higher number is between lines and the lower one to neutral.
        line, to_neutral = sorted((two[1], two[2]), key=float, reverse=True)
        return Wrong(
            f"{name}={shown(given)} gives a line and a neutral voltage, and only a rail has both",
            f'write the one voltage that the part is built for: "{line}vac" between lines, '
            f'or "{to_neutral}vac" from a line to neutral',
            f"{name}=",
        )
    found = _VOLTAGE.fullmatch(text)
    if found:
        # The pattern allows only digits and a point, so float() reads each end.
        low, high = (number(name, float(end)) for end in (found[1], found[2] or found[1]))
        if isinstance(low, float) and isinstance(high, float):
            if low <= high:
                return Voltage(low, high, ac=found[3] != "vdc", dc=found[3] != "vac")
            hint = f'write the low end first: "{high:g}..{low:g}{found[3]}"'
        else:
            hint = "write each voltage above 0"
    else:
        # Build the hint from the number that was written, as in "24v" or 24.
        written = _NO_UNIT.fullmatch(text or shown(given))
        hint = (
            f'write "{written[1]}vac" or "{written[1]}vdc"'
            if written and len(written[1]) <= 15
            else 'write a voltage such as "24vac" or "24vdc"'
        )
    return Wrong(f"{name}={shown(given)} is not a voltage", hint, f"{name}=")


def rail_voltage(name: str, given: object) -> RailVoltage | Wrong:
    """Read the text *given*, written as a rail's `name=`, or say why it isn't a voltage.

    A rail accepts every form that `voltage()` reads. It also accepts long
    forms that give the voltage from a line to the neutral too:

    - "480y/277vac" is a three-phase wye: 480 V between lines, 277 V to
      neutral. 277 × √3 must be within 1% of 480.
    - Two numbers with a slash that are √3 apart, within 1%, are a wye in
      either order: "480/277vac" and "277/480vac" both mean "480y/277vac".
    - "120/240vac" is split phase: the lower number first, and the higher
      one double it, within 1%.

    "240/120vac" is an error, because drawings write a high-leg delta that
    way. So is any other pair of numbers. "347y/600vac" is an error too,
    and its hint swaps the two numbers.

    Each hint gives only forms that keep the numbers as written. So
    following a hint gives the right voltage, or no voltage to neutral.
    """
    text = _text(given)
    wye, split = _WYE.fullmatch(text), _SPLIT.fullmatch(text)
    found = wye or split
    if found is None:
        read = voltage(name, given)
        return read if isinstance(read, Wrong) else RailVoltage(read)
    written = f"{name}={shown(given)}"
    first, second = float(found[1]), float(found[2])
    if not all(isinstance(number(name, n), float) for n in (first, second)):
        return Wrong(f"{written} is not a voltage", "write each voltage above 0", f"{name}=")
    high, low = max(first, second), min(first, second)
    root3 = math.sqrt(3)
    # Each choice keeps one of the written numbers, so the user picks the one the supply has.
    from_line = f"{high:g}y/{high / root3:.0f}vac"
    from_neutral = f"{low * root3:.0f}y/{low:g}vac"
    # If both choices round to the same text, the hint gives it once.
    wyes = (
        f'write "{from_line}"'
        if from_line == from_neutral
        else f'write "{from_line}" if the lines are {high:g} V apart, '
        f'or "{from_neutral}" if each line is {low:g} V to neutral'
    )
    agree = abs(low * root3 - high) <= 0.01 * high
    if wye:
        if abs(second * root3 - first) <= 0.01 * first:
            return RailVoltage(_ac(first), _ac(second))
        message = f"{second:g} V times √3 is {second * root3:.0f} V, not {first:g} V"
        # "347y/600vac" agrees in the other order. Swapping keeps both written numbers.
        swap = f'write "{high:g}y/{low:g}vac"'
        return Wrong(f"{written} does not agree: {message}", swap if agree else wyes, f"{name}=")
    if agree:
        return RailVoltage(_ac(high), _ac(low))
    if abs(low * 2 - high) <= 0.01 * high:
        if first < second:
            return RailVoltage(_ac(high), _ac(low))
        return Wrong(
            f"{written} puts the higher voltage first, which is how drawings write a high-leg delta",
            f'a high-leg delta isn\'t supported yet; write "{high:g}vac" and declare no '
            f'neutral, or "{low:g}/{high:g}vac" only if this is split phase',
            f"{name}=",
        )
    # Within 10% of √3 apart, the hint offers the wyes that fit.
    close = abs(low * root3 - high) <= 0.1 * high
    other = (
        f'write "{high:g}vac" and declare no neutral, or write the two voltages that '
        "the supply's nameplate gives"
    )
    return Wrong(
        f"{written} is neither a wye nor split phase: {high:g} V is not {low:g} V "
        "times √3 or times 2",
        wyes if close else other,
        f"{name}=",
    )


def supply_voltage(given: object, lines: int, neutral: bool) -> RailVoltage | Wrong:
    """Read the `volts=` of a supply with *lines* lines, or say why it doesn't fit the supply.

    *given* reads as `rail_voltage()` reads it. *neutral* is True when the
    supply has a neutral. These are errors too:

    - "vac/dc" or a range, such as "100..240vac", because a supply gives
      one voltage;
    - a short form, such as "208vac", with a neutral and two or more AC
      lines, because it doesn't give the voltage from a line to the
      neutral. The hint works out a wye from the written number, and split
      phase when there are two lines.
    - split phase, such as "120/240vac", on three lines or more. Drawings
      write a high-leg delta that way, and the build doesn't support one yet.
    """
    read = rail_voltage("volts", given)
    if isinstance(read, Wrong):
        return read
    line, written = read.line, f"volts={shown(given)}"
    if line.ac and line.dc:
        return Wrong(
            f"{written} gives AC and DC, and a supply gives one of them",
            f'write "{line.high:g}vac" or "{line.high:g}vdc"',
            "volts=",
        )
    if line.low != line.high:
        unit = "vac" if line.ac else "vdc"
        return Wrong(
            f"{written} is a range, and a supply gives one voltage",
            f'write the voltage that the supply gives, such as "{line.high:g}{unit}"',
            "volts=",
        )
    volts = line.low
    if neutral and lines >= 2 and line.ac and read.neutral is None:
        wye = wye_text(volts)
        hint = (
            f'write "{wye}" for a wye, or "{volts / 2:g}/{volts:g}vac" for split phase'
            if lines == 2
            else f'write "{wye}"'
        )
        message = f"{written} doesn't give the voltage from a line to the neutral"
        return Wrong(message, hint, "volts=")
    split = read.neutral is not None and abs(read.neutral.low * 2 - volts) <= 0.01 * volts
    if split and lines >= 3:
        return Wrong(
            f"{written} is split phase, which has two lines, not {lines}",
            f'a high-leg delta isn\'t supported yet; write "{volts:g}vac" and declare no neutral',
            "volts=",
        )
    return read


def wye_text(line: float) -> str:
    """Return the wye form for *line* volts between lines, such as "208y/120vac".

    The voltage to neutral has as few decimals as `rail_voltage()` needs to
    accept it: 24 V between lines gives "24y/13.9vac".
    """
    to_neutral = line / math.sqrt(3)
    for places in range(6):
        rounded = round(to_neutral, places)
        if abs(rounded * math.sqrt(3) - line) <= 0.01 * line:
            return f"{line:g}y/{rounded:g}vac"
    return f"{line:g}y/{to_neutral:g}vac"


def _ac(volts: float) -> Voltage:
    """Return one AC voltage of *volts*."""
    return Voltage(volts, volts, ac=True, dc=False)


def quantity(keyword: str, given: object, kinds: tuple[type[Quantity], ...]) -> Quantity | Wrong:
    """Read *given*, written as `keyword=` on a part, as one of *kinds*, or say why it isn't one.

    This returns a new quantity, made from the checked numbers and voltage.
    """
    if not isinstance(given, kinds):
        names = [k.__name__ for k in kinds]
        allowed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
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
    "inrush_va": (VA, 1.0),
    "ma": (Amps, 0.001),
    "hp": (HP, 1.0),
    "fla": (Amps, 1.0),
    "amps": (Amps, 1.0),
}
# `volts=` is the one keyword that is text.
KEYWORDS = (*NUMBERS, "volts")


def amp_range(name: str, given: object, *, measured: bool = False) -> AmpRange | Wrong:
    """Read *given*, written as `name=`, as the currents that a part can be set to, or say why it isn't one.

    A tuple of two currents in amps, such as `(2.5, 4)`, gives a range, lower
    current first. One current, such as `4`, gives a part with one setting.
    With *measured*, they are the currents that a sensor measures. The lowest
    can then be 0, and one current is no range.
    """
    hint = f"write {name}= as one current, such as {name}=4, or two, such as {name}=(2.5, 4)"
    if measured:
        hint = f"write the lowest and the highest current in amps, such as {name}=(0, 50)"
    if isinstance(given, tuple) and len(given) == 2:
        zero = measured and type(given[0]) in (int, float) and given[0] == 0
        low, high = 0.0 if zero else number(name, given[0]), number(name, given[1])
        if isinstance(low, Wrong) or isinstance(high, Wrong):
            need = "a first number of 0 or more and a second one" if measured else "two numbers"
            return Wrong(f"{name}={shown(given)} needs {need} above 0", hint, f"{name}=")
        if low > high:
            return Wrong(
                f"{name}={shown(given)} gives the higher current first",
                f"write the lower current first: {name}=({high:g}, {low:g})",
                f"{name}=",
            )
        return AmpRange(low, high)
    if measured or isinstance(given, tuple | list):
        need = "a tuple of two currents" if measured else "one current or a tuple of two"
        return Wrong(f"{name}={shown(given)} is not {need}", hint, f"{name}=")
    one = number(name, given)
    if isinstance(one, Wrong):
        return Wrong(one.message, hint, one.token)
    return AmpRange(one, one)


_RATIO = re.compile(rf"({_NUMBER}):({_NUMBER})a?")


def ratio(name: str, given: object) -> Ratio | Wrong:
    """Read the text *given*, written as `name=`, as the ratio of a current transformer, or say why it isn't one.

    The text is the primary current and the secondary current in amps, such
    as "100:5". Spaces don't matter.
    """
    if found := _RATIO.fullmatch(_text(given)):
        primary, secondary = (number(name, float(text)) for text in found.groups())
        if isinstance(primary, float) and isinstance(secondary, float):
            return Ratio(primary, secondary)
    hint = 'write the primary and the secondary current in amps, such as "100:5"'
    return Wrong(f"{name}={shown(given)} is not a ratio", hint, f"{name}=")


def parse(name: str, given: object, kind: Kind | None = None) -> Quantity | Wrong:
    """Read *given* as the quantity of the number keyword *name*, or else as a voltage.

    A keyword that the type takes as a "setting" or a "range" reads as an
    `AmpRange`. An option that it takes as a "ratio" reads as a `Ratio`, and
    one that it takes as a "signal" reads as a `Signal`.
    """
    if kind in ("setting", "range"):
        return amp_range(name, given, measured=kind == "range")
    if kind == "ratio":
        return ratio(name, given)
    if kind == "signal":
        return signal(name, given)
    if name not in NUMBERS:
        return voltage(name, given)
    make, scale = NUMBERS[name]
    read = number(name, given, scale)
    return read if isinstance(read, Wrong) else make(read)


@dataclass(frozen=True)
class Value:
    """One quantity that a device type or a drawing states, and the line that states it.

    `parts` are the parts that the quantity describes: `("coil",)`, or a
    supply's output pair. A pair keeps the order that the type writes, as in
    `("pos", "neg")`.

    `kind` is one of:

    - "draw", what the part draws;
    - "rating", what the part carries or supplies;
    - "inrush", the volt-amps that a supply's output pair can give for a
      moment, such as a transformer's `inrush_va=`;
    - "size", how big the part is, such as a motor's `hp=`. No total
      counts it;
    - "setting", the currents that the part can be set to trip at, as an
      AmpRange, such as an overload relay's `amps=(2.5, 4)`;
    - "range", the currents that a sensor measures in its window, as an
      AmpRange, such as a current switch's `amps=(0, 50)`;
    - "ratio", the ratio of a current transformer, as a Ratio;
    - "volts", the part's voltage, as a Voltage. On an output pair, it is
      the voltage between the two outputs.
    - "tolerance", how far the part may run from its own voltage, as a
      Tolerance. The recorder keeps a `TableTolerance` as it is, and the
      build looks its number up. A `tolerance=` that does not read is an
      `UnreadTolerance`.
    - "signal", the analog signal that an input reads or an output puts
      out, as a Signal. A `signal=` that does not read is an
      `UnreadSignal`.

    `keyword` is the keyword or the option that wrote the value, such as
    "ma" or "volts_out". It is None for `draw=` and `rating=`. `ma=15`
    gives `Amps(0.015)`, with the keyword "ma". A group's limits have the
    keyword "per_point" or "per_common".

    `part_class` is the key of the part class that states the value, its
    module and its qualified name, such as
    "ferrule.hardware.automationdirect.RS4N_DE" for `volts = "24vdc"` in
    the body of `RS4N_DE`. It is None for a value
    that the declaration states, and for one that a type with no part
    number states.
    """

    parts: tuple[str, ...]
    kind: Kind
    quantity: Quantity
    file: str
    line: int
    keyword: str | None = None
    part_class: str | None = None


_PARTS_FILE = os.path.normcase(os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts.py"))


def written_at() -> Where:
    """Return the line that declares the part being made, outside parts.py."""
    frame = sys._getframe(1)
    while frame.f_back is not None and (
        os.path.normcase(os.path.abspath(frame.f_code.co_filename)) == _PARTS_FILE
    ):
        frame = frame.f_back
    return Where(frame.f_code.co_filename, frame.f_lineno or 0)
