"""Standards numbers and tolerances, read from the TOML files in this folder.

A part's ratings are not here. Its part class states them (decisions #210).

A data file lists its sources under `[sources]`, each under a short key. A
source has a `publisher`, a `title`, a `page` and the date it was
`retrieved`. It also has either a `url`, or `book = true` and an `edition`.
A book source holds numbers that were entered from a printed copy of a code
book. A source that cites a code also names its `edition`.

Every other table of the file has `columns` and `rows`. One of the columns is
`source`. Each row has one value for each column, and its source is the key
of a source in the same file. There is no default source.

A `tolerances` table has the columns kind, minus, plus and source. Minus
and plus are fractions from 0 to 1. Each kind is in one row only.

In any table, an `awg` column holds a wire size as text, such as "18" or
"1/0", and an `hp` column holds a horsepower as text, as a table prints it,
such as "1/2" or "7-1/2". A column named in `NUMBERS`, such as `amps`, holds
a number. Each table that ferrule reads has the columns that `COLUMNS` lists
for it. `nec.toml` and `nfpa79.toml` hold the standards tables that size a
wire and its protection. `awg_sizes()`, `protection_max()` and
`standard_ratings()` read them. `motor_current()`, `motor_columns()` and
`overload_max()` read the motor tables of `nec.toml`.

`problems(data)` lists what breaks these rules in one file. `tolerance(kind)`
returns the minus and plus of one kind.

A run never stops on a data file that breaks the rules. `data_problems()`
lists each problem of each file that ferrule reads, and the build reports
each table that has one as a `data-file` error (checks/data.py). The
readers then treat a table with a problem as missing. They do the same
with each table whose rows cite a source with a problem. When the whole
file has a problem, such as text that is not TOML, they treat every table
of the file as missing. A reader of a missing table returns what it
returns for a row that the table lacks.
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
from importlib.resources.abc import Traversable
from types import MappingProxyType
from typing import Any

FOLDER: Traversable = files(__name__)
"""The folder that the data files are read from. A test points it at a copy."""

SOURCE_FIELDS = ("publisher", "title", "page")

# The columns that ferrule reads from each table, by the table's name. Every
# table also has a source column.
COLUMNS = {
    "ampacity": ("awg",),
    "ampacity_mi_mtw": ("awg",),
    "conductor_protection": ("awg", "metal", "amps"),
    "extents": ("font", "ascent", "descent"),
    "minimum_size": ("circuit", "run", "awg", "section"),
    "motor_columns": ("phases", "volts", "from", "up_to"),
    "motor_current": ("phases", "hp", "volts", "amps"),
    "overload_max": ("motor", "percent"),
    "standard_ratings": ("amps", "fuse_only"),
    "stems": ("font", "stem", "em"),
    "tolerances": ("kind", "minus", "plus"),
    "widths": ("char", "regular", "bold"),
}

# The tables that ferrule reads, by the name of their file. A file or a table
# that is not here is still read, and checked against the rules.
TABLES = {
    "helvetica": ("widths", "extents"),
    "nec": (
        "ampacity",
        "ampacity_mi_mtw",
        "conductor_protection",
        "standard_ratings",
        "motor_current",
        "motor_columns",
        "overload_max",
    ),
    "nfpa79": ("ampacity", "minimum_size"),
    "stems": ("stems",),
    "tolerances": ("tolerances",),
}

# The columns that hold a number in any table.
NUMBERS = (
    "amps",
    "percent",
    "from",
    "up_to",
    "volts",
    "phases",
    "regular",
    "bold",
    "ascent",
    "descent",
    "stem",
    "em",
)

# The tables that list wire sizes, as (file, table).
AMPACITY = (("nec", "ampacity"), ("nec", "ampacity_mi_mtw"), ("nfpa79", "ampacity"))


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
        """The source as one line, such as "Schneider Electric, What is ..., FAQ FA101358"."""
        title = f"{self.title}, {self.edition} edition" if self.edition else self.title
        return f"{self.publisher}, {title}, {self.page}"


@dataclass(frozen=True)
class Problem:
    """One thing in a data file that breaks the rules, and where it is.

    `path` is the file's path. `table` is the name of the table that the
    problem is in, such as "conductor_protection", or "sources.KEY" for a
    source. It is "" for a problem of the whole file. `line` is the line of
    the table's header, or of the mistake in text that is not TOML. It is 0
    when the file has no such line.
    """

    path: str
    table: str
    line: int
    text: str


def problems(data: Mapping[str, Any]) -> list[str]:
    """Return what breaks the rules of a data file in *data*, its parsed TOML, one message each."""
    return [text for _, text in _found(data)]


def _found(data: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return each problem of *data*, after the name of the table that it is in, as `Problem.table` gives it."""
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        return [("", "the file lists no [sources]")]
    found = [
        (f"sources.{key}", text) for key, source in sources.items() for text in _source(key, source)
    ]
    for name, table in data.items():
        if name != "sources":
            found += [(name, text) for text in _table(name, table, sources)]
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
    needed = (*COLUMNS.get(name, ()), "source")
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
            if name == "tolerances":
                found += _tolerance(n, values, seen)
            if "awg" in values and not _is_awg(values["awg"]):
                found.append(f'row {n} of {name}: write awg as text, such as "18" or "1/0"')
            if "hp" in values and hp_value(values["hp"]) is None:
                found.append(f'row {n} of {name}: write hp as text, such as "1/2" or "7-1/2"')
            found += [
                f"row {n} of {name}: write {column} as a number, such as 10"
                for column in NUMBERS
                if column in values
                and (
                    not isinstance(values[column], int | float) or isinstance(values[column], bool)
                )
            ]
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


