"""The voltage that an input is made for, compared with the voltage between the input and its common."""

from __future__ import annotations

from pathlib import Path

import pytest

import ferrule
from ferrule.built import BuiltProject

# 120 VAC, 24 VDC from PS1, 24 VDC from PS2 whose minus is apart, and 24 VAC from T1.
PANEL = """\
from ferrule import *
from ferrule.device import Device, Each
from ferrule.hardware.automationdirect import C0_10DD2E_D, C0_16ND3
from ferrule.hardware.generic import ControlRelay, LimitSwitch, PlcModule, PowerSupply, Transformer
from ferrule.parts import Group, Input, Joins, Pin

class Card(PlcModule):
    x = Each()
    com = Pin("COM")
    def define(self):
        return super().define() | {{
            "x[1]": Input("1", {states}),
            "x[2]": Input("2", {states}),
            "inputs": Group("x", common="COM"),
        }}

class One(Device):
    run = Input("5", {states})
    com = Pin("6")
    inputs = Group("run", common="6")

class Pair(Device):
    run = Input("5", "6", {states})

with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    T1 = Transformer("T1", primary="120vac", secondary="24vac")
    V24, M24 = PS1.pos("24V"), PS1.neg("0V")
    P2, M2 = PS2.pos("P2"), PS2.neg("M2")
    A, B = T1.x1("A"), T1.x2("B")
    door = LimitSwitch("LS1")
    {device}

with Sheet("Control"):
    with power(L, ret=N):
        load(PS1)
        load(PS2)
    with power(L, N): load(T1)
    {row}
"""

CARD = 'DI1 = Card("DI1").pin("COM", {common}).spare("2")'
ROW = "with power({start}), wire(door.no): sense(DI1.x[1])"
CPU = (
    'DI1 = C0_10DD2E_D("PLC1").pin({{("C2", "0V"): M24, "24vdc": V24, Earth: PE, "C1": {common}}})'
    '.spare("X2..X8", "Y1..Y6", "V1", "C0", "V2", "ETH")'
)


