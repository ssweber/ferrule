"""Both kinds of disconnect open all three lines. Only the fuses protect them."""

from pathlib import Path

import pytest
from test_build import build_text

from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.style import PRESETS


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
