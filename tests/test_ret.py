"""A power block's `ret=`: the return rail of the rows in the block.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text, codes, found, tumbler
from texts import without_apart, without_ratings

import ferrule
from ferrule.built import BuiltBranches, BuiltPartRef, BuiltProject, BuiltRailRef
from ferrule.project import PowerBlock

RAILS = (
    'with MAIN: P, N1 = Rail.supply("P", neutral="N1", volts="24vdc"); '
    'P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")'
)


def panel(devices: str, sheet: str, after: str = "") -> str:
    """Return a drawing file with the rails P, N1 and N2, *devices* in Main, and *sheet* in S.

    P and N1 are the + and 0 V of one 24 VDC supply. N2 is the 0 V of another one.

    Line 6 holds the first device, and the sheet starts on the line after the last.
    """
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'MAIN = Location("Main")\n'
        f"{RAILS}\n"
        "with MAIN:\n"
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
        + after
    )


R = 'R{n} = ControlRelay("R{n}").spare("contact")'
R1, R2, R3 = (R.format(n=n) for n in (1, 2, 3))
LS1 = 'LS1 = LimitSwitch("LS1")'
TS1 = 'TS1 = TempSwitch("TS1")'


def ends(built: BuiltProject, pin: str) -> list[tuple[str, str, int | None, int]]:
    """Return the wires that end on *pin*: their other end, number, sheet number and line."""
    return [
        (str(w.start) if str(w.end) == pin else str(w.end), w.number or "", w.sheet, w.line)
        for w in built.wires
        if pin in (str(w.start), str(w.end))
    ]


def point_of(built: BuiltProject, pin: str) -> str | None:
    """Return the name of the point that *pin* is on, or None."""
    tag, _, name = pin.partition(":")
    device = next(d for d in built.devices if d.tag == tag)
    point = device.points[name]
    return next((p.name for p in built.points if p.id == point), None)


# Lines 6 to 8 declare LS1, R1 and R2. Line 10 writes ret=.
BASIC = panel(
    f"{LS1}\n{R1}\n{R2}",
    "with power(P, ret=N1):\n    with wire(LS1.no): load(R1)\n    load(R2)",
)


def test_ret_lands_each_return_pin(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BASIC, "panel.py")
    assert built.findings == []
    # The wire runs from the rail. It is on sheet 2 with its row, and on the line that writes ret=.
    assert ends(built, "R1:A2") == [("N1", "N1", 2, 10)]
    assert ends(built, "R2:A2") == [("N1", "N1", 2, 10)]


# A nested power() names its own ret=. One without ret= keeps the outer one.
NESTED = panel(
    f"{LS1}\n{R1}\n{R2}\n{R3}",
    "with power(P, ret=N1):\n"
    "    with wire(LS1.no) as X:\n"
    "        load(R1)\n"
    "        with power(X, ret=N2):\n"
    "            load(R2)\n"
    "        with power(X):\n"
    "            load(R3)",
)


def test_nested_power_names_its_own_ret(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NESTED, "panel.py")
    # The three rows all start from the one screw of LS1, so the build chains
    # them and the screw is not full.
    assert messages(built) == [("chained", "LS1:14 is chained to R1:A1, R2:A1, R3:A1.")]
    assert [point_of(built, f"R{n}:A2") for n in (1, 2, 3)] == ["N1", "N2", "N1"]


# The guard switches R1's return, so ret= leaves R1:A2 on the guard's point.
SWITCHED = panel(
    f"{LS1}\n{TS1}\n{R1}\n{R2}",
    "with power(P, ret=N1):\n"
    "    with wire(LS1.no): load(R1)\n"
    "    load(R2)\n"
    "with power(N1):\n"
    "    with wire(TS1.nc) as R1_RET: ...",
    "R1.pin(Return, R1_RET)\n",
)


def test_a_return_switched_in_a_row_keeps_its_row(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SWITCHED, "panel.py")
    assert built.findings == []
    assert [end for end, *_ in ends(built, "R1:A2")] == ["TS1:12"]
    assert point_of(built, "R2:A2") == "N1"


# Line 6 pins R1's return to N2, and line 8 writes ret=N1.
PIN_ELSEWHERE = panel(f"{R1}.pin(Return, N2)", "with power(P, ret=N1):\n    load(R1)")


def test_a_pin_to_another_point_is_a_finding(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, PIN_ELSEWHERE, "panel.py")
    finding = found(built.findings, "pin-two-points", path, 6)
    assert finding.message == "The .pin() puts R1:A2 on N2, and ret= puts it on N1."
    assert [f.where.line for f in finding.frames] == [6, 8]
    assert [caret_text(finding, i) for i in (0, 1)] == ["N2", "N1"]
    assert finding.hint == (
        "remove A2 from the .pin(), or move the row to a power() whose ret= is N2"
    )
    assert [f.code for f in built.findings] == ["pin-two-points"]
    # The .pin() stays, and ret= adds nothing.
    assert [end for end, *_ in ends(built, "R1:A2")] == ["N2"]


def test_a_pin_to_the_same_point_makes_one_wire(tmp_path: Path) -> None:
    text = PIN_ELSEWHERE.replace(".pin(Return, N2)", ".pin(Return, N1)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    # The one wire is the .pin()'s, from its line and on no sheet.
    assert ends(built, "R1:A2") == [("N1", "N1", None, 6)]


# Lines 8 and 9 end rows on R1 under two ret= points.
TWO_RETS = panel(R1, "with power(P, ret=N1): load(R1)\nwith power(P, ret=N2): load(R1)")


def test_one_part_under_two_rets_is_on_neither(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_RETS, "panel.py")
    finding = found(built.findings, "ret-two-points", path, 8)
    assert finding.message == (
        "ret= puts R1:A2 on N1 in one power() and on N2 in another, so it is on neither."
    )
    assert [f.where.line for f in finding.frames] == [8, 9]
    assert [caret_text(finding, i) for i in (0, 1)] == ["R1", "R1"]
    assert finding.hint == "give the blocks the same ret=, or move the rows under one ret="
    # Neither ret= stands, and the one finding covers the pin: no short, no unconnected pin.
    assert [f.code for f in built.findings] == ["ret-two-points"]
    assert point_of(built, "R1:A2") is None


def test_one_part_under_two_equal_rets_is_on_their_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_RETS.replace("ret=N2", "ret=N1"), "panel.py")
    # The two rows are the same, and the second one is the only fault.
    assert codes(built) == [("row-twice", 9)]
    assert [end for end, *_ in ends(built, "R1:A2")] == ["N1"]


# A relay module with a relay in each socket. Line 6 imports it.
CARD = "from ferrule.hardware.automationdirect import RS4N_DE\n"

# Line 7 jumpers the coil commons 1 to 4 to N2. Line 13 puts coil 2's common, K:2, on N1.
JUMPERED = panel(
    CARD + 'K = RS4N_DE("K").pin("1..4", N2, jumpered=True)'
    '.spare("ch[1]", "ch[2]", "ch[3]", "ch[4]")',
    "with power(P):\n"
    "    load(K.coil[1])\n"
    "    load(K.coil[3])\n"
    "    load(K.coil[4])\n"
    "with power(P, ret=N1):\n"
    "    load(K.coil[2])",
)


def test_ret_on_a_jumpered_pin_is_linked_apart(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, JUMPERED, "panel.py")
    ret = [f for f in built.findings if "ret=" in f.message]
    assert len(ret) == 1
    finding = ret[0]
    assert (finding.code, finding.where.line) == ("linked-apart", 7)
    assert finding.message == "The jumpered .pin() puts K:2 on N2, and ret= puts it on N1."
    assert [f.where.line for f in finding.frames] == [7, 13]
    assert [caret_text(finding, i) for i in (0, 1)] == ['"1..4"', "N1"]
    assert finding.hint == "leave 2 out of the jumpered pins, or change ret= to N2"
    # The run stays whole, so the jumper still reaches K:2, K:3 and K:4.
    assert without_apart(built.findings) == [finding]
    assert [point_of(built, f"K:{n}") for n in (1, 2, 3, 4)] == ["N2"] * 4


# A part with no Return pin ignores ret=, and so does a block whose parts have none.
NO_RETURN = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load
class Lamp(Device):
    lamp = Load("X1")
class Card(Device):
    x = Input("X1")
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
PE = Rail.earth("PE")
with MAIN:
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).spare().pin(Earth, PE)
    DC_0V = PWS1.neg("0vdc")
    LS1 = LimitSwitch("LS1")
    H1 = Lamp("H1")
    IN1 = Card("IN1")
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no): sense(IN1.x)
        load(H1)
"""


