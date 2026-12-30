"""Tumbler's derived wire list against the wire list read from the PDF.

PDF_WIRES was read from the Tumbler PDF, sheet by sheet. The test does not
need the PDF. Each entry is (wire number, from, to). A pin is "TAG:PIN". A
wire that the PDF draws through a cable core skips the core, so the comparison
joins the two wires of each core of tumbler.py (`past_cores`). The terminals that tumbler.py names are in
PDF_WIRES, except those of a supply. Their numbers come from the strip tables
on sheets 7 and 8. A wire that the PDF draws through any other terminal skips
it. If that wire comes from a rail, it is written from the rail's name. The
PDF's TB1 on sheet 7 is written TB5 (README).

The marks of the PDF on the wires of a supply give no terminal. So the
comparison writes the terminals of the supplies, such as TB2-1, as the name of
the supply too (`without_supply_terminals`). BOX_TERMINALS has what the box of
the 480 V machine shows about them.

The box also has a terminal module, ZL1, that the PDF leaves out (README). The
PDF ends its wires at PLC1. So the comparison writes each terminal of ZL1 as
the pin of PLC1 that it is tied to (`past_cores`).

CORRECTED lists each wire where the derived list differs from the PDF, and
says why. Most entries are corrections from examples/tumbler/README.md, or
places from its table of the box of the 480 V machine. Two are choices in
tumbler.py. One is the number that the build derives for a wire that the PDF
leaves unnumbered.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import pytest
from texts import printed

import ferrule
from ferrule.built import BuiltProject, drawn_cords
from ferrule.ids import CoreId, PinId
from ferrule.wirelist import COLUMNS, wire_list, wire_list_csv

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

Wire = tuple[str, str, str]

PDF_WIRES: set[Wire] = {
    # Sheet 2, AC Power: the two motor feeders. The point between each
    # contactor and its overload has no wire and no number.
    ("L1", "L1", "C1:1L1"),
    ("L2", "L2", "C1:3L2"),
    ("L3", "L3", "C1:5L3"),
    ("L4", "OL1:2T1", "MTR1:U"),
    ("L5", "OL1:4T2", "MTR1:V"),
    ("L6", "OL1:6T3", "MTR1:W"),
    ("PE", "PE", "MTR1:E"),
    ("L1", "L1", "C2:1L1"),
    ("L3", "L3", "C2:3L2"),  # phases swapped
    ("L2", "L2", "C2:5L3"),
    ("L7", "OL2:2T1", "MTR2:U"),
    ("L8", "OL2:4T2", "MTR2:V"),
    ("L9", "OL2:6T3", "MTR2:W"),
    ("PE", "PE", "MTR2:E"),
    # Sheet 2: CB1 feeds PWS1, and T1 across L10 and L11.
    ("L1", "L1", "CB1:1L1"),
    ("L2", "L2", "CB1:3L2"),
    ("L3", "L3", "CB1:5L3"),
    ("L10", "CB1:2T1", "PWS1:L1"),
    ("L11", "CB1:4T2", "PWS1:L2"),
    ("L12", "CB1:6T3", "PWS1:L3"),
    ("L10", "CB1:2T1", "T1:480v-3"),
    ("L11", "CB1:4T2", "T1:H1"),
    ("24vdc", "PWS1:+", "24vdc"),
    ("0vdc", "PWS1:-", "0vdc"),
    ("24vac-A", "T1:X1-1", "24vac-A"),
    ("24vac-B", "T1:24v-3", "24vac-B"),
    # Sheet 4, PLC: inputs. FU1's 20 tees to LS1 and LS2.
    ("24vdc", "24vdc", "FU1:1L1"),
    ("20", "FU1:2T1", "LS1:1"),
    ("20", "FU1:2T1", "LS2:1"),
    ("1", "LS1:2", "PLC1:X1"),
    ("2", "LS2:2", "PLC1:X2"),
    ("24vdc", "24vdc", "R4:1"),
    ("3", "R4:2", "PLC1:X3"),
    ("24vdc", "24vdc", "LS4:1"),
    ("4", "LS4:2", "PLC1:X4"),
    ("24vdc", "24vdc", "C1:54"),
    ("5", "C1:53", "PLC1:X5"),
    ("24vdc", "24vdc", "C2:54"),
    ("6", "C2:53", "PLC1:X6"),
    # Sheet 4: PLC1's commons and supply terminals, then its outputs.
    ("0vdc", "0vdc", "PLC1:C1"),
    ("0vdc", "0vdc", "PLC1:C2"),
    ("0vdc", "0vdc", "PLC1:0V"),
    ("24vdc", "24vdc", "PLC1:V1"),
    ("24vdc", "24vdc", "PLC1:V2"),
    ("24vdc", "24vdc", "PLC1:C0"),
    ("24vdc", "24vdc", "PLC1:24vdc"),
    ("9", "PLC1:Y1", "R5-8:5"),
    ("10", "PLC1:Y2", "R5-8:6"),
    ("11", "PLC1:Y3", "R5-8:7"),
    ("12", "PLC1:Y4", "R5-8:8"),
    # Sheet 5, PLC - Therm Card.
    ("22", "TH1:1", "AI2:TC1+"),
    ("21", "TH1:2", "AI2:TC1-"),
    # Sheet 6, Control: R5-8's coil commons are fed at 1 and jumpered 1 to 4. Its
    # contact commons are fed at 15 and jumpered 15 to 13.
    ("0vdc", "0vdc", "R5-8:1"),
    ("24vac-A", "24vac-A", "R5-8:15"),
    ("24vdc", "24vdc", "R5-8:16"),
    ("13", "R5-8:9", "OL1:97"),
    ("17", "OL1:98", "C1:A1"),
    ("24vac-B", "24vac-B", "C1:A2"),
    ("14", "R5-8:10", "OL2:97"),
    ("18", "OL2:98", "C2:A1"),
    ("24vac-B", "24vac-B", "C2:A2"),
    # Sheets 6 and 8: wire 15 continues to the burner loop. Sheets 6 and 7:
    # wire 16 continues to the horn.
    ("15", "R5-8:11", "TB4:1"),
    ("15", "TB4:1", "LS3:1"),
    ("16", "R5-8:12", "TB5:4"),
    ("16", "TB5:4", "AS1:A1"),
    # Sheet 7, HMI.
    ("24vdc", "24vdc", "TB5:1"),
    ("24vdc", "TB5:1", "HMI1:1"),
    ("0vdc", "0vdc", "HMI1:2"),
    ("PE", "PE", "HMI1:3"),
    ("0vdc", "0vdc", "AS1:A2"),
    # Sheet 8, Burner Loop. The PDF prints no number on the wire from TS2 to
    # R3, only the lead color Purple.
    ("24", "LS3:2", "TB4:2"),
    ("24", "TB4:2", "R4:A1"),
    ("24", "TB4:2", "MTR2:1"),
    ("24vac-B", "24vac-B", "R4:A2"),
    ("25", "MTR2:2", "TB4:3"),
    ("25", "TB4:3", "TS1:1"),
    ("26", "TS1:2", "TB4:4"),
    ("26", "TB4:4", "TS2:1"),
    ("", "TS2:2", "R3:A1"),
    ("24vac-B", "24vac-B", "R3:A2"),
    ("7", "", "R3:1"),
    ("8", "R3:2", "SV1:1"),
    ("24vac-B", "24vac-B", "SV1:2"),
}

# (as the PDF shows it, as ferrule derives it, why). None means no wire.
CORRECTED: list[tuple[Wire | None, Wire | None, str]] = [
    # README: the overload trip contacts are NC on 95-96. The PDF draws them on 97-98.
    (("13", "R5-8:9", "OL1:97"), ("13", "R5-8:9", "OL1:95"), "README: trip contact"),
    (("17", "OL1:98", "C1:A1"), ("17", "OL1:96", "C1:A1"), "README: trip contact"),
    (("14", "R5-8:10", "OL2:97"), ("14", "R5-8:10", "OL2:95"), "README: trip contact"),
    (("18", "OL2:98", "C2:A1"), ("18", "OL2:96", "C2:A1"), "README: trip contact"),
    # README: LS4 is a 3-wire prox. The PDF draws two wires on 1 and 2, and no 0V lead.
    (("24vdc", "24vdc", "LS4:1"), ("24vdc", "24vdc", "LS4:BN"), "README: LS4 is 3-wire"),
    (("4", "LS4:2", "PLC1:X4"), ("4", "LS4:BK", "PLC1:X4"), "README: LS4 is 3-wire"),
    (None, ("0vdc", "0vdc", "LS4:BU"), "README: LS4's 0V lead"),
    # README: wire 7 is a stand-in on the PDF. No such wire exists.
    (("7", "", "R3:1"), None, "README: wire 7"),
    # README: PLC1's GRD terminal is grounded.
    (None, ("PE", "PE", "PLC1:GRD"), "README: PLC1 GRD"),
    # README: C0 is the 0 V of PLC1's outputs, as the maker's wiring diagram shows.
    (("24vdc", "24vdc", "PLC1:C0"), ("0vdc", "0vdc", "PLC1:C0"), "README: PLC1 C0"),
    # tumbler.py pins PWS1's earth to PE. The PDF draws no earth on PWS1.
    (None, ("PE", "PE", "PWS1:PE"), "tumbler.py: PWS1 earth"),
    # README, "Where the box of the 480 V machine differs from the PDF". The transcription
    # follows the box.
    (("L3", "L3", "C2:3L2"), ("L2", "L2", "C2:3L2"), "box: C2 on L1, L2, L3"),
    (("L2", "L2", "C2:5L3"), ("L3", "L3", "C2:5L3"), "box: C2 on L1, L2, L3"),
    (("L11", "CB1:4T2", "T1:H1"), ("L12", "CB1:6T3", "T1:H1"), "box: T1 on L10 and L12"),
    (("24vdc", "24vdc", "R4:1"), ("24vdc", "24vdc", "R4:11"), "box: R4 is on 11 and 14"),
    (("3", "R4:2", "PLC1:X3"), ("3", "R4:14", "PLC1:X3"), "box: R4 is on 11 and 14"),
    (("24vdc", "24vdc", "C1:54"), ("24vdc", "24vdc", "C1:53"), "box: 24vdc on 53"),
    (("5", "C1:53", "PLC1:X5"), ("5", "C1:54", "PLC1:X5"), "box: 5 on 54"),
    (("24vdc", "24vdc", "C2:54"), ("24vdc", "24vdc", "C2:53"), "box: 24vdc on 53"),
    (("6", "C2:53", "PLC1:X6"), ("6", "C2:54", "PLC1:X6"), "box: 6 on 54"),
    (("24vdc", "TB5:1", "HMI1:1"), ("24vdc", "TB5:1", "HMI1:+"), "box: the marks of HMI1"),
    (("0vdc", "0vdc", "HMI1:2"), ("0vdc", "0vdc", "HMI1:-"), "box: the marks of HMI1"),
    (("PE", "PE", "HMI1:3"), ("PE", "PE", "HMI1:GND"), "box: the marks of HMI1"),
    # The PDF joins the returns of R3 and SV1 on the machine. tumbler.py puts the joint on R3:A2.
    (
        ("24vac-B", "24vac-B", "SV1:2"),
        ("24vac-B", "R3:A2", "SV1:2"),
        "tumbler.py: the return of SV1",
    ),
    # The PDF prints no number on this wire. The build derives the next one,
    # after the highest number written in the rows (26).
    (("", "TS2:2", "R3:A1"), ("27", "TS2:2", "R3:A1"), "derived number"),
    (
        None,
        ("PE", "PE", "GND:1"),
        'sheet 9: core 9 of cbl1 ends at "ground", and the PDF names no terminal',
    ),
]


@pytest.fixture(scope="module")
def built() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER), lock=Path("no-such-folder") / "ferrule.lock")


def expected() -> set[Wire]:
    wires = set(PDF_WIRES)
    for pdf, derived, why in CORRECTED:
        if pdf is not None:
            assert pdf in wires, why
            wires.remove(pdf)
        if derived is not None:
            wires.add(derived)
    return wires


# The terminals that a wire of a supply lands on.
SUPPLY_TERMINALS = {
    *(f"TB1:{n}" for n in range(1, 7)),
    *(f"TB2:{n}" for n in range(1, 11)),
    *(f"TB3:{n}" for n in range(1, 7)),
    *("TB5:2", "TB5:3", "TB5:PE1"),
}


def past_cores(built: BuiltProject) -> list[Wire]:
    """Return each wire of *built*, with one wire in place of the two that end on a core of a cable.

    Each core that a wire ends on has one wire into it, and one or more out of it. A wire to a
    terminal of ZL1 ends at the pin of PLC1 that the pre-made cable ties to the terminal.
    """
    wires = [(w.number or "", w.start, w.end) for w in built.wires]
    cores = {node for _, *ends in wires for node in ends if isinstance(node, CoreId)}
    assert Counter(end for _, _, end in wires if end in cores) == dict.fromkeys(cores, 1)
    assert {start for _, start, _ in wires if start in cores} == cores
    into = {end: start for _, start, end in wires if isinstance(end, CoreId)}
    out = [(n, into.get(start, start), end) for n, start, end in wires if end not in into]
    assert not any(isinstance(node, CoreId) for _, *ends in out for node in ends)
    cords = drawn_cords(built).items()
    pins = {c.lands: pin for pin, c in cords if isinstance(pin, PinId) and pin.tag == "PLC1"}
    return [
        (number, str(pins.get(start, start)), str(pins.get(end, end))) for number, start, end in out
    ]


def without_supply_terminals(built: BuiltProject) -> list[Wire]:
    """Return each wire of *built*, with the supply's name in place of a terminal of a supply.

    A jumper of a bank, and a wire from a supply to a bank or from bank to
    bank, then has one name at both ends. The PDF lists no such wire.
    """
    points = {p.id: p.name or "" for p in built.points}
    names = {
        f"{strip.tag}:{terminal.marking}": points[terminal.point]
        for strip in built.strips
        for terminal in strip.terminals
        if terminal.point is not None
    }

    def end(text: str) -> str:
        return names[text] if text in SUPPLY_TERMINALS else text

    wires = [(number, end(start), end(far)) for number, start, far in past_cores(built)]
    return [wire for wire in wires if wire[1] != wire[2]]


def test_tumbler_wire_list_matches_the_pdf(built: BuiltProject) -> None:
    derived = without_supply_terminals(built)
    assert len(derived) == len(set(derived)), "a wire is listed twice"
    assert set(derived) - expected() == set()
    assert expected() - set(derived) == set()


# What the box of the 480 V machine shows about the terminals of the supplies. Which contactor is
# on which terminal of TB1 can't be seen, so C1 and C2 are not here. The numbers are ferrule's: on
# TB1, the pair of each phase has its odd number on the left in the box.
BOX_TERMINALS: set[tuple[str, str]] = {
    # The incoming feeder and CB1 on TB1.
    *(("L1", "TB1:2"), ("L2", "TB1:4"), ("L3", "TB1:6")),
    *(("TB1:1", "CB1:1L1"), ("TB1:3", "CB1:3L2"), ("TB1:5", "CB1:5L3")),
    # The HMI panel. The PDF puts AS1's 0 V on TB5-2.
    *(("PE", "TB5:PE1"), ("TB5:PE1", "HMI1:GND")),
    *(("TB5:2", "HMI1:-"), ("TB5:3", "AS1:A2")),
}


def test_the_supply_terminals_of_tumbler_have_the_wires_of_the_box(built: BuiltProject) -> None:
    bars = {(str(w.start), str(w.end)) for w in built.wires if w.kind != "wire"}
    ends = [(start, end) for _, start, end in past_cores(built) if (start, end) not in bars]
    assert BOX_TERMINALS - set(ends) == set()
    (cable,) = [start for start, end in ends if end == "TB5:2"]
    assert cable.startswith("TB2:")
    held = {t: sum(t in pair for pair in ends) for t in SUPPLY_TERMINALS}
    # Each terminal of TB1 has two wires in the box. On TB2 and TB3 the wires of each group are
    # counted, because their sleeves give no terminal. The counts follow from the wires that the
    # PDF draws, after CORRECTED: the wire from the supply, and each wire that the group feeds.
    # The box has the two counts of TB3. Nobody has counted the wires of TB2 in the box.
    assert {n for t, n in held.items() if t.startswith("TB1:")} == {2}
    groups = {
        "24vdc": [f"TB2:{n}" for n in range(1, 7)],
        "0vdc": [f"TB2:{n}" for n in range(7, 11)],
        "24vac-A": [f"TB3:{n}" for n in (1, 2)],
        "24vac-B": [f"TB3:{n}" for n in range(3, 7)],
    }
    counts = {name: sum(held[t] for t in group) for name, group in groups.items()}
    assert counts == {"24vdc": 10, "0vdc": 7, "24vac-A": 2, "24vac-B": 5}
    # The rows pass every terminal, so none is spare.
    assert 0 not in held.values()


def test_tumbler_supplied_jumpers(built: BuiltProject) -> None:
    # Sheet 6: R5-8's links join 1 to 4 on 0vdc and 13 to 15 on 24vac-A. 16 is on
    # 24vdc, so the link from 15 to 16 is left out.
    assert [(link.pins, link.fitted) for link in built.links] == [
        (("1", "2"), True),
        (("2", "3"), True),
        (("3", "4"), True),
        (("13", "14"), True),
        (("14", "15"), True),
        (("15", "16"), False),
    ]
    assert set(printed(built.point("24vac-A").pins)) >= {"R5-8:13", "R5-8:14", "R5-8:15"}
    assert "R5-8:16" in printed(built.point("24vdc").pins)


def test_tumbler_mounting_makes_points_without_numbers(built: BuiltProject) -> None:
    unwired = [printed(p.pins) for p in built.points if not p.wired]
    assert ("C1:2T1", "OL1:1L1") in unwired
    assert all(p.name is None for p in built.points if not p.wired)
    assert [
        (p.name, p.origin, printed(p.locked)) for p in built.points if p.origin == "derived"
    ] == [("27", "derived", ("TS2:2", "R3:A1"))]


def test_tumbler_spares(built: BuiltProject) -> None:
    assert printed(built.spares[:8]) == [
        "T1:240v-7",  # taps that primary="480vac", secondary="24vac" don't use
        "T1:208v-2",
        "T1:2",  # terminal 2 of the secondary, which has no voltage
        "T1:115v-4",
        "OL1:97",  # the NO side of a trip contact whose NC side is wired
        "OL1:98",
        "OL2:97",
        "OL2:98",
    ]


def test_wire_list_rows_and_csv(built: BuiltProject) -> None:
    rows = wire_list(built)
    assert rows[0] == ("L1", "L1", "TB1:2", "BLK", "", "", "2", "tumbler.py:153")
    assert ("27", "TS2:2", "R3:A1", "VIO", "", "", "9", "tumbler.py:213") in rows
    # A wire that a declaration asks for has no sheet.
    assert ("PE", "PE", "PWS1:PE", "GRN", "", "", "", "tumbler.py:98") in rows
    text = wire_list_csv(built)
    # The fixture reads no lock, so the first line says what is not locked.
    note, header, *lines = csv.reader(text.splitlines())
    assert note == [built.draft_note] and header == [*COLUMNS]
    assert len(lines) == len(rows)