def data_files() -> list[str]:
    """Return the name of each data file in this folder, such as "nec"."""
    names = (item.name for item in FOLDER.iterdir())
    return sorted(name.removesuffix(".toml") for name in names if name.endswith(".toml"))


def _read_files() -> list[str]:
    """Return the name of each data file that is in the folder or that ferrule reads."""
    return sorted({*data_files(), *TABLES})


Row = MappingProxyType[str, Any]


@dataclass(frozen=True)
class _Read:
    """A data file as the readers see it: its path, its text, the rows of each table, and its problems.

    `tables` holds only the tables that the readers may use. `text` is "" when
    the file can't be read.
    """

    path: str
    text: str
    tables: dict[str, tuple[Row, ...]]
    problems: tuple[Problem, ...]


@cache
def _read(file: str) -> _Read:
    """Read data file *file*, such as "nec", and keep each table that has no problem."""
    path = FOLDER.joinpath(f"{file}.toml")
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _Read(str(path), "", {}, (Problem(str(path), "", 0, "the file is missing"),))
    except (OSError, UnicodeDecodeError) as error:
        wrong = Problem(str(path), "", 0, f"the file can't be read: {error}")
        return _Read(str(path), "", {}, (wrong,))
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        at = re.search(r"at line (\d+)", str(error))
        line = int(at[1]) if at else 0
        wrong = Problem(str(path), "", line, f"the file is not TOML: {error}")
        return _Read(str(path), text, {}, (wrong,))
    found = _found(data)
    wrong = {table for table, _ in found}
    tables: dict[str, tuple[Row, ...]] = {}
    if "" not in wrong:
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
            if f"sources.{key}" not in wrong
        }
        for name, table in data.items():
            if name == "sources" or name in wrong:
                continue
            read = [dict(zip(table["columns"], row, strict=True)) for row in table["rows"]]
            if all(values["source"] in sources for values in read):
                tables[name] = tuple(
                    MappingProxyType(values | {"source": sources[values["source"]]})
                    for values in read
                )
    listed = [Problem(str(path), table, _line(text, table), what) for table, what in found]
    if "" not in wrong:
        listed += [
            Problem(str(path), table, 0, f"the file has no table {table}")
            for table in TABLES.get(file, ())
            if table not in data
        ]
    return _Read(str(path), text, tables, tuple(listed))


