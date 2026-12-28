"""Standards numbers and tolerances, read from the TOML files in this folder.

A part's ratings are not here. Its part class states them.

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
such as "1/2" or "7-1/2". `RULES` lists each table that ferrule reads: the
kind of each column that ferrule reads from it, and the rows that ferrule
looks up by key. A number is finite. `nec.toml` and `nfpa79.toml` hold the
standards tables that size a wire and its protection. `listed_sizes()`,
`protection_max()` and `standard_ratings()` read them. `motor_current()`,
`motor_columns()` and `overload_max()` read the motor tables of `nec.toml`.
`nfpa_colors()` reads the color of each kind of circuit from `nfpa79.toml`.
`nameplate_volts()` reads the voltage that loads are rated for on each
system from `voltages.toml`.

`problems(data, file)` lists what breaks these rules in one file.
`tolerance(kind)` returns the minus and plus of one kind. A type names a
kind with `tolerance_of()`, and the build looks up its row with
`with_tolerances()`.

A run never stops on a data file that breaks the rules. `data_problems()`
lists each problem of each file that ferrule reads, and the build reports
each table that has one as a `data-file` error (checks/data.py). The
readers then treat a table with a problem as missing. They do the same
with each table whose rows cite a source with a problem. When the whole
file has a problem, such as text that is not TOML, they treat every table
of the file as missing. A problem in any tolerances table makes every
one of them missing. A reader of a missing table returns what it returns
for a row that the table lacks.
"""

from __future__ import annotations

import datetime
import math
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cache
from importlib.resources import files
from importlib.resources.abc import Traversable
from types import MappingProxyType
from typing import Any, Literal, assert_never

from ferrule.colors import CIRCUITS, Color, ShopColors, read_color
from ferrule.quantities import TableTolerance, Tolerance, UnreadTolerance, Value

FOLDER: Traversable = files(__name__)
"""The folder that the data files are read from. A test points it at a copy."""

SOURCE_FIELDS = ("publisher", "title", "page")

# The kinds of a cell. A number is finite. A share is a number from 0 to 1.
Kind = Literal["text", "number", "above 0", "share", "bool", "awg", "hp", "color"]


@dataclass(frozen=True)
class Rule:
    """What ferrule reads from a table: the kind of each column, and the rows that it looks up.

    `files` names the files that ferrule reads the table from. Each row of
    `needs` gives the cells of one row that ferrule looks up by key, and the
    table in each of those files must have it.
    """

    files: tuple[str, ...]
    columns: Mapping[str, Kind]
    needs: tuple[Mapping[str, str], ...] = ()


_POWER: dict[str, Kind] = {"phases": "number", "volts": "number"}

