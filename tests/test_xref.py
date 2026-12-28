"""The cross-references that the ladder sheets print.

`named()` reads where each part and each arrow is drawn on the pages
of a package (`references_of()` of tests/test_page.py), and checks that
each reference names a place where its target is drawn.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from page_checks import references_of, unnamed_references
from refused import class_mistake
from test_build import TUMBLER, build_text
from ways import sized

import ferrule
from ferrule import fonts, xref
from ferrule.built import BuiltProject
from ferrule.grid.layers import AtList, AtSlot
from ferrule.grid.page import Package, draw, package
from ferrule.grid.refs import PART_KINDS, end
from ferrule.ids import PinId
from ferrule.scene import Group, Text
from ferrule.style import PRESETS, STYLE, Style
from ferrule.xref import NOT_DRAWN

# The references that these tests read are by zone, as the Tumbler PDF prints them.
ZONES = Style(border="zones")
"""The border of the iec preset, with no look."""


def refs(found: Package) -> dict[tuple[int, str], list[tuple[str | None, str]]]:
    """Return the references of each part, by its sheet and name, as (contact, text).

    A coil has one for each contact of its list that a page draws. A span, the box of several parts of a block device, is left out.
    tests/test_figures.py and tests/test_ladder.py read the spans.
    """
    out: dict[tuple[int, str], list[tuple[str | None, str]]] = {}
    for page in found.pages:
        put = page.placed
        for each in put.puts:
            entry = put.entries[each.entry]
            if entry.layer != "references" or not entry.text:
                continue
            assert isinstance(entry.at, AtSlot | AtList)
            glyph = put.grid.glyphs[entry.at.glyph]
            if glyph.kind not in PART_KINDS or glyph.device is None or glyph.parts:
                continue
            contact = entry.mark if entry.mark in ("no", "nc") else None
            if entry.contact is not None:
                contact = "nc" if entry.contact.nc else "no"
            out.setdefault((page.number, f"{glyph.device}.{glyph.part}"), []).append(
                (contact, entry.text)
            )
    return out


def after(found: Package) -> dict[tuple[int, str], str]:
    """Return the references after each arrow, by its sheet and the text of its point."""
    out: dict[tuple[int, str], str] = {}
    for page in found.pages:
        put = page.placed
        for each in put.puts:
            entry = put.entries[each.entry]
            if entry.layer != "references" or not entry.text or not isinstance(entry.at, AtSlot):
                continue
            arrow = end(put.grid, entry.at.glyph)
            if put.grid.glyphs[entry.at.glyph].kind in PART_KINDS or arrow is None:
                continue
            for point in arrow.points:
                out[page.number, str(point)] = entry.text
    return out


def printed_words(found: Package) -> set[str]:
    """Return the text of each entry that the pages of *found* print."""
    return {
        put.entries[p.entry].text for page in found.pages for put in [page.placed] for p in put.puts
    }


def arrows(found: Package, number: int, side: str) -> list[str]:
    """Return the text of the point of each arrow on side *side* of sheet *number*."""
    return [
        str(point)
        for page in found.pages
        if page.number == number
        for index in range(len(page.placed.grid.glyphs))
        if (arrow := end(page.placed.grid, index)) is not None and arrow.side == side
        for point in arrow.points
    ]


def named(built: BuiltProject, found: Package, style: Style = STYLE) -> None:
    """Assert that *found* prints references, and that each names a place where its target is drawn."""
    under, _ = references_of(built, found, style)
    assert under
    assert unnamed_references(built, found, style) == []


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Package]:
    built = ferrule.build(ferrule.record(TUMBLER))
    return built, package(built, ZONES)


def test_every_reference_of_tumbler_names_a_zone_where_its_target_is_drawn(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    named(built, found, ZONES)


def test_tumbler_prints_these_references(tumbler: tuple[BuiltProject, Package]) -> None:
    _, found = tumbler
    # These zones are copies of the grid's own output, not values read from the PDF. They are
    # where the pages of the grid draw each part. The Tumbler PDF prints its references by
    # zone too, at the places that its own sheets draw the parts.
    assert refs(found) == {
        # Sheet 2: each contactor's poles name its coil, and each overload's poles its trip.
        (2, "C1.poles"): [(None, "(6-B-6)")],
        (2, "OL1.poles"): [("nc", "(6-B-3)")],
        (2, "C2.poles"): [(None, "(6-C-6)")],
        (2, "OL2.poles"): [("nc", "(6-C-3)")],
        # The blower motor's windings move its speed switch on sheet 8.
        (2, "MTR2.windings"): [("no", "(8-C-4)")],
        (4, "R4.contact"): [(None, "(8-B-8)")],
        (4, "C1.aux[5]"): [(None, "(6-B-6)")],
        (4, "C2.aux[5]"): [(None, "(6-C-6)")],
        # R5-8: coil n moves channel n (the RS4N-DE internal wiring).
        (4, "R5-8.coil[1]"): [("no", "(6-B-2)")],
        (4, "R5-8.coil[2]"): [("no", "(6-C-2)")],
        (4, "R5-8.coil[3]"): [("no", "(6-C-2)")],
        (4, "R5-8.coil[4]"): [("no", "(6-E-2)")],
        (6, "R5-8.ch[1]"): [(None, "(4-G-7)")],
        (6, "R5-8.ch[2]"): [(None, "(4-G-7)")],
        (6, "R5-8.ch[3]"): [(None, "(4-H-7)")],
        (6, "R5-8.ch[4]"): [(None, "(4-H-7)")],
        (6, "OL1.trip"): [(None, "(2-B-3)")],
        (6, "OL2.trip"): [(None, "(2-C-3)")],
        # A contactor's coil names each of its three poles on sheet 2 and its aux contact on
        # sheet 4.
        (6, "C1.coil"): [("no", "(2-B-2)")] * 3 + [("no", "(4-E-2)")],
        (6, "C2.coil"): [("no", "(2-C-2)")] * 3 + [("no", "(4-F-2)")],
        (8, "R4.coil"): [("no", "(4-C-2)")],
        (8, "MTR2.speed"): [(None, "(2-C-7)")],
        # A box of a device drawn as a block names the first of its terminals on the device's
        # figure.
        (2, "PWS1.input"): [(None, "(2-A-13)")],
        (5, "AI2.tc[1]"): [(None, "(5-A-13)")],
        (7, "HMI1.power"): [(None, "(7-A-14)")],
    }
    # CALL_HEAT goes from sheet 6 to sheet 8, and HORN from sheet 6 to sheet 7. The secondary of
    # T1 goes from sheet 2 to the rails of sheet 6 and of sheet 8.
    assert after(found) == {
        (2, "T1:X1-1"): "(6-A-1)",
        (2, "T1:24v-3"): "(6-A-8) (8-A-8) (8-D-8)",
        (6, "T1:X1-1"): "(2-E-8)",
        (6, "T1:24v-3"): "(2-E-8)",
        (8, "T1:24v-3"): "(2-E-8)",
        (6, "R5-8:11"): "(8-A-1)",
        (6, "R5-8:12"): "(7-B-1)",
        (7, "R5-8:12"): "(6-E-6)",
        (8, "R5-8:11"): "(6-C-6)",
    }


def text_of(group: Group) -> list[str]:
    return [t.text for t in group.items if isinstance(t, Text)]


def test_the_list_of_a_coil_names_the_place_of_each_contact(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    page = found.page("6")
    put = page.placed
    (coil,) = [i for i, g in enumerate(put.grid.glyphs) if (g.device, g.part) == ("C1", "coil")]
    lines = [
        entry.text
        for entry in (put.entries[each.entry] for each in put.puts)
        if entry.layer == "references" and isinstance(entry.at, AtList) and entry.at.glyph == coil
    ]
    # Each line names the zone of the middle of a part that the coil moves, where a page
    # draws it: the poles on sheet 2 and the auxiliary contact on sheet 4. No row uses 61-62.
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
    poles, aux = zones
    assert lines == [poles, poles, poles, aux, ""]
    # The group of the coil holds its texts in groups of their own, its references last.
    (coil,) = [g for g in nested(draw(built, page).items) if ("part", "C1.coil") in g.data]
    texts = [t.text for g in nested(coil.items) for t in g.items if isinstance(t, Text)]
    listed = [("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3")]
    assert texts[-14:] == [
        *(text for pins in listed for text in (*pins, poles)),
        *("54", "53", aux),
        *("61", "62"),
    ]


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
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")

with Sheet("Coils"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
    with power(P, ret=N1):
        with wire(LS2): load(R2)

with Sheet("Contacts"):
    with power(P, ret=N1):
        with wire(R1.contact): load(R2)
"""


