"""Each text of a page has room, and the page reports each one that has none.

The first tests are one rule for each fault, over the composed drawings in
each style of `STYLES`. `page_checks.room_faults()` reads the pages, and
not the sizes that the placement worked out. The tests after them turn off
one part of the placement and check that the rules find the fault.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise
from textwrap import indent
from typing import Any, cast

import page_checks
import pytest
import test_shapes as shapes
from anchored import astray
from crossed import cross, usual
from hypothesis import given, settings
from hypothesis import strategies as st
from test_cable_drawing import DRAWINGS as CABLES
from test_cable_drawing import GOOD, PANEL, PLUGS, WIRED
from text_room import near_texts
from ways import STYLES, WAYS, reading

import ferrule
from ferrule import figures, fonts, labels, symbols
from ferrule.built import BuiltProject
from ferrule.flow import UPRIGHT
from ferrule.grid.cells import CUT_KINDS, Grid, fixed_tracks
from ferrule.grid.compose import _Composer
from ferrule.grid.layers import AtLead, AtSlot
from ferrule.grid.overlaps import Overlap, overlaps
from ferrule.grid.page import Package, package
from ferrule.grid.place import _Placer
from ferrule.grid.placed import Placed
from ferrule.scene import Text
from ferrule.style import Style, Type

# Two rows of one part of a CPU, whose two pins have long names.
LONG_NAMES = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through
class Card(Device):
    drawn_as = "block"
    part = "X"
    a = Through("PERMISSIVESUPPLY", "PERMISSIVEOUT1")
    b = Through("PERMISSIVESUPPLY", "PERMISSIVEOUT2")
    outs = Group("a", "b", common="PERMISSIVESUPPLY")
P, N = Rail.supply("P", "N")
with Location("Main"):
    K1 = Card("K1").pin("PERMISSIVESUPPLY", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""

SPARES = "two of four cores, and two spares"
LONG_SPARE = "a spare core with a long marking"

COMPOSED: list[Any] = [
    *(case for case in cast(list[Any], shapes._cases()) if usual(case)),
    *(
        pytest.param(text, id=name)
        for name, text in {
            **CABLES,
            **GOOD,
            **{name: PANEL + rows for name, rows in WIRED.items()},
            "a ZIPLink": PLUGS,
            "long names": LONG_NAMES,
        }.items()
    ),
]


def build(text: str) -> BuiltProject:
    return ferrule.build(shapes._record(text))


def faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each text of *pages* that has no room and each reference that stands by another symbol."""
    found = [*page_checks.room_faults(built, pages), *page_checks.chevron_faults(pages)]
    for page in pages.pages:
        found += [
            f"{each.text.text!r} has no room on page {page.label}" for each in overlaps(page.placed)
        ]
        for figure in page.figures:
            found += figures.crowded(figure, page.placed.style)
        found += [str(each) for each in near_texts(built, page, page.placed.style.clear_gap)]
    # Where a reference stands on a drawing that the build rejects needs no rule.
    if not any(f.level == "error" for f in built.findings):
        found += [each for page in pages.pages for each in astray(page.placed)]
    return found


@pytest.mark.parametrize(("text", "name"), cross(COMPOSED, {n: n for n in STYLES}))
def test_each_text_of_a_composed_drawing_has_room_and_each_part_keeps_its_poles_close(
    text: str, name: str
) -> None:
    built = build(text)
    pages = package(built, STYLES[name])
    assert faults(built, pages) == []
    # The name of the core BU/WH stands between two lines of MTR1 and moves its poles apart (#587).
    cored = "with wire((C.BK, C.BU_WH, C[" in text
    assert [each for each in wide_poles(pages) if not (cored and " MTR1 " in each)] == []


# The two ends on rails of their own stand beside the second and the third branch of the `Or`.
# The sheet names the earth rail of each motor, because the project has two.
OUT_OF_STEP = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1 = Breaker("CB1"{breaker}, poles=3)
    CB2 = Breaker("CB2"{breaker}, poles=3)
    CB3 = Breaker("CB3"{breaker}, poles=3)
    CB4 = Breaker("CB4", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    A = {kind}("A"{end}{more}).pin(Earth, PE)
    B = {kind}("B"{end}{more}).pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(CB1, CB2, CB3)):
            with wire(CB4):
                with power(L1, L2, L3):
                    load(A)
                    load(B)
                load(MTR1)
