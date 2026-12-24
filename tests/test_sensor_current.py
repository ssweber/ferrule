"""The ratio or the range that a current sensor states: how it reads and prints, and the checks against the load.

`test_window.py` tests how a wire passes through a sensor.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import caret_text
from test_resolve import reverse
from ways import WAYS
from windows import HEAD

import ferrule
from ferrule.device import Device
from ferrule.findings import Finding
from ferrule.grid.page import draw, package
from ferrule.svg import svg

# The devices that the rows can name. `drawing()` declares those that they do.
DEVICES = {
    "CB3": 'with MAIN: CB3 = Breaker("CB3", "Pump", poles=3)',
    "CB1": 'with MAIN: CB1 = Breaker("CB1", "Fan", poles=2)',
    "CB2": 'with MAIN: CB2 = Breaker("CB2", "Fan branch", poles=2)',
    "FWD": 'with MAIN: FWD = Contactor("M1F", "Forward").spare("coil")',
    "REV": 'with MAIN: REV = Contactor("M1R", "Reverse").spare("coil")',
    "TB1": 'with MAIN: TB1 = Strip("TB1", G=Terminals(6))',
    "M1": 'with FIELD: M1 = Motor("MTR1", "Pump", fla=14).pin(Earth, PE)',
    "M2": 'with FIELD: M2 = Motor("MTR2", "Mixer", fla=4).pin(Earth, PE)',
    "M3": 'with FIELD: M3 = Motor("MTR3", "Fan").pin(Earth, PE)',
    "M4": (
        "from ferrule.parts import Load\nclass Vent(Motor):\n"
        '    windings = Load("T1", "T2", symbol="motor", default=True)\n'
        'with FIELD: M4 = Vent("MTR4", "Vent", fla=6).pin(Earth, PE)'
    ),
}
CT = 'CT1 = CurrentTransformer("CT1", "Pump current", ratio={}).spare()'
SWITCH = 'CT1 = CurrentSwitch("CT1", "Pump runs", amps={}).spare("contact")'
GROUND = 'CT1 = GroundFaultTransformer("CT1", "Leakage", ratio={}).spare()'
ONE = "with power(L1, L2, L3), wire(CB3, (CT1.line, ..., ...)): load(M1)"


def drawing(sensor: str, rows: str) -> str:
    """Return the drawing of *rows*, with the devices that they name and the declaration *sensor*."""
    named = "".join(f"{text}\n" for n, text in DEVICES.items() if re.search(rf"\b{n}\b", rows))
    body = "".join(f"    {row}\n" for row in rows.splitlines())
    return f'{HEAD}{named}with MAIN: {sensor}\nwith Sheet("S"):\n{body}'


def findings(folder: Path, text: str) -> list[Finding]:
    """Return the errors and warnings of *text*, after a check that the reverse order gives the same."""
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    found, turned = (
        [f for f in ferrule.build(project).findings if f.level != "info"]
        for project in (ferrule.record(path), reverse(ferrule.record(path)))
    )
    assert sorted(map(str, turned)) == sorted(map(str, found))
    return found


def of_sensors(found: list[Finding]) -> list[Finding]:
    """Return the findings of the check on the current of a sensor."""
    return [f for f in found if f.code in ("sensor-range", "sensor-lines")]


# ── The value ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    ("sensor", "printed"),
    [
        (CT.format('"100:5"'), "100:5"),
        (GROUND.format('"1000 : 1"'), "1000:1"),
        (SWITCH.format("(0, 50)"), "0..50 A"),
        (SWITCH.format("(1.75, 50)"), "1.75..50 A"),
        ('CT1 = CurrentTransducer("CT1", amps=(0, 100), signal="4..20ma").spare()', "0..100 A"),
    ],
)
def test_the_page_prints_the_ratio_or_the_range(
    tmp_path: Path, way: str, sensor: str, printed: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(sensor, ONE), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    pages = [svg(draw(built, page)) for page in package(built, WAYS[way]).pages]
    assert sum(page.count(f">{printed}<") for page in pages) == 1


def test_a_part_class_states_the_ratio_and_the_range(tmp_path: Path) -> None:
    classes = (
        'class Small(CurrentTransformer):\n    part = "S-10"\n    ratio = "10:5"\n'
        'class Switch(CurrentSwitch):\n    part = "W-12"\n    amps = (0, 12)\n'
    )
    devices = 'CT1 = Small("CT1").spare(); CS1 = Switch("CS1").spare("contact")'
    text = drawing(devices, ONE.replace("..., ...", "CS1.line, ..."))
    found = findings(tmp_path, text.replace("MAIN, FIELD =", f"{classes}MAIN, FIELD ="))
    assert sorted(f.message for f in found) == [
        "14 A for MTR1 passes through CS1, over its range of 0..12 A",
        "14 A for MTR1 passes through CT1, over its primary current of 10 A",
    ]


RANGE = "write the lowest and the highest current in amps, such as amps=(0, 50)"
RATIO = 'write the primary and the secondary current in amps, such as "100:5"'


@pytest.mark.parametrize(
    ("sensor", "value", "hint"),
    [
        (CT, '"100/5"', RATIO),
        (CT, '"100"', RATIO),
        (CT, '"0:5"', RATIO),
        (CT, "20", RATIO),
        (SWITCH, '"0..50"', RANGE),
        (SWITCH, "50", RANGE),
        (SWITCH, "(50, 5)", "write the lower current first: amps=(5, 50)"),
        (SWITCH, "(50, 0)", RANGE),
        (SWITCH, "(-5, 50)", RANGE),
        (SWITCH, "(False, 50)", RANGE),
        (SWITCH, "(0, 25, 50)", RANGE),
    ],
)
def test_a_value_that_does_not_read_is_one_error(
    tmp_path: Path, sensor: str, value: str, hint: str
) -> None:
    (found,) = findings(tmp_path, drawing(sensor.format(value), ONE))
    assert (found.code, found.level, str(found.hint)) == ("rating-value", "error", hint)
    assert caret_text(found) in (f"ratio={value}", f"amps={value}")


@pytest.mark.parametrize(
    ("takes", "message"),
    [
        ({"ma": ("range", "line")}, "write 'ma' as ('draw', 'rating' or 'size'"),
        ({"amps": ("range", "line", "out")}, "a range describes one part"),
    ],
)
def test_only_amps_can_be_a_range_of_one_part(
    takes: dict[str, tuple[str, ...]], message: str
) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        type("Sensor", (Device,), {"takes": takes})


def test_a_range_of_a_part_that_is_no_window_is_a_finding(tmp_path: Path) -> None:
    wrong = 'class Wrong(CurrentSwitch):\n    takes = {"amps": ("range", "contact")}\n'
    text = drawing('CT1 = Wrong("CT1", amps=(0, 50))', ONE)
    found = findings(tmp_path, text.replace("MAIN, FIELD =", f"{wrong}MAIN, FIELD ="))
    assert any("a range describes a Window" in str(f) for f in found)


# ── The current of the load ───────────────────────────────────────────

# The rows, the current through the sensor, and the motors that draw it.
CARRIED = {
    "after the breaker": (ONE, "14 A", "MTR1"),
    "before the breaker": (
        "with power(L1, L2, L3), wire((..., CT1.line, ...), CB3): load(M1)",
        "14 A",
        "MTR1",
    ),
    "from a terminal to the motor": (
        "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1, 2, 3]), wire((CT1.line, ..., ...)): load(M1)",
        "14 A",
        "MTR1",
    ),
    "two motors that run together": (
        "with power(L1, L2, L3), wire(CB3, (CT1.line, ..., ...)):\n    load(M1)\n    load(M2)",
        "18 A",
        "MTR1 and MTR2",
    ),
    "a reversing starter": (
        "with power(L1, L2, L3), wire(CB3, (CT1.line, ..., ...), "
        "Or(FWD.poles, REV.poles)): load(M1)",
        "14 A",
        "MTR1",
    ),
}


@pytest.mark.parametrize("name", CARRIED)
@pytest.mark.parametrize(
    ("sensor", "over", "fix"),
    [
        (CT.format('"10:5"'), "primary current of 10 A", "primary current"),
        (SWITCH.format("(0, 10)"), "range of 0..10 A", "range"),
    ],
    ids=["ratio", "range"],
)
def test_a_load_over_the_range_is_one_warning_at_the_range(
    tmp_path: Path, name: str, sensor: str, over: str, fix: str
) -> None:
    rows, amps, motors = CARRIED[name]
    (found,) = of_sensors(findings(tmp_path, drawing(sensor, rows)))
    assert (found.code, found.level) == ("sensor-range", "warning")
    assert found.message == f"{amps} for {motors} passes through CT1, over its {over}"
    said = f"use a CT1 with a higher {fix}. The loads on this line draw {amps} or more"
    assert str(found.hint) == said
    assert caret_text(found) in ('ratio="10:5"', "amps=(0, 10)")


@pytest.mark.parametrize(
    ("sensor", "rows"),
    [
        (CT.format('"14:5"'), ONE),
        (SWITCH.format("(0, 14)"), ONE),
        ('CT1 = CurrentTransformer("CT1").spare()', ONE),
        # MTR3 states no current.
        (CT.format('"1:5"'), ONE.replace("M1", "M3")),
        # The build can't tell the current of a wire between two terminals.
        (
            CT.format('"1:5"'),
            "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
            'with MAIN: TB2 = Strip("TB2", G=Terminals(3))\n'
            "with power(TB1[1, 2, 3]), wire((CT1, ..., ...)): feed(TB2[1, 2, 3])\n"
            "with power(TB2[1, 2, 3]): load(M2)",
        ),
        (GROUND.format('"1:5"'), ONE.replace("(CT1.line, ..., ...)", "CT1")),
    ],
    ids=["at the ratio", "at the range", "no ratio", "no current", "terminals", "ground fault"],
)
def test_a_load_in_the_range_or_of_no_known_current_has_no_warning(
    tmp_path: Path, sensor: str, rows: str
) -> None:
    assert findings(tmp_path, drawing(sensor, rows)) == []


# ── A sensor around every line ────────────────────────────────────────

# The rows, the motors, and the number of lines.
ALL = {
    "three lines": ("with power(L1, L2, L3), wire(CB3, CT1.line): load(M1)", "MTR1", 3),
    "three lines from terminals": (
        "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1, 2, 3]), wire(CT1.line): load(M1)",
        "MTR1",
        3,
    ),
    "a motor with no current": (
        "with power(L1, L2, L3), wire(CB3, CT1.line): load(M3)",
        "MTR3",
        3,
    ),
    "a reversing starter": (
        "with power(L1, L2, L3), wire(CB3, CT1.line, Or(FWD.poles, REV.poles)): load(M1)",
        "MTR1",
        3,
    ),
    "each row of a reversing starter": (
        "with power(L1, L2, L3), wire(CB3) as (A, B, C):\n"
        "    with wire(FWD, CT1.line): load(M1)\n"
        "with power(C, B, A), wire(REV, CT1.line): load(M1)",
        "MTR1",
        3,
    ),
    "a motor of one phase": ("with power(L1, L2), wire(CB1, CT1.line): load(M4)", "MTR4", 2),
    "two motors": (
        "with power(L1, L2, L3), wire(CB3, CT1.line):\n    load(M1)\n    load(M2)",
        "MTR1 and MTR2",
        3,
    ),
}


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize(
    "sensor", [CT.format('"1:5"'), SWITCH.format("(0, 1)")], ids=["ratio", "range"]
)
def test_a_sensor_around_every_line_of_a_motor_is_one_warning(
    tmp_path: Path, name: str, sensor: str
) -> None:
    rows, motors, lines = ALL[name]
    # Each load is over the range too, but the sensor reads about zero.
    (found,) = of_sensors(findings(tmp_path, drawing(sensor, rows)))
    assert (found.code, found.level) == ("sensor-lines", "warning")
    said = f"all lines of {motors} pass through this sensor, so it reads about zero"
    assert found.message == said
    assert f"wire((CT1.line{', ...' * (lines - 1)}))" in str(found.hint)
    assert caret_text(found) == "CT1.line"


@pytest.mark.parametrize(
    ("sensor", "rows"),
    [
        (GROUND.format('"50:5"'), "with power(L1, L2, L3), wire(CB3, CT1): load(M1)"),
        (
            CT.format('"50:5"'),
            "with power(L1, L2), wire(CB1, (CT1, ...), CB2, (CT1, ...)): load(M4)",
        ),
        (CT.format('"50:5"'), "with power(L1, L2), wire(CB1, (CT1, ...)): load(M4)"),
        # The currents of these lines cancel in the opening.
        (GROUND.format('"1:5"'), "with power(L1, L2, L3), wire(CB3, (CT1, CT1, CT1)): load(M1)"),
        (
            CT.format('"1:5"'),
            "with power(L1), wire(CT1): feed(TB1[1])\n"
            "with power(L2), wire(CT1): feed(TB1[2])\n"
            "with power(TB1[1, 2]): load(M4)",
        ),
        (GROUND.format('"1:5"'), ONE),
    ],
    ids=[
        "ground fault",
        "two turns of one line",
        "one line of two",
        "a group with one sensor",
        "a row for each line",
        "a ground-fault sensor on one line",
    ],
)
def test_a_sensor_that_reads_a_current_or_a_ground_fault_has_no_warning(
    tmp_path: Path, sensor: str, rows: str
) -> None:
    assert findings(tmp_path, drawing(sensor, rows)) == []
