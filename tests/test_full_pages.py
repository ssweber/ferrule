"""A page ends only where the next rows do not fit on it, in each style.

`full()` of `tests/test_cut.py` states the rule for one cut. The tests here
ask it about the last cut of each sheet of a package, with the room that
the cross-references and the figures take. The other tests draw sheets that
once left a page half empty.
"""

from __future__ import annotations

import pytest
from crossed import cross
from test_cut import full
from test_label_room import LONG_ROWS, SHAPES, build, faults
from ways import STYLES

from ferrule.built import BuiltProject
from ferrule.grid import page as pages
from ferrule.grid.cells import Grid
from ferrule.grid.cut import Cut, Measure, cut
from ferrule.style import PRESETS

# The sheet is a little too long for an upright page, and only because of the two lanes at the
# ends of the last `Or`. Nothing stands beside those lanes on their other side.
LANES = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    CB1 = Breaker("CB1", poles=1)
    S = [Pushbutton(f"PB{i}", contacts="NC") for i in range(1, 5)]
    A, C, D = (Pushbutton(f"PB1{i}", contacts="NO") for i in range(3))
    CR1 = ControlRelay("CR1", contacts="NO NO")
    TR1 = TimerRelay("TR1", on_delay="5 s")
    M1 = Contactor("M1", aux="NO NC").spare("poles")
    PL1, PL2, PL3 = (PilotLight(f"PL{i}") for i in range(1, 4))
with Sheet("Control"):
    with power(L, ret=N), wire(CB1):
        with wire(S[0].nc, S[1].nc, S[2].nc, S[3].nc):
            with wire(Or(A, CR1.contact[1])):
                load(CR1)
                load(TR1)
            with wire(CR1.contact[2]):
                comment("Horn sounds first")
                with wire(TR1.no): load(M1)
                with wire(TR1.nc): load(PL1)
        with wire(M1.aux): load(PL3)
        with wire(Or(C, D)): load(PL2)
"""

# Two rows that are too long for an upright page, with the cores of one cable in both.
CABLE = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Panel") as panel:
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    FU1 = Fuse("FU1", amps=2)
    MU = Contactor("MU", aux="NC").spare("poles")
    MD = Contactor("MD", aux="NC").spare("poles")
    OL1 = Overload("OL1").spare("poles")
    TB1 = Strip("TB1", M=Terminals(4))
with Location("Pendant") as pendant:
    PB1 = Pushbutton("PB1", contacts="NC")
    PB2 = Pushbutton("PB2", contacts="NO NC")
    PB3 = Pushbutton("PB3", contacts="NO NC")
    LS1 = LimitSwitch("LS1")
W1 = Cable("W1", "Pendant", cores=8, ends=(panel, pendant))
with Sheet("Control"):
    with power(L, ret=N), wire(FU1, TB1[1], W1[1], PB1.nc):
        with wire(PB2, PB3.nc, W1[2], TB1[2], LS1.nc, MD.aux.nc, OL1.trip.nc): load(MU)
        with wire(PB3, PB2.nc, W1[3], TB1[3], MU.aux.nc): load(MD)
"""

DRAWINGS = {"lanes": LANES, "cable": CABLE, **{name: SHAPES[name] for name in LONG_ROWS}}


def test_a_lane_beside_plain_lines_sends_no_row_to_a_page_of_its_own() -> None:
    built = build(LANES)
    found = pages.package(built, PRESETS["iec"])
    assert [page.label for page in found.pages] == ["2"]
    assert found.findings == ()
    assert faults(built, found) == []


def test_the_spare_cores_of_a_cable_stay_beside_its_other_cores() -> None:
    built = build(CABLE)
    found = pages.package(built, PRESETS["iec"])
    assert [page.label for page in found.pages] == ["2", "2.1"]
    assert {finding.code for finding in found.findings} == {"row-too-wide"}
    first = found.pages[0].placed.grid
    (capsule,) = [glyph for glyph in first.glyphs if glyph.spares]
    # The capsule holds the cores of both rows, and then the five spare cores.
    assert (capsule.device, capsule.lines, len(capsule.spares)) == ("W1", 7, 5)
    assert faults(built, found) == []


@pytest.mark.parametrize(("text", "way"), cross(DRAWINGS, {way: way for way in STYLES}))
def test_each_page_ends_where_the_next_rows_do_not_fit(
    text: str, way: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    cuts: dict[str, tuple[Cut, Grid, Measure]] = {}

    def watched(grid: Grid, built: BuiltProject, over: Measure) -> Cut:
        found = cut(grid, built, over)
        cuts[grid.label] = found, grid, over
        return found

    monkeypatch.setattr(pages, "cut", watched)
    built = build(text)
    found = pages.package(built, STYLES[way])
    drawn = [page.label for page in found.pages]
    assert [page.label for each, _, _ in cuts.values() for page in each.pages] == drawn
    for each, grid, over in cuts.values():
        full(each, grid, built, over)