"""
WORDS = (
    "Main circulation fan, east wall of the old boiler house, feeds the two standby pumps "
    "and one spare unit"
).split()
DESCRIPTIONS = {
    "none": "",
    "five words": " ".join(WORDS[:5]),
    "ten words": " ".join(WORDS[:10]),
    "19 words": " ".join(WORDS),
    "one long word": "BlowerMotorDriveDisconnect",
}


def out_of_step(kind: str = "Motor", breaker: str = "", end: str = "") -> BuiltProject:
    """Return the build of `OUT_OF_STEP` with these descriptions on its breakers and on its ends."""
    said = {
        name: f', "{text}"' if text else "" for name, text in (("breaker", breaker), ("end", end))
    }
    more = ", phases=3" if kind == "PowerSupply" else ""
    return build(OUT_OF_STEP.format(kind=kind, more=more, **said))


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize("text", DESCRIPTIONS)
@pytest.mark.parametrize("kind", ["Motor", "PowerSupply"])
def test_symbols_beside_a_part_of_three_lines_stand_clear_and_keep_its_lines_close(
    kind: str, text: str, name: str
) -> None:
    """No two symbols meet between two lines of a breaker, so a description moves no line of one."""
    said = DESCRIPTIONS[text]
    plain = package(out_of_step(kind), WAYS[name])
    for breaker, end in ((said, said), (said, ""), ("", said)):
        built = out_of_step(kind, breaker, end)
        pages = package(built, WAYS[name])
        assert faults(built, pages) == []
        codes = {f.code for f in pages.findings}
        assert codes.isdisjoint({"page-crowded", "block-too-tall", "row-not-drawn"}), codes
        for tag in ("CB1", "CB2", "CB3", "CB4", "A", "B"):
            assert gaps(pages, tag) == gaps(plain, tag), tag


def beside_one_part(grid: Grid) -> list[str]:
    """Return a sentence for each column that has two symbols of devices beside the lines of one part.

    A box or a capsule that joins several rows (`Glyph.parts`) is one symbol.
    """
    found = []
    parts = [g for g in grid.glyphs if g.device and not g.across and not g.parts]
    for part in (g for g in parts if g.lines > 1):
        tracks = range(part.track, part.track + part.lines)
        columns: dict[int, list[str | None]] = {}
        for g in parts:
            if g.track < tracks.stop and tracks.start < g.track + g.lines:
                columns.setdefault(g.column, []).append(g.device)
        found += [f"{two} stand beside {part.device}" for two in columns.values() if len(two) > 1]
    return found


@pytest.mark.parametrize("name", WAYS)
def test_the_second_of_two_symbols_starts_after_the_last_line_of_the_part_beside_them(
    name: str,
) -> None:
    """A starts beside CB3, and B starts after the last line of CB3. No symbol starts between two lines."""
    (placed,) = ladders(package(out_of_step(), WAYS[name]))
    tracks = {g.text: (g.track, g.track + g.lines - 1) for g in placed.grid.glyphs if g.device}
    assert tracks["A"] == tracks["CB3"]
    assert tracks["B"][0] == tracks["CB3"][1] + 1
    assert beside_one_part(placed.grid) == []


# Four rows that start between two lines of CB2. What the page joins over them is one symbol.
JOINED_ROWS = """
from ferrule import *
from ferrule.device import Each
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
from ferrule.parts import Input, Through
class Inputs(PlcModule):
    x = Each()
    def define(self):
        return super().define() | {{f"x[{{n}}]": Input(f"X{{n}}") for n in range(1, 5)}}
class Outputs(PlcModule):
    y = Each()
    def define(self):
        return super().define() | {{f"y[{{n}}]": Through("V1", f"Y{{n}}") for n in range(1, 5)}}
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
with Location("Main") as MAIN:
    CBS = [Breaker(f"CB{{n}}", "Utility", poles=3) for n in range(1, {breakers} + 1)]
    DS1 = Disconnect("DS1", "Main")
    M1 = Motor("M1").pin(Earth, PE)
{declared}
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(*CBS)):
            with wire(DS1):
                with power(P, ret=N):
{rows}
                load(M1)
