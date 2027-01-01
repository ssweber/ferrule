"""Resolution: the same points, bonds and findings in any order, and the checks one at a time.

Each order test records a drawing file, then reverses its sheets, the rows
in every block, and the declarations of its locations, rails, devices,
strips and cables, with its `.pin()` and `.spare()` declarations. It
builds both. The branches of an Or stay in order: they say how the
parallel parts are wired to each other. Only derived numbers and the line
a finding points at may differ.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from any_lock import write_any_lock
from crossed import cross
from test_bank_start import GOOD as BANK_START_GOOD
from test_bank_terminal import GOOD as BANK_TERMINAL_GOOD
from test_bank_terminal import OR_ENDS as BANK_TERMINAL_OR
from test_banks import GOOD as BANKS_GOOD
from test_build import (
    AI2,
    AUX,
    BOND,
    BRIDGED,
    BYPASS,
    CHECKS,
    EARTH_ON_0V,
    EARTH_ON_0V_LABELS,
    INPUT_LINKED,
    JUMPERED_RETURNS,
    MISFIT,
    MOUNT,
    NEVER_READ,
    OWN_HOST,
    PARALLEL,
    PORTS,
    READ,
    RETURN_SIDE,
    ROWS,
    SERIES,
    SEVERAL_UNREAD,
    SHIELD,
    SINGLE,
    SINGLE_PINNED,
    UNREAD,
    build_text,
    caret_text,
    codes,
    found,
    rows,
    tumbler,
)
from test_cables import GOOD as CABLE_GOOD
from test_cables import JOIN_DRAWINGS as CABLE_JOINS
from test_cables import MISTAKE_DRAWINGS as CABLE_MISTAKES
from test_cables import RETURNS as CABLE_RETURNS
from test_cables import WARNED as CABLE_WARNED
from test_cables import return_text
from test_chain import GOOD as CHAIN_GOOD
from test_feed import BACKFED as FEED_BACKFED
from test_feed import BOTH as FEED_BOTH
from test_feed import FEED_MISTAKES, FEED_TEXTS, LOOPS, MOUNTED_START, loop_text
from test_feed import JOINED as FEED_JOINED
from test_feed import MOUNTED as FEED_MOUNTED
from test_feed import NOT_STARTED as FEED_NOT_STARTED
from test_feed import ONE_POINT as FEED_ONE_POINT
from test_feed import OTHER_JOINS as FEED_OTHER_JOINS
from test_feed import RING as FEED_RING
from test_feed import RINGS as FEED_RINGS
from test_feed import SINGLE_PHASE as FEED_SINGLE
from test_feed import STARTED_OR_OPEN as FEED_STARTED_OR_OPEN
from test_feed import STARTS as FEED_STARTS
from test_feed import SYMMETRIC as FEED_SYMMETRIC
from test_feed import TO_SOURCE as FEED_TO_SOURCE
from test_feed import WRONG_PIN as FEED_WRONG_PIN
from test_fitting import (
    ALL_UNREAD,
    BLOCK_READ,
    BLOCK_UNREAD,
    CHAIN,
    CHAIN_EARLY,
    HOST_READ,
    NO_ROOM,
    ONE_BLOCK,
    OVERLOAD,
    STACK,
    SUPPRESSED,
    TWO_WAYS,
    line_of,
)
from test_fitting import AUX as BLOCK_AUX
from test_fitting import BRIDGED as BLOCK_BRIDGED
from test_fitting import ORDER_CASES as FITTING_CASES
from test_interlock import (
    CLEAN,
    IN_ERROR,
    NONE,
    ON_A_BLOCK,
    ONE_HOST,
    ONE_KIND_TWICE,
    ONE_MISSING,
    TAKEN,
    TAKEN_FIRST,
    THREE_HOSTS,
    TWO_PLACES,
)
from test_joined_supply import GOOD as JOINED_SUPPLY_GOOD
from test_joined_supply import GROUNDED_TEXTS as JOINED_SUPPLY_GROUNDED
from test_joined_supply import MISTAKE_TEXTS as JOINED_SUPPLY_MISTAKES
from test_joins import ORDER_CASES as JOINS_CASES
from test_nesting import ORDER_CASES as NESTING_CASES
from test_paths_meet import JOINED as PATHS_JOINED
from test_paths_meet import MEET_TEXTS as PATHS_MEET
from test_paths_meet import ONE_OR as PATHS_ONE_OR
from test_paths_meet import TWO_SUPPLIES as PATHS_TWO_SUPPLIES
from test_ret import BASIC as RET_BASIC
from test_ret import JUMPERED as RET_JUMPERED
from test_ret import NAMED as RET_NAMED
from test_ret import NESTED as RET_NESTED
from test_ret import NO_RETURN as RET_NONE
from test_ret import ORDER_CASES as RET_CASES
from test_ret import PIN_ELSEWHERE as RET_PIN
from test_ret import RAILS, TWO_LINE_RET, TWO_RETS
from test_ret import SWITCHED as RET_SWITCHED
from test_ret import TWO_LINES as RET_LINES
from test_screws import GOOD as SCREW_GOOD
from test_screws import MISTAKE_TEXTS as SCREW_MISTAKES
from test_spare_terminal import BOTH_WAYS_TEXTS as SPARE_BOTH_WAYS
from test_spare_terminal import GOOD as SPARE_GOOD
from test_spare_terminal import WIRED as SPARE_WIRED
from test_strips import GOOD as STRIP_GOOD
from test_strips import MISTAKE_TEXTS as STRIP_MISTAKES
from test_strips import OR_END as STRIP_OR_END
from test_strips import OR_MEET as STRIP_OR_MEET
from test_strips import OR_POINTS as STRIP_OR
from test_strips import OTHER_CIRCUIT as STRIP_OTHER
from test_strips import PASSED as STRIP_PASSED
from test_strips import SAME_CIRCUIT as STRIP_SAME
from test_strips import SHARED_TEXTS as STRIP_SHARED
from test_strips import TWO_CIRCUIT_TEXTS as STRIP_TWO_CIRCUITS
from test_terminals import GOOD as TERMINALS_GOOD
from texts import printed

import ferrule
from ferrule.checks import CHECKS as REGISTRY
from ferrule.checks import two_sources
from ferrule.collected import DRAWN, JOINING, Connection, Kind
from ferrule.connect import collect
from ferrule.ids import NodeId
from ferrule.lock import read_lock
from ferrule.project import PowerBlock, RecordedProject, WireBlock
from ferrule.resolve import _Resolver, resolve
from ferrule.view import device_views


def _reorder(items: list[Any], change: Callable[[list[Any]], None], block: Any = None) -> None:
    """Put *items* in the order that *change* gives a list, and so the body of each block in them.

    *items* is the body of *block*, or of a sheet. The rows of each `chain()` of the block stay
    together and in order, because the drawing depends on that order.
    """
    chains = [] if block is None else block.chains
    starts = {chain.start: items[chain.start : chain.stop] for chain in chains}
    held = {i for chain in chains for i in chain}
    units = [starts.get(i, [item]) for i, item in enumerate(items) if i not in held or i in starts]
    change(units)
    items[:] = [item for unit in units for item in unit]
    if block is not None:
        rows = [unit for unit in units if any(unit is each for each in starts.values())]
        at = [next(i for i, item in enumerate(items) if item is unit[0]) for unit in rows]
        block.chains = [range(i, i + len(unit)) for i, unit in zip(at, rows, strict=True)]
    for item in items:
        if isinstance(item, PowerBlock | WireBlock):
            _reorder(item.body, change, item)


def reverse(project: RecordedProject) -> RecordedProject:
    """Reverse every order in *project* that the drawing does not depend on, in place."""
    project.sheets.reverse()
    for sheet in project.sheets:
        _reorder(sheet.body, list.reverse)
    project.locations.reverse()
    project.rails.reverse()
    project.devices.reverse()
    project.strips.reverse()
    project.cables.reverse()
    project.pin_decls.reverse()
    project.spare_decls.reverse()
    return project


def shuffle(project: RecordedProject, seed: int) -> RecordedProject:
    """Shuffle every order that `reverse` reverses, and deal the rows out to the sheets again."""
    rng = random.Random(seed)
    rows = [item for sheet in project.sheets for item in sheet.body]
    for sheet in project.sheets:
        sheet.body = []
    for row in rows:
        rng.choice(project.sheets).body.append(row)
    rng.shuffle(project.sheets)
    for sheet in project.sheets:
        _reorder(sheet.body, rng.shuffle)
    rng.shuffle(project.locations)
    rng.shuffle(project.rails)
    rng.shuffle(project.devices)
    rng.shuffle(project.strips)
    rng.shuffle(project.cables)
    rng.shuffle(project.pin_decls)
    rng.shuffle(project.spare_decls)
    return project


def resolved(built: ferrule.BuiltProject) -> dict[str, Any]:
    """Return what must not depend on order: points, wires, bonds, devices and findings.

    Each wire's id is listed with the file and line that ask for the wire.

    Each terminal that the build picked is written as its strip, because new
    picks follow the order of the rows. A wire of a `chain()` is written with its
    ends, and with those that the rows draw.
    """
    derived = {p.id for p in built.points if p.origin == "derived"}
    picked = {f"{t.strip}:{t.number}": t.strip for t in built.terminals if t.origin == "derived"}

    def end(node: object) -> str:
        text = str(node)
        return picked.get(text, text)

    def wire_id(text: str) -> tuple[object, str]:
        # An id with a new terminal pick at an end is written with its ends in no order,
        # because sorted ends can come in another order once the pick moves.
        ends, _, n = text.partition("#")
        a, _, b = ends.partition(">")
        if a in picked or b in picked:
            return frozenset((end(a), end(b))), n
        return (a, b), n

    return {
        "points": sorted(
            (p.id, sorted(map(end, p.pins)), p.rails, p.wired, p.as_names, p.origin)
            + ((None,) if p.id in derived else (p.name,))
            for p in built.points
        ),
        "wires": Counter(
            (
                frozenset(map(end, (w.start, w.end))),
                frozenset(map(end, w.drawn or ())),
                w.kind,
                w.point,
                None if w.point in derived else w.number,
            )
            for w in built.wires
        ),
        "ids": Counter((wire_id(str(w.id)), w.kind, w.point, w.file, w.line) for w in built.wires),
        "bonds": sorted((b.point, b.earth) for b in built.bonds),
        "links": sorted((x.device, x.pins, x.fitted) for x in built.links),
        # Two devices with one tag have dicts that Python cannot order, so the key is the text.
        "devices": sorted(((d.tag, d.points) for d in built.devices), key=repr),
        "spares": sorted(built.spares),
        "findings": Counter((f.code, f.level, f.hint) for f in built.findings),
    }


def circuits_met(tmp_path: Path, text: str) -> list[list[str]]:
    """Return the starts that line-side rows join, a list for each point that has two or more.

    It drops the line-side rows from the built connections. Starts that are
    on one point without those rows are one circuit. It finds the points and
    the starts from the built connections alone, not with the resolver's
    steps.
    """
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    col = model.collected
    stands = model.galvanic()

    def groups(connections: list[Connection]) -> Callable[[int], int]:
        root = list(range(len(col.nodes)))

        def find(n: int) -> int:
            while root[n] != n:
                n = root[n]
            return n

        for c in connections:
            root[find(c.a)] = find(c.b)
        return find

    point = groups(stands)
    without = groups([c for c in stands if not c.line])
    inside = ("mount", "jumper", "join", "bar")
    live = {point(n) for c in stands if c.kind not in inside for n in (c.a, c.b)}
    starts = {n.index for n in col.nodes if n.source}
    starts |= {b for a, b in col.poles if point(a) != point(b) and point(a) in live}
    met = []
    for at in sorted({point(c.b) for c in stands if c.line}):
        here = {without(n): n for n in starts if point(n) == at}
        if len(here) > 1:
            met.append(sorted(model.text(n) for n in here.values()))
    return met


def both_orders(tmp_path: Path, text: str) -> tuple[dict[str, Any], dict[str, Any]]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    forward = ferrule.build(ferrule.record(path), lock=lock)
    backward = ferrule.build(reverse(ferrule.record(path)), lock=lock)
    return resolved(forward), resolved(backward)


def shuffled(tmp_path: Path, text: str, seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    forward = ferrule.build(ferrule.record(path), lock=lock)
    mixed = ferrule.build(shuffle(ferrule.record(path), seed), lock=lock)
    return resolved(forward), resolved(mixed)


R5_8 = '.pin("1..4", TB2.N, jumpered=True)'
FUSED_COMMON = (
    (130, 'FU1  = TumblerFuse("FU1")', 'FU1  = TumblerFuse("FU1"); FU2 = TumblerFuse("FU2")'),
    (182, 'wire(PLC1.y[1]("9"))', 'wire(FU2, PLC1.y[1]("9"))'),
)

PUMP = Path(__file__).parent.parent / "examples" / "pump" / "pump.py"

# Rows put R1:A1 on X and R2:A1 on Y, and each .pin() names the other point.
CROSS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    R2 = ControlRelay("R2").pin(Return, DC_0V).spare("13", "14")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no) as X: load(R1)
        with wire(LS2.no) as Y: load(R2)
R1.pin("A1", Y)
R2.pin("A1", X)
"""
# Rows feed both coils from DC_24V, and two .pin()s put their A1 on DC_0V.
CROSS_RAIL = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14").pin("A1", DC_0V)
    R2 = ControlRelay("R2").pin(Return, DC_0V).spare("13", "14").pin("A1", DC_0V)
