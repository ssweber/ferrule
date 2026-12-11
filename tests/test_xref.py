"""The cross-references that the ladder sheets print (design §5, decisions #155).

`oracle.reference_problems()` reads where each part and each arrow is
drawn, and checks that each reference names a zone where its target is.
`test_shapes.check()` runs it on every drawing that it lays out.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import oracle
import pytest
from test_build import TUMBLER, build_text

import ferrule
import ferrule.layout as layout_module
from ferrule import fonts, xref
from ferrule.built import BuiltProject
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import draw, package
from ferrule.layout import Placements, layout
from ferrule.rungs import Rungs
from ferrule.scene import Group, Text
from ferrule.style import IEC, PRESETS, Style
from ferrule.xref import NOT_DRAWN, SPARE

# The references that these tests read are by zone, as the Tumbler PDF prints them.
ZONES = Style(border=IEC)
"""The border of the iec preset, with no look: the sizes that the layout was made for."""


def refs(placements: Placements) -> dict[tuple[int, str], list[tuple[str | None, str]]]:
    """Return the lines under each part, by its sheet and name, as (contact, text)."""
    return {
        (plan.number, place.name): [(r.contact, r.text) for r in place.refs]
        for plan in placements.sheets
        for place in plan.parts
        if place.refs
    }


def after(placements: Placements) -> dict[tuple[int, str | None], str]:
    """Return the references after each name at an arrow, by its sheet and point."""
    return {
        (plan.number, label.point): label.text
        for plan in placements.sheets
        for label in plan.labels
        if label.role == "xref"
    }


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Placements]:
    built = ferrule.build(ferrule.record(TUMBLER))
    return built, layout(built, ZONES)


def test_every_reference_of_tumbler_names_a_zone_where_its_target_is_drawn(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    assert oracle.reference_problems(built, placements, ZONES) == []


def test_tumbler_prints_these_references(tumbler: tuple[BuiltProject, Placements]) -> None:
    _, placements = tumbler
    assert refs(placements) == {
        # Sheet 2: each contactor's poles name its coil, and each overload's poles its trip.
        (2, "C1.poles"): [(None, "(6-B-6)")],
        (2, "OL1.poles"): [("nc", "(6-B-3)")],
        (2, "C2.poles"): [(None, "(6-C-6)")],
        (2, "OL2.poles"): [("nc", "(6-C-3)")],
        # The blower motor's windings move its speed switch on sheet 8.
        (2, "MTR2.windings"): [("no", "(8-C-4)")],
        (4, "R4.contact"): [(None, "(8-B-7)")],
        (4, "C1.aux"): [(None, "(6-B-6)")],
        (4, "C2.aux"): [(None, "(6-C-6)")],
        # R5-8: coil n moves channel n (the RS4N-DE internal wiring, decisions #155).
        (4, "R5-8.coil[1]"): [("no", "(6-B-2)")],
        (4, "R5-8.coil[2]"): [("no", "(6-C-2)")],
        (4, "R5-8.coil[3]"): [("no", "(6-D-2)")],
        (4, "R5-8.coil[4]"): [("no", "(6-E-2)")],
        (6, "R5-8.ch[1]"): [(None, "(4-G-7)")],
        (6, "R5-8.ch[2]"): [(None, "(4-H-7)")],
        (6, "R5-8.ch[3]"): [(None, "(4-I-7)")],
        (6, "R5-8.ch[4]"): [(None, "(4-J-7)")],
        (6, "OL1.trip"): [(None, "(2-B-3)")],
        (6, "OL2.trip"): [(None, "(2-D-3)")],
        # A contactor's coil names its poles on sheet 2 and its aux contact on sheet 4.
        (6, "C1.coil"): [("no", "(2-B-2)"), ("no", "(4-E-2)")],
        (6, "C2.coil"): [("no", "(2-D-2)"), ("no", "(4-F-2)")],
        (8, "R4.coil"): [("no", "(4-C-2)")],
        (8, "MTR2.speed"): [(None, "(2-D-7)")],
        # A box of a device drawn as a block names the first of its terminals on the device's
        # figure (decisions #158). The PLC1 boxes of sheet 4 are slices, which
        # tests/test_figures.py reads.
        (2, "PWS1.input"): [(None, "(2-A-13)")],
        (5, "AI2.tc[1]"): [(None, "(5-A-13)")],
        (7, "HMI1.power"): [(None, "(7-A-14)")],
    }
    # CALL_HEAT goes from sheet 6 to sheet 8, and HORN from sheet 6 to sheet 7.
    assert after(placements) == {
        (6, "R5-8:11"): "(8-A-1)",
        (6, "R5-8:12"): "(7-C-1)",
        (7, "R5-8:12"): "(6-E-6)",
        (8, "R5-8:11"): "(6-D-6)",
    }


def text_of(group: Group) -> list[str]:
    return [t.text for t in group.items if isinstance(t, Text)]


def test_the_sheet_draws_each_line_under_its_part(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, _ = tumbler
    found = package(built, ZONES)
    page = found.page("6")
    put = page.placed
    (coil,) = [i for i, g in enumerate(put.grid.glyphs) if (g.device, g.part) == ("C1", "coil")]
    lines = [
        entry.text
        for entry in (put.entries[each.entry] for each in put.puts)
        if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.at.glyph == coil
    ]
    # Each line names the zone of the middle of a part that the coil moves, where a page
    # draws it: the poles on sheet 2 and the auxiliary contact on sheet 4.
    (c1,) = [d for d in built.devices if d.tag == "C1"]
    zones = []
    for part in c1.moves["coil"]:
        for other in found.pages:
            held = other.placed
            for index, glyph in enumerate(held.grid.glyphs):
                if (glyph.device, glyph.part) == ("C1", part):
                    box = held.glyphs[index].box
                    spot = xref.Spot(other.label, box.x + box.w / 2, box.y + box.h / 2)
                    zones.append(xref.cite(spot, ZONES))
    assert len(zones) == 2
    assert lines == zones
    # The group of the coil holds its texts in groups of their own, its references last.
    (coil,) = [g for g in nested(draw(built, page, ZONES).items) if ("part", "C1.coil") in g.data]
    texts = [t.text for g in nested(coil.items) for t in g.items if isinstance(t, Text)]
    assert texts[-2:] == lines


def nested(items: tuple[object, ...]) -> list[Group]:
    """Return every group of *items*, groups inside groups included."""
    found: list[Group] = []
    for item in items:
        if isinstance(item, Group):
            found.append(item)
            found += nested(item.items)
    return found


RELAYS = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Relays")
P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").unused("contact")

with Sheet("Coils"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
    with power(P, ret=N1):
        with wire(LS2): load(R2)

with Sheet("Contacts"):
    with power(P, ret=N1):
        with wire(R1.contact): load(R2)
"""