@pytest.mark.parametrize("marked", ['.spare("contact")', ""], ids=["marked", "not marked"])
def test_a_contact_that_no_row_names_has_no_line(tmp_path: Path, marked: str) -> None:
    """The pages print no word for a spare contact, with a `.spare()` or without."""
    text = RELAYS.replace('.spare("contact")', marked)
    built = build_text(tmp_path, text, "panel.py")[1]
    assert "unconnected-pin" not in [f.code for f in built.findings]
    found = package(built)
    texts = refs(found)
    # The package's first sheet is the cover, so "Coils" is sheet 2 and "Contacts" sheet 3.
    assert (2, "R1.coil") in texts
    assert (2, "R2.coil") not in texts and (3, "R2.coil") not in texts
    assert "spare" not in printed_words(found)
    named(built, found)


BLOCK = """\
from ferrule import *
from ferrule.hardware.generic import AuxBlock, Contactor, ControlRelay

MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    M1 = (Contactor("M1", "Pump", aux="NO").mount(AuxBlock("AUX1", aux="NO NC"))
          .pin(Return, DC_0V).spare("1L1", "3L2", "5L3", "2T1", "4T2", "6T3", "aux[1]"))
with Sheet("S"):
    with power(DC_24V):
        with wire(M1.aux[5]("7")): load(R1)
        load(M1)
"""


