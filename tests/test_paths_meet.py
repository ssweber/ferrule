"""Rows that reach one terminal by different paths from one wire: the `paths-meet` warning.

test_resolve.py builds the same texts with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text, steady
from test_cables import drawing as with_cables
from test_ret import panel
from test_strips import FORM_C, wires
from texts import without_ratings

import ferrule

TB1 = 'TB1 = Strip("TB1", T=Terminals(8, wires=6), A=Bank(4), J=Comb(), B=Bank(4))'
MOTOR = (
    'M1 = Contactor("M1", aux="NO").spare("poles")\n'
    'START, STOP = LimitSwitch("START"), TempSwitch("STOP")'
)
LOAD = "with power(TB1[4], ret=N1): load(M1)\n"


def switch(tag: str) -> str:
    return f'{tag} = LimitSwitch("{tag}")'


R1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")'
LS1, LS2, LS3 = switch("LS1"), switch("LS2"), switch("LS3")


def text(rows: str, more: str = "") -> str:
    """Return a drawing with a starter's devices, the devices in *more* and *rows*."""
    return panel(f"{TB1}\n{MOTOR}\n{more}".rstrip(), rows)


def stopped(first: str, second: str, at: str = "TB1[4]", to: str = "TB1[4]") -> str:
    """Return the rows of a starter: *first* lands on *at* and *second* on *to*, after STOP."""
    return (
        "with power(P):\n    with wire(TB1[1], STOP.nc):\n"
        f"        with wire({first}): feed({at})\n        with wire({second}): feed({to})\n"
    )


def plain(rows: str, devices: str) -> str:
    """Return a drawing with the strip, R1, *devices* and *rows*. TB1[4] feeds R1."""
    return panel(f"{TB1}\n{R1}\n{devices}", f"{rows}\nwith power(TB1[4]): load(R1)")


def starters(rail: str, strip: str = "TB1[4]") -> str:
    """Return the rows of two starters on one terminal. The second one starts from *rail*."""
    rows = ""
    for n, start in ((1, "P"), (2, rail)):
        rows += (
            f"with power({start}):\n    with wire(STOP{n}.no):\n"
            f"        with wire(START{n}.no): feed({strip})\n"
            f"        with wire(C{n}.no): feed({strip})\n"
        )
    return panel(
        f"{TB1}\n"
        + "\n".join(switch(f"{t}{n}") for n in (1, 2) for t in ("STOP", "START", "C"))
        + f"\n{R1}",
        rows + f"with power({strip}): load(R1)",
    )


def two(devices: str = "", more: str = "", load: str = R1) -> str:
    """Return a drawing with LS1 and LS2 from P onto TB1[4], *devices* and the rows *more*."""
    return panel(
        f"{TB1}\n{LS1}\n{LS2}\n{load}\n{devices}".rstrip(),
        "with power(P):\n    with wire(LS1.no): feed(TB1[4])\n    with wire(LS2.no): feed(TB1[4])\n"
        + more,
    )


def or_starter(*branches: str, rows: str = "", more: str = "") -> str:
    """Return a starter whose Or has *branches*, after STOP, with *rows* and the devices in *more*.

    Each line of *rows* that starts with eight spaces is a row from STOP.
    """
    return text(
        "with power(P, ret=N1):\n    with wire(TB1[1], STOP.nc):\n"
        f"        with wire(Or({', '.join(branches)})): load(M1)\n{rows}",
        more,
    )


def lamp_test(branch: str) -> str:
    """Return a starter whose Or makes RUN on TB1[4], and a horn row with `Or(branch, RUN)`.

    Both rows start from S2 on TB1[2], so that no screw gets three wires.
    """
    return panel(
        f'{TB1}\nM1 = Contactor("M1").spare("poles")\nSTOP = TempSwitch("STOP")\n'
        'START, START2, TEST = LimitSwitch("START"), LimitSwitch("START2"), LimitSwitch("TEST")\n'
        'H1 = Horn("H1")',
        "with power(P, ret=N1):\n    with wire(TB1[1], STOP.nc, TB1[2]) as S2:\n"
        "        with wire(Or(And(START.no, TB1[4]), And(START2.no, TB1[4]))) as RUN: load(M1)\n"
        f"with power(S2, ret=N1):\n    with wire(Or({branch}, RUN)): load(H1)",
    )