# The tables that ferrule reads, by their name. Every table also has a source
# column. A table of another name is checked against the rules of every
# table only, and an awg or hp column in it holds a size or a horsepower.
RULES: dict[str, Rule] = {
    "ampacity": Rule(("nec", "nfpa79"), {"awg": "awg"}),
    "ampacity_mi_mtw": Rule(("nec",), {"awg": "awg"}),
    # The sizes that NEC 240.4(D) names for copper. `covered_sizes()` reads them.
    "conductor_protection": Rule(
        ("nec",),
        {"awg": "awg", "metal": "text", "amps": "number"},
        tuple({"awg": size, "metal": "copper"} for size in ("18", "16", "14", "12", "10")),
    ),
    "standard_ratings": Rule(("nec",), {"amps": "number", "fuse_only": "bool"}),
    "motor_current": Rule(("nec",), {**_POWER, "hp": "hp", "amps": "number"}),
    "motor_columns": Rule(("nec",), {**_POWER, "from": "number", "up_to": "number"}),
    # checks/motors.py names these rows in OTHERS and RAISED.
    "overload_max": Rule(
        ("nec",),
        {"motor": "text", "percent": "number"},
        (
            {"motor": "service factor 1.15 or more"},
            {"motor": "temperature rise 40 °C or less"},
            {"motor": "all others"},
        ),
    ),
    "minimum_size": Rule(
        ("nfpa79",),
        {"circuit": "text", "run": "text", "awg": "awg", "section": "text"},
        ({"circuit": "control", "run": "enclosure"}, {"circuit": "electronic", "run": "enclosure"}),
    ),
    "conductor_colors": Rule(
        ("nfpa79",),
        {"circuit": "text", "color": "color", "section": "text"},
        tuple({"circuit": name} for name in CIRCUITS),
    ),
    "tolerances": Rule(
        ("tolerances",),
        {"kind": "text", "minus": "share", "plus": "share"},
        ({"kind": "motor"}, {"kind": "contactor-coil"}, {"kind": "ac-supply"}),
    ),
    "nameplate_volts": Rule(("voltages",), {"system": "number", "nameplate": "number"}),
    "widths": Rule(("helvetica",), {"char": "text", "regular": "number", "bold": "number"}),
    "extents": Rule(
        ("helvetica",),
        {"font": "text", "ascent": "number", "descent": "number"},
        ({"font": "Helvetica"}, {"font": "Helvetica-Bold"}),
    ),
    "descriptors": Rule(
        ("corefonts",),
        {
            "font": "text",
            "left": "number",
            "bottom": "number",
            "right": "number",
            "top": "number",
            "cap_height": "number",
            "stem": "number",
        },
        ({"font": "Helvetica"}, {"font": "Helvetica-Bold"}),
    ),
    "symbol": Rule(("corefonts",), {"char": "text", "code": "number", "width": "number"}),
    "letters": Rule(
        ("corefonts",), {"char": "text", "glyph": "text", "regular": "number", "bold": "number"}
    ),
    "stems": Rule(
        ("stems",),
        {"font": "text", "stem": "number", "em": "above 0"},
        ({"font": "regular"}, {"font": "bold"}),
    ),
}

# The kind of a column of this name in a table that RULES does not list.
_ANY: dict[str, Kind] = {"awg": "awg", "hp": "hp"}