def test_the_contact_of_an_aux_block_is_drawn_and_cited_as_its_hosts(tmp_path: Path) -> None:
    built = build_text(tmp_path, BLOCK, "panel.py")[1]
    assert built.findings == []
    m1 = next(d for d in built.devices if d.tag == "M1")
    assert [(p.name, p.pins) for p in m1.parts if p.name.startswith("aux[")] == [
        ("aux[5]", ("53", "54")),
        ("aux[6]", ("61", "62")),
    ]
    # The coil moves the aux family, so it moves the block's contact too.
    assert m1.moves == {"coil": ("poles", "aux", "aux[5]", "aux[6]")}
    found = package(built)
    names = [
        f"{g.device}.{g.part}"
        for page in found.pages
        for g in page.placed.grid.glyphs
        if g.kind in PART_KINDS and g.device
    ]
    assert "M1.aux[5]" in names
    assert not any(name.startswith("AUX1") for name in names)
    # The poles and the built-in aux are spare, so they have no reference. The block's contact is
    # drawn.
    (sheet,) = {page.number for page in found.pages if page.placed.grid.glyphs}
    coil = refs(found)[sheet, "M1.coil"]
    assert [contact for contact, _ in coil] == ["no"]
    assert coil[0][1].startswith(f"({sheet}-")
    # The block's contact cites the zone of its host's coil.
    ((contact, text),) = refs(found)[sheet, "M1.aux[5]"]
    assert contact is None
    assert text.startswith(f"({sheet}-")
    named(built, found)


def test_a_contact_whose_coil_no_row_draws_reads_not_drawn(tmp_path: Path) -> None:
    text = RELAYS.replace('R1 = ControlRelay("R1")', 'R1 = ControlRelay("R1").spare("A1", "A2")')
    text = text.replace("    with power(P, ret=N1):\n        with wire(LS1): load(R1)\n", "")
    text = text.replace('    LS1 = LimitSwitch("LS1")\n', "")
    built = build_text(tmp_path, text, "panel.py")[1]
    found = package(built)
    assert refs(found)[3, "R1.contact"] == [(None, NOT_DRAWN)]
    named(built, found)


ARROWS = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Arrows")
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")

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
    found = package(built)
    (to,) = arrows(found, 2, "to")
    (come,) = arrows(found, 3, "from")
    assert to == come
    texts = after(found)
    assert texts[2, to].startswith("(3-")
    assert texts[3, come].startswith("(2-")
    assert unnamed_references(built, found, STYLE) == []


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
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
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
    assert refs(package(built)) == {}


def test_a_device_with_two_coils_prints_the_pairs_that_its_type_states(tmp_path: Path) -> None:
    moves = '    moves = {"one": ("first",), "two": ("second",)}\n'
    built = build_text(tmp_path, TWIN.replace("{moves}", moves), "panel.py")[1]
    found = package(built)
    texts = refs(found)
    assert [c for c, _ in texts[2, "K1.one"]] == ["no"]
    assert [c for c, _ in texts[2, "K1.two"]] == ["no"]
    assert [c for c, _ in texts[2, "K1.first"]] == [None]
    assert [c for c, _ in texts[2, "K1.second"]] == [None]
    named(built, found)


