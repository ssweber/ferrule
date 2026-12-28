"""The analog signal of an input and of an output, and the `signal-mismatch` check."""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import refused
from test_build import caret_text

import ferrule
from ferrule.built import BuiltDevice
from ferrule.checks.signals import signal_mismatch, signal_of
from ferrule.connect import collect
from ferrule.findings import Finding
from ferrule.hardware.automationdirect import C0_04AD_1
from ferrule.lock import read_lock
from ferrule.parts import Input, Source, Through
from ferrule.quantities import Signal, UnreadSignal, Unusable, Wrong, parse, signal
from ferrule.resolve import resolve

PARTS = """\
from ferrule.device import Device, Each
from ferrule.parts import Input, Through

class Selectable(Transmitter, signal=("4..20ma", "0..10vdc")):
    part = "PT-SEL"

class Fixed(Transmitter, signal="0..10vdc"):
    part = "PT-V"

@dataclass(kw_only=True)
class Card(PlcModule):
    ch = Each()

    def define(self):
        return super().define() | {
            "ch[1]": Input("CH1"),
            "ch[2]": Input("CH2", signal="0..10vdc"),
        }

"""


def drawing(devices: str, rows: str) -> str:
    """Return a drawing with a CLICK, a C0-04AD-1 as AI1, *devices* and *rows*.

    AI1 reads 0..20 mA on each channel. Only its CH1 is in use.
    """
    return (
        "from dataclasses import dataclass\n"
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import C0_04AD_1, C0_10DD2E_D\n"
        + PARTS
        + 'MAIN = Location("Main")\n'
        + 'P, N = Rail.supply("P", neutral="N", volts="24vdc")\nPE = Rail.earth("PE")\n'
        + "with MAIN:\n"
        + '    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare()\n'
        + '    AI1 = C0_04AD_1("AI1", cpu=PLC1).pin({"0V": N, "24V": P}).spare("ch[2..4]")\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in (rows or "pass").splitlines())
    )


def build(tmp_path: Path, text: str) -> ferrule.BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def mismatches(built: ferrule.BuiltProject) -> list[tuple[str, str, str]]:
    return [(f.level, f.message, f.hint) for f in built.findings if f.code == "signal-mismatch"]


LOOP = "with power(P):\n    with wire(PT1):  sense(AI1.ch[1])"
OUT = "with power(PT2.out):  sense(AI1.ch[1])"
POWERED = '.pin({"+": P, "0V": N})'


# ── Reading a signal ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("4..20ma", Signal(4, 20, "mA")),
        ("4..20 mA", Signal(4, 20, "mA")),
        ("0..10vdc", Signal(0, 10, "VDC")),
        ("0..10 VDC", Signal(0, 10, "VDC")),
        ("-10..10vdc", Signal(-10, 10, "VDC")),
        ("1.5..4.5vdc", Signal(1.5, 4.5, "VDC")),
    ],
)
def test_a_signal_reads_as_a_range_and_a_unit(text: str, read: Signal) -> None:
    assert signal("signal", text) == read
    assert parse("signal", text, "signal") == read