FEED_R1 = "with power(TB1[4]): load(R1)\n"
HOLD = "TB1[3], M1.aux"
START_4, HOLD_4 = "And(START.no, TB1[4])", "And(TB1[3], M1.aux, TB1[4])"
HOLD_5 = "And(TB1[3], M1.aux, TB1[5])"
# A jumper row: a plain wire from TB1[4] to TB1[5], with no part between them.
JUMPER_4_5 = "with power(TB1[4]): feed(TB1[5])\n"
EXAMPLE = text(stopped("START.no", HOLD) + LOAD)
NAMED = text(
    LOAD + "with power(P):\n    with wire(TB1[1], STOP.nc) as W3: ...\n"
    f"with power(W3):\n    with wire({HOLD}): feed(TB1[4])\n"
    "with power(W3):\n    with wire(START.no): feed(TB1[4])"
)
THREE = text(
    stopped("START.no", HOLD)
    + LOAD
    + "with power(P):\n    with wire(LS1.no): feed(TB1[5])\n    with wire(LS2.no): feed(TB1[5])\n"
    "    with wire(LS3.no): feed(TB1[5])\n"
    "with power(TB1[5]): load(R1)",
    f"{LS1}\n{LS2}\n{LS3}\n{R1}",
)
SKIPS = text(
    "with power(P):\n    with wire(TB1[1], STOP.nc, START.no): feed(TB1[4])\n"
    f"    with wire({HOLD}): feed(TB1[4])\n{LOAD}"
)
BANK = text(stopped("START.no", HOLD, "TB1.A", "TB1.A") + LOAD.replace("[4]", ".A"))
COMB = text(stopped("START.no", HOLD, "TB1.A", "TB1.B") + LOAD.replace("[4]", ".B"))
# The rows of a drawing, and the message of each warning.
MEET = {
    "example": (EXAMPLE, ["2 paths from STOP:12 lead to TB1:4: START.no / TB1:3, M1.aux"]),
    "named point": (NAMED, ["2 paths from W3 lead to TB1:4: START.no / TB1:3, M1.aux"]),
    "three paths": (
        THREE,
        [
            "2 paths from STOP:12 lead to TB1:4: START.no / TB1:3, M1.aux",
            "3 paths from P lead to TB1:5: LS1.no / LS2.no / LS3.no",
        ],
    ),
    "skips the stop button": (
        SKIPS,
        ["2 paths from P lead to TB1:4: TB1:1, STOP.nc, START.no / TB1:3, M1.aux"],
    ),
    "a bank": (BANK, ["2 paths from STOP:12 lead to TB1:A: START.no / TB1:3, M1.aux"]),
    "a comb": (COMB, ["2 paths from STOP:12 lead to TB1:A and TB1:B: START.no / TB1:3, M1.aux"]),
    "two starters on one rail": (
        starters("P"),
        [
            "4 paths from P lead to TB1:4: STOP1.no, C1.no / STOP1.no, START1.no / STOP2.no, C2.no / STOP2.no, START2.no"
        ],
    ),
    "a wire from a fuse": (
        plain(
            "with power(P):\n    with wire(FU1):\n"
            "        with wire(LS1.no): feed(TB1[4])\n        with wire(LS2.no): feed(TB1[4])",
            f'FU1 = Fuse("FU1")\n{LS1}\n{LS2}',
        ),
        ["2 paths from FU1:2 lead to TB1:4: LS1.no / LS2.no"],
    ),
    "a place farther along": (
        text(
            stopped("START.no", HOLD)
            + LOAD
            + "with power(TB1[4]):\n    with wire(LS1.no): feed(TB1[5])\n"
            "    with wire(LS2.no): feed(TB1[5])\nwith power(TB1[5]): load(R1)",
            f"{LS1}\n{LS2}\n{R1}",
        ),
        [
            "2 paths from STOP:12 lead to TB1:4: START.no / TB1:3, M1.aux",
            "2 paths from M1:14 lead to TB1:5: TB1:4, LS1.no / TB1:4, LS2.no",
        ],
    ),
}
R2 = R1.replace("R1", "R2")
LS4 = switch("LS4")
# A device type with two poles on one contact part, and one with a form C contact.
TYPES = """from dataclasses import dataclass
from ferrule.device import Device
from ferrule.parts import Contact, Load
@dataclass(kw_only=True)
class TwoPole(Device):
    contact = Contact(no=[("1", "2"), ("3", "4")], default=True)
@dataclass(kw_only=True)
class FormC(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("11", "14"), nc=("11", "12"))
MAIN = """
COMMON = (
    "with power(P):\n    load(CR1.coil)\n    with wire(LS1.no) as X: ...\n"
    "with power(X):\n    with wire(CR1.contact.no): feed(TB1[4])\n    with wire(CR1.contact.nc): load(R2)\n"
    "with power(P):\n    with wire(LS2.no): feed(TB1[4])"
)
TO_R1 = "2 paths from P lead to TB1:4: LS1.no / LS2.no"
MEET |= {
    "a terminal at the end of an Or": (
        text(
            "with power(P):\n    with wire(Or(And(START.no, TB1[2]), M1.aux)): feed(TB1[4])\n"
            f"    with wire(LS1.no, STOP.nc): feed(TB1[4])\n{LOAD}",
            LS1,
        ),
        ["3 paths from P lead to TB1:4: LS1.no, STOP.nc / M1.aux / START.no, TB1:2"],
    ),
    "a terminal before the coil": (
        two(LS3, f"    with wire(LS3.no, TB1[7]): load(R1)\n{FEED_R1}"),
        ["3 paths from P lead to TB1:4: LS1.no / LS2.no / LS3.no, TB1:7"],
    ),
    "two places at one coil": (
        two(
            f"{LS3}\n{LS4}",
            "    with wire(LS3.no): feed(TB1[5])\n    with wire(LS4.no): feed(TB1[5])\n"
            f"{FEED_R1}with power(TB1[5]): load(R1)",
        ),
        [
            "4 paths from P lead to TB1:4: LS1.no / LS2.no / LS3.no, TB1:5 / LS4.no, TB1:5",
            "4 paths from P lead to TB1:5: LS1.no, TB1:4 / LS2.no, TB1:4 / LS3.no / LS4.no",
        ],
    ),
    "a form C common": (
        plain(COMMON, f'CR1 = FormC("CR1").pin(Return, N1)\n{R2}\n{LS1}\n{LS2}').replace(
            "MAIN = ", TYPES, 1
        ),
        ["2 paths from P lead to TB1:4: LS1.no, CR1.contact.no / LS2.no"],
    ),
    "two poles of one switch": (
        plain(
            "with power(P, P):\n    with wire(S2) as (A, B): ...\n"
            "with power(A):\n    with wire(LS1.no): feed(TB1[4])\n"
            "with power(B):\n    with wire(LS2.no): feed(TB1[4])",
            f'S2 = TwoPole("S2")\n{LS1}\n{LS2}',
        ).replace("MAIN = ", TYPES, 1),
        ["2 paths from P lead to TB1:4: S2, LS1.no / S2, LS2.no"],
    ),
    # A load accepts these rows with no finding, so at a terminal they are only this warning.
    "two fuses": (
        plain(
            "with power(P):\n    with wire(FU1): feed(TB1[4])\n    with wire(FU2): feed(TB1[4])",
            'FU1 = Fuse("FU1")\nFU2 = Fuse("FU2")',
        ),
        ["2 paths from P lead to TB1:4: FU1 / FU2"],
    ),
    "a fuse pinned to the place": (
        two('FU1 = Fuse("FU1").pin("1", P).pin("2", TB1[4])', FEED_R1),
        ["2 paths from P lead to TB1:4: LS1.no / LS2.no"],
    ),
    "a main pole and a switch": (
        plain(
            "with power(P, P, P):\n    with wire(M1) as (A, B, C): ...\n"
            "with power(A): feed(TB1[4])\nwith power(P):\n    with wire(LS1.no): feed(TB1[4])",
            f'M1 = Contactor("M1", aux="NO").spare("aux", "A1", "A2", "4T2", "6T3")\n{LS1}',
        ),
        ["2 paths from P lead to TB1:4: LS1.no / M1.poles"],
    ),
    "a fuse on one path": (
        plain(
            "with power(P):\n    with wire(FU1, LS1.no): feed(TB1[4])\n"
            "    with wire(LS2.no): feed(TB1[4])",
            f'FU1 = Fuse("FU1")\n{LS1}\n{LS2}',
        ),
        ["2 paths from P lead to TB1:4: FU1, LS1.no / LS2.no"],
    ),
    # These connections bring no current to TB1[4].
    "a ret= on the place": (
        two(load=R1.replace(".pin(Return, N1)", ""), more="with power(N1, ret=TB1[4]): load(R1)"),
        [TO_R1],
    ),
    "a Return pin on the place": (
        two(load=R1.replace("N1", "TB1[4]"), more="with power(N1): load(R1)"),
        [TO_R1],
    ),
    "a coil pinned to the place": (
        two(load=R1.replace(".spare", '.pin("A1", TB1[4]).spare')),
        [TO_R1],
    ),
    # A row of its own meets the branches of an Or, so the warning stays.
    "an Or and a row": (
        or_starter(
            START_4, HOLD_4, rows="        with wire(TB1[3], LS1.no): feed(TB1[4])\n", more=LS1
        ),
        ["3 paths from STOP:12 lead to TB1:4: START.no / TB1:3, LS1.no / TB1:3, M1.aux"],
    ),
    # The jumper row from TB1[4] to TB1[5] counts as a comb, but LS1's row still meets the Or.
    "an Or, a jumper row and a row": (
        or_starter(
            START_4,
            HOLD_5,
            rows=f"        with wire(TB1[3], LS1.no): feed(TB1[5])\n{JUMPER_4_5}",
            more=LS1,
        ),
        ["3 paths from STOP:12 lead to TB1:4 and TB1:5: START.no / TB1:3, LS1.no / TB1:3, M1.aux"],
    ),
    # The Or of another row names RUN, a point on TB1[4], so that Or is a path of its own.
    "another row's Or": (
        lamp_test("TEST.no"),
        ["3 paths from S2 lead to TB1:4: TB1:2, START.no / TB1:2, START2.no / TB1:2, TEST.no"],
    ),
    "another row's Or through a terminal": (
        lamp_test("And(TEST.no, TB1[5])"),
        [
            "3 paths from S2 lead to TB1:4: TB1:2, START.no / TB1:2, START2.no / TB1:2, TEST.no, TB1:5"
        ],
    ),
}
MEET_TEXTS = {name: case[0] for name, case in MEET.items()}


