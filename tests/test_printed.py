"""`print()` and `repr()` of a device and of a strip.

`print(C1)` lists each name that a drawing file can write for a part of C1, with the pins that
the device prints. `NAMED` declares every device type that ferrule ships. For each one, the test
reads the printed text as a user does, writes each name of its last column into a row of a
drawing, and compares the pins where the wires of the row land with the pins that the line shows.
"""

from __future__ import annotations

import ast
import contextlib
import io
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from any_lock import write_any_lock

import ferrule
from ferrule.built import BuiltProject, windows_of
from ferrule.device import Device
from ferrule.grid.page import draw, package
from ferrule.hardware import automationdirect, generic
from ferrule.ids import PinId, TerminalId
from ferrule.parts import Window
from ferrule.project import Element, RecordedProject
from ferrule.strips import Strip
from ferrule.svg import svg

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
from ferrule.parts import Contact, Load
L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N")
PE = Rail.earth("PE")
with Location("Main"):
    # The end of each row, and the other end of a cable between two ports.
    END = Strip("END", T=Terminals(9))
    OTHER = HMI("OTHER")
"""

CPU = 'PLC1 = C0_10DD2E_D("PLC1")\n'

# A declaration of each device type. The device is the first name on the last line. A type that
# has no part of its own stands on the device whose parts it adds to, or beside it.
NAMED = {
    "aux block": 'C1 = Contactor("C1", aux="NO NC").mount(AuxBlock(aux="NO NC SPDT"))',
    "tagged aux block": 'X = AuxBlock("X", aux="NO NC")\nC1 = Contactor("C1").mount(X)',
    "a tagged block itself": 'C1 = Contactor("C1", aux="NO")\n'
    'X = AuxBlock("X", aux="NO NC")\nC1.mount(X)\nX = X',
    "timer relay": 'T1 = TimerRelay("T1", off_delay="30 s")',
    "timer relay with an instant contact": 'T1 = TimerRelay("T1", on_delay="1 s", contacts="SPDT")',
    "timer block": 'C1 = Contactor("C1", aux="NO").mount(TimerBlock(off_delay="0-30 s"))',
    "a block itself": 'PB1 = Pushbutton("PB1", contacts="NO")\n'
    'X = ContactBlock(contacts="NC")\nPB1.mount([X, ContactBlock(contacts="NO")])\nX = X',
    "one position twice": 'C1 = Contactor("C1", aux={"13..14": "NO", "21..22": "NC", "31..32": '
    '"NC", "43..44": "NO", "83..84": "NO"}).mount(AuxBlock(aux="NO"))',
    "contactor": 'C1 = Contactor("C1", aux="NO NC")',
    "contactor with one contact": 'C1 = Contactor("C1", aux="NC")',
    "contactor with no contact": 'C1 = Contactor("C1")',
    "interlock": 'C1, C2 = Contactor("C1"), Contactor("C2")\nMI1 = MechInterlock("MI1").mount('
    "left=C1, right=C2)",
    "overload": 'C1 = Contactor("C1")\nOL1 = Overload("OL1").mount(C1)',
    "relay": 'CR1 = ControlRelay("CR1")',
    "relay with a changeover contact": 'CR1 = ControlRelay("CR1", contacts="SPDT")',
    "relay with contacts of every kind": 'CR1 = ControlRelay("CR1", contacts="NO NC SPDT")',
    "relay in a socket": 'CR1 = ControlRelay("CR1").mount(RelaySocket(), Suppressor())',
    "a socket itself": "X = ADC_782_2C_SKT()\n"
    'CR1 = ADC_782_2C_24D("CR1").mount(X, AD_BSMD_250())\nX = X',
    "ice cube relay": 'CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMM_24())',
    "relay base": 'R5_8 = RS4N_DE("R5-8")',
    "relay base with one relay": 'R1 = RelayModule("R1").mount(socket1=RB105_DE())',
    "relay base that names its relays": 'R5_8 = RS4N_DE("R5-8", relays="R5..R8")',
    "ignition control": 'IC1 = IgnitionControl("IC1")',
    "breaker": 'CB1 = Breaker("CB1", poles=2)',
    "disconnect": 'DS1 = Disconnect("DS1")',
    "fused disconnect": 'FDS1 = FusedDisconnect("FDS1")',
    "fuse": 'FU1 = Fuse("FU1")',
    "supply": 'PWS1 = PowerSupply("PWS1", volts_out="24vdc")',
    "three-phase supply": 'PWS1 = PSR_24_120_3("PWS1", volts_in="480vac")',
    "transformer": 'T1 = Transformer("T1", primary="480vac", secondary="120vac")',
    "transformer with taps": 'T1 = PH50MLI("T1", primary="480vac", secondary="120vac")',
    "CPU": 'PLC1 = C0_10DD2E_D("PLC1")',
    "analog card": CPU + 'AI1 = C0_04AD_1("AI1", cpu=PLC1)',
    "thermocouple card": CPU + 'AI2 = C0_04THM("AI2", cpu=PLC1)',
    "input card": CPU + 'DI1 = C0_16ND3("DI1", cpu=PLC1)',
    "output card": CPU + 'DO1 = C0_16TD2("DO1", cpu=PLC1)',
    "bare module": 'M1 = PlcModule("M1")',
    "drive": 'VFD1 = Drive("VFD1")',
    "soft starter": 'SS1 = SoftStarter("SS1")',
    "monitoring relay": 'PMR1 = MonitoringRelay("PMR1")',
    "safety relay": 'SR1 = SafetyRelay("SR1")',
    "solid state relay": 'SSR1 = SolidStateRelay("SSR1")',
    "motor": 'M1 = Motor("M1", speed_switch="NO")',
    "float switch": 'FS1 = FloatSwitch("FS1")',
    "pressure switch": 'PS1 = PressureSwitch("PS1")',
    "flow switch": 'FL1 = FlowSwitch("FL1")',
    "limit switch": 'LS1 = LimitSwitch("LS1")',
    "held limit switch": 'LS1 = HeldLimitSwitch("LS1")',
    "foot switch": 'FS1 = FootSwitch("FS1", contacts="NO NC")',
    "speed switch": 'SS1 = SpeedSwitch("SS1")',
    "anti-plugging switch": 'SS1 = AntiPluggingSwitch("SS1")',
    "maintained pushbutton": 'PB1 = MaintainedPushbutton("PB1", contacts="NO NC", lamp=True)',
    "reactor": 'LR1 = Reactor("LR1", poles=3)',
    "resistor": 'R1 = Resistor("R1")',
    "capacitor": 'C1 = Capacitor("C1")',
    "potentiometer": 'POT1 = Potentiometer("POT1")',
    "heating element": 'HTR1 = HeatingElement("HTR1")',
    "current transformer": 'CT1 = CurrentTransformer("CT1")',
    "ground-fault transformer": 'CT1 = GroundFaultTransformer("CT1")',
    "current switch": 'CS1 = CurrentSwitch("CS1")',
    "current transducer": 'CT1 = CurrentTransducer("CT1")',
    "temperature switch": 'TS1 = TempSwitch("TS1")',
    "sensor": 'PX1 = Sensor("PX1")',
    "sensor with two outputs": 'PX1 = Sensor("PX1", contacts="NO NC")',
    "sensor with a cordset": 'PX1 = Sensor("PX1", connector=M12_4).mount('
    "Cordset(connector=M12_4), Extension(connector=M12_4))",
    "cordset": 'CB1 = Cordset("CB1", connector=M8_3)',
    "2-wire sensor": 'PX1 = Sensor2W("PX1")',
    "loop transmitter": 'PT1 = LoopTransmitter("PT1")',
    "transmitter": 'PT1 = Transmitter("PT1")',
    "rtd": 'RT1 = Rtd("RT1")',
    "thermocouple": 'TC1 = Thermocouple("TC1")',
    "pilot light": 'PL1 = PilotLight("PL1", color="green")',
    "pushbutton": 'PB1 = Pushbutton("PB1", contacts="NO", color="red", lamp=True).mount('
    '[ContactBlock(contacts="NC"), ContactBlock(contacts="NO")])',
    "pushbutton with one block": 'PB1 = Pushbutton("PB1").mount(ContactBlock(contacts="SPDT"))',
    "red pushbutton": 'PB1 = GCX3221_24("PB1").mount(ECX1040())',
    "red pushbutton for 120 V": 'PB1 = GCX3221_120("PB1").mount(ECX1030())',
    "selector": 'hoa = Selector("SS1", "Pump", positions="HAND OFF AUTO", '
    'contacts="HAND AUTO HAND HAND_AUTO")',
    "selector with one contact": 'SS1 = Selector("SS1", positions="OFF ON", contacts="ON")',
    "selector with the numbers of its maker": 'SS1 = Selector("SS1", positions=["LOW SPEED", "OFF"], '
    'contacts={"5..6": "LOW SPEED", "7..8": "OFF"})',
    "e-stop": 'ES1 = EStop("ES1")',
    "red e-stop": 'ES1 = GCX3226_24("ES1").mount(ECX1040())',
    "red e-stop for 120 V": 'ES1 = GCX3226_120("ES1")',
    "solenoid valve": 'SV1 = SolenoidValve("SV1")',
    "gas valve": 'GV1 = GasValve("GV1")',
    "HMI": 'HMI1 = HMI("HMI1")',
    "horn": 'AH1 = Horn("AH1")',
    "own labels": 'class Limit(LimitSwitch):\n    labels = {"13": "1", "14": "2"}\n'
    'LS1 = Limit("LS1")',
    "odd labels and an odd tag": 'class Odd(Device):\n    part_a = Load("+", Return("-"))\n'
    '    part_b = Contact(nc=("Com-1", "Com-2"))\nR_A = Odd("R-A")',
}

# Types that have no name for a row. A base class has no pins, and a cable between a card and a
# strip has pins that no drawing names.
UNNAMED = {"PremadeCable", "FieldBox", "BreakoutCable", "ZL_C0_CBL20", "ZL_C0_CBL20_1"}
UNNAMED |= {"ZL_C0_CBL20_2"}


@dataclass(frozen=True)
class Line:
    """One line of the printed text, as a reader takes it apart at the gaps between the columns."""

    name: str
    pins: str
    what: str
    code: str


def recorded(folder: Path, source: str) -> tuple[RecordedProject, str]:
    """Return the project that *source* records, and what it prints."""
    with contextlib.redirect_stdout(io.StringIO()) as out:
        project = ferrule.record(folder / "panel.py", source=source)
    return project, out.getvalue()


def panel(declared: str) -> str:
    """Return a drawing that declares *declared* in its one location, and has no sheet."""
    return HEAD + textwrap.indent(declared, "    ") + "\n"


def printed(folder: Path, declared: str) -> str:
    """Return what `print()` shows for the device or strip that the last line of *declared* names."""
    name = declared.splitlines()[-1].split(" = ")[0]
    project, text = recorded(folder, f"{panel(declared)}print({name})\n")
    assert project.findings == [], [str(f) for f in project.findings]
    return text


def renamed(declared: str) -> str:
    """Return *declared* with other Python names for its devices, so that no name is a tag."""
    tree = ast.parse(declared)
    names = [n for n in ast.walk(tree) if isinstance(n, ast.Name)]
    bound = {n.id for n in names if isinstance(n.ctx, ast.Store)}
    for name in names:
        if name.id in bound:
            name.id = f"my_{name.id.lower()}"
    return ast.unparse(tree)


def tags_of(folder: Path, declared: str) -> dict[str, str]:
    """Return the tag of each device by the Python name that *declared* gives it."""
    show = "print({n: v.tag for n, v in globals().items() if isinstance(v, Device)})"
    return ast.literal_eval(recorded(folder, panel(declared) + show)[1])


def lines_of(text: str) -> list[Line]:
    """Return the lines of a printed text under its first line."""
    out = []
    for row in text.splitlines()[1:]:
        fields = re.split(r" {2,}", row.strip())
        # A line for a pin that no part has starts with a gap, or has only the pin and its code.
        name = fields.pop(0) if row[2] != " " and len(fields) > 2 else ""
        assert len(fields) in (2, 3), row
        pins, *what, code = fields
        out.append(Line(name, pins, "".join(what), code))
    return out


def row_of(line: Line) -> str:
    """Return a sheet with one row that names the part of *line* by its code."""
    count = line.pins.count(", ") + 1
    rails = ", ".join(["L1", "L2", "L3"][:count])
    end = f"feed(END[{', '.join(map(str, range(1, count + 1)))}])"
    if line.what == "port":
        return f'Cable("W1", ends=({line.code}, OTHER.ethernet))'
    if line.code.startswith("load"):
        # A load with a Return pin has one line. The others take a line on each pin.
        ret = ", ret=N" if count == 1 else ""
        return f'with Sheet("S"):\n    with power({rails}{ret}): {line.code}'
    if line.code.startswith("sense"):
        return f'with Sheet("S"):\n    with power({rails}): {line.code}'
    if line.code.startswith("power"):
        return f'with Sheet("S"):\n    with {line.code}: {end}'
    if line.code.endswith(".earth"):
        return f'with Sheet("S"):\n    with power(PE): feed({line.code})'
    if pin := re.fullmatch(r'(\w+)\[(".+")\]', line.code):
        # The row starts from the pin, so the pin needs a point of its own.
        point = "PE" if line.what == "Earth" else "N"
        connected = f"{pin[1]}.pin({pin[2]}, {point})"
        return f'{connected}\nwith Sheet("S"):\n    with power({line.code}): {end}'
    code = line.code if line.code.startswith("wire") else f"wire({line.code})"
    return f'with Sheet("S"):\n    with power({rails}):\n        with {code}: {end}'


def landed(built: BuiltProject) -> dict[str, set[str]]:
    """Return the pins where the wires of *built* land, by the tag that they print under."""
    out: dict[str, set[str]] = {}
    for wire in built.wires:
        # A row draws a wire to a plug, and the wire lands on the screw under the plug.
        for end in (wire.start, wire.end, *(wire.drawn or ())):
            if isinstance(end, PinId | TerminalId):
                out.setdefault(end.tag, set()).add(
                    end.pin if isinstance(end, PinId) else end.marking
                )
    return out


def shows(text: str, pins: list[str]) -> bool:
    """Return whether *text* shows each of *pins* once, and nothing else but what joins them."""
    for pin in sorted(pins, key=len, reverse=True):
        if pin not in text:
            return False
        text = text.replace(pin, "", 1)
    return bool(pins) and re.fullmatch(r"(?:-|, | to )*", text) is not None


@pytest.mark.parametrize("names", ["tags", "other names"])
@pytest.mark.parametrize("declared", NAMED.values(), ids=NAMED.keys())
def test_a_row_takes_each_name_and_lands_on_its_pins(
    tmp_path: Path, declared: str, names: str
) -> None:
    if names == "other names":
        declared = renamed(declared)
    tags = tags_of(tmp_path, declared)
    lines = lines_of(printed(tmp_path, declared))
    assert lines or "PlcModule" in declared or "MechInterlock" in declared
    for line in lines:
        source = panel(declared)
        start = len(source.splitlines())
        project, _ = recorded(tmp_path, source + row_of(line))
        built = ferrule.build(project)
        wrong = [
            str(f)
            for f in built.findings
            if f.level == "error" and any(frame.where.line > start for frame in f.frames)
        ]
        assert wrong == [], line
        if line.what == "port":
            (cable,) = project.cables
            texts = [end.text for end in cable.ends or () if isinstance(end, Element)]
            name, port = line.code.split(".")
            assert texts == [f"{tags[name]}.{port}", "OTHER.ethernet"]
            continue
        name = re.sub(r"^\w+\(", "", line.code)
        name = re.split(r"[.\[)]", name)[0]
        assert name.startswith("my_") == (names == "other names"), line
        (device,) = [d for d in built.devices if d.tag == tags[name]]
        if isinstance(project.device(device.tag).parts.get(line.pins), Window):
            # The line of a window has its name and no pins. A wire passes through the window,
            # and lands on no pin of the sensor.
            passed = [(w.device, w.part) for sheet in built.sheets for _, w in windows_of(sheet)]
            assert passed == [(device.tag, line.pins)]
            assert device.tag not in landed(built)
            continue
        # The build names a pin by its name in the type. Two pins of a card can print one label.
        pins = project.device(device.tag).pins
        ends = landed(built)[device.tag]
        assert shows(line.pins, [pins[n].text if n in pins else n for n in ends]), (line, ends)


def test_every_device_type_is_named() -> None:
    shipped = {
        name
        for module in (generic, automationdirect)
        for name in module.__all__
        if isinstance(kind := getattr(module, name), type) and issubclass(kind, Device)
    }
    declared = set(re.findall(r"\w+", " ".join(NAMED.values())))
    assert shipped - declared == UNNAMED


# ── the layout ──────────────────────────────────────────────────────────


def test_a_contactor_with_a_block(tmp_path: Path) -> None:
    declared = 'C1 = Contactor("C1", aux="NO NC").mount(AuxBlock(aux="NO NC"))'
    assert printed(tmp_path, declared) == (
        "C1  Contactor\n"
        "  coil    A1-A2                          load(C1)\n"
        "  poles   1L1-2T1, 3L2-4T2, 5L3-6T3      wire(C1)\n"
        "  aux[1]  13-14                      NO  C1.aux[1]\n"
        "  aux[2]  21-22                      NC  C1.aux[2].nc\n"
        "  aux[5]  53-54                      NO  C1.aux[5]\n"
        "  aux[6]  61-62                      NC  C1.aux[6].nc\n"
    )


TWO_EARTHS = """\
from ferrule.parts import Earth
class Two(Device):
    motor = Load("U", "V", "W")
    first = Earth("PE")
    second = Earth("PE2")