def test_ret_on_a_block_with_no_return_pin_adds_nothing(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NO_RETURN, "panel.py")
    # The lone line is a supply-one-line info: nothing measures a voltage on it.
    assert [f.code for f in built.findings] == ["supply-one-line"]
    # No pin returns to 0vdc, so the supply's output gets no wire.
    assert ends(built, "PWS1:-") == []


# Line 12 starts two lines and writes ret=.
TWO_LINES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load
class Coil2(Device):
    coil = Load("A1", "B1", Return("C"))
MAIN = Location("Main")
L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")
with MAIN:
    K1 = Coil2("K1")
with Sheet("S"):
    with power(L1, L2, ret=N): load(K1)
"""


def test_ret_on_a_block_of_several_lines_is_a_finding(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_LINES, "panel.py")
    finding = found(built.findings, "ret-lines", path, 12)
    assert finding.message == "power() starts 2 lines, and ret= needs one"
    assert caret_text(finding) == "N"
    assert finding.hint == (
        "remove ret=. The second line lands on the Return pin of a load with two pins. Connect "
        "the return of any other load with .pin(Return, point)"
    )
    # The finding covers K1:C, which the build connects to nothing.
    assert [f.code for f in built.findings] == ["ret-lines"]
    assert ends(built, "K1:C") == []


# Line 13 gives ret= a source that starts two lines.
TWO_LINE_RET = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Source
class Pair(Device):
    out = Source("1", "2")
MAIN = Location("Main")
(P,) = Rail.supply("P")
with MAIN:
    S1 = Pair("S1").spare()
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=S1): load(R1)
"""


def test_ret_on_a_point_of_several_lines_is_a_finding(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_LINE_RET, "panel.py")
    finding = found(built.findings, "line-count", path, 13)
    assert finding.message == "2 lines, and ret= accepts one"
    assert caret_text(finding) == "S1"
    assert finding.hint == (
        "give ret= one line: a rail, a supply output or a point named with `as`"
    )
    # The finding covers R1:A2, which the build connects to nothing.
    assert [f.code for f in built.findings] == ["line-count"]
    assert ends(built, "R1:A2") == []


# ret= names a point that `as` gave the end of a wire.
NAMED = panel(
    f"{TS1}\n{R1}",
    "with power(N1):\n    with wire(TS1.nc) as RET: ...\nwith power(P, ret=RET):\n    load(R1)",
)


def test_ret_takes_a_named_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NAMED, "panel.py")
    # ret= uses RET, so RET is not an unused point.
    assert built.findings == []
    assert [end for end, *_ in ends(built, "R1:A2")] == ["TS1:12"]


def test_ret_on_the_earth_rail_is_a_circuit_on_earth(tmp_path: Path) -> None:
    text = BASIC.replace('"N2", volts="24vdc")\n', '"N2", volts="24vdc"); PE = Rail.earth("PE")\n')
    path, built = build_text(tmp_path, text.replace("ret=N1", "ret=PE"), "panel.py")
    finding = found(built.findings, "earth-rail-circuit", path, 10)
    assert caret_text(finding) == "PE"


def record_text(tmp_path: Path, text: str) -> ferrule.RecordedProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.record(path)


def test_ret_that_is_not_a_point_is_a_finding(tmp_path: Path) -> None:
    project = record_text(tmp_path, BASIC.replace("ret=N1", 'ret="N1"'))
    finding = found(project.findings, "bad-item", tmp_path / "panel.py", 10)
    assert caret_text(finding) == '"N1"'
    assert finding.hint == (
        "give ret= one rail, supply output, terminal, bank, cable core, device screw or named "
        "point, such as ret=DC_0V"
    )


def test_ret_on_a_load_part_is_a_finding(tmp_path: Path) -> None:
    text = BASIC.replace(f"{R2}\n", f"{R2}\n    {R3}\n").replace("ret=N1", "ret=R3.coil")
    project = record_text(tmp_path, text)
    finding = found(project.findings, "not-source", tmp_path / "panel.py", 11)
    assert finding.message == (
        "a Load part, and ret= accepts only a Source, a rail, a terminal or a named point"
    )
    assert caret_text(finding) == "R3.coil"


def test_record_keeps_ret_on_the_block(tmp_path: Path) -> None:
    project = record_text(tmp_path, NESTED)
    outer = project.sheets[0].body[0]
    assert isinstance(outer, PowerBlock)
    assert outer.ret is next(rail for rail in project.rails if rail.name == "N1")
    assert outer.ret_at is not None
    assert outer.ret_at.line == 11


# ── several parts, and pins that a device ties together ─────────────────

# Device types whose Return pin is tied to another pin.
TYPES = """\
from ferrule.device import Device
from ferrule.parts import Attach, Contact, Joins, Jumper, Load, Pin, Source, Through
class Jmp(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("3", "4"))
    link = Jumper("A2", "3")
class Joined(Device):
    coil = Load("A1", Return("A2"), default=True)
    com = Through("C", "D")
    inside = Joins("A2", "C")
class Two(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    link = Jumper("A2", "B2")
class TwoJoined(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    inside = Joins("A2", "B2")
class Carrier(Device):
    coil = Load("A1", Return("A2"), default=True)
    socket = Attach("A2", kind="s1")
class Mid(Device):
    body = Load("1", Return("2"))
    plug = Attach("2", kind="s1", plug=True)
    socket = Attach("2", kind="s2")
class Top(Device):
    mon = Through("2", "3")
    plug = Attach("2", kind="s2", plug=True)
class Led(Device):
    led = Load("1", Return("2"))
    plug = Attach("2", kind="s1", plug=True)
class Supplied(Device):
    coil = Load("A1", Return("A2"), default=True)
    out = Source("V")
    link = Jumper("A2", "V")
class JoinedSource(Device):
    coil = Load("A1", Return("A2"), default=True)
    out = Source("V")
    inside = Joins("A2", "V")
class Coil2(Device):
    coil = Load("A1", "B1", Return("C"))
class Both(Device):
    coil = Load("V+", Return("0V"), default=True)
    neg = Source("0V")
class TwoOuts(Device):
    v = Source("V")
    w = Source("W")
    inside = Joins("V", "W")
class Series(Device):
    poles = Through(("1", "2"), ("3", "4"), default=True)
    coil = Load("C1", Return("C2"))
    across = Jumper("2", "3")
    tap = Jumper("3", "C2")
class TwoHosts(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    inside = Joins("A2", "B2")
    one = Attach("A2", kind="s1")
    two = Attach("B2", kind="s3")
class LedB(Device):
    led = Load("1", Return("2"))
    plug = Attach("2", kind="s3", plug=True)
class Chained(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    one = Joins("A2", "M")
    two = Joins("M", "B2")
    mid = Pin("M")
"""