# Several rows end at one coil in these drawings.
ENDS_MEET = {"a terminal before the coil", "two places at one coil"}


@pytest.mark.parametrize("name", MEET)
def test_paths_from_one_wire_are_a_warning(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, MEET[name][0], "panel.py")
    findings = without_ratings(built.findings)
    if name in ENDS_MEET:
        findings.remove(next(f for f in findings if f.code == "ends-meet"))
    assert [f.problem for f in findings] == MEET[name][1]
    assert {(f.code, f.level) for f in findings} == {("paths-meet", "warning")}


def test_the_example_has_every_wire_and_a_frame_at_each_row(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, EXAMPLE, "panel.py")
    assert {w[:2] for w in wires(built)} == {
        ("P", "TB1:1"),
        ("TB1:1", "STOP:11"),
        ("STOP:12", "START:13"),
        ("START:14", "TB1:4"),
        ("STOP:12", "TB1:3"),
        ("TB1:3", "M1:13"),
        ("M1:14", "TB1:4"),
        ("TB1:4", "M1:A1"),
        ("N1", "M1:A2"),
    }
    (meet,) = built.findings
    assert [caret_text(meet, n) for n in range(2)] == ["TB1[4]", "TB1[4]"]
    assert meet.hint == (
        "if these are one circuit, an Or can state it in one row. If not, land the rows on "
        "terminals or cores that nothing joins"
    )


