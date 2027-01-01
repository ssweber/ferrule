"""The rows of a `chain()` are wired from screw to screw, in the order of the file.

test_resolve.py builds the drawings in GOOD with everything in another order but the rows of a
`chain()`. test_meeting.py tests rows that end at one screw with no `chain()`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from crossed import cross
from test_ret import panel
from test_strips import build_any
from texts import printed, without_ratings

import ferrule
from ferrule.built import BuiltProject, row_lines
from ferrule.findings import Finding
from ferrule.grid.boxed import boxed
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.iolist import io_list

Wires = list[tuple[str, str]]

COILS = "\n".join(
    f'R{n} = ControlRelay("R{n}").pin(Return, N1).spare("contact")' for n in range(1, 10)
)
SWITCHES = "\n".join(f'LS{n} = LimitSwitch("LS{n}")' for n in range(1, 5))
RELAYS = "\n".join(f'K{n} = ControlRelay("K{n}").spare("coil")' for n in (1, 2, 3))
TB1 = 'TB1 = Strip("TB1", P=Bank(6), T=Terminals(4))'
CT1 = 'CT1 = CurrentTransformer("CT1").spare()'
DEVICES = "\n".join([COILS, SWITCHES, RELAYS, TB1, CT1])
STAR = "with power(P), wire(LS1.no):\n    load(R1)\n    load(R2)\n    load(R3)"
CHAINED = STAR.replace("wire(LS1.no)", "wire(LS1.no), chain()")


def drawing(rows: str, pins: str = "") -> str:
    """Return a drawing file with *rows*, the `.pin()` lines *pins* and the devices that they name."""
    named = {*re.findall(r"\w+", f"{pins}\n{rows}")}
    devices = [line for line in DEVICES.splitlines() if line.partition(" = ")[0] in named]
    return panel("\n".join([*devices, *pins.splitlines()]), rows)


# Each drawing's rows, and its wires that have no N1 at either end, in the order of the wire list.
CASES: dict[str, tuple[str, Wires]] = {
    "three coils": (
        CHAINED,
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")],
    ),
    "blocks in blocks": (
        "with power(P):\n    with wire(LS1.no):\n        with chain():\n"
        "            load(R1)\n            load(R2)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1")],
    ),
    "the commons of two contacts": (
        "with power(P), chain():\n    with wire(LS1.no): load(R1)\n    with wire(LS2.no): load(R2)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("LS1:13", "LS2:13"), ("LS2:14", "R2:A1")],
    ),
    # R3 has a wire of its own from the switch.
    "a row beside the chain": (
        "with power(P), wire(LS1.no):\n    load(R3)\n    with chain():\n        load(R1)\n"
        "        load(R2)",
        [("P", "LS1:13"), ("LS1:14", "R3:A1"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1")],
    ),
    "two chains from one screw": (
        "with power(P), wire(LS1.no):\n    with chain():\n        load(R1)\n        load(R2)\n"
        "    with chain():\n        load(R3)\n        load(R4)",
        [("P", "LS1:13")]
        + [("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("LS1:14", "R3:A1"), ("R3:A1", "R4:A1")],
    ),
    "one row": (
        "with power(P), wire(LS1.no), chain(): load(R1)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1")],
    ),
    # A chain in a chain has the rows of the outer one.
    "a chain in a chain": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    with chain():\n"
        "        load(R2)\n        load(R3)\n    load(R4)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1")]
        + [("R1:A1", "R2:A1"), ("R2:A1", "R3:A1"), ("R3:A1", "R4:A1")],
    ),
    # Each branch is a link, so no screw has a third wire.
    "an Or in the middle": (
        "with power(P), chain():\n    load(R1)\n"
        "    with wire(Or(LS1.no, LS2.no, LS3.no)): load(R2)\n    load(R3)",
        [("P", "R1:A1"), ("R1:A1", "LS1:13"), ("LS1:13", "LS2:13"), ("LS2:13", "LS3:13")]
        + [("LS2:14", "LS1:14"), ("LS3:14", "LS2:14"), ("LS1:14", "R2:A1"), ("LS3:13", "R3:A1")],
    ),
    # The first wire leaves from a terminal of the bank, and the second from the first coil.
    "from a bank": (
        "with power(P): feed(TB1.P)\nwith power(TB1.P), chain():\n    load(R1)\n    load(R2)",
        [("P", "TB1:1"), ("TB1:1", "R1:A1"), ("R1:A1", "R2:A1")],
    ),
    "through a terminal": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    with wire(TB1[7]): load(R2)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "TB1:7"), ("TB1:7", "R2:A1")],
    ),
    # The row that starts at R1:A1 by itself is no row of the chain.
    "a power() below a row": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    load(R2)\n"
        'with power(R2["A1"]): load(R3)',
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")],
    ),
}


def on_screws(built: BuiltProject) -> Wires:
    """Return the start and the end of each wire but a jumper bar and the returns to N1."""
    return [
        (str(w.start), str(w.end))
        for w in built.wires
        if w.kind != "bar" and str(w.start) != "N1" and str(w.end) != "N1"
    ]


def codes(built: BuiltProject) -> list[str]:
    """Return the code of each finding but those of the devices that the rows leave out."""
    unused = {"device-unused", "unconnected-pin", "not-started"}
    return [f.code for f in without_ratings(built.findings) if f.code not in unused]


def page_faults(built: BuiltProject, *also: str) -> list[str]:
    """Return what the pages of *built* draw wrong: what the user is told, and what the check finds.

    *built* has no error, because `package()` reports no page fault of a build that has one. A
    page may draw a wire once for each row that asks for it ("repeated"), and *also* names more
    kinds of fault to leave out. So is a fault that is gone without the wires in `fed_twice`, as
    in `mismatches()`, because `pin-fed-twice` tells the user of them.
    """
    assert [f.code for f in built.errors] == []
    pages = package(built)
    asked = boxed(built)[0]
    fewer = replace(asked, wires=[w for w in asked.wires if w.id not in built.fed_twice])
    found = [f.message for f in pages.findings if f.code in ("page-mismatch", "wire-not-drawn")]
    for sheet in asked.sheets:
        grids = [p.placed.grid for p in pages.pages if p.number == sheet.number]
        still = check_pages(grids, fewer, sheet)
        faults = [f for f in check_pages(grids, asked, sheet) if f in still]
        found += [f"{f.kind}: {f.text}" for f in faults if f.kind not in ("repeated", *also)]
    return found


def build(tmp_path: Path, rows: str) -> BuiltProject:
    return build_any(tmp_path, drawing(rows))[1]


@pytest.mark.parametrize("name", CASES)
def test_the_rows_of_a_chain_are_wired_from_screw_to_screw(tmp_path: Path, name: str) -> None:
    rows, expected = CASES[name]
    built = build(tmp_path, rows)
    assert on_screws(built) == expected
    assert codes(built) == []
    assert page_faults(built) == []


def test_each_row_of_a_chain_says_where_its_line_starts(tmp_path: Path) -> None:
    """A wire of the chain has only its own ends, because rows of two chains can ask for it."""
    built = build(tmp_path, CHAINED)
    assert printed([w.end for w in built.wires if w.chain]) == ["R1:A1", "R2:A1", "R3:A1"]
    assert all(w.drawn is None for w in built.wires)
    coils = [line[0] for line in row_lines(built, built.sheets[0])[1:]]
    assert printed([(at.pin, at.start) for at in coils]) == [
        (f"R{n}:A1", "LS1:14") for n in (1, 2, 3)
    ]
    assert not any(w.chain for w in build(tmp_path, STAR).wires)


# ── a wire that two places ask for ──────────────────────────────────────

ON_X = (
    "with power(P), wire(LS1.no) as X: ...\nwith power(X){}, chain():\n    load({})\n    load({})"
)
JUMPERED = "with power(P), wire(LS1.no), chain():\n"
JUMPERED += "    with wire({}): load(R1)\n    with wire({}): load(R2)"
BY_BANK = "with power(P): feed(TB1.P)\nwith power(P), chain():\n"
LEADS, LINE, LOAD = ("T1", "T2", "T3"), ("1L1", "3L2", "5L3"), ("2T1", "4T2", "6T3")

# The `.pin()` of each drawing, its rows, its wires that have no N1 at either end, and its
# warnings. Blocks that stand on lines of their own can swap places.
SHARED: dict[str, tuple[str, str, Wires, list[str]]] = {
    "two switches with a chain of the same coils": (
        "",
        "\n".join(
            f"with power(P), wire(LS{n}.no), chain():\n    load(R1)\n    load(R2)" for n in (1, 2)
        ),
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("P", "LS2:13")]
        + [("LS2:14", "R1:A1")],
        ["screw-full", "ends-meet"],
    ),
    "a .pin() that jumpers the same screws": (
        'K2.pin("13", K1["13"])',
        JUMPERED.format("K1.contact", "K2.contact"),
        [("P", "LS1:13"), ("LS1:14", "K1:13"), ("K1:14", "R1:A1"), ("K1:13", "K2:13")]
        + [("K2:14", "R2:A1")],
        [],
    ),
    "a row between the same screws": (
        "",
        f'{CHAINED}\nwith power(R1["A1"]): load(R2)',
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")],
        [],
    ),
    "two chains that end at one coil": (
        "",
        ON_X.format("", "R1", "R2") + "\nwith power(X), chain():\n    load(R3)\n    load(R2)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1")]
        + [("LS1:14", "R3:A1"), ("R3:A1", "R2:A1")],
        ["row-twice"],
    ),
    "a .pin() from the start of the chain": (
        'R2.pin("A1", LS1["14"])',
        ON_X.format(", wire(CT1)", "R1", "R2") + "\n    load(R3)",
        [("P", "LS1:13"), ("LS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")]
        + [("LS1:14", "R2:A1")],
        ["screw-full", "pin-fed-twice"],
    ),
    "a .pin() from the bank of the chain": (
        'K2.pin("13", TB1.P)',
        "with power(P): feed(TB1.P)\nwith power(TB1.P), chain():\n"
        "    with wire(K1.contact): load(R1)\n    with wire(K2.contact): load(R2)",
        [("P", "TB1:1"), ("TB1:1", "K1:13"), ("K1:14", "R1:A1"), ("K1:13", "K2:13")]
        + [("K2:14", "R2:A1"), ("TB1:2", "K2:13")],
        ["pin-fed-twice"],
    ),
    "a .pin() past a row": (
        'K3.pin("13", K1["13"])',
        "with power(P), chain():"
        + "".join(f"\n    with wire(K{n}.contact): load(R{n})" for n in (1, 2, 3)),
        [("P", "K1:13"), ("K1:13", "K2:13"), ("K2:13", "K3:13"), ("K1:13", "K3:13")]
        + [(f"K{n}:14", f"R{n}:A1") for n in (1, 2, 3)],
        ["screw-full", "pin-fed-twice"],
    ),
    # The maker's links join the three screws, so the chain adds no wire.
    "a .pin() that feeds the last pin of supplied jumpers": (
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'KM = RS4N_DE("KM").pin(("15", "14", "13"), TB1[2], jumpered=True)'
        '.spare("1..8", "12", "16")',
        "with power(P): feed(TB1.P)\nwith power(TB1.P), chain():\n"
        + "\n".join(f"    with wire(KM.ch[{n}]): load(R{n})" for n in (1, 2, 3)),
        [("P", "TB1:1"), ("TB1:2", "KM:15")] + [(f"KM:{n + 8}", f"R{n}:A1") for n in (1, 2, 3)],
        ["link-left-out"],
    ),
    # The rail feeds the terminals, and the `.pin()` is the one wire to the first row.
    "a .pin() from a bank to the first contact": (
        'K1.pin("13", TB1.P)',
        BY_BANK + "    with wire(K1.contact): load(R1)\n    with wire(K2.contact): load(R2)",
        [("P", "TB1:1"), ("TB1:1", "K1:13"), ("K1:14", "R1:A1"), ("K1:13", "K2:13")]
        + [("K2:14", "R2:A1")],
        [],
    ),
    "a .pin() from a bank to the first coil": (
        'R1.pin("A1", TB1.P)',
        BY_BANK + "    load(R1)\n    load(R2)",
        [("P", "TB1:1"), ("TB1:1", "R1:A1"), ("R1:A1", "R2:A1")],
        [],
    ),
    "a .pin() from a bank to the first branch of an Or": (
        'K1.pin("13", TB1.P)',
        BY_BANK + "    with wire(Or(K1.contact, K2.contact)): load(R1)\n    load(R2)",
        [("P", "TB1:1"), ("TB1:1", "K1:13"), ("K1:13", "K2:13"), ("K2:14", "K1:14")]
        + [("K1:14", "R1:A1"), ("K2:13", "R2:A1")],
        [],
    ),
    "a .pin() from a bank to the common of a PLC's outputs": (
        "from ferrule.hardware.automationdirect import C0_10DD2E_D\n"
        'PE = Rail.earth("PE")\n'
        'PLC1 = C0_10DD2E_D("PLC1").pin({"V1": TB1.P, ("V2", "24vdc"): P})\n'
        'PLC1.pin(("C0", "C1", "C2", "0V"), N1).pin(Earth, PE).spare("X1..X8", "Y3..Y6", "ETH")',
        BY_BANK + "    with wire(PLC1.y[1]): load(R1)\n    with wire(PLC1.y[2]): load(R2)\n"
        "    load(R3)",
        [("P", "TB1:1"), ("TB1:1", "PLC1:V1"), ("PLC1:Y1", "R1:A1"), ("PLC1:Y2", "R2:A1")]
        + [("PLC1:V1", "R3:A1"), ("P", "PLC1:V2"), ("P", "PLC1:24vdc"), ("PE", "PLC1:GRD")],
        [],
    ),
    "a .pin() from a strip to three phases": (
        'L1, L2, L3, PE = *Rail.supply("L1", "L2", "L3", volts="480vac"), Rail.earth("PE")\n'
        'C1, C2 = [Contactor(f"C{n}").spare("coil") for n in (1, 2)]\n'
        'M1, M2 = [Motor(f"M{n}").pin(Earth, PE) for n in (1, 2)]\n'
        'C1.pin({"1L1": TB1[7], "3L2": TB1[8], "5L3": TB1[9]})',
        "with power(L1, L2, L3): feed(TB1[7, 8, 9])\nwith power(L1, L2, L3), chain():\n"
        "    with wire(C1): load(M1)\n    with wire(C2): load(M2)",
        [
            pair
            for k, (line, into) in enumerate(zip(("L1", "L2", "L3"), LINE, strict=True))
            for pair in (
                [("PE", f"M{n}:PE") for n in (1, 2) if not k]
                + [(line, f"TB1:{k + 7}"), (f"TB1:{k + 7}", f"C1:{into}")]
                + [(f"C1:{into}", f"C2:{into}")]
                + [(f"C{n}:{LOAD[k]}", f"M{n}:{LEADS[k]}") for n in (1, 2)]
            )
        ],
        [],
    ),
    "a .pin() that feeds supplied jumpers ahead of another row": (
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'KM = RS4N_DE("KM").pin(("13", "14"), TB1.P, jumpered=True)'
        '.spare("1..8", "11", "12", "15", "16")',
        "with power(P): feed(TB1.P)\nwith power(TB1.P), chain():\n"
        "    with wire(KM.ch[1]): load(R1)\n    with wire(KM.ch[2]): load(R2)\n    load(R3)",
        [("P", "TB1:1"), ("TB1:1", "KM:13"), ("KM:9", "R1:A1"), ("KM:10", "R2:A1")]
        + [("KM:14", "R3:A1")],
        ["link-left-out"],
    ),
    # No row draws the wire to KM:15, so the chain starts at the rail of its block.
    "a .pin() that feeds a pin of supplied jumpers that no row names": (
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'KM = RS4N_DE("KM").pin(("15", "14", "13"), TB1.P, jumpered=True)'
        '.spare("1..8", "11", "12", "16")',
        BY_BANK + "    with wire(KM.ch[1]): load(R1)\n    with wire(KM.ch[2]): load(R2)\n"
        "    load(R3)",
        [("P", "TB1:1"), ("TB1:1", "KM:15"), ("KM:9", "R1:A1"), ("KM:10", "R2:A1")]
        + [("KM:14", "R3:A1")],
        ["link-left-out"],
    ),
    "a .pin() from a terminal of the bank of the chain": (
        'K1.pin("13", TB1[2])',
        "with power(P): feed(TB1.P)\nwith power(TB1.P), chain():\n"
        "    with wire(K1.contact): load(R1)\n    with wire(K2.contact): load(R2)",
        [("P", "TB1:1"), ("TB1:2", "K1:13"), ("K1:14", "R1:A1"), ("K1:13", "K2:13")]
        + [("K2:14", "R2:A1")],
        [],
    ),
    "a .pin() that feeds supplied jumpers behind a switch": (
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'KM = RS4N_DE("KM").pin(("13", "14"), LS1["14"], jumpered=True)'
        '.spare("1..8", "11", "12", "15", "16")',
        "with power(P), wire(LS1.no), chain():\n    with wire(KM.ch[1]): load(R1)\n"
        "    with wire(KM.ch[2]): load(R2)\n    load(R3)",
        [("P", "LS1:13"), ("LS1:14", "KM:13"), ("KM:9", "R1:A1"), ("KM:10", "R2:A1")]
        + [("KM:14", "R3:A1")],
        ["link-left-out"],
    ),
}


@pytest.mark.parametrize("name", SHARED)
def test_a_wire_that_two_places_ask_for_is_there_once(tmp_path: Path, name: str) -> None:
    pins, rows, expected, warnings = SHARED[name]
    built = build_any(tmp_path, drawing(rows, pins))[1]
    assert sorted(on_screws(built)) == sorted(expected)
    assert sorted(codes(built)) == sorted(warnings)
    faults = page_faults(built)
    if "pin-fed-twice" in warnings:
        # The rows draw no line for the wire of the .pin().
        faults = [fault for fault in faults if "does not draw the wire" not in fault]
    assert faults == []


def test_the_io_list_names_each_switch_that_feeds_a_chain(tmp_path: Path) -> None:
    """One wire joins the two inputs, and each switch has a wire to the first input only."""
    plc = 'PLC1 = C0_10DD2E_D("PLC1")'
    rows = "\n".join(
        f"with power(P), wire(LS{n}.no), chain():\n    sense(PLC1.x[1])\n    sense(PLC1.x[2])"
        for n in (1, 2)
    )
    text = panel("\n".join([*SWITCHES.splitlines()[:2], plc]), rows)
    built = build_any(tmp_path, f"from ferrule.hardware.automationdirect import *\n{text}")[1]
    fed = [pair for pair in on_screws(built) if "PLC1:X" in "".join(pair)]
    assert sorted(fed) == [("LS1:14", "PLC1:X1"), ("LS2:14", "PLC1:X1"), ("PLC1:X1", "PLC1:X2")]
    found = {row[1]: row[6] for row in io_list(built)}
    assert (found["x[1]"], found["x[2]"]) == ("LS1, LS2", "LS1, LS2")


# Rows with a terminal, a core or a ZIPLink module between a channel of the PLC and a chain, and
# what the I/O list names for the channel.
BETWEEN = {
    "an output through a terminal": (
        "with power(P), wire(PLC1.y[1], TB1[1]), chain():\n"
        "    load(R1)\n    load(R2)\n    load(R3)",
        "y[1]",
        "R1, R2, R3",
    ),
    "an output through a core": (
        "with power(P), wire(PLC1.y[1], W1.BN), chain():\n    load(R1)\n    load(R2)",
        "y[1]",
        "R1, R2",
    ),
    "an output that feeds a bank": (
        "with power(P), wire(PLC1.y[1]): feed(TB1.G)\n"
        "with power(TB1.G), chain():\n    load(R1)\n    load(R2)",
        "y[1]",
        "R1, R2",
    ),
    "an input after a terminal in a later row": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n"
        "    with wire(TB1[1]): sense(PLC1.x[1])",
        "x[1]",
        "LS1",
    ),
    "an input after a core in a later row": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n"
        "    with wire(W1.BN): sense(PLC1.x[1])",
        "x[1]",
        "LS1",
    ),
    # PLC2 is on a ZIPLink module, so the wire of its input lands on ZL2:X1.
    "a chain from a switch to a module, and on": (
        "with power(P), wire(LS1.no), chain():\n    sense(PLC2.x[1])\n    load(R1)\n"
        'with power(PLC2["X1"]), wire(TB1[1]): sense(PLC1.x[1])',
        "x[1]",
        "LS1, PLC2",
    ),
    "a chain that ends at a module, and on": (
        "with power(P), wire(PLC1.y[1], TB1[1]), chain():\n    load(R1)\n    sense(PLC2.x[1])\n"
        'with power(PLC2["X1"]): load(R2)',
        "y[1]",
        "PLC2, R1, R2",
    ),
    "a chain that ends at a module, with no terminal": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    sense(PLC2.x[1])\n"
        'with power(PLC2["X1"]): sense(PLC1.x[1])',
        "x[1]",
        "LS1, PLC2",
    ),
}


@pytest.mark.parametrize("rows, channel, devices", BETWEEN.values(), ids=BETWEEN)
def test_the_io_list_follows_the_rows_past_a_terminal_and_a_core(
    tmp_path: Path, rows: str, channel: str, devices: str
) -> None:
    """The list names the same devices with the `chain()` and without it."""
    declared = [*COILS.splitlines()[:3], SWITCHES.splitlines()[0], 'PLC1 = C0_10DD2E_D("PLC1")']
    declared += ['TB1 = Strip("TB1", T=Terminals(3), G=Bank(4))']
    declared += ['FIELD = Location("Field")', 'W1 = Cable("W1", cores=["BN"], ends=(MAIN, FIELD))']
    if "PLC2" in rows:
        declared += ['PLC2 = C0_10DD2E_D("PLC2")']
        declared += ['ZL2 = ZL_RTB20("ZL2").mount([ZL_C0_CBL20(), PLC2])']
    for n, text in enumerate((rows, rows.replace(", chain()", ""))):
        source = panel("\n".join(declared), text)
        folder = tmp_path / str(n)
        folder.mkdir()
        built = build_any(folder, f"from ferrule.hardware.automationdirect import *\n{source}")[1]
        found = {row[:2]: row[6] for row in io_list(built)}
        assert found["PLC1", channel] == devices


# ── hints ───────────────────────────────────────────────────────────────

SWITCHED = "with power(P), wire(LS1.no):\n"
BY_SCREW = " block, which wires them from screw to screw, "
IN_ORS = "with power(P), wire(LS4.no, Or(And(LS1.no, {}Or(LS2.no, LS3.no, CR1)), CR2)): load(R1)"
PROX = (
    "with power(P, ret=N1), chain():\n    with wire({}PX1): load(R1)\n    with wire(PX2): load(R2)"
)

# The finding, the rows before, what the hint says, and the rows after a person follows it. There
# is one drawing for each thing that the hint offers.
HINTS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "three rows of one block": (
        "screw-full",
        STAR,
        "put these rows in a chain()" + BY_SCREW + "land the wires on a Bank, start one of "
        'the wires at another screw, such as R1["A1"], ',
        (
            CHAINED,
            STAR.replace("LS1.no", "LS1.no, TB1.P"),
            SWITCHED + '    load(R1)\n    load(R2)\nwith power(R1["A1"]): load(R3)',
        ),
    ),
    "four rows of one block": (
        "screw-full",
        STAR + "\n    load(R4)",
        "put these rows in a chain()" + BY_SCREW + "land the wires on a Bank, or write ",
        (CHAINED + "\n    load(R4)", STAR.replace("LS1.no", "LS1.no, TB1.P") + "\n    load(R4)"),
    ),
    "two rows beside a chain": (
        "screw-full",
        SWITCHED + "    load(R1)\n    load(R2)\n    with chain():\n        load(R3)\n"
        "        load(R4)",
        "put the rows to R1:A1 and R2:A1 in a chain()" + BY_SCREW,
        (
            SWITCHED + "    with chain():\n        load(R1)\n        load(R2)\n"
            "    with chain():\n        load(R3)\n        load(R4)",
        ),
    ),
    "two rows beside one with a sensor": (
        "screw-full",
        SWITCHED + "    load(R1)\n    load(R2)\n    with wire(CT1): load(R3)",
        "put the rows to R1:A1 and R2:A1 in a chain()" + BY_SCREW,
        (
            SWITCHED + "    with chain():\n        load(R1)\n        load(R2)\n"
            "    with wire(CT1): load(R3)",
        ),
    ),
    "two rows beside a power()": (
        "screw-full",
        SWITCHED + '    load(R1)\n    load(R2)\n    with power(LS1["14"]): load(R3)',
        "put the rows to R1:A1 and R2:A1 in a chain()" + BY_SCREW,
        (
            SWITCHED + "    with chain():\n        load(R1)\n        load(R2)\n"
            '    with power(LS1["14"]): load(R3)',
        ),
    ),
    "three branches of an Or": (
        "screw-full",
        "with power(P), wire(LS4.no, Or(LS1.no, LS2.no, LS3.no)): load(R1)",
        "start the Or in a chain() of its own, as in with wire(...), chain(), wire(Or(...)): ..., ",
        ("with power(P), wire(LS4.no), chain(), wire(Or(LS1.no, LS2.no, LS3.no)): load(R1)",),
    ),
    # No chain() can go inside an Or.
    "an Or in an Or": (
        "screw-full",
        IN_ORS.format(""),
        "land the wires on a Bank, ",
        (IN_ORS.format("TB1.P, "),),
    ),
    # With R1 last, R2 would be full.
    "two screws of a chain that start a row": (
        "screw-full",
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    load(R2)\n"
        'with power(R1["A1"]): load(R3)\nwith power(R2["A1"]): load(R4)',
        'land the wires on a Bank, start one of the wires at another screw, such as LS1["14"], ',
        (
            "with power(P), wire(LS1.no), chain():\n    load(R1)\n    load(R2)\n"
            'with power(LS1["14"]): load(R3)\nwith power(R2["A1"]): load(R4)',
        ),
    ),
    "a sensor ahead of a row": (
        "window-chain",
        "with power(P), wire(LS1.no), chain():\n    with wire(CT1, LS2.no): load(R1)\n    load(R2)",
        "the wire to a row of a chain() also feeds any rows after it, so the sensor would measure "
        "them all. Put the sensor in the wire() above the chain or after the first device of the "
        "row, or take this row out of the chain()",
        (
            "with power(P), wire(LS1.no, CT1), chain():\n    with wire(LS2.no): load(R1)\n"
            "    load(R2)",
            "with power(P), wire(LS1.no), chain():\n    with wire(LS2.no, CT1): load(R1)\n"
            "    load(R2)",
            SWITCHED + "    with wire(CT1, LS2.no): load(R1)\n    with chain():\n        load(R2)",
        ),
    ),
    "a power() in a chain": (
        "chain-power",
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    with power(P): load(R2)",
        "move it out of the chain(), or write the row with wire() or load()",
        (
            SWITCHED + "    with chain():\n        load(R1)\n    with power(P): load(R2)",
            "with power(P), wire(LS1.no), chain():\n    load(R1)\n    load(R2)",
        ),
    ),
    "a chain with no power()": (
        "chain-outside-power",
        "with chain():\n    load(R1)",
        "put it in one: with power(...), chain(): ...",
        ("with power(P), chain():\n    load(R1)",),
    ),
    "something in the parentheses": (
        "chain-items",
        CHAINED.replace("chain()", "chain(R4)"),
        "write the rows in its body: with chain(): ...",
        (CHAINED,),
    ),
    "two sensors with leads": (
        "chain-lead",
        PROX.format(""),
        "take the row that lands there out of the chain(), or start that row with a Bank",
        (
            "with power(P, ret=N1):\n    with wire(PX1): load(R1)\n    with chain():\n"
            "        with wire(PX2): load(R2)",
            PROX.format("TB1.P, "),
        ),
    ),
}


@pytest.mark.parametrize("name", HINTS)
def test_each_thing_that_a_hint_offers_clears_the_finding(tmp_path: Path, name: str) -> None:
    code, before, said, afters = HINTS[name]
    more = "\n".join(
        [f'CR{n} = ControlRelay("CR{n}").spare("coil")' for n in (1, 2)]
        + [f'PX{n} = Sensor("PX{n}")' for n in (1, 2)]
    )

    def found(rows: str) -> list[Finding]:
        text = panel(f"{COILS}\n{SWITCHES}\n{TB1}\n{CT1}\n{more}", rows)
        built = build_any(tmp_path, text)[1]
        return [f for f in built.findings if f.code in codes(built)]

    (full,) = found(before)
    assert full.code == code
    assert str(full.hint).startswith(said)
    for after in afters:
        assert found(after) == []


def test_without_chain_each_row_has_its_own_wire(tmp_path: Path) -> None:
    built = build(tmp_path, STAR)
    assert on_screws(built)[1:] == [("LS1:14", f"R{n}:A1") for n in (1, 2, 3)]
    assert [f.message for f in built.findings if f.code == "screw-full"] == [
        "LS1:14 has 3 wires, and the screw accepts 2."
    ]


def test_a_screw_full_of_returns_says_to_use_a_bank_or_a_pin(tmp_path: Path) -> None:
    coils = "\n".join(f'R{n} = ControlRelay("R{n}").spare("contact")' for n in (1, 2, 3))
    supply = 'PS1 = PowerSupply("PS1", volts_out="24vdc").pin("L", P).pin("N", N1).spare("PE")'
    rows = 'with power(PS1["+"], ret=PS1["-"]), chain():\n    load(R1)\n    load(R2)\n    load(R3)'
    text = panel(f"{coils}\n{supply}\n{TB1}", rows)
    built = build_any(tmp_path, text)[1]
    (full,) = [f for f in built.findings if f.code == "screw-full"]
    assert full.message == "PS1:- has 3 wires, and the screw accepts 2."
    assert str(full.hint).startswith("land the returns on a Bank, ")
    assert 'R3.pin("A2", R1["A2"])' in str(full.hint) and "chain()" not in str(full.hint)
    # Each thing that the hint offers clears the warning.
    pinned = text.replace("with Sheet", 'R3.pin("A2", R1["A2"])\nwith Sheet')
    banked = text.replace('ret=PS1["-"]', "ret=TB1.P").replace(
        "with Sheet", 'TB1.pin("P", PS1["-"])\nwith Sheet'
    )
    for after in (pinned, banked):
        assert "screw-full" not in codes(build_any(tmp_path, after)[1])


def test_one_jumper_is_no_way_out_for_two_returns_too_many(tmp_path: Path) -> None:
    coils = "\n".join(f'R{n} = ControlRelay("R{n}").spare("contact")' for n in (1, 2, 3, 4))
    supply = 'PS1 = PowerSupply("PS1", volts_out="24vdc").pin("L", P).pin("N", N1).spare("PE")'
    rows = 'with power(PS1["+"], ret=PS1["-"]), chain():'
    rows += "".join(f"\n    load(R{n})" for n in (1, 2, 3, 4))
    built = build_any(tmp_path, panel(f"{coils}\n{supply}", rows))[1]
    (full,) = [f for f in built.findings if f.code == "screw-full"]
    assert str(full.hint).startswith("land the returns on a Bank, or write ")


# ── mistakes ────────────────────────────────────────────────────────────

MISTAKES: dict[str, tuple[str, str]] = {
    "something in the parentheses": (CHAINED.replace("chain()", "chain(R4)"), "chain-items"),
    "a name for its end": (CHAINED.replace("chain()", "chain() as X"), "chain-as"),
    "outside power": ("with chain():\n    load(R1)", "chain-outside-power"),
    "an empty body": ("with power(P), wire(LS1.no), chain(): pass", "open-wire"),
    "a power() in it": (
        "with power(P), wire(LS1.no), chain():\n    load(R1)\n    with power(P): load(R2)",
        "chain-power",
    ),
    "a sensor ahead of a row": (
        "with power(P), wire(LS1.no), chain():\n    with wire(CT1): load(R1)\n    load(R2)",
        "window-chain",
    ),
    "no block": ("with power(P), wire(LS1.no):\n    chain()\n    load(R1)", "not-a-block"),
}


@pytest.mark.parametrize("name", MISTAKES)
def test_a_mistake_in_a_chain_is_one_finding(tmp_path: Path, name: str) -> None:
    rows, code = MISTAKES[name]
    built = build(tmp_path, rows)
    assert codes(built) == [code]
    (found,) = [f for f in built.findings if f.code == code]
    assert found.level == "error" and found.hint


# ── the lock ────────────────────────────────────────────────────────────


def coils(*numbers: int, block: str = ", chain()") -> str:
    """Return a drawing whose one switch feeds the coil of each of *numbers*, in the order of the rows."""
    relays = "\n".join(COILS.splitlines()[n - 1] for n in sorted(numbers))
    rows = "".join(f"\n    load(R{n})" for n in numbers)
    switch = SWITCHES.splitlines()[0]
    return panel(f"{switch}\n{relays}", f"with power(P), wire(LS1.no){block}:{rows}")


THREE, FOUR = coils(1, 2, 3), coils(1, 2, 3, 4)


def edited(tmp_path: Path, before: str, after: str) -> tuple[set[str], set[str], BuiltProject]:
    """Lock *before*, build *after*, and return the lines that are new, those that are gone, and the build.

    Each wire that stays keeps its number.
    """
    assert ferrule.write_lock(build_any(tmp_path, before)[1])
    built = build_any(tmp_path, after)[1]
    old, new = built.lock_read, built.lock_wires
    assert all(old[line] == new[line] for line in old.keys() & new)

    def fed(lines: set[str]) -> set[str]:
        return {line for line in lines if not line.startswith("N1 ") and not line.endswith(" N1")}

    return fed(new.keys() - old.keys()), fed(old.keys() - new.keys()), built


def test_a_row_at_the_end_adds_one_wire(tmp_path: Path) -> None:
    new, gone, _ = edited(tmp_path, THREE, FOUR)
    assert (new, gone) == ({"R3:A1 > R4:A1"}, set())


def test_a_row_that_goes_takes_its_two_wires(tmp_path: Path) -> None:
    new, gone, _ = edited(tmp_path, THREE, coils(1, 3))
    assert (new, gone) == ({"R1:A1 > R3:A1"}, {"R1:A1 > R2:A1", "R2:A1 > R3:A1"})


def test_a_row_that_moves_moves_its_wires(tmp_path: Path) -> None:
    new, gone, built = edited(tmp_path, THREE, coils(3, 1, 2))
    assert on_screws(built)[1:] == [("LS1:14", "R3:A1"), ("R3:A1", "R1:A1"), ("R1:A1", "R2:A1")]
    assert (new, gone) == ({"LS1:14 > R3:A1", "R3:A1 > R1:A1"}, {"LS1:14 > R1:A1", "R2:A1 > R3:A1"})
    (changed,) = [f for f in built.findings if f.code == "lock-changed"]
    text = f"{changed.message} {changed.hint}"
    for line in new | gone:
        a, b = line.split(" > ")
        assert a in text and b in text


def test_a_middle_device_that_leaves_moves_no_other_wire(tmp_path: Path) -> None:
    """The steps of #636: one switch feeds four coils, and R2 leaves after the lock."""
    new, gone, built = edited(tmp_path, FOUR, coils(1, 3, 4))
    assert (new, gone) == ({"R1:A1 > R3:A1"}, {"R1:A1 > R2:A1", "R2:A1 > R3:A1"})
    assert {("LS1:14", "R1:A1"), ("R3:A1", "R4:A1")} <= {*on_screws(built)}


