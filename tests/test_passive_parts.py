"""The generic types with the symbols of issue #536: how a row wires each, and what the checks say.

A reactor passes current as a wire does, so it hides no short. A heating
element is a load. A potentiometer is a load with an output. What the checks
say about a resistor and a capacitor is in test_resistance.py.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from test_build import build_text
from test_strips import build_any

import ferrule
from ferrule import BuiltProject
from ferrule.grid.page import package
from ferrule.quantities import Ambiguous, Unusable
from ferrule.style import PRESETS

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load, Return, Source, Transform


class Vfd(Drive):
    west = "R/L1 S/L2 T/L3 PE +10V AI1 ACM"
    v10 = Source("+10V")
    acm = Source("ACM", minus=True)
    ai1 = Input("AI1", signal="0..10vdc")


class Oven(Device):
    resistive = True
    takes = {"watts": ("draw", "heater")}
    heater = Load("1", Return("2"))


class Coil(Device):
    takes = {"watts": ("draw", "coil")}
    coil = Load("1", Return("2"))


class TwoWipers(Potentiometer):
    tap = Source("4")


class DualGang(Device):
    first = Transform("3", Return("1"), symbol="potentiometer", circuit="control")
    second = Transform("6", Return("4"), symbol="potentiometer", circuit="control")
    wiper = Source("2")
    other = Source("5")


L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    P, N = Rail.supply("P", neutral="N", volts="120vac")
    DC, M = Rail.supply("DC", "M", volts="24vdc")
"""
MOTOR = 'M1 = Motor("M1", volts="{volts}", fla=7.6).pin(Earth, PE)'
VFD = 'VFD1 = Vfd("VFD1").spare("input", "output").pin(Earth, PE)'
LAMP = 'PL1 = PilotLight("PL1")\n'
LAMP_ROW = "with power(P, ret=N): load(PL1)\n"


def build(tmp_path: Path, declared: str, rows: str) -> BuiltProject:
    """Build a drawing with the lines of *declared* in its panel and those of *rows* on its sheet."""
    lines = [f"    {line}" for line in declared.splitlines()]
    lines += ['with Sheet("S"):', *(f"    {line}" for line in rows.splitlines())]
    return build_text(tmp_path, HEAD + "\n".join(lines) + "\n", "panel.py")[1]


def said(built: BuiltProject) -> list[tuple[str, str]]:
    return [(f.level, f.code) for f in built.findings if f.code != "outside-unknown"]


TYPES = {
    "speed_switch": ('X = SpeedSwitch("X1")', "wire(X)", False),
    "anti-plugging": ('X = AntiPluggingSwitch("X1")', "wire(X.nc)", True),
    "foot_switch": ('X = FootSwitch("X1")', "wire(X)", False),
    "foot_switch nc": (
        'X = FootSwitch("X1", contacts="NO NC").spare("13", "14")',
        "wire(X.nc)",
        True,
    ),
    "maintained": ('X = MaintainedPushbutton("X1", contacts="NO")', "wire(X)", False),
    "held": ('X = HeldLimitSwitch("X1")', "wire(X.no)", False),
    "resistor": ('X = Resistor("X1")', "wire(X)", False),
    "capacitor": ('X = Capacitor("X1")', "wire(X)", False),
    "reactor": ('X = Reactor("X1", poles=1)', "wire(X)", False),
}
SYMBOLS = {
    "anti-plugging": "speed_switch",
    "foot_switch nc": "foot_switch",
    "maintained": "maintained_pushbutton",
    "held": "limit_switch_held",
}


@pytest.mark.parametrize("look", ["us", "iec"])
@pytest.mark.parametrize("name", TYPES)
def test_each_type_stands_in_a_row_with_its_own_symbol(
    tmp_path: Path, name: str, look: str
) -> None:
    declared, wired, nc = TYPES[name]
    built = build(tmp_path, LAMP + declared, f"with power(P, ret=N), {wired}: load(PL1)")
    assert said(built) == []
    drawn = package(built, PRESETS[look])
    assert drawn.findings == ()
    (glyph,) = [g for p in drawn.pages for g in p.placed.grid.glyphs if g.device == "X1"]
    assert (glyph.symbol, glyph.nc) == (SYMBOLS.get(name, name), nc)


@pytest.mark.parametrize("way", ["row", "pin"])
def test_a_reactor_hides_no_short(tmp_path: Path, way: str) -> None:
    declared = f'{LAMP}X = Reactor("X1", poles=1)'
    if way == "pin":
        built = build(tmp_path, f'{declared}.pin({{"A1": P, "A2": N}})', LAMP_ROW)
        assert said(built) == [("warning", "short-when-closed")]
        # A reactor never closes, so the message does not say "when it is closed".
        (text,) = [f.message for f in built.findings if f.code == "short-when-closed"]
        assert text == "P reaches N through X1, with no load between."
        return
    # The reactor stands behind a contact, and the contact closes the way to the neutral.
    declared = f'{declared}.pin("A2", N)\nLS1 = LimitSwitch("LS1")'
    built = build(tmp_path, declared, f"{LAMP_ROW}with power(P), wire(LS1.no): feed(X)")
    assert said(built) == [("warning", "short-when-closed")]