def test_a_named_point_builds_the_same_wires(tmp_path: Path) -> None:
    results = []
    for drawing in (EXAMPLE, NAMED):
        _, built = build_text(tmp_path, drawing, "panel.py")
        results.append({w[:2] for w in wires(built)})
    assert results[0] == results[1]


def test_many_paths_are_cut_short(tmp_path: Path) -> None:
    tags = [f"LS{n}" for n in range(1, 8)]
    drawing = text(
        stopped(f"Or({', '.join(f'{tag}.no' for tag in tags)}), START.no", HOLD) + LOAD,
        "\n".join(map(switch, tags)),
    )
    _, built = build_text(tmp_path, drawing, "panel.py")
    # The seven branches of the Or meet on STOP:12 and LS1:14. The build chains their wires
    # from switch to switch, so neither screw is full.
    chained = sorted(f.problem.split(" is")[0] for f in built.findings if f.code == "chained")
    assert chained == ["LS1:14", "STOP:12"]
    (meet,) = [f for f in built.findings if f.code != "chained"]
    assert meet.message.startswith("More than 5 paths from STOP:12 lead to TB1:4: LS")
    assert meet.message.endswith(" / TB1:3, M1.aux")


PLC = (
    'PLC1 = C0_10DD2E_D("PLC1").spare('
    + ", ".join(f'"{p}"' for p in ("C1", "C2", "0V", "V2", "C0", "24vdc", "ETH"))
    + ")"
)
# A wire leads past one part, so the rows stand and the part is `bypassed`, as at a load.
PAST_A_PART = {
    "no contact on a path": plain(
        "with power(P):\n    with wire(LS3.no):\n"
        "        with wire(LS1.no): feed(TB1[4])\n        with wire(TB1[3]) as X: ...\n"
        "with power(X): feed(TB1[4])",
        f"{LS1}\n{LS3}",
    ),
    "one path is part of the other": plain(
        "with power(P):\n    with wire(LS3.no):\n        with wire(LS1.no) as X: feed(TB1[4])\n"
        "with power(X):\n    with wire(LS2.no): feed(TB1[4])",
        f"{LS1}\n{LS2}\n{LS3}",
    ),
    # Each of the two places alone has no fault. Together they short LS1.
    "together": text(
        "with power(P):\n    with wire(STOP.nc) as W: ...\n"
        "with power(W):\n    with wire(START.no) as X: feed(TB1[4])\n"
        "    with wire(M1.aux) as Y: feed(TB1[4])\n"
        "with power(X):\n    with wire(LS1.no): feed(TB1[5])\n"
        f"with power(Y): feed(TB1[5])\n{LOAD}with power(TB1[5]): load(R1)",
        f"{LS1}\n{R1}",
    ),
}


