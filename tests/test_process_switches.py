"""Process switches use one common pin for both positions of the actuator."""

import math
from pathlib import Path

import pytest
from test_build import build_text

from ferrule.ids import PinId
from ferrule.scene import Arc, Circle, Line, Rect, Text
from ferrule.style import PRESETS
from ferrule.symbols import symbol


@pytest.mark.parametrize(
    "kind, common, opened, closed",
    [
        ("FloatSwitch", "1", "4", "2"),
        ("PressureSwitch", "1", "4", "2"),
        ("FlowSwitch", "Red", "Yellow", "Blue"),
    ],
)
@pytest.mark.parametrize("nc", [False, True])
def test_process_switch_changes_over(
    tmp_path: Path, kind: str, common: str, opened: str, closed: str, nc: bool
) -> None:
    text = f"""from ferrule import *
from ferrule.hardware.generic import {kind}, ControlRelay
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    sw = {kind}("S1")
    r = ControlRelay("R1").spare("contact")
with Sheet("Pump"):
    with power(P, ret=N):
        with wire({"~" if nc else ""}sw): load(r)
"""
    _, built = build_text(tmp_path, text, "pump.py")
    assert not built.findings
    ends = {e for w in built.wires for e in (w.start, w.end)}
    assert PinId("S1", common) in ends
    assert PinId("S1", closed if nc else opened) in ends
    assert PinId("S1", opened if nc else closed) not in ends


@pytest.mark.parametrize("preset", ["us", "iec"])
def test_process_marks_distinguish_all_six_positions(preset: str) -> None:
    forms = {
        symbol(name + "_switch", nc=nc, style=PRESETS[preset]).shapes
        for name in ("float", "pressure", "flow")
        for nc in (False, True)
    }
    assert len(forms) == 6


@pytest.mark.parametrize("name", ["float_switch", "pressure_switch", "flow_switch"])
@pytest.mark.parametrize("nc", [False, True])
def test_the_us_blade_falls_open_and_touches_the_post_when_closed(name: str, nc: bool) -> None:
    drawing = symbol(name, nc=nc)
    posts = [s for s in drawing.shapes if isinstance(s, Circle) and s.cy == 0]
    left, right = posts
    blade = next(s for s in drawing.shapes if isinstance(s, Line) and s.x1 == left.cx + left.r)
    slope = (blade.y2 - blade.y1) / (blade.x2 - blade.x1)
    distance = abs(slope) * (right.cx - blade.x1) / math.hypot(1, slope)
    if nc:
        assert slope < 0 and distance == pytest.approx(right.r)
    else:
        assert slope > 0 and distance > right.r


@pytest.mark.parametrize("name", ["float_switch", "pressure_switch", "flow_switch"])
@pytest.mark.parametrize("nc", [False, True])
def test_one_iec_actuator_with_a_visible_dashed_link(name: str, nc: bool) -> None:
    style = PRESETS["iec"]
    single = symbol(name, nc=nc, style=style)
    (link,) = [s for s in single.shapes if isinstance(s, Line) and s.role == "link"]
    assert link.x2 < link.x1
    dash = style.pens.link.dash
    assert dash is not None
    # A shorter link rounds to one solid dash at some grid positions.
    assert link.x1 - link.x2 > 2 * dash
    triple = symbol(name, 3, nc, style)
    assert [s for s in triple.shapes if isinstance(s, (Arc, Rect, Text))] == [
        s for s in single.shapes if isinstance(s, (Arc, Rect, Text))
    ]