def test_the_supply_behind_a_reactor_is_the_one_in_front_of_it(tmp_path: Path) -> None:
    row = "with power(L1, L2, L3), wire(LR1): load(M1)"
    reactor = 'LR1 = Reactor("LR1", poles=3, amps={amps})\n'
    built = build(tmp_path, reactor.format(amps=8) + MOTOR.format(volts="480vac"), row)
    assert said(built) == []
    built = build(tmp_path, reactor.format(amps=8) + MOTOR.format(volts="208vac"), row)
    assert said(built) == [("error", "volts-mismatch")]
    built = build(tmp_path, reactor.format(amps=2) + MOTOR.format(volts="480vac"), row)
    assert said(built) == [("error", "pole-current")]


@pytest.mark.parametrize(
    ("poles", "pins"),
    [(1, "A1 A2"), (2, "A1 A2 C1 C2"), (3, "A1 A2 B1 B2 C1 C2")],
)
def test_a_reactor_has_the_coils_that_its_poles_say(tmp_path: Path, poles: int, pins: str) -> None:
    text = f'{HEAD}    X = Reactor("X1", poles={poles}).spare()\n'
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    assert " ".join(ferrule.record(path).device("X1").pins) == pins


ELEMENT = 'FU1 = Fuse("FU1", amps={amps})\nHTR1 = HeatingElement("HTR1", volts="{volts}", va=4800)'


@pytest.mark.parametrize(
    ("amps", "volts", "found"),
    [
        (15, "480vac", []),
        (5, "480vac", [("error", "protection-current")]),
        (25, "240vac", [("error", "volts-mismatch")]),
    ],
)
def test_a_heating_element_between_two_lines_is_a_load(
    tmp_path: Path, amps: int, volts: str, found: list[tuple[str, str]]
) -> None:
    row = "with power(L1, ret=L2), wire(FU1): load(HTR1)"
    assert said(build(tmp_path, ELEMENT.format(amps=amps, volts=volts), row)) == found


def amps(built: BuiltProject, device: str) -> list[float]:
    """Return the current through each pole of the fuse or breaker *device*."""
    (guard,) = [x for x in built.protections if x.device == device]
    return [pole.amps for pole in guard.poles]


@pytest.mark.parametrize(
    ("row", "watts", "current"),
    [
        ("with power(L1, ret=L2)", 5000, 5000 / 480),
        ("with power(P, ret=N)", 1200, 10),
        ("with power(DC, ret=M)", 48, 2),
    ],
    ids=["480 V between two lines", "120 V to neutral", "24 V DC"],
)
def test_the_watts_of_a_heating_element_give_its_current(
    tmp_path: Path, row: str, watts: int, current: float
) -> None:
    declared = f'FU1 = Fuse("FU1", amps=15)\nHTR1 = HeatingElement("HTR1", watts={watts})'
    built = build(tmp_path, declared, f"{row}, wire(FU1): load(HTR1)")
    assert said(built) == []
    assert amps(built, "FU1") == pytest.approx([current])


@pytest.mark.parametrize(("rating", "codes"), [(15, []), (10, ["protection-current"])])
def test_the_watts_and_the_volt_amps_of_a_heating_element_give_the_same_findings(
    tmp_path: Path, rating: int, codes: list[str]
) -> None:
    found = {}
    for keyword in ("watts", "va"):
        declared = f"""FU1 = Fuse("FU1", amps={rating})
HTR1 = HeatingElement("HTR1", volts="480vac", {keyword}=5000)"""
        built = build(tmp_path, declared, "with power(L1, ret=L2), wire(FU1): load(HTR1)")
        texts = [(f.code, f.message, f.hint) for f in built.findings]
        found[keyword] = [text for text in texts if text[0] != "outside-unknown"]
    assert [code for code, *_ in found["va"]] == codes
    assert found["watts"] == found["va"]


@pytest.mark.parametrize("volts", ["480vac", None])
def test_three_heating_elements_in_delta_draw_root_3_times_the_current_of_one(
    tmp_path: Path, volts: str | None
) -> None:
    more = "" if volts is None else f', volts="{volts}"'
    declared = 'CB1 = Breaker("CB1", poles=3, amps=25)\n' + "".join(
        f'H{i} = HeatingElement("H{i}", watts=5000{more})\n' for i in (1, 2, 3)
    )
    rows = """\
with power(L1, L2, L3), wire(CB1) as (A, B, C): ...
with power(A, ret=B): load(H1)
with power(B, ret=C): load(H2)
with power(C, ret=A): load(H3)
"""
    built = build(tmp_path, declared, rows)
    assert said(built) == []
    assert amps(built, "CB1") == pytest.approx([math.sqrt(3) * 5000 / 480] * 3)


def test_a_heating_element_that_states_watts_and_amps_states_two_draws(tmp_path: Path) -> None:
    declared = 'HTR1 = HeatingElement("HTR1", watts=5000, amps=10.4)'
    lines = ["    " + declared, 'with Sheet("S"):', "    with power(L1, ret=L2): load(HTR1)"]
    _, built = build_any(tmp_path, HEAD + "\n".join(lines) + "\n")
    assert said(built) == [("error", "rating-value")]
    (load,) = [x for x in built.loads if x.device == "HTR1"]
    assert isinstance(load.draw, Ambiguous)


