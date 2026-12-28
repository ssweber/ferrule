"""Both kinds of disconnect open all three lines. Only the fuses protect them."""

from itertools import pairwise
from pathlib import Path

import pytest
from test_build import build_text
from ways import directed

from ferrule import fonts
from ferrule.flow import FLOWS, Flow
from ferrule.grid.page import package
from ferrule.grid.placed import wires
from ferrule.ids import PinId
from ferrule.scene import Box, Polyline
from ferrule.style import PRESETS, STYLE


@pytest.mark.parametrize("fused", [False, True])
def test_three_pole_disconnect(tmp_path: Path, fused: bool) -> None:
    switch = 'FusedDisconnect("DS1", amps=10)' if fused else 'Disconnect("DS1")'
    text = f"""from ferrule import *
from ferrule.hardware.generic import Disconnect, FusedDisconnect, Motor
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Panel"):
    ds = {switch}
    motor = Motor("M1", fla=4).pin(Earth, PE)
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(ds): load(motor)
"""
    _, built = build_text(tmp_path, text, "power.py")
    assert not built.errors
    assert {
        e for w in built.wires for e in (w.start, w.end) if isinstance(e, PinId) and e.tag == "DS1"
    } == {PinId("DS1", str(n)) for n in range(1, 7)}
    if fused:
        (guard,) = built.protections
        assert guard.rating == 10
        assert [(p.part, p.amps) for p in guard.poles] == [("2", 4), ("4", 4), ("6", 4)]
    else:
        assert not built.protections
    for preset in ("us", "iec"):
        assert not package(built, PRESETS[preset]).findings


NEIGHBORS = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Panel"):
    cb = Breaker("CB1", "Main breaker of the line above", poles=3, amps=30)
    ds = FusedDisconnect("DS1", "Disconnect of the pump", amps=10)
    fu = FusedDisconnect("DS2", "Disconnect of the fan", amps=10)
    m0 = Motor("M0", "Conveyor", fla=4).pin(Earth, PE)
    m1 = Motor("M1", "Pump", fla=4).pin(Earth, PE)
    m2 = Motor("M2", "Fan", fla=4).pin(Earth, PE)
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(cb): load(m0)
        with wire(ds): load(m1)
        with wire(fu): load(m2)
"""


@pytest.mark.parametrize("flow", FLOWS.values(), ids=FLOWS)
def test_the_link_around_the_fuse_meets_nothing_of_a_neighbor(tmp_path: Path, flow: Flow) -> None:
    _, built = build_text(tmp_path, NEIGHBORS, "power.py")
    assert not built.errors
    style = directed(STYLE, flow)
    drawn = package(built, style)
    assert not drawn.findings
    seen = 0
    for page in drawn.pages:
        put = page.placed
        texts = [fonts.box(text, style) for each in put.puts for text in each.texts]
        for index, glyph in enumerate(put.grid.glyphs):
            if glyph.symbol != "fused_disconnect":
                continue
            seen += 1
            (link,) = [s for s in put.glyphs[index].shapes if s.role == "link"]
            assert isinstance(link, Polyline)
            others = [sym.box for other, sym in enumerate(put.glyphs) if other != index]
            lines = [box for box, _, _ in wires(put)]
            # Each side of the link, with its pen and one pen of white around it.
            far = style.pens.link.width / 2 + style.pens.symbol.width
            for (x1, y1), (x2, y2) in pairwise(link.points):
                x, y = min(x1, x2) - far, min(y1, y2) - far
                side = Box(x, y, abs(x2 - x1) + 2 * far, abs(y2 - y1) + 2 * far)
                assert not any(side.meets(box) for box in (*texts, *others, *lines))
    assert seen == 2
