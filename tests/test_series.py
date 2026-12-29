"""The points that no row feeds and where loads meet, as in a star, in series or in a snubber.

Such a point needs no feed when the build knows a voltage that drives current through it
(issue #592). It has an error when no current can pass, and a warning when the build can't tell.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_text

from ferrule import BuiltProject
from ferrule.grid.page import package
from ferrule.style import PRESETS

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load


class SixLead(Device):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor")


L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
A1, A2, AN = Rail.supply("A1", "A2", neutral="AN", volts="120/240vac")
W1, W2, W3, WN = Rail.supply("W1", "W2", "W3", neutral="WN", volts="480y/277vac")
L, N = Rail.supply("L", neutral="N", volts="120vac")
Q, QN = Rail.supply("Q", neutral="QN")
P, M = Rail.supply("P", "M", volts="24vdc")
PA, PB, PC, PM = Rail.supply("PA", "PB", "PC", "PM", volts="24vdc")
DA, DB, DC, DN = Rail.supply("DA", "DB", "DC", neutral="DN", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"):
    TB = Strip("TB", S=Terminals(4, wires=5))
"""
FUSE = 'F1 = Fuse("F1")'
BREAKERS = "\n".join(f'CB{i} = Breaker("CB{i}", poles=3, amps=20)' for i in (1, 2))
SWITCHED = ["with power(L, ret=N), wire(LS1.no): load(CR1)"]


def star(a: str, b: str, c: str, load: str = "H") -> list[str]:
    """Return the rows of three loads from *a*, *b* and *c* to TB[1]."""
    return [f"with power({x}, ret=TB[1]): load({load}{i})" for i, x in enumerate((a, b, c), 1)]


def series(a: str, b: str, load: str = "H") -> list[str]:
    """Return the rows of two loads in series from *a* to *b*, which meet at TB[1]."""
    return [
        f"with power({a}, ret=TB[1]): load({load}1)",
        f"with power(TB[1], ret={b}): load({load}2)",
    ]


def snubber(first: str = "1", second: str = "2") -> str:
    """Return R1 and C1 in series across CR1, with pin *first* of R1 on the coil."""
    return (
        f'R1 = Resistor("R1").pin("{first}", CR1["A1"])\n'
        f'C1 = Capacitor("C1").pin({{"1": R1["{second}"], "2": CR1["A2"]}})'
    )


def motor(*points: str) -> str:
    """Return M1 with the starts of its three windings on *points*, and then their ends."""
    leads = zip(("U1", "V1", "W1", "U2", "V2", "W2"), points, strict=True)
    return 'M1 = SixLead("M1")' + "".join(f'.pin("{lead}", {point})' for lead, point in leads)


