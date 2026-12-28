"""The points where only loads meet: in a star, in series, or between the two parts of a snubber.

Current passes such a point, so it needs no feed (issue #592). Two loads in series are often a
slip, so their point gets a warning. A point that current can't pass keeps its `not-fed` error.
Each drawing is built with its rows in both orders.
"""

from __future__ import annotations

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
P, M = Rail.supply("P", "M", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"):
    TB = Strip("TB", S=Terminals(4, wires=4))
"""
RELAY = 'CR1 = ControlRelay("CR1").spare("contact")\nLS1 = LimitSwitch("LS1")\n'
RELAY_ROW = ["with power(L, ret=N), wire(LS1): load(CR1)"]
SERIES = ["with power(L, ret=TB[1]): load(H1)", "with power(TB[1], ret=N): load(H2)"]


def star(a: str, b: str, c: str) -> list[str]:
    """Return the rows of three heaters in star, from *a*, *b* and *c* to TB[1]."""
    lines = ((a, "H1"), (b, "H2"), (c, "H3"))
    return [f"with power({line}, ret=TB[1]): load({heater})" for line, heater in lines]


def snubber(first: str, second: str) -> str:
    """Return a relay with R1 and C1 across its coil. *first* and *second* are the `.pin()` lines."""
    return f'{RELAY}R1, C1 = Resistor("R1"), Capacitor("C1")\n{first}\n{second}'


# The declarations and the rows of each drawing in which every point carries current.
RIGHT = {
    "star": ("", star("L1", "L2", "L3")),
    "star behind a breaker and a contactor": (
        'CB1 = Breaker("CB1", poles=3, amps=20)\nK1 = Contactor("K1").spare("A1", "A2")',
        [
            "with power(L1, L2, L3), wire(CB1, K1) as (A, B, C): ...",
            *star("A", "B", "C"),
        ],
    ),
    "the windings of a motor in star": (
        'M1 = SixLead("M1").pin({"U1": L1, "V1": L2, "W1": L3})\nM1.pin(("U2", "V2", "W2"), TB[1])',
        ["with power(L, ret=N): load(H1)"],
    ),
    "the windings of a motor in star on a supply with a neutral": (
        'M1 = SixLead("M1").pin({"U1": W1, "V1": W2, "W1": W3})\nM1.pin(("U2", "V2", "W2"), TB[1])',
        ["with power(L, ret=N): load(H1)"],
    ),
    "snubber": (
        snubber('R1.pin("1", CR1["A1"])', 'C1.pin({"1": R1["2"], "2": CR1["A2"]})'),
        RELAY_ROW,
    ),
    "snubber with the resistor turned": (
        snubber('R1.pin("2", CR1["A1"])', 'C1.pin({"1": R1["1"], "2": CR1["A2"]})'),
        RELAY_ROW,
    ),
    "snubber with its middle written twice": (
        snubber('R1.pin({"1": CR1["A1"], "2": C1["1"]})', 'C1.pin({"1": R1["2"], "2": CR1["A2"]})'),
        RELAY_ROW,
    ),
    "a resistor in series with a load": (
        'R1 = Resistor("R1").pin({"1": L, "2": TB[1]})',
        [SERIES[1]],
    ),
}
COILS = 'CR1, CR2 = (ControlRelay(f"CR{i}", volts="24vdc").spare("contact") for i in (1, 2))'
# The declarations and the rows of each drawing with loads in series, and the messages.
IN_SERIES = {
    "two coils": (
        COILS,
        ["with power(P, ret=TB[1]): load(CR1)", "with power(TB[1], ret=M): load(CR2)"],
        ["no row feeds TB[1], and CR1 and CR2 are in series through it"],
    ),
    "a snubber across one of two coils": (
        f'{COILS}\nR1, C1 = Resistor("R1"), Capacitor("C1")\n'
        'R1.pin("1", TB[1])\nC1.pin({"1": R1["2"], "2": CR1["A1"]})',
        ["with power(P, ret=TB[1]): load(CR1)", "with power(TB[1], ret=M): load(CR2)"],
        ["no row feeds TB[1], and CR1 and CR2 are in series through it"],
    ),
    "a delta with a corner that nobody fed": (
        "",
        [
            "with power(L1, ret=TB[1]): load(H1)",
            "with power(TB[1], ret=L3): load(H2)",
            "with power(L3, ret=L1): load(H3)",
        ],
        ["no row feeds TB[1], and HTR1 and HTR2 are in series through it"],
    ),
    "a neutral bar that nobody fed": (
        "",
        ["with power(A1, ret=TB[1]): load(H1)", "with power(A2, ret=TB[1]): load(H2)"],
        ["no row feeds TB[1], and HTR1 and HTR2 are in series through it"],
    ),
    "a neutral bar that nobody fed, with loads from three lines": (
        "",
        star("W1", "W2", "W3"),
        ["no row feeds TB[1], and HTR1, HTR2 and HTR3 are in star there"],
    ),
    "two heaters with a spur that leads nowhere": (
        "",
        [
            *SERIES,
            "with power(TB[1], ret=TB[2]):\n        load(H3)\n        load(H4)",
        ],
        ["no row feeds TB[1], and HTR1 and HTR2 are in series through it"],
    ),
    "two heaters": ("", SERIES, ["no row feeds TB[1], and HTR1 and HTR2 are in series through it"]),
    "three heaters": (
        "",
        [
            SERIES[0],
            "with power(TB[1], ret=TB[2]): load(H2)",
            "with power(TB[2], ret=N): load(H3)",
        ],
        [
            "no row feeds TB[1], and HTR1 and HTR2 are in series through it",
            "no row feeds TB[2], and HTR2 and HTR3 are in series through it",
        ],
    ),
    "two heaters on a screw": (
        'H2.pin("2", N)',
        ['with power(L, ret=H2["1"]): load(H1)'],
        ['nothing else connects HTR2["1"], and HTR1 and HTR2 are in series through it'],
    ),
}
# The declarations and the rows of each drawing with a point that needs a feed, and that point.
WRONG = {
    "one load": ("", SERIES[:1], ["TB[1]"]),
    "two loads on one line": (
        "",
        [SERIES[0], "with power(L, ret=TB[1]): load(H2)"],
        ["TB[1]"],
    ),
    "loads on two supplies": (
        "",
        [SERIES[0], "with power(P, ret=TB[1]): load(H2)"],
        ["TB[1]"],
    ),
    "a chain that ends nowhere": (
        "",
        [SERIES[0], "with power(TB[1], ret=TB[2]): load(H2)"],
        ["TB[1]", "TB[2]"],
    ),
    "two loads beside each other that lead nowhere": (
        "",
        [
            *SERIES,
            "with power(TB[1], ret=TB[2]): load(H3)",
            "with power(TB[1], ret=TB[2]): load(H4)",
        ],
        ["TB[2]"],
    ),
    "the third lead of a motor": (
        'M1 = Motor("M1").pin({"T1": L1, "T2": L2, "T3": TB[1]}).pin(Earth, PE)',
        ["with power(L1, ret=TB[1]): load(H1)"],
        ["TB[1]"],
    ),
    "a fuse that only .pin() wires": (
        'F1 = Fuse("F1").pin({"1": L, "2": TB[1]})',
        [SERIES[1]],
        ["TB[1]"],
    ),
    "a snubber with an open end": (
        snubber('R1.pin("1", CR1["A1"])', 'C1.pin("1", R1["2"]).spare("2")'),
        RELAY_ROW,
        ['R1["2"]'],
    ),
}


def build(tmp_path: Path, declared: str, rows: list[str], turned: bool) -> BuiltProject:
    """Build a drawing of *declared* and *rows*, with the heaters that they name.

    When *turned*, the rows run from last to first, after the header that names their lines.
    """
    names = [row for row in rows if " as " in row]
    others = [row for row in rows if row not in names]
    heaters = [x for x in ("H1", "H2", "H3", "H4") if x in declared + "".join(rows)]
    lines = [f'{x} = HeatingElement("HTR{x[1]}", amps=5)' for x in heaters]
    text = HEAD + "".join(f"    {line}\n" for line in [*lines, *declared.splitlines()])
    text += 'with Sheet("S"):\n'
    text += "".join(f"    {row}\n" for row in [*names, *(others[::-1] if turned else others)])
    return build_text(tmp_path, text, "panel.py")[1]


def said(built: BuiltProject) -> list[tuple[str, str, str]]:
    return [(f.level, f.code, f.message) for f in built.findings if f.level != "info"]


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("name", RIGHT)
def test_a_point_that_current_passes_through_loads_needs_no_feed(
    tmp_path: Path, name: str, turned: bool
) -> None:
    built = build(tmp_path, *RIGHT[name], turned)
    assert said(built) == []
    assert [f for f in package(built, PRESETS["us"]).findings if f.level != "info"] == []


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("name", WRONG)
def test_a_point_that_no_current_passes_keeps_its_finding(
    tmp_path: Path, name: str, turned: bool
) -> None:
    declared, rows, points = WRONG[name]
    found = said(build(tmp_path, declared, rows, turned))
    unfed = [x for x in found if x[:2] == ("error", "not-fed")]
    assert len(unfed) == len(points)
    for (_, _, message), point in zip(sorted(unfed, key=lambda x: x[2]), points, strict=True):
        assert point in message


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("name", IN_SERIES)
def test_loads_in_series_are_a_warning(tmp_path: Path, name: str, turned: bool) -> None:
    declared, rows, messages = IN_SERIES[name]
    found = said(build(tmp_path, declared, rows, turned))
    # The build tells no voltage across these loads, so it reports no wrong one.
    warned = sorted(x for x in found if x[0] == "warning")
    assert warned == [("warning", "not-fed", message) for message in messages]
    # Only the spur has a point that current can't pass.
    assert len(found) - len(warned) == ("spur" in name)


def test_following_the_hint_at_loads_in_series_builds_clean(tmp_path: Path) -> None:
    declared, rows, _ = IN_SERIES["two coils"]
    built = build(tmp_path, declared, rows, False)
    (hint,) = [f.hint for f in built.findings if f.code == "not-fed"]
    assert hint.startswith(
        "if that is on purpose, leave it as it is; otherwise land it on the return of the supply, "
        "or end a row on it with feed(TB[1])"
    )
    landed = [row.replace("ret=TB[1]", "ret=M").replace("power(TB[1]", "power(P") for row in rows]
    assert said(build(tmp_path, declared, landed, False)) == []
    declared, rows, _ = IN_SERIES["a neutral bar that nobody fed"]
    assert said(build(tmp_path, declared, [*rows, "with power(AN): feed(TB[1])"], False)) == []