# The tables that ferrule reads, by the name of their file.
TABLES = {
    file: tuple(name for name, rule in RULES.items() if file in rule.files)
    for file in sorted({file for rule in RULES.values() for file in rule.files})
}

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
    when the file has no such line. `hides` names each table that ferrule
    reads and that the readers treat as missing because of the problem.

    `kind` says what is wrong:
    - "file": the whole file, such as text that is not TOML;
    - "missing": the file, or the table, is not there;
    - "source": a source;
    - "table": a table;
    - "twice": a tolerance kind that two files list.
    """

    path: str
    table: str
    line: int
    text: str
    kind: Literal["file", "missing", "source", "table", "twice"]
    hides: tuple[str, ...]


def problems(data: Mapping[str, Any], file: str = "") -> list[str]:
    """Return what breaks the rules of a data file in *data*, its parsed TOML, one message each.

    *file* is the name of the file, such as "nec". The rows that `RULES`
    needs are checked only in the files that it names.
    """
    return [text for _, text in _found(data, file)]


def _found(data: Mapping[str, Any], file: str) -> list[tuple[str, str]]:
    """Return each problem of *data*, after the name of the table that it is in, as `Problem.table` gives it."""
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        return [("", "the file lists no [sources]")]
    found = [
        (f"sources.{key}", text) for key, source in sources.items() for text in _source(key, source)
    ]
    for name, table in data.items():
        if name != "sources":
            found += [(name, text) for text in _table(name, table, sources, file)]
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


def _table(name: str, table: Any, sources: dict[str, Any], file: str) -> list[str]:
    if not isinstance(table, dict) or "columns" not in table or "rows" not in table:
        return [f"table {name} needs columns and rows"]
    columns, rows = table["columns"], table["rows"]
    if not isinstance(columns, list) or not all(isinstance(c, str) for c in columns):
        return [f"table {name}: write columns as a list of names"]
    if not isinstance(rows, list):
        return [f"table {name}: write rows as a list of rows"]
    if not all(isinstance(row, list) for row in rows):
        return [f"table {name}: write each row as a list of values, in brackets"]
    rule = RULES.get(name)
    kinds = {c: k for c, k in _ANY.items() if c in columns} | dict(rule.columns if rule else {})
    missing = [column for column in (*kinds, "source") if column not in columns]
    if missing:
        return [f"table {name} has no {', '.join(missing)} column"]
    found: list[str] = []
    read: list[dict[str, Any]] = []
    for n, row in enumerate(rows, 1):
        if len(row) != len(columns):
            found.append(f"row {n} of {name} has {len(row)} values for {len(columns)} columns")
            continue
        values = dict(zip(columns, row, strict=True))
        if not isinstance(values["source"], str) or values["source"] not in sources:
            found.append(f"row {n} of {name} names no source of this file")
        found += [
            f"row {n} of {name}: {_WRITE[kind].format(column=column)}"
            for column, kind in kinds.items()
            if not _fits(kind, values[column])
        ]
        if name == "tolerances" and any(v["kind"] == values["kind"] for v in read):
            found.append(f"row {n} of tolerances repeats {values['kind']}")
        read.append(values)
    if rule and file in rule.files and not found:
        found += [
            f"table {name} has no row with "
            + " and ".join(f'{column} "{value}"' for column, value in need.items())
            for need in rule.needs
            if not any(all(v[c] == value for c, value in need.items()) for v in read)
        ]
    return found


# How to write a cell of each kind, after "row N of TABLE: ".
_WRITE: dict[Kind, str] = {
    "text": "write {column} as text in quotes, not empty",
    "number": "write {column} as a number, such as 10",
    "above 0": "write {column} as a number above 0",
    "share": "write {column} as a number from 0 to 1",
    "bool": "write {column} as true or false",
    "awg": 'write {column} as text, such as "18" or "1/0"',
    "hp": 'write {column} as text, such as "1/2" or "7-1/2"',
    "color": 'write {column} as a color, such as "BLK" or "WHT/BLU"',
}


def _fits(kind: Kind, value: Any) -> bool:
    """Say whether *value*, a cell of a table, is of *kind*."""
    number = isinstance(value, int | float) and not isinstance(value, bool)
    match kind:
        case "text":
            # A space is text: the widths table lists the width of one.
            return isinstance(value, str) and value != ""
        case "number":
            return number and math.isfinite(value)
        case "above 0":
            return number and math.isfinite(value) and value > 0
        case "share":
            return number and 0 <= value <= 1
        case "bool":
            return isinstance(value, bool)
        case "awg":
            return _is_awg(value)
        case "hp":
            return hp_value(value) is not None
        case "color":
            return isinstance(value, str) and isinstance(read_color(value), Color)
        case _:
            assert_never(kind)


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
    the file can't be read. `data` is the parsed TOML, or None when the file
    is not TOML.
    """

    path: str
    text: str
    tables: dict[str, tuple[Row, ...]]
    problems: tuple[Problem, ...]
    data: Mapping[str, Any] | None = None


@cache
def _read(file: str) -> _Read:
    """Read data file *file*, such as "nec", and keep each table that has no problem."""
    path = FOLDER.joinpath(f"{file}.toml")
    every = TABLES.get(file, ())
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = f"the file {file}.toml is missing"
        missing = Problem(str(path), "", 0, text, "missing", every)
        return _Read(str(path), "", {}, (missing,))
    except (OSError, UnicodeDecodeError) as error:
        wrong = Problem(str(path), "", 0, f"the file can't be read: {error}", "file", every)
        return _Read(str(path), "", {}, (wrong,))
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        at = re.search(r"at line (\d+)", str(error))
        line = int(at[1]) if at else 0
        wrong = Problem(str(path), "", line, f"the file is not TOML: {error}", "file", every)
        return _Read(str(path), text, {}, (wrong,))
    found = _found(data, file)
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
    listed = [
        Problem(str(path), table, _line(text, table), what, *_hides(file, table, data, tables))
        for table, what in found
    ]
    if "" not in wrong:
        listed += [
            Problem(
                str(path),
                table,
                0,
                f"the file {file}.toml has no table {table}",
                "missing",
                (table,),
            )
            for table in every
            if table not in data
        ]
    return _Read(str(path), text, tables, tuple(listed), data)