with Sheet("S"):
    with power(DC_24V): load(R1)
    with power(DC_24V): load(R2)
"""
# A row names C1's three outputs A, B and C, and a .pin() names one of them again.
AS_PINNED = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")
with MAIN:
    C1 = Contactor("C1").spare("A1", "A2")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1) as (A, B, C): ...
MTR1.pin("T1", A).pin("T2", B).pin("T3", C)
"""
# Two rows land on R1:A1, one from A and one from B, so A and B name one point.
TWO_AS = rows() + (
    "        with wire(LS1.no) as A: ...\n"
    "        with wire(LS2.no) as B: ...\n"
    "    with power(A): load(R1)\n"
    "    with power(B): load(R1)\n"
)
# Two rows join DC_24V and DC_0V through R1's coil.
COIL_SHORT = rows(2, 3) + "    with power(DC_24V): load(R1)\n    with power(DC_0V): load(R1)\n"
CUT = (118, R5_8, R5_8 + '.pin("2", AC_24V_B)')

ORDERS = {
    "tumbler": tumbler(),
    "pump": PUMP.read_text(encoding="utf-8"),
    **{f"tumbler {code} {line}": tumbler(*edits) for code, line, edits, _ in CHECKS},
    "bond": BOND,
    "mount": MOUNT + "        with wire(C1, OL1): load(MTR1)\n",
    "mount as": MOUNT
    + "        with wire(C1) as OUT: ...\n    with power(OUT):\n        with wire(OL1): load(MTR1)\n",
    "single phase": SINGLE.format(option=", single_phase=True"),
    "or": rows(1, 2, 3).replace(
        "wire(LS1.no): load(R1)", 'wire(Or(LS1.no, LS2.no("7"))): load(R1)'
    ),
    "jumpered function, label after": tumbler(
        (118, R5_8, '.pin(Return, TB2.N, jumpered=True).pin("4", AC_24V_B)')
    ),
    "jumpered function, label first": tumbler(
        (118, R5_8, '.pin("4", AC_24V_B).pin(Return, TB2.N, jumpered=True)')
    ),
    "jumpered label, function after": tumbler((118, R5_8, R5_8 + ".pin(Return, AC_24V_B)")),
    "fused common": tumbler(*FUSED_COMMON),
    "bypassing row": rows(1, 2, 3) + "        load(R1)\n",
    "two supplies with one name": tumbler((101, 'T1.x1("24vac-A")', 'T1.x1("24vdc")')),
    "number with a rail's name": tumbler((174, 'LS2("2")', 'LS2("0vdc")')),
    "two cross pins": CROSS,
    "pin on an as point that names another": AS_PINNED + 'C1.pin("2T1", B)\n',
    "pin on an as point that names a rail": AS_PINNED + 'C1.pin("2T1", L2)\n',
    "two pins onto a rail": CROSS_RAIL,
    "two as names on one point": TWO_AS,
    "short through a coil": COIL_SHORT,
    "jumpered run cut in the middle": tumbler(CUT),
    "earth pin on a supply output": BOND.replace("Earth: PE}", "Earth: DC_0V}"),
    "earth pin on a 0 V rail": EARTH_ON_0V,
    "earth pin on a 0 V rail, by label": EARTH_ON_0V_LABELS,
    "earth pin on a line": BOND.replace("Earth: PE}", "Earth: L1}"),
    "return pin on the earth rail": BOND.replace("{Return: DC_0V,", "{Return: PE,"),
    "row from the earth rail": BOND.replace(
        '    HMI1 = HMI("HMI1")',
        '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")\n    HMI1 = HMI("HMI1")',
    )
    + "    with power(PE): load(R1)\n",
    "shield pin on the earth rail": SHIELD,
    "fitted device that fits nothing": MISFIT,
    "attachment point with no pins": AUX,
    "jumper that a type declares": SERIES.format(lines="DC_24V"),
    "jumper between two inputs": INPUT_LINKED,
    **{f"jumpered return, {name}": text for name, text in JUMPERED_RETURNS.items()},
    **{f"jumper that a row runs through, {name}": text for name, text in SINGLE_PINNED.items()},
    "parallel poles": PARALLEL,
    "joined cable ports": PORTS,
    "overload on a host type without its option": OWN_HOST,
    "joins by an option": BRIDGED.format(bridged=True),
    "trip contact bypassed": BYPASS,
    "trip contact on the return side": RETURN_SIDE,
    "single phase without an overload": SINGLE.format(option=", single_phase=True")
    .replace(".mount(OL1)", "")
    .replace('wire(C1, OL1("1,2"))', 'wire(C1("1,2,3"), OL1)'),
    "trip contact in no row": tumbler(
        (103, '"OL1", "RotateTOR")', '"OL1", "RotateTOR").spare("95", "96")'),
        (192, ', OL1.trip.nc("17")', ""),
    ),
    "joined pins": tumbler(
        (116, AI2, '.pin("Common-1", DC_0V).spare("tc[2]", "tc[3]", "tc[4]", "Common-2")')
    ),
    "joined pins on two points": tumbler(
        (
            116,
            AI2,
            '.pin("Common-1", DC_0V).pin("Common-3", DC_24V)'
            '.spare("tc[2]", "tc[3]", "tc[4]", "Common-2")',
        )
    ),
    "coil whose contacts are never used": NEVER_READ,
    "coil whose parts are never used": SEVERAL_UNREAD,
    "contact that the coil's .pin() lands": NEVER_READ.replace(
        'FormC("CR3")', 'SharedCommon("CR3")'
    ),
    **{
        f"contact used or declared spare: {how}": UNREAD.format(decl=decl, rows=rows)
        for how, (decl, rows) in READ.items()
    },
    "one block, bare name": ONE_BLOCK,
    "stack of three blocks": STACK,
    "block fitted inside a block": CHAIN,
    "jumper on a block": BLOCK_BRIDGED,
    "row on a block before the block is fitted": CHAIN_EARLY,
    **FITTING_CASES,
    "coil whose only used contact is on a block": BLOCK_READ,
    "host whose only used contact is on its block": HOST_READ,
    "coil-only host whose block is in no row": BLOCK_UNREAD,
    "host and block with no contact in a row": ALL_UNREAD,
    "blocks on a contactor with a built-in aux": BLOCK_AUX,
    "block declared spare": BLOCK_AUX.replace(
        'AuxBlock("AUX1"),', 'AuxBlock("AUX1").spare(),'
    ).replace('with wire(M1.aux[2]("7")): load(R1)', "load(R1)"),
    "suppressor on a coil whose return is pinned": SUPPRESSED,
    "pin on an overload that agrees": OVERLOAD + 'OL1.pin("1L1", A).pin("3L2", B).pin("5L3", C)\n',
    "pin on an overload that disagrees": OVERLOAD
    + 'OL1.pin("1L1", B).pin("3L2", A).pin("5L3", C)\n',
    "block with no free socket": NO_ROOM.replace("{fitted}", "B1, B2, B3, B4"),
    "plug that fits two sockets with pins": TWO_WAYS,
    "interlock with cross NCs": CLEAN,
    "interlock with no electrical interlock": NONE,
    "interlock with one NC missing": ONE_MISSING,
    "interlock with an NC on a block": ON_A_BLOCK,
    "interlock listed in one host": ONE_HOST,
    "interlock listed in three hosts": THREE_HOSTS,
    "interlock whose hosts take one plug twice": ONE_KIND_TWICE,
    "side block after the interlock": TAKEN,
    "interlock after a side block": TAKEN_FIRST,
    "interlock between two locations": TWO_PLACES,
    **{f"interlock in error, {name}": text for name, (text, _) in IN_ERROR.items()},
    "ret=": RET_BASIC,
    "ret= nested": RET_NESTED,
    "ret= and a switched return": RET_SWITCHED,
    "ret= and a .pin() to another point": RET_PIN,
    "ret= and a .pin() to the same point": RET_PIN.replace(".pin(Return, N2)", ".pin(Return, N1)"),
    "two ret= points for one part": TWO_RETS,
    "ret= with no return pin": RET_NONE,
    "ret= on two lines": RET_LINES,
    "ret= on a named point": RET_NAMED,
    **RET_CASES,
    **JOINS_CASES,
    **NESTING_CASES,
    "ret= on a source of two lines": TWO_LINE_RET,
    "ret= on a jumpered pin": RET_JUMPERED,
    **{f"feed, {name}": text for name, text in FEED_TEXTS.items()},
    **{f"feed, {name} in error": case[0] for name, case in FEED_MISTAKES.items()},
    "feed of a mounted contactor": FEED_MOUNTED,
    "feed of a symmetric contact": FEED_SYMMETRIC.replace("{pin}", "9"),
    "feed beside a source": FEED_BOTH,
    "feed of a single-phase contactor": FEED_SINGLE,
    **{f"feed, {name} joined": text for name, (text, _) in FEED_JOINED.items()},
    **{f"feed, {name} on one point": text for name, text in FEED_ONE_POINT.items()},
    **{f"feed, {name}, other finding": text for name, (text, _) in FEED_OTHER_JOINS.items()},
    **{f"feed, {name} not started": case[0] for name, case in FEED_NOT_STARTED.items()},
    **{f"feed, {name}": text for name, text in FEED_STARTED_OR_OPEN.items()},
    **{f"feed, {name} to start": case[0] for name, case in FEED_STARTS.items()},
    "feed, power on a mounted part": MOUNTED_START,
    **{f"feed, loop, {name}": loop_text(d, out) for name, (d, _, out) in LOOPS.items()},
    **{f"feed, {name} in a loop": loop_text(d, loop) for name, (d, loop, _) in LOOPS.items()},
    "feed and a wrong pin": FEED_WRONG_PIN,
    "feed of a ring in a device": FEED_RING,
    "feed beside a device's own source": FEED_TO_SOURCE,
    **{f"feed, {name}": text for name, (text, _) in FEED_RINGS.items()},
    "feed, backfed ring": FEED_BACKFED,
    **{f"strip, {name}": text for name, text in STRIP_GOOD.items()},
    **{f"strip, two circuits, {name}": text for name, text in STRIP_TWO_CIRCUITS.items()},
    "strip, two circuits past a terminal": STRIP_OTHER,
    "strip, one circuit past a terminal": STRIP_SAME,
    "strip, or of two points": STRIP_OR,
    "strip, or wire counts": STRIP_PASSED,
    **{f"strip, or wires, {name}": text for name, text in STRIP_SHARED.items()},
    **{f"strip, or meets, {name}": text for name, text in STRIP_OR_MEET.items()},
    "strip, or meets, the end of the Or": STRIP_OR_END,
    **{f"strip, {name} in error": text for name, text in STRIP_MISTAKES.items()},
    **{f"paths, {name}": text for name, text in PATHS_MEET.items()},
    **{f"paths, {name} in error": text for name, text in PATHS_JOINED.items()},
    **{f"supplies, {name}": text for name, text in PATHS_TWO_SUPPLIES.items()},
    **{f"one Or, {name}": text for name, text in PATHS_ONE_OR.items()},
    **{f"terminals, {name}": text for name, text in TERMINALS_GOOD.items()},
    **{f"banks, {name}": text for name, text in BANKS_GOOD.items()},
    **{f"bank start, {name}": text for name, text in BANK_START_GOOD.items()},
    **{f"bank terminal, {name}": text for name, text in BANK_TERMINAL_GOOD.items()},
    **{f"bank terminal, {name}": text for name, text in BANK_TERMINAL_OR.items()},
    **{f"cable, {name}": text for name, text in CABLE_GOOD.items()},
    **{f"cable, {name} in error": text for name, text in CABLE_MISTAKES.items()},
    **{f"cable, joined, {name} in error": text for name, text in CABLE_JOINS.items()},
    **{f"cable, {name}": case[0] for name, case in CABLE_WARNED.items()},
    **{f"cable, {name}": return_text(name) for name in CABLE_RETURNS},
    **{f"screw, {name}": text for name, text in SCREW_GOOD.items()},
    **{f"screw, {name} in error": text for name, text in SCREW_MISTAKES.items()},
    **{f"joined supply, {name}": text for name, text in JOINED_SUPPLY_GOOD.items()},
    **{f"joined supply on earth, {name}": text for name, text in JOINED_SUPPLY_GROUNDED.items()},
    **{f"joined supply, {name} in error": text for name, text in JOINED_SUPPLY_MISTAKES.items()},
    **{f"spare terminal, {name}": text for name, text in SPARE_GOOD.items()},
    **{f"spare terminal, {name} in error": text for name, text in SPARE_WIRED.items()},
    **{f"spare terminal, both ways, {name}": text for name, text in SPARE_BOTH_WAYS.items()},
    **{f"chain, {name}": text for name, text in CHAIN_GOOD.items()},
}