def test_a_contact_that_no_row_names_reads_spare(tmp_path: Path) -> None:
    built = build_text(tmp_path, RELAYS, "panel.py")[1]
    placements = layout(built)
    found = refs(placements)
    # The package's first sheet is the cover, so "Coils" is sheet 2 and "Contacts" sheet 3.
    assert found[2, "R2.coil"] == [(None, SPARE)]
    assert found[3, "R2.coil"] == [(None, SPARE)]
    assert oracle.reference_problems(built, placements) == []


def stop_part(monkeypatch: pytest.MonkeyPatch, device: str, part: str) -> None:
    """Make the layout raise `NoPlace` for a sheet that draws *part* of *device*."""
    from ferrule.graph import NoPlace

    real = layout_module._Xs

    def xs(
        built: BuiltProject,
        found: Rungs,
        ys: list[float],
        style: Style,
        wide: float = 0.0,
        last: float | None = None,
    ) -> object:
        for g in found.glyphs:
            if g.ref is not None and (g.ref.device, g.ref.part) == (device, part):
                raise NoPlace(f"injected at {device}.{part}")
        return real(built, found, ys, style, wide, last)

    monkeypatch.setattr(layout_module, "_Xs", xs)


def test_a_part_in_a_block_set_aside_reads_not_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, RELAYS, "panel.py")[1]
    stop_part(monkeypatch, "R1", "coil")
    placements = layout(built)
    assert placements.sheet(2).asides
    # The contact keeps its line, and the line says that its coil is not drawn.
    assert refs(placements)[3, "R1.contact"] == [(None, NOT_DRAWN)]
    assert oracle.reference_problems(built, placements) == []


