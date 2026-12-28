"""A row that ends at a screw, or at the minus of another supply: one finding, whose hint works."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from test_build import build_all

from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load, Return, Through

class PLC(PlcModule):
    logic = Load("24V", Return("0V"), symbol="plc_power", default=True)
    x1 = Input("X1", symbol="plc_input", address="X001")
    y1 = Through("V1", "Y1", symbol="plc_output", address="Y001", symmetric=True)
    y2 = Through("V1", "Y2", symbol="plc_output", address="Y002", symmetric=True)
    y3 = Through("V2", "Y3", symbol="plc_output", address="Y003", symmetric=True)

with Location("Panel"):
    L, N = Rail.supply("L1", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    TB1 = Strip("TB1", Z=Bank(4))
    plc = PLC("PLC1")
    CR1 = ControlRelay("CR1")
    PL1, PL2, PL3 = PilotLight("PL1"), PilotLight("PL2"), PilotLight("PL3")
P1, M1 = PS1.pos("24V"), PS1.neg("0V")
"""
ROWS = """\
with Sheet("S"):
    with power(L, ret=N):
        load(PS1)
        load(PS2)
    with power(P1, ret=M1):
        load(plc)
        load(CR1)
"""
OUTPUTS = """\
    with power({start}, ret=M1):
        with wire(plc.y1): load(PL1)
        with wire(plc.y2): load(PL2)
        with wire(plc.y3): load(PL3)
"""
LAMP = "    with power(PS2.pos, ret=PS2.neg): load(PL1)\n"


def errors(tmp_path: Path, *parts: str) -> Sequence[Finding]:
    """Return the errors of the drawing with *parts* after `HEAD`."""
    _, built = build_all(tmp_path, HEAD + "".join(parts))
    return [f for f in built.findings if f.level == "error"]


def at_screw(end: str) -> str:
    return f"    with power(P1), wire(CR1): {end}\n"


# ── a screw ─────────────────────────────────────────────────────────────

NAMES = "NAME is the terminal that the row ends on, or the `as` name of its wire"
SCREWS = {
    "the common of two outputs": (
        'feed(plc["V1"])',
        f'connect the screw with plc.pin("V1", NAME). {NAMES}',
    ),
    "the common of one output": ('feed(plc["V2"])', "write feed(plc.y3)"),
    "a load() at an output": ('load(plc["V2"])', "write feed(plc.y3)"),
    "a load() at the common": (
        'load(plc["V1"])',
        f'connect the screw with plc.pin("V1", NAME). {NAMES}',
    ),
    "a coil": ('load(CR1["A1"])', "write load(CR1.coil)"),
    "a feed() at a coil": ('feed(CR1["A1"])', "write load(CR1.coil)"),
    "the far side of a contact": (
        'feed(CR1["14"])',
        f'connect the screw with CR1.pin("14", NAME). {NAMES}',
    ),
    "a load() at the far side of an output": (
        'load(plc["Y3"])',
        f'connect the screw with plc.pin("Y3", NAME). {NAMES}',
    ),
    "a feed() at a lamp": ('feed(PL1["X2"])', "write load(PL1.lamp)"),
    "a feed() at a supply input": ('feed(plc["24V"])', "write load(plc.logic)"),
    "a feed() at an input": ('feed(plc["X1"])', "write sense(plc.x1)"),
}


@pytest.mark.parametrize(("end", "hint"), SCREWS.values(), ids=SCREWS)
def test_the_hint_for_a_screw_names_what_works(tmp_path: Path, end: str, hint: str) -> None:
    (found,) = [f for f in errors(tmp_path, ROWS, at_screw(end)) if f.code == "bad-item"]
    assert found.hint == hint


def test_the_hint_names_the_terminal_that_a_pin_connects_the_screw_to(tmp_path: Path) -> None:
    pinned = 'plc.pin(("V1", "V2"), TB1.Z)\n'
    rows = OUTPUTS.format(start="TB1.Z")
    found = errors(tmp_path, pinned, ROWS, at_screw('feed(plc["V1"])'), rows)
    (screw,) = [f for f in found if f.code == "bad-item"]
    assert screw.hint == "end the row where .pin() connects the screw, with feed(TB1.Z)"


@pytest.mark.parametrize(
    ("pinned", "row"),
    [
        ('plc.pin(("V1", "V2"), P1)\n', at_screw('feed(plc["V1"])')),
        ('plc.pin("V1", PS2.pos)\n', at_screw('feed(plc["V1"])')),
        ("", at_screw('feed(plc["V1"])').replace(":", " as FED:") + 'plc.pin("V1", FED)\n'),
        # The lamp fits the screw, but the `.pin()` already connects it.
        ('PL1.pin("X1", P1)\n', at_screw('feed(PL1["X1"])')),
    ],
    ids=["a rail", "a supply output", "an as name", "a lamp"],
)
def test_the_hint_asks_for_no_second_pin(tmp_path: Path, pinned: str, row: str) -> None:
    (screw,) = [f for f in errors(tmp_path, pinned, ROWS, row) if f.code == "bad-item"]
    assert screw.hint == "a .pin() connects this screw already, so remove the feed()"