Forward = Callable[[str], tuple[Path, dict[str, Any]]]


@pytest.fixture(scope="module")
def forward(tmp_path_factory: pytest.TempPathFactory) -> Forward:
    """Return a function that builds a drawing in the order of its file, once for each text.

    The function writes the text to a folder of its own. It returns the file
    and what `resolved()` reads from the build. A test records that file
    again, changes its order and builds it. `resolved()` lists the file of
    each wire, so both builds must read one file. The tests only compare the
    result, and no test changes it. Four tests build the same drawing in the
    order of its file, and this fixture builds it once for all four.
    """
    built: dict[str, tuple[Path, dict[str, Any]]] = {}

    def get(text: str) -> tuple[Path, dict[str, Any]]:
        if text not in built:
            path = tmp_path_factory.mktemp("order") / "panel.py"
            path.write_text(text, encoding="utf-8")
            lock = path.parent / "none" / "ferrule.lock"
            built[text] = path, resolved(ferrule.build(ferrule.record(path), lock=lock))
        return built[text]

    return get


@pytest.mark.parametrize("text", list(ORDERS.values()), ids=list(ORDERS))
def test_the_order_of_rows_and_declarations_changes_nothing(forward: Forward, text: str) -> None:
    path, first = forward(text)
    lock = path.parent / "none" / "ferrule.lock"
    backward = ferrule.build(reverse(ferrule.record(path)), lock=lock)
    assert first == resolved(backward)