"""
TERMINALS = '    TB = Strip("TB", T=Terminals(4))\n'
SWITCHES = '    LS = [LimitSwitch(f"LS{n}", "Door") for n in range(5)[1:]]\n'
LAMPS = '    PL = [PilotLight(f"PL{n}", "Running") for n in range(5)[1:]]\n'
CPU = """\
    K1 = C0_10DD2E_D("K1").pin(
        {("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE}
    ).spare("X5", "X6", "X7", "X8", "Y5", "Y6", "ETH")
"""
CABLE = """\
with Location("Field") as FIELD:
    PL = [PilotLight(f"PL{n}", "Running") for n in range(5)[1:]]
W1 = Cable("W1", cores=4, ends=(MAIN, FIELD))
"""
JOINED: dict[str, tuple[str, str]] = {
    "a box after terminals": (
        TERMINALS + '    K1 = Inputs("K1")',
        "with wire(TB[{n}]): sense(K1.x[{n}])",
    ),
    "a box after switches": (
        SWITCHES + '    K1 = Inputs("K1")',
        "with wire(LS[{n} - 1].no): sense(K1.x[{n}])",
    ),
    "a box before lamps": (
        LAMPS + '    K1 = Outputs("K1").pin("V1", P)',
        "with wire(K1.y[{n}]): load(PL[{n} - 1])",
    ),
    "a card after switches": (
        SWITCHES + CPU.replace('"Y5"', '"Y1", "Y2", "Y3", "Y4", "Y5"'),
        "with wire(LS[{n} - 1].no): sense(K1.x[{n}])",
    ),
    "a card before lamps": (
        LAMPS + CPU.replace('"X5"', '"X1", "X2", "X3", "X4", "X5"'),
        "with wire(K1.y[{n}]): load(PL[{n} - 1])",
    ),
    "a cable to lamps": (TERMINALS + CABLE, "with wire(TB[{n}], W1[{n}]): load(PL[{n} - 1])"),
}


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize("breakers", [2, 3])
@pytest.mark.parametrize("kind", JOINED)
def test_what_the_page_joins_stays_one_symbol_beside_a_part_of_three_lines(
    kind: str, breakers: int, name: str
) -> None:
    """The box of a PLC and the capsule of a cable never split, and the page has room for each text of their rows."""
    declared, row = JOINED[kind]
    rows = "\n".join(" " * 20 + row.format(n=n) for n in range(1, 5))
    built = build(JOINED_ROWS.format(breakers=breakers, declared=declared, rows=rows))
    assert [f for f in built.findings if f.level == "error"] == []
    pages = package(built, WAYS[name])
    assert pages.findings == ()
    assert faults(built, pages) == []
    (page,) = (page for page in pages.pages if page.placed.grid.cells)
    glyphs = [g for g in page.placed.grid.glyphs if g.device in ("K1", "W1")]
    # A line with the part "" is empty: the row there starts further down.
    assert [len([part for part in glyph.parts if part]) for glyph in glyphs] == [4]


# The sheets of a feeder of two or three breakers, with each kind of row beside them. The breakers
# stand in the `Or` themselves, or under names of three lines.
FEEDER = """
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
MAIN, FIELD = Location("Main"), Location("Field")
def card(tag, *spares):
    return C0_10DD2E_D(tag{said}).pin(
        {{("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE}}
    ).spare("Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH", *spares)
def cables(*cores):
    return [
        Cable(f"AREA12-W{{n}}"{said}, cores=c, ends=(FIELD, MAIN)) for n, c in enumerate(cores, 1)
    ]
with MAIN:
    CB = [Breaker(f"CB{{n}}"{said}, poles=3) for n in (1, 2, 3)]
    DS1 = Disconnect("DS1"{said})
    PL = [PilotLight(f"PL{{n}}"{said}) for n in (1, 2, 3)]
    CR = [ControlRelay(f"CR{{n}}"{said}).spare("contact") for n in (1, 2, 3)]
    M = [Contactor(f"M{{n}}"{said}).spare("coil") for n in (1, 2)]
    TB = Strip("TB", T=Terminals(40))
with FIELD:
    JB = Strip("JB", T=Terminals(20))
    MTR = [Motor(f"MTR{{n}}"{said}).pin(Earth, PE) for n in range(1, 7)]
    LS = [LimitSwitch(f"LS{{n}}"{said}) for n in range(1, 12)]
{declared}
with Sheet("S"):
{feeders}
{rows}
        load(MTR[0])
"""
FEEDERS = {
    "two breakers": "    with power(L1, L2, L3), wire(Or(CB[0], CB[1]), DS1):",
    "three breakers": "    with power(L1, L2, L3), wire(Or(*CB)), wire(DS1):",
    "a breaker and two names": """\
    with power(L1, L2, L3), wire(CB[1]) as T1: ...
    with power(L1, L2, L3), wire(CB[2]) as T2: ...
    with power(L1, L2, L3), wire(Or(CB[0], T1, T2)), wire(DS1):""",
}
# What each kind of row declares, and the rows. No two kinds use a device in common.
BESIDE: dict[str, tuple[str, str]] = {
    "motors on the feeder": (
        "",
        "with wire(M[0]): load(MTR[1])\nwith wire(M[1]): load(MTR[2])",
    ),
    "motors on rails of their own": (
        "",
        "with power(L1, L2, L3):\n    load(MTR[3])\n    load(MTR[4])\nload(MTR[5])",
    ),
    "lamps": ("", "with power(P, ret=N):\n    for lamp in PL: load(lamp)"),
    "switches and relays": (
        "",
        "with power(P, ret=N):\n"
        "    for switch, relay in zip(LS[8:], CR):\n        with wire(switch.no): load(relay)",
    ),
    "rows of a PLC": (
        'with MAIN: K1 = card("K1")',
        "with power(P):\n"
        "    for n, switch in enumerate(LS[:8], 1):\n        with wire(switch.no): sense(K1.x[n])",
    ),
    "six terminals": ("", "with power(P):\n    for n in range(1, 7): feed(TB[n])"),
    "terminals and two PLCs": (
        'with MAIN: K2, K3 = card("K2"), card("K3")',
        "with power(P):\n    with wire(TB[7]): sense(K2.x[1])\n"
        "    for n in (1, 2, 3):\n        with wire(TB[7 + n]): sense(K3.x[n])",
    ),
}


def cabled(*cores: int) -> tuple[str, str]:
    """Return the entry of `BESIDE` for cables of so many *cores* under each other, into one PLC."""
    rows = [(k, core) for k, n in enumerate(cores) for core in range(1, n + 1)]
    lines = [
        f"    with wire(JB[{i}], W[{k}][{core}], TB[{i + 10}]): sense(K4.x[{i}])"
        for i, (k, core) in enumerate(rows, 1)
    ]
    return (
        f'W = cables({", ".join(map(str, cores))})\nwith MAIN: K4 = card("K4")',
        "\n".join(["with power(P):", *lines]),
    )


CORES = [(3, 3), (4, 2), (2, 4), (4, 4), (3, 2), (2, 2, 2), (1, 1, 1, 1)]
BESIDE |= {f"cables of {' and '.join(map(str, cores))} cores": cabled(*cores) for cores in CORES}


def feeder(kinds: Sequence[str], feeders: str, count: int = 0) -> BuiltProject:
    """Return the build of `FEEDER` with the rows of *kinds*, and *count* words in each description."""
    return build(
        FEEDER.format(
            said=f', "{" ".join(WORDS[:count])}"' if count else "",
            feeders=FEEDERS[feeders],
            declared="\n".join(BESIDE[kind][0] for kind in kinds),
            rows=indent("\n".join(BESIDE[kind][1] for kind in kinds), " " * 8),
        )
    )


def wide_poles(pages: Package) -> list[str]:
    """Return a sentence for each part whose poles stand further apart than twice the plain gap."""
    return [
        f"the poles of {g.device} stand {gap:g} points apart"
        for placed in ladders(pages)
        for g in placed.grid.glyphs
        if g.device and not g.parts and not g.across
        for t in range(g.track + 1, g.track + g.lines)
        if (gap := placed.tracks[t].at - placed.tracks[t - 1].at) > 2 * placed.style.line_gap + 1e-6
    ]


@pytest.mark.parametrize(
    ("beside", "feeders", "count", "name"),
    cross(
        {name: name for name in BESIDE},
        {name: name for name in FEEDERS},
        {f"{n} words": n for n in (0, 2, 4, 6, 10)},
        {name: name for name in WAYS},
    ),
)
def test_no_two_poles_stand_further_apart_than_twice_the_plain_gap(
    beside: str, feeders: str, count: int, name: str
) -> None:
    """A long text moves the rows beside a breaker, and not its poles, whatever the rows draw."""
    built = feeder([beside], feeders, count)
    pages = package(built, WAYS[name])
    assert faults(built, pages) == []
    assert "page-crowded" not in {f.code for f in pages.findings}
    assert [each for placed in ladders(pages) for each in beside_one_part(placed.grid)] == []
    assert wide_poles(pages) == []


def test_a_description_breaks_into_narrower_lines_beside_the_number_of_an_arrow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The number of the third line to the arrow T2 reaches into the bands of DS1 (#658)."""
    built = feeder(["rows of a PLC"], "a breaker and two names", 6)
    pages = package(built, WAYS["us-upright"])
    assert faults(built, pages) == []
    (placed,) = ladders(pages)
    said = [
        [text.text for text in put.texts]
        for put in placed.puts
        for at in [placed.entries[put.entry].at]
        if isinstance(at, AtSlot)
        and at.name == "description"
        and placed.grid.glyphs[at.glyph].device == "DS1"
    ]
    assert said == [["Main circulation", "fan, east wall", "of"]]
    monkeypatch.setattr(_Placer, "_narrower", lambda self, met: {})
    found = faults(built, package(built, WAYS["us-upright"]))
    assert "'fan, east wall of' has no room on page 2" in found


def test_a_description_that_stays_beside_a_number_stops_at_one_word_to_a_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first word is as wide as the two others on one line, and it can't break."""
    words = ["abmdefghijklm", "abmde", "ghijklm"]
    monkeypatch.setitem(globals(), "WORDS", words)
    built = feeder(["rows of a PLC"], "a breaker and two names", 3)
    rounds: list[list[str]] = []

    def stuck(placed: Placed, own_ink: bool = True) -> list[Overlap]:
        """Return an overlap of each line of DS1's description with each number of the arrow T2."""
        glyphs = placed.grid.glyphs
        puts = [(put, placed.entries[put.entry].at) for put in placed.puts if put.texts]
        said = [
            put
            for put, at in puts
            if isinstance(at, AtSlot)
            and (at.name, glyphs[at.glyph].device) == ("description", "DS1")
        ]
        numbers = [
            put for put, at in puts if isinstance(at, AtLead) and glyphs[at.glyph].text == "T2"
        ]
        rounds.extend([text.text for text in put.texts] for put in said if numbers)
        assert len(rounds) < 50, "the placement doesn't end"
        return [
            Overlap(text, number.texts[0], None, put.entry, number.entry)
            for put in said
            for number in numbers
            for text in put.texts
        ]

    monkeypatch.setattr("ferrule.grid.place.overlaps", stuck)
    package(built, WAYS["us-upright"])
    assert rounds[-1] == words


@settings(max_examples=60, deadline=None, suppress_health_check=shapes.SLOW)
@given(
    kinds=st.lists(st.sampled_from([*BESIDE]), min_size=1, max_size=4, unique=True).filter(
        lambda kinds: sum(kind.startswith("cables") for kind in kinds) < 2
    ),
    feeders=st.sampled_from([*FEEDERS]),
    count=st.integers(0, 10),
    name=st.sampled_from([*WAYS]),
)
def test_no_mix_of_rows_spreads_the_poles_beside_them(
    kinds: list[str], feeders: str, count: int, name: str
) -> None:
    built = feeder(kinds, feeders, count)
    pages = package(built, WAYS[name])
    assert faults(built, pages) == []
    assert wide_poles(pages) == []


@pytest.mark.parametrize(
    ("beside", "count", "name"),
    cross(
        {name: name for name in BESIDE},
        {f"{n} words": n for n in (0, 4)},
        {name: name for name in WAYS},
    ),
)
def test_wider_gaps_part_the_texts_where_the_grid_leaves_no_room(
    beside: str, count: int, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the rule of the grid, each row starts right under the last one, and the gaps make all the room.

    The tag of a cable then stands close under a cable of several cores,
    whichever of the two has more cores.
    """
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    pages = package(feeder([beside], "three breakers", count), WAYS[name])
    assert [each for placed in ladders(pages) for each in overlaps(placed) if each.lacks] == []
    if beside.startswith("cables"):
        assert [each for placed in ladders(pages) for each in overlaps(placed)] == []


# The three drawings of issue 449, and the one of issue 533.
CROWDED = {
    "a tag on a switch, beside a motor of the same row, issue 449": """
P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
with Location("Main") as MAIN:
    TB = Strip("TB", T=Terminals(4))
    LS1 = LimitSwitch("LS1")
    M1 = Motor("M1").pin(Earth, PE)
    PL1 = PilotLight("PL1")
with Location("Field") as FIELD:
    PS1, PS2, PS3, PS4 = [LimitSwitch(f"PS{n}") for n in (1, 2, 3, 4)]
W1 = Cable("W1", cores=4, ends=(MAIN, FIELD))
with Sheet("S"):
    with power(P, ret=N):
        with wire(Or(*(And(TB[n], W1[n], PS.no) for n, PS in enumerate((PS1, PS2, PS3, PS4), 1)))):
            with wire(LS1.no):
                with power(L1, L2, L3): load(M1)
                load(PL1)
""",
    "a rail name on another rail name, issue 449": """
P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
with Location("Main"):
    CB1, CB2, CB3, CB4 = [Breaker(f"CB{n}", poles=3) for n in (1, 2, 3, 4)]
    PL1 = PilotLight("PL1")
    M1 = Motor("M1").pin(Earth, PE)
    M2 = Motor("M2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(CB1, CB2, CB3)):
            with wire(CB4):
                with power(P, ret=N):
                    load(PL1)
                    with power(L1, L2, L3): load(M1)
                load(M2)
""",
    "a long description of a motor by its earth name, issue 449": """
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    M1 = Motor("A", "Main circulation fan, east wall of the old boiler house,").pin(Earth, EARTH2)
with Sheet("S"):
    with power(L1, L2, L3), wire(CB1): load(M1)
""",
    "a long rail name on a line, issue 533": """
PE = Rail.earth("PE")
with Location("Main"):
    CB1, CB2, CB3, CB8, CB9 = [Breaker(f"CB{n}", poles=3) for n in (1, 2, 3, 8, 9)]
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as FEEDER_1: ...
        with wire(CB2) as F2: ...
        with wire(CB3) as FEEDER_3: ...
        with wire(Or(CB8, F2, FEEDER_1, FEEDER_3)):
            with wire(CB9):
                with power(L1, L2, L3): load(MTR1)
                with power(L1, L2, L3): load(MTR2)
""",
}


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize("drawing", CROWDED)
def test_no_text_stands_on_anything_that_a_wider_gap_parts(drawing: str, name: str) -> None:
    long = "480V-" if "533" in drawing else ""
    rails = ", ".join(f'"{long}L{n}"' for n in (1, 2, 3))
    built = build(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        f"L1, L2, L3 = Rail.supply({rails})\n{CROWDED[drawing]}"
    )
    pages = package(built, WAYS[name])
    assert [f.concise() for f in pages.findings if f.code == "page-crowded"] == []
    assert faults(built, pages) == []
    # The cores of a cable stay in one capsule.
    glyphs = [g for page in pages.pages for g in page.placed.grid.glyphs if g.device == "W1"]
    cores = [len([part for part in glyph.parts if part]) for glyph in glyphs]
    assert cores == ([4] if "W1" in CROWDED[drawing] else [])


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize(("breakers", "most"), [(3, 1), (5, 2), (8, 2)])
def test_a_plc_beside_many_breakers_is_drawn_on_few_pages_issue_450(
    breakers: int, most: int, name: str
) -> None:
    """The eight rows of the PLC stand beside the breakers, so the sheet takes *most* pages at most."""
    rows = "\n".join(" " * 20 + f"with wire(LS[{n - 1}].no): sense(K1.x[{n}])" for n in range(1, 9))
    declared = """\
    LS = [LimitSwitch(f"LS{n}") for n in range(1, 9)]
    K1 = C0_10DD2E_D("K1").pin(
        {("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE}
    ).spare("Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH")
"""
    text = JOINED_ROWS.format(breakers=breakers, declared=declared, rows=rows)
    built = build(text.replace(', "Utility"', ""))
    assert built.errors == []
    pages = package(built, WAYS[name])
    codes = {f.code for f in pages.findings}
    assert codes.isdisjoint({"row-not-drawn", "page-crowded", "block-split-between-rows"}), codes
    assert faults(built, pages) == []
    assert len(ladders(pages)) <= most


# In the first sheet, the lamps on page 2.1 wrap in a narrower column than the breakers on page 2.
# In the second one, the tag of MTR2 reaches the earth name of the motor above it.
CUT = {
    "a wider column on the other page": """
with Location("Main"):
    F = [Breaker(f"CB{n}", poles=3) for n in (1, 2)]
    DS1 = Disconnect("DS1")
    PL = [PilotLight(f"PL{n}", "circulation fan east wall boiler house") for n in (1, 2)]
    CB = [Breaker(f"CB{n}", poles=3) for n in range(11, 16)]
    M = [Contactor(f"M{n}").spare("coil") for n in range(1, 6)]
    MTR = [
        Motor(f"MTR{n}", "Main circulation fan east wall boiler").pin(Earth, PE)
        for n in range(1, 6)
    ]
    MTR9 = Motor("MTR9").pin(Earth, PE)
with Sheet("S"):
    for breaker, contactor, motor in zip(CB, M, MTR):
        with power(L1, L2, L3), wire(breaker, contactor): load(motor)
    with power(L1, L2, L3), wire(Or(*F), DS1):
        with power(P, ret=N):
            load(PL[0])
            load(PL[1])
        load(MTR9)
""",
    "motors under each other on the second page": """
with Location("Main"):
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8 = [Breaker(f"CB{n}", poles=3) for n in range(1, 9)]
    MTR1, MTR2, MTR3 = [Motor(f"MTR{n}").pin(Earth, PE) for n in (1, 2, 3)]
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(And(CB1, Or(CB2, CB3, CB8)), CB4), CB5) as Z1:
            with wire(CB6, CB7):
                with power(Z1): load(MTR1)
                load(MTR2)
            load(MTR3)
""",
}


def two_pages(name: str) -> BuiltProject:
    """Return the build of a sheet of `CUT`."""
    return build(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3")\nP, N = Rail.supply("P", "N")\n'
        f'PE = Rail.earth("PE")\n{CUT[name]}'
    )


def ladders(pages: Package) -> list[Placed]:
    """Return each page that draws rows."""
    return [page.placed for page in pages.pages if page.placed.grid.cells]


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize("drawing", CUT)
def test_each_page_of_a_cut_has_the_gaps_that_its_own_texts_need(drawing: str, name: str) -> None:
    built = two_pages(drawing)
    pages = package(built, WAYS[name])
    assert [overlaps(placed) for placed in ladders(pages)] == [[]] * len(ladders(pages))
    assert faults(built, pages) == []
    # The cut measured each page with the same gaps, so each one fits its paper.
    assert "page-too-large" not in {f.code for f in pages.findings}


def test_a_page_after_a_cut_widens_its_own_gaps(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gaps of the whole sheet leave texts on each other on page 2.1, and the rounds there part them.

    The rule of the grid keeps the motors of this sheet clear without the
    rounds, so the test turns it off.
    """
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    built = two_pages("motors under each other on the second page")
    assert [bool(overlaps(put)) for put in ladders(package(built, STYLES["iec"]))] == [False, False]
    monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
    assert [bool(overlaps(put)) for put in ladders(package(built, STYLES["iec"]))] == [False, True]


def test_the_page_names_each_letter_of_a_symbol_that_a_text_stands_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The name of an earth wire stands on the next motor when the gap between the two stays as it is."""
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
    built = out_of_step()
    pages = package(built, STYLES["iec"])
    said = [f.problem for f in pages.findings if f.code == "page-crowded"]
    # The name of the rail stands on both letters, and has one warning. The name of the pin, "PE"
    # too, stands on the ring only.
    (on_b,) = [each for each in said if "in the symbol of B" in each]
    assert '"PE" stands on "M" and "3~" in the symbol of B' in on_b
    assert page_checks.room_faults(built, pages) == []


def test_each_line_of_a_description_that_stands_on_a_symbol_has_its_own_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each warning quotes the line that stands on the letters it names, and not the first line."""
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
    built = out_of_step(end="Main circulation fan, east wall")
    pages = package(built, STYLES["iec"])
    said = [f.problem for f in pages.findings if f.code == "page-crowded"]
    assert [each.partition(", ")[2] for each in said if each.endswith("the symbol of A")] == [
        '"B" stands on the symbol of A',
        '"Main" stands on "M" in the symbol of A',
        '"circulation" stands on "M" and "3~" in the symbol of A',
        '"fan," stands on the symbol of A',
    ]
    assert page_checks.room_faults(built, pages) == []


def spacing(placed: Placed, tag: str) -> list[float]:
    """Return the space between each two lines of the glyph that prints *tag*, in points."""
    index = next(
        at.glyph
        for put in placed.puts
        if isinstance(at := placed.entries[put.entry].at, AtSlot)
        if tag in [text.text for text in put.texts]
    )
    glyph = placed.grid.glyphs[index]
    lines = placed.tracks[glyph.track : glyph.track + glyph.lines]
    return [round(b.at - a.at, 6) for a, b in pairwise(lines)]


def gaps(pages: Package, tag: str) -> list[float]:
    """Return `spacing()` of *tag* on the page that draws its symbol."""
    (found,) = (
        spacing(page.placed, tag)
        for page in pages.pages
        if any(glyph.device == tag for glyph in page.placed.grid.glyphs)
    )
    return found


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("name", WAYS)
def test_a_long_name_spreads_only_the_lines_that_it_stands_between(name: str, along: bool) -> None:
    """A level marking of the last spare stands between the last two lines of the cable, upright.

    The other lines of the cable keep their places. A turned marking reads
    along its own line, and on a level page the marking stands over its own
    line. So neither moves a line.
    """
    style = reading(WAYS[name], pin=along)
    (short,) = package(build(CABLES[SPARES]), style).pages
    (long,) = package(build(CABLES[SPARES].replace('"GN"', '"GREEN/YELLOW"')), style).pages
    before, after = spacing(short.placed, "W1"), spacing(long.placed, "W1")
    assert before[:-1] == after[:-1]
    if name in ("iec", "us-upright") and not along:
        assert after[-1] > before[-1]
    else:
        assert after[-1] == before[-1]


# ── The names at a page cut ───────────────────────────────────────────

LONG_ROWS = {
    "a wire that the build names at two places, seed 361": 2,
    "a wire that the build names at two places, seed 529": 6,
    "a row with no body that does not fit below the rows around it, from Hypothesis": 8,
    "a rail chains past a page that draws it only under names, Hypothesis": 8,
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis": 2,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not "
    "print, Hypothesis": 6,
}
"""Drawings with a row longer than an upright page, and the pages that each takes in the `iec` preset.

Level names at the cuts spread the lines, and a drawing can then take more
pages.
"""

SHAPES: dict[str, str] = {str(case.id): case.values[0] for case in cast(list[Any], shapes._cases())}


def ends_of_cuts(page: Placed) -> list[tuple[int, Text, Text]]:
    """Return the glyph, the name and the reference of each end of a page cut on *page*."""
    texts: dict[int, dict[str, Text]] = {}
    for put in page.puts:
        at = page.entries[put.entry].at
        if isinstance(at, AtSlot) and page.grid.glyphs[at.glyph].kind in CUT_KINDS:
            (text,) = put.texts
            texts.setdefault(at.glyph, {})[at.name] = text
    return [(index, held["rail"], held["refs"]) for index, held in sorted(texts.items())]


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LONG_ROWS)
def test_the_name_and_the_reference_at_a_cut_turn_with_an_upright_line(
    name: str, way: str, along: bool
) -> None:
    """They read from the bottom up where the line runs up or down and the style turns such a name.

    Both then stand past the end of the line and in line with it, with the
    name next to the line. The name at a level line is level on every page.
    """
    style = reading(WAYS[way], rail=along)
    seen: set[tuple[str, float]] = set()
    for page in package(build(SHAPES[name]), style).pages:
        put = page.placed
        for index, text, ref in ends_of_cuts(put):
            glyph = put.grid.glyphs[index]
            (side,) = (put.flow.face(s) for s in put.grid.cells[glyph.track, glyph.column].sides)
            turns = side in ("top", "bottom") and put.flow == UPRIGHT and along
            assert (text.angle, ref.angle) == ((-90, -90) if turns else (0, 0))
            assert ref.text.startswith("(")
            seen.add((side, text.angle))
            if not turns:
                continue
            x, _ = put.middle(glyph.track, glyph.column)
            first, second, mark = fonts.box(text, style), fonts.box(ref, style), put.glyphs[index]
            for box in (first, second):
                assert box.x < x < box.x + box.w
            if side == "top":
                # The line comes from above, so the texts stand under its arrow.
                assert mark.box.y + mark.box.h < first.y < first.y + first.h < second.y
            else:
                assert second.y + second.h < first.y < first.y + first.h < mark.box.y
    if way in ("iec", "us-upright"):
        angle = -90 if along else 0
        assert {("top", angle), ("bottom", angle)} <= seen


@pytest.mark.parametrize("name", LONG_ROWS)
def test_a_cut_moves_no_line_of_an_upright_page(name: str) -> None:
    """The lines of a page stand as far apart as on the whole sheet, and the drawing needs no page for names."""
    pages = package(build(SHAPES[name]), STYLES["iec"]).pages
    assert len(pages) <= LONG_ROWS[name]
    count = 0
    for page in pages:
        tracks, fixed = page.placed.tracks, fixed_tracks(page.placed.grid)
        for t, track in enumerate(page.placed.grid.tracks):
            if fixed[t] and track.pitch:
                count += 1
                assert tracks[t].at - tracks[t - 1].at == pytest.approx(track.pitch)
    assert count or not any(track.kind == "line" for p in pages for track in p.placed.grid.tracks)


# ── Each part of the rule, turned off ─────────────────────────────────


def flat(self: _Placer) -> list[float]:
    """Return the gaps of the tracks as they are."""
    return self.gap


def plain(self: _Placer, index: int) -> Style:
    """Return the style of the page for each symbol."""
    return self.st


def test_the_page_names_two_pin_names_that_have_no_room(monkeypatch: pytest.MonkeyPatch) -> None:
    """The two names of one line of a level box stand on each other, and the page names both."""
    built = build(LONG_NAMES)
    monkeypatch.setattr(_Placer, "_look", plain)
    pages = package(built, STYLES["us"])
    said = [f.problem for f in pages.findings if f.code == "page-crowded"]
    assert 'on page 2, "PERMISSIVESUPPLY" stands on "PERMISSIVEOUT1"' in said
    # It names a text on the ink of its own symbol too, which is the edge of the box here.
    assert 'on page 2, "PERMISSIVEOUT2" stands on the symbol of K1' in said
    assert any("stands outside its box" in each for each in faults(built, pages))


CUSTOM = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through
class Card(Device):
    drawn_as = "block"
    part = "X"
    west = "SUPPLY"
    east = "OUT1 OUT2"
    a = Through("SUPPLY", "OUT1")
    b = Through("SUPPLY", "OUT2")
P, N = Rail.supply("P", "N")
with Location("Main"):
    K1 = Card("K1").pin("SUPPLY", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""


def test_the_page_names_two_texts_of_a_figure_that_have_no_room() -> None:
    """The terminals of a figure stand a fixed distance apart (`Style.figure_pitch`), so a large text has no room."""
    built, style = build(CUSTOM), STYLES["us"]
    large = replace(style, types=replace(style.types, number=Type(30), pin=Type(30)))
    crowds = [
        [f.problem for f in package(built, each).findings if " in the figure of K1, " in f.problem]
        for each in (style, large)
    ]
    assert crowds[0] == []
    assert 'on page 3, in the figure of K1, "OUT1" stands on "OUT2"' in crowds[1]


@pytest.mark.parametrize("name", STYLES)
def test_a_group_of_terminals_prints_its_strip_once_where_the_style_splits_the_two(
    name: str,
) -> None:
    """The strip stands at the first line, and the lines keep the gap of the style.

    A terminal of another strip prints its own, and so does the one after it.
    """
    style = STYLES[name]
    splits = style.labels.terminals == "split"
    for group, split, joined in (
        ("TB[7, 8, 9]", "TB 7 8 9", "TB-7 TB-8 TB-9"),
        ("(TB[7], TC[8], TB[9])", "TB 7 TC 8 TB 9", "TB-7 TC-8 TB-9"),
    ):
        built = build(GROUP.format(group=group))
        (page,) = package(built, style).pages
        put = page.placed
        said = [
            text.text
            for each in put.puts
            if isinstance(at := put.entries[each.entry].at, AtSlot)
            and at.name in ("strip", "screw")
            for text in each.texts
        ]
        assert said == (split if splits else joined).split()
        if "TC" not in split:
            assert spacing(put, "MTR1") == [style.line_gap] * 2


GROUP = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    TB = Strip("TB", T=Terminals(9))
    TC = Strip("TC", T=Terminals(9))
with Location("Field"):
    MTR1 = Motor("MTR1")
with Sheet("One"):
    with power(L1, L2, L3):
        with wire(CB1):
            with wire({group}): load(MTR1)
"""


@pytest.mark.parametrize("part", ["the gaps", "the boxes", "the chevrons"])
def test_the_rules_find_a_placement_that_gives_no_room(
    part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    style = STYLES["iec"]
    # Centered ZIPLink pin names fit even in an unexpanded box. Use
    # names that actually need the extra width to exercise that check.
    built = build({"the gaps": CABLES[LONG_SPARE], "the boxes": LONG_NAMES}.get(part, PLUGS))
    assert faults(built, package(built, style)) == []
    match part:
        case "the gaps":
            monkeypatch.setattr(_Placer, "_gaps", flat)
            monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
        case "the boxes":
            monkeypatch.setattr(_Placer, "_look", plain)
        case _:
            monkeypatch.setattr(labels, "_descent", lambda name, style: 0.0)
            forget()
    try:
        assert faults(built, package(built, style))
    finally:
        monkeypatch.undo()
        forget()


TWO_SHEETS = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    L1, L2 = Rail.supply("L1", "L2", volts="480vac")
    T1 = Transformer("T1", "Field control power", primary="480vac", secondary="120vac")
    X, Y = T1.x1("120V"), T1.x2("0V")
    LT1, LT2 = PilotLight("LT1"), PilotLight("LT2")
with Sheet("Power"):
    with power(L1, L2): load(T1)
with Sheet("Running"):
    with power(X, ret=Y): load(LT1)
with Sheet("Stopped"):
    with power(X, ret=Y): load(LT2)
"""


@pytest.mark.parametrize("way", WAYS)
def test_a_description_takes_the_room_that_the_lists_beside_it_leave(way: str) -> None:
    """The names X1 and X2 of T1 have a list of two references each, which first stand in two lines."""
    texts = [
        [text.text for text in put.texts]
        for page in package(build(TWO_SHEETS), WAYS[way]).pages
        for put in page.placed.puts
    ]
    assert ["Field control power"] in texts


def forget() -> None:
    """Drop the symbols that were drawn with other rules for the labels."""
    symbols.symbol.cache_clear()
    symbols.spread.cache_clear()