@pytest.mark.parametrize(
    "parts",
    [
        # The terminal that the row ends on.
        (
            'plc.pin(("V1", "V2"), TB1.Z)\n',
            ROWS,
            at_screw("feed(TB1.Z)"),
            OUTPUTS.format(start="TB1.Z"),
        ),
        # The `as` name of its wire.
        (
            ROWS,
            "    with power(P1), wire(CR1) as FED: ...\n",
            OUTPUTS.format(start="FED"),
            'plc.pin(("V1", "V2"), FED)\n',
        ),
    ],
    ids=["terminal", "as name"],
)
def test_what_the_hint_for_a_screw_names_builds(tmp_path: Path, parts: tuple[str, ...]) -> None:
    unused = {"PS2:+", "PS2:-", "PLC1:X1"}
    left = [f for f in errors(tmp_path, *parts) if not any(pin in f.message for pin in unused)]
    assert left == []


# ── the minus of another supply ─────────────────────────────────────────


@pytest.mark.parametrize("verb", ["feed", "load", "sense"])
@pytest.mark.parametrize(
    ("end", "named"),
    [("M1", "M1"), ("PS1.neg", "PS1.neg"), ('PS1.neg("0V")', "PS1.neg"), ('M1("0V")', "PS1.neg")],
)
def test_a_row_between_two_minus_outputs_is_one_error(
    tmp_path: Path, end: str, named: str, verb: str
) -> None:
    rows = f"{ROWS}{LAMP}    with power(PS2.neg): {verb}({end})\n"
    on_row = [f for f in errors(tmp_path, rows) if f.where.line == (HEAD + rows).count("\n")]
    (found,) = on_row
    assert found.code == "wrong-verb"
    assert found.hint == (
        f'write PS2.pin("-", {named}), or end a row from each of the two minus outputs on one bank'
    )


@pytest.mark.parametrize("last", [False, True], ids=["pin first", "pin last"])
def test_a_minus_with_a_pin_gets_no_second_one(tmp_path: Path, last: bool) -> None:
    rows = f"{ROWS}{LAMP}    with power(PS2.neg): feed(M1)\n"
    pin = 'PS2.pin("-", TB1.Z)\n'
    found = errors(tmp_path, *((rows, pin) if last else (pin, rows)))
    (wrong,) = [f for f in found if f.code == "wrong-verb"]
    assert wrong.hint == "end a row from each of the two minus outputs on one bank"


def test_a_row_from_each_minus_to_one_bank_ties_the_two(tmp_path: Path) -> None:
    rows = "    with power(PS2.neg): feed(TB1.Z)\n    with power(M1): feed(TB1.Z)\n"
    _, built = build_all(tmp_path, f"{HEAD}{ROWS}{LAMP}{rows}")
    points = {d.tag: d.points for d in built.devices}
    assert points["PS1"]["-"] == points["PS2"]["-"]
    assert "shared-minus" in {f.code for f in built.findings}
    line = (HEAD + ROWS + LAMP).count("\n")
    assert not [f for f in built.findings if f.level == "error" and f.where.line > line]


def test_the_pin_that_the_hint_names_ties_the_two(tmp_path: Path) -> None:
    text = f'{HEAD}PS2.pin("-", M1)\n{ROWS}{LAMP}'
    _, built = build_all(tmp_path, text)
    points = {d.tag: d.points for d in built.devices}
    assert points["PS1"]["-"] == points["PS2"]["-"]
    assert "shared-minus" in {f.code for f in built.findings}
    assert not {"two-sources", "pin-two-points", "wrong-verb"} & {f.code for f in built.findings}


@pytest.mark.parametrize(
    ("start", "end"),
    [("PS2.pos", "M1"), ("PS2.neg", "P1"), ("PS2.pos", "P1"), ("L", "M1"), ("PS1.neg", "PS1.neg")],
)
def test_no_other_two_sources_get_the_hint_to_join_them(
    tmp_path: Path, start: str, end: str
) -> None:
    rows = f"{ROWS}    with power({start}): feed({end})\n"
    (found,) = [f for f in errors(tmp_path, rows) if f.code == "wrong-verb"]
    assert found.hint == f"start from it with power({end})"


@pytest.mark.parametrize("end", ['plc.y3("9")', 'CR1.coil("9")', 'CR1("9")'])
def test_a_number_on_a_part_that_a_row_ends_on_stays_an_error(tmp_path: Path, end: str) -> None:
    rows = f"{ROWS}    with power(P1), wire(CR1): feed({end})\n"
    assert "label-endpoint" in {f.code for f in errors(tmp_path, rows)}