# The usual run shuffles each drawing with one seed. `make test-hypothesis` runs the other seeds.
@pytest.mark.parametrize(("text", "seed"), cross(ORDERS, {str(n): n for n in (1, 2, 3)}))
def test_shuffling_rows_across_sheets_changes_nothing(
    forward: Forward, text: str, seed: int
) -> None:
    path, first = forward(text)
    lock = path.parent / "none" / "ferrule.lock"
    mixed = ferrule.build(shuffle(ferrule.record(path), seed), lock=lock)
    assert first == resolved(mixed)


IDS_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Contact, Jumper, Load, Return

class Jumpered(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("3", "4"))
    link = Jumper("A2", "3")

P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
"""

# Each drawing and the ids of the wires whose ids it tests.
IDS = {
    # A row draws K:A2 to K:3 beside the jumper that the type fits there.
    "jumper beside a wire": (
        IDS_HEAD
        + """\
with Location("Main"):
    K = Jumpered("K")
    R1 = ControlRelay("R1").pin(Return, N1).spare("contact")
with Sheet("S"):
    with power(P, ret=N1): load(K)
    with power(K["A2"]):
        with wire(K.contact): load(R1)
""",
        {("K:A2>K:3", "wire"), ("K:A2>K:3#2", "jumper")},
    ),
    # Each .pin() draws the wire between the two Return pins from its own relay.
    "two pins that name each other": (
        IDS_HEAD
        + """\
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
R1.pin(Return, R2["A2"])
R2.pin(Return, R1["A2"])
with Sheet("S"):
    with power(P, ret=N1): load(R1)
    with power(P): load(R2)
