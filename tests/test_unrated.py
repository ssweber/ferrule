"""The notes on parts that state no rating: what each one needs.

Every current, volt-amp and horsepower in these drawings is made up. The
full-load currents of the motors come from the data file nec.toml.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.parts import Through

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Group, Load, Source, Through

class WattSupply(PowerSupply):
    takes = {"watts": ("rating", "pos", "neg"), "volts_out": ("volts", "pos", "neg")}

class AmpTransformer(Transformer):
    takes = {"amps": ("rating", "x1", "x2"), "secondary": ("volts", "x1", "x2")}

class TwoFuses(Device):
    a = Through("1", "2", symbol="fuse", protects="fuse", confirmed=False)
    b = Through("3", "4", symbol="fuse", protects="fuse", confirmed=False)
    takes = {"amps": ("rating", "a", "b")}

class OwnFuse(TwoFuses):
    takes = {"amps": ("rating", "a", "b"), "ma": ("rating", "a")}

class FourWire(Device):
    element = Load("1", "2", "3", Return("4"), symbol="box", confirmed=False)
    takes = {"amps": ("draw", "element")}

class Card(Device):
    y = Through("C", "Y", confirmed=False)
    outs = Group("y", common="C")

class MilliFuse(Fuse):
    takes = {"ma": ("rating", "poles")}

class Dual(Device):
    p24, c24 = Source("24V"), Source("0V24", minus=True)
    p5, c5 = Source("5V"), Source("0V5", minus=True)
    takes = {
        "amps": ("rating", "p24", "c24"),
        "v24": ("volts", "p24", "c24"),
        "v5": ("volts", "p5", "c5"),
    }
    v24: str | None = "24vdc"
    v5: str | None = "5vdc"

class FlaMotor(Device):
    windings = Load("1", Return("2"), symbol="motor", confirmed=False)
    takes = {"fla": ("draw", "windings")}

class LineMotor(Device):
    windings = Load("1", Return("2"), symbol="motor_1ph", confirmed=False)
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings")}

class OnePole(Device):
    contactor = True
    poles = Through("1", "2", symbol="power_contact", confirmed=False)
    takes = {"hp": ("rating", "poles")}

class TwoWire(Device):
    contact = Contact(no=("1", "2"), symbol="prox", confirmed=False)
    takes = {"ma": ("draw", "contact")}

class OneTrip(Device):
    poles = Through("1", "2", symbol="overload", confirmed=False)
    takes = {"amps": ("setting", "poles")}

class SixLead(Device):
    windings = Load("U1", "V1", "W1", "U2", "V2", "W2", symbol="motor_3ph", confirmed=False)
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings")}

class OnePhase(Device):
    windings = Load("1", "2", symbol="motor_1ph", confirmed=False)
    takes = {"hp": ("size", "windings"), "volts": ("volts", "windings")}

class AmpMotor(Motor):
    takes = {"hp": ("size", "windings"), "amps": ("draw", "windings")}

class Heater(Device):
    element = Load("1", "2", "3", symbol="box", confirmed=False)
    takes = {"amps": ("draw", "element")}

class BareFuse(Device):
    path = Through("1", "2", symbol="fuse", protects="fuse", confirmed=False)

PE = Rail.earth("PE")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
H, N = Rail.supply("H", neutral="N", volts="120vac")
with Location("Main"):
"""
SUPPLY = """
PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc"RATING).spare("L", "N").pin(Earth, PE)
P, M = PWS1.pos("24vdc"), PWS1.neg("0vdc")
"""
ON_DC = "with power(P, ret=M):\n"


def drawing(devices: str, rows: str) -> str:
    """Return a drawing with *devices* in Main and *rows* on one sheet."""
    inside = [f"    {line}" for line in devices.strip().splitlines()]
    sheet = [f"    {line}" for line in rows.strip().splitlines()]
    return HEAD + "\n".join([*inside, 'with Sheet("S"):', *sheet]) + "\n"


def bare(text: str) -> str:
    """Return *text* with no `volts=` on each `Rail.supply()`, so no rail has a voltage."""
    made = re.sub(r"(= Rail\.supply\(.*?), volts=\"[^\"]*\"\)", r"\1)", text)
    assert "Rail.supply" in text and not re.search(r"Rail\.supply\(.*volts=", made)
    return made


RAILS = pytest.mark.parametrize("rails", [str, bare], ids=["volts", "no volts"])


def supply(devices: str, rows: str, rating: str = "") -> str:
    """Return a drawing with the 24 VDC supply PWS1, *devices* and *rows* in a block on its output."""
    inside = "".join(f"    {line}\n" for line in rows.strip().splitlines())
    return drawing(SUPPLY.replace("RATING", rating) + devices, ON_DC + inside)