@pytest.mark.parametrize(
    ("given", "message", "hint"),
    [
        ("0..10v", "signal='0..10v' is not a signal", 'write "0..10vdc"'),
        (
            "0..10vac",
            "signal='0..10vac' is not a signal, because an analog signal is DC",
            'write "0..10vdc", or the range in ma for a current',
        ),
        ("4..20", "signal='4..20' is not a signal", 'write "4..20ma" or "4..20vdc"'),
        # A data sheet often writes the range with a dash.
        ("4-20mA", "signal='4-20mA' is not a signal", 'write "4..20ma"'),
        ("0-10v", "signal='0-10v' is not a signal", 'write "0..10vdc"'),
        ("4-20", "signal='4-20' is not a signal", 'write "4..20ma" or "4..20vdc"'),
        # A current in amps gets the hint in mA, not the same numbers with ma after them.
        ("0.004..0.02a", "signal='0.004..0.02a' is not a signal", 'write "4..20ma"'),
        # A range of 1 A or more is most likely mA with the m left out.
        ("4..20a", "signal='4..20a' is not a signal", 'write "4..20ma"'),
        ("4-20a", "signal='4-20a' is not a signal", 'write "4..20ma"'),
        (
            "20ma",
            "signal='20ma' is one value, and a signal is a range",
            'write the range from the low end to the high end, such as "4..20ma" or "0..10vdc"',
        ),
        ("20..4ma", "signal='20..4ma' is not a range", 'write the low end first: "4..20ma"'),
        (
            "4..4ma",
            "signal='4..4ma' is not a range",
            'write the range from the low end to the high end, such as "4..20ma"',
        ),
        (
            "four to twenty",
            "signal='four to twenty' is not a signal",
            'write a range and a unit, such as "4..20ma" or "0..10vdc"',
        ),
        (
            20,
            "signal=20 is not a signal",
            'write a range and a unit, such as "4..20ma" or "0..10vdc"',
        ),
    ],
)
def test_a_signal_that_does_not_read_says_why(given: object, message: str, hint: str) -> None:
    assert signal("signal", given) == Wrong(message, hint, "signal=")


def test_a_signal_holds_a_range_inside_it_in_its_own_unit() -> None:
    reads = Signal(0, 20, "mA")
    assert reads.holds(Signal(4, 20, "mA"))
    assert not reads.holds(Signal(0, 24, "mA"))
    assert not reads.holds(Signal(0, 10, "VDC"))
    assert str(reads) == "0..20 mA" and str(Signal(0, 10, "VDC")) == "0..10 VDC"


def test_an_input_a_source_and_a_through_part_state_a_signal() -> None:
    assert Input("CH1", signal="0..20ma").stated["signal"] == Signal(0, 20, "mA")
    assert Source("OUT", signal="0..10vdc").stated["signal"] == Signal(0, 10, "VDC")
    assert Through("+", "-", signal="4..20ma").stated["signal"] == Signal(4, 20, "mA")
    assert "signal" not in Input("X1").stated


def test_a_part_signal_that_does_not_read_is_a_type_error_outside_a_drawing() -> None:
    with pytest.raises(TypeError, match=r"signal='0\.\.10v' is not a signal\. Hint: write"):
        Input("CH1", signal="0..10v")


def test_the_c0_04ad_1_reads_0_to_20_ma_on_each_channel(tmp_path: Path) -> None:
    built = build(tmp_path, drawing("", ""))
    module = next(d for d in built.devices if d.tag == "AI1")
    signals = {v.parts: v.quantity for v in module.values if v.kind == "signal"}
    assert signals == {(f"ch[{n}]",): Signal(0, 20, "mA") for n in range(1, 5)}
    assert C0_04AD_1.part == "C0-04AD-1"


def test_a_declaration_signal_that_does_not_read_is_unusable(tmp_path: Path) -> None:
    text = drawing(f'PT2 = Transmitter("PT2", signal="0..10v"){POWERED}', OUT)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    (wrong,) = [f for f in project.findings if f.code == "rating-value"]
    assert (wrong.message, wrong.hint) == ("signal='0..10v' is not a signal", 'write "0..10vdc"')
    rec = next(d for d in project.devices if d.tag == "PT2")
    assert [v.quantity for v in rec.values if v.kind == "signal"] == [
        UnreadSignal("signal='0..10v' is not a signal")
    ]
    assert signal_of(rec, "out") == Unusable("signal='0..10v' is not a signal")
    # The part states a signal that the check can't read, so the check says nothing more.
    assert mismatches(ferrule.build(project)) == []


# ── The check ───────────────────────────────────────────────────────────


