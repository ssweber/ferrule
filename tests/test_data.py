"""The data files in ferrule.data: every row names its source, and a broken file is a finding."""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Iterator, Mapping
from importlib.resources import files
from pathlib import Path

import pytest
import test_motors
import test_protection

import ferrule
import ferrule.data
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.checks.data import ANY_SIZE, EFFECTS, NO_READER
from ferrule.checks.motors import OTHERS, RAISED
from ferrule.data import (
    AMPACITY,
    RULES,
    TABLES,
    data_files,
    data_problems,
    listed_size,
    overload_max,
    problems,
    protection_max,
    rows,
    standard_ratings,
    tolerance,
    unread,
)
from ferrule.findings import Finding, count
from ferrule.grid.page import draw, package
from ferrule.protection import covered_sizes, needed_gauge
from ferrule.quantities import Quantity, Tolerance, Unusable
from ferrule.style import STYLE
from ferrule.svg import svg

PUMP = Path(__file__).parent.parent / "examples" / "pump" / "pump.py"


def shipped(name: str) -> str:
    # Read through importlib.resources, as an installed wheel would be.
    return files("ferrule.data").joinpath(f"{name}.toml").read_text(encoding="utf-8")


def parsed(name: str) -> dict:
    return tomllib.loads(shipped(name))


def test_the_data_files_are_found() -> None:
    assert "nec" in data_files()


def test_no_data_file_holds_the_ratings_of_a_part() -> None:
    # A part class states its part's ratings (decisions #210).
    assert not any("ratings" in parsed(name) for name in data_files())


@pytest.mark.parametrize("name", data_files())
def test_each_data_file_follows_the_rules(name: str) -> None:
    assert problems(parsed(name)) == []


SOURCE = """
[sources.sheet]
publisher = "AutomationDirect"
title = "Spec sheet"
page = "tCLP-97"
retrieved = 2026-12-04
url = "https://example.com/sheet.pdf"
"""

TABLE = """
[sizes]
columns = ["awg", "amps", "source"]
rows = [["18", 7, "sheet"]]
"""

RATINGS = """
[standard_ratings]
columns = ["amps", "fuse_only", "source"]
rows = [[10, false, "sheet"]]
"""

URL = 'url = "https://example.com/sheet.pdf"'