""",
        {("R1:A2>R2:A2", "wire")},
    ),
}


@pytest.mark.parametrize(("text", "ids"), IDS.values(), ids=IDS)
def test_a_wire_id_is_the_same_in_any_order(
    tmp_path: Path, text: str, ids: set[tuple[str, str]]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    for project in (
        ferrule.record(path),
        reverse(ferrule.record(path)),
        *(shuffle(ferrule.record(path), seed) for seed in (1, 2, 3)),
    ):
        built = ferrule.build(project, lock=lock)
        assert ids <= {(str(w.id), w.kind) for w in built.wires}


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("text", TERMINALS_GOOD.values(), ids=TERMINALS_GOOD)
def test_shuffling_rows_moves_no_terminal_in_the_lock(tmp_path: Path, text: str, seed: int) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    ferrule.write_lock(ferrule.build(ferrule.record(path)))
    locked = ferrule.build(ferrule.record(path))
    mixed = ferrule.build(shuffle(ferrule.record(path), seed))
    assert mixed.terminals == locked.terminals
    assert resolved(mixed) == resolved(locked)


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
@pytest.mark.parametrize("text", CHAIN_GOOD.values(), ids=CHAIN_GOOD)
def test_reordering_rows_moves_no_wire_of_a_locked_chain(
    tmp_path: Path, text: str, seed: int
) -> None:
    """Build each drawing of test_chain.py, lock it, and build it again reversed (seed 0) or shuffled."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    write_any_lock(ferrule.build(ferrule.record(path)))
    locked = ferrule.build(ferrule.record(path))
    project = ferrule.record(path)
    mixed = ferrule.build(reverse(project) if seed == 0 else shuffle(project, seed))
    assert Counter((w.start, w.end, w.chain) for w in mixed.wires) == Counter(
        (w.start, w.end, w.chain) for w in locked.wires
    )
    assert not mixed.draft


def _lines(*lines: str) -> str:
    return "".join(f"{line}\n" for line in lines)


_RINGS = [f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in (1, 2, 3, 4)]
_ELEVEN = ", ".join(f'"{n}"' for n in range(1, 12))
_RUNS = [
    "    from ferrule.hardware.automationdirect import RS4N_DE\n"
    f'    {r} = RS4N_DE("{r}")\n    {r}.spare({_ELEVEN})'
    for r in ("R5", "R6")
]
_STARS = [f'    R{n} = ControlRelay("R{n}").pin(Return, N1).spare("contact")' for n in (1, 2, 3)]
_SS1 = '    SS1 = LimitSwitch("SS1")'
_FIELD = 'FIELD = Location("Field")\nwith FIELD:\n' + _lines(_SS1)
_ACROSS = ORDERS["chain, rows that name the screw"].replace(_lines(_SS1), "")
_ACROSS = _ACROSS.replace("with Sheet(", _FIELD + "with Sheet(", 1)
_STRIPS = 'TA, TB, TC = [Strip(t, T=Terminals(2), P=Bank(2)) for t in ("TA", "TB", "TC")]'
_STRIP = '{0} = Strip("{0}", T=Terminals(2), P=Bank(2))'

# Each drawing, and the text that declares its devices, rails or strips in another order,
# written as (old, new) pairs. The first four change the wires of a build that sorts pins
# by their declarations.
REDECLARED: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "devices in a ring of ret=": (
        ORDERS["screw, two rings of ret=, and one starts from the other"],
        [(_lines(*_RINGS), _lines(*reversed(_RINGS)))],
    ),
    "two jumpered runs": (
        ORDERS["screw, two jumpered runs pinned to each other, and a row at the last pin of each"],
        [(_lines(*_RUNS), _lines(*reversed(_RUNS)))],
    ),
    "rails": (
        ORDERS["screw, a return to a screw whose own ret= is in conflict in error"],
        [
            (
                RAILS,
                # The rails share one line, and `with MAIN:` stays at its start.
                "with MAIN: " + "; ".join(reversed(RAILS.removeprefix("with MAIN: ").split("; "))),
            )
        ],
    ),
    "rails of one supply": (
        ORDERS["screw, supply output"],
        [('X1, X2 = Rail.supply("X1", "X2", ', 'X2, X1 = Rail.supply("X2", "X1", ')],
    ),
    "devices on one screw": (
        ORDERS["chain, rows that name the screw"],
        [(_lines(_SS1, *_STARS), _lines(*reversed(_STARS), _SS1))],
    ),
    "devices across two locations": (
        _ACROSS,
        [
            (_FIELD, ""),
            ('MAIN = Location("Main")\n', _FIELD + 'MAIN = Location("Main")\n'),
            (_lines(*_STARS), _lines(*reversed(_STARS))),
        ],
    ),
    "strips": (
        ORDERS["terminals, three strips"],
        [(_STRIPS, "\n    ".join(_STRIP.format(t) for t in ("TC", "TA", "TB")))],
    ),
}


@pytest.mark.parametrize(("text", "edits"), REDECLARED.values(), ids=REDECLARED)
def test_declaring_in_another_order_changes_nothing(
    tmp_path: Path, text: str, edits: list[tuple[str, str]]
) -> None:
    """Build a drawing, then the drawing with its declarations moved, without a lock and with one.

    Only the lines of the findings may differ, because the rows stay where they are.
    """
    moved = text
    for old, new in edits:
        assert old in moved
        moved = moved.replace(old, new, 1)
    path = tmp_path / "panel.py"

    def built(body: str, lock: Path) -> dict[str, Any]:
        path.write_text(body, encoding="utf-8")
        found = ferrule.build(ferrule.record(path), lock=lock)
        # A wire that a `.pin()` asks for has the line of the declaration, which moves.
        return {
            **{key: value for key, value in resolved(found).items() if key != "ids"},
            "wires": Counter((w.id, w.start, w.end, w.kind, w.number) for w in found.wires),
            "terminals": sorted((t.strip, t.number, t.key) for t in found.terminals),
            "findings": Counter((f.code, f.level, f.message, f.hint) for f in found.findings),
        }

    unlocked = tmp_path / "none" / "ferrule.lock"
    assert built(text, unlocked) == built(moved, unlocked)
    lock = tmp_path / "ferrule.lock"
    path.write_text(text, encoding="utf-8")
    write_any_lock(ferrule.build(ferrule.record(path), lock=unlocked), lock)
    assert built(text, lock) == built(moved, lock)