def test_an_output_in_another_unit_is_an_error(tmp_path: Path) -> None:
    built = build(tmp_path, drawing(f'PT2 = Transmitter("PT2", signal="0..10vdc"){POWERED}', OUT))
    assert mismatches(built) == [
        (
            "error",
            "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC",
            "set PT2 to a range in mA within 0..20 mA, or wire PT2 to an input that reads VDC",
        )
    ]
    (found,) = [f for f in built.findings if f.code == "signal-mismatch"]
    assert caret_text(found) == 'signal="0..10vdc"'
    assert found.frames[1].label == "AI1.ch[1] reads 0..20 mA"
    assert caret_text(found, 1).startswith('C0_04AD_1("AI1"')


def test_a_range_outside_the_input_is_a_warning(tmp_path: Path) -> None:
    built = build(tmp_path, drawing('PT1 = LoopTransmitter("PT1", signal="0..24ma")', LOOP))
    assert mismatches(built) == [
        (
            "warning",
            "PT1 is set to 0..24 mA, which runs outside the 0..20 mA that AI1.ch[1] reads",
            "set PT1 to a range within 0..20 mA, or wire PT1 to an input that reads 0..24 mA",
        )
    ]


@pytest.mark.parametrize(
    ("devices", "rows"),
    [
        # A loop transmitter puts out 4..20 mA unless the declaration says otherwise.
        ('PT1 = LoopTransmitter("PT1")', LOOP),
        ('PT1 = LoopTransmitter("PT1", signal="0..20ma")', LOOP),
        (f'PT2 = Selectable("PT2", signal="4..20ma"){POWERED}', OUT),
    ],
)
def test_an_output_within_the_input_fits(tmp_path: Path, devices: str, rows: str) -> None:
    built = build(tmp_path, drawing(devices, rows))
    # PLC1 is on no row, so the only findings are the block-sheet warnings about it.
    assert {f.code for f in built.findings} == {"block-sheet"}, [str(f) for f in built.findings]


@pytest.mark.parametrize(
    ("devices", "rows"),
    [
        # A transmitter that states no signal.
        (f'PT2 = Transmitter("PT2"){POWERED}', OUT),
        # An input that states no signal.
        (
            f'PT2 = Transmitter("PT2", signal="0..10vdc"){POWERED}\n'
            'AI3 = Card("AI3").spare("ch[2]")',
            "with power(PT2.out):  sense(AI3.ch[1])",
        ),
    ],
)
def test_a_side_that_states_no_signal_is_not_checked(
    tmp_path: Path, devices: str, rows: str
) -> None:
    built = build(tmp_path, drawing(devices, rows))
    assert mismatches(built) == []


def test_a_signal_that_the_type_writes_on_the_input_is_checked(tmp_path: Path) -> None:
    # Card's CH2 reads 0..10 VDC, so a loop transmitter of 4..20 mA on it is an error.
    devices = 'PT1 = LoopTransmitter("PT1")\nAI3 = Card("AI3").spare("ch[1]")'
    rows = "with power(P):\n    with wire(PT1):  sense(AI3.ch[2])"
    built = build(tmp_path, drawing(devices, rows))
    assert [m[:2] for m in mismatches(built)] == [
        ("error", "AI3.ch[2] reads 0..10 VDC, and PT1 is set to 4..20 mA")
    ]
    # The declaration writes no signal=, so the caret marks the declaration with the label.
    (found,) = [f for f in built.findings if f.code == "signal-mismatch"]
    assert caret_text(found).startswith('LoopTransmitter("PT1")')
    assert found.frames[0].label == "AI3.ch[2] reads 0..10 VDC, and PT1 is set to 4..20 mA"
    # The type's default wrote the signal, so the value cites LoopTransmitter, not the drawing.
    (value,) = [v for v in device(built, "PT1").values if v.kind == "signal"]
    assert (value.keyword, value.part_class) == (None, None)
    assert Path(value.file).name == "generic.py"


def device(built: ferrule.BuiltProject, tag: str) -> BuiltDevice:
    return next(d for d in built.devices if d.tag == tag)


VOLT_LOOP = """\
@dataclass(kw_only=True)
class VoltLoop(LoopTransmitter):
    part = "PT-VL"
    loop = Through(Supply("+"), "-", signal="0..10vdc")

"""