# The declarations and the rows of each drawing, and its findings (`said`).
DRAWINGS: dict[str, tuple[str, list[str], tuple[str, ...]]] = {
    # A voltage that the build knows drives current through the point.
    "star": ("", star("L1", "L2", "L3"), ()),
    "star behind a breaker and a contactor": (
        f'{BREAKERS.splitlines()[0]}\nK1 = Contactor("K1").spare("A1", "A2")',
        ["with power(L1, L2, L3), wire(CB1, K1) as (A, B, C): ...", *star("A", "B", "C")],
        (),
    ),
    "star behind a reversing starter": (
        'KF, KR = (Contactor(x).spare("A1", "A2") for x in ("KF", "KR"))',
        [
            "with power(L1, L2, L3), wire(KF): feed((TB[2], TB[3], TB[4]))",
            "with power(L3, L2, L1), wire(KR): feed((TB[2], TB[3], TB[4]))",
            *star("TB[2]", "TB[3]", "TB[4]"),
        ],
        ("contactors-both-on",),
    ),
    "motor in star": (motor("L1", "L2", "L3", *["TB[1]"] * 3), SWITCHED, ()),
    "motor in star, supply with a neutral": (
        motor("W1", "W2", "W3", *["TB[1]"] * 3),
        SWITCHED,
        (),
    ),
    "snubber": (snubber(), SWITCHED, ()),
    "snubber with the resistor turned": (snubber("2", "1"), SWITCHED, ()),
    "snubber with its middle written twice": (
        'R1, C1 = Resistor("R1"), Capacitor("C1")\n'
        'R1.pin({"1": CR1["A1"], "2": C1["1"]})\nC1.pin({"1": R1["2"], "2": CR1["A2"]})',
        SWITCHED,
        (),
    ),
    "snubber on a bar that a row feeds": (
        snubber(),
        ["with power(P, ret=TB[1]): load(CR1)", "with power(M): feed(TB[1])"],
        (),
    ),
    "snubber across a contact": (
        'R1 = Resistor("R1").pin("1", P)\nC1 = Capacitor("C1").pin({"1": R1["2"], "2": CR1["A1"]})',
        ["with power(P, ret=M), wire(LS1.no): load(CR1)"],
        (),
    ),
    "three resisting parts in a chain": (
        'R1, R2 = Resistor("R1").pin("1", L), Resistor("R2")\nR2.pin("1", R1["2"])\n'
        'C1 = Capacitor("C1").pin({"1": R2["2"], "2": N})',
        SWITCHED,
        (),
    ),
    "resistor in series with a load": (
        'R1 = Resistor("R1").pin({"1": L, "2": TB[1]})',
        series("L", "N")[1:],
        (),
    ),
    "resistor and fuse in series with two coils": (
        'R1 = Resistor("R1").pin("1", P)\nF1 = Fuse("F1").pin({"1": R1["2"], "2": TB[1]})',
        ["with power(TB[1], ret=M): load(CR1)", "with power(TB[1], ret=M): load(CR2)"],
        (),
    ),
    # The build can't tell whether the point needs a feed.
    "series coils": ("", series("P", "M", "CR"), ("TB[1]: CR1 and CR2",)),
    "series coils, one with a snubber": (
        snubber(),
        series("P", "M", "CR"),
        ("TB[1]: C1, CR1 and CR2",),
    ),
    "series heaters behind a breaker that feeds another": (
        BREAKERS.splitlines()[0],
        [
            "with power(L1, L2, L3), wire(CB1) as (A, B, C): ...",
            *series("A", "B"),
            "with power(B, ret=C): load(H3)",
        ],
        ("TB[1]: HTR1 and HTR2",),
    ),
    "series heaters, one on a screw": (
        'H2.pin("2", N)',
        ['with power(L, ret=H2["1"]): load(H1)'],
        ('HTR2["1"]: HTR1 and HTR2',),
    ),
    "series heaters on a fuse that nothing else connects": (
        FUSE,
        [x.replace("TB[1]", 'F1["1"]') for x in series("L", "N")],
        ('F1["1"]: HTR1 and HTR2', "unconnected-pin"),
    ),
    "three heaters in series": (
        "",
        [
            series("L", "N")[0],
            "with power(TB[1], ret=TB[2]): load(H2)",
            "with power(TB[2], ret=N): load(H3)",
        ],
        ("TB[1]: HTR1 and HTR2", "TB[2]: HTR2 and HTR3"),
    ),
    "supply with no volts": ("", series("Q", "QN"), ("TB[1]: HTR1 and HTR2",)),
    "series coils on four DC rails": ("", series("PA", "PM", "CR"), ("TB[1]: CR1 and CR2",)),
    "bar with coils from three of four DC rails": (
        "",
        star("PA", "PB", "PC", "CR"),
        ("TB[1]: CR1, CR2 and CR3",),
    ),
    "delta with an unfed corner": (
        "",
        [*series("L1", "L3"), "with power(L3, ret=L1): load(H3)"],
        ("TB[1]: HTR1 and HTR2",),
    ),
    "motor in delta with an unfed corner": (
        motor("L1", "L2", "TB[1]", "L2", "TB[1]", "L1"),
        SWITCHED,
        ("TB[1]: M1",),
    ),
    "unfed neutral bar, two lines": ("", star("A1", "A2", "A1")[:2], ("TB[1]: HTR1 and HTR2",)),
    "unfed neutral bar, three lines": (
        "",
        star("W1", "W2", "W3"),
        ("TB[1]: HTR1, HTR2 and HTR3",),
    ),
    "unfed neutral bar, five loads": (
        "",
        [
            *(f"with power(A1, ret=TB[1]): load(H{i})" for i in (1, 2, 3, 4)),
            "with power(A2, ret=TB[1]): load(CR1)",
        ],
        ("TB[1]: CR1, HTR1, HTR2 and 2 more",),
    ),
    "unfed bar, coil with a snubber": (
        snubber(),
        star("P", "", "", "CR")[:1],
        ("TB[1]: C1 and CR1",),
    ),
    "two unfed bars with a resistor between": (
        'R1 = Resistor("R1").pin({"1": TB[1], "2": TB[2]})',
        ["with power(P, ret=TB[1]): load(CR1)", "with power(P, ret=TB[2]): load(CR2)"],
        ("TB[1]: CR1 and R1", "TB[2]: CR2 and R1", "same-supply", "same-supply"),
    ),
    # No current can pass.
    "one load": ("", series("L", "N")[:1], ("TB[1]",)),
    "two loads on one line": ("", star("L", "L", "L")[:2], ("TB[1]",)),
    "two coils on one rail, one behind a fuse": (
        FUSE,
        [
            "with power(P), wire(F1) as A: ...",
            *star("A", "P", "", "CR")[:2],
            "with power(A, ret=M): load(CR3)",
        ],
        ("TB[1]",),
    ),
    "unfed line behind two breakers": (
        BREAKERS,
        [
            "with power(L1, L2, L3), wire(CB1) as (A, B, C): ...",
            "with power(L1, L2, L3), wire(CB2) as (D, E, F): ...",
            "with power(TB[1], ret=B): load(H1)",
            "with power(TB[1], ret=E): load(H2)",
            *(
                f"with power({a}, ret={b}): load(H{i})"
                for i, a, b in ((3, "A", "C"), (4, "D", "F"))
            ),
        ],
        ("TB[1]",),
    ),
    "coils from three lines of a DC supply with a neutral": (
        "",
        star("DA", "DB", "DC", "CR"),
        ("TB[1]",),
    ),
    "loads on two supplies": ("", star("L", "P", "")[:2], ("TB[1]",)),
    "a chain that ends nowhere": (
        "",
        [series("L", "N")[0], "with power(TB[1], ret=TB[2]): load(H2)"],
        ("TB[1]: HTR1 and HTR2", "TB[2]"),
    ),
    "two loads beside each other that lead nowhere": (
        "",
        [
            *series("L", "N"),
            "with power(TB[1], ret=TB[2]): load(H3)",
            "with power(TB[1], ret=TB[2]): load(H4)",
        ],
        ("TB[1]: HTR1, HTR2, HTR3 and HTR4", "TB[2]"),
    ),
    "the third lead of a motor": (
        'M1 = Motor("M1").pin({"T1": L1, "T2": L2, "T3": TB[1]}).pin(Earth, PE)',
        ["with power(L1, ret=TB[1]): load(H1)"],
        ("TB[1]",),
    ),
    "a fuse that only .pin() wires": (
        'F1 = Fuse("F1").pin({"1": L, "2": TB[1]})',
        series("L", "N")[1:],
        ("TB[1]",),
    ),
    "snubber with an open end": (
        snubber().replace(', "2": CR1["A2"]})', '}).spare("2")'),
        SWITCHED,
        ('R1["2"]',),
    ),
}


