"""The data files in ferrule.data: every row names its source, and a broken file is a finding."""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path

import pytest
import test_motors
import test_protection

import ferrule
import ferrule.data
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.data import (
    TABLES,
    awg_sizes,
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
    (SOURCE + TABLE.replace("7,", '"7",'), "row 1 of sizes: write amps as a number, such as 10"),
    (SOURCE + TABLE.replace("7,", "true,"), "row 1 of sizes: write amps as a number, such as 10"),
    (SOURCE + TABLE.replace("[sizes]", "[minimum_size]"), "table minimum_size has no circuit, run, section column"),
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
    (TOLERANCES.replace('"motor"', '""'), "row 1 of tolerances needs a kind"),
    (TOLERANCES.replace("0.1, 0.1", "-0.1, 0.1"), "write minus of motor as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "0.1, 1.5"), "write plus of motor as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", '"0.1", 0.1'), "write minus of motor as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "true, 0.1"), "write minus of motor as a number from 0 to 1"),
    (TOLERANCES.replace("0.1, 0.1", "nan, 0.1"), "write minus of motor as a number from 0 to 1"),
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
        "nec.toml, the build ignores this table and skips the checks that need it."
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
    starter = test_motors.starter(
        'hp=5, fla=7.6, volts="460vac"', overload="amps=(9, 12)", contactor="hp=5"
    )
    gauges = '[gauges]\n"SV2:1" = "18 AWG"\n"SV1:1" = "22 AWG"\n'
    return [
        ferrule.build(ferrule.record(PUMP)),
        test_motors.build(tmp_path / "motor", starter),
        test_protection.build(tmp_path / "fuse", test_protection.devices("amps=10"), lock=gauges),
    ]


READ = [(name, table) for name, tables in TABLES.items() for table in tables]


@pytest.mark.parametrize(("name", "table"), READ, ids=[f"{n}-{t}" for n, t in READ])
def test_each_table_that_ferrule_reads_is_ignored_when_it_is_broken(
    folder: Path, tmp_path: Path, name: str, table: str
) -> None:
    # Each table starts with its header and then its columns, and the last column is source.
    line = header(folder, name, table)
    more = count(len(rows(name, table)) - 1, "more problem")
    edit(folder, name, f'[{table}]\ncolumns = ["', f'[{table}]\ncolumns = ["x", "')
    clear()
    for built in build_all(tmp_path):
        # One finding for the table, though each of its rows has the problem.
        (error,) = data_errors(built)
        assert (Path(error.where.file).name, error.where.line) == (f"{name}.toml", line)
        assert error.message.startswith(f"Row 1 of {table} has ")
        assert f"columns. It has {more}. Until you correct" in error.message
        assert "lock-value" not in {f.code for f in built.findings}
    assert rows(name, table) == ()
    assert [(f, t) for f, t in READ if rows(f, t) == ()] == [(name, table)]


def test_text_that_is_not_toml_hides_the_whole_file(folder: Path) -> None:
    edit(folder, "nec", "[ampacity]\n", "[ampacity]\nthis is not toml\n")
    (problem,) = data_problems()
    assert (problem.table, problem.line) == ("", header(folder, "nec", "ampacity") + 1)
    assert problem.text.startswith("the file is not TOML: ")
    assert overload_max() == ()
    built = ferrule.build(ferrule.record(PUMP))
    assert data_errors(built)[0].message.endswith(
        "Until you correct nec.toml, the build ignores the whole file and skips the checks that "
        "need it."
    )


def test_a_broken_source_hides_each_table_that_cites_it(folder: Path) -> None:
    edit(folder, "nec", 'page = "', 'pages = "')
    (problem,) = data_problems()
    assert (problem.table, problem.line, problem.text) == (
        "sources.nec-310-16",
        header(folder, "nec", "sources.nec-310-16"),
        "source nec-310-16 has no page",
    )
    assert rows("nec", "ampacity") == ()
    assert rows("nec", "ampacity_mi_mtw") == ()
    assert rows("nec", "conductor_protection") != ()
    built = ferrule.build(ferrule.record(PUMP))
    assert "ignores each table that cites this source" in data_errors(built)[0].message


def test_a_missing_file_and_a_missing_table_are_problems(folder: Path) -> None:
    (folder / "nfpa79.toml").unlink()
    edit(folder, "nec", "[overload_max]", "[overload_most]")
    assert [(Path(p.path).name, p.table, p.text) for p in data_problems()] == [
        ("nec.toml", "overload_max", "the file has no table overload_max"),
        ("nfpa79.toml", "", "the file is missing"),
    ]


def test_a_gauge_in_the_lock_reads_when_no_ampacity_table_does(folder: Path) -> None:
    edit(folder, "nec", 'page = "', 'pages = "')
    edit(folder, "nfpa79", '[ampacity]\ncolumns = ["', '[ampacity]\ncolumns = ["x", "')
    assert awg_sizes() == ()
    assert listed_size("16") and listed_size("1/0") and not listed_size("5/0")


def test_a_broken_tolerances_table_never_stops_a_run(folder: Path, tmp_path: Path) -> None:
    edit(folder, "tolerances", '["motor", 0.10', '["motor", 1.10')
    assert (tolerance("motor"), tolerance("ac-supply")) == (None, None)
    # Some file has a problem, so a kind that no file lists may be in the broken table.
    assert tolerance("lamp") is None
    for built in build_all(tmp_path):
        assert "volts-mismatch" not in {f.code for f in built.findings}


def test_a_tolerance_in_two_files_is_a_problem(folder: Path) -> None:
    text = shipped("tolerances").replace('"contactor-coil", 0.15', '"lamp", 0.15')
    (folder / "lamps.toml").write_text(text, encoding="utf-8")
    assert [(Path(p.path).name, p.table, p.text) for p in data_problems()] == [
        ("tolerances.toml", "tolerances", "tolerance motor is in lamps.toml too. Keep one."),
        ("tolerances.toml", "tolerances", "tolerance ac-supply is in lamps.toml too. Keep one."),
    ]
    assert (tolerance("motor"), tolerance("lamp")) == (None, (0.15, 0.10))


def test_a_page_draws_when_the_build_can_read_no_font_table(folder: Path) -> None:
    for name, table in (("helvetica", "widths"), ("helvetica", "extents"), ("stems", "stems")):
        edit(folder, name, f'[{table}]\ncolumns = ["', f'[{table}]\ncolumns = ["x", "')
    clear()
    built = ferrule.build(ferrule.record(PUMP))
    assert len(data_errors(built)) == 3
    size = STYLE.types["tag"].size
    assert fonts.text_width("CR1", "tag") == pytest.approx(3 * 0.65 * size)
    assert fonts.stem("tag") is None
    pages = package(built)
    assert pages.pages
    assert all("<svg" in svg(draw(built, page)) for page in pages.pages)