M1 = Two("M1")
"""


def test_the_only_earth_pin_has_the_name_that_a_row_uses(tmp_path: Path) -> None:
    """A device with two earth pins has no single pin that `.earth` can mean."""
    one = printed(tmp_path, 'pump = Motor("M1")').splitlines()[-1]
    assert one.split() == ["PE", "Earth", "pump.earth"]
    two = printed(tmp_path, TWO_EARTHS).splitlines()[-2:]
    assert [line.split()[-1] for line in two] == ['M1["PE"]', 'M1["PE2"]']


def test_a_block_is_named_on_its_host(tmp_path: Path) -> None:
    declared = 'X = AuxBlock("X1", aux="NO")\nC1 = Contactor("C1", aux="NO").mount(X)\nX = X'
    assert printed(tmp_path, declared) == ("X1  AuxBlock on C1\n  aux[5]  53-54  NO  C1.aux[5]\n")


def test_a_relay_with_changeover_contacts_in_a_socket(tmp_path: Path) -> None:
    declared = 'CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())'
    assert printed(tmp_path, declared) == (
        "CR1  ADC_782_2C_24D\n"
        "  coil        A1-A2                  load(CR1)\n"
        "  contact[1]  11-14  changeover, NO  CR1.contact[1].no\n"
        "              11-12  changeover, NC  CR1.contact[1].nc\n"
        "  contact[2]  41-44  changeover, NO  CR1.contact[2].no\n"
        "              41-42  changeover, NC  CR1.contact[2].nc\n"
        "  suppressor  A1-A2                  load(CR1.suppressor)\n"
    )


def test_the_code_has_the_name_in_the_file_and_the_first_line_has_the_tag(tmp_path: Path) -> None:
    assert printed(tmp_path, 'pump = Contactor("MTR1", aux="NC").spare("poles")') == (
        "MTR1  Contactor\n"
        "  coil   A1-A2                          load(pump)\n"
        "  poles  1L1-2T1, 3L2-4T2, 5L3-6T3      wire(pump)\n"
        "  aux    11-12                      NC  pump.aux.nc\n"
    )
    assert printed(tmp_path, 'main = Strip("TB-1", P=Bank(2), T=Terminals(9))') == (
        "TB-1  Strip\n"
        "  P  1, 2     bank of 2    main.P\n"
        "     1        in the bank  main[1]\n"
        "     2        in the bank  main[2]\n"
        "  T  3 to 11               main[3] to main[11]\n"
    )


def test_a_block_and_a_socket_have_the_name_of_the_device_that_rows_name(tmp_path: Path) -> None:
    block = 'front = AuxBlock(aux="NO")\npump = Contactor("M1").mount(front)'
    source = panel(f"{block}\nprint(front)")
    assert recorded(tmp_path, source)[1].splitlines()[1:] == ["  aux  53-54  NO  pump.aux"]
    base = 'base = RelaySocket()\nstop = ControlRelay("CR1").mount(base)'
    source = panel(f"{base}\nprint(base)")
    text = recorded(tmp_path, source)[1]
    assert "stop" in text and "base" not in text and "CR1." not in text


@pytest.mark.parametrize(
    ("declared", "code"),
    [
        ('x = [Horn("AH1")]\nprint(x[0])', "load(AH1)"),
        ('x = [Horn("AH-1")]\nprint(x[0])', ""),
        ('x = [Horn("1AH")]\nprint(x[0])', ""),
        ('x = [Horn("if")]\nprint(x[0])', ""),
        ('x = Horn("AH-1")\nprint(x)', "load(x)"),
        ('x = [Strip("TB-1", T=Terminals(9))]\nprint(x[0])', ""),
        ('x = [Strip("TB1", T=Terminals(9))]\nprint(x[0])', "TB1[1] to TB1[9]"),
    ],
)
def test_a_device_with_no_name_in_the_file_has_its_tag_in_the_code(
    tmp_path: Path, declared: str, code: str
) -> None:
    (line,) = recorded(tmp_path, panel(declared))[1].splitlines()[1:]
    # With no code, the line ends after the pins or the terminals.
    assert line.endswith(f"  {code or line.split('  ')[-1]}")
    assert ("AH" in line or "TB" in line or "(x)" in line) == bool(code)


@pytest.mark.parametrize(
    ("declared", "codes"),
    [
        (
            'x = [PowerSupply("PS1")]\nDC = x[0].pos("24vdc")\nprint(x[0])',
            ["PS1", "PS1.pos", "PS1.neg"],
        ),
        ('x = [Contactor("C1")]\na = x[0]("L10")\nb = x[0].coil("L10")\nprint(x[0])', ["C1"] * 2),
        ('old = Motor("M1")\nM1 = Motor("M2")\nprint(old)\nprint(M1)', ["old", "M1"]),
        # The tag is the name of something else: of another device, or of a word.
        ('M1 = Motor("M2")\nx = [Motor("M1")]\nprint(x[0])', []),
        ('x = [Motor("load")]\nprint(x[0])', []),
        (
            'pump = Motor("M1")\nold = pump\npump = Motor("M2")\nprint(old)\nprint(pump)',
            ["old", "pump"],
        ),
        ('pump = Motor("M1")\nold = pump\nprint(old)', ["pump"]),
        ('pump = Motor("M1")\nx = [pump]\ndel pump\nprint(x[0])', ["M1"]),
        ('for each in [Motor("M1"), Motor("M2")]:\n    print(each)', ["each", "each"]),
        (
            'def make():\n    pump = Motor("M1")\n    print(pump)\n    return pump\nx = [make()]',
            ["M1"],
        ),
        # A row stands outside the function, where its local names mean nothing.
        (
            'pump, drain = Motor("M1"), Motor("M2")\ndef show(pump):\n    print(pump)\nshow(drain)',
            ["drain"],
        ),
        (
            "import logging, sys\nlogging.basicConfig(stream=sys.stdout, force=True)\n"
            'M2 = Motor("M1")\nx = [Motor("M2")]\nlogging.warning("%s", M2)\n'
            'logging.warning("%s", x[0])',
            ["M2"],
        ),
        ('_ = pump = Motor("M1")\nprint(pump)', ["pump"]),
        ('a, b = Motor("M1"), Motor("M2")\nprint(b)', ["b"]),
        ('globals()["my pump"] = globals()["if"] = Motor("M1")\nprint(globals()["if"])', ["M1"]),
    ],
)
def test_the_code_has_the_name_that_is_bound_where_the_file_prints(
    tmp_path: Path, declared: str, codes: list[str]
) -> None:
    assert names_in(recorded(tmp_path, panel(declared))[1]) == codes


def names_in(text: str) -> list[str]:
    """Return what each `load()`, `wire()` and `power()` of a printed text names."""
    return re.findall(r"(?:load|wire|power)\((.*?)\)", text)


def test_a_device_of_another_file_has_the_name_of_the_file_that_prints(tmp_path: Path) -> None:
    for area, tag in (("area1", "M1"), ("area2", "M2")):
        text = HEAD.replace('"OTHER"', f'"{area}"').replace('"END"', f'"{area}T"')
        text = text.replace('"Main"', f'"{area}"') + f'    pump = Motor("{tag}")\n'
        (tmp_path / f"{area}.py").write_text(f"{text}old = pump\n", encoding="utf-8")
    source = (
        "from area1 import pump as feed_pump\nfrom area2 import pump as drain_pump\n"
        "import area1\nprint(feed_pump)\nprint(drain_pump)\nprint(area2_pump := area1.pump)\n"
        "del feed_pump, area2_pump\nprint(area1.pump)\n"
        "from ferrule.hardware.generic import Motor\nfrom area1 import *\n"
        "pump = drain_pump\nprint(old)\nprint(pump)\n"
    )
    names = names_in(recorded(tmp_path, source)[1])
    assert names == ["feed_pump", "drain_pump", "feed_pump", "M1", "old", "drain_pump"]


def test_each_cell_of_a_notebook_has_the_names_of_the_notebook(tmp_path: Path) -> None:
    source = (
        'space = {}\nexec("from ferrule.hardware.generic import *", space)\nspace["MAIN"] = '
        'Location("X")\nexec("with MAIN: pump = Motor(\'M1\')", space)\n'
        'exec("print(pump)", space)\nexec("old = pump; del pump", space)\nexec("print(old)", space)'
    )
    assert names_in(recorded(tmp_path, f"{HEAD}{source}")[1]) == ["pump", "old"]


def test_a_block_with_no_tag_on_two_devices_has_no_code(tmp_path: Path) -> None:
    declared = (
        'x = AuxBlock(aux="NO")\nc1, c2 = Contactor("C1"), Contactor("C2")\n'
        "c1.mount(x)\nc2.mount(x)\nprint(c1)"
    )
    last = recorded(tmp_path, panel(declared))[1].splitlines()[-1]
    assert last.split() == ["aux", "53-54", "NO"]


def test_an_f_string_has_the_short_form(tmp_path: Path) -> None:
    source = panel(
        'pump = Motor("M1")\ntb = Strip("TB1", T=Terminals(2))\n'
        'horn = Horn("H1", f"See {tb} and {pump}")\nprint(f"{pump:>14}|{pump!s:.2}|{tb}")'
    )
    project, text = recorded(tmp_path, source)
    assert project.devices[-1].description == 'See Strip("TB1") and Motor("M1")'
    assert text == '   Motor("M1")|M1|Strip("TB1")\n'


def test_a_device_with_no_tag_has_no_code(tmp_path: Path) -> None:
    source = panel('X = AuxBlock(aux="NO")\nprint(X)\nprint([X])')
    assert recorded(tmp_path, source)[1] == (
        "AuxBlock with no tag\n  aux  53-54  NO\n[AuxBlock()]\n"
    )


def test_a_strip_shows_a_run_of_terminals_on_one_line(tmp_path: Path) -> None:
    declared = (
        'TB1 = Strip("TB1", P=Bank(4), J=Comb(), Q=Bank([7] * 3), V24=Terminals(1), '
        'T=Terminals(20), M=Terminals([40, 41, "GND", "A/B"]))'
    )
    assert printed(tmp_path, declared) == (
        "TB1  Strip\n"
        "  P    1 to 4   bank of 4, comb to Q  TB1.P\n"
        "       1 to 4   in the bank           TB1[1] to TB1[4]\n"
        "  Q    7        bank of 3             TB1.Q\n"
        "       7        in the bank           TB1[7]\n"
        "  V24  8                              TB1.V24\n"
        "  T    9 to 28                        TB1[9] to TB1[28]\n"
        "  M    40                             TB1[40]\n"
        "       41                             TB1[41]\n"
        "       GND                            TB1.GND\n"
        "       A/B                            TB1.A_B\n"
    )


STRIPS = {
    "groups": 'TB1 = Strip("TB1", P=Bank(4), V24=Terminals(1), T=Terminals(8), '
    'M=Terminals([40, "GND", "A/B", "1.5"]))',
    "bank with markings": 'TB1 = Strip("TB1", P=Bank([1, 1, "X", "Y"]), Q=Bank(["1.1", "1.2"]))',
    "levels": 'X1 = Strip("X1", part=KN_TL14, P=Bank(4), N=Bank(4, level=2), '
    "S=Terminals(4, level=3))",
    "ZIPLink module": 'ZL1 = ZL_RTB20("ZL1")',
    "ZIPLink module with its own markings": 'ZL1 = ZL_RTB20("ZL1", T=Terminals([*range(101, 121)]))',
    "ZIPLink module on a card": 'PLC1 = C0_10DD2E_D("PLC1")\n'
    'ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])',
}


@pytest.mark.parametrize("declared", STRIPS.values(), ids=STRIPS.keys())
def test_a_row_lands_on_each_terminal_that_a_strip_shows(tmp_path: Path, declared: str) -> None:
    for line in lines_of(printed(tmp_path, declared)):
        # A run names its first and its last terminal. Its pins are the markings of the two.
        codes, marks = line.code.split(" to "), line.pins.split(" to ")
        for code, mark in zip(codes, marks, strict="bank of" not in line.what):
            source = f'{panel(declared)}with Sheet("S"):\n    with power(N): feed({code})\n'
            project, _ = recorded(tmp_path, source)
            built = ferrule.build(project)
            last = len(source.splitlines())
            errors = [f for f in built.findings if f.level == "error" and f.where.line == last]
            assert errors == [], (line, code)
            (wire,) = [w for w in built.wires if w.kind == "wire"]
            (end,) = [e for e in (wire.start, wire.end) if isinstance(e, TerminalId)]
            if "bank of" not in line.what:
                assert end.marking == mark, (line, code)


@pytest.mark.parametrize("declared", [*NAMED.values(), *STRIPS.values()])
def test_the_text_is_plain(tmp_path: Path, declared: str) -> None:
    # A Windows console may lack any other character.
    text = printed(tmp_path, declared)
    assert text.isascii() and "\t" not in text
    assert not any(line.endswith(" ") for line in text.splitlines())


# ── repr() ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("declared", "short"),
    [
        ('X = Contactor("C1", aux="NO")', 'Contactor("C1")'),
        ('X = Pushbutton("PB1", "Start")', 'Pushbutton("PB1")'),
        ('X = Motor("M1", hp=5, volts="480vac", leads={"T1": "BLK"})', 'Motor("M1")'),
        ('X = RS4N_DE("R5-8")', 'RS4N_DE("R5-8")'),
        ("X = Suppressor()", "Suppressor()"),
        # The socket prints under the tag of the relay, and its own declaration has none.
        ('X = RelaySocket()\nControlRelay("CR1").mount(X)', "RelaySocket()"),
        ('X = Strip("TB1", P=Bank(4))', 'Strip("TB1")'),
        ('X = ZL_RTB20("ZL1")', 'ZL_RTB20("ZL1")'),
    ],
)
def test_repr_is_the_short_form(tmp_path: Path, declared: str, short: str) -> None:
    source = panel(f"{declared}\nprint(repr(X))\nprint([X], {{'a': X}})")
    project, text = recorded(tmp_path, source)
    assert text == f"{short}\n[{short}] {{'a': {short}}}\n"
    assert [f.code for f in project.findings] in ([], ["untagged"])


def test_repr_of_a_cable_is_like_that_of_a_device(tmp_path: Path) -> None:
    source = HEAD + "print([Cable('W-1', ends=(OTHER.ethernet, OTHER.ethernet))])\n"
    assert recorded(tmp_path, source)[1] == '[Cable("W-1")]\n'


def test_a_dataclass_keeps_the_repr_that_its_body_writes(tmp_path: Path) -> None:
    source = panel(
        "from dataclasses import dataclass\n"
        "@dataclass(kw_only=True)\nclass Lamp(Horn):\n    size: int = 1\n"
        "@dataclass(kw_only=True)\nclass Named(Horn):\n"
        '    def __repr__(self):\n        return "mine"\n'
        'print([Lamp("H1"), Named("H2")])'
    )
    assert recorded(tmp_path, source)[1] == '[Lamp("H1"), mine]\n'


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ('F1 = Fuse("F1", amps=R1)', 'amps=ControlRelay("R1") is not a number'),
        ('F1 = Horn("F1", volts=[R1, TB])', 'volts=[ControlRelay("R1"), Strip("TB")] is not a'),
        ("R1.contact[R1]", 'R1 has no part contact[ControlRelay("R1")]'),
        ("PLC1.x[R1]", 'PLC1 has no part x[ControlRelay("R1")]'),
        ("TB[R1]", 'TB has no TB[ControlRelay("R1")]'),
        ('TB2 = Strip("TB2", A=Bank([R1]))', 'ControlRelay("R1") is not a marking'),
    ],
)
def test_a_message_shows_a_device_in_the_short_form(
    tmp_path: Path, statement: str, message: str
) -> None:
    declared = (
        'R1 = ControlRelay("R1")\nTB = Strip("TB", T=Terminals(2))\nPLC1 = C0_10DD2E_D("PLC1")\n'
    )
    project, _ = recorded(tmp_path, panel(declared + statement))
    (found,) = project.findings
    assert message in found.message


def test_a_device_as_a_marking_stays_on_one_line_of_the_lists(tmp_path: Path) -> None:
    source = panel('R1 = ControlRelay("R1")\nTB = Strip("TB", A=Bank([R1]))')
    source += 'with Sheet("S"):\n    with power(N): feed(TB.A)\n'
    built = ferrule.build(recorded(tmp_path, source)[0])
    assert [str(wire.end) for wire in built.wires] == ['TB:ControlRelay("R1")']


# ── printing changes nothing ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("declared", "text"),
    [
        ('X = Contactor("C1", aux="XX")', "C1  Contactor\n"),
        ("X = Contactor(TB.nope)", "Contactor\n"),
        ('X = RelaySocket("K1", leads=TB.nope)', "K1  RelaySocket\n"),
        ('X = Strip("TB2", A=3)', "TB2  Strip\n"),
        ("X = Strip(TB.nope)", "Strip\n"),
    ],
)
def test_a_device_that_a_finding_left_out_prints(tmp_path: Path, declared: str, text: str) -> None:
    source = panel(f'TB = Strip("TB", T=Terminals(2))\n{declared}')
    plain, _ = recorded(tmp_path, source)
    project, out = recorded(tmp_path, f"{source}print(X, repr(X), sep='\\n')\n")
    assert out.startswith(f"{text}  left out of the drawing, because a finding reports it\n")
    assert out.count("\n") == 3
    assert project.findings == plain.findings
    assert len(project.findings) == 1


def test_a_class_prints_its_device_before_the_declaration_is_recorded(tmp_path: Path) -> None:
    source = panel(
        "class Loud(Horn):\n"
        "    def define(self):\n        print(self, [self])\n        return super().define()\n"
        'X = Loud("H1")'
    )
    project, text = recorded(tmp_path, source)
    assert (project.findings, text) == ([], 'H1  Loud [Loud("H1")]\n')


# Drawings with mistakes that depend on what the drawing used before. A print of the devices
# between two statements must not count as a use, or as a name that a row writes.
FAULTY = panel(
    'C1 = Contactor("C1", aux="NO")\n'
    'PB1 = Pushbutton("PB1")\n'
    'C1.mount(AuxBlock(aux="NO"))\n'
    'PB1.mount(ContactBlock(contacts="NC"))\n'
    'C2 = Contactor("C2")\n'
    "S1 = RelaySocket()\n"
    'TB1 = Strip("TB1", P=Bank(2), T=Terminals(4))\n'
    'C2.spare("poles")\n'
    'C2.mount(AuxBlock(aux="NO"))\n'
    'C3 = Contactor("C3", aux="XX")\n'
    "PB1.lamp"
) + (
    'with Sheet("S"):\n'
    "    with power(L1, ret=N):\n"
    "        with wire(PB1.nc, C1.aux): load(C1)\n"
    "    with power(L1): feed(TB1.P)\n"
    "    with power(TB1.P, ret=N):\n"
    "        with wire(C1.aux[1]): load(C2)\n"
)
EXAMPLES = Path(__file__).parent.parent / "examples"
DRAWINGS = {
    "mistakes": FAULTY,
    "pump": EXAMPLES / "pump" / "pump.py",
    "tumbler": EXAMPLES / "tumbler" / "tumbler.py",
}


def _show() -> None:
    """Print each device and each strip that the drawing has bound to a name so far."""
    for value in list(sys._getframe(1).f_globals.values()):
        if isinstance(value, Device | Strip):
            print(value, repr(value), [value])


class _Prints(ast.NodeTransformer):
    """Adds a call of `_show()` after every statement of a drawing, on the line of the statement."""

    def generic_visit(self, node: ast.AST) -> ast.AST:
        super().generic_visit(node)
        body = getattr(node, "body", None)
        if isinstance(node, ast.Module | ast.With) and isinstance(body, list):
            node.body = [one for old in body for one in (old, _call_after(old))]
        return node


def _call_after(node: ast.stmt) -> ast.stmt:
    call = ast.parse("_show()").body[0]
    for part in ast.walk(call):
        ast.copy_location(part, node)
    return call


def compile_with_prints(text: str, file: str, mode: str) -> Any:
    """Compile a drawing with the calls of `_show()` in it."""
    return compile(_Prints().visit(ast.parse(text)), file, mode)


@pytest.mark.parametrize("drawing", DRAWINGS.values(), ids=DRAWINGS.keys())
def test_a_print_after_every_statement_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drawing: str | Path
) -> None:
    text = drawing if isinstance(drawing, str) else drawing.read_text(encoding="utf-8")

    def outputs() -> tuple[object, ...]:
        project, out = recorded(tmp_path, text)
        built = ferrule.build(project)
        pages = package(built)
        lock = tmp_path / "panel.ferrule.lock"
        write_any_lock(built)
        written = lock.read_text(encoding="utf-8")
        lock.unlink()
        drawn = [svg(draw(built, page)) for page in pages.pages]
        printouts.append(out)
        return [str(f) for f in built.findings], built.wires, written, drawn, pages.findings

    printouts: list[str] = []
    plain = outputs()
    monkeypatch.setattr("builtins._show", _show, raising=False)
    # `ferrule.record` is the function, so the module comes from `sys.modules`.
    recorder = sys.modules["ferrule.record"]
    monkeypatch.setattr(recorder, "compile", compile_with_prints, raising=False)
    assert outputs() == plain
    assert printouts[0] == "" and len(printouts[1].splitlines()) > 100