def build(tmp_path: Path, declared: str, rows: list[str]) -> BuiltProject:
    """Build a drawing of *declared* and *rows*, with the heaters, coils and switch that they name."""
    text = declared + "".join(rows)
    made = [f'{x} = HeatingElement("HTR{x[1]}", amps=5)' for x in ("H1", "H2", "H3", "H4")]
    made += [f'{x} = ControlRelay("{x}").spare("contact")' for x in ("CR1", "CR2", "CR3")]
    made += ['LS1 = LimitSwitch("LS1")']
    lines = [line for line in made if re.search(rf"\b{line.split()[0]}\b", text)]
    text = HEAD + "".join(f"    {line}\n" for line in [*lines, *declared.splitlines()])
    text += 'with Sheet("S"):\n' + "".join(f"    {row}\n" for row in rows)
    return build_text(tmp_path, text, "panel.py")[1]


def said(built: BuiltProject) -> tuple[str, ...]:
    """Return a text for each finding that is no info.

    For `not-fed`, that is the point, with the names of what meets there when it is a warning. For
    any other finding, it is the code.
    """
    found = []
    for f in built.findings:
        point = re.fullmatch(
            r"(?:no row feeds|nothing else connects) (\S+?)(?:, where (?:windings of )?(.+) meet)?",
            f.message,
        )
        if f.code == "not-fed" and point:
            assert (f.level == "warning") == (point[2] is not None)
            found.append(point[1] + (f": {point[2]}" if point[2] else ""))
        elif f.level != "info":
            found.append(f.code)
    return tuple(sorted(found))


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_point_where_loads_meet_needs_a_feed_unless_a_known_voltage_drives_it(
    tmp_path: Path, name: str
) -> None:
    declared, rows, findings = DRAWINGS[name]
    # The rows that name points come first in both orders.
    named = [row for row in rows if " as " in row]
    others = [row for row in rows if row not in named]
    for order in (others, others[::-1]):
        built = build(tmp_path, declared, [*named, *order])
        assert said(built) == tuple(sorted(findings))
        if not findings:
            pages = package(built, PRESETS["us"]).findings
            assert [f for f in pages if f.level != "info"] == []


def test_following_the_hint_where_loads_meet_builds_clean(tmp_path: Path) -> None:
    _, rows, _ = DRAWINGS["series coils"]
    (hint,) = [f.hint for f in build(tmp_path, "", rows).findings if f.code == "not-fed"]
    assert hint.startswith(
        "if this is a connection in series or in star on purpose, leave it as it is; otherwise it "
        "needs a line or a return: end a row on it with feed(TB[1])"
    )
    _, rows, _ = DRAWINGS["unfed neutral bar, two lines"]
    assert said(build(tmp_path, "", [*rows, "with power(AN): feed(TB[1])"])) == ()