def _line(text: str, table: str) -> int:
    """Return the line that starts *table* in *text*, such as "[ampacity]", or 0 when none does."""
    if not table:
        return 0
    name = re.escape(table)
    for pattern in (rf"^[ \t]*\[[ \t]*{name}[ \t]*\]", rf"^[ \t]*{name}[ \t]*="):
        match = re.search(pattern, text, re.MULTILINE)
        if match:
            return text.count("\n", 0, match.start()) + 1
    return 0


@cache
def data_problems() -> tuple[Problem, ...]:
    """Return each problem of each data file that ferrule reads, file by file.

    A kind that the tolerances tables of two files list is a problem of the
    second file, and `tolerance()` returns None for it.
    """
    found = [problem for file in _read_files() for problem in _read(file).problems]
    first: dict[str, str] = {}
    for file in _read_files():
        read = _read(file)
        for row in read.tables.get("tolerances", ()):
            kind = row["kind"]
            if first.setdefault(kind, file) != file:
                line = _line(read.text, "tolerances")
                text = f"tolerance {kind} is in {first[kind]}.toml too. Keep one."
                found.append(Problem(read.path, "tolerances", line, text))
    return tuple(found)


def rows(file: str, table: str) -> tuple[Row, ...]:
    """Return the rows of *table* in data file *file*, such as "nec".

    Each row maps its columns to its values. Its "source" is a Source.
    Return no rows when the file has no such table, or when the table has a
    problem (`data_problems()`).
    """
    return _read(file).tables.get(table, ())


def unread(file: str, table: str) -> str | None:
    """Return why the readers treat *table* of data file *file* as missing, or None when they read it.

    The reason is a clause, such as "the build can't read the table
    motor_current of nec.toml". The build reports the problem itself as a
    `data-file` error.
    """
    if table in _read(file).tables:
        return None
    return f"the build can't read the table {table} of {file}.toml"


@cache
def tolerance(kind: str) -> tuple[float, float] | None:
    """Return the minus and plus of *kind*, such as "motor", from the tolerances tables.

    Return None when a data file has a problem and no single row lists
    *kind*. The kind may then be in a table that the readers treat as
    missing, or in two files. Raise KeyError when no data file has a
    problem and no row lists *kind*. The caller then names a kind that no
    file has.
    """
    found = [
        (row["minus"], row["plus"])
        for file in _read_files()
        for row in rows(file, "tolerances")
        if row["kind"] == kind
    ]
    if len(found) == 1:
        return found[0]
    if not found and not data_problems():
        raise KeyError(f"no data file lists the tolerance {kind}")
    return None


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
    found = {row["awg"] for file, table in AMPACITY for row in rows(file, table)}
    return tuple(sorted(found, key=awg_order, reverse=True))


def listed_size(size: str) -> bool:
    """Say whether *size*, such as "16", is a wire size that an ampacity table lists.

    When the readers treat an ampacity table as missing, any size that a
    data file may write counts, such as "18" or "1/0". So a problem in a
    data file never makes a size in the lock an error.
    """
    if any(unread(file, table) for file, table in AMPACITY):
        return _is_awg(size)
    return size in awg_sizes()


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
def minimum_size(circuit: str, run: str) -> tuple[str, str, Source] | None:
    """Return the smallest wire size for a kind of circuit and run, from NFPA 79 §12.6.

    The result is the size in AWG, the section that sets it, and its source.
    *circuit* and *run* are a row of the table, such as "control" and
    "enclosure". Return None when the table has no row for them.
    """
    for row in rows("nfpa79", "minimum_size"):
        if row["circuit"] == circuit and row["run"] == run:
            return row["awg"], str(row["section"]), row["source"]
    return None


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