def test_a_signal_that_a_part_class_writes_on_its_part_replaces_the_type_default(
    tmp_path: Path,
) -> None:
    text = drawing('PT1 = VoltLoop("PT1")', LOOP).replace("MAIN = ", VOLT_LOOP + "MAIN = ", 1)
    built = build(tmp_path, text)
    # The declaration writes no signal=, so nothing differs from the part class.
    assert [f.code for f in built.findings if f.code == "rating-differs"] == []
    assert [m[:2] for m in mismatches(built)] == [
        ("error", "AI1.ch[1] reads 0..20 mA, and PT1 is set to 0..10 VDC")
    ]
    assert [v.quantity for v in device(built, "PT1").values if v.kind == "signal"] == [
        Signal(0, 10, "VDC")
    ]


TWO_POLES = """\
@dataclass(kw_only=True)
class TwoPole(Device):
    loop = Through(("1", "2"), ("3", "4"), signal="0..10vdc")

"""


def test_a_part_with_two_poles_on_the_input_is_one_output(tmp_path: Path) -> None:
    # The second pin of each pole, 2 and 4, is on AI1.ch[1].
    devices = '(X,) = Rail.supply("X")\nTP1 = TwoPole("TP1").pin({("1", "3"): P, ("2", "4"): X})\nAI1.pin("CH1", X)'
    text = drawing(devices, "").replace("MAIN = ", TWO_POLES + "MAIN = ", 1)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    # The check itself reports once: the build would drop a second finding that is the same.
    model = resolve(project, collect(project), read_lock(None))
    assert [f.message for f in signal_mismatch(model)] == [
        "AI1.ch[1] reads 0..20 mA, and TP1 is set to 0..10 VDC"
    ]


def test_each_output_on_one_input_is_checked(tmp_path: Path) -> None:
    devices = "\n".join(f'PT{n} = Transmitter("PT{n}", signal="0..10vdc"){POWERED}' for n in (2, 3))
    rows = "with power(PT2.out):  sense(AI1.ch[1])\nwith power(PT3.out):  sense(AI1.ch[1])"
    built = build(tmp_path, drawing(devices, rows))
    assert sorted(m[1] for m in mismatches(built)) == [
        "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC",
        "AI1.ch[1] reads 0..20 mA, and PT3 is set to 0..10 VDC",
    ]


def test_the_check_follows_the_build_through_a_terminal(tmp_path: Path) -> None:
    devices = 'PT1 = LoopTransmitter("PT1", signal="0..10vdc")\nTB = Strip("TB", T=Terminals(2))'
    rows = "with power(P):\n    with wire(PT1, TB[1]):  sense(AI1.ch[1])"
    built = build(tmp_path, drawing(devices, rows))
    assert [m[:2] for m in mismatches(built)] == [
        ("error", "AI1.ch[1] reads 0..20 mA, and PT1 is set to 0..10 VDC")
    ]


# A loop indicator, and the rows of a loop with something in series with the transmitter.
METER = """\
class Meter(Device):
    loop = Through("+", "-")

"""
INDICATOR = 'PI1 = Meter("PI1")'
# The devices and the row of each loop, and whether the check finds a wrong current and a wrong
# voltage there. The check looks past an indicator as it does past a resistor, which can turn a
# voltage into a current.
SERIES = {
    "an indicator before the card": (INDICATOR, "with wire(PT1, PI1):", True, False),
    "an indicator before the transmitter": (INDICATOR, "with wire(PI1, PT1):", True, True),
    "a fuse": ('FU1 = Fuse("FU1")', "with wire(PT1, FU1):", True, True),
    "a breaker": ('CB1 = Breaker("CB1", poles=1)', "with wire(PT1, CB1):", True, True),
    "a terminal": ('X1 = Strip("X1", T=Terminals(1))', "with wire(PT1, X1[1]):", True, True),
    "a fuse and an indicator": (
        f'{INDICATOR}\nFU1 = Fuse("FU1")',
        "with wire(PT1, FU1, PI1):",
        True,
        False,
    ),
    # The contact may be open, so the check doesn't look past it.
    "a contact": ('LS1 = LimitSwitch("LS1")', "with wire(PT1, LS1):", False, False),
}
WRONG_CURRENT = "PT1 is set to 0..24 mA, which runs outside the 0..20 mA that AI1.ch[1] reads"
WRONG_VOLTAGE = "AI1.ch[1] reads 0..20 mA, and PT1 is set to 0..10 VDC"