# Contacts join two supplies, so the rows stand and get the warning `supplies-meet`.
TWO_SUPPLIES = {
    "two rails": plain(
        "with power(P):\n    with wire(LS1.no): feed(TB1[4])\n"
        "with power(N2):\n    with wire(LS2.no): feed(TB1[4])",
        f"{LS1}\n{LS2}",
    ),
    "two starters on two rails": starters("N2"),
    "two starters on one bank and two rails": starters("N2", "TB1.A"),
    "another rail at the coil": plain(
        "with power(P):\n    with wire(LS1.no): feed(TB1[4])\n    with wire(LS2.no): feed(TB1[4])\n"
        "with power(N2):\n    with wire(LS3.no): load(R1)",
        f"{LS1}\n{LS2}\n{LS3}",
    ),
    # A `.pin()` brings current that the rows do not show.
    "a fuse pinned from another rail": two(
        'FU1 = Fuse("FU1").pin("1", N2).pin("2", TB1[4])', FEED_R1
    ),
    "a switch pinned to the place": two(
        'LS3 = LimitSwitch("LS3").pin("13", N2).pin("14", TB1[4])', FEED_R1
    ),
    "branches of an Or from two rails": panel(
        f"{TB1}\n{R1}\n{LS1}\n{LS2}",
        "with power(P):\n    with wire(LS1.no) as X: ...\nwith power(N2):\n    with wire(LS2.no) as Y: ...\n"
        "with power(P):\n    with wire(Or(And(X, TB1[4]), And(Y, TB1[4]))): load(R1)",
    ),
}