def test_the_supply_of_a_heating_element_adds_its_watts_as_volt_amps(tmp_path: Path) -> None:
    declared = """\
T1 = Transformer("T1", primary="480vac", secondary="24vac", va=100)
HTR1 = HeatingElement("HTR1", watts=60)"""
    rows = "with power(L1, L2): load(T1)\nwith power(T1.x1, ret=T1.x2): load(HTR1)"
    built = build(tmp_path, declared, rows)
    (total,) = [x for x in built.supplies if x.device == "T1"]
    assert (total.unit, total.total, total.uncounted) == ("VA", 60, ())


def test_a_type_says_that_its_load_is_resistive(tmp_path: Path) -> None:
    declared = 'A1 = Oven("A1", watts=1200)\nA2 = Coil("A2", watts=1200)'
    built = build(tmp_path, declared, "with power(P, ret=N):\n    load(A1)\n    load(A2)")
    found = {x.device: x.amps for x in built.loads}
    assert found["A1"] == pytest.approx(10)
    assert found["A2"] == Unusable("watts on AC give no current, so state VA or amps")


SPEED = """\
with power(VFD1.v10, ret=VFD1.acm): load(POT1)
with power(POT1.wiper): sense(VFD1.ai1)
"""


@pytest.mark.parametrize("look", ["us", "iec"])
def test_a_potentiometer_feeds_an_analog_input_from_its_wiper(tmp_path: Path, look: str) -> None:
    built = build(tmp_path, f'{VFD}\nPOT1 = Potentiometer("POT1", signal="0..10vdc")', SPEED)
    assert said(built) == []
    ends = {frozenset((str(w.start), str(w.end))) for w in built.wires}
    for pair in (("VFD1:+10V", "POT1:3"), ("POT1:2", "VFD1:AI1"), ("POT1:1", "VFD1:ACM")):
        assert frozenset(pair) in ends
    drawn = package(built, PRESETS[look])
    assert drawn.findings == ()
    page = drawn.pages[0]
    # The row to the potentiometer draws it whole, with its wiper. The other row starts at a box.
    assert "potentiometer" in {g.symbol for g in page.placed.grid.glyphs if g.device == "POT1"}


@pytest.mark.parametrize("look", ["us", "iec"])
@pytest.mark.parametrize(
    ("declared", "rows", "boxes"),
    [
        (
            f'{VFD}\nX1 = TwoWipers("X1")',
            """\
with power(VFD1.v10, ret=VFD1.acm): load(X1)
with power(X1.wiper): sense(VFD1.ai1)
""",
            [((("3", "1"), (None, "2"), (None, "4")))],
        ),
        (
            f'{VFD}\nX1 = DualGang("X1")',
            """\
with power(VFD1.v10, ret=VFD1.acm):
    load(X1.first)
    load(X1.second)
with power(X1.wiper): sense(VFD1.ai1)
""",
            [(("3", "1"), (None, "2"), (None, "5")), (("6", "4"),)],
        ),
    ],
    ids=["two wipers", "dual gang"],
)
def test_a_potentiometer_with_other_wipers_than_one_is_a_box(
    tmp_path: Path, declared: str, rows: str, boxes: list[object], look: str
) -> None:
    """The symbol has a place for one wiper, and the build does not say which gang a wiper is of."""
    built = build(tmp_path, declared, rows)
    drawn = package(built, PRESETS[look])
    assert drawn.findings == ()
    glyphs = [g for p in drawn.pages for g in p.placed.grid.glyphs if g.device == "X1"]
    assert [g.pins for g in glyphs if g.symbol == "box"] == boxes
    assert "potentiometer" not in {g.symbol for g in glyphs}


def test_the_rows_of_a_rheostat_tie_the_wiper_to_an_end(tmp_path: Path) -> None:
    """The docstring of `Potentiometer` shows these rows."""
    declared = 'FU1 = Fuse("FU1", amps=1)\nPOT1 = Potentiometer("POT1", ma=20)\n'
    declared += 'PL1 = PilotLight("PL1", ma=20)'
    rows = """\
with power(P, ret=POT1.wiper), wire(FU1): load(POT1)
with power(POT1.wiper, ret=N): load(PL1)
"""
    built = build(tmp_path, declared, rows)
    assert said(built) == []
    assert amps(built, "FU1") == [0.02]
    ends = {frozenset((str(w.start), str(w.end))) for w in built.wires}
    for pair in (("FU1:2", "POT1:3"), ("POT1:2", "POT1:1"), ("POT1:2", "PL1:X1")):
        assert frozenset(pair) in ends


def test_the_signal_of_a_potentiometer_is_compared_with_its_input(tmp_path: Path) -> None:
    built = build(tmp_path, f'{VFD}\nPOT1 = Potentiometer("POT1", signal="4..20ma")', SPEED)
    assert said(built) == [("error", "signal-mismatch")]