def build(tmp_path: Path, text: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def notes(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the problem and the hint of each note, after a check of its level and its place."""
    found = [f for f in built.findings if f.code == "rating-missing"]
    for each in found:
        assert each.level == "info"
        assert each.problem.split()[0].split("'")[0].split(".")[0] in each.frames[0].lines[0]
    return [(f.problem, f.hint) for f in found]


def mistakes(built: BuiltProject) -> list[str]:
    return [str(f) for f in built.findings if f.level != "info"]


# ── Supplies and transformers ───────────────────────────────────────────


def test_a_supply_with_no_rating_gets_its_total(tmp_path: Path) -> None:
    text = supply('A = GasValve("A", ma=1400)\nB = GasValve("B", ma=2000)', "load(A)\nload(B)")
    built = build(tmp_path, text)
    assert notes(built) == [
        (
            "PWS1 states no rating. Its loads add up to 3.4 A.",
            "pick one rated 4.25 A or more, and write its rating with amps=",
        )
    ]
    assert mistakes(built) == []


def test_a_load_with_no_draw_is_named(tmp_path: Path) -> None:
    devices = 'A = GasValve("A", ma=400)\nB = GasValve("B")\nC = GasValve("C")'
    built = build(tmp_path, supply(devices, "load(A)\nload(B)\nload(C)"))
    assert notes(built) == [
        (
            "PWS1 states no rating. Its loads add up to 0.4 A. "
            "B and C state no draw, so the total can be higher.",
            "pick one rated 0.5 A or more, and write its rating with amps=",
        )
    ]


def test_loads_that_all_state_no_draw_give_no_number(tmp_path: Path) -> None:
    devices = 'FU1 = Fuse("FU1")\nA = GasValve("A")'
    # `va=` gives no current on DC, so the hint leaves it out.
    hint = "write what A draws with watts= or ma="
    built = build(tmp_path, supply(devices, "with wire(FU1): load(A)"))
    no_draw = "A states no draw, so the build can't work out the rating."
    assert notes(built) == [
        (f"PWS1 states no rating. {no_draw}", hint),
        (f"FU1 states no rating. {no_draw}", hint),
    ]


@pytest.mark.parametrize(
    ("kind", "total", "hint"),
    [
        ("Transformer", "48 VA", "pick one rated 60 VA or more, and write its rating with va="),
        ("AmpTransformer", "2 A", "pick one rated 2.5 A or more, and write its rating with amps="),
    ],
)
def test_a_transformer_gets_its_total_in_the_unit_of_its_keyword(
    tmp_path: Path, kind: str, total: str, hint: str
) -> None:
    devices = (
        f'T1 = {kind}("T1", primary="480vac", secondary="24vac")\n'
        'X1, X2 = T1.x1("24vac"), T1.x2("24vac-N")\nA = GasValve("A", va=48)'
    )
    rows = "with power(L1, L2): load(T1)\nwith power(X1, ret=X2): load(A)"
    problem = f"T1 states no rating. Its loads add up to {total}."
    assert notes(build(tmp_path, drawing(devices, rows))) == [(problem, hint)]


def test_a_supply_that_takes_watts_gets_its_rating_in_watts(tmp_path: Path) -> None:
    text = supply('A = GasValve("A", ma=500)', "load(A)").replace("= PowerSupply(", "= WattSupply(")
    assert notes(build(tmp_path, text)) == [
        (
            "PWS1 states no rating. Its loads add up to 12 W.",
            "pick one rated 15 W or more, and write its rating with watts=",
        )
    ]


def test_a_supply_that_powers_nothing_gets_no_note(tmp_path: Path) -> None:
    # LS1 joins the + of PWS1 to A, and A returns on N, so its voltage comes from H and N only.
    devices = (
        'PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc")'
        '.spare("L", "N", "-").pin(Earth, PE)\n'
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\nA = GasValve("A", va=10)'
    )
    rows = (
        'with power(PWS1.pos("24vdc"), ret=N):\n    with wire(LS1.no): load(A)\n'
        "with power(H, ret=N):\n    with wire(LS2.no): load(A)"
    )
    built = build(tmp_path, drawing(devices, rows))
    assert built.supplies[0].uncounted == ("A.coil: its voltage comes from rails H/N",)
    assert built.errors == []
    assert notes(built) == []


# ── Protective parts ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("kind", "standard"),
    [("Fuse", "1 A"), ("Breaker", "10 A")],
)
def test_a_protective_part_gets_its_load_and_a_standard_rating(
    tmp_path: Path, kind: str, standard: str
) -> None:
    poles = ", poles=1" if kind == "Breaker" else ""
    devices = f'F1 = {kind}("F1"{poles})\nA = GasValve("A", ma=400)\nB = GasValve("B", ma=100)'
    text = supply(devices, "with wire(F1):\n    load(A)\n    load(B)", ", amps=5")
    assert notes(build(tmp_path, text)) == [
        (
            "F1 states no rating. It carries 0.5 A to A and B.",
            "pick one rated 0.625 A or more, and write its rating with amps=. "
            f"The next standard rating is {standard} (NEC Table 240.6(A))",
        )
    ]


def test_a_fused_disconnect_gets_the_standard_rating_of_a_fuse(tmp_path: Path) -> None:
    devices = 'DS1 = FusedDisconnect("DS1")\nA = Heater("A", amps=2)\nB = Heater("B", amps=2)\n'
    devices += "".join(f'F{n} = Fuse("F{n}")\n' for n in (1, 2, 3))
    rows = "with power(L1, L2, L3):\n    with wire(DS1): load(A)\n"
    rows += "".join(f"with power(L{n}):\n    with wire(F{n}) as X{n}: ...\n" for n in (1, 2, 3))
    rows += "with power(X1, X2, X3): load(B)"
    hint = (
        "pick one rated 2.5 A or more, and write its rating with amps=. "
        "The next standard rating is 3 A (NEC Table 240.6(A))"
    )
    assert notes(build(tmp_path, drawing(devices, rows))) == [
        ("DS1 states no rating. It carries 2 A to A.", hint),
        *((f"{f} states no rating. It carries 2 A to B.", hint) for f in ("F1", "F2", "F3")),
    ]


@pytest.mark.parametrize("given", [True, False, "fuze"])
def test_a_part_says_whether_it_protects_as_a_fuse_or_a_breaker(given: Any) -> None:
    with pytest.raises(TypeError, match='write protects="fuse" or protects="breaker"'):
        Through("1", "2", symbol="fuse", protects=given)


def test_a_type_with_no_rating_keyword_says_so(tmp_path: Path) -> None:
    devices = 'F1 = BareFuse("F1")\nA = GasValve("A", ma=400)'
    ((_, hint),) = notes(build(tmp_path, supply(devices, "with wire(F1): load(A)", ", amps=5")))
    assert hint == (
        "pick one rated 0.5 A or more. BareFuse has no keyword for the rating of path alone. "
        "The next standard rating is 1 A (NEC Table 240.6(A))"
    )


def test_a_rating_on_two_parts_rates_each_of_them(tmp_path: Path) -> None:
    devices = 'F1 = TwoFuses("F1")\nA = GasValve("A", ma=400)\nB = GasValve("B", ma=2000)'
    rows = "with wire(F1.a): load(A)\nwith wire(F1.b): load(B)"
    said = notes(build(tmp_path, supply(devices, rows, ", amps=5")))
    assert [problem for problem, _ in said] == [
        "F1.a states no rating. It carries 0.4 A to A.",
        "F1.b states no rating. It carries 2 A to B.",
    ]

    def rated(amps: float) -> BuiltProject:
        more = devices.replace('"F1"', f'"F1", amps={amps}')
        return build(tmp_path, supply(more, rows, ", amps=5"))

    assert rated(2.5).findings == []
    assert [f.code for f in rated(0.5).errors] == ["protection-current"]


def test_the_rating_of_one_part_wins_over_a_shared_one(tmp_path: Path) -> None:
    devices = 'F1 = OwnFuse("F1", amps=10, ma=200).spare("3", "4")\nA = GasValve("A", ma=400)'
    (error,) = build(tmp_path, supply(devices, "with wire(F1.a): load(A)", ", amps=5")).errors
    assert error.code == "protection-current"
    assert "F1 carries 0.4 A for A, over its rating of 0.2 A" in str(error)


# ── Current that returns through a part ─────────────────────────────────

RETURNS = "Current can return through it, so this note gives no rating."
SPLIT = 'X1, X2, X3, X0 = Rail.supply("X1", "X2", "X3", neutral="X0", volts="208y/120vac")\n'
TWO = 'A = GasValve("A", ma=A_MA)\nB = GasValve("B", ma=B_MA)'


def two(a: int, b: int) -> str:
    return TWO.replace("A_MA", str(a)).replace("B_MA", str(b))


def through(poles: str, rows: str) -> str:
    return f"with power({poles}):\n    with wire(CB1) as (A1, A2, A3): ...\n{rows}"


ON_A3 = "with power(A1, ret=A3): load(A)\nwith power(A2, ret=A3): load(B)"


@dataclass(frozen=True)
class Returning:
    """A drawing in which current returns through *tag*, and the findings when it states *rating*.

    `codes` are the findings of the check of a stated rating. `loads` are the
    loads that go off when a pole of *tag* opens, and `doubt` is the rest of
    the note.
    """

    devices: str
    rows: str
    tag: str
    rating: str
    codes: tuple[str, ...]
    loads: str
    doubt: str = RETURNS


CARRIES_B = "B keeps a supply when F1 opens, so the build can't tell whether F1 carries B."
ALSO_B = CARRIES_B.replace("F1 carries", "F1 also carries")
BEHIND = 'CB9 = Breaker("CB9", poles=3, amps=30)\nF1 = Fuse("F1")\n'
FUSED = "with power(L1, L2, L3):\n    with wire(CB9) as (a1, a2, a3): ...\n"
VA = 'A = GasValve("A", va=460)\nB = GasValve("B", va=4600)'


CASES = {
    "two loads on one neutral pole": Returning(
        'CB1 = Breaker("CB1", poles=3)\n' + two(1000, 1000),
        through("H, H, N", ON_A3),
        "CB1",
        "amps=1.25",
        ("protection-current",),
        "A and B",
    ),
    "a split supply": Returning(
        'CB1 = Breaker("CB1", poles=3)\n' + two(1000, 2000),
        through("X1, X2, X0", ON_A3),
        "CB1",
        "amps=2.5",
        (),
        "A and B",
    ),
    "a split supply over the rating of a line": Returning(
        'CB1 = Breaker("CB1", poles=3)\n' + two(1000, 2000),
        through("X1, X2, X0", ON_A3),
        "CB1",
        "amps=1",
        ("protection-current",),
        "A and B",
    ),
    "a four-wire load on a fused neutral (B1)": Returning(
        'CB1 = Breaker("CB1", poles=3, amps=15)\nFN = Fuse("FN")\nA = FourWire("A", amps=10)',
        through(
            "X1, X2, X3",
            "with power(X0):\n    with wire(FN) as A0: ...\nA.pin(Return, A0)\nwith power(A1, A2, A3): load(A)",
        ),
        "FN",
        "amps=5",
        # The neutral carries nothing when A is balanced, and 10 A when one line is on.
        ("protection-current",),
        "A",
    ),
    "a load that returns past the fuse (B2)": Returning(
        'F1 = Fuse("F1")\nLS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\n' + two(400, 400),
        "with power(P):\n    with wire(F1, LS1.no) as X: ...\nLS2.pin({'13': X, '14': M})\n"
        "with power(X, ret=M): load(A)\nwith power(P, ret=X): load(B)",
        "F1",
        "amps=0.5",
        (),
        "A",
        ALSO_B,
    ),
    "a return through an output of a card": Returning(
        'F1 = Fuse("F1")\nOUT = Card("OUT")\n' + two(400, 400),
        "with power(P):\n    with wire(F1) as X: ...\nwith power(X):\n    with wire(OUT.y) as Z: ...\n"
        "with power(X, ret=M): load(A)\nwith power(P, ret=Z): load(B)",
        "F1",
        "amps=0.5",
        (),
        "A",
        "The build finds no supply across B, so it can't tell whether F1 also carries B.",
    ),
    "a return through a contact (B3)": Returning(
        'CB1 = Breaker("CB1", poles=3)\nLS1 = LimitSwitch("LS1")\n' + two(1000, 1000),
        through(
            "H, H, N",
            "with power(A1, ret=A3): load(A)\nB.pin(Return, And(LS1.no, A3))\nwith power(A2): load(B)",
        ),
        "CB1",
        "amps=1.25",
        ("protection-current",),
        "A and B",
    ),
    "a fuse in a return that feeds another load (R3-1)": Returning(
        BEHIND + VA,
        FUSED
        + "B.pin(Return, And(F1, a2))\nwith power(a1): load(B)\nwith power(a2, ret=a3): load(A)",
        "F1",
        "amps=0.5",
        ("protection-current",),
        "B",
    ),
    "the same behind a contact (R3-1)": Returning(
        BEHIND + 'LS1 = LimitSwitch("LS1")\n' + VA,
        FUSED + "B.pin(Return, And(LS1.no, F1, a2))\nwith power(a1): load(B)\n"
        "with power(a2, ret=a3): load(A)",
        "F1",
        "amps=0.5",
        ("protection-current",),
        "B",
    ),
    "a fuse in a return to a DC point (R3-1)": Returning(
        'F1 = Fuse("F1")\nLS1 = LimitSwitch("LS1")\n' + two(400, 4000),
        "with power(M):\n    with wire(LS1.no) as X: ...\nB.pin(Return, And(F1, X))\n"
        "with power(P): load(B)\nwith power(P, ret=X): load(A)",
        "F1",
        "amps=0.5",
        ("protection-current",),
        "B",
    ),
    "a fuse in a return to a neutral pole (R3-1)": Returning(
        BEHIND + two(100, 1000),
        FUSED.replace("L1, L2, L3", "H, H, N")
        + "B.pin(Return, And(F1, a3))\nwith power(a1): load(B)\nwith power(a2, ret=a3): load(A)",
        "F1",
        "amps=0.5",
        ("protection-current",),
        "B",
    ),
    "a fuse in a return to a line (R3-1)": Returning(
        'F1 = Fuse("F1")\n' + VA,
        "B.pin(Return, And(F1, L2))\nwith power(L1): load(B)\nwith power(L2, ret=L3): load(A)",
        "F1",
        "amps=0.5",
        ("protection-current",),
        "B",
    ),
    "a second path to a load": Returning(
        'F1 = Fuse("F1")\nF2 = Fuse("F2", amps=5)\nLS1 = LimitSwitch("LS1")\n'
        + 'B = GasValve("B", ma=400)',
        "with power(P):\n    with wire(F1) as X: ...\n    with wire(F2) as Y: ...\n"
        "LS1.pin({'13': X, '14': Y})\nwith power(X, ret=M): load(B)",
        "F1",
        "amps=0.5",
        (),
        "",
        CARRIES_B,
    ),
    "a load that returns through the fuse or past it (R4-1)": Returning(
        'F1 = Fuse("F1")\nLS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\n' + two(1000, 20000),
        "with power(X1):\n    with wire(F1) as X: ...\nwith power(X, ret=X0): load(A)\n"
        "B.pin(Return, And(LS1.no, X))\nLS2.pin({'13': B['2'], '14': X0})\nwith power(X2): load(B)",
        "F1",
        "amps=1.25",
        # With LS1 closed and LS2 open, F1 carries the 20 A of B.
        ("protection-current",),
        "A",
        ALSO_B,
    ),
    "a load with a return on two poles (R4-1)": Returning(
        'CB1 = Breaker("CB1", poles=3)\nLS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\n'
        + two(1000, 2000),
        through(
            "X1, X2, X0",
            "with power(A1, ret=A3): load(A)\nB.pin(Return, And(LS1.no, A1))\n"
            "LS2.pin({'13': B['2'], '14': A3})\nwith power(A2): load(B)",
        ),
        "CB1",
        "amps=2.5",
        # With LS1 closed and LS2 open, the pole on X1 carries A and B, 2.9 A in all.
        ("protection-current",),
        "A and B",
        f"{RETURNS} B keeps a supply when a pole of CB1 opens, "
        "so the build can't tell what CB1 carries.",
    ),
    "a contact beside the fuse": Returning(
        'F1 = Fuse("F1")\nLS1 = LimitSwitch("LS1")\nB = GasValve("B", ma=400)',
        "with power(P):\n    with wire(F1) as X: ...\nLS1.pin({'13': P, '14': X})\n"
        "with power(X, ret=M): load(B)",
        "F1",
        "amps=0.5",
        (),
        "",
        CARRIES_B,
    ),
    "a fuse on the way to the return": Returning(
        'F1 = Fuse("F1")\n' + two(400, 400),
        "B.pin(Return, And(F1, M))\nwith power(P): load(B)\nwith power(P, ret=M): load(A)",
        "F1",
        "amps=0.1",
        ("protection-current",),
        "B",
    ),
    "a fuse in the return of the supply": Returning(
        'F1 = Fuse("F1")\nA = GasValve("A", ma=400)\nB = GasValve("B")',
        "with power(M):\n    with wire(F1) as BACK: ...\n"
        "with power(P, ret=BACK):\n    load(A)\n    load(B)",
        "F1",
        "amps=0.1",
        ("protection-current",),
        "A and B",
    ),
}


def returning(case: Returning) -> str:
    dc = SUPPLY.replace("RATING", ", amps=5") if "power(P" in case.rows else ""
    text = drawing(dc + case.devices, case.rows)
    return text.replace('with Location("Main")', SPLIT + 'with Location("Main")')


@RAILS
@pytest.mark.parametrize("case", list(CASES.values()), ids=list(CASES))
def test_a_part_that_current_returns_through_gets_no_number(
    tmp_path: Path, case: Returning, rails: Callable[[str], str]
) -> None:
    circuit = f"It is in the circuit of {case.loads}. " if case.loads else ""
    built = build(tmp_path, rails(returning(case)))
    assert built.errors == []
    assert notes(built) == [
        (
            f"{case.tag} states no rating. {circuit}{case.doubt}",
            f"pick {case.tag} by hand, and write its rating with amps=",
        )
    ]


@pytest.mark.parametrize("case", list(CASES.values()), ids=list(CASES))
def test_a_stated_rating_is_checked_against_the_current_that_returns(
    tmp_path: Path, case: Returning
) -> None:
    built = build(tmp_path, follow(returning(case), case.tag, case.rating))
    assert notes(built) == []
    codes = [f.code for f in built.findings if f.code.startswith("protection")]
    assert tuple(codes) == case.codes


def test_the_gauge_hint_reads_the_current_of_the_lines(tmp_path: Path) -> None:
    devices = 'CB1 = Breaker("CB1", poles=3, amps=30)\n' + two(20000, 20000)
    path = tmp_path / "panel.py"
    case = Returning(devices, through("X1, X2, X0", ON_A3), "CB1", "", (), "")
    text = returning(case)
    assert text.count("wire(CB1)") == 1
    path.write_text(text.replace("wire(CB1)", 'wire(CB1(gauge="14 AWG"))'), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    (found,) = [f for f in built.findings if f.code == "wire-gauge"]
    assert found.hint == 'write gauge="10 AWG"'
    assert built.protections[0].minimum == 25


@RAILS
def test_a_breaker_with_only_feeding_poles_gets_its_number(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    # HT has no Return pin. C1's coil returns on L2 above F1, so F1 does not carry it.
    devices = (
        'CB1 = Breaker("CB1", poles=3, amps=30)\nF1 = Breaker("F1", poles=3)\n'
        'A = GasValve("A", ma=100)\nHT = Heater("HT", amps=4)'
    )
    rows = (
        "with power(L1, L2, L3):\n    with wire(CB1) as (A1, A2, A3):\n"
        "        with wire(F1): load(HT)\nwith power(A1, ret=A2): load(A)"
    )
    ((problem, hint),) = notes(build(tmp_path, rails(drawing(devices, rows))))
    assert problem == "F1 states no rating. It carries 4 A to HT."
    assert hint.startswith("pick one rated 5 A or more, ")


def test_a_tag_with_a_colon_builds(tmp_path: Path) -> None:
    devices = 'F1 = Fuse("F1")\nA = GasValve("A", ma=400)\nB = GasValve("B: 2")'
    said = notes(build(tmp_path, supply(devices, "with wire(F1):\n    load(A)\n    load(B)")))
    assert len(said) == 2
    assert all("B__2 states no draw" in problem for problem, _ in said)


def test_two_devices_with_one_tag_are_named_once(tmp_path: Path) -> None:
    devices = 'A = GasValve("A", ma=400)\nB = GasValve("A", ma=400)'
    built = build(tmp_path, supply(devices, "load(A)\nload(B)", ", amps=0.5"))
    assert built.supplies[0].counted == ("A.coil",)
    (found,) = [f for f in built.findings if f.code == "supply-current"]
    assert "PWS1 supplies 0.8 A to A, over its rating of 0.5 A" in str(found)


def test_the_total_can_be_higher_for_each_reason(tmp_path: Path) -> None:
    devices = (
        'PWS2 = PowerSupply("PWS2", volts_in="480vac", volts_out="24vdc", amps=5)'
        '.spare("L", "N").pin({Earth: PE, "-": M})\n'
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\n'
        'A = GasValve("A", ma=400)\nB = GasValve("B", ma=300)'
    )
    rows = (
        "with power(P, ret=M):\n    load(B)\n    with wire(LS1.no): load(A)\n"
        'with power(PWS2.pos("24vdc-2"), ret=M):\n    with wire(LS2.no): load(A)'
    )
    built = build(tmp_path, drawing(SUPPLY.replace("RATING", "") + devices, rows))
    ((problem, _),) = [x for x in notes(built) if x[0].startswith("PWS1")]
    assert problem.startswith("PWS1 states no rating. Its loads add up to 0.3 A. ")
    assert "PWS1 and PWS2 feed it at once. So the total can be higher." in problem


def test_a_second_output_gets_its_own_note(tmp_path: Path) -> None:
    devices = 'D = Dual("D", amps=5)\nA = GasValve("A", ma=400)\nB = GasValve("B", ma=400)'
    rows = 'with power(D.p24("24v"), ret=D.c24("0v")): load(A)\nwith power(D.p5("5v"), ret=D.c5("0v5")): load(B)'
    assert notes(build(tmp_path, drawing(devices, rows))) == [
        (
            "D's output p5/c5 states no rating. Its loads add up to 0.4 A.",
            "pick one rated 0.5 A or more. Dual has no keyword for the rating of p5 and c5 alone",
        )
    ]


def test_a_draw_stated_by_fla_is_the_draw_of_a_motor(tmp_path: Path) -> None:
    devices = 'F1 = Fuse("F1")\nMX = FlaMotor("MX", fla=3)'
    ((problem, hint),) = notes(
        build(tmp_path, supply(devices, "with wire(F1): load(MX)", ", amps=5"))
    )
    assert "MX's full-load current is 3 A on its nameplate." in problem
    assert hint == "size F1 for MX by NEC 430.52, and write its rating with amps="


@pytest.mark.parametrize(
    ("motor", "said"),
    [
        ("hp=2, fla=3.1", "MTR1's full-load current is 3.4 A in NEC Table 430.250."),
        ("fla=3.1", "MTR1's full-load current is 3.1 A on its nameplate."),
        ("", "MTR1 states no hp= and no nameplate current."),
        (
            "hp=4",
            "The build can't tell MTR1's full-load current: "
            "NEC Table 430.250 gives no current for 4 hp at 460 V.",
        ),
    ],
)
def test_a_breaker_on_a_motor_gets_no_rating_to_pick(tmp_path: Path, motor: str, said: str) -> None:
    devices = (
        'CB1 = Breaker("CB1", poles=3)\n'
        f'MTR1 = Motor("MTR1", {motor + ", " if motor else ""}volts="460vac").pin(Earth, PE)'
    )
    rows = "with power(L1, L2, L3):\n    with wire(CB1): load(MTR1)"
    assert notes(build(tmp_path, drawing(devices, rows))) == [
        (
            f"CB1 states no rating. It feeds MTR1. {said} "
            "The build sizes no breaker or fuse for a motor.",
            "size CB1 for MTR1 by NEC 430.52, and write its rating with amps=",
        )
    ]


# ── Contactors and overloads ────────────────────────────────────────────


def starter(one: str, two: str | None = None, contactor: str = "", overload: str = "") -> str:
    """Return a drawing with C1 and OL1 on MTR1, and on MTR2 too when *two* gives its keywords."""
    motors = [one] if two is None else [one, two]
    devices = [f'OL1 = Overload("OL1"{overload}).spare("95", "96", "97", "98")']
    devices.append(f'C1 = Contactor("C1"{contactor}).mount(OL1).spare("A1", "A2")')
    devices += [f'M{i} = Motor("M{i}"{m}).pin(Earth, PE)' for i, m in enumerate(motors, 1)]
    loads = "\n".join(f"        load(M{i})" for i in range(1, len(motors) + 1))
    return drawing("\n".join(devices), f"with power(L1, L2, L3):\n    with wire(C1, OL1):\n{loads}")


def test_a_starter_gets_the_horsepower_and_the_current_of_its_motor(tmp_path: Path) -> None:
    assert notes(build(tmp_path, starter(', hp=2, fla=3.1, volts="460vac"'))) == [
        (
            "OL1 states no range. It protects M1, whose nameplate current is 3.1 A.",
            "pick one whose range holds 3.1 A, and write its range with amps=",
        ),
        (
            "C1 states no horsepower rating. It switches M1, which is 2 hp.",
            "pick one rated 2 hp or more at 460 VAC, and write its rating with hp=",
        ),
    ]


def test_a_contactor_on_two_motors_gets_the_sum(tmp_path: Path) -> None:
    by_hand = (
        "OL1 states no range. It protects M1 and M2. "
        "The build sizes an overload for one motor only.",
        "pick OL1 by hand, and write its range with amps=",
    )
    assert notes(build(tmp_path, starter(", hp=2", ", hp=3"))) == [
        by_hand,
        (
            "C1 states no horsepower rating. It switches M1 and M2, which are 5 hp together.",
            "pick one rated 5 hp or more at 480 VAC, and write its rating with hp=",
        ),
    ]
    assert notes(build(tmp_path, starter(", hp=2", ""))) == [
        by_hand,
        (
            "C1 states no horsepower rating. It switches M1 and M2. M1 is 2 hp. "
            "M2 states no hp=, so the total can be higher.",
            "pick one rated 2 hp or more at 480 VAC, and write its rating with hp=",
        ),
    ]


def test_other_loads_on_the_poles_of_a_starter_are_named(tmp_path: Path) -> None:
    text = starter(', hp=2, fla=3, volts="460vac"').replace(
        "with Sheet", '    HT = Heater("HT", amps=20)\nwith Sheet', 1
    )
    assert notes(build(tmp_path, text.rstrip() + "\n            load(HT)\n")) == [
        (
            "OL1 states no range. It protects M1 and HT. "
            "The build sizes an overload for one motor only.",
            "pick OL1 by hand, and write its range with amps=",
        ),
        (
            "C1 states no horsepower rating. It switches M1, which is 2 hp. "
            "It switches HT too. The horsepower does not include HT.",
            "pick one rated 2 hp or more at 460 VAC, and write its rating with hp=",
        ),
    ]


def test_the_hint_for_single_phase_motors_says_so(tmp_path: Path) -> None:
    devices = (
        'C1 = Contactor("C1").spare("A1", "A2")\n'
        'M1 = OnePhase("M1", hp=2)\nM2 = OnePhase("M2", hp=1)'
    )
    rows = (
        "with power(L1, L2, L3):\n    with wire(C1) as (A1, A2, A3): ...\n"
        "with power(A1, A2): load(M1)\nwith power(A2, A3): load(M2)"
    )
    ((_, hint),) = notes(build(tmp_path, drawing(devices, rows)))
    assert hint == (
        "pick one rated 3 hp or more for single-phase motors at 480 VAC, "
        "and write its rating with hp="
    )


def test_the_hint_names_the_nameplate_keyword_of_the_type(tmp_path: Path) -> None:
    text = starter(", hp=2").replace("= Motor(", "= AmpMotor(")
    (_, hint), _ = notes(build(tmp_path, text))
    assert hint == "write the full-load current on M1's nameplate with amps="


def states(built: BuiltProject) -> dict[str, str]:
    """Return what the note of each part says after "states", by the part's name."""
    return dict(problem.split(" states ", 1) for problem, _ in notes(built))


STARTER = """
CB9 = Breaker("CB9", poles=3, amps=30)
OL1 = Overload("OL1").spare("95", "96").spare("97", "98")
C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
M1 = Motor("M1", hp=2, fla=3.4).pin(Earth, PE)
T1 = Transformer("T1", primary="480vac", secondary="120vac", va=100)
SV = GasValve("SV", va=20)
"""
SECOND = """
OL2 = Overload("OL2").spare("95", "96").spare("97", "98")
C2 = Contactor("C2").mount(OL2).spare("A1", "A2")
M2 = Motor("M2", hp=3, fla=4.8).pin(Earth, PE)
HT = Heater("HT", amps=4)
"""
FEEDER = """
with power(L1, L2, L3):
    with wire(CB9) as (a1, a2, a3): ...
with power(a1, a2, a3):
    with wire(C1, OL1): load(M1)
"""
SECONDARY = """
with power(T1.x1("X1"), ret=T1.x2("X2")): load(SV)
"""


@RAILS
@pytest.mark.parametrize(
    ("devices", "rows"),
    [
        (STARTER, FEEDER + "with power(a1, a2): load(T1)" + SECONDARY),
        (
            STARTER + 'CB8 = Breaker("CB8", poles=2, amps=5)',
            FEEDER + "with power(a1, a2):\n    with wire(CB8): load(T1)" + SECONDARY,
        ),
        (
            STARTER.split("T1 =")[0] + 'A = GasValve("A", va=20)',
            FEEDER + "with power(a1, ret=a2): load(A)",
        ),
    ],
    ids=["a transformer", "a transformer behind a breaker", "a valve on two lines"],
)
def test_a_load_beside_a_starter_is_not_on_its_poles(
    tmp_path: Path, devices: str, rows: str, rails: Callable[[str], str]
) -> None:
    said = states(build(tmp_path, rails(drawing(devices, rows))))
    assert said["OL1"] == "no range. It protects M1, whose nameplate current is 3.4 A."
    assert said["C1"] == "no horsepower rating. It switches M1, which is 2 hp."


REVERSING = STARTER.split("T1 =")[0].replace('C1 = Contactor("C1")', 'CF = Contactor("CF")') + (
    'CR = Contactor("CR").spare("A1", "A2")\nA = GasValve("A", ma=100)\n'
)
BOTH = """
with power(L1, L2, L3):
    with wire(CB9) as (a1, a2, a3): ...
with power(a1, a2, a3):
    with wire(CF) as (b1, b2, b3):
        with wire(OL1): load(M1)
CR.pin({"1L1": a3, "3L2": a2, "5L3": a1, "2T1": b1, "4T2": b2, "6T3": b3})
"""
MAY_CARRY = (
    "{0} keeps a supply when {1} opens, so the build can't tell whether {1} also carries {0}."
)


@RAILS
@pytest.mark.parametrize(
    ("devices", "rows"),
    [
        ("", "with power(a1, ret=a2): load(A)"),
        ("", "with power(a1, ret=a3): load(A)"),
        (
            'F1 = Fuse("F1", amps=1)',
            "with power(a1):\n    with wire(F1) as f1: ...\nwith power(f1, ret=a2): load(A)",
        ),
        ("", "with power(b1, ret=b2): load(A)"),
    ],
    ids=["beside it", "on the two swapped lines", "behind a fuse", "after the contactors"],
)
def test_a_load_by_a_reversing_starter_is_a_doubt_and_the_horsepower_stays(
    tmp_path: Path, devices: str, rows: str, rails: Callable[[str], str]
) -> None:
    built = build(tmp_path, rails(drawing(REVERSING + devices, BOTH + rows)))
    assert built.errors == []
    said = states(built)
    assert said["OL1"] == "no range. It protects M1, whose nameplate current is 3.4 A."
    for tag in ("CF", "CR"):
        assert said[tag] == (
            f"no horsepower rating. It switches M1, which is 2 hp. {MAY_CARRY.format('A', tag)} "
            "The horsepower does not include A."
        )
        hint = dict(notes(built))[f"{tag} states {said[tag]}"]
        assert hint.startswith("pick one rated 2 hp or more at ")


@RAILS
def test_two_motors_by_a_reversing_starter_are_both_a_doubt(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = REVERSING.split("A =")[0] + 'M2 = OnePhase("M2", hp=1)'
    found = notes(build(tmp_path, rails(drawing(devices, BOTH + "with power(a1, a2): load(M2)"))))
    for tag in ("CF", "CR"):
        assert (
            f"{tag} states no horsepower rating. M1 and M2 keep a supply when {tag} opens, "
            f"so the build can't tell whether {tag} carries M1 and M2.",
            f"pick {tag} by hand, and write its rating with hp=",
        ) in found


@RAILS
def test_two_contactors_in_parallel_do_not_carry_the_load_beside_them(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    rows = BOTH.replace('"1L1": a3, "3L2": a2, "5L3": a1', '"1L1": a1, "3L2": a2, "5L3": a3')
    text = drawing(REVERSING, rows + "with power(a1, ret=a2): load(A)")
    said = states(build(tmp_path, rails(text)))
    assert said["OL1"] == "no range. It protects M1, whose nameplate current is 3.4 A."
    assert said["CF"] == said["CR"] == "no horsepower rating. It switches M1, which is 2 hp."


@RAILS
def test_an_overload_with_a_contactor_around_it_keeps_the_range_of_its_motor(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("T1 =")[0] + 'C2 = Contactor("C2").spare("A1", "A2")'
    rows = FEEDER.replace("wire(C1, OL1):", "wire(C1, OL1) as (b1, b2, b3):") + (
        'C2.pin({"1L1": a1, "3L2": a2, "5L3": a3, "2T1": b1, "4T2": b2, "6T3": b3})'
    )
    said = states(build(tmp_path, rails(drawing(devices, rows))))
    assert said["OL1"] == "no range. It protects M1, whose nameplate current is 3.4 A."


@RAILS
def test_a_star_delta_starter_gets_the_numbers_of_its_motor(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("M1 =")[0] + (
        'C2 = Contactor("C2").spare("A1", "A2")\nC3 = Contactor("C3").spare("A1", "A2")\n'
        'M1 = SixLead("M1", hp=2, fla=3.4)'
    )
    rows = FEEDER.replace("wire(C1, OL1): load(M1)", "wire(C1, OL1) as (u1, v1, w1): ...") + (
        "with power(a3, a1, a2):\n    with wire(C2) as (u2, v2, w2): ...\n"
        'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})\n'
        "with power(u2, v2, w2): feed(C3.poles)\n"
        'C3.pin("2T1", C3["4T2"]).pin("4T2", C3["6T3"])'
    )
    built = build(tmp_path, rails(drawing(devices, rows)))
    assert built.errors == []
    assert states(built) == {
        "OL1": "no range. It protects M1, whose nameplate current is 3.4 A.",
        "C1": "no horsepower rating. It switches M1, which is 2 hp.",
        "C2": "no horsepower rating. It switches M1, which is 2 hp.",
        "C3": "no horsepower rating. It switches M1, which is 2 hp.",
    }


@RAILS
def test_two_starters_on_one_feeder_each_name_their_own_loads(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("T1 =")[0] + SECOND
    rows = FEEDER + (
        "with power(a1, a2, a3):\n    with wire(C2) as (b1, b2, b3):\n"
        "        with wire(OL2): load(M2)\n        load(HT)"
    )
    said = states(build(tmp_path, rails(drawing(devices, rows))))
    assert said["OL1"] == "no range. It protects M1, whose nameplate current is 3.4 A."
    assert said["OL2"] == "no range. It protects M2, whose nameplate current is 4.8 A."
    assert said["C1"] == "no horsepower rating. It switches M1, which is 2 hp."
    assert said["C2"].endswith("It switches HT too. The horsepower does not include HT.")


@RAILS
def test_a_load_that_returns_through_a_starter_is_on_its_poles(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("T1 =")[0] + 'LS1 = LimitSwitch("LS1")\nA = GasValve("A", ma=100)'
    rows = (
        "with power(L1, L2, L3):\n    with wire(CB9) as (a1, a2, a3): ...\n"
        "with power(a1, a2, a3):\n    with wire(C1, OL1) as (b1, b2, b3): load(M1)\n"
        "A.pin(Return, And(LS1.no, b2))\nwith power(L1): load(A)"
    )
    said = states(build(tmp_path, rails(drawing(devices, rows))))
    assert said["OL1"].startswith("no range. It protects M1 and A. ")
    assert said["C1"].endswith("It switches A too. The horsepower does not include A.")


@RAILS
def test_a_load_with_one_return_through_a_starter_and_one_past_it_is_a_doubt(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("T1 =")[0] + (
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\nA = GasValve("A", ma=100)'
    )
    rows = FEEDER.replace("wire(C1, OL1):", "wire(C1, OL1) as (b1, b2, b3):") + (
        "A.pin(Return, And(LS1.no, b2))\nLS2.pin({'13': A['2'], '14': L2})\nwith power(L1): load(A)"
    )
    overload, contactor = notes(build(tmp_path, rails(drawing(devices, rows))))
    assert overload == (
        f"OL1 states no range. It protects M1. {MAY_CARRY.format('A', 'OL1')}",
        "pick OL1 by hand, and write its range with amps=",
    )
    assert contactor[0].endswith(
        f"{MAY_CARRY.format('A', 'C1')} The horsepower does not include A."
    )


@RAILS
def test_a_motor_that_may_return_through_a_contactor_takes_its_number_away(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = STARTER.split("T1 =")[0] + (
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\nM2 = LineMotor("M2", hp=1)'
    )
    rows = FEEDER.replace("wire(C1, OL1):", "wire(C1, OL1) as (b1, b2, b3):") + (
        "M2.pin(Return, And(LS1.no, b2))\nLS2.pin({'13': M2['2'], '14': L2})\nwith power(L1): load(M2)"
    )
    assert notes(build(tmp_path, rails(drawing(devices, rows))))[1] == (
        "C1 states no horsepower rating. It switches M1, which is 2 hp. "
        + MAY_CARRY.format("M2", "C1"),
        "pick C1 by hand, and write its rating with hp=",
    )


ONE_POLE = """
CB9 = Breaker("CB9", poles=3, amps=30)
CX = OnePole("CX")
OLX = OneTrip("OLX")
MB = LineMotor("MB", hp=1, fla=2)
"""
ON_B = "with power(a2, ret=a3): load(MB)\n"


@RAILS
@pytest.mark.parametrize("part", ["CX", "OLX"])
def test_a_part_in_the_return_of_a_motor_is_sized_for_that_motor(
    tmp_path: Path, part: str, rails: Callable[[str], str]
) -> None:
    # MB is on a2, past the part, where the one-way walk goes on to it (R5-1).
    devices = ONE_POLE.replace("CX =" if part == "OLX" else "OLX =", "XX =") + (
        'XX.spare("1", "2")\nMA = LineMotor("MA", hp=5, fla=9)'
    )
    rows = FUSED + f"MA.pin(Return, And({part}, a2))\nwith power(a1): load(MA)\n{ON_B}"
    ((problem, hint),) = notes(build(tmp_path, rails(drawing(devices, rows))))
    if part == "CX":
        assert problem == "CX states no horsepower rating. It switches MA, which is 5 hp."
        assert hint.startswith("pick one rated 5 hp or more ")
    else:
        assert problem == "OLX states no range. It protects MA, whose nameplate current is 9 A."
        assert hint.startswith("pick one whose range holds 9 A, ")


@RAILS
def test_a_part_that_carries_no_motor_gets_no_note_for_a_motor_past_it(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = ONE_POLE + 'A = GasValve("A", ma=100)'
    rows = FUSED + f"A.pin(Return, And(CX, OLX, a2))\nwith power(a1): load(A)\n{ON_B}"
    built = build(tmp_path, rails(drawing(devices, rows)))
    assert built.errors == []
    assert notes(built) == []


@RAILS
def test_the_horsepower_of_a_motor_that_returns_through_a_contactor_counts(
    tmp_path: Path, rails: Callable[[str], str]
) -> None:
    devices = ONE_POLE + 'OLX.spare("1", "2")\nMA = LineMotor("MA", hp=5, fla=9)'
    rows = FUSED + (
        "with power(a2):\n    with wire(CX) as x: ...\n"
        "with power(a1, ret=x): load(MA)\nwith power(x, ret=a3): load(MB)"
    )
    ((problem, hint),) = notes(build(tmp_path, rails(drawing(devices, rows))))
    assert (
        problem == "CX states no horsepower rating. It switches MA and MB, which are 6 hp together."
    )
    assert hint.startswith("pick one rated 6 hp or more ")


def test_a_motor_with_no_supply_is_not_stated_as_carried(tmp_path: Path) -> None:
    devices = SUPPLY.replace("RATING", ", amps=5") + ONE_POLE.split("\n", 2)[2]
    devices += 'A = GasValve("A", ma=100)'
    rows = "with power(H, ret=M):\n    with wire(CX, OLX): load(MB)\nwith power(P, ret=M): load(A)"
    built = build(tmp_path, drawing(devices, rows))
    why = "The build finds no supply across MB, so it can't tell whether {0} carries MB."
    assert notes(built) == [
        (
            f"CX states no horsepower rating. {why.format('CX')}",
            "pick CX by hand, and write its rating with hp=",
        ),
        (
            f"OLX states no range. {why.format('OLX')}",
            "pick OLX by hand, and write its range with amps=",
        ),
    ]


def test_a_fuse_does_not_feed_a_sensor_past_it(tmp_path: Path) -> None:
    # PX is on a2, past F1. It draws through its own contact, so no pin says what carries it (R6-1).
    devices = ONE_POLE.split("CX =")[0] + (
        'F1 = Fuse("F1")\nMA = LineMotor("MA", hp=5, fla=9)\n'
        'PX = TwoWire("PX", ma=100)\nA = GasValve("A", ma=100)'
    )
    rows = FUSED + (
        "MA.pin(Return, And(F1, a2))\nwith power(a1): load(MA)\n"
        "with power(a2):\n    with wire(PX) as x: ...\nwith power(x, ret=a3): load(A)"
    )
    ((problem, _),) = notes(build(tmp_path, drawing(devices, rows)))
    assert "It feeds MA. " in problem
    assert "The build did not count PX" in problem


def test_a_breaker_lists_the_loads_that_it_feeds_once(tmp_path: Path) -> None:
    devices = ONE_POLE.split("CX =")[0].replace(", amps=30", "") + (
        'MA = LineMotor("MA", hp=5)\nMB = LineMotor("MB", hp=1)\nA = GasValve("A", ma=100)'
    )
    rows = FUSED + "with power(a1, ret=a2):\n    load(MA)\n    load(A)\n" + ON_B
    ((problem, _),) = notes(build(tmp_path, drawing(devices, rows)))
    assert "It feeds MA, MB and A. " in problem


DC = SUPPLY.replace("RATING", ", amps=5")
PWS2 = """
PWS2 = PowerSupply("PWS2", volts_in="480vac", volts_out="24vdc", amps=5)
PWS2.spare("L", "N").pin({Earth: PE, "-": M})
P2 = PWS2.pos("24vdc-2")
"""
FUSES = 'F1 = Fuse("F1")\nF2 = Fuse("F2")\n'
TWO_FEEDS = (
    "with power({}):\n    with wire(F1) as x: ...\nwith power({}):\n    with wire(F2) as y: ...\n"
)
MAY_BE = "no rating. {1} a supply when {0} opens, so the build can't tell whether {0} carries {2}."
CIRCUIT_OF_A = f"no rating. It is in the circuit of A. {RETURNS}"


def switches(count: int) -> str:
    return "".join(f'LS{i} = LimitSwitch("LS{i}")\n' for i in range(1, count + 1))


PANELS = {
    "two supplies with one minus": (
        DC + PWS2 + FUSES + two(400, 800),
        TWO_FEEDS.format("P", "P2")
        + "with power(x, ret=M): load(A)\nwith power(y, ret=M): load(B)",
        {"F1": "no rating. It carries 0.4 A to A.", "F2": "no rating. It carries 0.8 A to B."},
    ),
    "two supplies for one load": (
        DC + PWS2 + FUSES + switches(2) + 'A = GasValve("A", ma=400)',
        TWO_FEEDS.format("P", "P2")
        + "with power(x):\n    with wire(LS1.no) as z: ...\nLS2.pin({'13': y, '14': z})\n"
        "with power(z, ret=M): load(A)",
        {tag: MAY_BE.format(tag, "A keeps", "A") for tag in ("F1", "F2")},
    ),
    "a contact between the loads of two fuses": (
        DC + FUSES + switches(1) + two(400, 800),
        TWO_FEEDS.format("P", "P")
        + "with power(x, ret=M): load(A)\nwith power(y, ret=M): load(B)\n"
        "LS1.pin({'13': x, '14': y})",
        {tag: MAY_BE.format(tag, "A and B keep", "A and B") for tag in ("F1", "F2")},
    ),
    "a fuse in each line of a load": (
        FUSES + 'A = GasValve("A", ma=1000)',
        TWO_FEEDS.format("L1", "L2") + "with power(x, ret=y): load(A)",
        {"F1": "no rating. It carries 1 A to A.", "F2": CIRCUIT_OF_A},
    ),
    "a fuse in X2 of a transformer": (
        'T1 = Transformer("T1", primary="480vac", secondary="120vac", va=500)\n'
        'F1 = Fuse("F1")\nA = GasValve("A", ma=100)',
        'with power(L1, L2): load(T1)\nwith power(T1.x2("X2")):\n    with wire(F1) as x: ...\n'
        'with power(T1.x1("X1"), ret=x): load(A)',
        {"F1": CIRCUIT_OF_A},
    ),
    "a bridge of four contacts": (
        DC + 'F1 = Fuse("F1")\n' + switches(4) + 'A = GasValve("A", ma=400)',
        "with power(P):\n    with wire(F1) as x: ...\n"
        "with power(x):\n    with wire(LS1.no) as y: ...\n    with wire(LS2.no) as z: ...\n"
        "with power(y, ret=z): load(A)\nLS3.pin({'13': y, '14': M})\nLS4.pin({'13': z, '14': M})",
        {"F1": CIRCUIT_OF_A},
    ),
}


@RAILS
@pytest.mark.parametrize(("devices", "rows", "said"), list(PANELS.values()), ids=list(PANELS))
def test_each_fuse_of_a_panel_names_its_loads(
    tmp_path: Path, devices: str, rows: str, said: dict[str, str], rails: Callable[[str], str]
) -> None:
    built = build(tmp_path, rails(drawing(devices, rows)))
    assert built.errors == []
    assert states(built) == said


def test_two_supplies_give_no_voltage_between_them(tmp_path: Path) -> None:
    devices = SUPPLY.replace("RATING", ", amps=5") + 'F1 = Fuse("F1")\n' + two(400, 400)
    rows = (
        "with power(P):\n    with wire(F1) as X: ...\nwith power(X, ret=M): load(A)\n"
        "with power(H, ret=X): load(B)"
    )
    ((problem, _),) = notes(build(tmp_path, drawing(devices, rows)))
    assert "It is in the circuit of A. The build finds no supply across B, " in problem


def test_single_phase_and_three_phase_horsepower_do_not_add_up(tmp_path: Path) -> None:
    devices = (
        'C1 = Contactor("C1").spare("A1", "A2")\nM1 = Motor("M1", hp=10).pin(Earth, PE)\n'
        'M2 = OnePhase("M2", hp=1/2)\nM3 = FlaMotor("M3", fla=1)'
    )
    rows = (
        "with power(L1, L2, L3):\n    with wire(C1) as (A1, A2, A3): ...\n"
        "with power(A1, A2, A3): load(M1)\n"
        "with power(A1, A2): load(M2)\nwith power(A1, ret=A2): load(M3)"
    )
    assert notes(build(tmp_path, drawing(devices, rows))) == [
        (
            "C1 states no horsepower rating. It switches M1 and M2. M1 is three-phase "
            "and M2 is single-phase, so their horsepower does not add up. It switches M3 too.",
            "pick C1 by hand, and write its rating with hp=",
        )
    ]


# ── A drawing that follows its hints ────────────────────────────────────


def follow(text: str, tag: str, words: str) -> str:
    """Return *text* with the keyword *words* in the declaration of *tag*."""
    assert text.count(f'"{tag}"') == 1
    return text.replace(f'"{tag}"', f'"{tag}", {words}')


T1 = (
    'T1 = Transformer("T1", primary="480vac", secondary="24vac")\n'
    'X1, X2 = T1.x1("24vac"), T1.x2("24vac-N")\nA = GasValve("A", va=48)'
)
ON_T1 = "with power(L1, L2): load(T1)\nwith power(X1, ret=X2): load(A)"
A_ON_PWS1 = supply('A = GasValve("A", ma=500)', "load(A)")


@pytest.mark.parametrize(
    ("text", "tag", "keyword"),
    [
        (A_ON_PWS1, "PWS1", "amps"),
        (A_ON_PWS1.replace("= PowerSupply(", "= WattSupply("), "PWS1", "watts"),
        (drawing(T1, ON_T1), "T1", "va"),
        (drawing(T1.replace("= Transformer(", "= AmpTransformer("), ON_T1), "T1", "amps"),
        (
            supply(
                'F1 = MilliFuse("F1")\nA = GasValve("A", ma=500)',
                "with wire(F1): load(A)",
                ", amps=5",
            ),
            "F1",
            "ma",
        ),
        (starter(", hp=2, fla=3", overload=", amps=3"), "C1", "hp"),
        (starter(", hp=2, fla=3", contactor=", hp=2"), "OL1", "amps"),
    ],
)
def test_each_rating_keyword_of_a_hint_takes_the_rating(
    tmp_path: Path, text: str, tag: str, keyword: str
) -> None:
    ((_, hint),) = notes(build(tmp_path, text))
    assert f"with {keyword}=" in hint
    number = re.search(r"(?:rated|holds) (\S+) ", hint)
    assert number is not None
    built = build(tmp_path, follow(text, tag, f"{keyword}={number[1]}"))
    assert mistakes(built) == []
    assert notes(built) == []


@pytest.mark.parametrize(
    ("devices", "rows", "keywords"),
    [
        ('A = GasValve("A")', "with power(P, ret=M): load(A)", ["watts", "ma"]),
        ('A = GasValve("A")', "with power(H, ret=N):\n    with wire(F1): load(A)", ["va", "ma"]),
        (
            'A = GasValve("A", watts=10)',
            "with power(H, ret=N):\n    with wire(F1): load(A)",
            ["va", "ma"],
        ),
    ],
)
def test_each_draw_keyword_of_a_hint_takes_the_draw(
    tmp_path: Path, devices: str, rows: str, keywords: list[str]
) -> None:
    fuse = 'F1 = Fuse("F1")\n' if "F1" in rows else SUPPLY.replace("RATING", "")
    text = drawing(fuse + devices, rows)
    ((_, hint),) = notes(build(tmp_path, text))
    named = " or ".join(f"{k}=" for k in keywords)
    place = ", in place of watts=" if "watts=10" in devices else ""
    assert hint == f"write what A draws with {named}{place}"
    for keyword in keywords:
        again = build(tmp_path, follow(text.replace(", watts=10", ""), "A", f"{keyword}=10"))
        assert mistakes(again) == []
        ((problem, then),) = notes(again)
        assert "draw" not in problem
        assert then.startswith("pick one rated ")


@pytest.mark.parametrize(
    ("kind", "stated", "keyword"),
    [("Motor", "", "hp"), ("Motor", ", hp=2", "fla"), ("AmpMotor", ", hp=2", "amps")],
)
def test_each_nameplate_keyword_of_a_hint_takes_its_value(
    tmp_path: Path, kind: str, stated: str, keyword: str
) -> None:
    text = starter(stated).replace("= Motor(", f"= {kind}(")
    before = [hint for _, hint in notes(build(tmp_path, text))]
    asked = [hint for hint in before if hint.endswith(f"nameplate with {keyword}=")]
    assert len(asked) == 1
    built = build(tmp_path, follow(text, "M1", f"{keyword}=2"))
    assert mistakes(built) == []
    assert asked[0] not in [hint for _, hint in notes(built)]


# ── The rating in the hint ──────────────────────────────────────────────


@pytest.mark.parametrize("ma", [1400, 333.3333, 0.12345, 7, 1 / 3, 98765.4])
@pytest.mark.parametrize("pick", ["least", "standard"])
def test_the_rating_in_the_hint_passes_the_checks(tmp_path: Path, ma: float, pick: str) -> None:
    devices = f'F1 = Fuse("F1")\nA = GasValve("A", ma={ma})\nB = GasValve("B", ma={ma})'
    rows = "with wire(F1):\n    load(A)\n    load(B)"
    (_, of_supply), (_, of_fuse) = notes(build(tmp_path, supply(devices, rows)))
    numbers = {}
    for tag, hint in (("PWS1", of_supply), ("F1", of_fuse)):
        found = re.search(r"rated (\S+) A or more", hint)
        assert found is not None
        numbers[tag] = found[1]
    if pick == "standard":
        found = re.search(r"standard rating is (\S+) A", of_fuse)
        assert found is not None
        numbers["F1"] = found[1]
    devices = devices.replace('Fuse("F1"', f'Fuse("F1", amps={numbers["F1"]}')
    built = build(tmp_path, supply(devices, rows, f", amps={numbers['PWS1']}"))
    assert mistakes(built) == []
    assert notes(built) == []


@pytest.mark.parametrize("hp", ["2", "1/3", "7.5"])
@pytest.mark.parametrize("fla", ["3.1", "10/3", "0.123456"])
def test_the_ratings_of_a_starter_in_the_hints_pass_the_checks(
    tmp_path: Path, hp: str, fla: str
) -> None:
    motor = f", hp={hp}, fla={fla}"
    (_, overload), (_, contactor) = notes(build(tmp_path, starter(motor)))
    amps, rated = re.search(r"holds (\S+) A", overload), re.search(r"rated (\S+) hp", contactor)
    assert amps is not None and rated is not None
    built = build(
        tmp_path, starter(motor, contactor=f", hp={rated[1]}", overload=f", amps={amps[1]}")
    )
    assert [f.code for f in built.findings] == []


# ── When the notes come ─────────────────────────────────────────────────

TWO_FUSES = supply(
    'F2 = Fuse("F2")\nF1 = Fuse("F1")\nA = GasValve("A", ma=400)\nB = GasValve("B", ma=400)',
    "with wire(F1): load(A)\nwith wire(F2): load(B)",
)


def test_each_of_two_parts_with_one_need_gets_a_note(tmp_path: Path) -> None:
    said = [problem for problem, _ in notes(build(tmp_path, TWO_FUSES))]
    assert said == [
        "PWS1 states no rating. Its loads add up to 0.8 A.",
        "F2 states no rating. It carries 0.4 A to B.",
        "F1 states no rating. It carries 0.4 A to A.",
    ]


@pytest.mark.parametrize("text", [TWO_FUSES, starter(", hp=2", ", hp=3")])
def test_the_order_of_the_file_does_not_change_the_notes(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    first = sorted(notes(ferrule.build(ferrule.record(path))))
    assert first
    assert sorted(notes(ferrule.build(reverse(ferrule.record(path))))) == first
    assert sorted(notes(ferrule.build(shuffle(ferrule.record(path), 3)))) == first


def test_a_build_with_an_error_has_no_notes(tmp_path: Path) -> None:
    built = build(tmp_path, TWO_FUSES.replace('"F1")', '"F1", amps=-1)'))
    assert [f.code for f in built.findings if f.level == "error"] == ["rating-value"]
    assert notes(built) == []


def test_the_notes_do_not_change_the_exit_code(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(TWO_FUSES, encoding="utf-8")
    assert main(["check", "--strict", str(path)]) == 0