def _hides(
    file: str, table: str, data: Mapping[str, Any], tables: Mapping[str, Any]
) -> tuple[Literal["file", "source", "table"], tuple[str, ...]]:
    """Return the kind of a problem in *table* of *file*, and the tables that ferrule reads and that it hides.

    *data* is the parsed file, and *tables* the tables that the readers keep.
    A problem in any tolerances table hides every one (`tolerance()`).
    """
    every = TABLES.get(file, ())
    if not table:
        return "file", every
    if table.startswith("sources."):
        key = table.removeprefix("sources.")
        cited = [
            name
            for name in every
            if name in data and name not in tables and _cites(data[name], key)
        ]
        return "source", tuple(cited)
    return "table", (table,) if table in every or table == "tolerances" else ()


def _cites(table: Any, key: str) -> bool:
    """Say whether a row of *table*, as parsed TOML, names the source *key*."""
    if not isinstance(table, dict):
        return False
    columns, rows = table.get("columns"), table.get("rows")
    if not isinstance(columns, list) or "source" not in columns or not isinstance(rows, list):
        return False
    at = columns.index("source")
    return any(isinstance(row, list) and len(row) > at and row[at] == key for row in rows)


def _line(text: str, table: str) -> int:
    """Return the line that starts *table* in *text*, such as "[ampacity]", or 0 when none does."""
    if not table:
        return 0
    name = re.escape(table)
    for pattern in (rf"^[ \t]*\[\[?[ \t]*{name}[ \t]*\]", rf"^[ \t]*{name}[ \t]*="):
        match = re.search(pattern, text, re.MULTILINE)
        if match:
            return text.count("\n", 0, match.start()) + 1
    return 0