@pytest.mark.parametrize("name", SERIES)
def test_the_check_looks_past_a_part_in_series(tmp_path: Path, name: str) -> None:
    devices, wire, current, voltage = SERIES[name]
    rows = f"with power(P):\n    {wire}  sense(AI1.ch[1])"
    for text, expected in (
        ("4..20ma", []),
        ("0..24ma", [("warning", WRONG_CURRENT)] * current),
        ("0..10vdc", [("error", WRONG_VOLTAGE)] * voltage),
    ):
        loop = drawing(f'PT1 = LoopTransmitter("PT1", signal="{text}")\n{devices}', rows)
        built = build(tmp_path, loop.replace("MAIN = ", METER + "MAIN = ", 1))
        assert [f for f in built.errors if f.code != "signal-mismatch"] == []
        assert [m[:2] for m in mismatches(built)] == expected


# The 0..10 VDC input reads the voltage over the resistor RS1, or the middle of a divider.
RESISTORS = {
    "a shunt behind an indicator": (
        'PT1 = LoopTransmitter("PT1")\nPI1, RS1 = Meter("PI1"), Meter("RS1")\n'
        'RS1.pin("+", AI3["CH2"]).pin("-", N)',
        "with power(P), wire(PT1, PI1): sense(AI3.ch[2])",
    ),
    "a divider": (
        'PT1 = Transmitter("PT1", signal="0..24vdc")' + POWERED + "\n"
        'RS1, RS2 = Meter("RS1"), Meter("RS2")\nRS2.pin("+", AI3["CH2"]).pin("-", N)',
        "with power(PT1.out), wire(RS1): sense(AI3.ch[2])",
    ),
}


@pytest.mark.parametrize("name", RESISTORS)
def test_a_resistor_may_change_the_signal_of_a_voltage_input(tmp_path: Path, name: str) -> None:
    devices, rows = RESISTORS[name]
    text = drawing('AI3 = Card("AI3").spare("ch[1]")\n' + devices, rows)
    text = text.replace('.spare("ch[2..4]")', '.spare("ch[1..4]")')
    built = build(tmp_path, text.replace("MAIN = ", METER + "MAIN = ", 1))
    assert (built.errors, mismatches(built)) == ([], [])


# A card that states no common, as its COM is an input of no signal. Its second channel and its
# own power are no common. On `Open`, neither are two pins on the line that feeds the loop. The channel of the other card is in a group, whose common is COM1.
SHUNTED = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Input, Load, Pin, Return


class Card(Device):
    v = Input("V1", signal="0..10vdc")
    w = Input("V2", signal="0..10vdc")
    com = Input("COM")
    field = Load("24V", Return("0V"))


class Grouped(Device):
    v = Input("V1", signal="0..10vdc")
    com1, com2 = Pin("COM1"), Pin("COM2")
    inputs = Group("v", common="COM1")


class Open(Card):
    plus, x1 = Pin("24V+"), Input("X1")


P, M = Rail.supply("P", "M", volts="24vdc")
with Location("Main"):
    TB = Strip("TB", S=Terminals(2, wires=4))
    PT1 = LoopTransmitter("PT1", signal="{signal}")
    {card}
    {part}
with Sheet("S"):
    {rows}