def test_a_contact_in_a_block_set_aside_reads_not_drawn_under_its_coil(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, RELAYS, "panel.py")[1]
    stop_part(monkeypatch, "R1", "contact")
    placements = layout(built)
    assert placements.sheet(3).asides
    assert refs(placements)[2, "R1.coil"] == [("no", NOT_DRAWN)]


BLOCK = """\
from ferrule import *
from ferrule.hardware.generic import AuxBlock, Contactor, ControlRelay

MAIN = Location("Main")
DC_24V, DC_0V = Rail("DC_24V"), Rail("DC_0V")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, DC_0V).unused("1", "2")
    M1 = (Contactor("M1", "Pump", aux="NO", fitted=[AuxBlock("AUX1")])
          .pin(Return, DC_0V).unused("1L1", "3L2", "5L3", "2T1", "4T2", "6T3", "aux[1]"))
with Sheet("S"):
    with power(DC_24V):
        with wire(M1.aux[2]("7")): load(R1)
        load(M1)
"""


def test_the_contact_of_an_aux_block_is_drawn_and_cited_as_its_hosts(tmp_path: Path) -> None:
    built = build_text(tmp_path, BLOCK, "panel.py")[1]
    assert built.findings == []
    m1 = next(d for d in built.devices if d.tag == "M1")
    assert ("aux[2]", ("54", "53", "61", "62")) in [(p.name, p.pins) for p in m1.parts]
    # The coil moves the aux family, so it moves the block's contact too.
    assert m1.moves == {"coil": ("poles", "aux", "aux[2]")}
    placements = layout(built)
    names = [place.name for plan in placements.sheets for place in plan.parts]
    assert "M1.aux[2]" in names
    assert not any(name.startswith("AUX1") for name in names)
    # The poles and the built-in aux are spare. The block's contact is drawn.
    (sheet,) = {plan.number for plan in placements.sheets}
    coil = refs(placements)[sheet, "M1.coil"]
    assert [contact for contact, _ in coil] == [None, None, "no"]
    assert [text for _, text in coil[:2]] == [SPARE, SPARE]
    assert coil[2][1].startswith(f"({sheet}-")
    # The block's contact cites the zone of its host's coil.
    ((contact, text),) = refs(placements)[sheet, "M1.aux[2]"]
    assert contact is None
    assert text.startswith(f"({sheet}-")
    assert oracle.reference_problems(built, placements) == []


def test_a_contact_whose_coil_no_row_draws_reads_not_drawn(tmp_path: Path) -> None:
    text = RELAYS.replace('R1 = ControlRelay("R1")', 'R1 = ControlRelay("R1").unused("A1", "A2")')
    text = text.replace("    with power(P, ret=N1):\n        with wire(LS1): load(R1)\n", "")
    text = text.replace('    LS1 = LimitSwitch("LS1")\n', "")
    built = build_text(tmp_path, text, "panel.py")[1]
    placements = layout(built)
    assert refs(placements)[3, "R1.contact"] == [(None, NOT_DRAWN)]
    assert oracle.reference_problems(built, placements) == []


ARROWS = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Arrows")
P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")

with Sheet("One"):
    with power(P, ret=N1):
        with wire(LS1) as GO:
            load(R1)

with Sheet("Two"):
    with power(GO, ret=N1):
        with wire(LS2): load(R2)