@cache
def data_problems() -> tuple[Problem, ...]:
    """Return each problem of each data file that ferrule reads, file by file.

    A tolerance kind that two files list is a problem of the file that
    ferrule does not ship, or else of the last file. `tolerance()` then
    returns None for every kind.
    """
    found = [problem for file in _read_files() for problem in _read(file).problems]
    where: dict[str, list[str]] = {}
    for file in _read_files():
        for row in _read(file).tables.get("tolerances", ()):
            where.setdefault(row["kind"], []).append(file)
    for kind, listed in where.items():
        if len(listed) > 1:
            extra = [file for file in listed if file not in RULES["tolerances"].files]
            read = _read((extra or listed)[-1])
            names = " and ".join(f"{file}.toml" for file in listed)
            text = f"tolerance {kind} is in {names}"
            line = _line(read.text, "tolerances")
            found.append(Problem(read.path, "tolerances", line, text, "twice", ("tolerances",)))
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

    Return None for every kind when a tolerances table has a problem, in
    any file, or when the readers treat the one in `tolerances.toml` as
    missing. Raise KeyError when no row lists *kind*. The tolerances table
    must list each kind that ferrule names (`RULES`), so the caller then
    names a kind that no file has.
    """
    broken = any(problem.table == "tolerances" for problem in data_problems())
    if broken or unread("tolerances", "tolerances"):
        return None
    for file in _read_files():
        for row in rows(file, "tolerances"):
            if row["kind"] == kind:
                return row["minus"], row["plus"]
    raise KeyError(f"no data file lists the tolerance {kind}")


@cache
def nameplate_volts() -> frozenset[tuple[float, float]] | None:
    """Return each AC system voltage with the voltage that a load made for it is rated for.

    One of the pairs is (240, 230). Return None when the readers treat the
    table as missing.
    """
    if unread("voltages", "nameplate_volts"):
        return None
    read = rows("voltages", "nameplate_volts")
    return frozenset((float(row["system"]), float(row["nameplate"])) for row in read)


def unlisted(kind: str) -> bool:
    """Say whether no tolerances table lists *kind*, such as "lamp".

    Say False when a tolerances table has a problem, because the build
    can't tell then.
    """
    try:
        tolerance(kind)
    except KeyError:
        return True
    return False


def with_tolerances(values: Iterable[Value]) -> tuple[Value, ...]:
    """Return *values*, with each `TableTolerance` replaced by the Tolerance in the row of its kind.

    The build looks the rows up here. Leave out a `TableTolerance` when a
    tolerances table has a problem, so that the part gets no tolerance
    (`tolerance()`), and when no row lists its kind (`unlisted()`). Leave
    out an `UnreadTolerance` too.
    """
    found: list[Value] = []
    for value in values:
        match value.quantity:
            case TableTolerance(kind=kind):
                read = None if unlisted(kind) else tolerance(kind)
                if read is not None:
                    found.append(replace(value, quantity=Tolerance(*read)))
            case UnreadTolerance():
                pass
            case _:
                found.append(value)
    return tuple(found)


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


def listed_sizes() -> tuple[str, ...] | None:
    """Return each wire size that an ampacity table lists, from the thinnest wire to the thickest.

    A size counts when an awg cell of an ampacity table writes it, even in
    a table that the readers treat as missing. So a problem in a data file
    never makes a stated size an error. Return None when the sizes of an
    ampacity table are unsure (`unsure_sizes()`).
    """
    found: set[str] = set()
    for file, table in AMPACITY:
        cells = _cells(file, table)
        if cells is None:
            return None
        found |= cells
    return tuple(sorted(found, key=awg_order, reverse=True))


def listed_size(size: str) -> bool:
    """Say whether *size*, such as "16", is a wire size that an ampacity table lists.

    When the sizes of an ampacity table are unsure, any size that a data file
    may write counts, such as "18" or "1/0".
    """
    sizes = listed_sizes()
    return _is_awg(size) if sizes is None else size in sizes


def unsure_sizes(file: str, table: str) -> bool:
    """Say whether the sizes of ampacity table *table* of data file *file* are unsure.

    They are unsure when the file is missing or is not TOML, or when
    `_sizes()` can't read them from the table. `listed_size()` then
    accepts any size that a data file may write.
    """
    return (file, table) in AMPACITY and _cells(file, table) is None


def _cells(file: str, table: str) -> set[str] | None:
    """Return each size that an awg cell of *table* of *file* writes, or None when they are unsure."""
    data = _read(file).data
    return None if data is None else _sizes(data.get(table))


def _sizes(table: Any) -> set[str] | None:
    """Return each size that an awg cell of *table*, as parsed TOML, writes.

    Return None when the table has no awg column, when a row does not have
    one value for each column, or when an awg cell is not a size. The
    sizes of the table are then unsure.
    """
    if not isinstance(table, dict):
        return None
    columns, rows = table.get("columns"), table.get("rows")
    if not isinstance(columns, list) or "awg" not in columns or not isinstance(rows, list):
        return None
    if not all(isinstance(row, list) and len(row) == len(columns) for row in rows):
        return None
    at = columns.index("awg")
    cells = [row[at] for row in rows]
    return set(cells) if all(_is_awg(cell) for cell in cells) else None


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
            return row["awg"], row["section"], row["source"]
    return None


@cache
def nfpa_colors() -> ShopColors:
    """Return the color of each kind of circuit, from NFPA 79 §13.2.

    Where a section gives a choice, the table has its first color. A kind
    that the table lacks has no color.
    """
    read = {row["circuit"]: read_color(row["color"]) for row in rows("nfpa79", "conductor_colors")}
    named: dict[str, Any] = {name: read.get(name) for name in CIRCUITS}
    return ShopColors(**{name: c for name, c in named.items() if isinstance(c, Color)})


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