# Two circuits may meet at a coil or in an `Or`, and paths from one wire may meet at a
# terminal. `circuits_met` drops every row that lands on a terminal, so it also lists these
# allowed meetings. Two contactors may feed one overload, with or without screws.
MEET_PAST_TERMINALS = {
    **{
        f"screw, {name}": [[f"C1:{pin}", f"C2:{pin}"] for pin in ("2T1", "4T2", "6T3")]
        for name in (
            "reversing contactors",
            "two phases swapped at the screws",
            "a terminal among the screws",
        )
    },
    "strip, at the coil": [["LS1:14", "LS2:14"]],
    "cable, or": [["LS1:14", "LS2:14"]],
    "cable, or of three lines": [[f"C1:{pin}", f"C2:{pin}"] for pin in ("2T1", "4T2", "6T3")],
    "cable, group in an And and an Or": [
        [f"C1:{pin}", f"C2:{pin}"] for pin in ("2T1", "4T2", "6T3")
    ],
    "cable, two paths to one core": [["LS1:14", "LS2:14"]],
    "terminals, branch before": [["LS1:14", "LS2:14"]],
    "terminals, meet after": [["LS1:14", "LS2:14"]],
    "strip, or of two points": [["TS1:12", "TS2:12"]],
    "strip, or wire counts": [["LS1:14", "LS3:14"]],
    "strip, number on a terminal in an Or in error": [["LS1:14", "LS2:14"]],
    "spare terminal, Or branch on a bank terminal in error": [["LS1:14", "LS2:14"]],
    "spare terminal, Or branch in error": [["LS1:14", "LS2:14"]],
    **{
        f"strip, or, {name}": [["M1:14", "START:14"]]
        for name in (
            "seal-in",
            "seal-in, other order",
            "bank",
            "two ends",
            "room on one",
            "other row",
        )
    },
    **{
        f"strip, or, {name}": [["LS2:14", "M1:14", "START:14"]]
        for name in ("nested", "nested in an And", "three ends")
    },
    # On two rails, contacts join two supplies. On one rail the paths meet.
    **{
        f"strip, or wires, {name}, {rails}": [["LS1:14", end]]
        for name, end in (
            ("terminals only", "LS2:14"),
            ("terminals and a bank only", "LS2:14"),
            ("branches that start at a point", "LS2:14"),
        )
        for rails in ("two rails", "one rail")
    },
    "strip, or wires, contacts in one, two rails": [["LS1:14", "LS3:14", "LS4:14"]],
    "strip, or wires, contacts in one, one rail": [["LS1:14", "LS3:14", "LS4:14"]],
    **{
        f"strip, or meets, {name}": [["M1:14", "START:14"]]
        for name in (
            "two branches on one terminal",
            "two branches on one bank",
            "the end of the Or",
        )
    },
    **{f"bank terminal, {name}": [["M1:14", "START:14"]] for name in BANK_TERMINAL_OR},
    # The meetings that the paths-meet warning names.
    **{
        f"paths, {name}": [["M1:14", "START:14"]]
        for name in ("example", "named point", "skips the stop button", "a bank", "a comb")
    },
    "paths, three paths": [["M1:14", "START:14"], ["LS1:14", "LS2:14", "LS3:14"]],
    "paths, two starters on one rail": [["C1:14", "C2:14", "START1:14", "START2:14"]],
    "paths, a wire from a fuse": [["LS1:14", "LS2:14"]],
    "paths, a place farther along": [["M1:14", "START:14"], ["LS1:14", "LS2:14"]],
    "paths, a terminal at the end of an Or": [["M1:14", "START:14", "STOP:12"]],
    "paths, a terminal before the coil": [["LS1:14", "LS2:14", "LS3:14"]],
    "paths, two places at one coil": [["LS1:14", "LS2:14", "LS3:14", "LS4:14"]],
    "paths, a form C common": [["CR1:14", "LS2:14"]],
    "paths, two fuses": [["FU1:2", "FU2:2"]],
    "paths, a fuse on one path": [["LS1:14", "LS2:14"]],
    "paths, a fuse pinned to the place": [["FU1:2", "LS1:14", "LS2:14"]],
    "paths, a main pole and a switch": [["LS1:14", "M1:2T1"]],
    **{
        f"paths, {name}": [["LS1:14", "LS2:14"]]
        for name in (
            "two poles of one switch",
            "a ret= on the place",
            "a Return pin on the place",
            "a coil pinned to the place",
        )
    },
    "paths, an Or and a row": [["LS1:14", "M1:14", "START:14"]],
    "paths, an Or, a jumper row and a row": [["LS1:14", "M1:14", "START:14"]],
    **{
        f"paths, {name}": [["START2:14", "START:14", "TEST:14"]]
        for name in ("another row's Or", "another row's Or through a terminal")
    },
    # Contacts join two supplies here.
    **{
        f"supplies, {name}": [["LS1:14", "LS2:14"]]
        for name in ("two rails", "branches of an Or from two rails")
    },
    **{
        f"supplies, {name}": [["C1:14", "C2:14", "START1:14", "START2:14"]]
        for name in ("two starters on two rails", "two starters on one bank and two rails")
    },
    **{
        f"supplies, {name}": [["LS1:14", "LS2:14", "LS3:14"]]
        for name in ("another rail at the coil", "a switch pinned to the place")
    },
    "supplies, a fuse pinned from another rail": [["FU1:2", "LS1:14", "LS2:14"]],
    # The branches of one Or meet here. They get no warning, but their places still join points.
    **{
        f"one Or, {name}": [["M1:14", "START:14"]]
        for name in (
            "a terminal",
            "a bank",
            "two terminals of a bank",
            "one terminal of a bank",
            "banks that a comb joins",
            "terminals that a jumper row joins",
            "terminals that a jumper row joins the other way",
            "terminals that a jumper row joins through a third terminal",
            "a jumper row from the end of an Or that leaves from a terminal",
        )
    },
    "one Or, a nested Or": [["LS1:14", "M1:14", "START:14"]],
    "one Or, an Or inside a branch": [["LS2:14", "M1:14", "START:14"]],
    "one Or, a core": [["LS1:14", "LS2:14"]],
    "one Or, a fuse in a branch": [["FU1:2", "LS1:14"]],
    "one Or, branches that start at points": [["LS1:14", "LS2:14"]],
}


def test_every_path_that_may_meet_has_a_warning() -> None:
    # Guard for the list above: each entry for a paths drawing is a drawing that warns.
    assert {n for n in MEET_PAST_TERMINALS if n.startswith("paths, ")} == {
        f"paths, {name}" for name in PATHS_MEET
    }


@pytest.mark.parametrize("name", ORDERS)
def test_one_circuit_reaches_each_line_side(tmp_path: Path, name: str) -> None:
    assert circuits_met(tmp_path, ORDERS[name]) == MEET_PAST_TERMINALS.get(name, [])


