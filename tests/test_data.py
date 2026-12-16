"""The data files in ferrule.data: every row names its source."""

from __future__ import annotations

import tomllib
from importlib.resources import files

import pytest

from ferrule.data import data_files, problems, tolerance


def parsed(name: str) -> dict:
    # Read through importlib.resources, as an installed wheel would be.
    return tomllib.loads(files("ferrule.data").joinpath(f"{name}.toml").read_text(encoding="utf-8"))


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