"""


def test_a_row_with_a_body_whose_point_goes_on_elsewhere_gets_arrows_with_references(
    tmp_path: Path,
) -> None:
    built = build_text(tmp_path, ARROWS, "panel.py")[1]
    placements = layout(built)
    (to,) = [m for m in placements.sheet(2).marks if m.kind == "to"]
    (come,) = [m for m in placements.sheet(3).marks if m.kind == "from"]
    assert to.point == come.point
    texts = after(placements)
    assert texts[2, to.point].startswith("(3-")
    assert texts[3, come.point].startswith("(2-")
    assert oracle.reference_problems(built, placements) == []


TWIN = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import Horn, LimitSwitch
from ferrule.parts import Contact, Load

class Twin(Device):
    one = Load("A1", Return("A2"), symbol="coil")
    two = Load("B1", Return("B2"), symbol="coil")
    first = Contact(no=("1", "2"))
    second = Contact(no=("3", "4"))
{moves}
Project("Twin")
P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    K1 = Twin("K1")
    AS1 = Horn("AS1")

with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1): load(K1.one)
        with wire(K1.first): load(K1.two)
        with wire(K1.second): load(AS1)
"""


def test_a_device_with_two_coils_and_no_moves_prints_no_references(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWIN.replace("{moves}", ""), "panel.py")[1]
    assert {d.tag: d.moves for d in built.devices}["K1"] == {}
    assert refs(layout(built)) == {}


def test_a_device_with_two_coils_prints_the_pairs_that_its_type_states(tmp_path: Path) -> None:
    moves = '    moves = {"one": ("first",), "two": ("second",)}\n'
    built = build_text(tmp_path, TWIN.replace("{moves}", moves), "panel.py")[1]
    placements = layout(built)
    found = refs(placements)
    assert [c for c, _ in found[2, "K1.one"]] == ["no"]
    assert [c for c, _ in found[2, "K1.two"]] == ["no"]
    assert [c for c, _ in found[2, "K1.first"]] == [None]
    assert [c for c, _ in found[2, "K1.second"]] == [None]
    assert oracle.reference_problems(built, placements) == []