# Rows that would join two sensors for good, or that no supply feeds.
JOINED = {
    # A sensor's output is a transistor, as a PLC's is, so two of them may not meet.
    "two sensors": plain(
        "with power(P):\n    with wire(PX1): feed(TB1[4])\n    with wire(PX2): feed(TB1[4])",
        "\n".join(f'PX{n} = Sensor("PX{n}").pin(Return, N1)' for n in (1, 2)),
    ),
    "two 2-wire sensors": plain(
        "with power(P):\n    with wire(PX1): feed(TB1[4])\n    with wire(PX2): feed(TB1[4])",
        "\n".join(f'PX{n} = Sensor2W("PX{n}")' for n in (1, 2)),
    ),
    "a ring": plain(
        "with power(TB1[4]):\n    with wire(LS3.no) as W: ...\n"
        "with power(W):\n    with wire(LS1.no): feed(TB1[4])\n    with wire(LS2.no): feed(TB1[4])",
        f"{LS1}\n{LS2}\n{LS3}",
    ),
    # A row from TB1[4] through a switch to TB1[5] is not a jumper, because LS1 is between them.
    "an Or and a switch between the terminals of the place": or_starter(
        START_4, HOLD_5, rows="with power(TB1[4]):\n    with wire(LS1.no): feed(TB1[5])\n", more=LS1
    ),
}


@pytest.mark.parametrize("name", JOINED)
def test_other_paths_are_an_error(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, JOINED[name], "panel.py")
    assert "rows-joined" in {f.code for f in built.errors}
    assert "paths-meet" not in {f.code for f in built.findings}


