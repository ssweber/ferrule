"""The data files in ferrule.data: every row names its source, and the build reads ratings."""

from __future__ import annotations

import functools
import tomllib
from importlib.resources import files
from pathlib import Path

import pytest

import ferrule
from ferrule.data import (
    Rating,
    Source,
    data_files,
    draw_row,
    max_row,
    overlaps,
    problems,
    ratings,
    tolerance,
    volts_row,
)
from ferrule.quantities import Amps, Voltage, Watts

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


def parsed(name: str) -> dict:
    # Read through importlib.resources, as an installed wheel would be.
    return tomllib.loads(files("ferrule.data").joinpath(f"{name}.toml").read_text(encoding="utf-8"))


def test_the_data_files_are_found() -> None:
    assert "automationdirect" in data_files()


@pytest.mark.parametrize("name", data_files())
def test_each_data_file_follows_the_rules(name: str) -> None:
    assert problems(parsed(name)) == []


def test_no_part_number_is_in_two_data_files() -> None:
    assert overlaps({name: parsed(name) for name in data_files()}) == []


SOURCE = """
[sources.sheet]
publisher = "AutomationDirect"
title = "Spec sheet"
page = "tCLP-97"
retrieved = 2026-12-04
url = "https://example.com/sheet.pdf"
"""