def test_moves_that_name_a_part_the_type_lacks_is_a_finding(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"three": ("first",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    assert "the type has no part 'three'" in class_mistake(ferrule.record(path))


def test_relay_module_coil_n_moves_channel_n(tmp_path: Path) -> None:
    # Each relay moves its own contact, and the module names the two parts by socket.
    path = tmp_path / "panel.py"
    path.write_text(
        "from ferrule import *\n"
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'with Location("Main"):\n'
        '    R5 = RS4N_DE("R5")\n',
        encoding="utf-8",
    )
    r5 = next(rec for rec in ferrule.record(path).devices if rec.tagged)
    assert r5.moves == {f"coil[{n}]": (f"ch[{n}]",) for n in range(1, 5)}


def test_two_parts_that_move_one_part_is_a_finding(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"one": ("first",), "two": ("first",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    assert "'one' and 'two' both move 'first'" in class_mistake(ferrule.record(path))


def test_a_misspelled_moved_part_is_a_finding(tmp_path: Path) -> None:
    text = TWIN.replace("{moves}", '    moves = {"one": ("frist",)}\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    assert "the type has no part 'frist' for 'one'" in class_mistake(ferrule.record(path))


# Every shipped type that sets `moves`, declared with every option that builds a part.
SHIPPED = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import ADC_782_2C_24D, RB105_DE

with Location("Main"):
    OL1 = Overload("OL1")
    C1 = Contactor("C1", aux="NO")
    C2 = Contactor("C2", aux="NC")
    R1 = ControlRelay("R1")
    MTR1 = Motor("MTR1", speed_switch="NO")
    K1 = RB105_DE("K1")
    CR1 = ADC_782_2C_24D("CR1")
    PM1 = MonitoringRelay("PM1")
    SSR1 = SolidStateRelay("SSR1")
    TR1 = TimerRelay("TR1", off_delay="30 s", contacts="NO")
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
            # A part class inherits its generic type's `moves`, unless it sets its own, as
            # RB105_DE does.
            if isinstance(kind, type) and issubclass(kind, Device) and vars(kind).get("moves"):
                assert kind.__name__ in recorded, f"declare {kind.__name__} in SHIPPED"
    for rec in project.devices:
        kind = getattr(generic, rec.type, None) or getattr(automationdirect, rec.type)
        # `moves` can name a family, and then the coil moves each contact of the family.
        listed = {
            mover: tuple(
                part for name in moved for part in rec.parts if part.partition("[")[0] == name
            )
            for mover, moved in kind.moves.items()
        }
        assert rec.moves == listed
        assert all(listed.values())


PINNED = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Pinned")
P, N1, Q = Rail.supply("P", "N1", "Q", volts="24vac")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").pin("13", P).pin("14", Q)
    R2 = ControlRelay("R2").spare("contact")

with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
    with power(Q, ret=N1): load(R2)
"""


def test_a_contact_that_pin_wires_and_no_row_draws_reads_not_drawn(tmp_path: Path) -> None:
    built = build_text(tmp_path, PINNED, "panel.py")[1]
    assert not [f for f in built.findings if f.level == "error"]
    found = package(built)
    texts = refs(found)
    # The contact joins P to Q, so it is not spare. R2's contact is, and it has no reference.
    assert texts[2, "R1.coil"] == [("no", NOT_DRAWN)]
    assert (2, "R2.coil") not in texts
    named(built, found)


def test_an_arrow_at_a_page_break_names_only_the_other_side_of_its_break() -> None:
    # A rail that two breaks split has an arrow down on 4 and on 4.1, and an arrow on 4.1 and on
    # 4.2 where it starts again. Each arrow names the other side of its own break.
    rail = frozenset({PinId("PWS1", "+")})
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
        sized(PRESETS["us"], height=100 * PRESETS["us"].page_height),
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


def test_the_least_width_of_a_list_has_a_limit() -> None:
    """A short list has one reference on each line, and no list has more than four."""
    one = xref.widest_text(["4.10"])

    def across(count: int) -> int:
        text = xref.stand_in(count, one)
        lines = fonts.wrapped(text, "xref", fonts.narrowest(text) + 0.01)
        assert " ".join(lines) == text
        return max(len(fonts.references(line)) for line in lines)

    assert [across(count) for count in (1, 8, 9, 25, 40, 400)] == [1, 1, 2, 4, 4, 4]


def test_a_list_of_references_breaks_only_after_a_reference() -> None:
    assert fonts.wrapped("(2-05) (not drawn)", "xref", 1.0) == ("(2-05)", "(not drawn)")
    text = "rest: C1..X8 (4-A-11), C0..ETH (4-A-13)"
    assert fonts.wrapped(text, "xref", 1.0) == ("rest: C1..X8 (4-A-11),", "C0..ETH (4-A-13)")