"""
CARD = 'AI = Card("AI").pin({"COM": M, "24V": P, "0V": M}).spare("V2")'
OPEN = CARD.replace('Card("AI")', 'Open("AI")').replace('"24V": P', '"24V": P, "24V+": P, "X1": P')
GROUPED = 'AI = Grouped("AI").pin({"COM1": M, "COM2": TB[1]})'
SENSE = "with power(P), wire(PT1): sense(AI.v)"


def shunted(tmp_path: Path, card: str, part: str, row: str, signal: str) -> list[str]:
    """Return the level of each `signal-mismatch`, after a check that the rows change none in reverse."""
    rows = [row, *(["with power(M): feed(TB[1])"] if "TB[1]" in card + part else [])]
    found = []
    for order in (rows, rows[::-1]):
        text = SHUNTED.replace("{card}", card).replace("{part}", part)
        text = text.replace("{rows}", "\n    ".join(order)).replace("{signal}", signal)
        built = build(tmp_path, text)
        assert {f.code for f in built.findings if f.level != "info"} <= {"signal-mismatch"}
        found.append([level for level, _, _ in mismatches(built)])
    assert found[0] == found[1]
    return found[0]


@pytest.mark.parametrize(
    ("card", "part", "row"),
    [
        (CARD, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": M})', SENSE),
        (CARD, 'R1 = Resistor("R1").pin({"2": AI["V1"], "1": AI["COM"]})', SENSE),
        (CARD, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": TB[1]})', SENSE),
        (
            CARD,
            'F1 = Fuse("F1")\n    R1 = Resistor("R1").pin({"1": F1["1"], "2": M})',
            "with power(P), wire(PT1, F1): sense(AI.v)",
        ),
        (OPEN, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": AI["COM"]})', SENSE),
        (GROUPED, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": AI["COM1"]})', SENSE),
    ],
    ids=[
        "to the rail",
        "to the pin",
        "to a terminal",
        "ahead of a fuse",
        "on an open card",
        "to the group's common",
    ],
)
def test_a_current_over_a_shunt_is_right_at_a_voltage_input(
    tmp_path: Path, card: str, part: str, row: str
) -> None:
    assert shunted(tmp_path, card, part, row, "4..20ma") == []
    # The shunt says nothing about an output in the input's own unit.
    assert shunted(tmp_path, card, part, row, "0..24vdc") == ["warning"]


@pytest.mark.parametrize(
    ("card", "part"),
    [
        (CARD, ""),
        (CARD, 'C1 = Capacitor("C1").pin({"1": AI["V1"], "2": M})'),
        (CARD, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": P})'),
        (CARD, 'R1 = Resistor("R1").pin({"1": P, "2": M})'),
        (
            CARD.replace('.spare("V2")', '.pin("V2", P)'),
            'R1 = Resistor("R1").pin({"1": AI["V1"], "2": AI["V2"]})',
        ),
        (OPEN, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": P})'),
        (OPEN, 'R1 = Resistor("R1").pin({"1": AI["V1"], "2": AI["X1"]})'),
        (
            GROUPED.replace("TB[1]", "P"),
            'R1 = Resistor("R1").pin({"1": AI["V1"], "2": AI["COM2"]})',
        ),
    ],
    ids=[
        "none",
        "a capacitor",
        "to the plus",
        "elsewhere",
        "to a channel",
        "to a card with its + on the plus",
        "to an input on the plus",
        "to another common",
    ],
)
def test_a_current_into_a_voltage_input_stays_an_error_without_a_shunt(
    tmp_path: Path, card: str, part: str
) -> None:
    assert shunted(tmp_path, card, part, SENSE, "4..20ma") == ["error"]


@pytest.mark.parametrize(("end", "levels"), [("V1-", []), ("COM", ["error"])])
def test_the_common_of_an_input_with_two_pins_is_its_second_pin(
    tmp_path: Path, end: str, levels: list[str]
) -> None:
    text = f"""\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input


class Card(Device):
    v = Input("V1+", "V1-", signal="0..10vdc")
    com = Input("COM")


P, M = Rail.supply("P", "M", volts="24vdc")
with Location("Main"):
    PT1 = Transmitter("PT1", signal="4..20ma").pin({{"+": P, "0V": M}})
    AI = Card("AI").pin("COM", P)
    R1 = Resistor("R1").pin({{"1": AI["V1+"], "2": AI["{end}"]}})