TABLE = """
[ratings]
columns = ["part", "rating", "value", "unit", "source"]
rows = [["P1", "output_max_per_point", 0.1, "A", "sheet"]]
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
    (SOURCE + TABLE.replace('"A", "sheet"', '"A", "other"'), "row 1 of ratings names no source"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"A", ["sheet"]'), "row 1 of ratings names no source"),
    (SOURCE + TABLE.replace(', "unit", "source"]', ', "unit"]'), "has no source column"),
    (SOURCE + TABLE.replace('"unit", ', ""), "has no unit column"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"sheet"'), "row 1 of ratings has 4 values for 5"),
    (SOURCE + "[ratings]\nrows = []\n", "table ratings needs columns and rows"),
    ('ratings = "none"\n' + SOURCE, "table ratings needs columns and rows"),
    (SOURCE + TABLE.replace('rows = [["P1"', 'rows = ["P1"').replace('"sheet"]]', '"sheet"]'), "write each row as a list of values"),
    (SOURCE + TABLE.replace("rows = [", "rows = 1 #"), "write rows as a list"),
    (SOURCE + TABLE.replace('columns = ["part", "rating", "value", "unit", "source"]', 'columns = "part, rating, value, unit, source"'), "write columns as a list"),
    (SOURCE + TABLE.replace("0.1", '"0.1"'), "write the value of output_max_per_point as a number"),
    (SOURCE + TABLE.replace("0.1", "true"), "write the value of output_max_per_point as a number"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"amps", "sheet"'), "is not one of A, mA, s, ms, W, mW"),
    (SOURCE + TABLE.replace('"A", "sheet"', '["A"], "sheet"'), "is not one of A, mA, s, ms, W, mW"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_draw").replace('"A", "sheet"', '"mw", "sheet"'), "the unit of coil_draw is not one of"),
    (SOURCE + TABLE.replace('"P1"', '""'), "row 1 of ratings needs a part and a rating"),
    (SOURCE + TABLE.replace('"sheet"]]', '"sheet"], ["P1", "output_max_per_point", 0.2, "A", "sheet"]]'), "row 2 of ratings repeats output_max_per_point of P1"),
    (SOURCE + TABLE.replace("output_max_per_point", "output_inrush_max"), "P1 has output_inrush_max and no output_inrush_time"),
    (SOURCE + TABLE.replace("output_max_per_point", "output_inrush_time").replace('"A"', '"ms"'), "P1 has output_inrush_time and no output_inrush_max"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"W", "sheet"'), "write output_max_per_point in A or mA, not W"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"VA", "sheet"'), "write output_max_per_point in A or mA, not VA"),
    (SOURCE + TABLE.replace('"A", "sheet"', '"ms", "sheet"'), "write output_max_per_point in A or mA, not ms"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_draw").replace('"A"', '"s"'), "write coil_draw in A, mA, W, mW or VA, not s"),
    (SOURCE + TABLE.replace('["P1", "output_max_per_point", 0.1, "A", "sheet"]', '["P1", "output_inrush_max", 150, "ms", "sheet"], ["P1", "output_inrush_time", 10, "ms", "sheet"]'), "write output_inrush_max in A or mA, not ms"),
    (SOURCE + TABLE.replace('["P1", "output_max_per_point", 0.1, "A", "sheet"]', '["P1", "output_inrush_max", 150, "mA", "sheet"], ["P1", "output_inrush_time", 10, "mA", "sheet"]'), "write output_inrush_time in s or ms, not mA"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_volts"), "write coil_volts in VDC or VAC, not A"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_volts").replace('"A"', '"vdc"'), "the unit of coil_volts is not one of"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_draw").replace('"A"', '"VDC"'), "write coil_draw in A, mA, W, mW or VA, not VDC"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_volts").replace('0.1, "A"', '0, "VDC"'), "write coil_volts as a voltage above 0"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_volts").replace('0.1, "A"', '-24, "VDC"'), "write coil_volts as a voltage above 0"),
    (SOURCE + TABLE.replace("output_max_per_point", "coil_volts").replace('0.1, "A"', 'inf, "VAC"'), "write coil_volts as a voltage above 0"),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [[18, "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["18 AWG", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["5/0", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
    (SOURCE + '[sizes]\ncolumns = ["awg", "source"]\nrows = [["014", "sheet"]]\n', 'row 1 of sizes: write awg as text, such as "18" or "1/0"'),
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


def test_an_inrush_limit_with_its_time_follows_the_rules() -> None:
    rows = '["P1", "output_inrush_max", 150, "mA", "sheet"], ["P1", "output_inrush_time", 10, "ms", "sheet"]'
    table = TABLE.replace('["P1", "output_max_per_point", 0.1, "A", "sheet"]', rows)
    assert problems(tomllib.loads(SOURCE + table)) == []


def test_a_part_number_in_two_files_is_reported() -> None:
    one = tomllib.loads(SOURCE + TABLE)
    other = tomllib.loads(SOURCE + TABLE.replace("output_max_per_point", "logic_draw"))
    assert overlaps({"maker": one, "other": other}) == ["part P1 is in maker and other"]


def test_a_part_with_no_rows_has_no_ratings() -> None:
    assert ratings("C0-99XX") == ()


@pytest.mark.parametrize(
    ("unit", "unit_fits"),
    [("A", True), ("mA", True), ("W", True), ("mW", True), ("VA", True), ("s", False)],
)
def test_a_draw_row_takes_a_current_or_a_power(unit: str, unit_fits: bool) -> None:
    table = TABLE.replace("output_max_per_point", "coil_draw").replace('"A"', f'"{unit}"')
    assert (problems(tomllib.loads(SOURCE + table)) == []) == unit_fits


@pytest.mark.parametrize(
    ("unit", "unit_fits"), [("VDC", True), ("VAC", True), ("A", False), ("mW", False)]
)
def test_a_volts_row_takes_a_dc_or_an_ac_voltage(unit: str, unit_fits: bool) -> None:
    table = TABLE.replace("output_max_per_point", "coil_volts").replace('"A"', f'"{unit}"')
    assert (problems(tomllib.loads(SOURCE + table)) == []) == unit_fits


def test_a_vac_volts_row_reads_as_an_ac_voltage(monkeypatch: pytest.MonkeyPatch) -> None:
    # No data file holds a VAC row yet, so part number X-1 gets one here.
    source = Source("Maker", "Sheet", "1", "2026-12-04", url="https://example.com")
    rows = {**ferrule.data._ratings(), "X-1": (Rating("coil_volts", 120, "VAC", source),)}
    monkeypatch.setattr(ferrule.data, "_ratings", lambda: rows)
    # A cache of its own, so that the real cache never holds X-1.
    monkeypatch.setattr(ferrule.data, "_typed", functools.cache(ferrule.data._typed.__wrapped__))
    assert volts_row("X-1", "coil") == Voltage(120, 120, ac=True, dc=False)


def test_rows_read_as_the_quantity_that_a_calculation_reads() -> None:
    assert draw_row("RS4N-DE", "coil") == Watts(0.2)
    assert volts_row("RS4N-DE", "coil") == Voltage(24, 24, ac=False, dc=True)
    assert volts_row("C0-10DD2E-D", "logic") is None
    assert draw_row("C0-10DD2E-D", "logic") == Amps(0.12)
    assert draw_row("C0-10DD2E-D", "coil") is None
    found = max_row("C0-10DD2E-D", "output_max_per_point")
    assert found is not None
    assert (found[0], found[1].page) == (Amps(0.1), "tCLP-97")
    assert max_row("RS4N-DE", "output_max_per_point") is None


@pytest.mark.parametrize(
    ("value", "unit", "base", "base_unit"),
    [
        (0.1, "A", 0.1, "A"),
        (150, "mA", 0.15, "A"),
        (10, "ms", 0.01, "s"),
        (2, "s", 2, "s"),
        (200, "mW", 0.2, "W"),
        (1.5, "W", 1.5, "W"),
        (7, "VA", 7, "VA"),
        (24, "VDC", 24, "VDC"),
        (120, "VAC", 120, "VAC"),
    ],
)
def test_a_rating_reads_in_its_base_unit(
    value: float, unit: str, base: float, base_unit: str
) -> None:
    rating = Rating("x", value, unit, Source("P", "T", "1", "2026-12-04", url="https://e.com"))
    assert (rating.base, rating.base_unit) == (base, base_unit)


def test_the_rs4n_de_coil_rows_read_from_the_rb105_de_section() -> None:
    draw, volts = ratings("RS4N-DE")
    assert (draw.name, draw.value, draw.unit, draw.base, draw.base_unit) == (
        "coil_draw",
        200,
        "mW",
        0.2,
        "W",
    )
    assert (volts.name, volts.value, volts.unit) == ("coil_volts", 24, "VDC")
    rb105 = Source(
        publisher="AutomationDirect",
        title="Relays and Timers",
        page="PDF page 3, RB105-DE Card Relay Specifications",
        retrieved="2026-12-04",
        url="https://cdn.automationdirect.com/static/specs/emcardrelays.pdf",
    )
    assert draw.source == volts.source == rb105


def test_tumbler_shows_each_rating_with_its_source() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    shown = {
        (d.tag, r.name): (r.value, r.unit, r.source.cite) for d in built.devices for r in d.ratings
    }
    sheet = "AutomationDirect, CLICK PLCs"
    rb105 = "AutomationDirect, Relays and Timers, PDF page 3, RB105-DE Card Relay Specifications"
    assert shown == {
        ("PLC1", "output_max_per_point"): (0.1, "A", f"{sheet}, tCLP-97"),
        ("PLC1", "output_max_per_common"): (0.6, "A", f"{sheet}, tCLP-97"),
        ("PLC1", "output_inrush_max"): (150, "mA", f"{sheet}, tCLP-97"),
        ("PLC1", "output_inrush_time"): (10, "ms", f"{sheet}, tCLP-97"),
        ("PLC1", "logic_draw"): (120, "mA", f"{sheet}, tCLP-19"),
        ("AI2", "logic_draw"): (25, "mA", f"{sheet}, tCLP-20"),
        ("R5-8", "coil_draw"): (200, "mW", rb105),
        ("R5-8", "coil_volts"): (24, "VDC", rb105),
    }
    plc1 = next(d for d in built.as_dict()["devices"] if d["tag"] == "PLC1")
    assert plc1["ratings"][0]["source"] == {
        "publisher": "AutomationDirect",
        "title": "CLICK PLCs",
        "page": "tCLP-97",
        "retrieved": "2026-12-04",
        "url": "https://cdn.automationdirect.com/static/specs/c010dd2ed.pdf",
        "edition": None,
    }