def test_the_line_side_guard_sees_rows_that_join(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Guard for the test above: without the step that leaves rows out, the guard finds a place.
    monkeypatch.setattr(_Resolver, "_meet", lambda self: None)
    missed = [name for name, (text, _) in FEED_JOINED.items() if not circuits_met(tmp_path, text)]
    # The join puts both sides of LS1 on one point, so LS1 starts no circuit of its own.
    assert missed == ["one rail, straight and through a switch"]
    # LS1 and FU1 have both sides on one point here too.
    missed = [n for n, text in STRIP_TWO_CIRCUITS.items() if not circuits_met(tmp_path, text)]
    assert missed == ["passing through", "past a fuse"]


@pytest.mark.parametrize("text", PATHS_MEET.values(), ids=PATHS_MEET)
def test_a_paths_finding_is_the_same_in_any_order(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    forward = ferrule.build(ferrule.record(path), lock=lock)
    backward = ferrule.build(reverse(ferrule.record(path)), lock=lock)
    assert [str(f) for f in forward.findings] == [str(f) for f in backward.findings]
    for seed in (1, 2, 3):
        mixed = ferrule.build(shuffle(ferrule.record(path), seed), lock=lock)
        assert [str(f) for f in forward.findings] == [str(f) for f in mixed.findings]


def test_every_kind_of_connection_is_classed() -> None:
    # A kind that is not in the table would join two nodes, or fail to, with no rule for it.
    assert set(JOINING) == set(get_args(Kind))
    assert {kind for kind, how in JOINING.items() if how != "judged"} == DRAWN


@pytest.mark.parametrize("text", [case[0] for case in FEED_JOINED.values()], ids=list(FEED_JOINED))
def test_a_joined_rows_finding_is_the_same_in_any_order(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    forward = ferrule.build(ferrule.record(path), lock=lock)
    backward = ferrule.build(reverse(ferrule.record(path)), lock=lock)
    assert [str(f) for f in forward.findings] == [str(f) for f in backward.findings]


RET_TEXTS = {"pin": RET_PIN, "two rets": TWO_RETS, **RET_CASES}


@pytest.mark.parametrize("text", list(RET_TEXTS.values()), ids=list(RET_TEXTS))
def test_a_ret_finding_is_the_same_in_any_order(tmp_path: Path, text: str) -> None:
    # The frames of a finding about ret= are in the order of the file, not of the build.
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    forward = ferrule.build(ferrule.record(path), lock=lock)
    backward = ferrule.build(reverse(ferrule.record(path)), lock=lock)
    assert [str(f) for f in forward.findings] == [str(f) for f in backward.findings]


def test_the_reversed_order_is_really_different(tmp_path: Path) -> None:
    # Guard for the test above: reversing changes the order the wire list is in.
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    forward = ferrule.build(ferrule.record(path), lock=tmp_path / "none" / "ferrule.lock")
    backward = ferrule.build(reverse(ferrule.record(path)), lock=tmp_path / "none" / "ferrule.lock")
    assert [w.line for w in forward.wires] != [w.line for w in backward.wires]


# ── a jumpered .pin() and a label (review, blocking 1) ──────────────────


@pytest.mark.parametrize(
    "new",
    [
        '.pin(Return, TB2.N, jumpered=True).pin("4", AC_24V_B)',
        '.pin("4", AC_24V_B).pin(Return, TB2.N, jumpered=True)',
    ],
)
def test_a_label_moves_one_pin_out_of_a_jumpered_function(tmp_path: Path, new: str) -> None:
    _, built = build_text(tmp_path, tumbler((118, R5_8, new)))
    assert built.errors == []
    assert "R5-8:4" in printed(built.point("24vac-B").pins)
    assert {"R5-8:1", "R5-8:2", "R5-8:3"} <= set(printed(built.point("0vdc").pins))
    wires = printed([(w.number, w.start, w.end) for w in built.wires])
    assert ("24vac-B", "24vac-B", "R5-8:4") in wires
    links = {x.pins: x.fitted for x in built.links if x.device == "R5-8"}
    assert links[("2", "3")] is True
    assert links[("3", "4")] is False
    hints = [f.hint for f in built.findings if f.code == "link-left-out"]
    assert any("link 3-4" in h for h in hints)


def test_a_jumpered_label_that_a_function_moves_names_the_other_pin(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, tumbler((118, R5_8, R5_8 + ".pin(Return, AC_24V_B)")))
    # The coil returns were moved by a .pin(), not by a row, and the message says so.
    # The two .pin()s make one finding for each pin, with a frame for each .pin().
    pairs = [f for f in built.findings if f.code == "pin-two-points"]
    assert [f.message for f in pairs] == [
        f"Two .pin()s put R5-8:{n} on TB2.N and on 24vac-B, so it is on neither." for n in "1234"
    ]
    assert "linked-apart" not in [f.code for f in built.findings]
    finding = found(built.findings, "pin-two-points", path, 118)
    assert [f.where.line for f in finding.frames] == [118, 118]
    assert [caret_text(finding, i) for i in (0, 1)] == ["TB2.N", "AC_24V_B"]
    assert finding.hint == "keep 1 in one .pin() only"


def test_a_pin_that_agrees_with_a_symmetric_row_blames_the_other_pin(tmp_path: Path) -> None:
    edit = (119, "TB3[2], jumpered=True)", 'TB3[2], jumpered=True).pin("13", DC_24V)')
    path, built = build_text(tmp_path, tumbler(edit))
    assert [f.code for f in built.errors] == ["pin-two-points"]
    finding = found(built.findings, "pin-two-points", path, 119)
    assert finding.message == "R5-8:13 is already on 24vac-A"
    assert caret_text(finding) == "DC_24V"


# ── .pin()s that disagree (review of 184c1de) ───────────────────────────


def test_two_wrong_pins_do_not_vouch_for_each_other(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CROSS, "panel.py")
    assert codes(built) == [("pin-two-points", 14), ("pin-two-points", 15)]
    # The point the row puts R1:A1 on is named as the file names it.
    assert built.findings[0].message == "R1:A1 is already on X"
    assert caret_text(built.findings[0]) == "Y"
    on = printed({pin: p.pins for p in built.points for pin in p.pins})
    assert set(on["R1:A1"]) == {"LS1:14", "R1:A1"}
    assert set(on["R2:A1"]) == {"LS2:14", "R2:A1"}


@pytest.mark.parametrize(
    ("point", "token"), [("B", "B"), ("L2", "L2")], ids=["another as point", "a rail"]
)
def test_a_pin_on_a_pin_that_as_names(tmp_path: Path, point: str, token: str) -> None:
    # `as A` puts C1:2T1 on A, so a .pin() that names another point disagrees with the row.
    text = AS_PINNED + f'C1.pin("2T1", {point})\n'
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, line_of(text, 'C1.pin("2T1"'))
    assert finding.message == "C1:2T1 is already on A"
    assert caret_text(finding) == token
    # The .pin() is left out, so A stays apart from the other point.
    on = printed({pin: set(p.pins) for p in built.points for pin in p.pins})
    assert on["C1:2T1"] == {"C1:2T1", "MTR1:T1"}


def test_two_pins_onto_a_rail_do_not_join_it_to_another(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CROSS_RAIL, "panel.py")
    assert [f.code for f in built.errors] == ["pin-two-points", "pin-two-points"]
    assert {"R1:A1", "R2:A1"} <= set(printed(built.point("DC_24V").pins))
    assert not {"R1:A1", "R2:A1"} & set(printed(built.point("DC_0V").pins))


def test_a_pin_lost_in_the_middle_of_a_jumpered_run_cuts_the_rest_off(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, tumbler(CUT))
    cut = [f for f in built.findings if "can't reach" in f.message]
    assert [f.message.rsplit(" ", 1)[1] for f in cut] == ["R5-8:3", "R5-8:4"]
    assert cut[0].message.endswith("is not on TB2.N, so the jumper can't reach R5-8:3")
    assert caret_text(cut[0]) == '"1..4"'
    assert "R5-8:3" not in printed(built.point("0vdc").pins)
    # Links 1-2 and 2-3 are left out because 2 is lost, which the errors already say.
    hints = [f.hint for f in built.findings if f.code == "link-left-out"]
    assert not [h for h in hints if "link 1-2" in h or "link 2-3" in h]


def test_two_as_names_on_one_point_are_sorted(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_AS, "panel.py")
    assert [p.as_names for p in built.points if p.as_names] == [("A", "B")]
    _, backward = both_orders(tmp_path, TWO_AS)
    assert [p[4] for p in backward["points"] if p[4]] == [("A", "B")]


# ── a name on two points (review, blocking 2) ───────────────────────────


def test_two_supplies_with_one_name(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, tumbler((101, 'T1.x1("24vac-A")', 'T1.x1("24vdc")')))
    finding = found(built.findings, "number-two-points", path, 100)
    assert finding.message == "The name 24vdc is on two points."
    # A method call that is not in a chain is underlined with its receiver.
    assert [caret_text(finding, i) for i in (0, 1)] == ['PWS1.pos("24vdc")', "AC_24V_A"]
    # The other frame is the row that feeds TB3 from the second supply.
    assert [f.where.line for f in finding.frames] == [100, 165]


def test_a_rail_and_a_supply_with_one_name(tmp_path: Path) -> None:
    text = tumbler(
        (
            84,
            'PE = Rail.earth("PE")',
            'PE = Rail.earth("PE"); (X,) = Rail.supply("24vdc")',
        ),
        (200, "with power(TB2.P,", "with power(X,"),
    )
    path, built = build_text(tmp_path, text)
    finding = found(built.findings, "number-two-points", path, 84)
    assert finding.message == "The name 24vdc is on two points."
    assert [f.where.line for f in finding.frames] == [84, 100]
    assert "give each rail and supply output its own name" in finding.hint


def test_a_number_written_with_a_rails_name(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, tumbler((174, 'LS2("2")', 'LS2("0vdc")')))
    finding = found(built.findings, "number-two-points", path, 174)
    assert finding.message == "The number 0vdc is also the name of a rail or supply output."


@pytest.mark.parametrize("supply", ["rail", "supply output"])
def test_the_build_never_picks_the_name_of_a_rail_as_a_number(tmp_path: Path, supply: str) -> None:
    psu = 'PowerSupply("PWS1", volts_in="24vdc", volts_out="24vdc").pin("L", A).pin("N", B)'
    names = {
        "rail": ('Rail.supply("1", neutral="2", volts="24vdc")', ""),
        "supply output": ('Rail.supply("L", neutral="M", volts="24vdc")', f"PWS1 = {psu}"),
    }
    rail, device = names[supply]
    start, ret = ('PWS1.pos("1")', 'PWS1.neg("2")') if device else ("A", "B")
    text = (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        f'A, B = {rail}\nwith Location("M"):\n    {device or "pass"}\n'
        '    LS = [LimitSwitch(f"LS{n}") for n in (1, 2)]\n'
        '    LT = [PilotLight(f"LT{n}") for n in (1, 2)]\n'
        f'with Sheet("S"):\n    with power({start}, ret={ret}):\n'
        "        with wire(LS[0].no): load(LT[0])\n        with wire(LS[1].no): load(LT[1])\n"
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [p.name for p in built.points if p.origin == "derived"] == ["3", "4"]
    assert "number-two-points" not in {f.code for f in built.findings}
    assert built.highest_used == 4


def test_a_lock_number_with_a_rails_name(tmp_path: Path) -> None:
    lock = 'version = 2\n[wires]\n"TS2:2 > R3:A1" = "0vdc"\n'
    (tmp_path / "tumbler.ferrule.lock").write_text(lock, encoding="utf-8")
    _, built = build_text(tmp_path, tumbler())
    assert "number-two-points" not in {f.code for f in built.findings}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert lost.message.endswith("the number of that wire is 27. Another wire keeps 0vdc.")


def test_a_lock_number_that_a_row_writes_on_another_point(tmp_path: Path) -> None:
    (tmp_path / "panel.ferrule.lock").write_text(
        'version = 2\n[wires]\n"LS2:14 > LT2:X1" = "2"\n', encoding="utf-8"
    )
    text = (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\nwith Location("M"):\n'
        '    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
        '    LT1, LT2 = PilotLight("LT1"), PilotLight("LT2")\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        '        with wire(LS1.no("2")): load(LT1)\n        with wire(LS2.no): load(LT2)\n'
    )
    _, built = build_text(tmp_path, text, "panel.py")
    # The row wins, so the wire of the lock gets another number.
    assert "number-two-points" not in {f.code for f in built.findings}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert lost.message == (
        "The lock has 2 at LS2:14 and LT2:X1, and the number of that wire is 3. Another wire "
        "keeps 2."
    )


# ── a part that two rows join or bypass ─────────────────────────────────


def test_a_fuse_before_a_shared_common(tmp_path: Path) -> None:
    # Y1 is fed through FU2, and Y2 to Y4 straight from 24vdc. All four share V1.
    path, built = build_text(tmp_path, tumbler(*FUSED_COMMON))
    finding = found(built.findings, "rows-joined", path, 182)
    assert finding.level == "error"
    assert finding.problem == (
        "These lines come from different points, and PLC1:V1 would connect them."
    )
    assert "bypassed" not in [f.code for f in built.findings]


def test_a_switch_bypassed_by_a_second_row(tmp_path: Path) -> None:
    text = rows(1, 2, 3) + "        load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "bypassed", path, 14)
    assert caret_text(finding) == "LS1.no"
    assert "LS1.no" in finding.hint


# ── the checks, one at a time ───────────────────────────────────────────


def test_a_check_runs_alone_on_the_resolved_model(tmp_path: Path) -> None:
    text = rows(2, 3) + "    with power(DC_24V): load(R1)\n    with power(DC_12V): load(R1)\n"
    text = text.replace("with MAIN:\n", '(DC_12V,) = Rail.supply("DC_12V")\nwith MAIN:\n', 1)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    assert [(f.code, f.where.line) for f in two_sources(model)] == [("two-sources", 19)]
    assert two_sources in REGISTRY


def test_resolution_reports_nothing_itself(tmp_path: Path) -> None:
    # A build's findings are the recorder's, the lock's, the collector's and the checks'.
    path = tmp_path / "panel.py"
    path.write_text(
        ROWS.format(rows="") + "        with wire(LS1.no): load(R1)\n", encoding="utf-8"
    )
    project = ferrule.record(path)
    collected = collect(project)
    model = resolve(project, collected, read_lock(None))
    assert not hasattr(model, "findings")
    assert collected.findings == []


# ── the built project ───────────────────────────────────────────────────


def test_the_built_project_says_which_point_each_pin_is_on(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, tumbler())
    by_id = {p.id: p for p in built.points}

    def name_of(point: NodeId | None) -> str | None:
        assert point is not None
        return by_id[point].name

    horn = next(p for p in built.points if "HORN" in p.as_names)
    assert "AS1:A1" in printed(horn.pins)
    r5 = next(d for d in built.devices if d.tag == "R5-8")
    assert name_of(r5.points["13"]) == "24vac-A"
    # ch[4] is fed at 16 from 24vdc, and the wire leaving 12 is HORN.
    assert name_of(r5.points["16"]) == "24vdc"
    assert r5.points["12"] == horn.id
    assert {p.role for p in r5.parts} == {"Load", "Through"}
    for wire in built.wires:
        # A jumper bar has no number.
        assert wire.number == (None if wire.kind == "bar" else name_of(wire.point))


# ── the view that a device type's rule reads ────────────────────────────


def test_a_device_view_is_read_only(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    views = {view.tag: view for view in device_views(model)}
    c1 = views["C1"]
    assert c1.mounted == (views["OL1"], views["AUX1"])
    assert views["OL1"].host is c1
    assert [(use.part, use.written) for use in views["OL1"].uses] == [
        ("poles", 'OL1("L4,L5,L6")'),
        ("trip", 'OL1.trip.nc("17")'),
    ]
    # Mounting makes the point between C1's 2T1 and OL1's 1L1, and it has no number.
    point = c1.points["2T1"]
    assert point is not None
    assert (point.name, set(point.pins)) == (None, {"C1:2T1", "OL1:1L1"})
    with pytest.raises(AttributeError):
        c1.tag = "C9"  # ty: ignore[invalid-assignment]
    with pytest.raises(TypeError):
        c1.options["aux"] = None  # ty: ignore[invalid-assignment]


def test_a_device_view_lists_the_part_facts_and_the_stated_values(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    views = {view.tag: view for view in device_views(model)}
    t1 = views["T1"]
    assert (t1.part, t1.maker, t1.catalog) == (
        "PH50MLI",
        "Hammond",
        "HPS Imperator control transformer, 50 VA",
    )
    # AS1 is a generic Horn, whose class states no part.
    as1 = views["AS1"]
    assert (as1.part, as1.maker, as1.catalog) == (None, None, None)
    # T1's va=50 is one of the values that its declaration states.
    assert t1.values == tuple(project.device("T1").values)
    assert any(v.keyword == "va" for v in t1.values)
