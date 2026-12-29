"""Cable cores: the rows and declarations that name them.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from refused import refused
from test_build import build_all, build_text, caret_text, codes, found
from test_strips import (
    AT_THE_COIL,
    CHAIN,
    LS1,
    LS2,
    MISTAKE_TEXTS,
    OR_GOOD,
    OR_POINTS,
    R1,
    R1N,
    R2,
    R2N,
    THROUGH,
    TWO_CIRCUIT_TEXTS,
    TWO_ROWS,
    build_any,
    wires,
)
from texts import without_apart, without_ratings

from ferrule.built import BuiltProject
from ferrule.lock import new_terminals

CABLES = """\
CBL1 = Cable("CBL1", cores=24, ends=(PANEL, FIELD))
CBL2 = Cable("CBL2", "Motor", cores=[1, 2, 3, "GNYE"], ends=(PANEL, FIELD))
CBL3 = Cable("CBL3", "Prox", cores=["BN", "BU", "BK"], ends=(PANEL, FIELD))
"""

PRS1 = 'PRS1 = Sensor("PRS1")'
MTR1 = 'MTR1 = Motor("MTR1")'
PROX = "with power(P):\n    with wire(CBL3.BN, PRS1, CBL3.BK): load(R1)"
MOTOR = "with power(L1, L2, L3):\n    with wire(CBL2[1, 2, 3]): load(MTR1)"
# The rows that feed the return core and the earth core.
BU = "with power(N1): feed(CBL3.BU)"
GNYE = "with power(PE): feed(CBL2.GNYE)"


def drawing(devices: str, sheet: str, cables: str = CABLES) -> str:
    """Return a drawing file with rails, *cables*, *devices* in Field, and *sheet* in S.

    Line 6 holds the first cable. With the three cables in CABLES, line 10
    holds the first device.
    """
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'PANEL, FIELD = Location("Panel"), Location("Field")\n'
        'with PANEL: P, N1, N2 = Rail.supply("P", "N1", "N2", volts="24vac"); '
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
        'PE = Rail.earth("PE")\n'
        + cables
        + "with FIELD:\n"
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


# A strip with ten separate terminals and two banks.
BOARD = 'with PANEL: TB = Strip("TB", T=Terminals(10), A=Bank(2), B=Bank(2))\n'

TB10 = "name one terminal or bank for each line, in parentheses: TB.A, TB.B, TB[1] to TB[10]"

# One core that feeds five devices.
FIVE = [R1N.replace("R1", f"R{n}") for n in range(1, 6)]
FIVE_LOADS = "".join(f"        load(R{n})\n" for n in range(1, 6))
TWO_PROX = f"{R1N}\n{R2N}\n" + "\n".join(
    f'{tag} = Sensor("{tag}").pin(Return, CBL3.BU)' for tag in ("PRS1", "PRS2")
)
GOOD = {
    "prox": drawing(f"{R1N}\n{PRS1}.pin(Return, CBL3.BU)", f"{PROX}\n{BU}"),
    "motor": drawing(f"{MTR1}.pin(Earth, CBL2.GNYE)", f"{MOTOR}\n{GNYE}"),
    "five devices": drawing(
        "\n".join(FIVE), f"with power(P):\n    with wire(CBL1[1]):\n{FIVE_LOADS}"
    ),
    "two prox on one return core": drawing(
        TWO_PROX,
        f"with power(P):\n    with wire(PRS1): load(R1)\n    with wire(PRS2): load(R2)\n{BU}",
    ),
    "core to core": drawing(
        R1N, "with power(CBL1[2]): load(R1)\nwith power(P):\n    with wire(CBL1[1]): feed(CBL1[2])"
    ),
    "ret": drawing(R1, "with power(N1): feed(CBL1[2])\nwith power(P, ret=CBL1[2]): load(R1)"),
    "start and pin": drawing(
        f"{R1}.pin(Return, CBL1[2])", "with power(N1): feed(CBL1[2])\nwith power(P): load(R1)"
    ),
    "names of every kind": drawing(
        f"{R1N}\n{R2N}",
        "with power(P):\n"
        '    with wire(C.BU_WH, C["if"], C["24V"]): load(R1)\n'
        '    with wire(C["tag"], C[3]): load(R2)',
        'C = Cable("C", cores=["BU/WH", "if", "24V", "tag", 3], ends=(PANEL, FIELD))\n',
    ),
    "several named cores": drawing(
        f"{MTR1}.pin(Earth, PE)",
        'with power(L1, L2, L3):\n    with wire((C.BK, C.BU_WH, C["24V"])): load(MTR1)',
        'C = Cable("C", cores=["24V", "BK", "BU/WH"], ends=(PANEL, FIELD))\n',
    ),
    "named point": drawing(
        f"{LS1}\n{R1N}",
        "with power(P):\n    with wire(LS1.no, CBL1[5]) as A: ...\nwith power(A): load(R1)",
    ),
    "or": drawing(
        f"{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n"
        "    with wire(Or(And(LS1.no, CBL1[1]), And(LS2.no, CBL1[2])), CBL1[3]): load(R1)",
    ),
    "or of three lines": drawing(
        f'C1, C2 = Contactor("C1"), Contactor("C2")\n{MTR1}.pin(Earth, PE)\n'
        'for c in (C1, C2): c.pin("A1", P).pin("A2", N1)',
        "with power(L1, L2, L3):\n"
        "    with wire(Or(And(C1, CBL2[1, 2, 3]), C2), CBL1[1, 2, 3]): load(MTR1)",
    ),
    "feed and power of three cores": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(CBL2[1, 2, 3]):\n    with wire(CBL1[7, 9, 8]): load(MTR1)\n"
        "with power(L1, L2, L3): feed(CBL2[1, 2, 3])",
    ),
    "named points of three cores": drawing(
        f"{MTR1}.pin(Earth, PE)",
        'with power(L1, L2, L3):\n    with wire((C.BU_WH, C["24V"], C.RD)) as (X, Y, Z): ...\n'
        "with power(X, Y, Z): load(MTR1)",
        'C = Cable("C", cores=["24V", "RD", "BU/WH"], ends=(PANEL, FIELD))\n',
    ),
    "cable type, and one row for two cores": drawing(
        f"{PRS1}.pin(Return, CBL3.BU)\n{PRS1.replace('PRS1', 'PRS2')}.pin(Return, CBL4.BU)\n"
        f"{R1N}\n{R2N}",
        "with power(P, N1):\n    feed((CBL3.BN, CBL3.BU))\n    feed((CBL4.BN, CBL4.BU))\n"
        "with power(CBL3.BN):\n    with wire(PRS1, CBL3.BK): load(R1)\n"
        "with power(CBL4.BN):\n    with wire(PRS2, CBL4.BK): load(R2)",
        "from functools import partial\n"
        'ProxCable = partial(Cable, cores=["BN", "BU", "BK"], ends=(PANEL, FIELD))\n'
        'CBL3, CBL4 = ProxCable("CBL3"), ProxCable("CBL4")\n',
    ),
    "group of terminals": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3):\n    with wire((TB[1], TB[2], TB[3])): load(MTR1)",
        BOARD,
    ),
    "terminals by their numbers": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3):\n    with wire(TB[1, 2, 3], CBL2[3, 1, 2]): load(MTR1)",
        CABLES + BOARD,
    ),
    "terminals by their numbers in feed, power and as": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3): feed(TB[1, 2, 3])\n"
        "with power(TB[1, 2, 3]):\n    with wire(TB[4, 5, 6]) as (X, Y, Z): ...\n"
        "with power(X, Y, Z): load(MTR1)",
        BOARD,
    ),
    "group of a core, a terminal and a bank": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3):\n    with wire((CBL2[1], TB[2], TB.A)): load(MTR1)",
        CABLES + BOARD,
    ),
    "group on several lines of the file": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3):\n"
        "    with wire((\n            CBL3.BN,\n            TB[2],\n            CBL2.GNYE,\n"
        "        )): load(MTR1)",
        CABLES + BOARD,
    ),
    "group with a name of its own": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "MOTOR = (TB[1], CBL2[2], CBL3.BN)\nwith power(L1, L2, L3): feed(MOTOR)\n"
        "with power(MOTOR): load(MTR1)",
        CABLES + BOARD,
    ),
    "group in feed and power": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power((TB[1], CBL2[2], CBL3.BN)): load(MTR1)\n"
        "with power(L1, L2, L3): feed((TB[1], CBL2[2], CBL3.BN))",
        CABLES + BOARD,
    ),
    "groups in one power": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power((TB[1], CBL2[2]), TB[3]): load(MTR1)\n"
        "with power(L1, L2, L3): feed((TB[1], CBL2[2], TB[3]))",
        CABLES + BOARD,
    ),
    "cores with a name of their own": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "LEADS = CBL2[1, 2, 3]\nwith power(L1, L2, L3):\n    with wire(LEADS): load(MTR1)",
    ),
    "a range of numbers": drawing(
        f"{MTR1}.pin(Earth, PE)",
        "with power(L1, L2, L3):\n    with wire(TB[*range(1, 4)]): load(MTR1)",
        BOARD,
    ),
    "group of one": drawing(
        R1N, "with power(P):\n    with wire((TB[1],), CBL1[1,]): load(R1)", CABLES + BOARD
    ),
    "group and as": drawing(
        f"{R1N}\n{R2N}",
        "with power(P, N2):\n    with wire((TB[1], CBL3.BN)) as (A, B): ...\n"
        "with power(A): load(R1)\nwith power(B): load(R2)",
        CABLES + BOARD,
    ),
    "group in an And and an Or": drawing(
        f'C1, C2 = Contactor("C1"), Contactor("C2")\n{MTR1}.pin(Earth, PE)\n'
        'for c in (C1, C2): c.pin("A1", P).pin("A2", N1)',
        "with power(L1, L2, L3):\n"
        "    with wire(Or(And(C1, (TB[1], CBL2[1], TB.A)), And((TB[4], TB[5], CBL3.BN), C2))):\n"
        "        load(MTR1)",
        CABLES + BOARD,
    ),
}


@pytest.mark.parametrize("name", GOOD)
def test_good_drawings_have_no_error(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    assert [str(f) for f in built.findings if f.level == "error"] == []


def pairs(built: BuiltProject) -> list[str]:
    """Return each wire of the wire list as its two ends, in one order, sorted.

    The bars of a bank are no wires of the list, and are left out.
    """
    return sorted(
        " ".join(sorted((str(w.start), str(w.end)))) for w in built.wires if w.kind != "bar"
    )


# Each connection of a core is a line of the wire list.
WIRES = {
    "prox": "CBL3:BN P, CBL3:BN PRS1:BN, CBL3:BK PRS1:BK, CBL3:BK R1:A1, CBL3:BU N1, "
    "CBL3:BU PRS1:BU, N1 R1:A2",
    "motor": "CBL2:1 L1, CBL2:2 L2, CBL2:3 L3, CBL2:1 MTR1:T1, CBL2:2 MTR1:T2, CBL2:3 MTR1:T3, "
    "CBL2:GNYE PE, CBL2:GNYE MTR1:PE",
    "five devices": "CBL1:1 P, " + ", ".join(f"CBL1:1 R{n}:A1, N1 R{n}:A2" for n in range(1, 6)),
    "core to core": "CBL1:1 P, CBL1:1 CBL1:2, CBL1:2 R1:A1, N1 R1:A2",
    "ret": "CBL1:2 N1, CBL1:2 R1:A2, P R1:A1",
    "names of every kind": "C:BU/WH P, C:BU/WH C:if, C:24V C:if, C:24V R1:A1, C:tag P, C:3 C:tag, "
    "C:3 R2:A1, N1 R1:A2, N1 R2:A2",
    "several named cores": "C:BK L1, C:BU/WH L2, C:24V L3, C:BK MTR1:T1, C:BU/WH MTR1:T2, "
    "C:24V MTR1:T3, MTR1:PE PE",
    "feed and power of three cores": "CBL2:1 L1, CBL2:2 L2, CBL2:3 L3, CBL1:7 CBL2:1, CBL1:9 CBL2:2, "
    "CBL1:8 CBL2:3, CBL1:7 MTR1:T1, CBL1:9 MTR1:T2, CBL1:8 MTR1:T3, MTR1:PE PE",
    "named points of three cores": "C:BU/WH L1, C:24V L2, C:RD L3, C:BU/WH MTR1:T1, C:24V MTR1:T2, "
    "C:RD MTR1:T3, MTR1:PE PE",
    "terminals by their numbers": "TB:1 L1, TB:2 L2, TB:3 L3, CBL2:3 TB:1, CBL2:1 TB:2, "
    "CBL2:2 TB:3, CBL2:3 MTR1:T1, CBL2:1 MTR1:T2, CBL2:2 MTR1:T3, MTR1:PE PE",
    "cores with a name of their own": "CBL2:1 L1, CBL2:2 L2, CBL2:3 L3, CBL2:1 MTR1:T1, "
    "CBL2:2 MTR1:T2, CBL2:3 MTR1:T3, MTR1:PE PE",
    "a range of numbers": "TB:1 L1, TB:2 L2, TB:3 L3, TB:1 MTR1:T1, TB:2 MTR1:T2, TB:3 MTR1:T3, "
    "MTR1:PE PE",
    "group of terminals": "TB:1 L1, TB:2 L2, TB:3 L3, TB:1 MTR1:T1, TB:2 MTR1:T2, TB:3 MTR1:T3, "
    "MTR1:PE PE",
    "group of a core, a terminal and a bank": "CBL2:1 L1, TB:2 L2, L3 TB:11, CBL2:1 MTR1:T1, "
    "TB:2 MTR1:T2, TB:11 MTR1:T3, MTR1:PE PE",
    "group in feed and power": "TB:1 L1, CBL2:2 L2, CBL3:BN L3, TB:1 MTR1:T1, CBL2:2 MTR1:T2, "
    "CBL3:BN MTR1:T3, MTR1:PE PE",
    "groups in one power": "TB:1 L1, CBL2:2 L2, TB:3 L3, TB:1 MTR1:T1, CBL2:2 MTR1:T2, TB:3 MTR1:T3, "
    "MTR1:PE PE",
    "group of one": "P TB:1, CBL1:1 TB:1, CBL1:1 R1:A1, N1 R1:A2",
    "group and as": "P TB:1, CBL3:BN N2, TB:1 R1:A1, CBL3:BN R2:A1, N1 R1:A2, N1 R2:A2",
    "start and pin": "CBL1:2 N1, CBL1:2 R1:A2, P R1:A1",
    "or": "P LS1:13, P LS2:13, CBL1:1 LS1:14, CBL1:2 LS2:14, CBL1:1 CBL1:2, CBL1:1 CBL1:3, "
    "CBL1:3 R1:A1, N1 R1:A2",
}


@pytest.mark.parametrize("name", WIRES)
def test_each_connection_of_a_core_is_a_wire(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    expected = sorted(" ".join(sorted(pair.split())) for pair in WIRES[name].split(", "))
    assert pairs(built) == expected


def test_an_input_row_and_a_starter_row(tmp_path: Path) -> None:
    devices = (
        'PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n'
        'CB1, M1, OL1 = Breaker("CB1", poles=3), Contactor("M1").mount(OL := Overload("OL1")), OL\n'
        f"{PRS1}.pin(Return, CBL3.BU)\n{MTR1}.pin(Earth, CBL2.GNYE)"
    )
    sheet = (
        "with power(P):\n    with wire(CBL3.BN, PRS1, CBL3.BK): sense(PLC1.x[1])\n"
        "with power(L1, L2, L3):\n    with wire(CB1, M1, OL1, CBL2[1, 2, 3]): load(MTR1)\n"
        f"{BU}\n{GNYE}"
    )
    imports = "from ferrule.hardware.automationdirect import *\n"
    _, built = build_any(tmp_path, imports + drawing(devices, sheet))
    assert not [f for f in built.findings if f.code in ("line-count", "rows-joined", "not-fed")]
    expected = "CBL3:BN P, CBL3:BN PRS1:BN, CBL3:BK PRS1:BK, CBL3:BK PLC1:X1, CBL2:1 OL1:2T1, "
    expected += "CBL2:2 OL1:4T2, CBL2:3 OL1:6T3, CBL2:1 MTR1:T1, CBL2:2 MTR1:T2, CBL2:3 MTR1:T3"
    assert {" ".join(sorted(p.split())) for p in expected.split(", ")} <= set(pairs(built))


def test_a_core_marking_with_a_colon_is_one_warning(tmp_path: Path) -> None:
    # The wire list and the lock print the core as C:A:1, like the pin 1 of C:A.
    cables = 'C = Cable("C", cores=["A:1", "BU"], ends=(PANEL, FIELD))\n'
    _, built = build_any(tmp_path, drawing(R1N, "with power(P): load(R1)", cables))
    (warned,) = [f for f in built.findings if f.code == "name-colon"]
    assert (warned.level, warned.where.line, caret_text(warned)) == ("warning", 6, '"A:1"')
    assert warned.frames[0].label == "the lock and the wire list print this core as C:A:1"
    assert warned.hint == (
        'mark the core without a colon, such as "A1". C:A:1 reads like the pin 1 of C:A'
    )


def test_a_core_has_no_wire_limit(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, GOOD["five devices"], "panel.py")
    assert len([w for w in built.wires if "CBL1:1" in (str(w.start), str(w.end))]) == 6
    assert built.findings == []


def test_two_devices_on_one_core_list_its_wire_once(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, GOOD["two prox on one return core"], "panel.py")
    core = [p for p in pairs(built) if "CBL3:BU" in p]
    assert core == ["CBL3:BU N1", "CBL3:BU PRS1:BU", "CBL3:BU PRS2:BU"]


def test_the_cores_come_in_the_order_written(tmp_path: Path) -> None:
    text = drawing(f"{MTR1}.pin(Earth, PE)", MOTOR.replace("1, 2, 3", "3, 1, 2"))
    _, built = build_text(tmp_path, text, "panel.py")
    assert {"CBL2:3 L1", "CBL2:1 L2", "CBL2:2 L3", "CBL2:3 MTR1:T1"} <= set(pairs(built))


# ── A core for a return or an earth ─────────────────────────────────────

# Two ways to write one return core, and the device with each.
RETURNS = {
    "ret=": (R1, "with power(P, ret=CBL1[4]): load(R1)"),
    ".pin()": (f"{R1}.pin(Return, CBL1[4])", "with power(P): load(R1)"),
}


def return_text(form: str) -> str:
    device, row = RETURNS[form]
    return drawing(device, f"{row}\nwith power(N1): feed(CBL1[4])")


def facts(built: BuiltProject) -> tuple[object, ...]:
    """Return what a build derives, without the lines that its findings point at."""
    return (
        sorted((w.start, w.end, w.number or "") for w in built.wires),
        sorted((p.name or "", sorted(p.pins)) for p in built.points),
        sorted((f.code, f.level, f.problem or "", f.hint or "") for f in built.findings),
    )


def test_a_return_core_is_the_same_with_ret_and_with_pin(tmp_path: Path) -> None:
    _, ret = build_any(tmp_path, return_text("ret="))
    _, pin = build_any(tmp_path, return_text(".pin()"))
    assert facts(ret) == facts(pin)
    assert {"CBL1:4 N1", "CBL1:4 R1:A2"} <= set(pairs(ret))
    assert ret.findings == []


def test_one_feed_is_enough_for_every_device_on_a_return_core(tmp_path: Path) -> None:
    two = drawing(
        f"{R1}\n{R2}",
        "with power(P, ret=CBL1[4]):\n    load(R1)\n    load(R2)\nwith power(N1): feed(CBL1[4])",
    )
    _, built = build_any(tmp_path, two)
    assert built.findings == []
    assert [p for p in pairs(built) if "CBL1:4" in p] == [
        "CBL1:4 N1",
        "CBL1:4 R1:A2",
        "CBL1:4 R2:A2",
    ]


def test_a_core_that_only_pin_names_needs_a_feed(tmp_path: Path) -> None:
    text = drawing(f"{R1}.pin(Return, CBL3.BU)", "with power(P): load(R1)")
    path, built = build_any(tmp_path, text)
    assert "feed(CBL3.BU)" in found(built.findings, "not-fed", path, 10).hint


# ── A core against a separate terminal ──────────────────────────────────


def as_cable(text: str) -> str:
    """Return *text* with a cable TB in place of the strip TB of separate terminals."""
    made = re.search(r' *TB = Strip\("TB", T=Terminals\((\d+).*\n', text)
    if (
        made is None
        or text.count("Terminals(") > 1
        or re.search(r"TB\.[A-Z]|\bTB\b(?![\[ \"])", text)
    ):
        # A cable has no banks or wire limits, and a row does not name a bare cable.
        return ""
    cable = f'TB = Cable("TB", cores={made[1]}, ends=(MAIN, MAIN))\n'
    return text.replace(made[0], "    pass\n").replace("with MAIN:\n", f"{cable}with MAIN:\n")


AS_TERMINALS = {
    name: text
    for name, text in {
        "through": THROUGH,
        "two rows": TWO_ROWS,
        "chain": CHAIN,
        "at the coil": AT_THE_COIL,
        "or of two points": OR_POINTS,
        **{f"or, {name}": text for name, text in OR_GOOD.items()},
        **{f"two circuits, {name}": text for name, text in TWO_CIRCUIT_TEXTS.items()},
        **{f"{name} in error": text for name, text in MISTAKE_TEXTS.items()},
    }.items()
    if as_cable(text)
}


@pytest.mark.parametrize("name", AS_TERMINALS)
def test_a_core_follows_the_rules_of_a_terminal(tmp_path: Path, name: str) -> None:
    text = AS_TERMINALS[name]
    strip = re.sub(r"Terminals\((\d+)(, wires=\d+)?\)", r"Terminals(\1, wires=99)", text)
    _, as_strip = build_any(tmp_path, strip)
    _, as_core = build_any(tmp_path, as_cable(text))
    assert wires(as_core) == wires(as_strip)
    assert sorted((f.code, f.level) for f in as_core.findings) == sorted(
        (f.code, f.level) for f in as_strip.findings
    )


def test_the_rules_compared_include_each_one() -> None:
    assert {"through", "not fed in error", "not started in error"} <= set(AS_TERMINALS)
    assert len([n for n in AS_TERMINALS if n.startswith("two circuits")]) > 2
    assert len([n for n in AS_TERMINALS if n.startswith("or, ")]) > 2


ALL3 = "name one core for each line, in parentheses: CBL3.BN, CBL3.BU, CBL3.BK"
# Markings that are text. The last one is 6".
TEXT = """TEXT = Cable("TEXT", cores=["1", "tag", "BU/WH", '6"'], ends=(PANEL, FIELD))\n"""

# ── Two cores of one name joined ──────────────────────────────────────────

C12 = 'C = Cable("C", cores=12, ends=(PANEL, FIELD))\n'
THREE = "with power(L1, L2, L3):\n"
LOAD = THREE + "    with wire(C[1, 2, 3]): load(MTR1)\n"
MOTOR1 = f"{MTR1}.pin(Earth, PE)"
MOTORS = f"{MOTOR1}\n{MOTOR1.replace('MTR1', 'MTR2')}"
CONTACTORS = (
    'C1, C2 = Contactor("C1"), Contactor("C2")\n'
    'for c in (C1, C2): c.pin("A1", P).pin("A2", N1)\n' + MOTOR1
)
STRIP = 'TB = Strip("TB", A=Bank(2), J=Comb(), B=Bank(2), T=Terminals(5))\n'

# The devices, the sheet, the cores that each finding names, and how many frames each has.
JOINS = {
    "a row between them": (MOTOR1, LOAD + "with power(C[1]): feed(C[2])", ["C:1 and C:2"], 2),
    "the next name in the header": (
        MOTOR1,
        THREE + "    with wire(C[1, 2, 3], C[2, 3, 4]): load(MTR1)",
        ["C:1, C:2 and C:3"],
        3,
    ),
    "two headers": (
        f'CB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)\n{MOTORS}',
        THREE + "    with wire(CB1, C[1, 2, 3], C[2, 3, 4]): load(MTR1)\n"
        "    with wire(CB2, C[4, 5, 6], C[6, 7, 8]): load(MTR2)",
        ["C:1, C:2, C:3, C:4 and C:6"],
        5,
    ),
    "through a terminal": (
        STRIP + MOTOR1,
        LOAD + "with power(C[1]): feed(TB[5])\nwith power(TB[5]): feed(C[2])",
        ["C:1 and C:2"],
        2,
    ),
    "through banks": (
        STRIP + MOTOR1,
        LOAD + "with power(C[1]): feed(TB.A)\nwith power(C[2]): feed(TB.B)",
        ["C:1 and C:2"],
        2,
    ),
    "through a core": (
        MOTOR1,
        LOAD + "with power(C[1]): feed(C[7])\nwith power(C[2]): feed(C[7])",
        ["C:1 and C:2"],
        2,
    ),
    "a named point": (
        f"{R1N}\n{R2N}",
        "with power(L1, L2):\n    with wire(C[1, 2]) as (A, B): ...\n"
        "with power(A):\n    with wire(C[2]): load(R1)\nwith power(B): load(R2)",
        ["C:1 and C:2"],
        2,
    ),
    "crossed and back": (
        MOTOR1,
        THREE + "    with wire(C[1, 2, 3], CBL2[1, 2, 3], C[3, 2, 1]): load(MTR1)",
        ["C:1 and C:3"],
        2,
    ),
    "crossed in the header": (
        MOTOR1,
        THREE + "    with wire(C[1, 2, 3], C[3, 2, 1]): load(MTR1)",
        ["C:1 and C:3"],
        2,
    ),
    "fed, and a row between them": (
        MOTOR1,
        THREE + "    feed(C[1, 2, 3])\nwith power(C[1, 2, 3]): load(MTR1)\n"
        "with power(C[1]): feed(C[2])",
        ["C:1 and C:2"],
        2,
    ),
    "fed, and started in another order": (
        MOTOR1,
        THREE
        + "    feed(C[1, 2, 3])\nwith power(C[1, 2, 3]):\n    feed(C[2, 3, 1])\n    load(MTR1)",
        ["C:1, C:2 and C:3"],
        3,
    ),
    "fed twice in two orders": (
        MOTOR1,
        THREE + "    feed(C[1, 2, 3])\n    feed(C[3, 2, 1])\nwith power(C[1, 2, 3]): load(MTR1)",
        ["C:1", "C:3"],
        2,
    ),
    "branches of an Or": (
        CONTACTORS,
        THREE + "    with wire(Or(And(C1, C[1, 2, 3]), And(C2, C[2, 3, 1]))): load(MTR1)",
        ["C:1, C:2 and C:3"],
        6,
    ),
}
# The places of each form: cores of one cable, terminals of one strip, and both.
FORMS = {
    "cores": (C12, "C[{}]", "C:{}"),
    "terminals": (
        'with PANEL: C = Strip("C", T=Terminals(12, wires=9))\n',
        "C[{}]",
        "C:{}",
    ),
    "cores and terminals": (
        C12 + 'with PANEL: T = Strip("T", T=Terminals(12, wires=9))\n',
        "T[{}]",
        "T:{}",
    ),
}


def in_form(form: str, text: str) -> str:
    """Return *text* with its cores of C as the places of *form*. The even ones change."""
    _, place, _ = FORMS[form]

    def one(number: str) -> str:
        return (place if int(number) % 2 == 0 else "C[{}]").format(number)

    def group(match: re.Match[str]) -> str:
        numbers = match[1].split(", ")
        if form == "cores":
            return match[0]
        return one(numbers[0]) if len(numbers) == 1 else f"({', '.join(map(one, numbers))})"

    return re.sub(r"\bC\[([\d, ]+)\]", group, text)


JOIN_DRAWINGS = {
    f"{name}, {form}": drawing(devices, in_form(form, sheet), CABLES + FORMS[form][0])
    for name, (devices, sheet, _, _) in JOINS.items()
    for form in FORMS
}


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("name", JOINS)
def test_two_places_of_one_name_joined(tmp_path: Path, name: str, form: str) -> None:
    _, _, places, frames = JOINS[name]
    _, built = build_any(tmp_path, JOIN_DRAWINGS[f"{name}, {form}"])
    joined = [f for f in built.findings if f.level == "error"]
    assert {f.code for f in joined} == {"rows-joined"}

    def even(match: re.Match[str]) -> str:
        return FORMS[form][2].format(match[1]) if int(match[1]) % 2 == 0 else match[0]

    expected = [sorted(re.findall(r"\w+:\d+", re.sub(r"C:(\d+)", even, at))) for at in places]
    starts = "These lines come from different points, and "
    assert all(f.problem.startswith(starts) for f in joined)
    named = [sorted(re.findall(r"\w+:\d+", f.problem)) for f in joined]
    assert sorted(named) == sorted(expected)
    for finding in joined:
        assert "land them on terminals or cores that nothing joins" in finding.hint
        assert len(finding.frames) == frames
    # The build leaves the rows out, so no point has two rails.
    assert all(len(p.rails) < 2 for p in built.points)


@pytest.mark.parametrize(
    ("form", "carets"),
    [
        ("cores", ["1", "2", "3"]),
        ("terminals", ["C[1]", "C[2]", "C[3]"]),
        ("cores and terminals", ["C[1]", "T[2]", "C[3]"]),
    ],
)
def test_each_place_in_a_group_has_a_caret(tmp_path: Path, form: str, carets: list[str]) -> None:
    _, built = build_any(tmp_path, JOIN_DRAWINGS[f"the next name in the header, {form}"])
    (joined,) = [f for f in built.findings if f.level == "error"]
    assert [caret_text(joined, n) for n in range(3)] == carets


# ── Findings ────────────────────────────────────────────────────────────

ROW = "the row has 3 lines"
TOGETHER = "put the places in parentheses: "
# Devices, the sheet, the finding's code, its line, the text under its caret, and its hint.
MISTAKES = {
    "two circuits on one core": (
        R1N,
        "with power(P):\n    with wire(CBL1[1]): load(R1)\nwith power(L1): feed(CBL1[1])",
        "rows-joined",
        13,
        "CBL1[1]",
        "land them on terminals or cores that nothing joins",
    ),
    "not fed": (R1N, "with power(CBL3.BN): load(R1)", "not-fed", 12, "CBL3.BN", "feed(CBL3.BN)"),
    "not started": (
        R1N,
        "with power(P):\n    feed(CBL1[2])\n    load(R1)",
        "not-started",
        13,
        "CBL1[2]",
        "power(CBL1[2])",
    ),
    "three lines on one core": (
        f"{MTR1}.pin(Earth, PE)",
        MOTOR.replace("[1, 2, 3]", "[1]"),
        "line-count",
        13,
        "CBL2[1]",
        "this is 1 place: CBL2[1]. Add 2, and put all 3 in parentheses",
    ),
    "three lines on two cores": (
        f"{MTR1}.pin(Earth, PE)",
        MOTOR.replace("[1, 2, 3]", "[1, 2]"),
        "line-count",
        13,
        "CBL2[1, 2]",
        "the row has 3 lines, and these are 2 places: CBL2[1], CBL2[2]. Add 1",
    ),
    "three lines on named cores": (
        f"{MTR1}.pin(Earth, PE)",
        MOTOR.replace("CBL2[1, 2, 3]", "CBL3.BK"),
        "line-count",
        13,
        "CBL3.BK",
        "this is 1 place: CBL3.BK. Add 2, and put all 3",
    ),
    "more lines than cores": (
        f"{MTR1}.pin(Earth, PE)",
        "(Q,) = Rail.supply('Q')\nwith power(L1, L2, L3, Q): feed(CBL3.BN)\nwith power(L1, L2, L3): load(MTR1)",
        "line-count",
        13,
        "CBL3.BN",
        "this is 1 place: CBL3.BN. Add 3, and put all 4",
    ),
    "one line on two cores": (
        R1N,
        "with power(P):\n    with wire(CBL2[1, 2]): load(R1)",
        "line-count",
        13,
        "CBL2[1, 2]",
        "the row has 1 line, and these are 2 places: CBL2[1], CBL2[2]. Remove 1",
    ),
    "ret to several cores": (
        R1,
        "with power(P, ret=(CBL3.BU, CBL3.BK)): load(R1)\nwith power(N1, L1): feed((CBL3.BU, CBL3.BK))",
        "bad-item",
        12,
        "(CBL3.BU, CBL3.BK)",
        "write ret=CBL3.BU or ret=CBL3.BK",
    ),
    "pin to several cores": (
        f"{R1}.pin(Return, CBL2[1, 2])",
        "with power(P): load(R1)\nwith power(N1): feed(CBL2[1])\nwith power(N1): feed(CBL2[2])",
        "pin-target",
        10,
        "CBL2[1, 2]",
        "write CBL2[1] or CBL2[2]",
    ),
    "number on a core": (
        R1N,
        "with power(P):\n    with wire(CBL1[1]('7')): load(R1)",
        "label-point",
        13,
        "CBL1[1]('7')",
        "",
    ),
    "~ on a core": (
        R1N,
        "with power(P):\n    with wire(~CBL1[1]): load(R1)",
        "nc-point",
        13,
        "~CBL1[1]",
        "remove the ~",
    ),
    "bare cable in a row": (
        R1N,
        "with power(P):\n    load(R1)\n    with wire(CBL3): load(R1)",
        "bad-item",
        14,
        "CBL3",
        "CBL3.BN, CBL3.BU, CBL3.BK",
    ),
    "bare cable with ret=": (
        R1,
        "with power(P, ret=CBL3): load(R1)",
        "bad-item",
        12,
        "CBL3",
        "CBL3.BN, CBL3.BU, CBL3.BK",
    ),
    "bare cable in .pin()": (
        f"{R1}.pin(Return, CBL3)",
        "with power(P): load(R1)",
        "pin-target",
        10,
        "CBL3",
        "CBL3.BN, CBL3.BU, CBL3.BK",
    ),
    "~ on a bare cable": (
        R1N,
        "with power(P):\n    load(R1)\n    with wire(~CBL3): load(R1)",
        "nc-point",
        14,
        "~CBL3",
        "remove the ~ and name one core of CBL3",
    ),
    "number on a bare cable": (
        R1N,
        "with power(P):\n    load(R1)\n    with wire(CBL3('7')): load(R1)",
        "label-point",
        14,
        "CBL3('7')",
        "name one core of CBL3, and number the wire",
    ),
    "load on a core": (
        R1N,
        "with power(P):\n    load(R1)\n    load(CBL1[1])",
        "wrong-verb",
        14,
        "CBL1[1]",
        "feed(CBL1[1])",
    ),
    "sense on a core": (
        R1N,
        "with power(P):\n    load(R1)\n    sense(CBL3.BN)",
        "wrong-verb",
        14,
        "CBL3.BN",
        "feed(CBL3.BN)",
    ),
    "bare cable in load()": (
        R1N,
        "with power(P):\n    load(R1)\n    load(CBL3)",
        "bad-item",
        14,
        "CBL3",
        "end the row on a core with feed(); name one core: CBL3.BN, CBL3.BU, CBL3.BK",
    ),
    "bare cable of many cores": (
        R1N,
        "with power(P):\n    load(R1)\n    feed(CBL1)",
        "bad-item",
        14,
        "CBL1",
        "CBL1[1] to CBL1[24]",
    ),
}
WIRE = "with power(L1, L2, L3):\n    with wire({}): load(MTR1)"
FEED = "with power(L1, L2, L3):\n    load(MTR1)\n    feed({})"
FROM = "with power({}): load(MTR1)\nwith power(L1, L2, L3): feed((TB[1], TB[2], TB[3]))"
TB = BOARD.removeprefix("with PANEL: ")
# The sheet, what it names as a group, the code, the text under the caret, and the hint.
GROUPS = {
    "too few terminals": (
        WIRE,
        "(TB[1], TB[2])",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[1], TB[2]. Add 1",
    ),
    "too few numbers": (
        WIRE,
        "TB[4, 6]",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[4], TB[6]. Add 1",
    ),
    "too many terminals": (
        WIRE,
        "TB[1, 2, 3, 4]",
        "line-count",
        "",
        "these are 4 places: TB[1], TB[2], TB[3], TB[4]. Remove 1",
    ),
    "too few of a core and a terminal": (
        WIRE,
        "(TB[4], CBL2[2])",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[4], CBL2[2]. Add 1",
    ),
    "too few of a bank and a core": (
        WIRE,
        "(CBL3.BU, TB.A)",
        "line-count",
        "",
        ROW + ", and these are 2 places: CBL3.BU, TB.A. Add 1",
    ),
    "a terminal twice": (
        WIRE,
        "(TB[1], TB[1], TB[3])",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[1], TB[3]. Add 1",
    ),
    "a number twice": (
        WIRE,
        "TB[1, 1, 3]",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[1], TB[3]. Add 1",
    ),
    "a core twice": (
        WIRE,
        "CBL2[2, 2, 1]",
        "line-count",
        "",
        ROW + ", and these are 2 places: CBL2[2], CBL2[1]. Add 1",
    ),
    "a core twice by its name": (
        WIRE,
        "(CBL3.BN, TB[1], CBL3.BN)",
        "line-count",
        "",
        ROW + ", and these are 2 places: CBL3.BN, TB[1]. Add 1",
    ),
    "a bank twice": (
        WIRE,
        "(TB.A, TB.A, TB[1])",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB.A, TB[1]. Add 1",
    ),
    "twice in feed": (
        FEED,
        "(TB[1], TB[2], TB[1])",
        "line-count",
        "",
        ROW + ", and these are 2 places: TB[1], TB[2]. Add 1",
    ),
    "twice and enough": (
        WIRE,
        "(TB[1], TB[2], TB[1], TB[3])",
        "line-count",
        "",
        "write TB[1, 2, 3]",
    ),
    "twice in power": (
        FROM,
        "(TB[1], TB[2], TB[1])",
        "line-count",
        "",
        "name a different core, terminal or bank for each line, one that a row feeds",
    ),
    "no places": (WIRE, "()", "line-count", "", ROW + ", and this names no place. Name 3"),
    "no places in feed": (FEED, "()", "line-count", "", ROW + ", and this names no place. Name 3"),
    "no numbers": (WIRE, "TB[()]", "line-count", "", ROW + ", and this names no place. Name 3"),
    "too few in an Or": (
        WIRE,
        "Or(And(CB1, (TB[1], CBL2[1])), CB2)",
        "line-count",
        "(TB[1], CBL2[1])",
        ROW + ", and these are 2 places: TB[1], CBL2[1]. Add 1",
    ),
    "a group in a group": (
        WIRE,
        "((TB[1], TB[2]), CBL2[1])",
        "bad-item",
        "",
        "write (TB[1], TB[2], CBL2[1])",
    ),
    "numbers in a group": (
        WIRE,
        "(CBL2[1, 2], TB[3])",
        "bad-item",
        "",
        "write (CBL2[1], CBL2[2], TB[3])",
    ),
    "a group in a group in feed": (FEED, "(TB[1, 2], TB[3])", "bad-item", "", "write TB[1, 2, 3]"),
    "a group in a group in power": (
        FROM,
        "((TB[1], TB[2]), TB[3])",
        "bad-item",
        "",
        "write TB[1, 2, 3]",
    ),
    "in load()": (
        "with power(L1, L2, L3):\n    load(MTR1)\n    load({})",
        "(TB[1], CBL2[2], TB.A)",
        "wrong-verb",
        "",
        "on them with feed((TB[1], CBL2[2], TB.A))",
    ),
    "in sense()": (
        "with power(L1, L2, L3):\n    load(MTR1)\n    sense({})",
        "TB[1, 2, 3]",
        "wrong-verb",
        "",
        "feed(TB[1, 2, 3])",
    ),
    "in ret=": (
        "with power(P, ret={}): load(R1)\nwith power(L1, L2, L3): load(MTR1)\n"
        "with power(N1): feed(TB[1])",
        "(TB[1], CBL2[1])",
        "bad-item",
        "",
        "write ret=TB[1] or ret=CBL2[1]",
    ),
    "devices in load()": (
        "with power(L1, L2, L3):\n    load(MTR1)\nwith power(P): load({})",
        "(LS1, R1)",
        "endpoint-count",
        "load((LS1, R1))",
        "write one load() for each",
    ),
    "a device": (
        WIRE,
        "(TB[1], LS1, TB[2])",
        "bad-item",
        "LS1",
        "with power(A), wire(LS1): ...",
    ),
    "a device in feed": (FEED, "(TB[1], R1, TB[2])", "bad-item", "R1", "with power(A): feed(R1)"),
    "a rail and a core in power": (
        "with power({}): load(MTR1)\nwith power(L2): feed(CBL2[1])",
        "(L1, CBL2[1], L3)",
        "bad-item",
        "",
        "write power(L1, CBL2[1], L3)",
    ),
    "rails in power": (
        "with power({}): load(MTR1)",
        "(L1, L2, L3)",
        "bad-item",
        "",
        "write power(L1, L2, L3)",
    ),
    "a rail": (WIRE, "(TB[1], L2, TB[2])", "point-in-header", "L2", "start from it with power(L2)"),
    "a rail in feed": (FEED, "(TB[1], L2, TB[2])", "point-in-header", "L2", "with power(L2)"),
    "a name": (
        "with power(P):\n    with wire(TB[7]) as A: ...\nwith power(A): load(R1)\n" + WIRE,
        "(TB[1], A, TB[2])",
        "point-in-header",
        "A",
        "start from it with power(A)",
    ),
    "a bare strip": (WIRE, "(TB[1], TB, TB[2])", "bare-strip", "TB", "TB.A, TB.B, TB[3], TB[4]"),
    "a bare cable": (WIRE, "(TB[1], CBL3, TB[2])", "bad-item", "CBL3", "CBL3.BN, CBL3.BU"),
    "a string": (
        WIRE,
        "(TB[1], 'L2', TB[2])",
        "bad-item",
        "'L2'",
        "name a core, a terminal or a bank",
    ),
    "an Or": (
        WIRE,
        "(TB[1], Or(TB[4], TB[5]), TB[2])",
        "bad-item",
        "Or(TB[4], TB[5])",
        "name a core, a terminal or a bank",
    ),
    "a list": (WIRE, "[TB[1], TB[2], TB[3]]", "bad-item", "", "write TB[1, 2, 3]"),
    "a list in feed": (
        FEED,
        "[TB[1], CBL3.BN, TB.A]",
        "bad-item",
        "",
        "write feed((TB[1], CBL3.BN, TB.A))",
    ),
    "a list in power": (FROM, "[TB[1], TB[2], TB[3]]", "bad-item", "", "write power(TB[1, 2, 3])"),
    "a list in load()": (
        "with power(L1, L2, L3):\n    load(MTR1)\n    load({})",
        "[TB[1], TB[2], TB[3]]",
        "bad-item",
        "",
        "on them with feed(TB[1, 2, 3])",
    ),
    "a list in a group": (WIRE, "([TB[1], TB[2]], TB[3])", "bad-item", "", "write TB[1, 2, 3]"),
    "a list in ret=": (
        "with power(P, ret={}): load(R1)\nwith power(L1, L2, L3): load(MTR1)\n"
        "with power(N1): feed(TB[1])",
        "[TB[1], CBL2[1]]",
        "bad-item",
        "",
        "write ret=TB[1] or ret=CBL2[1]",
    ),
    "a switch in ret=": (
        "with power(P, ret={}): load(R1)\nwith power(L1, L2, L3): load(MTR1)\n"
        "with power(N1): feed(TB[2])",
        "(LS1, TB[2])",
        "bad-item",
        "",
        "write ret=TB[2]",
    ),
    "places in wire": (
        WIRE,
        "TB[1], TB[2], TB[3]",
        "line-count",
        "TB[1]",
        TOGETHER + "TB[1, 2, 3]",
    ),
    "places of three kinds in wire": (
        WIRE,
        "CBL2[1], TB[2], TB.A",
        "line-count",
        "CBL2[1]",
        TOGETHER + "(CBL2[1], TB[2], TB.A)",
    ),
    "places at the end of an And": (
        WIRE,
        "Or(And(CB1, TB[1], TB[2], TB[3]), CB2)",
        "line-count",
        "TB[1]",
        TOGETHER + "TB[1, 2, 3]",
    ),
    "two places in wire": (
        WIRE,
        "TB[1], TB[2]",
        "line-count",
        "TB[1]",
        "TB[1], TB[2]. Add 1, and put all 3 in parentheses",
    ),
    "six places in wire": (
        WIRE,
        "TB[1], TB[2], TB[3], CBL2[1], CBL2[2], CBL2[3]",
        "line-count",
        "TB[1]",
        "Remove 3, and put the other 3 in parentheses",
    ),
    "a bare strip for the lines": (
        WIRE,
        "TB",
        "bare-strip",
        "TB",
        "the row has 3 lines, so name a place for each: (TB[1], TB[2], TB[3])",
    ),
    "places in feed": (
        FEED,
        "TB[1], CBL2[2], TB.A",
        "endpoint-count",
        "feed(TB[1], CBL2[2], TB.A)",
        "if each place has a line of its own, write feed((TB[1], CBL2[2], TB.A)). If one line goes",
    ),
    "a place twice in feed": (
        FEED,
        "TB[1], TB[1], TB[2]",
        "endpoint-count",
        "feed(TB[1], TB[1], TB[2])",
        "line of its own, name each place once, in parentheses. If one line",
    ),
    "a place twice in a list": (WIRE, "[TB[1], TB[1]]", "bad-item", "", "name each place once"),
    "a place twice in load()": (
        "with power(L1, L2, L3):\n    load(MTR1)\n    load({})",
        "(TB[1], TB[1], TB[2])",
        "wrong-verb",
        "",
        "feed(); name each place once, in parentheses",
    ),
    "an empty list in a group": (
        WIRE,
        "(TB[1], TB[2], TB[3], [])",
        "bad-item",
        "",
        "write TB[1, 2, 3]",
    ),
    "an empty list in power": (
        FROM,
        "(TB[1], TB[2], TB[3], [])",
        "bad-item",
        "",
        "write TB[1, 2, 3]",
    ),
    "places in load()": (
        "with power(L1, L2, L3):\n    load(MTR1)\n    load({})",
        "TB[1], TB[2], TB[3]",
        "endpoint-count",
        "load(TB[1], TB[2], TB[3])",
        "write feed(TB[1, 2, 3])",
    ),
}


def group_devices(sheet: str) -> str:
    """Return the devices that the group in *sheet* is drawn with. Line 16 holds its first row."""
    relay = (
        R1 if "ret=" in sheet else R1N if "load(R1)" in sheet else "R1 = ControlRelay('R1').spare()"
    )
    breakers = "" if "CB1" in sheet else ".spare()"
    return (
        f"{TB}{MOTOR1}\n{relay}\nLS1 = LimitSwitch('LS1').spare()\n"
        f"CB1, CB2 = (Breaker(t, poles=3){breakers} for t in ('CB1', 'CB2'))"
    )


def group_case(name: str) -> tuple[str, str, str, int, str, str]:
    sheet, group, code, caret, hint = GROUPS[name]
    line = 16 + sheet[: sheet.index("{}")].count("\n")
    sheet = sheet.format(group)
    return (group_devices(sheet), sheet, code, line, caret or group, hint)


MISTAKES |= {f"group, {name}": group_case(name) for name in GROUPS}
# The errors that follow from a mistake. A pin with no good point has no wire, and a bare cable
# is wrong in a row with or without the ~ or the number.
ALSO = {
    "pin to several cores": ["unconnected-pin"],
    "bare cable in .pin()": ["unconnected-pin"],
    "~ on a bare cable": ["bad-item"],
    "number on a bare cable": ["bad-item"],
    # A power() whose only item is wrong starts no line.
    "group, a list in power": ["line-count"],
}
MISTAKE_DRAWINGS = {name: drawing(*case[:2]) for name, case in MISTAKES.items()}


@pytest.mark.parametrize("name", MISTAKES)
def test_mistake(tmp_path: Path, name: str) -> None:
    _, _, code, line, caret, hint = MISTAKES[name]
    path, built = build_any(tmp_path, MISTAKE_DRAWINGS[name])
    finding = found(built.findings, code, path, line)
    assert hint in finding.hint
    assert caret_text(finding) == caret
    if code == "wrong-verb":
        starts = ("a core, and ", "cores, terminals or banks, and ")
        assert finding.frames[0].label.startswith(starts)
    errors = [f.code for f in built.findings if f.level == "error"]
    assert sorted(errors) == sorted([] if code == "not-started" else [code, *ALSO.get(name, [])])


def test_a_message_prints_the_marking_and_a_hint_the_dot_name(tmp_path: Path) -> None:
    cable = 'C = Cable("C", cores=["BU/WH"], ends=(PANEL, FIELD))\n'
    two = drawing(
        f"{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(LS1.no): feed(C.BU_WH)\n    with wire(LS2.no): feed(C.BU_WH)\n"
        "with power(C.BU_WH): load(R1)",
        cable,
    )
    _, built = build_any(tmp_path, two)
    assert [f.code for f in built.findings] == ["paths-meet"]
    assert "C:BU/WH" in str(built.findings[0])
    _, built = build_any(tmp_path, drawing(R1N, "with power(C.BU_WH): load(R1)", cable))
    assert "feed(C.BU_WH)" in built.findings[0].hint


def test_the_lock_prints_the_marking(tmp_path: Path) -> None:
    cable = 'C = Cable("C", cores=["BU/WH"], ends=(PANEL, FIELD))\n'
    row = "with power(P): feed(TB.P)\nwith power(TB.P):\n    with wire(C.BU_WH, LS1.no): load(R1)"
    devices = f'TB = Strip("TB", P=Bank(2))\n{LS1}\n{R1N}'
    _, built = build_any(tmp_path, drawing(devices, row, cable))
    assert list(new_terminals(built)) == ["TB:P P", "TB:P C:BU/WH"]


@pytest.mark.parametrize(
    ("device", "row", "code", "line", "hint"),
    [
        (R1N, "with power(P): load(R1)\nwith power(P): feed(E1)", "bad-item", 13, "feed(C1.poles)"),
        (R1N, "with power(P): load(R1)\nwith power(E1): load(R1)", "bad-item", 13, "a rail"),
        (R1, "with power(P, ret=E1): load(R1)", "bad-item", 12, "give ret= one rail"),
        (f"{R1}.pin(Return, E1)", "with power(P): load(R1)", "pin-target", 10, "give a Rail"),
    ],
    ids=["feed", "power", "ret", "pin"],
)
def test_a_bare_link_between_ports(
    tmp_path: Path, device: str, row: str, code: str, line: int, hint: str
) -> None:
    cables = (
        "with PANEL: A, B = HMI('A').spare(), HMI('B').spare()\n"
        'E1 = Cable("E1", cores=4, ends=(A.ethernet, B.ethernet))\n'
    )
    path, built = build_any(tmp_path, drawing(device, row, cables))
    finding = next(f for f in built.findings if f.code == code)
    assert "rows do not name the cores of a link between ports; " in finding.hint
    assert hint in finding.hint


# A drawing, the code of its warning, and a part of the hint.
WARNED = {
    "two paths to one core": (
        drawing(
            f"{LS1}\n{LS2}\n{R1N}",
            "with power(P):\n    with wire(LS1.no): feed(CBL1[1])\n"
            "    with wire(LS2.no): feed(CBL1[1])\nwith power(CBL1[1]): load(R1)",
        ),
        "paths-meet",
        "land the rows on terminals or cores that nothing joins",
    ),
    "one rail on both sides of a coil": (
        drawing(
            f"{LS1}\n{R1}",
            "with power(P, ret=P):\n    with wire(LS1.no, CBL1[1]): load(R1)",
        ),
        "same-supply",
        "a terminal or core may lead off the drawing",
    ),
}


@pytest.mark.parametrize("name", WARNED)
def test_warning(tmp_path: Path, name: str) -> None:
    text, code, hint = WARNED[name]
    _, built = build_any(tmp_path, text)
    assert [(f.code, f.level) for f in built.findings] == [(code, "warning")]
    assert hint in built.findings[0].hint


@pytest.mark.parametrize(
    ("cores", "label", "hint"),
    [
        ("0", "0 is not a number of cores or a list of them", 'cores=["BN", "BU"]'),
        ("-1", "-1 is not a number of cores or a list of them", "how many cores"),
        ("True", "True is not a number of cores or a list of them", "how many cores"),
        ("2.5", "2.5 is not a number of cores or a list of them", "how many cores"),
        ("[]", "[] is not a number of cores or a list of them", "list their markings"),
        ("'BN'", "'BN' is not a number of cores or a list of them", "list their markings"),
        ("['BN', 'BN']", "two cores are marked BN", "its own marking"),
        ("[1, '1']", "two cores are marked 1", "its own marking"),
        ("[1, None]", "None is not a marking", "a number or a string"),
        ("[1, True]", "True is not a marking", "a number or a string"),
        ("['']", "'' is not a marking", "a number or a string"),
        ("['BU/WH', 'BU-WH']", "BU/WH and BU-WH would both be C.BU_WH", "change one marking"),
    ],
)
def test_mistake_in_cores(tmp_path: Path, cores: str, label: str, hint: str) -> None:
    text = drawing(
        R1N, "with power(P): load(R1)", f'C = Cable("C", cores={cores}, ends=(PANEL, FIELD))\n'
    )
    path, built = build_any(tmp_path, text)
    assert codes(built) == [("cable-cores", 6)]
    finding = found(built.findings, "cable-cores", path, 6)
    assert finding.frames[0].label == label
    assert hint in finding.hint


@pytest.mark.parametrize(
    ("core", "label", "hint"),
    [
        ('CBL1["18"]', "CBL1 has no CBL1['18']", "write CBL1[18]"),
        ('CBL1["1", "2"]', "CBL1 has no CBL1['1', '2']", "write CBL1[1, 2]"),
        ("CBL1[25]", "CBL1 has no CBL1[25]", "CBL1[1] to CBL1[24]"),
        ("CBL1[0]", "CBL1 has no CBL1[0]", "CBL1[1] to CBL1[24]"),
        ("CBL1[True]", "CBL1 has no CBL1[True]", "CBL1[1] to CBL1[24]"),
        (
            "CBL1[1, 25]",
            "CBL1 has no CBL1[25]",
            "for each line, in parentheses: CBL1[1] to CBL1[24]",
        ),
        (
            "CBL1[1, True]",
            "CBL1 has no CBL1[True]",
            "for each line, in parentheses: CBL1[1] to CBL1[24]",
        ),
        ("CBL1[[1]]", "names several cores in one item", "write CBL1[1]"),
        ("CBL1[[1, 2, 3]]", "names several cores in one item", "write CBL1[1, 2, 3]"),
        ("CBL1[range(1, 4)]", "names several cores in one item", "write CBL1[1, 2, 3]"),
        ("CBL1[1:3]", "names several cores in one item", "in parentheses: CBL1[1] to CBL1[24]"),
        ("CBL1[[]]", "names several cores in one item", "in parentheses: CBL1[1] to CBL1[24]"),
        ("CBL3['bn']", "CBL3 has no CBL3['bn']", "CBL3.BN, CBL3.BU, CBL3.BK"),
        ('CBL3["BN"]', "CBL3 has no CBL3['BN']", "write CBL3.BN"),
        ('CBL3["BN", "BU", "BX"]', "CBL3 has no CBL3['BX']", ALL3),
        ('CBL3["BK", "BN"]', "CBL3 has no CBL3['BK', 'BN']", "write (CBL3.BK, CBL3.BN)"),
        ("CBL3[1, 2]", "CBL3 has no CBL3[1]", ALL3),
        ("CBL3['BN':'BK']", "names several cores in one item", ALL3),
        ("CBL3[['BK', 'BU']]", "names several cores in one item", "write (CBL3.BK, CBL3.BU)"),
        ('TEXT["BU_WH", "1"]', "TEXT has no TEXT['BU_WH', '1']", 'write (TEXT.BU_WH, TEXT["1"])'),
        ('TEXT["BU_WH"]', "TEXT has no TEXT['BU_WH']", "write TEXT.BU_WH"),
        ('TEXT["tag", "BR"]', "TEXT has no TEXT['BR']", "in parentheses: TEXT["),
        ('CBL3["BN",]', "CBL3 has no CBL3['BN']", "write CBL3.BN"),
        ("CBL3.bn", "CBL3 has no CBL3.bn", "CBL3.BN, CBL3.BU, CBL3.BK"),
        ("CBL2.SHIELD", "CBL2 has no CBL2.SHIELD", "CBL2[3], CBL2.GNYE"),
        ("CBL2[1, 4]", "CBL2 has no CBL2[4]", "in parentheses: CBL2[1], CBL2[2]"),
        ("CBL2[1, 'GN']", "CBL2 has no CBL2['GN']", "in parentheses: CBL2[1], CBL2[2]"),
        ("CBL2[1, 'GNYE']", "CBL2 has no CBL2[1, 'GNYE']", "write (CBL2[1], CBL2.GNYE)"),
        ("CBL2['GNYE', 'GN', 'BN', 'BU', 'BK']", "CBL2 has no CBL2['GN']", "CBL2[3], CBL2.GNYE"),
        ("TEXT[1]", "TEXT has no TEXT[1]", 'write TEXT["1"]'),
        ("TEXT.tag2", "TEXT has no TEXT.tag2", 'TEXT["1"], TEXT["tag"], TEXT.BU_WH, TEXT["6\\""]'),
        ("NONE[1]", "NONE has no NONE[1]", "give the cable its cores, such as cores=4"),
        ("NONE[1, 2]", "NONE has no NONE[1]", "give the cable its cores, such as cores=4"),
        ("NONE.BN", "NONE has no NONE.BN", "give the cable its cores, such as cores=4"),
        ("PORTS[1]", "PORTS has no PORTS[1]", "use a cable between two Locations"),
        ("PORTS[1, 2]", "PORTS has no PORTS[1]", "use a cable between two Locations"),
    ],
)
def test_unknown_core_is_a_finding(tmp_path: Path, core: str, label: str, hint: str) -> None:
    cables = CABLES + (
        TEXT + 'NONE = Cable("NONE", ends=(PANEL, FIELD))\n'
        "with PANEL: A, B = HMI('A'), HMI('B')\n"
        'PORTS = Cable("PORTS", cores=4, ends=(A.ethernet, B.ethernet))\n'
    )
    caught = refused(build_all(tmp_path, drawing(R1N, f"with power(P): feed({core})", cables)))
    assert caught.frames[0].label == label
    assert hint in caught.hint


@pytest.mark.parametrize(
    "item",
    ['CBL1["1"]', 'CBL3["BN"]', 'CBL3["BN",]', "CBL1[[7]]", "CBL3[['BN']]", 'TEXT["BU_WH"]']
    + ["CBL1['1', '2', '3']", "CBL1[[1, 2, 3]]", "CBL1[range(1, 4)]", "CBL3[['BK', 'BN', 'BU']]"]
    + ['TEXT["BU_WH", "6\\"", "1"]', "TEXT[1, 'tag', 'BU/WH']", 'CBL3["BK", "BN", "BU"]']
    + ["TB['1']", "TB[[1]]", "TB['1', '2', '3']", "TB[[1, 2, 3]]", "TB[range(1, 4)]"],
)
def test_the_core_that_a_hint_writes_builds(tmp_path: Path, item: str) -> None:
    several = "," in item.replace('",]', "") or "range" in item
    devices = f"{MTR1}.pin(Earth, PE)\n{R1N}"
    rows = "with power(P): load(R1)\n" + MOTOR.replace("CBL2[1, 2, 3]", "{}")
    if not several:
        rows = "with power(P):\n    with wire({}): load(R1)\nwith power(L1, L2, L3): load(MTR1)"
    caught = refused(
        build_all(tmp_path, drawing(devices, rows.format(item), CABLES + TEXT + BOARD))
    )
    written = caught.hint.removeprefix("write ")
    _, built = build_any(tmp_path, drawing(devices, rows.format(written), CABLES + TEXT + BOARD))
    assert built.findings == []


@pytest.mark.parametrize(
    ("item", "label", "hint"),
    [
        ("TB[1, 20]", "TB has no TB[20]", TB10),
        ("TB[0, 1]", "TB has no TB[0]", TB10),
        ("TB[1, True]", "TB has no TB[True]", TB10),
        ("TB[1, '11']", "TB has no TB[1, '11']", "write TB[1, 11]"),
        ("TB[1, 'A']", "TB has no TB[1, 'A']", "write (TB[1], TB.A)"),
        ("TB[1:3]", "names several terminals in one item", TB10),
        ("TB[[1, 2]]", "names several terminals in one item", "write TB[1, 2]"),
        ("TB['1']", "TB has no TB['1']", "write TB[1]"),
        ("TB['[1]']", "TB has no TB['[1]']", "write TB[1]"),
        ("NO[1, 2]", "NO has no NO[1]", 'Strip("NO", T=Terminals(10))'),
        ("BB['X', 'Y']", "BB has no BB['X']", "bank for each line, in parentheses: BB.A"),
    ],
)
def test_unknown_terminal_is_a_finding(tmp_path: Path, item: str, label: str, hint: str) -> None:
    strips = BOARD + "with PANEL: NO, BB = Strip('NO'), Strip('BB', A=Bank(2))\n"
    caught = refused(build_all(tmp_path, drawing(R1N, f"with power(P): feed({item})", strips)))
    assert caught.frames[0].label == label
    assert hint in caught.hint


@pytest.mark.parametrize("item", ["TB[1]", "(TB[1], CBL1[1])", "CBL1[1, 2, 3]"])
def test_a_row_with_no_lines_has_one_finding(tmp_path: Path, item: str) -> None:
    sheet = f"with power(P): load(R1)\nwith power(): feed({item})"
    _, built = build_any(tmp_path, drawing(R1N, sheet, CABLES + BOARD))
    assert [f.code for f in built.findings if f.level == "error"] == ["power-empty"]


@pytest.mark.parametrize(
    ("item", "hint"),
    [
        ("()", ", and this names no place. Name 3 in parentheses"),
        ("(T1[1],)", ", and this is 1 place: T1[1]. Add 2"),
        ("(T1[1], T2[1], T1[1])", ", and these are 2 places: T1[1], T2[1]. Add 1"),
    ],
)
def test_too_few_places_for_the_lines(tmp_path: Path, item: str, hint: str) -> None:
    strips = "with PANEL: T1, T2 = (Strip(t, T=Terminals(1)) for t in ('T1', 'T2'))\n"
    sheet = f"with power(L1, L2, L3):\n    with wire({item}): load(MTR1)"
    _, built = build_any(tmp_path, drawing(MOTOR1, sheet, strips))
    (finding,) = [f for f in built.findings if f.level == "error"]
    assert finding.code == "line-count"
    assert finding.hint == f"{ROW}{hint}"


def test_a_branch_of_places_may_join_two_lines(tmp_path: Path) -> None:
    """Both branches hold places only, so the rows that meet are the only error."""
    sheet = (
        "with power(L1, L2): feed(CBL1[1, 2])\nwith power(CBL1[1, 2]):\n"
        "    with wire(Or(CBL1[3, 4], CBL1[2, 5])): feed(CBL1[6, 7])"
    )
    _, built = build_any(
        tmp_path, drawing(R1N, f"with power(P): load(R1)\n{sheet}", CABLES + BOARD)
    )
    assert [f.code for f in built.findings if f.level == "error"] == ["rows-joined"]


def test_a_thermocouple_passes_through_a_group(tmp_path: Path) -> None:
    devices = f'{R1N}\nTC1 = Thermocouple("TC1")'
    sheet = "with power(P): load(R1)\nwith power(TC1):\n    with wire(CBL1[1, 2]): feed(TB[1, 2])"
    _, built = build_any(tmp_path, drawing(devices, sheet, CABLES + BOARD))
    assert [f.code for f in built.findings if f.level == "error"] == []
    assert {"CBL1:1 TC1:+", "CBL1:2 TC1:-", "CBL1:1 TB:1", "CBL1:2 TB:2"} <= set(pairs(built))


@pytest.mark.parametrize(
    "name",
    [
        n
        for n, case in GROUPS.items()
        if re.search("write (?!one load)|with feed|parentheses: [T(]", case[4])
    ],
)
def test_the_group_that_a_hint_writes_builds(tmp_path: Path, name: str) -> None:
    sheet, group, _, _, _ = GROUPS[name]
    devices, drawn, *_ = group_case(name)
    _, built = build_any(tmp_path, drawing(devices, drawn))
    finding = next(f for f in built.findings if f.level == "error")
    written = re.split("write |on them with |parentheses: ", finding.hint)[
        -2 if ". If" in finding.hint else -1
    ]
    old = caret_text(finding)
    if "parentheses: " in finding.hint:
        old = re.findall(r"(?:\w+(?:\[\d\]|\.A)(?:, )?)+", group)[0]
    for choice in written.split(". If")[0].split(" or "):
        replaced = old
        if choice.startswith(("power(", "feed(")):
            replaced = re.findall(rf"\w+\({re.escape(group)}\)", drawn)[-1]
        elif choice.startswith("ret="):
            replaced = f"ret={old}"
        fixed = drawn.replace(replaced, choice)
        if choice == "ret=CBL2[1]":
            # The row feeds only TB[1].
            fixed = fixed.replace("feed(TB[1])", "feed(CBL2[1])")
        _, built = build_any(tmp_path, drawing(devices, fixed))
        assert [f for f in built.findings if f.level == "error"] == []


@pytest.mark.parametrize(
    ("name", "fixed"),
    [
        ("too few terminals", "(TB[1], TB[2], CBL3.BN)"),
        ("too many terminals", "TB[1, 2, 3]"),
        ("a number twice", "TB[1, 3, 2]"),
        ("no places", "(TB[4], TB[5], TB[6])"),
        ("two places in wire", "(TB[1], TB[2], TB[6])"),
        ("six places in wire", "(TB[1], TB[2], TB[3])"),
        ("a bare strip for the lines", "(TB[1], TB[2], TB[3])"),
        ("an Or", "(TB[1], TB[4], TB[2])"),
    ],
)
def test_following_a_hint_builds(tmp_path: Path, name: str, fixed: str) -> None:
    sheet, _, _, _, _ = GROUPS[name]
    _, built = build_any(tmp_path, drawing(group_devices(sheet), sheet.format(fixed)))
    assert [f for f in built.findings if f.level == "error"] == []


def test_a_bypassing_branch_that_holds_a_contact(tmp_path: Path) -> None:
    """The branch has its contact, so the hint does not ask for one."""
    row = "with power(P):\n    with wire(TB[1], Or(And(LS1.no, TB[1]), LS2.no)): load(R1)"
    devices = f"{TB.replace('(10)', '(10, wires=3)')}{LS1}\n{LS2}\n{R1N}"
    _, built = build_any(tmp_path, drawing(devices, row))
    (finding,) = [f for f in built.findings if f.code == "bypassed"]
    assert finding.hint == (
        "end the branch on another place than the one that it starts from, or remove the branch"
    )
    for fixed in (
        row.replace("LS1.no, TB[1]", "LS1.no, TB[2]"),
        row.replace("And(LS1.no, TB[1])", "LS1.no"),
    ):
        _, built = build_any(tmp_path, drawing(devices, fixed))
        assert [f for f in built.findings if f.level == "error"] == []


@pytest.mark.parametrize("kind", ["cores", "terminals"])
def test_the_places_in_a_message_do_not_follow_the_declarations(tmp_path: Path, kind: str) -> None:
    one, two = (
        (f'{tag} = Cable("{tag}", cores=12, ends=(PANEL, FIELD))\n' for tag in "CD")
        if kind == "cores"
        else (f'with PANEL: {tag} = Strip("{tag}", T=Terminals(12))\n' for tag in "CD")
    )
    row = "with power(L1):\n    feed(C[10])\n    feed(C[9])\nwith power(L2): feed(D[2])\n"
    row += "with power(C[10]): feed(D[2])\nwith power(C[9]): feed(D[2])"
    problems = []
    for cables in (one + two, two + one):
        _, built = build_any(tmp_path, drawing(R1N, f"with power(P): load(R1)\n{row}", cables))
        problems.append([f.problem for f in built.findings if f.code == "rows-joined"])
    assert problems[0] == problems[1]
    assert "C:9, C:10 and D:2" in problems[0][0]


def test_a_nested_list_with_other_items_has_no_form_to_paste(tmp_path: Path) -> None:
    sheet = WIRE.format("([TB[1], TB[2]], LS1, 'x')")
    _, built = build_any(tmp_path, drawing(group_devices(sheet), sheet))
    assert "remove the inner parentheses or brackets" in [f.hint for f in built.findings]


@pytest.mark.parametrize("item", ["feed(())", "feed(TB[()])"])
def test_one_line_needs_no_parentheses(tmp_path: Path, item: str) -> None:
    sheet = f"with power(P):\n    load(R1)\n    {item}"
    _, built = build_any(tmp_path, drawing(R1N, sheet, BOARD))
    assert [f.hint for f in built.findings] == [
        "the row has 1 line, and this names no place. Name 1"
    ]


@pytest.mark.parametrize(
    ("breaker", "row", "power"),
    [
        (
            "C2 = Contactor('C2').pin('A1', P).pin('A2', N1)",
            "Or(And(C2, TB[8]), LS1.no)",
            "L1, L2, L3",
        ),
        ("CB4 = Breaker('CB4', poles=2)", "Or(CB4, TB[2])", "L1, L2"),
    ],
)
def test_a_wrong_count_before_an_or_is_the_only_count(
    tmp_path: Path, breaker: str, row: str, power: str
) -> None:
    sheet = f"with power(P): load(R1)\nwith power({power}):\n    with wire(TB[1], {row}) as E: ..."
    sheet += "\nwith power(E): load(MTR1)"
    devices = f"{TB}{breaker}\n{MOTOR1}\n{LS1}\n{R1N}"
    _, built = build_any(tmp_path, drawing(devices, sheet))
    found_codes = [f.code for f in built.findings]
    assert "bypassed" not in found_codes
    assert found_codes.count("line-count") >= 1


# One place that starts several lines, the place that a row feeds, and the wires to the breaker.
SEVERAL = {
    "bank": ("TB.A, TB.A", "TB.A", "P TB:11, CB4:1 TB:11, CB4:3 TB:12"),
    "core": ("CBL1[1], CBL1[1]", "CBL1[1]", "CBL1:1 P, CB4:1 CBL1:1, CB4:3 CBL1:1"),
    "named bank": ("HOT, HOT", "TB.A", "P TB:11, CB4:1 TB:11, CB4:3 TB:12"),
    "bank, rail, bank": (
        "TB.A, L2, TB.A",
        "TB.A",
        "P TB:11, CB4:1 TB:11, CB4:3 L2, CB4:5 TB:12",
    ),
}


@pytest.mark.parametrize("name", SEVERAL)
def test_one_place_may_start_several_lines(tmp_path: Path, name: str) -> None:
    starts, fed, expected = SEVERAL[name]
    names = "XYZ"[: starts.count(",") + 1]
    sheet = f"with power(P): feed({fed})\nwith power({starts}):\n"
    sheet += f"    with wire(CB4) as ({', '.join(names)}): ..."
    devices = f"CB4 = Breaker('CB4', poles={len(names)})\nHOT = TB.A"
    for i, (point, load) in enumerate(zip(names, ("2", "4", "6"), strict=False), 1):
        sheet += f"\nwith power({point}): load(R{i})"
        devices += "\n" + R1N.replace("R1", f"R{i}")
        expected += f", CB4:{load} R{i}:A1, N1 R{i}:A2"
    _, built = build_any(tmp_path, drawing(devices, sheet, CABLES + BOARD))
    assert without_apart(without_ratings(built.findings)) == []
    assert pairs(built) == sorted(expected.split(", "))


def test_an_empty_list_in_a_group_is_the_only_error(tmp_path: Path) -> None:
    sheet = WIRE.format("(TB[1], TB[2], [])")
    _, built = build_any(tmp_path, drawing(group_devices(sheet), sheet))
    assert [f.code for f in built.findings if f.level == "error"] == ["bad-item"]


def test_a_pin_hint_names_a_rail(tmp_path: Path) -> None:
    devices = f"{R1}.pin(Return, (N1, N1, L1))"
    _, built = build_any(tmp_path, drawing(devices, "with power(P): load(R1)"))
    assert next(f for f in built.findings if f.code == "pin-target").hint == "write N1 or L1"


@pytest.mark.parametrize(
    ("args", "code", "hint"),
    [
        ("Return, (HOT, TB[2])", "pin-target", "write HOT or TB[2]"),
        ("{Return: [HOT, OUT]}", "pin-target", "write HOT or OUT"),
        ("Return, (HOT, TB[2, 3])", "pin-target", "write HOT or TB[2] or TB[3]"),
        ("{Return: N1}, HOT", "pin-extra", "remove HOT, or put it in the dict"),
    ],
)
def test_a_pin_hint_names_a_point_as_the_file_writes_it(
    tmp_path: Path, args: str, code: str, hint: str
) -> None:
    devices = f'{TB}(HOT,), OUT = Rail.supply("X1", volts="120vac"), TB[4]\n{R1}.pin({args})'
    _, built = build_any(tmp_path, drawing(devices, "with power(P): load(R1)"))
    assert next(f for f in built.findings if f.code == code).hint == hint


def test_a_pin_hint_names_only_points(tmp_path: Path) -> None:
    devices = f"{TB}LS1 = LimitSwitch('LS1').spare()\n{R1}.pin(Return, (LS1, TB[2], TB[3]))"
    sheet = "with power(P): load(R1)\nwith power(N1): feed(TB[2])"
    _, built = build_any(tmp_path, drawing(devices, sheet, CABLES))
    finding = next(f for f in built.findings if f.code == "pin-target")
    assert finding.hint == "write TB[2] or TB[3]"
    _, built = build_any(
        tmp_path, drawing(devices.replace("(LS1, TB[2], TB[3])", "TB[2]"), sheet, CABLES)
    )
    assert [f for f in built.findings if f.level == "error"] == []


def test_copying_a_cable_does_not_look_for_a_core(tmp_path: Path) -> None:
    with pytest.raises(AttributeError):
        build_text(tmp_path, drawing(R1N, "CBL3._x"), "panel.py")
    copied = drawing(R1N, "import copy\ncopy.copy(CBL3)\nwith power(P): load(R1)")
    assert build_any(tmp_path, copied)[1].findings == []


@pytest.mark.parametrize(
    "marking",
    [
        "1A",
        "_A",
        "+24V",
        "for",
        "None",
        "tag",
        "cores",
        "ends",
        "shield",
        "where",
        "spare",
        "description",
    ],
)
def test_a_marking_with_no_dot_name_has_brackets(tmp_path: Path, marking: str) -> None:
    cable = f'C = Cable("C", cores=["{marking}", "BN"], ends=(PANEL, FIELD))\n'
    row = f'with power(P):\n    with wire(C["{marking}"], C.BN): load(R1)'
    _, built = build_any(tmp_path, drawing(R1N, row, cable))
    assert built.findings == []
    assert f"C:{marking} P" in pairs(built) or f"P C:{marking}" in pairs(built)


@pytest.mark.parametrize(
    "other",
    ['CBL1 = LimitSwitch("CBL1").spare()', 'T = Strip("CBL1", T=Terminals(2))'],
    ids=["device", "strip"],
)
def test_a_tag_is_one_thing_when_rows_name_the_cores(tmp_path: Path, other: str) -> None:
    device = other.replace("CBL1 = ", "D = ")
    row = "with power(P):\n    with wire(CBL1[1]): load(R1)"
    path, built = build_any(tmp_path, drawing(f"{R1N}\n{device}", row))
    finding = found(built.findings, "duplicate-tag", path, 6)
    assert "give the cable a tag of its own" in finding.hint
    assert [f.where.line for f in finding.frames] == [6, 11]
    _, built = build_any(tmp_path, drawing(f"{R1N}\n{device}", "with power(P): load(R1)"))
    assert "duplicate-tag" not in [f.code for f in built.findings]


# ── What does not change ────────────────────────────────────────────────


def test_a_cable_that_no_row_names_changes_nothing(tmp_path: Path) -> None:
    _, with_cables = build_any(tmp_path, drawing(R1N, "with power(P): load(R1)"))
    _, without = build_any(tmp_path, drawing(R1N, "with power(P): load(R1)", ""))
    assert wires(with_cables) == wires(without)
    assert with_cables.findings == without.findings == []


def test_a_cable_may_come_after_the_locations(tmp_path: Path) -> None:
    last = drawing(R1N, "with power(P):\n    with wire(CBL1[1]): load(R1)")
    first, rest = last.split('with Sheet("S"):\n')
    moved = first.replace(CABLES, "") + CABLES + 'with Sheet("S"):\n' + rest
    _, before = build_any(tmp_path, last)
    _, after = build_any(tmp_path, moved)
    assert before.findings == after.findings == []
    assert facts(before) == facts(after)
