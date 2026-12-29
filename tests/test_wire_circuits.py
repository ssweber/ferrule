"""The color of a circuit that a part class names."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text, found
from test_wire_colors import HEAD, colors, ends, page_texts

import ferrule
from ferrule.built import BuiltProject
from ferrule.colors import CIRCUITS, NAMED_HERE
from ferrule.config import preset
from ferrule.hardware import generic
from ferrule.parts import Source

SHOP = '[wire_colors]\ndrive_signal = "VIO"\nsafety_signal = "YEL"\n'
UNUSED = {"device-unused", "unconnected-pin"}
"""The errors of the pins that a drawing of this file leaves out."""


def built_with(tmp_path: Path, text: str, table: str = "") -> BuiltProject:
    """Return the build of *text* with *table* in its ferrule.toml. It has no error but `UNUSED`."""
    (tmp_path / "ferrule.toml").write_text(f'style = "us"\n{table}', encoding="utf-8")
    path = tmp_path / "panel.py"
    path.write_text(HEAD + text, encoding="utf-8")
    style = preset(path)
    assert style.findings == ()
    built = ferrule.build(ferrule.record(path), colors=style.colors)
    assert {f.code for f in built.findings if f.level == "error"} <= UNUSED
    return built


def listed(built: BuiltProject, *numbers: str) -> list[str]:
    """Return the color of the wires of each of *numbers*. Each number has one color."""
    each = colors(built)
    assert [len(each[number]) for number in numbers] == [1] * len(numbers), each
    return [min(each[number]) for number in numbers]


# ── A circuit that a part class names ──────────────────────────────────

DRIVE = """\
from ferrule.parts import Input, Source
class GS23(Drive):
    common  = Source("DCM", circuit="drive_signal")
    forward = Input("FWD")
    west = "R/L1 S/L2 T/L3 PE DCM FWD"
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with MAIN:
    VFD1 = GS23("VFD1", volts_in="480vac", volts_out="480vac").pin(Earth, PE)
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    R5, R6 = ControlRelay("R5"), ControlRelay("R6")
    FU5 = Fuse("FU5")
    TB1 = Strip("TB1", T=Terminals(4))
    SR1 = SafetyRelay("SR1", volts="24vdc").pin("A1", DC_24V).pin("A2", DC_0V)
with FIELD:
    M1 = Motor("M1").pin(Earth, PE)
    ES1 = EStop("ES1", contacts="NC NC")
    PB1 = Pushbutton("PB1", contacts="NO")
    LS1 = LimitSwitch("LS1")
with Sheet("Power"):
    with power(L1, L2, L3): load(VFD1)
    with power(VFD1.output): load(M1)
    with power(L1, L2, L3): load(PS1)