def test_moves_that_name_a_part_the_type_lacks_is_a_type_error(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"three": ("first",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TypeError, match="Twin.moves: the type has no part 'three'"):
        ferrule.record(path)


def test_relay_module_coil_n_moves_channel_n() -> None:
    from ferrule.hardware.generic import RelayModule

    assert RelayModule.moves == {f"coil[{n}]": (f"ch[{n}]",) for n in range(1, 5)}


def test_two_parts_that_move_one_part_is_a_type_error(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"one": ("first",), "two": ("first",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TypeError, match="'one' and 'two' both move 'first'"):
        ferrule.record(path)


def test_a_misspelt_moved_part_is_a_type_error(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"one": ("frist",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TypeError, match="Twin.moves: the type has no part 'frist' for 'one'"):
        ferrule.record(path)


# Every shipped type that sets `moves`, declared with every option that builds a part.
SHIPPED = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Main"):
    OL1 = Overload("OL1")
    C1 = Contactor("C1", aux="NO")
    C2 = Contactor("C2", aux="NC")
    R1 = ControlRelay("R1")
    MTR1 = Motor("MTR1", speed_switch="NO")
    R5 = RelayModule("R5", part="RS4N-DE")
"""


def test_each_part_that_a_shipped_type_moves_exists_with_its_options_on(tmp_path: Path) -> None:
    import ferrule.hardware.automationdirect as automationdirect
    import ferrule.hardware.generic as generic
    from ferrule.device import Device

    path = tmp_path / "panel.py"
    path.write_text(SHIPPED, encoding="utf-8")
    project = ferrule.record(path)
    recorded = {rec.type: rec for rec in project.devices}
    for module in (generic, automationdirect):
        for kind in vars(module).values():
            if isinstance(kind, type) and issubclass(kind, Device) and kind.moves:
                assert kind.__name__ in recorded, f"declare {kind.__name__} in SHIPPED"
    for rec in project.devices:
        kind = getattr(generic, rec.type)
        assert rec.moves == {mover: tuple(moved) for mover, moved in kind.moves.items()}


def test_the_widest_line_of_references_fits_between_two_parts_of_a_row() -> None:
    # A part in the middle of a row has no room of its own for its references. Its lines
    # stand in the middle of the symbol, so two neighbours share the pitch between them: the
    # narrowest symbol of a part and a lead (decisions #155). The widest line names a sheet
    # of four digits, such as 9999 or the extra page 999.9 (decisions #156), and starts with a
    # small contact. Each digit of those sheets is the widest digit.
    from ferrule import fonts, symbols, xref
    from ferrule.style import STYLE

    narrowest = min(symbols.symbol(name).width for name in symbols.NAMES if name != "terminal")
    digit = max("0123456789", key=lambda d: fonts.text_width(d, "xref", STYLE))
    sheets = [digit * 4] + [digit * k + "." + digit * (4 - k) for k in (1, 2, 3)]
    line = xref.line_width(xref.widest(sheets))
    assert line + STYLE.text_gap <= STYLE.lead + narrowest


PINNED = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Pinned")
P, N1, Q = Rail("P"), Rail("N1"), Rail("Q")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").pin("1", P).pin("2", Q)
    R2 = ControlRelay("R2").unused("contact")

with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
    with power(Q, ret=N1): load(R2)
"""


def test_a_contact_that_pin_wires_and_no_row_draws_reads_not_drawn(tmp_path: Path) -> None:
    built = build_text(tmp_path, PINNED, "panel.py")[1]
    assert not [f for f in built.findings if f.level == "error"]
    placements = layout(built)
    found = refs(placements)
    # The contact joins P to Q, so it is not free. Only R2's unused contact is spare.
    assert found[2, "R1.coil"] == [(None, NOT_DRAWN)]
    assert found[2, "R2.coil"] == [(None, SPARE)]
    assert oracle.reference_problems(built, placements) == []


def test_an_arrow_at_a_page_break_names_only_the_other_side_of_its_break() -> None:
    # A rail that two breaks split has an arrow down on 4 and on 4.1, and an arrow on 4.1 and on
    # 4.2 where it starts again. Each arrow names the other side of its own break (decisions #157).
    rail = frozenset({"PWS1:+"})
    down_4 = xref.End("to", rail, xref.Spot("4", 100, 600), "4")
    top_41 = xref.End("from", rail, xref.Spot("4.1", 100, 62), "4")
    down_41 = xref.End("to", rail, xref.Spot("4.1", 100, 600), "4.1")
    top_42 = xref.End("from", rail, xref.Spot("4.2", 100, 62), "4.1")
    # An arrow to another sheet on the same point names no arrow of a break.
    sheet = xref.End("to", rail, xref.Spot("6", 100, 300))
    ends = [down_4, top_41, down_41, top_42, sheet]
    assert xref.arrow_text(top_41, ends, xref.expected(top_41, ends)) == xref.cite(
        xref.Spot("4", 100, 600)
    )
    assert xref.arrow_text(down_41, ends, xref.expected(down_41, ends)) == xref.cite(
        xref.Spot("4.2", 100, 62)
    )
    assert xref.arrow_text(sheet, ends, xref.expected(sheet, ends)) is None
    assert not xref.matches(down_4, top_42)


@pytest.mark.parametrize(
    "style",
    [
        PRESETS["us"],
        PRESETS["iec"],
        replace(PRESETS["us"], zone_rows=("A", "W", "I"), zone_columns=12),
        replace(PRESETS["us"], zone_rows=(), zone_columns=3),
        replace(PRESETS["us"], page_height=100 * PRESETS["us"].page_height),
    ],
    ids=["us", "iec", "odd-rows", "no-rows", "tall"],
)
def test_widest_equals_the_widest_of_every_reference(style: Style) -> None:
    # widest() measures only the reference made of the widest parts, which is exact while a
    # text's width is the sum of its characters' widths. Measure every reference to check.
    sheets = ["1", "2", "4.1", "10", "W"]
    every = [
        f"({s}-{r}-{c})"
        for s in sheets
        for r in style.zone_rows
        for c in range(1, style.zone_columns + 1)
    ] + [f"({s}-{n:02d})" for s in sheets for n in range(1, xref.line(style.page_height, style))]
    assert xref.widest(sheets, style) == max(fonts.text_width(t, "xref", style) for t in every)