@pytest.mark.parametrize("name", TWO_SUPPLIES)
def test_contacts_between_two_supplies_only_warn(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, TWO_SUPPLIES[name], "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}
    found = [f for f in built.findings if f.code == "supplies-meet"]
    assert found
    assert {f.level for f in found} == {"warning"}
    # The two supplies meet at the coil when a wire brings the second one there.
    place = "R1:" if name == "another rail at the coil" else "TB1:"
    assert all(f.message.startswith(f"These lines come from N2 and P, and {place}") for f in found)


@pytest.mark.parametrize("name", PAST_A_PART)
def test_a_wire_past_one_part_is_a_bypass(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, PAST_A_PART[name], "panel.py")
    codes = {f.code for f in built.errors}
    assert "bypassed" in codes
    assert "rows-joined" not in codes


# These are not in TWO_SUPPLIES, because test_resolve.py would list the meeting at the `.pin()`.
SUPPLY = ".pin('L1', P).pin('L2', N1).pin('L3', N2).pin(Earth, PE)"
PINNED = {
    "a supply on the place": plain(
        "with power(PS1.pos):\n    with wire(LS1.no): feed(TB1[4])\n    with wire(LS2.no): feed(TB1[4])\n"
        "with power(PS1.neg): feed(TB1[5])",
        f"PE = Rail.earth('PE')\n{LS1}\n{LS2}\nPS1 = PowerSupply('PS1', phases=3){SUPPLY}\n"
        f"PS2 = PowerSupply('PS2', phases=3){SUPPLY}.pin('+', TB1[4]).pin('-', TB1[5])",
    ),
    "a fuse on a path": plain(
        "with power(P):\n    with wire(LS1.no, TB1[5], LS3.no): feed(TB1[4])\n"
        "    with wire(LS2.no): feed(TB1[4])",
        f'FU1 = Fuse("FU1").pin("1", N2).pin("2", TB1[5])\n{LS1}\n{LS2}\n{LS3}',
    ),
}
PINNED_MEET = {
    "a supply on the place": ("PS1:+ and PS2:+", ["TB1:4"]),
    # LS1 and FU1 meet at TB1:5. LS2 and LS3 meet at TB1:4.
    "a fuse on a path": ("N2 and P", ["TB1:4", "TB1:5"]),
}


@pytest.mark.parametrize("name", PINNED)
def test_a_pin_that_brings_a_second_supply_gets_the_warning(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, PINNED[name], "panel.py")
    assert built.errors == []
    sources, places = PINNED_MEET[name]
    assert sorted(f.message for f in built.findings if f.code == "supplies-meet") == [
        f"These lines come from {sources}, and {place} can connect them." for place in places
    ]


def test_an_overload_and_a_switch_may_meet(tmp_path: Path) -> None:
    drawing = plain(
        "with power(P, N1, N2):\n    with wire(OL1) as (A, B, C): ...\n"
        "with power(A): feed(TB1[4])\nwith power(P):\n    with wire(LS1.no): feed(TB1[4])",
        f'OL1 = Overload("OL1")\n{LS1}',
    )
    _, built = build_text(tmp_path, drawing, "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}
    (meet,) = [f for f in built.findings if f.code == "paths-meet"]
    assert meet.problem == "2 paths from P lead to TB1:4: LS1.no / OL1.poles"


def test_the_message_names_the_terminal_of_each_path(tmp_path: Path) -> None:
    drawing = plain(
        "with power(P):\n    with wire(TB2[1], LS1.no): feed(TB1[4])\n"
        "    with wire(TB2[2], LS2.no): feed(TB1[4])",
        f'TB2 = Strip("TB2", T=Terminals(4))\n{LS1}\n{LS2}',
    )
    _, built = build_text(tmp_path, drawing, "panel.py")
    (meet,) = built.findings
    assert meet.problem == "2 paths from P lead to TB1:4: TB2:1, LS1.no / TB2:2, LS2.no"


def test_the_order_of_the_strips_does_not_change_the_message(tmp_path: Path) -> None:
    strips = ['TC = Strip("TC", T=Terminals(4))', 'TD = Strip("TD", T=Terminals(4))']
    rows = """\
with power(P):
    feed(TD[2])
    feed(TC[1])
with power(TD[2]): feed(TB1[3])
with power(TC[1]): feed(TB1[3])
with power(TB1[3]):
    with wire(LS1.no): feed(TB1[4])
with power(P):
    with wire(LS2.no): feed(TB1[4])
with power(TB1[4]): load(R1)"""
    messages = []
    for order in (strips, strips[::-1]):
        drawing = panel("\n".join([TB1, R1, LS1, LS2, *order]), rows)
        _, built = build_text(tmp_path, drawing, "panel.py")
        messages.append([f.message for f in built.findings if f.code == "paths-meet"])
    assert (
        messages[0] == messages[1] == ["2 paths from P lead to TB1:4: LS2.no / TC:1, TB1:3, LS1.no"]
    )


def test_two_plc_outputs_are_an_error(tmp_path: Path) -> None:
    drawing = plain(
        "with power(P):\n    with wire(PLC1.y[1]): feed(TB1[4])\n"
        "    with wire(PLC1.y[2]): feed(TB1[4])",
        PLC,
    ).replace(
        "from ferrule.hardware.generic",
        "from ferrule.hardware.automationdirect import *\nfrom ferrule.hardware.generic",
    )
    _, built = build_text(tmp_path, drawing, "panel.py")
    assert "rows-joined" in {f.code for f in built.errors}
    assert "paths-meet" not in {f.code for f in built.findings}


def test_rows_that_stand_are_one_circuit_farther_along(tmp_path: Path) -> None:
    # The two paths lead to TB[1], so the two rows on CR1's common bring one point.
    drawing = FORM_C.format(other="LS2.no")
    drawing = drawing.replace(
        "with wire(LS2.no): feed(CR1.contact.nc)",
        "with wire(LS2.no) as Y:\n            feed(TB[1])\n            feed(CR1.contact.nc)",
    )
    drawing = drawing.replace("T=Terminals(4)", "T=Terminals(4, wires=4)")
    _, built = build_text(tmp_path, drawing, "panel.py")
    assert "paths-meet" in {f.code for f in built.findings}
    assert "rows-joined" not in {f.code for f in built.findings}


def test_the_places_in_the_message_do_not_follow_the_declarations(tmp_path: Path) -> None:
    strips = [f'{tag} = Strip("{tag}", T=Terminals(12, wires=6))' for tag in ("TA", "TB")]
    rows = (
        "with power(P):\n    with wire(LS1.no): feed(TB[10])\n    with wire(LS2.no): feed(TA[9])\n"
        "with power(TB[10]): feed(TB[9])\nwith power(TB[9]): feed(TA[9])\n"
        "with power(TA[9]): load(R1)"
    )
    problems = []
    for order in (strips, strips[::-1]):
        path = tmp_path / "panel.py"
        path.write_text(panel("\n".join([*order, LS1, LS2, R1]), rows), encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        problems += [f.problem for f in built.findings if f.code == "paths-meet"]
    assert problems == ["2 paths from P lead to TA:9 and TB:10: LS1.no / LS2.no"] * 2


# ── branches of one Or ──────────────────────────────────────────────────

# The branches of each Or meet on one place, and no other row lands there. TB1[9] and TB1[10]
# are terminals of the bank A, and a comb joins the banks A and B.
ONE_OR_BRANCHES = {
    "a terminal": ((START_4, HOLD_4), ""),
    "a bank": (("And(START.no, TB1.A)", "And(TB1[3], M1.aux, TB1.A)"), ""),
    "two terminals of a bank": (("And(START.no, TB1[9])", "And(TB1[3], M1.aux, TB1[10])"), ""),
    "one terminal of a bank": (("And(START.no, TB1[9])", "And(TB1[3], M1.aux, TB1[9])"), ""),
    "banks that a comb joins": (("And(START.no, TB1.A)", "And(TB1[3], M1.aux, TB1.B)"), ""),
    "a nested Or": (("Or(And(START.no, TB1[4]), And(LS1.no, TB1[4]))", HOLD_4), LS1),
    "an Or inside a branch": (
        ("And(LS1.no, Or(And(START.no, TB1[4]), And(LS2.no, TB1[4])))", HOLD_4),
        f"{LS1}\n{LS2}",
    ),
}
ONE_OR = {
    **{
        name: or_starter(*branches, more=more) for name, (branches, more) in ONE_OR_BRANCHES.items()
    },
    "a core": with_cables(
        f"{LS1}\n{LS2}\n{R1}",
        "with power(P):\n    with wire(Or(And(LS1.no, CBL1[1]), And(LS2.no, CBL1[1]))): load(R1)",
    ),
    "a fuse in a branch": panel(
        f'{TB1}\n{R1}\nFU1 = Fuse("FU1")\n{LS1}',
        "with power(P):\n    with wire(Or(And(FU1, TB1[4]), And(LS1.no, TB1[4]))): load(R1)",
    ),
    "branches that start at points": panel(
        f"{TB1}\n{R1}\n{LS1}\n{LS2}",
        "with power(P):\n    with wire(LS1.no) as X: ...\n    with wire(LS2.no) as Y: ...\n"
        "with power(P):\n    with wire(Or(And(X, TB1[4]), And(Y, TB1[4]))): load(R1)",
    ),
    # A jumper row joins TB1[4] and TB1[5], the same as a comb would.
    "terminals that a jumper row joins": or_starter(START_4, HOLD_5, rows=JUMPER_4_5),
    "terminals that a jumper row joins the other way": or_starter(
        START_4, HOLD_5, rows="with power(TB1[5]): feed(TB1[4])\n"
    ),
    "terminals that a jumper row joins through a third terminal": or_starter(
        START_4, HOLD_5, rows="with power(TB1[4]):\n    with wire(TB1[6]): feed(TB1[5])\n"
    ),
    # Neither branch ends at a part, so the Or leaves from TB1[4], and X is TB1[4]. The last row
    # is a jumper row from TB1[4] to TB1[5].
    "a jumper row from the end of an Or that leaves from a terminal": text(
        "with power(P, ret=N1):\n    with wire(TB1[1], STOP.nc):\n"
        f"        with wire(Or({START_4}, {HOLD_5})) as X: load(M1)\n"
        "with power(X): feed(TB1[5])\n"
    ),
}


# In the nested Or, three branches start at STOP:12. The build chains the wire to LS1:13 from
# START:13, so STOP:12 has two wires.
CHAINED = {"a nested Or": ["STOP:12 is chained to START:13, LS1:13."]}


@pytest.mark.parametrize("name", ONE_OR)
def test_the_branches_of_one_or_get_no_warning(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, ONE_OR[name], "panel.py")
    assert [f.problem for f in without_ratings(built.findings)] == CHAINED.get(name, [])


@pytest.mark.parametrize("name", ONE_OR_BRANCHES)
def test_the_order_of_the_branches_changes_nothing(tmp_path: Path, name: str) -> None:
    # Only the derived wire numbers may change, so the wires are compared by their ends. The build
    # picks the terminals of a bank in the order of the branches. When both branches name the
    # whole bank, each terminal that it picked is compared as the bank.
    branches, more = ONE_OR_BRANCHES[name]
    results = []
    for order in (branches, branches[::-1]):
        _, built = build_text(tmp_path, or_starter(*order, more=more), "panel.py")
        picked = {f"TB1:{t.number}": "TB1:A" for t in built.terminals} if name == "a bank" else {}
        ends = {tuple(picked.get(end, end) for end in w[:2]) for w in wires(built)}
        results.append((ends, steady(built)))
    assert results[0] == results[1]
    assert [f.split()[0] for f in results[0][1]] == ["chained"] * len(CHAINED.get(name, []))