with Sheet("S"):
    with power(PT1.out, M): sense(AI.v)
"""
    built = build(tmp_path, text)
    assert {f.code for f in built.findings if f.level != "info"} <= {"signal-mismatch"}
    assert [level for level, _, _ in mismatches(built)] == levels


def test_an_indicator_joins_no_loop_to_another_through_the_supply(tmp_path: Path) -> None:
    """Both indicators are on P, and each loop has its own transmitter and input."""
    devices = (
        'PT1 = LoopTransmitter("PT1")\nPI1 = Meter("PI1")\nPI2 = Meter("PI2")\n'
        'PT2 = Transmitter("PT2", signal="0..10vdc")' + POWERED + "\n"
        'AI3 = Card("AI3").spare("ch[1]")'
    )
    rows = (
        "with power(P), wire(PI1, PT1): sense(AI1.ch[1])\n"
        "with power(PT2.out), wire(PI2): sense(AI3.ch[2])"
    )
    built = build(tmp_path, drawing(devices, rows).replace("MAIN = ", METER + "MAIN = ", 1))
    assert (built.errors, mismatches(built)) == ([], [])


# ── Narrowing on the class line ─────────────────────────────────────────


def record_error(tmp_path: Path, text: str) -> Finding:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    caught = refused(ferrule.record(path))
    return caught


@pytest.mark.parametrize(
    ("declaration", "message", "hint"),
    [
        (
            'Selectable("PT2")',
            "Selectable lets you choose signal, and the declaration leaves it out",
            "give signal one of '4..20ma' or '0..10vdc'",
        ),
        (
            'Selectable("PT2", signal="0..20ma")',
            "signal='0..20ma' is not allowed: Selectable allows '4..20ma' or '0..10vdc'",
            "give signal one of '4..20ma' or '0..10vdc'",
        ),
        (
            # The text is checked before it is read, so another spelling of an allowed range
            # is not allowed.
            'Selectable("PT2", signal="4..20 mA")',
            "signal='4..20 mA' is not allowed: Selectable allows '4..20ma' or '0..10vdc'",
            "give signal one of '4..20ma' or '0..10vdc'",
        ),
        (
            'Fixed("PT2", signal="4..20ma")',
            "signal='4..20ma' is not allowed: Fixed allows '0..10vdc'",
            "leave signal= out, because Fixed is always '0..10vdc'",
        ),
    ],
)
def test_a_signal_that_the_part_does_not_allow_is_option_value(
    tmp_path: Path, declaration: str, message: str, hint: str
) -> None:
    found = record_error(tmp_path, drawing(f"PT2 = {declaration}{POWERED}", OUT))
    assert (found.code, found.message, found.hint) == ("option-value", message, hint)


def test_a_part_that_fixes_its_signal_puts_it_out(tmp_path: Path) -> None:
    built = build(tmp_path, drawing(f'PT2 = Fixed("PT2"){POWERED}', OUT))
    assert [m[1] for m in mismatches(built)] == [
        "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC"
    ]
    # The part allows one signal, so the declaration chooses nothing.
    assert device(built, "PT2").settings == {}
    # The class line wrote the signal, so the caret marks the declaration with the label,
    # and the value cites the class line.
    (found,) = [f for f in built.findings if f.code == "signal-mismatch"]
    assert caret_text(found).startswith('Fixed("PT2")')
    assert found.frames[0].label == "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC"
    (value,) = [v for v in device(built, "PT2").values if v.kind == "signal"]
    assert (value.keyword, value.part_class) == (None, "panel.Fixed")
    lines = (tmp_path / "panel.py").read_text(encoding="utf-8").splitlines()
    assert lines[value.line - 1].startswith("class Fixed(")


@pytest.mark.parametrize(
    ("declaration", "settings"),
    [
        ('LoopTransmitter("PT1")', {"signal": "4..20ma"}),
        ('Transmitter("PT1", signal="0..10vdc")', {"signal": "0..10vdc"}),
        ('Transmitter("PT1")', {}),
        ('Selectable("PT1", signal="0..10vdc")', {"signal": "0..10vdc"}),
        ('Fixed("PT1")', {}),
    ],
)
def test_a_signal_that_the_class_leaves_open_is_a_setting(
    tmp_path: Path, declaration: str, settings: dict[str, str]
) -> None:
    built = build(tmp_path, drawing(f"PT1 = {declaration}.spare()", ""))
    assert next(d for d in built.devices if d.tag == "PT1").settings == settings


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (
            'signal=("4..20ma", "0..10v")',
            r"Bad\(signal=\.\.\.\): signal='0\.\.10v' is not a signal",
        ),
        ("signal=None", r"Bad\(signal=\.\.\.\): signal=None is not a signal"),
        ('signal=["4..20ma"]', r"Bad\(signal=\.\.\.\): signal= is a list"),
    ],
)
def test_a_class_signal_that_does_not_read_is_a_type_error(line: str, message: str) -> None:
    source = (
        f"from ferrule.hardware.generic import Transmitter\nclass Bad(Transmitter, {line}): ...\n"
    )
    with pytest.raises(TypeError, match=message):
        exec(source, {})


def test_a_signal_in_the_class_body_is_a_type_error() -> None:
    source = (
        "from ferrule.hardware.generic import Transmitter\n"
        "class Bad(Transmitter):\n"
        '    signal = "4..20ma"\n'
    )
    with pytest.raises(TypeError, match=r"class Bad\(Transmitter, signal='4\.\.20ma'\)"):
        exec(source, {})


def test_a_class_line_that_fixes_another_signal_than_its_part_writes_is_a_type_error() -> None:
    source = (
        "from ferrule import Supply\n"
        "from ferrule.hardware.generic import LoopTransmitter\n"
        "from ferrule.parts import Through\n"
        'class Contra(LoopTransmitter, signal="4..20ma"):\n'
        '    part = "PT-C"\n'
        '    loop = Through(Supply("+"), "-", signal="0..10vdc")\n'
    )
    with pytest.raises(
        TypeError,
        match=(
            r"Contra\(\.\.\., signal='4\.\.20ma'\) fixes signal to 4\.\.20 mA, and its part "
            r"loop writes signal=0\.\.10 VDC\. Hint: write the signal in one place\."
        ),
    ):
        exec(source, {})


def test_a_part_that_writes_another_signal_than_a_parent_class_line_fixes_names_the_parent() -> (
    None
):
    source = (
        "from ferrule import Supply\n"
        "from ferrule.hardware.generic import LoopTransmitter\n"
        "from ferrule.parts import Through\n"
        'class Fixed(LoopTransmitter, signal="4..20ma"):\n'
        "    pass\n"
        "class Contra(Fixed):\n"
        '    part = "PT-C"\n'
        '    loop = Through(Supply("+"), "-", signal="0..10vdc")\n'
    )
    with pytest.raises(
        TypeError,
        match=(
            r"Fixed\(\.\.\., signal='4\.\.20ma'\) fixes signal to 4\.\.20 mA, and Contra's part "
            r"loop writes signal=0\.\.10 VDC\. Hint: write the signal in one place\."
        ),
    ):
        exec(source, {})


POSITIONAL = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Source

@dataclass
class Loose(Device):
    takes = {"signal": ("signal", "out")}
    signal: str | None = None
    out = Source("OUT")

with Location("Main"):
    PT1 = Loose("PT1", "Tank pressure", "0..10vdc")
"""


def test_a_takes_option_given_by_its_place_is_a_finding(tmp_path: Path) -> None:
    # A plain @dataclass lets a declaration give an option by its place, and the build
    # reads a signal that the declaration writes only from its keyword.
    path = tmp_path / "panel.py"
    path.write_text(POSITIONAL, encoding="utf-8")
    finding = refused(ferrule.record(path))
    assert (finding.code, finding.message) == (
        "option-value",
        "'0..10vdc' gives signal by its place",
    )
    assert (finding.hint or "").startswith("write signal='0..10vdc' as a keyword")