"""
RUN = """\
with Sheet("Run"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1")): load(R5)
    with power(VFD1.common), wire(FU5("300"), R5("301"), TB1[1]): sense(VFD1.forward)
"""
STOP = """\
with Sheet("Stop"):
    with power(SR1.s11):
        sense(SR1.s52)
        with wire(ES1.contact[1].nc("12"), TB1[2]):
            sense(SR1.s12)
            with wire(PB1("34")): sense(SR1.reset)
    with power(SR1.s21), wire(ES1.contact[2].nc("22")): sense(SR1.s22)
    with power(DC_24V, ret=DC_0V), wire(SR1.out1("40")): load(R6)
"""


def test_a_drive_signal_keeps_its_color_through_a_fuse_a_contact_and_a_terminal(
    tmp_path: Path,
) -> None:
    built = built_with(tmp_path, DRIVE + RUN, SHOP)
    assert listed(built, "300", "301", "1", "24vdc", "L1") == ["VIO", "VIO", "BLU", "BLU", "BLK"]
    each = ends(built)
    assert {c for pins, c in each.items() if {"VFD1:DCM", "VFD1:FWD"} & {*pins}} == {"VIO"}
    # The pages print an exception only.
    assert not any("VIO<" in page for page in page_texts(built, "us"))


def test_both_channels_of_an_e_stop_have_the_color_of_a_safety_signal(tmp_path: Path) -> None:
    built = built_with(tmp_path, DRIVE + STOP, SHOP)
    inputs = {f"SR1:{pin}" for pin in ("S11", "S21", "S12", "S22", "S52", "S34")}
    each = [color for pins, color in ends(built).items() if inputs & {*pins}]
    assert len(each) >= 6
    assert {*each} == {"YEL"}
    assert listed(built, "12", "22", "34") == ["YEL"] * 3
    # An output of the relay switches the 24 V supply and keeps its color.
    assert listed(built, "40", "24vdc") == ["BLU", "BLU"]


def test_the_name_of_a_circuit_with_no_line_in_the_table_changes_nothing(tmp_path: Path) -> None:
    built = built_with(tmp_path, DRIVE + RUN + STOP)
    plain = DRIVE.replace(', circuit="drive_signal"', "")
    assert built.wires == built_with(tmp_path, plain + RUN + STOP).wires
    # No voltage of the drive's common is stated, so the build knows no other color for it.
    assert listed(built, "301", "12") == ["", ""]


STATED_VOLTS = (
    DRIVE.replace(
        'forward = Input("FWD")',
        'forward = Input("FWD")\n    plus = Source("+24V", circuit="drive_signal")\n'
        '    takes = {**Drive.takes, "volts_dc": ("volts", "plus", "common")}\n'
        "    volts_dc: str | None = None",
    )
    .replace("DCM FWD", "DCM FWD +24V")
    .replace(
        "class GS23", "from dataclasses import dataclass\n@dataclass(kw_only=True)\nclass GS23"
    )
    .replace('volts_out="480vac")', 'volts_out="480vac", volts_dc="24vdc").spare("+24V")')
)


@pytest.mark.parametrize(("table", "color"), [("", "BLU"), (SHOP, "VIO")])
def test_a_source_with_a_voltage_has_a_control_color_until_the_table_has_its_name(
    tmp_path: Path, table: str, color: str
) -> None:
    built = built_with(tmp_path, STATED_VOLTS + RUN, table)
    assert listed(built, "301") == [color]


def test_a_shop_gives_a_circuit_a_name_of_its_own(tmp_path: Path) -> None:
    text = """\
from ferrule.parts import Source
class Level(Transmitter):
    out = Source("OUT", signal="4..20ma", circuit="analog")
class Card(PlcModule):
    from ferrule.parts import Input
    ch = Input("CH1", signal="4..20ma")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    AI1 = Card("AI1")
    TB1 = Strip("TB1", T=Terminals(4))
with FIELD: LT1 = Level("LT1")
with Sheet("S"):
    with power(LT1.out), wire(TB1[1]): sense(AI1.ch)
"""
    built = built_with(tmp_path, text, '[wire_colors]\nanalog = "white/black"\n')
    assert {w.color for w in built.wires} == {"WHT/BLK"}
    assert not [f for f in built.findings if f.code in ("config-key", "circuit-unknown")]


def test_the_color_at_a_wire_covers_the_color_of_its_circuit(tmp_path: Path) -> None:
    text = DRIVE + RUN.replace('R5("301")', 'R5("301", color="BRN")')
    built = built_with(tmp_path, text, SHOP)
    assert listed(built, "300", "301") == ["VIO", "BRN"]
    pages = "".join(page_texts(built, "us"))
    assert "BRN" in pages
    assert "VIO" not in pages


def test_a_circuit_that_a_supply_is_tied_to_has_no_color(tmp_path: Path) -> None:
    # The wires of the 0 V rail are on both circuits, and the build doesn't guess.
    text = DRIVE.replace('Source("DCM",', 'Source("DCM", minus=True,')
    text += RUN.replace("power(VFD1.common)", "power(DC_0V)")
    text += 'VFD1.pin("DCM", DC_0V)\n'
    built = built_with(tmp_path, text, SHOP)
    assert listed(built, "0vdc", "301", "24vdc") == ["", "", "BLU"]
    # With no line of that name, only the supply says the color.
    assert listed(built_with(tmp_path, text), "0vdc", "301") == ["BLU", "BLU"]


def test_a_circuit_with_the_color_none_has_no_color(tmp_path: Path) -> None:
    built = built_with(tmp_path, STATED_VOLTS + RUN, '[wire_colors]\ndrive_signal = "none"\n')
    assert listed(built, "301") == [""]


@pytest.mark.parametrize(
    ("line", "advice"),
    [
        ('drive_singal = "VIO"', "write `drive_signal` if that is what you mean. "),
        ('dc_contrl = "VIO"', "write `dc_control` if that is what you mean. "),
        ('Safety_Signal = "VIO"', "write `safety_signal` if that is what you mean. "),
        # Two names that share only their last word are no typing mistake.
        ('valve_signal = "VIO"', "check the name. "),
        ('zzz = "VIO"', "check the name. "),
    ],
)
def test_a_line_that_no_part_names_is_a_warning(tmp_path: Path, line: str, advice: str) -> None:
    built = built_with(tmp_path, DRIVE + RUN, f"[wire_colors]\n{line}\n")
    warning = found(built.findings, "config-key", tmp_path / "ferrule.toml", 3)
    assert warning.level == "warning"
    assert caret_text(warning) == line.split()[0]
    assert warning.hint.startswith(f"{advice}The line can stay when another drawing uses it. ")


def test_a_line_with_a_name_that_ferrule_or_a_part_has_gets_no_warning(tmp_path: Path) -> None:
    lines = "".join(f'{name} = "VIO"\n' for name in (*CIRCUITS, *NAMED_HERE, "analog"))
    text = DRIVE.replace("drive_signal", "analog") + RUN
    built = built_with(tmp_path, text, f"[wire_colors]\n{lines}")
    assert not [f for f in built.findings if f.code == "config-key"]


def test_a_name_of_a_kind_of_ferrule_gives_its_color_with_no_table(tmp_path: Path) -> None:
    built = built_with(tmp_path, DRIVE.replace("drive_signal", "power") + RUN)
    assert listed(built, "300", "301") == ["BLK", "BLK"]


def test_the_table_in_a_pyproject_file_names_circuits_too(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.ferrule]\nstyle = "us"\n[tool.ferrule.wire_colors]\ndrive_signal = "VIO"\nx = "RED"\n',
        encoding="utf-8",
    )
    path = tmp_path / "panel.py"
    path.write_text(HEAD + DRIVE + RUN, encoding="utf-8")
    built = ferrule.build(ferrule.record(path), colors=preset(path).colors)
    assert listed(built, "301") == ["VIO"]
    found(built.findings, "config-key", tmp_path / "pyproject.toml", 5)


def test_the_generic_types_name_only_the_kinds_that_ferrule_lists() -> None:
    named = {
        (name, part.circuit)
        for name in generic.__all__
        if isinstance(cls := getattr(generic, name), type)
        for part in vars(cls).values()
        if isinstance(part, Source) and part.circuit
    }
    assert named == {("SafetyRelay", "safety_signal")}
    assert {circuit for _, circuit in named} <= {*NAMED_HERE}


@pytest.mark.parametrize("given", ["5", '" "', '("a", "b")'])
def test_a_circuit_that_is_no_name_is_a_warning(tmp_path: Path, given: str) -> None:
    text = DRIVE.replace('"drive_signal"', given)
    built = built_with(tmp_path, text + RUN)
    line = (HEAD + text)[: (HEAD + text).index("circuit=")].count("\n") + 1
    warning = found(built.findings, "circuit-unknown", tmp_path / "panel.py", line)
    assert warning.level == "warning"
    with pytest.raises(TypeError, match="write a name in quotes"):
        Source("DCM", circuit=5)  # ty: ignore[invalid-argument-type]