def build(
    tmp_path: Path, device: str, row: str, states: str = 'volts="21.6..26.4vdc"'
) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(PANEL.format(states=states, device=device, row=row), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def mismatches(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the level and the message of each `volts-mismatch`, after checking for other errors.

    The outputs of a supply that the drawing doesn't use are `unconnected-pin` errors.
    """
    known = ("volts-mismatch", "unconnected-pin")
    errors = [f.message for f in built.findings if f.level == "error" and f.code not in known]
    assert errors == []
    return [(f.level, f.message) for f in built.findings if f.code == "volts-mismatch"]


def test_a_24_vdc_input_of_a_click_on_120_vac_is_an_error(tmp_path: Path) -> None:
    built = build(tmp_path, CPU.format(common="N"), ROW.format(start="L"))
    assert mismatches(built) == [
        (
            "error",
            "C0_10DD2E_D says that PLC1.x[1] is built for 21.6..26.4 VDC, but PLC1.x[1] is wired "
            "across 120 VAC from L and N",
        )
    ]
    (found,) = [f for f in built.findings if f.code == "volts-mismatch"]
    assert found.hint == (
        "wire DI1.x[1] across 21.6..26.4 VDC, or use a part that is built for 120 VAC"
    )


@pytest.mark.parametrize(("start", "common"), [("V24", "M24"), ("M24", "V24")])
def test_a_24_vdc_input_on_24_vdc_is_right_both_ways_round(
    tmp_path: Path, start: str, common: str
) -> None:
    """The common of a sinking input is on 0 V, and that of a sourcing input on 24 V."""
    built = build(tmp_path, CPU.format(common=common), ROW.format(start=start))
    assert mismatches(built) == []


def test_an_input_module_states_its_voltage_too(tmp_path: Path) -> None:
    device = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({"24vdc": V24, "0V": M24, Earth: PE})'
        '.spare("C1", "X1..X4", "C2", "X5..X8", "Y1..Y6", "V1", "C0", "V2", "ETH"); '
        'DI1 = C0_16ND3("DI1", cpu=PLC1).pin("C4", B)'
        '.spare("C1", "C2", "C3", "1..15")'
    )
    built = build(tmp_path, device, "with power(A), wire(door.no): sense(DI1.x[16])")
    ((level, message),) = mismatches(built)
    assert level == "error"
    assert message.endswith("DI1.x[16] is wired across 24 VAC from T1")


@pytest.mark.parametrize(
    ("states", "start", "common", "wrong"),
    [
        ('volts="21.6..26.4vdc"', "A", "B", "24 VAC from T1"),
        ('volts="24vac/dc"', "A", "B", None),
        ('volts="24vac/dc"', "M24", "V24", None),
        ('volts="12..24vdc"', "V24", "M24", None),
        ('volts="12..24vdc"', "L", "N", "120 VAC from L and N"),
        ('volts="85..132vac"', "L", "N", None),
        ('volts="85..132vac"', "V24", "M24", "24 VDC from PS1"),
        # A tolerance has to hold the swing of the AC supply, as on a load.
        ('volts="120vac", tolerance=0.15', "L", "N", None),
        ('volts="120vac", tolerance=0.01', "L", "N", "120 VAC ±5% (114..126 V) from L and N"),
        # An input that states no voltage is not checked.
        ("", "L", "N", None),
    ],
)
def test_an_input_is_checked_against_the_voltage_or_the_range_that_it_states(
    tmp_path: Path, states: str, start: str, common: str, wrong: str | None
) -> None:
    built = build(tmp_path, CARD.format(common=common), ROW.format(start=start), states)
    found = mismatches(built)
    assert [level for level, _ in found] == ([] if wrong is None else ["error"])
    assert all(message.endswith(f"but is wired across {wrong}") for _, message in found)


def test_the_finding_on_a_class_with_no_part_number_points_at_its_volts(tmp_path: Path) -> None:
    device = 'DI1 = One("DI1").pin("6", N)'
    built = build(tmp_path, device, "with power(L), wire(door.no): sense(DI1.run)", 'volts="24vdc"')
    assert mismatches(built) == [
        ("error", "DI1 is built for 24 VDC but is wired across 120 VAC from L and N")
    ]
    (found,) = [f for f in built.findings if f.code == "volts-mismatch"]
    text = (tmp_path / "panel.py").read_text(encoding="utf-8").splitlines()
    assert text[found.where.line - 1] == '    run = Input("5", volts="24vdc")'
    assert found.hint == 'change volts= to "120vac", or wire DI1 across 24 VDC'


@pytest.mark.parametrize(("start", "back", "count"), [("L", "N", 1), ("V24", "M24", 0)])
def test_an_input_of_two_pins_is_checked_between_them(
    tmp_path: Path, start: str, back: str, count: int
) -> None:
    row = f"with power({start}), wire(door.no) as X: ...\n    with power(X, {back}): sense(DI1.run)"
    assert len(mismatches(build(tmp_path, 'DI1 = Pair("DI1")', row))) == count


@pytest.mark.parametrize(("start", "count"), [("L", 1), ("V24", 0)])
def test_an_input_gets_the_voltage_that_a_relay_contact_brings(
    tmp_path: Path, start: str, count: int
) -> None:
    common = {"L": "N", "V24": "M24"}[start]
    device = f'CR1 = ControlRelay("CR1", volts="24vdc"); {CARD.format(common=common)}'
    row = (
        f"with power(V24, ret=M24): load(CR1)\n"
        f"    with power({start}), wire(door.no, CR1): sense(DI1.x[1])"
    )
    assert len(mismatches(build(tmp_path, device, row))) == count


@pytest.mark.parametrize(
    ("start", "common"),
    [("V24", "M2"), ("L", "M24"), ("L", "PE"), ("V24", "PE")],
    ids=["other-dc-supply", "ac-to-dc-supply", "ac-to-earth", "dc-to-earth"],
)
def test_no_voltage_is_worked_out_to_another_supply_or_to_earth(
    tmp_path: Path, start: str, common: str
) -> None:
    built = build(tmp_path, CARD.format(common=common), ROW.format(start=start))
    assert [f for f in built.findings if f.code == "volts-mismatch"] == []


def test_an_input_that_can_get_a_right_and_a_wrong_voltage_is_a_warning(tmp_path: Path) -> None:
    """Which of the two it gets depends on which contacts are closed."""
    device = 'S1, S2, S3 = (LimitSwitch(f"S{n}") for n in (1, 2, 3)); DI1 = Card("DI1").spare("2")'
    row = (
        "with power(V24), wire(door.no) as X: ...\n"
        "    with power(M24), wire(S1.no) as C: ...\n"
        "    with power(X): sense(DI1.x[1])\n"
        '    DI1.pin("COM", C)\n'
        '    S2.pin("13", L).pin("14", X)\n'
        '    S3.pin("13", N).pin("14", C)'
    )
    ((level, message),) = mismatches(build(tmp_path, device, row))
    assert level == "warning"
    assert message.endswith("but it can also get 120 VAC from L and N")


@pytest.mark.parametrize(
    ("joined", "count"), [("", 1), ('    both = Joins("C1", "C2")\n', 1)], ids=["apart", "joined"]
)
def test_two_commons_of_one_group_count_only_against_the_input(
    tmp_path: Path, joined: str, count: int
) -> None:
    """120 VAC between two commons is no voltage across an input."""
    device = 'DI1 = Two("DI1").pin("C1", N)' + ("" if joined else '.pin("C2", L)')
    path = tmp_path / "panel.py"
    text = PANEL.format(states="", device=device, row="with power(L), wire(door.no): sense(DI1.x1)")
    two = (
        "class Two(Device):\n"
        '    x1 = Input("X1", volts="24vdc")\n'
        '    c1, c2 = Pin("C1"), Pin("C2")\n'
        '    inputs = Group("x1", common=("C1", "C2"))\n'
        f"{joined}\n"
    )
    path.write_text(text.replace("class One", f"{two}\nclass One"), encoding="utf-8")
    assert len(mismatches(ferrule.build(ferrule.record(path)))) == count


def test_two_commons_with_the_same_voltage_give_it_once(tmp_path: Path) -> None:
    """C1 is on N, and C2 is on N through a fuse."""
    device = 'FU1 = Fuse("FU1", amps=1)\n    DI1 = Two("DI1").pin("C1", N).pin("C2", FU1["2"])'
    row = "with power(L), wire(door.no): sense(DI1.x1)\n    with power(N): feed(FU1)"
    text = PANEL.format(states="", device=device, row=row)
    two = (
        "from ferrule.hardware.generic import Fuse\n\n"
        "class Two(Device):\n"
        '    x1 = Input("X1", volts="24vdc")\n'
        '    c1, c2 = Pin("C1"), Pin("C2")\n'
        '    inputs = Group("x1", common=("C1", "C2"))\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(text.replace("class One", f"{two}\nclass One"), encoding="utf-8")
    [(level, message)] = mismatches(ferrule.build(ferrule.record(path)))
    assert level == "error"
    assert message.count("120 VAC") == 1


def test_an_input_is_no_load_of_the_supply(tmp_path: Path) -> None:
    built = build(tmp_path, CARD.format(common="M24"), ROW.format(start="V24"))
    assert "DI1" not in {load.device for load in built.loads}
    assert [x for s in built.supplies for x in (*s.counted, *s.uncounted) if "DI1" in x] == []


def test_a_voltage_that_does_not_read_is_a_finding(tmp_path: Path) -> None:
    built = build(tmp_path, CARD.format(common="N"), ROW.format(start="L"), 'volts="24v"')
    found = [f for f in built.findings if f.code == "rating-value"]
    assert [f.message for f in found] == ["volts='24v' is not a voltage"] * len(found) != []
    assert found[0].hint == 'write "24vac" or "24vdc"'
