"""Ratings and standards numbers, read from the TOML files in this folder.

A data file lists its sources under `[sources]`, each under a short key. A
source has a `publisher`, a `title`, a `page` and the date it was
`retrieved`. It also has either a `url`, or `book = true` and an `edition`.
A book source holds numbers that were entered from a printed copy of a code
book. A source that cites a code also names its `edition`.

Every other table of the file has `columns` and `rows`. One of the columns is
`source`. Each row has one value for each column, and its source is the key
of a source in the same file. There is no default source.

A `ratings` table has the columns part, rating, value, unit and source. The
value is a number, and the unit is a key of UNITS. The unit must fit the
rating's name (`fitting_units`). A `_draw` is in A, mA, W, mW or VA. A
`_volts` is in VDC or VAC, and above 0. An
`_inrush_time` is in s or ms. Any other name with "_max" in it, such as
`output_max_per_point`, is in A or mA. Each part number has its
ratings in one file only, and each rating once. An inrush limit is two rows,
such as `output_inrush_max` and `output_inrush_time`. Neither row may appear
without the other.

A `tolerances` table has the columns kind, minus, plus and source. Minus
and plus are fractions from 0 to 1. Each kind is in one row only.

In any table, an `awg` column holds a wire size as text, such as "18" or
"1/0", and an `hp` column holds a horsepower as text, as a table prints it,
such as "1/2" or "7-1/2". `nec.toml` and `nfpa79.toml` hold the standards
tables that size a wire and its protection. `awg_sizes()`,
`protection_max()` and `standard_ratings()` read them. `motor_current()`,
`motor_columns()` and `overload_max()` read the motor tables of `nec.toml`.

`problems(data)` lists what breaks these rules in one file. `overlaps(data)`
lists the part numbers that are in more than one file. `ratings(part)`
returns the ratings of one part number, whichever file holds them.
`draw_row()`, `volts_row()` and `max_row()` return one row as the quantity
that a calculation reads. `tolerance(kind)` returns the minus and plus of one kind.
"""

from __future__ import annotations

import datetime
import math
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from functools import cache
from importlib.resources import files
from types import MappingProxyType
from typing import Any

from ferrule.quantities import VA, Amps, Voltage, Watts

# Each unit that a rating may have, with its base unit and how many of it make one base unit.
UNITS: dict[str, tuple[str, int]] = {
    "A": ("A", 1),
    "mA": ("A", 1000),
    "s": ("s", 1),
    "ms": ("s", 1000),
    "W": ("W", 1),
    "mW": ("W", 1000),
    "VA": ("VA", 1),
    "VDC": ("VDC", 1),
    "VAC": ("VAC", 1),
}
# The units that a rating may have, by the end of its name or by "_max" in it.
DRAW_UNITS = ("A", "mA", "W", "mW", "VA")
VOLTS_UNITS = ("VDC", "VAC")
MAX_UNITS = ("A", "mA")
TIME_UNITS = ("s", "ms")
SOURCE_FIELDS = ("publisher", "title", "page")
RATING_COLUMNS = ("part", "rating", "value", "unit", "source")
TOLERANCE_COLUMNS = ("kind", "minus", "plus", "source")
INRUSH = ("_inrush_max", "_inrush_time")


@dataclass(frozen=True)
class Source:
    """The page that a row's numbers were read from.

    `retrieved` is a date such as "2026-12-04". `url` is None for a code book.
    `edition` is the edition of the code that the source cites, or None.
    """

    publisher: str
    title: str
    page: str
    retrieved: str
    url: str | None = None
    edition: str | None = None

    @property
    def cite(self) -> str:
        """The source as one line, such as "AutomationDirect, CLICK PLCs, tCLP-97"."""
        title = f"{self.title}, {self.edition} edition" if self.edition else self.title
        return f"{self.publisher}, {title}, {self.page}"


@dataclass(frozen=True)
class Rating:
    """One rating of a part number, such as the most current that one output point carries.

    `value` and `unit` are as the source prints them, such as 150 and "mA".
    """

    name: str
    value: float
    unit: str
    source: Source

    @property
    def base(self) -> float:
        """The value in the base unit: amps for A and mA, seconds for s and ms, watts for W and mW.

        VA, VDC and VAC stay as they are.
        """
        return self.value / UNITS[self.unit][1]

    @property
    def base_unit(self) -> str:
        """The unit of `base`, "A", "s", "W", "VA", "VDC" or "VAC"."""
        return UNITS[self.unit][0]