# (what the file says, the problem that the check reports)
BROKEN = [
    (TABLE, "the file lists no [sources]"),
    (SOURCE.replace('page = "tCLP-97"\n', "") + TABLE, "source sheet has no page"),
    (SOURCE.replace('page = "tCLP-97"', 'page = ""') + TABLE, "source sheet has no page"),
    (SOURCE.replace('"AutomationDirect"', '" "') + TABLE, "source sheet has no publisher"),
    (SOURCE.replace("2026-12-04", '"2026-12-04"') + TABLE, "write retrieved as a date"),
    (SOURCE.replace(URL + "\n", "") + TABLE, "has no url"),
    (SOURCE.replace(URL, 'url = ""') + TABLE, "has no url"),
    (SOURCE + 'book = true\nedition = "2024"\n' + TABLE, "has both a url and book = true"),
    (SOURCE.replace(URL, "book = true") + TABLE, "source sheet has no edition"),
    (SOURCE.replace(URL, 'book = true\nedition = ""') + TABLE, "source sheet has no edition"),
    (SOURCE + TABLE.replace('7, "sheet"', '7, "other"'), "row 1 of sizes names no source"),
    (SOURCE + TABLE.replace('7, "sheet"', '7, ["sheet"]'), "row 1 of sizes names no source"),
    (SOURCE + TABLE.replace(', "source"]', "]"), "has no source column"),
    (SOURCE + TABLE.replace('7, "sheet"', '"sheet"'), "row 1 of sizes has 2 values for 3"),
    (SOURCE + "[sizes]\nrows = []\n", "table sizes needs columns and rows"),
    ('sizes = "none"\n' + SOURCE, "table sizes needs columns and rows"),
    (SOURCE + TABLE.replace('rows = [["18"', 'rows = ["18"').replace('"sheet"]]', '"sheet"]'), "write each row as a list of values"),
    (SOURCE + TABLE.replace("rows = [", "rows = 1 #"), "write rows as a list"),
    (SOURCE + TABLE.replace('columns = ["awg", "amps", "source"]', 'columns = "awg, amps, source"'), "write columns as a list"),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [[18, "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["18 AWG", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["5/0", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["014", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + RATINGS.replace("10,", '"10",'), "row 1 of standard_ratings: write amps as a number, such as 10"),
    (SOURCE + RATINGS.replace("10,", "true,"), "row 1 of standard_ratings: write amps as a number, such as 10"),
    (SOURCE + RATINGS.replace("10,", "nan,"), "row 1 of standard_ratings: write amps as a number, such as 10"),
    (SOURCE + RATINGS.replace("10,", "inf,"), "row 1 of standard_ratings: write amps as a number, such as 10"),
    (SOURCE + RATINGS.replace("false", '"false"'), "row 1 of standard_ratings: write fuse_only as true or false"),
    (SOURCE + TABLE.replace("[sizes]", "[minimum_size]"), "table minimum_size has no circuit, run, section column"),
    (SOURCE + '[minimum_size]\ncolumns = ["circuit", "run", "awg", "section", "source"]\nrows = [["control", "enclosure", "18", 12.6, "sheet"]]\n', "row 1 of minimum_size: write section as text in quotes, not empty"),
    (SOURCE + '[widths]\ncolumns = ["char", "regular", "bold", "source"]\nrows = [[[" "], 278, 278, "sheet"]]\n', "row 1 of widths: write char as text in quotes, not empty"),
    (SOURCE + '[stems]\ncolumns = ["font", "stem", "em", "source"]\nrows = [["bold", 295, 0, "sheet"]]\n', "row 1 of stems: write em as a number above 0"),
]  # fmt: skip


@pytest.mark.parametrize(("text", "problem"), BROKEN)
def test_a_broken_data_file_is_reported(text: str, problem: str) -> None:
    found = problems(tomllib.loads(text))
    assert len(found) == 1 and problem in found[0], found


TOLERANCES = """
[tolerances]
columns = ["kind", "minus", "plus", "source"]
rows = [["motor", 0.1, 0.1, "sheet"]]
"""

# (what the tolerances table says, the problem that the check reports)
BROKEN_TOLERANCES = [
    (TOLERANCES.replace('"kind", ', ""), "table tolerances has no kind column"),
    (TOLERANCES.replace('"motor"', '""'), "row 1 of tolerances: write kind as text in quotes, not empty"),
    (TOLERANCES.replace("0.1, 0.1", "-0.1, 0.1"), "row 1 of tolerances: write minus as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "0.1, 1.5"), "row 1 of tolerances: write plus as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", '"0.1", 0.1'), "row 1 of tolerances: write minus as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "true, 0.1"), "row 1 of tolerances: write minus as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "nan, 0.1"), "row 1 of tolerances: write minus as a number from 0 to 1"),
    (TOLERANCES.replace('"sheet"]]', '"sheet"], ["motor", 0.2, 0.2, "sheet"]]'), "row 2 of tolerances repeats motor"),
]  # fmt: skip


@pytest.mark.parametrize(("text", "problem"), BROKEN_TOLERANCES)
def test_a_broken_tolerances_table_is_reported(text: str, problem: str) -> None:
    found = problems(tomllib.loads(SOURCE + text))
    assert len(found) == 1 and problem in found[0], found


def test_a_tolerances_table_follows_the_rules() -> None:
    assert problems(tomllib.loads(SOURCE + TOLERANCES)) == []


@pytest.mark.parametrize(
    ("kind", "read"),
    [("motor", (0.10, 0.10)), ("contactor-coil", (0.15, 0.10)), ("ac-supply", (0.05, 0.05))],
)
def test_each_tolerance_reads_from_its_data_row(kind: str, read: tuple[float, float]) -> None:
    assert tolerance(kind) == read


def test_a_tolerance_that_no_file_lists_raises_key_error() -> None:
    with pytest.raises(KeyError, match="no data file lists the tolerance lamp"):
        tolerance("lamp")


def test_a_source_that_is_not_a_table_is_reported() -> None:
    assert problems({"sources": {"sheet": 5}}) == ["source sheet is not a table"]


def test_a_book_with_its_edition_follows_the_rules() -> None:
    book = SOURCE.replace(URL, 'book = true\nedition = "2024"')
    assert problems(tomllib.loads(book + TABLE)) == []


def test_the_shipped_files_have_no_problem() -> None:
    assert data_problems() == ()


# ── A broken data file ──────────────────────────────────────────────────


def clear() -> None:
    """Empty the caches that hold what the data files give.

    These are the readers of ferrule.data, the font tables of fonts, and
    the symbols, whose boxes hold the width of their texts.
    """
    for module in (ferrule.data, fonts, symbols):
        for value in vars(module).values():
            if hasattr(value, "cache_clear"):
                value.cache_clear()


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point ferrule.data at a copy of the shipped files, and return the copy's folder."""
    copy = tmp_path / "data"
    copy.mkdir()
    for name in data_files():
        (copy / f"{name}.toml").write_text(shipped(name), encoding="utf-8")
    monkeypatch.setattr(ferrule.data, "FOLDER", copy)
    clear()
    yield copy
    monkeypatch.undo()
    clear()


def edit(folder: Path, name: str, old: str, new: str) -> None:
    """Replace *old* with *new* once in the copy of data file *name*."""
    path = folder / f"{name}.toml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def header(folder: Path, name: str, table: str) -> int:
    """Return the line of the header of *table* in the copy of data file *name*."""
    lines = (folder / f"{name}.toml").read_text(encoding="utf-8").splitlines()
    return lines.index(f"[{table}]") + 1


def data_errors(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code == "data-file"]


def drop(folder: Path, name: str, table: str, need: Mapping[str, str]) -> None:
    """Remove the row of *table* that starts with the cells of *need* from the copy of data file *name*.

    Other tables may hold rows that start with the same cells, such as
    `["18", "copper",`, so only the lines of *table* count.
    """
    path = folder / f"{name}.toml"
    start = "[" + ", ".join(f'"{value}"' for value in need.values()) + ","
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    first = header(folder, name, table)
    end = next((i for i in range(first, len(lines)) if lines[i].startswith("[")), len(lines))
    (row,) = [i for i in range(first, end) if lines[i].strip().startswith(start)]
    path.write_text("".join(lines[:row] + lines[row + 1 :]), encoding="utf-8")


def codes(built: BuiltProject) -> set[str]:
    return {f.code for f in built.findings}


def test_a_broken_table_is_a_data_file_error_at_its_header(folder: Path) -> None:
    edit(folder, "nec", '["18", "copper", 7,', '["18", "copper", "7",')
    built = ferrule.build(ferrule.record(PUMP))
    (error,) = data_errors(built)
    assert (error.level, error.where.file, error.where.line) == (
        "error",
        str(folder / "nec.toml"),
        header(folder, "nec", "conductor_protection"),
    )
    assert error.message == (
        "Row 1 of conductor_protection: write amps as a number, such as 10. Until you correct "
        "nec.toml, the build ignores this table. The wire-gauge check compares no gauge with "
        "its protection. The build sizes no wire for a fuse or a breaker."
    )
    assert error.hint == (
        "correct nec.toml, or install ferrule again to restore the file that it ships with"
    )
    assert error.frames[0].lines == ("[conductor_protection]",)
    # The table reads as missing. The other tables of the file still read.
    assert protection_max("18") is None
    assert unread("nec", "conductor_protection") == (
        "the build can't read the table conductor_protection of nec.toml"
    )
    assert standard_ratings() != ()


def build_all(tmp_path: Path) -> list[BuiltProject]:
    """Build the pump, a motor starter, and a fuse whose points the lock sets gauges on."""
    (tmp_path / "motor").mkdir()
    (tmp_path / "fuse").mkdir()
    gauges = '[gauges]\n"SV2:1" = "18 AWG"\n"SV1:1" = "22 AWG"\n'
    return [
        ferrule.build(ferrule.record(PUMP)),
        test_motors.build(tmp_path / "motor", STARTER),
        test_protection.build(tmp_path / "fuse", test_protection.devices("amps=10"), lock=gauges),
    ]


# A 5 hp, 460 V motor on 480 V, whose overload can't be set below 118 % of its current.
STARTER = test_motors.starter(
    'hp=5, fla=7.6, volts="460vac"', overload="amps=(9, 12)", contactor="hp=5"
)

READ = [(name, table) for name, tables in TABLES.items() for table in tables]

# The finding that each check gives on `build_all()`, by the table that it needs.
SKIPPED = {
    "conductor_protection": "wire-gauge",
    "overload_max": "overload-range",
    "minimum_size": "thin-gauge",
}

# The notes that a check gives when it can't check a value. A broken table may add one.
NOTES = {"gauge-unchecked", "contactor-unchecked", "overload-unchecked"}


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> list[set[str]]:
    """Return the codes of the findings of `build_all()` on the shipped files."""
    return [codes(built) for built in build_all(tmp_path_factory.mktemp("clean"))]


@pytest.mark.parametrize(("name", "table"), READ, ids=[f"{n}-{t}" for n, t in READ])
def test_each_table_that_ferrule_reads_is_ignored_when_it_is_broken(
    clean: list[set[str]], folder: Path, tmp_path: Path, name: str, table: str
) -> None:
    # Each table starts with its header and then its columns, and the last column is source.
    line = header(folder, name, table)
    more = count(len(rows(name, table)) - 1, "more problem")
    edit(folder, name, f'[{table}]\ncolumns = ["', f'[{table}]\ncolumns = ["x", "')
    clear()
    builds = build_all(tmp_path)
    for built, before in zip(builds, clean, strict=True):
        # One finding for the table, though each of its rows has the problem.
        (error,) = data_errors(built)
        assert (Path(error.where.file).name, error.where.line) == (f"{name}.toml", line)
        assert error.message.startswith(f"Row 1 of {table} has ")
        assert f"columns. The table has {more}. Until you correct" in error.message
        assert error.message.endswith(" ".join(EFFECTS[table]))
        # The other checks skip what they can't check. They give no new error or warning.
        assert codes(built) - before <= {"data-file", *NOTES}
        assert SKIPPED.get(table) not in codes(built)
    if table in SKIPPED:
        assert any(SKIPPED[table] in before for before in clean)
    if table in ("motor_current", "motor_columns"):
        assert test_motors.motor(builds[1]).flc == Unusable(
            f"the build can't read the table {table} of nec.toml"
        )
    assert rows(name, table) == ()
    assert [(f, t) for f, t in READ if rows(f, t) == ()] == [(name, table)]


def test_the_rules_say_what_the_build_does_without_each_table() -> None:
    assert set(EFFECTS) == set(RULES)


NEEDS = [(file, table, need) for table, rule in RULES.items() for need in rule.needs for file in rule.files]  # fmt: skip


@pytest.mark.parametrize(("name", "table", "need"), NEEDS, ids=[str(n[2]) for n in NEEDS])
def test_a_table_without_a_row_that_ferrule_looks_up_is_ignored(
    clean: list[set[str]],
    folder: Path,
    tmp_path: Path,
    name: str,
    table: str,
    need: Mapping[str, str],
) -> None:
    drop(folder, name, table, need)
    cells = " and ".join(f'{column} "{value}"' for column, value in need.items())
    assert [(Path(p.path).name, p.table, p.text) for p in data_problems()] == [
        (f"{name}.toml", table, f"table {table} has no row with {cells}")
    ]
    assert rows(name, table) == ()
    clear()
    ignored = "every tolerances table" if table == "tolerances" else "this table"
    for built, before in zip(build_all(tmp_path), clean, strict=True):
        (error,) = data_errors(built)
        assert error.message == " ".join(
            (
                f"Table {table} has no row with {cells}.",
                f"Until you correct {name}.toml, the build ignores {ignored}.",
                *EFFECTS[table],
            )
        )
        assert (Path(error.where.file).name, error.where.line) == (
            f"{name}.toml",
            header(folder, name, table),
        )
        # The checks that need the table skip it. They give no new error or warning.
        assert codes(built) - before <= {"data-file", *NOTES}
        assert SKIPPED.get(table) not in codes(built)


def test_the_rules_need_each_row_of_430_32_a_1_that_the_overload_check_names() -> None:
    needed = {need["motor"] for need in RULES["overload_max"].needs}
    assert needed == {OTHERS, *RAISED}


def test_the_rules_need_each_copper_row_of_240_4_d() -> None:
    needs = RULES["conductor_protection"].needs
    assert {need["metal"] for need in needs} == {"copper"}
    assert tuple(need["awg"] for need in needs) == covered_sizes()


COPPER = [need["awg"] for need in RULES["conductor_protection"].needs]


@pytest.mark.parametrize("size", COPPER)
def test_without_a_copper_row_of_240_4_d_the_build_sizes_no_wire(
    folder: Path, tmp_path: Path, size: str
) -> None:
    drop(folder, "nec", "conductor_protection", {"awg": size, "metal": "copper"})
    clear()
    # No current gets a wire size, so none gets a size thicker than it needs.
    hidden = Unusable("the build can't read NEC 240.4(D) or NFPA 79 12.6.3 from the data files")
    assert [needed_gauge(amps) for amps in (6, 9, 13, 18, 25)] == [hidden] * 5
    built = build_all(tmp_path)[2]
    (error,) = data_errors(built)
    assert error.message.startswith(
        f'Table conductor_protection has no row with awg "{size}" and metal "copper". '
    )
    # No note says that the build checks a range of sizes that misses one.
    assert "gauge-unchecked" not in codes(built)
    assert "wire-gauge" not in codes(built)


def test_text_that_is_not_toml_hides_the_whole_file(folder: Path) -> None:
    edit(folder, "nec", "[ampacity]\n", "[ampacity]\nthis is not toml\n")
    (problem,) = data_problems()
    assert (problem.table, problem.line) == ("", header(folder, "nec", "ampacity") + 1)
    assert problem.text.startswith("the file is not TOML: ")
    assert overload_max() == ()
    built = ferrule.build(ferrule.record(PUMP))
    message = data_errors(built)[0].message
    assert "Until you correct nec.toml, the build ignores the whole file. " in message
    # Each sentence once, and none that another one makes moot.
    assert message.endswith(
        " the build ignores the whole file. "
        'The lock accepts any gauge, even one that no ampacity table lists, such as "17 AWG". '
        "The wire-gauge check compares no gauge with its protection. "
        "The build gives no standard rating or wire size for a fuse or a breaker. "
        "The build gives no full-load current from the NEC tables for a motor. "
        "The contactor-hp check skips each rating that states a voltage. "
        "The overload-range check skips the limit of NEC 430.32(A)(1)."
    )


def test_a_broken_source_hides_each_table_that_cites_it(folder: Path) -> None:
    edit(folder, "nec", 'page = "', 'pages = "')
    (problem,) = data_problems()
    assert (problem.table, problem.line, problem.text) == (
        "sources.nec-310-16",
        header(folder, "nec", "sources.nec-310-16"),
        "source nec-310-16 has no page",
    )
    assert problem.hides == ("ampacity", "ampacity_mi_mtw")
    assert rows("nec", "ampacity") == ()
    assert rows("nec", "ampacity_mi_mtw") == ()
    assert rows("nec", "conductor_protection") != ()
    built = ferrule.build(ferrule.record(PUMP))
    # The lock still reads the sizes of the two tables, and no check reads the tables.
    assert data_errors(built)[0].message == (
        "Source nec-310-16 has no page. Until you correct nec.toml, the build ignores each table "
        "that cites this source. No check reads an ampacity table."
    )


def test_a_missing_file_and_a_missing_table_are_problems(folder: Path) -> None:
    (folder / "nfpa79.toml").unlink()
    edit(folder, "nec", "[overload_max]", "[overload_most]")
    assert [(Path(p.path).name, p.table, p.text) for p in data_problems()] == [
        ("nec.toml", "overload_max", "the file nec.toml has no table overload_max"),
        ("nfpa79.toml", "", "the file nfpa79.toml is missing"),
    ]
    table, file = data_errors(ferrule.build(ferrule.record(PUMP)))
    assert (table.message, table.hint) == (
        f"The file nec.toml has no table overload_max. {EFFECTS['overload_max'][0]}",
        "add the table overload_max to nec.toml, or install ferrule again to restore the file "
        "that it ships with",
    )
    assert file.message.startswith("The file nfpa79.toml is missing. ")
    assert file.hint == "install ferrule again to restore nfpa79.toml"


def test_a_table_of_arrays_is_found_at_its_first_header(folder: Path) -> None:
    edit(folder, "nec", "[overload_max]", "[[overload_max]]")
    (problem,) = data_problems()
    assert problem.line == header(folder, "nec", "[overload_max]")


def test_a_gauge_in_the_lock_reads_when_no_ampacity_table_does(folder: Path) -> None:
    edit(folder, "nec", 'page = "', 'pages = "')
    edit(folder, "nfpa79", '["30", 75, 0.5, "nfpa79-p45"]', '["30", 75, 0.5, "nfpa"]')
    assert [rows(name, table) for name, table in AMPACITY] == [(), (), ()]
    # The sizes that the ignored tables write still count, and no other size does.
    assert listed_size("16") and listed_size("1/0") and listed_size("30")
    assert not listed_size("17") and not listed_size("5/0")


@pytest.mark.parametrize(
    "broken",
    [
        ("[ampacity]\n", "[ampacity]\nthis is not toml\n"),
        ('[ampacity]\ncolumns = ["', '[ampacity]\ncolumns = ["x", "'),
        ('["22", 60,', "[22, 60,"),
    ],
    ids=["not toml", "cells out of line", "a size as a number"],
)
def test_any_size_reads_when_the_sizes_of_an_ampacity_table_are_unsure(
    folder: Path, broken: tuple[str, str]
) -> None:
    edit(folder, "nfpa79", *broken)
    assert listed_size("22") and listed_size("17") and not listed_size("5/0")


def no_source_column(folder: Path, name: str, table: str) -> None:
    """Rename the source column of *table* in the copy of data file *name*, and keep its cells."""
    path = folder / f"{name}.toml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    at = lines.index(f"[{table}]\n") + 1
    assert lines[at].startswith("columns = [") and '"source"]' in lines[at]
    lines[at] = lines[at].replace('"source"]', '"cite"]')
    path.write_text("".join(lines), encoding="utf-8")


def out_of_line(folder: Path, name: str, table: str) -> None:
    """Add a column to *table* in the copy of data file *name*, so that no row lines up with it."""
    edit(folder, name, f'[{table}]\ncolumns = ["', f'[{table}]\ncolumns = ["x", "')


@pytest.mark.parametrize("spoil", [no_source_column, out_of_line], ids=["sure", "unsure"])
def test_wire_gauge_checks_a_gauge_when_the_build_can_read_no_ampacity_table(
    clean: list[set[str]], folder: Path, tmp_path: Path, spoil: Callable[[Path, str, str], None]
) -> None:
    for name, table in AMPACITY:
        spoil(folder, name, table)
    clear()
    builds = build_all(tmp_path)
    for built, before in zip(builds, clean, strict=True):
        # The build ignores the three tables, and no check skips anything. The notes on parts
        # with no rating come only in a build with no error.
        assert codes(built) == (before - {"rating-missing"}) | {"data-file"}
        errors = data_errors(built)
        assert [(Path(e.where.file).stem, e.frames[0].lines) for e in errors] == [
            (name, (f"[{table}]",)) for name, table in AMPACITY
        ]
        for error in errors:
            assert "wire-gauge" not in error.message
            # The lock accepts any size only when it can't tell which sizes a table writes.
            end = ANY_SIZE if spoil is out_of_line else f"the build ignores this table. {NO_READER}"
            assert error.message.endswith(end)
    assert "wire-gauge" in codes(builds[2])
    assert listed_size("17") == (spoil is out_of_line)


def test_a_broken_tolerances_table_never_stops_a_run(folder: Path, tmp_path: Path) -> None:
    edit(folder, "tolerances", '["motor", 0.10', '["motor", 1.10')
    assert (tolerance("motor"), tolerance("ac-supply"), tolerance("lamp")) == (None, None, None)
    for built in build_all(tmp_path):
        assert "volts-mismatch" not in codes(built)


def extra_motor(folder: Path) -> None:
    """Add extra.toml to the copy, with a tolerances table that lists motor only."""
    text = shipped("tolerances").split("[tolerances]")[0]
    text += '[tolerances]\ncolumns = ["kind", "minus", "plus", "source"]\n'
    text += 'rows = [["motor", 0.1, 0.1, "doe-motor-tip-sheet-9"]]\n'
    (folder / "extra.toml").write_text(text, encoding="utf-8")


def test_a_tolerance_in_two_files_hides_every_tolerances_table(folder: Path) -> None:
    extra_motor(folder)
    (problem,) = data_problems()
    assert (Path(problem.path).name, problem.text) == (
        "extra.toml",
        "tolerance motor is in extra.toml and tolerances.toml",
    )
    assert (tolerance("motor"), tolerance("ac-supply")) == (None, None)
    (error,) = data_errors(ferrule.build(ferrule.record(PUMP)))
    assert (error.message, error.hint) == (
        "Tolerance motor is in extra.toml and tolerances.toml. Until you keep one, the build "
        f"ignores every tolerances table. {EFFECTS['tolerances'][0]}",
        "keep the tolerance in one file: remove its row from extra.toml",
    )


def tolerances(built: BuiltProject) -> dict[str, Quantity]:
    """Return the tolerance of each device of *built* that has one, by its tag."""
    return {d.tag: v.quantity for d in built.devices for v in d.values if v.kind == "tolerance"}


SHIPPED = {"C1": Tolerance(0.15, 0.10), "MTR1": Tolerance(0.10, 0.10)}

# How each case changes the copy of the data files, and the tolerances that C1 and MTR1 of
# STARTER then get.
BREAKS: dict[str, tuple[Callable[[Path], None], dict[str, Quantity]]] = {
    "clean": (lambda folder: None, SHIPPED),
    "a changed motor row": (
        lambda folder: edit(folder, "tolerances", '["motor", 0.10, 0.10,', '["motor", 0.2, 0.2,'),
        SHIPPED | {"MTR1": Tolerance(0.2, 0.2)},
    ),
    "no motor row": (
        lambda folder: drop(folder, "tolerances", "tolerances", {"kind": "motor"}),
        {},
    ),
    "no ac-supply row": (
        lambda folder: drop(folder, "tolerances", "tolerances", {"kind": "ac-supply"}),
        {},
    ),
    "motor in two files": (extra_motor, {}),
}


@pytest.mark.parametrize("case", BREAKS)
def test_each_build_reads_the_tolerance_of_a_type_from_the_data_files(
    folder: Path, tmp_path: Path, case: str
) -> None:
    # `ferrule.hardware.generic` was imported from the shipped files, before the change.
    change, read = BREAKS[case]
    change(folder)
    clear()
    built = test_motors.build(tmp_path, STARTER)
    assert tolerances(built) == read
    # A type gets no tolerance from a broken table, and volts-mismatch is skipped.
    assert "volts-mismatch" not in codes(built)
    assert ("data-file" in codes(built)) == (read == {})


def plain_measures() -> tuple[float, float, float | None]:
    """Return the width of "CR1", the height of its box, and the stem, in the size of a tag."""
    box = fonts.text_box(0, 0, "CR1", "tag")
    return fonts.text_width("CR1", "tag"), box.h, fonts.stem("tag")


@pytest.mark.parametrize("table", ["widths", "extents", "stems"])
def test_a_page_draws_when_the_build_can_read_one_font_table(folder: Path, table: str) -> None:
    shipped_measures = plain_measures()
    name = "stems" if table == "stems" else "helvetica"
    edit(folder, name, f'[{table}]\ncolumns = ["', f'[{table}]\ncolumns = ["x", "')
    clear()
    built = ferrule.build(ferrule.record(PUMP))
    assert len(data_errors(built)) == 1
    size = STYLE.types["tag"].size
    # Only the measure of the broken table is plain.
    plain = {"widths": 3 * 0.65 * size, "extents": size, "stems": None}
    measures = plain_measures()
    for n, key in enumerate(("widths", "extents", "stems")):
        if key == "stems" == table:
            assert measures[n] is None
        elif key == table:
            assert measures[n] == pytest.approx(plain[key])
        else:
            assert measures[n] == shipped_measures[n]
    pages = package(built)
    assert pages.pages
    assert all("<svg" in svg(draw(built, page)) for page in pages.pages)
