"""Process switches use one common pin for both positions of the actuator."""

import math
from pathlib import Path

import pytest
from test_build import build_text
from ways import directed

from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.ids import PinId
from ferrule.scene import Arc, Circle, Line, Polyline, Rect, Text
from ferrule.style import PRESETS, Style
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
        with wire(sw.{"nc" if nc else "no"}): load(r)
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


@pytest.mark.parametrize("name", ["float_switch", "pressure_switch", "flow_switch", "limit_switch"])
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


@pytest.mark.parametrize("style", [Style(), PRESETS["us"]], ids=["no look", "us"])
@pytest.mark.parametrize("nc", [False, True])
def test_the_wedge_of_a_us_limit_switch_stands_on_the_blade(nc: bool, style: Style) -> None:
    drawing = symbol("limit_switch", nc=nc, style=style)
    (wedge,) = [s for s in drawing.shapes if isinstance(s, Polyline)]
    hinge, tip, foot = wedge.points
    blade = next(s for s in drawing.shapes if isinstance(s, Line) and (s.x1, s.y1) == hinge)
    along = (blade.x2 - blade.x1, blade.y2 - blade.y1)
    # The foot is on the blade, the short side is square to it, and the tip points down.
    assert (foot[0] - hinge[0]) * along[1] == pytest.approx((foot[1] - hinge[1]) * along[0])
    assert (tip[0] - foot[0]) * along[0] + (tip[1] - foot[1]) * along[1] == pytest.approx(0)
    assert tip[1] > foot[1]
    # At least one pen of white separates the short side from the right post.
    post = max((s for s in drawing.shapes if isinstance(s, Circle)), key=lambda s: s.cx)
    pen = style.pens.symbol.width
    assert post.cx - post.r - max(foot[0], tip[0]) >= 2 * pen


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT])
@pytest.mark.parametrize("nc", [False, True])
def test_a_us_limit_switch_has_the_blade_of_a_float_switch_on_each_page(
    nc: bool, flow: Flow
) -> None:
    style = directed(PRESETS["us"], flow)
    limit, float_ = (symbol(name, nc=nc, style=style) for name in ("limit_switch", "float_switch"))
    (wedge,) = [s for s in limit.shapes if isinstance(s, Polyline)]
    ball = max((s for s in float_.shapes if isinstance(s, Circle)), key=lambda s: s.r)
    (blade,) = [s for s in limit.shapes if isinstance(s, Line) and s.x1 != s.x2 and s.y1 != s.y2]
    assert blade in float_.shapes

    def side(x: float, y: float) -> bool:
        along = (blade.x2 - blade.x1, blade.y2 - blade.y1)
        return along[0] * (y - blade.y1) - along[1] * (x - blade.x1) > 0

    # The wedge is on the side of the blade where the float hangs.
    assert side(*wedge.points[1]) == side(ball.cx, ball.cy)


@pytest.mark.parametrize("name", ["float_switch", "pressure_switch", "flow_switch", "temp_switch"])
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