def fitting_units(name: str) -> tuple[str, ...]:
    """Return the units that a rating called *name* may have.

    A `_draw` takes a current or a power. A `_volts` takes a DC or an AC
    voltage. An `_inrush_time` takes a time.
    Any other name with "_max" in it, such as `output_max_per_point` or
    `output_inrush_max`, takes a current. Any other name may have each unit
    of UNITS.
    """
    if name.endswith("_draw"):
        return DRAW_UNITS
    if name.endswith("_volts"):
        return VOLTS_UNITS
    if name.endswith("_inrush_time"):
        return TIME_UNITS
    if "_max" in name:
        return MAX_UNITS
    return tuple(UNITS)


def problems(data: Mapping[str, Any]) -> list[str]:
    """Return what breaks the rules of a data file in *data*, its parsed TOML, one message each."""
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        return ["the file lists no [sources]"]
    found = [text for key, source in sources.items() for text in _source(key, source)]
    for name, table in data.items():
        if name != "sources":
            found += _table(name, table, sources)
    return found


def _filled(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _source(key: str, source: Any) -> list[str]:
    if not isinstance(source, dict):
        return [f"source {key} is not a table"]
    found = [
        f"source {key} has no {name}" for name in SOURCE_FIELDS if not _filled(source.get(name))
    ]
    retrieved = source.get("retrieved")
    if not isinstance(retrieved, datetime.date) or isinstance(retrieved, datetime.datetime):
        found.append(f"source {key}: write retrieved as a date, such as 2026-12-04")
    book = source.get("book") is True
    if book and "url" in source:
        found.append(f"source {key} has both a url and book = true. Keep one.")
    if not book and not _filled(source.get("url")):
        found.append(f"source {key} has no url. Add one, or book = true for a code book.")
    if (book or "edition" in source) and not _filled(source.get("edition")):
        found.append(f"source {key} has no edition")
    return found


def _table(name: str, table: Any, sources: dict[str, Any]) -> list[str]:
    if not isinstance(table, dict) or "columns" not in table or "rows" not in table:
        return [f"table {name} needs columns and rows"]
    columns, rows = table["columns"], table["rows"]
    if not isinstance(columns, list) or not all(isinstance(c, str) for c in columns):
        return [f"table {name}: write columns as a list of names"]
    if not isinstance(rows, list):
        return [f"table {name}: write rows as a list of rows"]
    if not all(isinstance(row, list) for row in rows):
        return [f"table {name}: write each row as a list of values, in brackets"]
    needed = {"ratings": RATING_COLUMNS, "tolerances": TOLERANCE_COLUMNS}.get(name, ("source",))
    missing = [column for column in needed if column not in columns]
    if missing:
        return [f"table {name} has no {', '.join(missing)} column"]
    found: list[str] = []
    seen: set[tuple[str, str]] = set()
    for n, row in enumerate(rows, 1):
        if len(row) != len(columns):
            found.append(f"row {n} of {name} has {len(row)} values for {len(columns)} columns")
        else:
            values = dict(zip(columns, row, strict=True))
            if not isinstance(values["source"], str) or values["source"] not in sources:
                found.append(f"row {n} of {name} names no source of this file")
            if name == "ratings":
                found += _rating(n, values, seen)
            if name == "tolerances":
                found += _tolerance(n, values, seen)
            if "awg" in values and not _is_awg(values["awg"]):
                found.append(f'row {n} of {name}: write awg as text, such as "18" or "1/0"')
            if "hp" in values and hp_value(values["hp"]) is None:
                found.append(f'row {n} of {name}: write hp as text, such as "1/2" or "7-1/2"')
    if name == "ratings":
        found += _inrush(seen)
    return found


def _tolerance(n: int, values: dict[str, Any], seen: set[tuple[str, str]]) -> list[str]:
    kind = values["kind"]
    if not _filled(kind):
        return [f"row {n} of tolerances needs a kind"]
    found = [
        f"row {n} of tolerances: write {end} of {kind} as a number from 0 to 1"
        for end in ("minus", "plus")
        if not isinstance(values[end], int | float)
        or isinstance(values[end], bool)
        or not 0 <= values[end] <= 1
    ]
    if (kind, "") in seen:
        found.append(f"row {n} of tolerances repeats {kind}")
    seen.add((kind, ""))
    return found


def _rating(n: int, values: dict[str, Any], seen: set[tuple[str, str]]) -> list[str]:
    part, rating, value = values["part"], values["rating"], values["value"]
    if not _filled(part) or not _filled(rating):
        return [f"row {n} of ratings needs a part and a rating"]
    found: list[str] = []
    if not isinstance(value, int | float) or isinstance(value, bool):
        found.append(f"row {n} of ratings: write the value of {rating} as a number")
    elif rating.endswith("_volts") and not 0 < value < float("inf"):
        # A drawing's voltage must be above 0 too (quantities.voltage).
        found.append(f"row {n} of ratings: write {rating} as a voltage above 0")
    unit = values["unit"]
    if not isinstance(unit, str) or unit not in UNITS:
        found.append(f"row {n} of ratings: the unit of {rating} is not one of {', '.join(UNITS)}")
    elif unit not in fitting_units(rating):
        *rest, last = fitting_units(rating)
        fits = f"{', '.join(rest)} or {last}"
        found.append(f"row {n} of ratings: write {rating} in {fits}, not {unit}")
    if (part, rating) in seen:
        found.append(f"row {n} of ratings repeats {rating} of {part}")
    seen.add((part, rating))
    return found


def _inrush(seen: set[tuple[str, str]]) -> list[str]:
    found: list[str] = []
    for part, rating in sorted(seen):
        for this, other in (INRUSH, INRUSH[::-1]):
            if rating.endswith(this):
                pair = rating.removesuffix(this) + other
                if (part, pair) not in seen:
                    found.append(f"{part} has {rating} and no {pair}")
    return found


def overlaps(data: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Return a message for each part number that is in the ratings of more than one file.

    *data* maps each file's name to its parsed TOML. A file that breaks the
    rules is left out, because `problems()` reports it.
    """
    where: dict[str, list[str]] = {}
    for file, parsed in data.items():
        if "ratings" not in parsed or problems(parsed):
            continue
        table = parsed["ratings"]
        at = table["columns"].index("part")
        for part in dict.fromkeys(row[at] for row in table["rows"]):
            where.setdefault(part, []).append(file)
    return [f"part {part} is in {' and '.join(f)}" for part, f in where.items() if len(f) > 1]


def data_files() -> list[str]:
    """Return the name of each data file in this folder, such as "automationdirect"."""
    names = (item.name for item in files(__name__).iterdir())
    return sorted(name.removesuffix(".toml") for name in names if name.endswith(".toml"))


@cache
def _parsed(file: str) -> dict[str, Any]:
    data = tomllib.loads(files(__name__).joinpath(f"{file}.toml").read_text(encoding="utf-8"))
    wrong = problems(data)
    if wrong:
        raise ValueError(f"{file}.toml: " + "; ".join(wrong))
    return data


@cache
def rows(file: str, table: str) -> tuple[MappingProxyType[str, Any], ...]:
    """Return the rows of *table* in data file *file*, such as "automationdirect".

    Each row maps its columns to its values. Its "source" is a Source. Raise
    ValueError when the file breaks the rules of a data file.
    """
    data = _parsed(file)
    sources = {
        key: Source(
            publisher=s["publisher"],
            title=s["title"],
            page=s["page"],
            retrieved=s["retrieved"].isoformat(),
            url=s.get("url"),
            edition=s.get("edition"),
        )
        for key, s in data["sources"].items()
    }
    columns = data[table]["columns"]
    found = []
    for row in data[table]["rows"]:
        values = dict(zip(columns, row, strict=True))
        values["source"] = sources[values["source"]]
        found.append(MappingProxyType(values))
    return tuple(found)


@cache
def _ratings() -> dict[str, tuple[Rating, ...]]:
    names = [file for file in data_files() if "ratings" in _parsed(file)]
    wrong = overlaps({file: _parsed(file) for file in names})
    if wrong:
        raise ValueError("; ".join(wrong))
    found: dict[str, list[Rating]] = {}
    for file in names:
        for row in rows(file, "ratings"):
            rating = Rating(row["rating"], row["value"], row["unit"], row["source"])
            found.setdefault(row["part"], []).append(rating)
    return {part: tuple(each) for part, each in found.items()}


def ratings(part: str) -> tuple[Rating, ...]:
    """Return the ratings of part number *part*, from whichever data file holds them.

    A part with no rows has no ratings. Raise ValueError when a data file
    breaks the rules, or when two files hold the same part number.
    """
    return _ratings().get(part, ())


@dataclass(frozen=True)
class _Typed:
    """The rows that a calculation reads, each as its quantity.

    Each map is keyed by a part number and a rating's name. `maxes` keeps
    each row's source too.
    """

    draws: dict[tuple[str, str], Amps | Watts | VA]
    volts: dict[tuple[str, str], Voltage]
    maxes: dict[tuple[str, str], tuple[Amps, Source]]


@cache
def _typed() -> _Typed:
    """Return each `_draw`, `_volts` and `_max` row as the quantity that a calculation reads.

    A `_draw` row becomes `Amps`, `Watts` or `VA`, a `_volts` row becomes a
    `Voltage`, and a `_max` row becomes `Amps`. `problems()` has already
    checked that each row's unit fits its name.
    """
    typed = _Typed({}, {}, {})
    for part, each in _ratings().items():
        for row in each:
            fits = fitting_units(row.name)
            if fits is DRAW_UNITS:
                kind = {"A": Amps, "W": Watts, "VA": VA}[row.base_unit]
                typed.draws[(part, row.name)] = kind(row.base)
            elif fits is VOLTS_UNITS:
                ac = row.unit == "VAC"
                typed.volts[(part, row.name)] = Voltage(row.base, row.base, ac=ac, dc=not ac)
            elif fits is MAX_UNITS:
                typed.maxes[(part, row.name)] = (Amps(row.base), row.source)
    return typed


def draw_row(part: str, family: str) -> Amps | Watts | VA | None:
    """Return the draw that the row `<family>_draw` of part number *part* states.

    Return None when the part number has no such row. A row in A or mA
    gives `Amps`, a row in W or mW gives `Watts`, and a row in VA gives the
    sealed `VA`.
    """
    return _typed().draws.get((part, f"{family}_draw"))


def volts_row(part: str, family: str) -> Voltage | None:
    """Return the voltage that the row `<family>_volts` of part number *part* states.

    Return None when the part number has no such row. A row in VDC gives a
    DC `Voltage`, and a row in VAC gives an AC one.
    """
    return _typed().volts.get((part, f"{family}_volts"))


def max_row(part: str, name: str) -> tuple[Amps, Source] | None:
    """Return the current that the row *name* of part number *part* states, and its source.

    *name* is a rating with "_max" in it, such as `output_max_per_point`.
    Return None when the part number has no such row.
    """
    return _typed().maxes.get((part, name))


@cache
def tolerance(kind: str) -> tuple[float, float]:
    """Return the minus and plus of *kind*, such as "motor", from the tolerances tables.

    Raise KeyError when no file lists *kind*. Raise ValueError when a data
    file breaks the rules, or when two files list *kind*.
    """
    found = [
        (row["minus"], row["plus"])
        for file in data_files()
        if "tolerances" in _parsed(file)
        for row in rows(file, "tolerances")
        if row["kind"] == kind
    ]
    if not found:
        raise KeyError(f"no data file lists the tolerance {kind}")
    if len(found) > 1:
        raise ValueError(f"tolerance {kind} is in more than one data file")
    return found[0]


def _is_awg(size: object) -> bool:
    """Say whether *size* is a wire size as a data file writes it: "18", or "1/0" to "4/0"."""
    if not isinstance(size, str):
        return False
    if size.endswith("/0"):
        return size[:-2] in ("1", "2", "3", "4")
    return size.isdigit() and not size.startswith("0")


def awg_order(size: str) -> int:
    """Return a key that sorts wire sizes from the thinnest wire to the thickest.

    "30" comes first and "4/0" last. *size* is a size as `_is_awg()` accepts it.
    """
    if size.endswith("/0"):
        return 1 - int(size[:-2])
    return int(size)


@cache
def awg_sizes() -> tuple[str, ...]:
    """Return each wire size that an ampacity table lists, from the thinnest wire to the thickest."""
    found = {
        row["awg"]
        for file in data_files()
        for table in ("ampacity", "ampacity_mi_mtw")
        if table in _parsed(file)
        for row in rows(file, table)
    }
    return tuple(sorted(found, key=awg_order, reverse=True))


@cache
def protection_max(awg: str) -> tuple[float, Source] | None:
    """Return the most that the protection of a copper wire of size *awg* may be rated at.

    The number is in amps, from NEC 240.4(D), with its source. Return None
    when the table has no copper row for *awg*. It covers 18 AWG to 10 AWG.
    """
    for row in rows("nec", "conductor_protection"):
        if row["awg"] == awg and row["metal"] == "copper":
            return float(row["amps"]), row["source"]
    return None


@cache
def minimum_size(circuit: str, run: str) -> tuple[str, str, Source]:
    """Return the smallest wire size for a kind of circuit and run, from NFPA 79 §12.6.

    The result is the size in AWG, the section that sets it, and its source.
    *circuit* and *run* are a row of the table, such as "control" and
    "enclosure". A pair that the table lacks raises KeyError, because the
    caller names a row that the data file must have.
    """
    for row in rows("nfpa79", "minimum_size"):
        if row["circuit"] == circuit and row["run"] == run:
            return row["awg"], row["section"], row["source"]
    raise KeyError(f"nfpa79.toml has no minimum_size row for {circuit} wire in {run}")


def hp_value(text: object) -> Fraction | None:
    """Return the horsepower that *text* writes as a table prints it, or None when it writes none.

    "1/2" gives 1/2, "7-1/2" gives 15/2, and "10" gives 10. A value that is
    not text, or text that is not a horsepower above 0, gives None.
    """
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r"(?:([1-9]\d*)-)?([1-9]\d*)(?:/([1-9]\d*))?", text)
    if match is None or (match[1] is not None and match[3] is None):
        return None
    whole = int(match[1] or 0)
    return whole + Fraction(int(match[2]), int(match[3] or 1))


@cache
def motor_current(phases: int, hp: float, volts: int) -> tuple[float, Source] | None:
    """Return the full-load current of an AC motor of *hp* in the column *volts*, and its source.

    The current is in amps, from NEC Table 430.250 when *phases* is 3 and
    Table 430.248 when it is 1. *volts* is the voltage of a column, such as
    460 (`motor_columns()`). Return None when the table has no current for
    that horsepower in that column.
    """
    for row in rows("nec", "motor_current"):
        if row["phases"] == phases and row["volts"] == volts and _same_hp(row["hp"], hp):
            return float(row["amps"]), row["source"]
    return None


def _same_hp(text: str, hp: float) -> bool:
    """Say whether the horsepower that a table prints as *text* is *hp*, such as "1/3" and 1 / 3."""
    value = hp_value(text)
    return value is not None and math.isclose(float(value), hp)


@cache
def motor_columns(phases: int) -> tuple[tuple[int, float, float, Source], ...]:
    """Return each voltage column of the full-load current table of *phases*, from the lowest.

    Each is the column's voltage, the lowest and the highest rated motor
    voltage that it covers, and its source. The 460 V column of Table
    430.250 covers 440 V to 480 V.
    """
    found = [
        (row["volts"], float(row["from"]), float(row["up_to"]), row["source"])
        for row in rows("nec", "motor_columns")
        if row["phases"] == phases
    ]
    return tuple(sorted(found, key=lambda r: r[0]))


@cache
def overload_max() -> tuple[tuple[str, float, Source], ...]:
    """Return each row of NEC 430.32(A)(1): the motor as the section words it, the percent, and the source.

    The percent is the most that a separate overload device may trip at, or
    be rated at, as a percent of the motor's nameplate full-load current.
    """
    return tuple(
        (row["motor"], float(row["percent"]), row["source"]) for row in rows("nec", "overload_max")
    )


@cache
def standard_ratings() -> tuple[tuple[float, bool, Source], ...]:
    """Return each standard rating of a fuse or a breaker, from the smallest up.

    Each is the rating in amps, whether it is for fuses only, and its source,
    from NEC Table 240.6(A).
    """
    found = [
        (float(row["amps"]), row["fuse_only"], row["source"])
        for row in rows("nec", "standard_ratings")
    ]
    return tuple(sorted(found, key=lambda r: r[0]))
