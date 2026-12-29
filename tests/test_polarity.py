"""The `polarity` warning about a source whose + and - are wired to an input the wrong way round."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text

import ferrule
from ferrule.findings import Finding
from ferrule.parts import Input, Source

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load, Return, Source
class Card(PlcModule):
    ch1 = Input("CH1+", "CH1-")
    out = Source("I+", "I-")
class Meter(Device):
    # The + side stands second here, so the check reads the signs and not the places.
    reads = Input("-", "+")
class Valve(Device):
    coil = Load("P", Return("M"), polarized=True)
class Plain(Device):
    reads = Input("1", "2")
with Location("Panel"):
    TB1 = Strip("TB1", P=Bank(4), M=Bank(4))
    PLC1, AI1 = Card("PLC1"), Card("AI1")
    MT1, SV1, X1 = Meter("MT1"), Valve("SV1"), Plain("X1")
    CR1, CR2 = ControlRelay("CR1", contacts="DPDT"), ControlRelay("CR2", contacts="DPDT")
with Location("Field"):
    TC1, TC2 = Thermocouple("TC1"), Thermocouple("TC2")
with Sheet("S"):
"""


def warnings(tmp_path: Path, *rows: str) -> list[Finding]:
    """Return the `polarity` findings on *rows*. The only errors are of pins that no row uses."""
    path = tmp_path / "panel.py"
    path.write_text(HEAD + "".join(f"    {row}\n" for row in rows), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    errors = {f.code for f in built.findings if f.level == "error"}
    assert errors <= {"device-unused", "unconnected-pin"}
    return [f for f in built.findings if f.code == "polarity"]


def test_a_thermocouple_wired_backwards_is_a_warning_at_the_row(tmp_path: Path) -> None:
    (one,) = warnings(tmp_path, 'with power(TC1["-"], TC1["+"]): sense(AI1.ch1)')
    assert (one.level, one.message, one.hint) == (
        "warning",
        "AI1.ch1 takes + on AI1:CH1+ and - on AI1:CH1-, but the rows wire AI1:CH1+ to TC1:- and "
        "AI1:CH1- to TC1:+",
        "wire AI1:CH1+ to TC1:+, and AI1:CH1- to TC1:-",
    )
    assert caret_text(one) == "AI1.ch1"


@pytest.mark.parametrize(
    ("rows", "part"),
    [
        (['with power(TC1["-"], TC1["+"]), wire((TB1.P, TB1.M)): sense(AI1.ch1)'], "AI1.ch1"),
        (
            [
                'with power(TC1["+"]): feed(TB1.P)',
                'with power(TC1["-"]): feed(TB1.M)',
                "with power(TB1.M, TB1.P): sense(AI1.ch1)",
            ],
            "AI1.ch1",
        ),
        (['with power(PLC1["I-"], PLC1["I+"]): sense(AI1.ch1)'], "AI1.ch1"),
        (['with power(TC1["+"], TC1["-"]): sense(MT1.reads)'], "MT1.reads"),
        (['with power(PLC1["I-"], ret=PLC1["I+"]): load(SV1)'], "SV1.coil"),
    ],
    ids=["through terminals", "rows to a strip", "analog output", "- listed first", "load"],
)
def test_the_check_follows_the_wires(tmp_path: Path, rows: list[str], part: str) -> None:
    (one,) = warnings(tmp_path, *rows)
    assert one.message.startswith(f"{part} takes + on ")


@pytest.mark.parametrize(
    "row",
    [
        "with power(TC1): sense(AI1.ch1)",
        'with power(TC1["+"], TC1["-"]), wire((TB1.P, TB1.M)): sense(AI1.ch1)',
        'with power(TC1["-"], TC1["+"]): sense(MT1.reads)',
        'with power(TC1["-"], TC1["+"]): sense(X1)',
        # Two thermocouples in series add up, so neither one has both sides on the input.
        'with power(TC1["+"], TC2["-"]): sense(AI1.ch1)',
    ],
)
def test_a_right_wire_and_a_part_without_signs_give_no_warning(tmp_path: Path, row: str) -> None:
    assert warnings(tmp_path, row) == []


def test_a_part_that_contacts_switch_to_either_side_gives_no_warning(tmp_path: Path) -> None:
    rows = (
        "with power(TB1.P, TB1.M): sense(AI1.ch1)",
        'with power(TC1["-"]), wire(CR1.contact[1].no): feed(TB1.P)',
        'with power(TC1["+"]), wire(CR1.contact[2].no): feed(TB1.M)',
        'with power(TC1["+"]), wire(CR2.contact[1].no): feed(TB1.P)',
        'with power(TC1["-"]), wire(CR2.contact[2].no): feed(TB1.M)',
    )
    assert warnings(tmp_path, *rows) == []
    # Without CR2, the contacts only make the reversed pair.
    assert len(warnings(tmp_path, *rows[:3])) == 1


@pytest.mark.parametrize(
    ("part", "marks"),
    [
        (Source("+", "-"), ("+", "-")),
        (Input("TC1-", "TC1+"), ("TC1+", "TC1-")),
        (Input("CH1+", "CH2-"), None),
        (Input("+", "-", "SH"), None),
        (Source("+24V", "0V"), None),
        (Input("1", "2"), None),
    ],
)
def test_the_signs_of_two_names_say_which_pin_is_plus(
    part: Source | Input, marks: tuple[str, str] | None
) -> None:
    assert part.marks == marks