def typed(devices: str, sheet: str, after: str = "") -> str:
    """Return a drawing file like `panel()`, with the device types in TYPES."""
    first, second, rest = panel(devices, sheet, after).split("\n", 2)
    return f"{first}\n{second}\n{TYPES}{rest}"


def lands(built: BuiltProject, pin: str) -> list[str]:
    """Return the other end of each wire on *pin*, in order of name."""
    return sorted(end for end, *_ in ends(built, pin))


def messages(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and message of each finding of `without_apart()`, sorted."""
    return sorted((f.code, f.message) for f in without_apart(without_ratings(built.findings)))


def apart(pin: str, one: str, two: str) -> tuple[str, str]:
    """Return the ret-two-points finding for *pin* under two `ret=` points."""
    return (
        "ret-two-points",
        f"ret= puts {pin} on {one} in one power() and on {two} in another, so it is on neither.",
    )


def disagrees(pin: str, kept: str, ret: str) -> tuple[str, str]:
    """Return the finding for a `.pin()` that keeps *pin* on *kept* when `ret=` names *ret*."""
    return "pin-two-points", f"The .pin() puts {pin} on {kept}, and ret= puts it on {ret}."


TS2 = 'TS2 = TempSwitch("TS2")'
TWO_POINTS = (
    "with power(N1):\n    with wire(TS1.nc) as RET1: ...\n    with wire(TS2.nc) as RET2: ...\n"
)
TWO_PARTS = panel(
    f"{TS1}\n{TS2}\n{R1}\n{R2}",
    TWO_POINTS + "with power(P, ret=RET1): load(R1); load(R2)\n"
    "with power(P, ret=RET2): load(R1); load(R2)",
)
TWO_PARTS_ON_RAILS = panel(
    f"{R1}\n{R2}",
    "with power(P, ret=N1): load(R1); load(R2)\nwith power(P, ret=N2): load(R1); load(R2)",
)
RETS_AND_PINS = panel(
    f"{TS1}\n{TS2}\n{R1}\n{R2}",
    TWO_POINTS + "with power(P, ret=RET1): load(R1)\n"
    "with power(P, ret=RET2): load(R1)\n"
    "with power(P): load(R2)",
    'R2.pin("A2", RET1).pin(Return, RET2)\n',
)
RETS_AND_PINS_ON_RAILS = panel(
    f'{R1}\n{R2}.pin("A2", N1).pin(Return, N2)',
    "with power(P, ret=N1): load(R1)\nwith power(P, ret=N2): load(R1)\nwith power(P): load(R2)",
)


def test_two_parts_under_two_rets_join_no_points(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_PARTS, "panel.py")
    assert messages(built) == [apart(f"R{n}:A2", "RET1", "RET2") for n in (1, 2)]
    assert [point_of(built, f"R{n}:A2") for n in (1, 2)] == [None, None]
    assert lands(built, "TS1:12") == lands(built, "TS2:12") == []


def test_two_parts_under_two_ret_rails_short_nothing(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_PARTS_ON_RAILS, "panel.py")
    assert messages(built) == [apart(f"R{n}:A2", "N1", "N2") for n in (1, 2)]
    assert [point_of(built, f"R{n}:A2") for n in (1, 2)] == [None, None]


@pytest.mark.parametrize(
    ("text", "one", "two"),
    [(RETS_AND_PINS, "RET1", "RET2"), (RETS_AND_PINS_ON_RAILS, "N1", "N2")],
    ids=["as points", "rails"],
)
def test_two_rets_and_two_pins_join_no_points(
    tmp_path: Path, text: str, one: str, two: str
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == [
        ("pin-two-points", f"Two .pin()s put R2:A2 on {one} and on {two}, so it is on neither."),
        apart("R1:A2", one, two),
    ]
    assert lands(built, "R1:A2") == lands(built, "R2:A2") == []


# Lines 8 to 10 end rows on R1. Two of the three blocks have one ret=.
THREE_BLOCKS = panel(
    R1,
    "with power(P, ret=N1): load(R1)\n"
    "with power(P, ret=N2): load(R1)\n"
    "with power(P, ret=N2): load(R1)",
)


def test_the_finding_names_each_point_once(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, THREE_BLOCKS, "panel.py")
    # Lines 9 and 10 are the same row.
    assert codes(built) == [("ret-two-points", 8), ("row-twice", 10)]
    assert messages(built)[0] == apart("R1:A2", "N1", "N2")
    assert [f.where.line for f in built.findings[0].frames] == [8, 9, 10]


# Line 6 pins R1's return. Lines 8 and 9 put it on N1 and N2 with ret=.
PIN_AND_TWO_RETS = panel(
    f"{R1}.pin(Return, N1)", "with power(P, ret=N1): load(R1)\nwith power(P, ret=N2): load(R1)"
)
PIN_ON_P_AND_TWO_RETS = PIN_AND_TWO_RETS.replace(".pin(Return, N1)", ".pin(Return, P)")


def test_a_pin_beside_two_rets_stays(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, PIN_AND_TWO_RETS, "panel.py")
    assert messages(built) == [disagrees("R1:A2", "N1", "N2")]
    finding = found(built.findings, "pin-two-points", path, 6)
    assert [f.where.line for f in finding.frames] == [6, 9]
    assert ends(built, "R1:A2") == [("N1", "N1", None, 6)]

    # One finding for each ret= point that the .pin() disagrees with.
    _, built = build_text(tmp_path, PIN_ON_P_AND_TWO_RETS, "panel.py")
    assert messages(built) == [disagrees("R1:A2", "P", "N1"), disagrees("R1:A2", "P", "N2")]
    assert lands(built, "R1:A2") == ["P"]


# Two .pin()s disagree. The ret= is judged once they agree.
TWO_PINS_AND_RET = panel(f'{R1}.pin(Return, N1).pin("A2", N2)', "with power(P, ret=P): load(R1)")


def test_two_pins_that_disagree_are_reported_before_ret(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_PINS_AND_RET, "panel.py")
    assert messages(built) == [
        ("pin-two-points", "Two .pin()s put R1:A2 on N1 and on N2, so it is on neither.")
    ]
    assert lands(built, "R1:A2") == []


# Three ret= points, one of them an `as` point.
THREE_POINTS = panel(
    f"{TS1}\n{R1}",
    "with power(N1):\n    with wire(TS1.nc) as RET2: ...\n"
    "with power(P, ret=N1): load(R1)\n"
    "with power(P, ret=RET2): load(R1)\n"
    "with power(P, ret=N2): load(R1)",
)


def test_three_ret_points(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, THREE_POINTS, "panel.py")
    assert messages(built) == [
        (
            "ret-two-points",
            "ret= puts R1:A2 on N1, N2 and RET2 in different power() blocks, so it is on none "
            "of them.",
        )
    ]
    # RET2 gets no unconnected-pin of its own, because the finding covers it.
    assert lands(built, "R1:A2") == lands(built, "TS1:12") == []


# A row or a `.pin()` to an `as` point, on a pin that is tied to the Return pin, places it.
BY_JUMPER = typed(
    f'{TS1}\n{R1}.pin(Return, P)\nK = Jmp("K")',
    "with power(N2):\n    with wire(TS1.nc, K.contact): load(R1)\nwith power(P, ret=N1): load(K)",
)
BY_JUMPER_SAME = BY_JUMPER.replace("power(N2)", "power(N1)")
# TOP plugs into MID, so MID's spare pin is declared after the stack.
BY_STACK = typed(
    f'{TS1}\n{R1}.pin(Return, P)\nMID = Mid("MID")\nTOP = Top("TOP")\n'
    'C1 = Carrier("C1").mount(MID, TOP)',
    "with power(N2):\n    with wire(TS1.nc, TOP.mon): load(R1)\nwith power(P, ret=N1): load(C1)",
    'MID.spare("1")\n',
)
BY_JOINS = typed(
    f'{TS1}\n{R1}.pin(Return, P)\nK = Joined("K")',
    "with power(N1):\n    with wire(TS1.nc, K.com): load(R1)\nwith power(P, ret=N1): load(K)",
)
BY_JOINS_DIRECT = typed(
    f'{R1}.pin(Return, P)\nK = Joined("K")',
    "with power(N1):\n    with wire(K.com): load(R1)\nwith power(P, ret=N1): load(K)",
)
AS_RET = "with power(N1):\n    with wire(TS1.nc) as RET: ...\n"
AS_STACK = typed(
    f'{TS1}\nMID = Mid("MID")\nTOP = Top("TOP").spare("3")\nC1 = Carrier("C1").mount(MID, TOP)',
    AS_RET + "with power(P, ret=N1): load(C1)",
    'MID.spare("1")\nTOP.pin("2", RET)\n',
)
AS_JUMPER = typed(
    f'{TS1}\nK = Jmp("K").spare("4")',
    AS_RET + "with power(P, ret=N1): load(K)",
    'K.pin("3", RET)\n',
)
AS_JOINS = typed(
    f'{TS1}\nK = Joined("K").spare("D")',
    AS_RET + "with power(P, ret=N1): load(K)",
    'K.pin("C", RET)\n',
)
# Each drawing is valid. It names the pin that the wire lands on, and the other end. In the two
# mounts, the row and the .pin() name TOP:2. TOP:2 and MID:2 are plugs, and a mounted plug pin
# carries no wire, so the wire lands on C1:A2.
SWITCHED_TIES = {
    "row, jumper": (BY_JUMPER, "K:3", "TS1:12"),
    "row, jumper, same rail": (BY_JUMPER_SAME, "K:3", "TS1:12"),
    "row, two mounts": (BY_STACK, "C1:A2", "TS1:12"),
    "row, joins": (BY_JOINS, "K:C", "TS1:12"),
    "row, joins, on the rail": (BY_JOINS_DIRECT, "K:C", "N1"),
    "as, two mounts": (AS_STACK, "C1:A2", "TS1:12"),
    "as, jumper": (AS_JUMPER, "K:3", "TS1:12"),
    "as, joins": (AS_JOINS, "K:C", "TS1:12"),
}


@pytest.mark.parametrize("name", list(SWITCHED_TIES))
def test_a_return_switched_through_a_tie_keeps_its_row(tmp_path: Path, name: str) -> None:
    text, pin, other = SWITCHED_TIES[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    assert other in lands(built, pin)
    # ret= adds no wire to the Return pin, and N1 joins no other point. The wire of the row
    # is the only one on the Return pin, when it lands there.
    tag = pin.partition(":")[0]
    rest = [end for end in lands(built, f"{tag}:A2") if not end.startswith("K:")]
    assert rest == ([other] if pin == f"{tag}:A2" else [])
    if other != "N1":
        assert point_of(built, pin) not in ("N1", "N2")


# ret= stands on a tied pin when nothing else places it.
TIED_PIN = typed('K = Jmp("K").spare("4")', "with power(P, ret=N1): load(K)")
TIED_WRONG_PIN = TIED_PIN.replace('.spare("4")', '.spare("4").pin("3", N2)')


def test_a_pin_on_a_tied_pin_stays(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TIED_PIN, "panel.py")
    assert messages(built) == []
    assert "N1" in lands(built, "K:A2")

    _, built = build_text(tmp_path, TIED_WRONG_PIN, "panel.py")
    assert messages(built) == [
        (
            "pin-two-points",
            "The .pin() puts K:3 on N2, and ret= puts K:A2 on N1. K:3 and K:A2 are tied together.",
        )
    ]
    assert point_of(built, "K:3") == point_of(built, "K:A2") == "N2"


# Two Return pins that a jumper, a `Joins` or mounting ties together are one pin to ret=.
TWO_JUMPERED = typed(
    'K = Two("K")', "with power(P, ret=N1): load(K)\nwith power(P, ret=N2): load(K.b)"
)
TWO_JOINED = TWO_JUMPERED.replace('= Two("K")', '= TwoJoined("K")')
MOUNTED_LED = typed(
    'LED = Led("LED")\nC1 = Carrier("C1").mount(LED)',
    "with power(P, ret=N1): load(C1)\nwith power(P, ret=N2): load(LED)",
)
MOUNTED_LED_REVERSED = typed(
    'LED = Led("LED")\nC1 = Carrier("C1").mount(LED)',
    "with power(P, ret=N2): load(LED)\nwith power(P, ret=N1): load(C1)",
)


@pytest.mark.parametrize("text", [TWO_JUMPERED, TWO_JOINED], ids=["jumper", "joins"])
def test_tied_return_pins_under_two_rets_are_on_neither(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == [apart("K:A2", "N1", "N2")]
    # One ret= for both pins is one wire.
    _, built = build_text(tmp_path, text.replace("ret=N2", "ret=N1"), "panel.py")
    assert messages(built) == []
    assert [str(w.end) for w in built.wires if str(w.start) == "N1"] == ["K:A2"]


def test_the_order_of_the_rows_does_not_choose_the_pin_that_is_named(tmp_path: Path) -> None:
    results = []
    for text in (MOUNTED_LED, MOUNTED_LED_REVERSED):
        _, built = build_text(tmp_path, text, "panel.py")
        assert lands(built, "C1:A2") == lands(built, "LED:2") == []
        results.append(messages(built))
    assert results[0] == results[1]
    assert [code for code, _ in results[0]] == ["ret-two-points"]


# The device ties its coil's return to its own output.
ON_SOURCE = typed('K = Supplied("K")', "with power(P, ret=N1): load(K)")


def test_ret_joins_no_rail_to_a_source_that_the_device_ties(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, ON_SOURCE, "panel.py")
    assert messages(built) == [("ret-two-points", "ret= puts K:A2 on N1, and K:A2 is tied to K:V.")]
    assert built.findings[0].hint == 'set ret= to the source K["V"]'
    assert point_of(built, "K:A2") != "N1"
    # ret= on that output agrees with the device, and it adds no wire.
    _, built = build_text(tmp_path, ON_SOURCE.replace("ret=N1", "ret=K.out"), "panel.py")
    assert messages(built) == []
    assert lands(built, "K:A2") == ["K:V"]


# The device joins its coil's return to its own output, and nothing else reaches either.
JOINED_SOURCE = ON_SOURCE.replace('Supplied("K")', 'JoinedSource("K")')
JOINED_TO_OUT = JOINED_SOURCE.replace("ret=N1", "ret=K.out")


@pytest.mark.parametrize("out", ["K.out", 'K.out("v")'], ids=["bare", "numbered"])
def test_ret_on_the_source_that_a_join_ties(tmp_path: Path, out: str) -> None:
    _, built = build_text(tmp_path, JOINED_TO_OUT.replace("K.out", out), "panel.py")
    assert messages(built) == []
    assert lands(built, "K:A2") == ["K:V"]
    # It is the wire that a .pin() makes.
    pinned = typed(f'K = JoinedSource("K")\nK.pin(Return, {out})', "with power(P): load(K)")
    _, other = build_text(tmp_path, pinned, "panel.py")
    assert messages(other) == []
    assert lands(other, "K:A2") == ["K:V"]


def test_ret_elsewhere_than_the_source_that_a_join_ties(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, JOINED_SOURCE, "panel.py")
    # The finding covers K:A2 and K:V, which are on no point.
    assert messages(built) == [("ret-two-points", "ret= puts K:A2 on N1, and K:A2 is tied to K:V.")]
    assert lands(built, "K:A2") == lands(built, "K:V") == []


# ret= on a part of a jumpered run. Line 7 jumpers the coil commons to N2.
def run(rets: list[str]) -> str:
    """Return a drawing with a run of four coil commons on N2, and a block for each ret=."""
    devices = (
        CARD + 'K = RS4N_DE("K").pin("1..4", N2, jumpered=True)'
        '.spare("ch[1]", "ch[2]", "ch[3]", "ch[4]")'
    )
    rows = [f"with power(P{ret}): load(K.coil[{n}])" for n, ret in enumerate(rets, start=1)]
    return panel(devices, "\n".join(rows))


RUN_ALL = run([", ret=N2"] * 4)
RUN_PART = run([", ret=N2", ", ret=N2", "", ""])
RUN_WRONG = run([", ret=N2", ", ret=N1", ", ret=N2", ", ret=N2"])


@pytest.mark.parametrize("text", [RUN_ALL, RUN_PART], ids=["all", "part"])
def test_ret_adds_no_wire_to_a_jumpered_run(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    assert [end for n in (1, 2, 3, 4) for end in lands(built, f"K:{n}")] == ["N2"]
    assert all(x.fitted for x in built.links if set(x.pins) <= set("1234"))


def test_a_wrong_ret_leaves_a_jumpered_run_whole(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, RUN_WRONG, "panel.py")
    assert messages(built) == [
        ("linked-apart", "The jumpered .pin() puts K:2 on N2, and ret= puts it on N1.")
    ]
    assert [end for n in (1, 2, 3, 4) for end in lands(built, f"K:{n}")] == ["N2"]
    assert all(x.fitted for x in built.links if set(x.pins) <= set("1234"))


def test_ret_by_another_name_adds_no_wire_to_tumblers_run(tmp_path: Path) -> None:
    # Coil commons 1 to 4 of R5-8 are jumpered to 0vdc, and the PLC's block names it as well.
    text = tumbler()
    assert text.count("with power(TB2.P):") > 1
    lines = text.splitlines(keepends=True)
    row = next(i for i, line in enumerate(lines) if "load(R5)" in line)
    block = max(i for i in range(row) if lines[i].lstrip().startswith("with power(TB2.P):"))
    lines[block] = lines[block].replace("power(TB2.P)", "power(TB2.P, ret=TB2.N)")
    _, built = build_text(tmp_path, "".join(lines))
    _, same = build_text(tmp_path, text)
    wires = [[(w.number, w.start, w.end) for w in b.wires] for b in (built, same)]
    # A bar of a bank has no number, so the sort goes by text.
    assert sorted(wires[0], key=str) == sorted(wires[1], key=str)


# A row's line runs through the junction that the block's return is tied to.
CROSSED = typed(
    'S1 = Series("S1")\nR1 = ControlRelay("R1").pin(Return, N2).spare("contact")',
    "with power(P):\n    with wire(S1): load(R1)\nwith power(P, ret=N1): load(S1.coil)",
)


def test_ret_leaves_a_junction_that_a_row_runs_through(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CROSSED, "panel.py")
    # S1:C2 is on the junction of the two poles, so ret= may not put N1 there.
    assert point_of(built, "S1:C2") not in ("N1", None)
    assert "N1" not in lands(built, "S1:C2")
    assert "bypassed" not in [f.code for f in built.findings]


# An accessory is mounted on each of two joined Return pins.
def two_accessories(sheet: str, devices: str = "") -> str:
    return typed(
        'LEDA = Led("LEDA").spare("1")\nLEDB = LedB("LEDB").spare("1")\n'
        f'K = TwoHosts("K").mount(LEDA, LEDB){devices}',
        sheet,
    )


ACCESSORIES = two_accessories("with power(P, ret=N1): load(K); load(K.b)")
ACCESSORIES_ONE = two_accessories("with power(P, ret=N1): load(K)\nwith power(P): load(K.b)")
ACCESSORIES_PIN = two_accessories(
    "with power(P): load(K)\nwith power(P, ret=N1): load(K.b)", '.pin("A2", N1)'
)
ACCESSORIES_APART = two_accessories(
    "with power(P, ret=N1): load(K)\nwith power(P, ret=N2): load(K.b)"
)


@pytest.mark.parametrize(
    "text", [ACCESSORIES, ACCESSORIES_ONE, ACCESSORIES_PIN], ids=["both", "one", "and a .pin()"]
)
def test_ret_on_joined_returns_that_each_hold_an_accessory(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    # One wire places the joined pins and both accessories.
    pins = ("K:A2", "K:B2", "LEDA:2", "LEDB:2")
    assert [end for pin in pins for end in lands(built, pin)] == ["N1"]
    assert {point_of(built, pin) for pin in pins} == {"N1"}


def test_two_rets_on_joined_returns_that_each_hold_an_accessory(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, ACCESSORIES_APART, "panel.py")
    assert messages(built) == [apart("K:A2", "N1", "N2")]
    assert [w for w in built.wires if str(w.start) in ("N1", "N2")] == []


# ret= on V lands elsewhere, which is the first wire to reach V and the pin that is joined to it.
REACHED = typed(
    f'K = JoinedSource("K")\n{R1}', "with power(P): load(K)\nwith power(P, ret=K.out): load(R1)"
)
# The device joins its two outputs, so they are one point. Each ret= gives that point a name.
TWO_OUTS = typed(
    f'K = TwoOuts("K")\n{R1}\n{R2}',
    'with power(P, ret=K.v("v")): load(R1)\nwith power(P, ret=K.w("w")): load(R2)',
)


def test_a_ret_wire_reaches_a_group_of_joined_pins(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, REACHED, "panel.py")
    assert messages(built) == []
    assert lands(built, "R1:A2") == ["K:V"]
    assert point_of(built, "K:A2") == point_of(built, "K:V")


def test_two_outputs_that_a_device_joins_are_one_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_OUTS, "panel.py")
    # Two .pin()s get the same finding.
    pinned = TWO_OUTS.replace(', ret=K.v("v")', "").replace(', ret=K.w("w")', "")
    pinned += 'R1.pin(Return, K.v("v"))\nR2.pin(Return, K.w("w"))\n'
    _, other = build_text(tmp_path, pinned, "panel.py")
    assert messages(built) == messages(other)
    assert [f.code for f in built.findings] == ["two-numbers"]
    assert point_of(built, "K:V") == point_of(built, "K:W")


def test_ret_on_each_of_two_joined_outputs_lands_once(tmp_path: Path) -> None:
    # The two ret= name one point, so they agree.
    text = typed(
        f'K = TwoOuts("K")\n{R1}',
        "with power(P, ret=K.v): load(R1)\nwith power(P, ret=K.w): load(R1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    assert lands(built, "R1:A2") == ["K:V"]
    assert point_of(built, "K:W") == point_of(built, "R1:A2")


# The Return pin of the coil is also a Source pin.
BOTH = typed('K = Both("K")', "with power(P, ret=N1): load(K)")
BOTH_SWITCHED = typed(
    f'{TS1}\nK = Both("K")', AS_RET + "with power(P, ret=N1): load(K)", "K.pin(Return, RET)\n"
)
BOTH_PINNED = BOTH + "K.pin(Return, N2)\n"
BOTH_STARTS = typed(
    f'{TS1}\nK = Both("K")\n{R1}.pin(Return, N2)',
    "with power(P, ret=N1): load(K)\nwith power(K.neg):\n    with wire(TS1.nc): load(R1)",
)
BOTH_ITSELF = typed(f'K = Both("K")\n{R1}', "with power(P, ret=K.neg): load(K); load(R1)")


def test_a_switched_return_on_a_source_pin_keeps_its_row(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH_SWITCHED, "panel.py")
    # K:0V is a source too. A wire from it to N1 would be `two-sources`.
    assert messages(built) == [
        ("supplies-meet", "These lines come from K:0V and N1, and TS1:12 can connect them.")
    ]
    assert lands(built, "K:0V") == ["TS1:12"]


@pytest.mark.parametrize("text", [BOTH, BOTH_STARTS], ids=["alone", "starts a row"])
def test_ret_elsewhere_than_a_return_that_is_a_source(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == [
        ("ret-two-points", "ret= puts K:0V on N1, and K:0V is a source itself.")
    ]
    assert without_apart(built.findings)[0].hint == (
        "move the row to a power() without ret=, and connect K:0V in another row"
    )
    assert point_of(built, "K:0V") != "N1"


def test_a_pin_on_a_return_that_is_a_source_stays(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH_PINNED, "panel.py")
    assert disagrees("K:0V", "N2", "N1") in messages(built)
    # The short of K:0V and N2 is the .pin()'s own, with or without ret=.
    _, other = build_text(tmp_path, BOTH_PINNED.replace(", ret=N1", ""), "panel.py")
    assert sorted(messages(built)) == sorted([disagrees("K:0V", "N2", "N1"), *messages(other)])


@pytest.mark.parametrize("out", ["K.neg", 'K.neg("v")'], ids=["bare", "numbered"])
def test_ret_on_the_return_pin_itself_builds_as_a_pin_does(tmp_path: Path, out: str) -> None:
    alone = BOTH.replace("ret=N1", f"ret={out}")
    shared = BOTH_ITSELF.replace("ret=K.neg", f"ret={out}")
    for text, pins in ((alone, "K"), (shared, "KR")):
        after = f"K.pin(Return, {out})\n" + (f"R1.pin(Return, {out})\n" if "R" in pins else "")
        _, built = build_text(tmp_path, text, "panel.py")
        _, other = build_text(tmp_path, text.replace(f", ret={out}", "") + after, "panel.py")
        assert sorted(messages(built)) == sorted(messages(other))
        assert [(w.number, w.start, w.end) for w in built.wires] == [
            (w.number, w.start, w.end) for w in other.wires
        ]


# Two groups of joined pins share a pin.
CHAIN = typed('K = Chained("K")', "with power(P, ret=N1): load(K)\nwith power(P): load(K.b)")
CHAIN_BOTH = typed('K = Chained("K")', "with power(P, ret=N1): load(K); load(K.b)")


@pytest.mark.parametrize("text", [CHAIN, CHAIN_BOTH], ids=["one", "both"])
def test_ret_on_groups_of_joined_pins_that_share_a_pin(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    assert point_of(built, "K:A2") == point_of(built, "K:B2") == "N1"
    assert [str(w.end) for w in built.wires if str(w.start) == "N1"] == ["K:A2"]


# A nested power() of two lines does not inherit ret=. A nested one-line power() does.
NESTED_LINES = typed(
    f'K2 = Coil2("K2")\n{R1}',
    "with power(P, ret=N1):\n    with power(P, N1): load(K2.coil)\n    with power(P): load(R1)",
)


def test_a_nested_power_of_several_lines_does_not_inherit_ret(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NESTED_LINES, "panel.py")
    assert messages(built) == [("unconnected-pin", "K2:C (Return) is unconnected")]
    assert lands(built, "K2:C") == []
    assert lands(built, "R1:A2") == ["N1"]


# The list has one wire when ret= and a .pin() put a pin on one point.
PIN_BY_SOURCE = panel(
    'PE = Rail.earth("PE")\n'
    'PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).spare("input", "pos").pin(Earth, PE)\n'
    f'DC_0V = PWS1.neg("0vdc")\n{R1}.pin(Return, PWS1.neg)',
    "with power(P, ret=DC_0V): load(R1)",
)
# Two blocks name one output, and only one of them numbers it. One wire lands.
NAMED_AND_BARE = PIN_BY_SOURCE.replace(".pin(Return, PWS1.neg)", "").replace(
    "    with power(P, ret=DC_0V): load(R1)\n",
    "    with power(P, ret=DC_0V): load(R1)\n    with power(P, ret=PWS1.neg): load(R1)\n",
)
# R1's ret= names the output, and a .pin() keeps R1 elsewhere. R2 returns to the bare output.
NAME_THAT_DOES_NOT_LAND = panel(
    'PE = Rail.earth("PE")\n'
    'PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).spare("input", "pos").pin(Earth, PE)\n'
    f'DC_0V = PWS1.neg("0vdc")\n{R1}.pin(Return, N1)\n{R2}',
    "with power(P, ret=DC_0V): load(R1)\nwith power(P, ret=PWS1.neg): load(R2)",
)
# R1's return is switched, so nothing connects the output that ret= names.
NAME_WITH_NO_WIRE = panel(
    'PE = Rail.earth("PE")\n'
    'PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).spare("input", "pos").pin(Earth, PE)\n'
    f'DC_0V = PWS1.neg("0vdc")\n{TS1}\n{R1}',
    "with power(N1):\n    with wire(TS1.nc) as RET: ...\nwith power(P, ret=DC_0V): load(R1)",
    "R1.pin(Return, RET)\n",
)
PIN_ON_MOUNT = typed(
    'LED = Led("LED").spare("1").pin("2", N1)\nC1 = Carrier("C1").mount(LED)',
    "with power(P, ret=N1): load(C1)",
)


@pytest.mark.parametrize(
    ("text", "pin"),
    [(NAMED_AND_BARE, "R1:A2"), (NAME_THAT_DOES_NOT_LAND, "R2:A2")],
    ids=["two blocks", "a .pin() stays"],
)
@pytest.mark.parametrize("swap", [False, True], ids=["forward", "reversed"])
def test_a_supply_name_in_ret_numbers_the_wire(
    tmp_path: Path, text: str, pin: str, swap: bool
) -> None:
    first, second = [x for x in text.splitlines(keepends=True) if "with power(" in x]
    if swap:
        text = text.replace(first + second, second + first)
    assert (first + second in text) is not swap
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(end, number) for end, number, *_ in ends(built, pin)] == [("PWS1:-", "0vdc")]
    # A name that lands nowhere adds no wire.
    assert len([w for w in built.wires if "PWS1:-" in (str(w.start), str(w.end))]) == 1


def test_a_supply_name_in_ret_connects_nothing(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NAME_WITH_NO_WIRE, "panel.py")
    assert messages(built) == [("unconnected-pin", "PWS1:- is unconnected")]
    assert ends(built, "PWS1:-") == []


def test_ret_and_a_pin_on_one_point_make_one_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PIN_BY_SOURCE, "panel.py")
    assert messages(built) == []
    assert [(end, number) for end, number, *_ in ends(built, "R1:A2")] == [("PWS1:-", "0vdc")]

    # LED:2 is a plug in C1:A2, and a mounted plug pin carries no wire. The .pin() wire lands
    # on C1:A2, and ret= adds no second wire there.
    _, built = build_text(tmp_path, PIN_ON_MOUNT, "panel.py")
    assert messages(built) == []
    assert lands(built, "C1:A2") == ["N1"]
    assert lands(built, "LED:2") == []


# Two 3-wire proxes in rows' headers. No part holds a prox's BU. Line 11 writes ret=.
PROX = panel(
    'PX1 = Sensor("PX1")\nPX2 = Sensor("PX2")\n'
    'R1 = ControlRelay("R1").spare("contact")\nR2 = ControlRelay("R2").spare("contact")',
    "with power(P, ret=N1):\n    with wire(PX1): load(R1)\nwith power(P):\n    with wire(PX2): load(R2)",
)


def test_ret_lands_the_return_of_a_part_that_a_row_passes(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PROX, "panel.py")
    # PX2 and R2 are under no ret=, and nothing connects their returns.
    assert messages(built) == [
        ("unconnected-pin", "PX2:BU (Return) is unconnected"),
        ("unconnected-pin", "R2:A2 (Return) is unconnected"),
    ]
    assert ends(built, "PX1:BU") == [("N1", "N1", 2, 11)]
    assert ends(built, "PX2:BU") == []
    # ret= connects no supply pin. The row brings P to BN.
    assert [end for end, *_ in ends(built, "PX1:BN")] == ["P"]


def test_a_row_through_a_contact_lands_no_return(tmp_path: Path) -> None:
    # The coil of R1 holds its A2, so a row through R1's contact lands nothing on it.
    text = panel(
        f'{LS1}\nR1 = ControlRelay("R1")\n{R2}',
        "with power(P, ret=N1):\n    with wire(R1.contact): load(R2)\n"
        "with power(P, ret=N2):\n    with wire(LS1.no): load(R1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == []
    assert lands(built, "R1:A2") == ["N2"]


def twin(one: str, two: str) -> str:
    """Return a drawing file where rows under `ret=` *one* and `ret=` *two* pass a sensor's two outputs.

    The outputs share the return BU, which no part holds.
    """
    return f"""\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Through
class Twin(Device):
    a = Through(Supply("BN"), "BK", symbol="prox")
    b = Through("WH1", "WH", symbol="prox")
    ret = Return("BU")
MAIN = Location("Main")
P, N1, N2 = Rail.supply("P", "N1", "N2", volts="24vac")
with MAIN:
    S1 = Twin("S1")
    {R1}
    {R2}
with Sheet("S"):
    with power(P, ret={one}):
        with wire(S1.a): load(R1)
    with power(P, ret={two}):
        with wire(S1.b): load(R2)
"""


TWIN_APART = twin("N1", "N2")
TWIN_SAME = twin("N1", "N1")


def test_a_shared_return_under_two_ret_points_is_on_neither(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWIN_APART, "panel.py")
    found = [m for m in messages(built) if m[0] == "ret-two-points"]
    assert found == [apart("S1:BU", "N1", "N2")]
    assert ends(built, "S1:BU") == []


def test_a_shared_return_under_one_ret_point_takes_one_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWIN_SAME, "panel.py")
    assert [m for m in messages(built) if m[0] != "unconnected-pin"] == []
    assert [end for end, *_ in ends(built, "S1:BU")] == ["N1"]


# An odd return: K1's NC contact switches LT1's X2 to N. Line 17
# writes the .pin().
ODD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load
class Lamp(Device):
    lamp = Load("X1", Return("X2"))
class Relay(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(nc=("21", "22"), default=True)
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MAIN:
    LS1 = LimitSwitch("LS1")
    K1 = Relay("K1")
    LT1 = Lamp("LT1")
with MAIN:
    LT1.pin("X2", And(K1.nc, N))
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no): load(K1)
    with power(P):
        load(LT1)
"""


def test_an_odd_return_runs_through_its_contacts(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, ODD, "panel.py")
    assert messages(built) == []
    assert [end for end, *_ in ends(built, "LT1:X2")] == ["K1:21"]
    assert [(end, line) for end, _, _, line in ends(built, "K1:22")] == [("N", 17)]
    assert point_of(built, "K1:22") == "N"
    # The built project keeps the contacts and the point, in order.
    (pinned,) = next(d for d in built.devices if d.tag == "LT1").pinned
    assert isinstance(pinned.target, BuiltBranches) and pinned.target.kind == "and"
    contact, point = pinned.target.items
    assert isinstance(contact, BuiltPartRef) and contact.part == "contact" and contact.nc
    assert isinstance(point, BuiltRailRef) and point.name == "N"


def test_an_and_with_no_point_is_no_return(tmp_path: Path) -> None:
    project = record_text(tmp_path, ODD.replace("And(K1.nc, N)", "And(K1.nc)"))
    finding = found(project.findings, "pin-target", tmp_path / "panel.py", 17)
    assert finding.message == "an And with no point after its contacts"
    assert finding.hint == (
        "end the And at the point that its contacts switch the pin to, "
        'such as .pin("X2", And(K1.nc, DC_0V))'
    )


def test_a_point_after_the_contacts_of_a_header_is_a_finding(tmp_path: Path) -> None:
    text = ODD.replace("with wire(LS1.no)", "with wire(And(LS1.no, N))")
    project = record_text(tmp_path, text)
    finding = found(project.findings, "point-in-header", tmp_path / "panel.py", 20)
    assert finding.message == "a rail after the contacts"
    assert caret_text(finding) == "N"


def test_a_point_between_the_contacts_of_a_header_keeps_the_header_hint(tmp_path: Path) -> None:
    # The And reports its points when a wire() header reads it, with the header's fix.
    text = ODD.replace("with wire(LS1.no)", "with wire(And(LS1.no, N, K1.nc))")
    project = record_text(tmp_path, text)
    finding = found(project.findings, "point-in-header", tmp_path / "panel.py", 20)
    assert finding.message == "a rail, not a device"
    assert [f.code for f in project.findings] == ["point-in-header"]


# Four relays with NC contacts beside LT1, and a .pin() of LT1 on line 19.
def odd(pin: str) -> str:
    """Return a drawing file whose .pin() of LT1 on line 19 is *pin*."""
    return f"""\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load
class Lamp(Device):
    lamp = Load("X1", Return("X2"))
class Relay(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(nc=("21", "22"), default=True)
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MAIN:
    K1 = Relay("K1")
    K2 = Relay("K2")
    K3 = Relay("K3")
    K4 = Relay("K4")
    LT1 = Lamp("LT1")
with MAIN:
    {pin}
with Sheet("S"):
    with power(P, ret=N):
        load(K1)
        load(K2)
        load(K3)
        load(K4)
    with power(P):
        load(LT1)
"""


OR = (
    "an Or in the contacts of a switched return",
    'list the contacts in series, such as .pin("X2", And(K1.nc, K2.nc, DC_0V)). '
    "Draw contacts in parallel in a row of their own",
)
BETWEEN = (
    "a rail between the contacts of a switched return",
    'keep one point, after the last contact, such as .pin("X2", And(K1.nc, DC_0V))',
)
WRONG_ODD = {
    "an Or": ('LT1.pin("X2", And(Or(K1.nc, K2.nc), N))', OR),
    "an Or in a nested And": ('LT1.pin("X2", And(K1.nc, And(K2.nc, Or(K3.nc, K4.nc)), N))', OR),
    "a point between the contacts": ('LT1.pin("X2", And(K1.nc, N, K2.nc, N))', BETWEEN),
    "a point after a nested And": ('LT1.pin("X2", And(K1.nc, And(K2.nc, N)))', BETWEEN),
    "a point in a nested And": ('LT1.pin("X2", And(K1.nc, And(K2.nc, N, K3.nc), N))', BETWEEN),
}


@pytest.mark.parametrize("name", WRONG_ODD)
def test_a_switched_return_that_is_not_contacts_in_series_is_one_finding(
    tmp_path: Path, name: str
) -> None:
    text, (message, hint) = WRONG_ODD[name]
    built = ferrule.build(record_text(tmp_path, odd(text)))
    finding = found(built.findings, "pin-target", tmp_path / "panel.py", 19)
    assert (finding.message, finding.hint) == (message, hint)
    assert [f.code for f in built.findings if f.code == "pin-target"] == ["pin-target"]
    assert "point-in-header" not in [f.code for f in built.findings]
    # Nothing is connected after the finding.
    assert ends(built, "LT1:X2") == []
    assert all(ends(built, f"K{n}:21") == [] for n in (1, 2, 3, 4))


def test_a_switched_return_with_a_jumper_is_a_finding(tmp_path: Path) -> None:
    text = odd('LT1.pin("X2", And(K1.nc, N), jumpered=True)')
    built = ferrule.build(record_text(tmp_path, text))
    finding = found(built.findings, "pin-target", tmp_path / "panel.py", 19)
    assert finding.message == "jumpered=True on a switched return"
    assert finding.hint == "remove jumpered=True. Contacts in .pin() switch one pin, with no jumper"
    assert ends(built, "LT1:X2") == []


def test_a_switched_pin_that_is_not_a_return_is_a_finding(tmp_path: Path) -> None:
    text = odd('LT1.pin("X1", And(K1.nc, N))')
    built = ferrule.build(record_text(tmp_path, text))
    finding = found(built.findings, "pin-target", tmp_path / "panel.py", 19)
    assert finding.message == ("LT1:X1 is not a Return pin, and contacts in .pin() switch a return")
    assert finding.hint == (
        "write the contacts in a row to switch any other pin, such as with wire(K1.nc): load(LT1)"
    )
    assert ends(built, "K1:21") == []


# test_resolve.py builds these texts in other orders.
ORDER_CASES = {
    "ret= prox in a header": PROX,
    "odd return": ODD,
    "ret= shared return apart": TWIN_APART,
    "ret= shared return on one point": TWIN_SAME,
    "ret= two parts": TWO_PARTS,
    "ret= two parts on rails": TWO_PARTS_ON_RAILS,
    "ret= and .pin() pairs": RETS_AND_PINS,
    "ret= and .pin() pairs on rails": RETS_AND_PINS_ON_RAILS,
    "ret= three blocks": THREE_BLOCKS,
    "ret= three points": THREE_POINTS,
    "ret= twice and a .pin()": PIN_AND_TWO_RETS,
    "ret= twice and a .pin() elsewhere": PIN_ON_P_AND_TWO_RETS,
    "ret= and two .pin()s": TWO_PINS_AND_RET,
    **{f"ret= {name}": text for name, (text, _, _) in SWITCHED_TIES.items()},
    "ret= tied pin": TIED_PIN,
    "ret= tied pin and a .pin()": TIED_WRONG_PIN,
    "ret= jumpered returns": TWO_JUMPERED,
    "ret= joined returns": TWO_JOINED,
    "ret= mounted LED": MOUNTED_LED,
    "ret= mounted LED, reversed": MOUNTED_LED_REVERSED,
    "ret= on a source": ON_SOURCE,
    "ret= on a join to a source": JOINED_SOURCE,
    "ret= on the source that is joined": JOINED_TO_OUT,
    "ret= on a jumpered run": RUN_ALL,
    "ret= on part of a jumpered run": RUN_PART,
    "ret= wrong on a jumpered run": RUN_WRONG,
    "ret= on a crossed jumper": CROSSED,
    "ret= two accessories": ACCESSORIES,
    "ret= two accessories, one ret=": ACCESSORIES_ONE,
    "ret= two accessories and a .pin()": ACCESSORIES_PIN,
    "ret= two accessories apart": ACCESSORIES_APART,
    "ret= reaches a join": REACHED,
    "ret= on two joined outputs": TWO_OUTS,
    "ret= chained joins": CHAIN,
    "ret= chained joins, both": CHAIN_BOTH,
    "ret= nested lines": NESTED_LINES,
    "ret= and a .pin() by source": PIN_BY_SOURCE,
    "ret= with and without a name": NAMED_AND_BARE,
    "ret= name that does not land": NAME_THAT_DOES_NOT_LAND,
    "ret= name with no wire": NAME_WITH_NO_WIRE,
    "ret= on a return and source": BOTH,
    "ret= on a switched return and source": BOTH_SWITCHED,
    "ret= on a return and source, and a .pin()": BOTH_PINNED,
    "ret= on a return and source that starts a row": BOTH_STARTS,
    "ret= on the return and source itself": BOTH_ITSELF,
    "ret= and a .pin() on a mount": PIN_ON_MOUNT,
}
