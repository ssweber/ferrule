"""Each text of a page has room, and the page reports each one that has none.

The first tests are one rule for each fault, over the composed drawings in
each style of `STYLES`. `page_checks.room_faults()` reads the pages, and
not the sizes that the placement worked out. The tests after them turn off
one part of the placement and check that the rules find the fault.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise
from typing import Any, cast

import page_checks
import pytest
import test_shapes as shapes
from anchored import astray
from crossed import cross, usual
from test_cable_drawing import DRAWINGS as CABLES
from test_cable_drawing import GOOD, PANEL, PLUGS, WIRED
from text_room import near_texts
from ways import STYLES, WAYS, reading

import ferrule
from ferrule import figures, fonts, labels, symbols
from ferrule.built import BuiltProject
from ferrule.flow import UPRIGHT
from ferrule.grid.cells import CUT_KINDS, fixed_tracks
from ferrule.grid.compose import _Composer
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, package
from ferrule.grid.place import Placed, _Placer, overlaps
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

# A single rail name of a nested block stands beside lines of another row (#533).
ONE_RAIL_NAME = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("480V-L1", "480V-L2", "480V-L3")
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
def test_each_text_of_a_composed_drawing_has_room(text: str, name: str) -> None:
    built = build(text)
    assert faults(built, package(built, STYLES[name])) == []


@pytest.mark.parametrize("name", STYLES)
def test_a_single_rail_name_stands_clear_of_lines(name: str) -> None:
    built = build(ONE_RAIL_NAME)
    pages = package(built, STYLES[name])
    assert faults(built, pages) == []
    assert [f.problem for f in pages.findings if f.code == "page-crowded"] == []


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


def test_the_second_of_two_symbols_starts_after_the_last_line_of_the_part_beside_them() -> None:
    """CB3 starts after the last line of A, beside B. No symbol starts between two lines there."""
    (page,) = (p for p in package(out_of_step(), STYLES["iec"]).pages if p.placed.grid.cells)
    tracks = {g.text: (g.track, g.track + g.lines - 1) for g in page.placed.grid.glyphs if g.device}
    assert tracks["CB3"][0] == tracks["B"][0] == tracks["A"][1] + 1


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
        "with wire(LS[{n} - 1]): sense(K1.x[{n}])",
    ),
    "a box before lamps": (
        LAMPS + '    K1 = Outputs("K1").pin("V1", P)',
        "with wire(K1.y[{n}]): load(PL[{n} - 1])",
    ),
    "a card after switches": (
        SWITCHES + CPU.replace('"Y5"', '"Y1", "Y2", "Y3", "Y4", "Y5"'),
        "with wire(LS[{n} - 1]): sense(K1.x[{n}])",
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
    """The box of a PLC and the capsule of a cable never split. They start further down as a whole."""
    declared, row = JOINED[kind]
    rows = "\n".join(" " * 20 + row.format(n=n) for n in range(1, 5))
    built = build(JOINED_ROWS.format(breakers=breakers, declared=declared, rows=rows))
    assert [f for f in built.findings if f.level == "error"] == []
    pages = package(built, WAYS[name])
    assert pages.findings == ()
    assert faults(built, pages) == []
    (page,) = (page for page in pages.pages if page.placed.grid.cells)
    glyphs = [g for g in page.placed.grid.glyphs if g.device in ("K1", "W1")]
    assert [len(glyph.parts) for glyph in glyphs] == [4]


@pytest.mark.parametrize("name", WAYS)
def test_a_capsule_in_the_row_of_the_part_beside_it_stays_and_the_page_says_so(name: str) -> None:
    """The motor would move along with the capsule. So nothing moves, and the walk ends."""
    branches = ", ".join(f"And(TB[{n}], W1[{n}], PS{n})" for n in range(1, 5))
    switches = "".join(f'    PS{n} = LimitSwitch("PS{n}")\n' for n in range(1, 5))
    built = build(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3")\n'
        'P, N = Rail.supply("P", "N")\n'
        'PE = Rail.earth("PE")\n'
        'with Location("Main") as MAIN:\n'
        '    TB = Strip("TB", T=Terminals(4))\n'
        '    LS1 = LimitSwitch("LS1")\n'
        '    M1 = Motor("M1").pin(Earth, PE)\n'
        '    PL1 = PilotLight("PL1")\n'
        f'with Location("Field") as FIELD:\n{switches}'
        'W1 = Cable("W1", cores=4, ends=(MAIN, FIELD))\n'
        'with Sheet("S"):\n'
        "    with power(P, ret=N):\n"
        f"        with wire(Or({branches})):\n"
        "            with wire(LS1):\n"
        "                with power(L1, L2, L3): load(M1)\n"
        "                load(PL1)\n"
    )
    assert built.errors == []
    pages = package(built, WAYS[name])
    assert {f.code for f in pages.findings} == {"page-crowded"}
    glyphs = [g for page in pages.pages for g in page.placed.grid.glyphs if g.device == "W1"]
    assert [len(glyph.parts) for glyph in glyphs] == [4]


def test_the_page_names_the_letter_of_a_symbol_that_a_text_stands_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The name of an earth wire stands on the next motor when the two meet."""
    monkeypatch.setattr(_Composer, "_meets", lambda *_: {})
    built = out_of_step()
    pages = package(built, STYLES["iec"])
    said = [f.problem for f in pages.findings if f.code == "page-crowded"]
    assert any('"PE" stands on "M" in the symbol of B' in each for each in said)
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
    "a wire that the build names at two places, seed 361": 4,
    # The cut picks breaks that make 9 pages here, where 6 are possible (#498).
    "a wire that the build names at two places, seed 529": 9,
    "a row with no body that does not fit below the rows around it, from Hypothesis": 8,
    "a rail chains past a page that draws it only under names, Hypothesis": 8,
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis": 4,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not "
    "print, Hypothesis": 8,
}
"""Drawings with a row longer than an upright page, and the pages that each takes in the `iec` preset.

Level names at the cuts spread the lines, and each drawing then took at
least two pages more.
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
    """The two names of one line of a level box are no fixed space apart, and the page names them too."""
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
    assert 'on page 2, in the figure of K1, "OUT1" stands on "OUT2"' in crowds[1]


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


def forget() -> None:
    """Drop the symbols that were drawn with other rules for the labels."""
    symbols.symbol.cache_clear()
    symbols.spread.cache_clear()