# ── a cross product ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Row:
    """One row of a block: its text, the screws that the block's lines land on, and its other wires.

    `lands` has a tuple with a screw for each line. An `Or` lands on each of its branches in turn.
    """

    text: str
    lands: tuple[tuple[str, ...], ...]
    wires: tuple[tuple[str, str], ...] = ()


def _pins(tag: str, pins: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(f"{tag}:{pin}" for pin in pins)


def one_line(kind: str, n: int) -> Row:
    """Return row *n* of one line. Its devices are R1a, K1a and so on for row 1."""
    coil, coil_b = f"R{n}a:A1", f"R{n}b:A1"
    ka, kb, kc = (f"K{n}{letter}" for letter in "abc")
    load, load_b = f"load(R{n}a)", f"load(R{n}b)"
    into, out = (f"{ka}:13",), f"{ka}:14"
    match kind:
        case "load":
            return Row(load, ((coil,),))
        case "contact":
            return Row(f"with wire({ka}): {load}", (into,), ((out, coil),))
        case "or":
            joins = ((f"{kb}:14", out), (out, coil))
            return Row(f"with wire(Or({ka}, {kb})): {load}", (into, (f"{kb}:13",)), joins)
        case "or of a series":
            joins = ((out, f"{kb}:13"), (f"{kc}:14", f"{kb}:14"), (f"{kb}:14", coil))
            text = f"with wire(Or(And({ka}, {kb}), {kc})): {load}"
            return Row(text, (into, (f"{kc}:13",)), joins)
        case "block":
            text = f"with wire({ka}):\n    {load}\n    {load_b}"
            return Row(text, (into,), ((out, coil), (out, coil_b)))
        case "chain in a block":
            text = f"with wire({ka}), chain():\n    {load}\n    {load_b}"
            return Row(text, (into,), ((out, coil), (coil, coil_b)))
    raise AssertionError(kind)


def three_lines(kind: str, n: int) -> Row:
    """Return row *n* of three lines. Its devices are M1a, C1a and so on for row 1."""
    contactor, motor, other = f"C{n}a", f"M{n}a", f"M{n}b"
    into, out = _pins(contactor, LINE), _pins(contactor, LOAD)
    one, two = (tuple(zip(out, _pins(tag, LEADS), strict=True)) for tag in (motor, other))
    match kind:
        case "load":
            return Row(f"load({motor})", (_pins(motor, LEADS),))
        case "contactor":
            return Row(f"with wire({contactor}): load({motor})", (into,), one)
        case "block":
            text = f"with wire({contactor}):\n    load({motor})\n    load({other})"
            return Row(text, (into,), one + two)
    raise AssertionError(kind)


ONE_LINE = ("load", "contact", "or", "or of a series", "block", "chain in a block")
THREE_LINES = ("load", "contactor", "block")


def _sequences(kinds: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Return each pair of *kinds*, each kind alone, and all of them in each rotation."""
    around = [kinds[i:] + kinds[:i] for i in range(len(kinds))]
    return [(kind,) for kind in kinds] + [(a, b) for a in kinds for b in kinds] + around


@dataclass(frozen=True)
class Rows:
    """The kind of each row of a block, and how many lines the block has."""

    lines: int
    kinds: tuple[str, ...]

    def rows(self) -> list[Row]:
        make = one_line if self.lines == 1 else three_lines
        return [make(kind, n) for n, kind in enumerate(self.kinds, 1)]

    def text(self, start: str, block: str) -> str:
        """Return a drawing file with the rows under *start* and *block*, two keys of the tables below."""
        body = "".join(f"            {line}\n" for r in self.rows() for line in r.text.splitlines())
        head = START[self.lines][start][0] + BLOCK[block]
        return declared(f"    with {head}:\n{body}")

    def wires(self, start: str, block: str) -> set[tuple[str, str]]:
        """Return the wires that the rows ask for, worked out from the rows alone."""
        _, begin, found = START[self.lines][start]
        wires, before = {*found}, begin
        for row in self.rows():
            wires |= {*row.wires}
            for lands in row.lands:
                wires |= {*zip(before if block == "chain" else begin, lands, strict=True)}
                before = lands
        return wires


BLOCK = {"chain": ", chain()", "none": ""}
_BREAKER = tuple(zip(("L1", "L2", "L3"), _pins("CB1", ("1", "3", "5")), strict=True))
# The header of a block for one line and for three, the points where it starts, and its own wires.
START: dict[int, dict[str, tuple[str, tuple[str, ...], tuple[tuple[str, str], ...]]]] = {
    1: {
        "power": ("power(P)", ("P",), ()),
        "wire": ("power(P), wire(LS1.no)", ("LS1:14",), (("P", "LS1:13"),)),
    },
    3: {
        "power": ("power(L1, L2, L3)", ("L1", "L2", "L3"), ()),
        "wire": ("power(L1, L2, L3), wire(CB1)", _pins("CB1", ("2", "4", "6")), _BREAKER),
    },
}
HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
"""
TYPES = {
    "LS": 'LimitSwitch("{}")',
    "CB": 'Breaker("{}", poles=3)',
    "R": 'ControlRelay("{}").pin(Return, N1).spare("contact")',
    "K": 'ControlRelay("{}", contacts="NO").spare("coil")',
    "C": 'Contactor("{}").spare("coil")',
    "M": 'Motor("{}").pin(Earth, PE)',
}


def declared(rows: str) -> str:
    """Return a drawing file with *rows* on sheet S, and the devices of TYPES that they name."""
    devices = sorted({*re.findall(r"\b(LS|CB|R|K|C|M)(\d\w?)\b", rows)})
    lines = [f"    {kind}{n} = {TYPES[kind].format(kind + n)}\n" for kind, n in devices]
    return HEAD + "".join(lines) + 'with Sheet("S"):\n' + rows


CROSSED = {
    f"{lines} line, {' + '.join(kinds)}": Rows(lines, kinds)
    for lines, names in ((1, ONE_LINE), (3, THREE_LINES))
    for kinds in _sequences(names)
}
STARTS = {"power": "power", "wire": "wire"}
BLOCKS = {"chain": "chain", "none": "none"}


@pytest.mark.parametrize(("rows", "start", "block"), cross(CROSSED, STARTS, BLOCKS))
def test_the_wires_are_those_that_the_rows_say(
    tmp_path: Path, rows: Rows, start: str, block: str
) -> None:
    built = build_any(tmp_path, rows.text(start, block))[1]
    ends = [
        (str(w.start), str(w.end))
        for w in built.wires
        if not {str(w.start), str(w.end)} & {"N1", "PE"}
    ]
    assert sorted(ends) == sorted(rows.wires(start, block))
    # A screw has a warning exactly when the rows put more wires on it than it accepts.
    count: dict[str, int] = {}
    for end in (end for pair in ends for end in pair if ":" in end):
        count[end] = count.get(end, 0) + 1
    full = {f.message.split(" has ")[0] for f in built.findings if f.code == "screw-full"}
    assert full == {end for end, n in count.items() if n > 2}
    assert page_faults(built) == []


# The rows name the screw SS1:14 for each wire.
NAMED_SCREW = panel(
    'SS1 = LimitSwitch("SS1")\n' + "\n".join(COILS.splitlines()[:3]),
    'with power(P): feed(SS1.no)\nwith power(SS1["14"]):\n    load(R1)\n    load(R2)\n    load(R3)',
)
GOOD = {
    "rows that name the screw": NAMED_SCREW,
    "two chains that end at one coil": drawing(SHARED["two chains that end at one coil"][1]),
    # When the last block comes first, the build reads the first row of its chain last.
    "a row that waits for a name": drawing(
        "with power(P), wire(LS4.no) as X: load(R4)\n"
        "with power(P), chain():\n    with wire(Or(LS1.no, And(X, LS2.no))): load(R1)\n"
        "    with wire(LS3.no): load(R2)\n    load(R3)"
    ),
}
GOOD |= {name: drawing(rows) for name, (rows, _) in CASES.items()} | {
    f"{name}, {start}": rows.text(start, "chain")
    for name, rows in CROSSED.items()
    if len(rows.kinds) > 2
    for start in STARTS
}
