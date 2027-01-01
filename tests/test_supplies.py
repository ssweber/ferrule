"""A load with one supply on both sides is an error, or a warning when it reaches a terminal.

`REPORTED` lists the drawings that have the error, and `WARNED` lists those
that have the warning. `SILENT` lists the drawings that have neither. Each one
is also built with its rows in other orders.

A load on three lines that has one of them on two pins is an error too. `BETWEEN`
lists what the tests put between the lines and the load, and `RIGHT` lists the
drawings that have no such finding.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import TWO_SUPPLIES, build_text, caret_text
from test_feed import three_lines
from test_resolve import reverse, shuffle
from test_ret import LS1, R1, R2, panel
from texts import without_ratings

import ferrule
from ferrule.built import BuiltProject

LS2, LS3 = LS1.replace("LS1", "LS2"), LS1.replace("LS1", "LS3")
R3 = R1.replace("R1", "R3")
FU1 = 'FU1 = Fuse("FU1")'
TB = 'TB = Strip("TB", T=Terminals(4))'
MTR = 'MTR1 = Motor("MTR1").pin(Earth, PE)'
VALVE = 'V1 = Valve("V1")'
CLICK = (
    'PLC1 = C0_10DD2E_D("PLC1")'
    '.pin({("C1", "C2", "C0", "0V"): N1, ("V1", "V2", "24vdc"): P, Earth: PE})'
)
Y_ONLY = CLICK + '.spare("X1..X8", "Y2..Y6", "ETH")'
X_ONLY = CLICK + '.spare("X2..X8", "Y1..Y6", "ETH")'

BOTH = "R1 has P on both sides"


def types(text: str, *lines: str, name: str = "Valve", base: str = "Device") -> str:
    """Return *text* with a device type called *name*, whose body is *lines*."""
    body = "".join(f"    {line}\n" for line in lines)
    head = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import Device\n"
        "from ferrule.parts import Attach, Load, Pin, Through\n"
    )
    return head + text.replace(
        "MAIN = ", f"@dataclass(kw_only=True)\nclass {name}({base}):\n{body}MAIN = ", 1
    )


def plc(text: str) -> str:
    """Return *text* with an earth rail and the AutomationDirect part classes."""
    return three_lines(text).replace(
        "MAIN = ", "from ferrule.hardware.automationdirect import *\nMAIN = ", 1
    )


RULING = panel(f"{LS1}\n{R1}", "with power(P, ret=P):\n    with wire(LS1.no): load(R1)")
PINNED = panel(
    f"{LS1}\n{R1.replace('.spare', '.pin(Return, P).spare')}",
    "with power(P):\n    with wire(LS1.no): load(R1)",
)
SWITCHED = panel(
    f"{LS1}\n{LS2}\n{R1}",
    "with power(P):\n    with wire(LS1.no): load(R1)\n"
    "with power(P):\n    with wire(LS2.no) as RET: ...\nR1.pin(Return, RET)",
)
THREE = three_lines(panel(MTR, "with power(L1, L2, L3): load(MTR1)"))
BONDED = TWO_SUPPLIES.replace(
    ".pin(Earth, PE)\n    DC_24V", '.pin(Earth, PE).pin("-", PE)\n    DC_24V'
)


def on_0v(text: str) -> str:
    """Return *text*, TWO_SUPPLIES or BONDED, with a relay R3 that has 0vdc on both sides."""
    relays = 'R1, R2 = (ControlRelay(tag).spare("contact") for tag in ("R1", "R2"))'
    assert relays in text
    return text.replace(relays, f"{relays}\n    {R3}") + (
        "    with power(DC_0V, ret=DC_0V): load(R3)\n"
    )


# The suppressor is fitted across the coil, and its type has no part.
SUPPRESSED = types(
    types(
        panel(
            f'{LS1}\n{VALVE}\nR1 = Relay("R1").mount(V1).spare("contact")',
            "with power(P, ret=P):\n    with wire(LS1.no): load(R1)",
        ),
        'face = Attach("A1", "A2", kind="coil")',
        name="Relay",
        base="ControlRelay",
    ),
    'one = Pin("1")',
    'two = Pin("2")',
    'across = Attach("1", "2", kind="coil", plug=True)',
)

# Each drawing, with the label of its finding and the text at its caret.
REPORTED = {
    "ruling": (RULING, BOTH, "P"),
    "no contact": (panel(R1, "with power(P, ret=P): load(R1)"), BOTH, "P"),
    "fuse": (
        panel(f"{FU1}\n{R1}", "with power(P, ret=P):\n    with wire(FU1): load(R1)"),
        BOTH,
        "P",
    ),
    "relay contact": (
        panel(
            f'R2 = ControlRelay("R2")\n{R1}',
            "with power(P, ret=N1): load(R2)\n"
            "with power(P, ret=P):\n    with wire(R2.contact): load(R1)",
        ),
        BOTH,
        "P",
    ),
    # Whatever is off the drawing, TB[1] is on P.
    "terminal on the supply": (
        panel(
            f"{TB}\n{LS1}\n{R1}",
            "with power(P): feed(TB[1])\nwith power(TB[1], ret=P):\n    with wire(LS1.no): load(R1)",
        ),
        BOTH,
        "P",
    ),
    "named point": (
        panel(
            f"{LS1}\n{LS2}\n{R1}",
            "with power(P):\n    with wire(LS1.no) as X: ...\n"
            "with power(X, ret=P):\n    with wire(LS2.no): load(R1)",
        ),
        BOTH,
        "P",
    ),
    "pin": (PINNED, BOTH, "P"),
    "0 V": (RULING.replace("power(P, ret=P)", "power(N1, ret=N1)"), BOTH.replace("P", "N1"), "N1"),
    "switched return": (SWITCHED, BOTH, "RET"),
    "switched return under ret=": (
        SWITCHED.replace("with power(P):", "with power(P, ret=N1):", 1),
        BOTH,
        "RET",
    ),
    "PLC output": (
        plc(panel(f"{Y_ONLY}\n{R1}", "with power(P, ret=P):\n    with wire(PLC1.y[1]): load(R1)")),
        BOTH,
        "P",
    ),
    "supply input": (
        panel(
            'T1 = Transformer("T1", primary="480vac", secondary="24vac").spare("X1", "X2")',
            "with power(P, P): load(T1)",
        ),
        "T1 has P on both sides",
        "T1",
    ),
    "motor on one line": (
        three_lines(
            panel(
                f'CB1 = Breaker("CB1", poles=3)\n{MTR}',
                "with power(L1, L1, L1):\n    with wire(CB1): load(MTR1)",
            )
        ),
        "MTR1 has L1 on every pin",
        "MTR1",
    ),
    "shared minus": (
        on_0v(TWO_SUPPLIES),
        "R3 has 0vdc on both sides",
        "DC_0V",
    ),
    "bonded minus": (
        on_0v(BONDED),
        "R3 has 0vdc on both sides",
        "DC_0V",
    ),
    "earth pin in the load": (
        types(
            three_lines(panel(f"{VALVE}.pin(Earth, PE)", "with power(P, ret=P): load(V1)")),
            'coil = Load(Pin("1"), Return("2"))',
            'case = Earth("E")',
        ),
        "V1 has P on both sides",
        "P",
    ),
    "supply pin": (
        types(
            panel(VALVE, "with power(P, ret=P): load(V1)"),
            'power = Load(Supply("V+"), Return("0V"))',
        ),
        "V1 has P on both sides",
        "P",
    ),
    "one of two coils": (
        types(
            panel(
                VALVE,
                "with power(P, ret=N1): load(V1.open)\nwith power(P, ret=P): load(V1.close)",
            ),
            'open = Load("1", Return("2"))',
            'close = Load("3", Return("4"))',
        ),
        "V1.close has P on both sides",
        "P",
    ),
    "suppressor": (SUPPRESSED, BOTH, "P"),
}

# Each drawing, with the label of its finding and the text at its caret.
WARNED = {
    "terminal": (
        panel(
            f"{TB}\n{LS1}\n{R1}", "with power(P, ret=P):\n    with wire(LS1.no, TB[2]): load(R1)"
        ),
        BOTH,
        "P",
    ),
    # R1 stands for a lamp that lights when FU1 blows. TB[1] feeds a load off the drawing.
    "blown-fuse lamp": (
        panel(
            f"{FU1}\n{TB}\n{R1}",
            "with power(P):\n    with wire(FU1): feed(TB[1])\nwith power(TB[1], ret=P): load(R1)",
        ),
        BOTH,
        "P",
    ),
    "bank": (
        panel(
            f'{FU1}\nTB = Strip("TB", F=Bank(3))\n{R1}',
            "with power(P):\n    with wire(FU1): feed(TB.F)\nwith power(TB.F, ret=P): load(R1)",
        ),
        BOTH,
        "P",
    ),
    "terminal in the return": (
        panel(
            f"{LS1}\n{LS2}\n{TB}\n{R1}",
            "with power(P):\n    with wire(LS1.no): load(R1)\n"
            "with power(P):\n    with wire(LS2.no, TB[1]) as RET: ...\nR1.pin(Return, RET)",
        ),
        BOTH,
        "RET",
    ),
}

PRS1 = 'PRS1 = Sensor("PRS1", switching="NPN").pin(Supply, P)'
# The sensor is NPN: its output connects SIG to BU, which the row brings from N1.
SENSED = "with power(N1):\n    with wire(PRS1) as SIG: ...\n"
NPN = panel(f"{PRS1}\n{R1}", SENSED + "with power(P, ret=SIG): load(R1)")
# A shop's sensor type whose output is a Through part from its Supply pin. The type does not
# say which lead the output switches, so the check joins the output to the sensor's return.
SHOP = panel(
    f'PRS1 = Valve("PRS1").pin(Return, N1)\n{R1}',
    "with power(P):\n    with wire(PRS1) as SIG: ...\nwith power(P, ret=SIG): load(R1)",
)
PNP = 'PRS1 = Sensor("PRS1").pin(Return, N1)'
# The sensor's output closes from BN, which is on P, so R1 has P on both sides when it closes.
REPORTED["PNP sensor in the row of the load"] = (
    panel(f"{PNP}\n{R1}", "with power(P):\n    with wire(PRS1): load(R1)\nR1.pin(Return, P)"),
    BOTH,
    "P",
)

# Each drawing, with the codes of its findings.
SILENT: dict[str, tuple[str, list[str]]] = {
    "two sides": (RULING.replace("ret=P", "ret=N1"), []),
    # R1 is in series with R2, and LS1 shunts R1.
    "shunted": (
        panel(
            f"{LS1}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no) as X: ...\n    load(R1)\n"
            "with power(X, ret=N1): load(R2)\nR1.pin(Return, X)",
        ),
        [],
    ),
    "no return": (RULING.replace("power(P, ret=P)", "power(P)"), ["unconnected-pin"]),
    "motor": (THREE, []),
    "bonded": (BONDED, ["earth-bond", "shared-minus"]),
    "shared minus": (TWO_SUPPLIES, ["shared-minus"]),
    "suppressor": (SUPPRESSED.replace("ret=P", "ret=N1"), []),
    # R1:A1 reaches N1 through the input and the PLC's common.
    "PLC input": (
        plc(
            panel(
                f"{X_ONLY}\n{LS1}\n{R1}",
                "with power(P, ret=P):\n    with wire(LS1.no):\n        load(R1)\n"
                "        sense(PLC1.x[1])",
            )
        ),
        [],
    ),
    "NPN sensor, ret=": (NPN, []),
    "NPN sensor, .pin()": (
        panel(f"{PRS1}\n{R1}", SENSED + "with power(P): load(R1)\nR1.pin(Return, SIG)"),
        [],
    ),
    "NPN sensor, row": (panel(f"{PRS1}\n{R1}", SENSED + "with power(SIG, ret=P): load(R1)"), []),
    "NPN sensor, relay module": (
        panel(
            f'{PRS1}\nR5 = RS4N_DE("R5")'
            '.spare("coil[2]", "coil[3]", "coil[4]", "ch[1]", "ch[2]", "ch[3]", "ch[4]")',
            SENSED + "with power(P, ret=SIG): load(R5.coil[1])",
        ).replace("MAIN = ", "from ferrule.hardware.automationdirect import RS4N_DE\nMAIN = ", 1),
        [],
    ),
    "NPN sensor, shop type": (
        types(
            SHOP,
            'path = Through(Supply("+"), "OUT")',
            'ret = Return("-")',
        ),
        [],
    ),
    # The second part names the Supply pin without saying again that it is one.
    "NPN sensor, shop type with two outputs": (
        types(
            SHOP.replace('Valve("PRS1")', 'Valve("PRS1").spare("OUT")').replace(
                "wire(PRS1)", "wire(PRS1.second)"
            ),
            'path = Through(Supply("+"), "OUT")',
            'second = Through("+", "OUT2")',
            'ret = Return("-")',
        ),
        [],
    ),
    "lamp with one pin": (
        types(
            panel(
                f"{LS1}\n{R1}\n{VALVE}",
                "with power(P, ret=P):\n    with wire(LS1.no):\n        load(R1)\n        load(V1)",
            ),
            'lamp = Load("X1")',
        ),
        [],
    ),
    "load with one pin and earth": (
        types(
            three_lines(panel(f"{VALVE}.pin(Earth, PE)", "with power(P, ret=P): load(V1.lamp)")),
            'lamp = Load("X1")',
            'case = Earth("E")',
        ),
        [],
    ),
    "another finding: .pin() and ret= disagree": (
        PINNED.replace("power(P):", "power(P, ret=N1):"),
        ["pin-two-points"],
    ),
    "another finding: two .pin()s": (
        PINNED.replace(".pin(Return, P)", '.pin("A2", P).pin("A2", N1)'),
        ["pin-two-points"],
    ),
    "another finding: earth rail": (
        three_lines(RULING.replace("power(P, ret=P)", "power(PE, ret=PE)")),
        ["earth-rail-circuit", "earth-rail-circuit"],
    ),
    "another finding: short": (
        panel(
            f"{LS1}\n{R1}\n{R2}",
            "with power(P, ret=P):\n    with wire(LS1.no): load(R1)\n"
            "with power(P): load(R2)\nwith power(P2, ret=N2): load(R2)",
        ),
        ["two-sources"],
    ),
    # The build leaves out both rows that land on LS3, so X may reach N1.
    "another finding: left-out rows": (
        panel(
            f"{LS1}\n{LS2}\n{LS3}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no) as X: ...\n"
            "with power(X, ret=P): load(R1)\n"
            "with power(X): feed(LS3.no)\n"
            "with power(N1):\n    with wire(LS2.no): feed(LS3.no)\n"
            "with power(LS3.no, ret=N2): load(R2)",
        ),
        ["contact-twice"],
    ),
    # Two rows that land on TB[1] are left out. Without them, R1 reaches P only. The warning about
    # R1 comes from the rows as written.
    "another finding: left-out rows on a terminal": (
        panel(
            f"{TB}\n{LS1}\n{LS3}\n{R1}",
            "with power(P):\n    with wire(LS1.no): load(R1)\n"
            "with power(TB[1]):\n    with wire(LS3.no): load(R1)\n"
            "with power(P): feed(TB[1])\n"
            "with power(N2): feed(TB[1])\n"
            "R1.pin(Return, P)",
        ),
        ["rows-joined", "supplies-meet"],
    ),
    # The drawing does not say where R2 returns. It may be N1.
    "another finding: open load on the point": (
        panel(
            f"{LS1}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no) as X: ...\n"
            "with power(X, ret=P): load(R1)\nwith power(X): load(R2)",
        ),
        ["unconnected-pin"],
    ),
}


@pytest.mark.parametrize(("text", "label", "caret"), list(REPORTED.values()), ids=list(REPORTED))
def test_one_supply_on_both_sides_is_an_error(
    tmp_path: Path, text: str, label: str, caret: str
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    errors = [f for f in built.findings if f.level != "info"]
    assert [(f.code, f.level, f.message) for f in errors] == [("same-supply", "error", label)]
    assert caret_text(errors[0]) == caret


@pytest.mark.parametrize(("text", "label", "caret"), list(WARNED.values()), ids=list(WARNED))
def test_a_load_that_reaches_a_terminal_has_a_warning(
    tmp_path: Path, text: str, label: str, caret: str
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    found = [f for f in built.findings if f.level != "info"]
    assert [(f.code, f.level, f.message) for f in found] == [("same-supply", "warning", label)]
    assert caret_text(found[0]) == caret
    why = "; this is a warning because a terminal or core may lead off the drawing"
    assert found[0].hint.endswith(why)


@pytest.mark.parametrize(("text", "codes"), list(SILENT.values()), ids=list(SILENT))
def test_a_load_that_may_reach_another_supply_has_no_error(
    tmp_path: Path, text: str, codes: list[str]
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert sorted(f.code for f in without_ratings(built.findings)) == codes


@pytest.mark.parametrize(
    "text",
    [case[0] for case in [*REPORTED.values(), *WARNED.values(), *SILENT.values()]],
    ids=[
        *(f"{name}, reported" for name in REPORTED),
        *(f"{name}, warned" for name in WARNED),
        *(f"{name}, silent" for name in SILENT),
    ],
)
def test_the_order_of_rows_changes_no_finding(tmp_path: Path, text: str) -> None:
    path, built = build_text(tmp_path, text, "panel.py")
    others = [reverse(ferrule.record(path))]
    others += [shuffle(ferrule.record(path), seed) for seed in range(5)]
    want = sorted((f.level, f.message) for f in built.findings if f.code == "same-supply")
    for project in others:
        got = ferrule.build(project).findings
        assert sorted((f.level, f.message) for f in got if f.code == "same-supply") == want


def test_each_load_has_its_own_finding(tmp_path: Path) -> None:
    text = panel(
        f"{LS1}\n{R1}\n{R2}\n{R3}",
        "with power(P, ret=P):\n    with wire(LS1.no):\n        load(R1)\n        load(R2)\n"
        "with power(P, ret=N1): load(R3)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.message for f in built.findings] == [BOTH, BOTH.replace("R1", "R2")]


@pytest.mark.parametrize(
    ("name", "hint"),
    [
        ("ruling", "change power() or ret= so that R1 is between the two sides of its supply"),
        ("pin", "change power() or the .pin() so that R1 is between the two sides of its supply"),
        ("supply input", "change power() so that T1 is between the two sides of its supply"),
        ("motor on one line", "change power() so that the pins of MTR1 are on different lines"),
    ],
)
def test_the_hint_says_what_to_change(tmp_path: Path, name: str, hint: str) -> None:
    _, built = build_text(tmp_path, REPORTED[name][0], "panel.py")
    assert [f.hint for f in built.findings] == [hint]


def test_a_pnp_sensor_in_the_row_of_its_load_under_ret_is_caught(tmp_path: Path) -> None:
    # ret=P lands R1's A2 and the sensor's BU on P. The .pin() puts BU on N1.
    text = panel(f"{PNP}\n{R1}", "with power(P, ret=P):\n    with wire(PRS1): load(R1)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert sorted(f.code for f in built.findings) == ["pin-two-points", "same-supply"]
    assert [f.message for f in built.findings if f.code == "same-supply"] == [BOTH]


# A CLICK whose inputs X1-X4 share the common C1, and an input row that a sensor switches.
SINKING = CLICK + '.spare("X2..X8", "Y1..Y6", "ETH")'
SOURCING = SINKING.replace('("C1", "C2", "C0", "0V"): N1', '"C1": P, ("C2", "C0", "0V"): N1')
NPN_PX1 = 'PX1 = Sensor("PX1", switching="NPN").pin(Supply, P)'
PNP_PX1 = 'PX1 = Sensor("PX1").pin(Return, N1)'
FROM_P = "with power(P):\n    with wire(PX1): sense(PLC1.x[1])"
FROM_N1 = FROM_P.replace("power(P)", "power(N1)")


def input_text(plc_line: str, sensor: str, rows: str) -> str:
    """Return a drawing with the CLICK of *plc_line*, the sensor of *sensor*, and *rows*."""
    return plc(panel(f"{plc_line}\n{sensor}", rows))


# Each drawing, with the codes of its findings. In each, the input sees a voltage when the
# sensor closes.
PAIRED = {
    "PNP sensor, common on the minus": input_text(SINKING, PNP_PX1, FROM_P),
    "NPN sensor, common on the plus": input_text(SOURCING, NPN_PX1, FROM_N1),
}


@pytest.mark.parametrize("name", PAIRED)
def test_an_input_whose_common_is_on_the_other_side_has_no_finding(
    tmp_path: Path, name: str
) -> None:
    _, built = build_text(tmp_path, PAIRED[name], "panel.py")
    assert [f.code for f in built.findings if f.level != "info"] == []


FUSED = 'FU1 = Fuse("FU1")\n'
# Each drawing, with the supply that the input and its common are both on, and the other side
# of the supply. The walk does not pass through the sensor's own power from BN to BU, so a
# fuse before the sensor hides nothing.
UNPAIRED = {
    "NPN sensor, common on the minus": (input_text(SINKING, NPN_PX1, FROM_N1), "N1", "P"),
    "PNP sensor, common on the plus": (input_text(SOURCING, PNP_PX1, FROM_P), "P", "N1"),
    "NPN sensor through a fuse, common on the minus": (
        input_text(SINKING, FUSED + NPN_PX1, FROM_N1.replace("wire(PX1)", "wire(FU1, PX1)")),
        "N1",
        "P",
    ),
    "PNP sensor through a fuse, common on the plus": (
        input_text(SOURCING, FUSED + PNP_PX1, FROM_P.replace("wire(PX1)", "wire(FU1, PX1)")),
        "P",
        "N1",
    ),
}


@pytest.mark.parametrize("name", UNPAIRED)
def test_an_input_whose_common_is_on_the_same_side_is_an_error(tmp_path: Path, name: str) -> None:
    text, supply, other = UNPAIRED[name]
    _, built = build_text(tmp_path, text, "panel.py")
    found = [f for f in built.findings if f.level != "info"]
    assert [(f.code, f.level, f.message) for f in found] == [
        (
            "same-supply",
            "error",
            f"PLC1.x[1] and its common C1 are both on {supply}, so the input never turns on",
        )
    ]
    assert found[0].hint == (
        f"wire C1 to {other}, or switch PLC1.x[1] from {other} instead of {supply}"
    )
    assert caret_text(found[0]) == "PLC1.x[1]"


def test_the_hint_names_the_other_side_only_when_the_device_shows_it(tmp_path: Path) -> None:
    # The CLICK's own supply pins are spares here, so no pin of it shows the other side.
    plc_line = SINKING.replace('("V1", "V2", "24vdc"): P, ', "").replace(
        '"ETH")', '"ETH", "V1", "V2", "24vdc")'
    )
    _, built = build_text(tmp_path, input_text(plc_line, NPN_PX1, FROM_N1), "panel.py")
    assert [f.hint for f in built.findings if f.code == "same-supply"] == [
        "wire C1 to the other side of the supply of N1, or switch PLC1.x[1] from that other side"
    ]


# R1 has P from the fuse on A1 and P on A2. R2 has the sensor's output on A1 and the fuse's
# output on A2, so it has P on both sides when the sensor closes. The walk passed through the
# sensor's own power to N1 before, which hid both.
def test_a_load_beside_a_sensor_is_caught(tmp_path: Path) -> None:
    text = panel(
        f'{FU1}\nPRS1 = Sensor("PRS1").pin(Return, N1)\n{R1}\n{R2}',
        "with power(P):\n    with wire(FU1) as X: ...\n"
        "with power(X, ret=P): load(R1)\n"
        "with power(X):\n    with wire(PRS1) as Y: ...\n"
        "with power(Y, ret=X): load(R2)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    # Three rows start at the fuse, and none of them is in a chain().
    found = sorted((f.code, f.message) for f in built.findings if f.code != "screw-full")
    assert found == [("same-supply", BOTH), ("same-supply", BOTH.replace("R1", "R2"))]


def test_an_input_that_reaches_a_terminal_first_has_a_warning(tmp_path: Path) -> None:
    text = input_text(f"{SINKING}\n{TB}", NPN_PX1, FROM_N1.replace("wire(PX1)", "wire(PX1, TB[1])"))
    _, built = build_text(tmp_path, text, "panel.py")
    found = [f for f in built.findings if f.code == "same-supply"]
    assert [(f.level, f.message) for f in found] == [
        ("warning", "PLC1.x[1] and its common C1 are both on N1, so the input never turns on")
    ]


@pytest.mark.parametrize("name", UNPAIRED)
def test_the_order_of_rows_changes_no_input_finding(tmp_path: Path, name: str) -> None:
    path, built = build_text(tmp_path, UNPAIRED[name][0], "panel.py")
    want = sorted(f.message for f in built.findings if f.code == "same-supply")
    for seed in range(3):
        got = ferrule.build(shuffle(ferrule.record(path), seed)).findings
        assert sorted(f.message for f in got if f.code == "same-supply") == want


# ── one line on two pins of a load on three lines ───────────────────────

THREE_LINES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load, Through, Transform

class Heater(Device):
    element = Load("1", "2", symbol="box", default=True)

class SixLead(Device):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor")

class NineLead(Device):
    windings = Load(*(f"T{n}" for n in range(1, 10)), symbol="motor")

class TwoWindings(Device):
    one = Load("1U", "1V", "1W", symbol="motor")
    two = Load("2U", "2V", "2W", symbol="motor")

class BrakeMotor(Motor):
    brake = Load("B1", "B2", symbol="box")

class OnePhase(Drive):
    west = "R/L1 S/L2 PE"
    input = Transform("R/L1", "S/L2", default=True)

class Reactor(Device):
    coils = Through(("1", "2"), ("3", "4"), ("5", "6"), symbol="box", default=True)

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
PE = Rail.earth("PE")
"""
M1 = 'M1 = Motor("M1").pin(Earth, PE)'
# What stands between the lines and the load: the devices, and what a row passes.
BETWEEN = {
    "a wire": ("", ""),
    "a breaker": ('CB1 = Breaker("CB1", poles=3)', "CB1"),
    "a contactor and an overload": (
        'K1 = Contactor("K1").spare("coil")\nOL1 = Overload("OL1").spare("trip")',
        "K1, OL1",
    ),
    "a fuse": ('FU1 = Fuse("FU1", poles=3)', "FU1"),
    "terminals": ('TB = Strip("TB", T=Terminals(3))', 'TB["1..3"]'),
    "a soft starter": (
        'SS = SoftStarter("SS").spare("control", "start", "run")',
        "SS.poles",
    ),
    "a reactor": ('LR1 = Reactor("LR1")', "LR1"),
}


def contactors(*tags: str) -> str:
    return "\n".join(f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags) + "\n"


def on_lines(between: str, devices: str, rows: str) -> str:
    """Return a drawing with *rows*, where a, b and c are L1, L2 and L3 past *between*."""
    parts, passed = BETWEEN[between]
    if passed:
        rows = f"with power(L1, L2, L3), wire({passed}) as (a, b, c): ...\n{rows}"
    else:
        rows = re.sub(r"\b[abc]\b", lambda x: f"L{'abc'.index(x[0]) + 1}", rows)
    lines = ['with Location("Main"):', *(f"    {x}" for x in f"{parts}\n{devices}".splitlines())]
    lines += ['with Sheet("S"):', *(f"    {x}" for x in rows.splitlines())]
    return THREE_LINES + "\n".join(lines) + "\n"


def wrong(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return the code, the level and the message of each error and warning."""
    return [(f.code, f.level, f.message) for f in built.findings if f.level != "info"]


@pytest.mark.parametrize("between", BETWEEN)
@pytest.mark.parametrize(
    ("lines", "pins"),
    [
        ("L1, L2, L1", "L1 on both T1 and T3"),
        ("L2, L2, L3", "L2 on both T1 and T2"),
        ("L1, L1, L1", "L1 on every pin"),
    ],
)
def test_a_line_on_two_pins_of_a_motor_is_one_error(
    tmp_path: Path, between: str, lines: str, pins: str
) -> None:
    parts, passed = BETWEEN[between]
    wire = f", wire({passed})" if passed else ""
    text = on_lines("a wire", f"{parts}\n{M1}", f"with power({lines}){wire}: load(M1)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert wrong(built) == [("same-supply", "error", f"M1 has {pins}")]
    (found,) = [f for f in built.findings if f.code == "same-supply"]
    assert found.hint.startswith("change power() so that the pins of M1 are on different lines")
    assert caret_text(found) == "M1"


REVERSING = (
    contactors("KF", "KR") + M1,
    "with power(a, b, c), wire(KF): load(M1)\nwith power(c, b, a), wire(KR): load(M1)",
)
# Each drawing has a load that three lines, or fewer on purpose, feed in the right way.
RIGHT = {
    "a motor": (M1, "with power(a, b, c): load(M1)"),
    "a heater on each two lines": (
        "\n".join(f'H{n} = Heater("H{n}")' for n in (1, 2, 3)),
        "with power(a, b): load(H1)\nwith power(b, c): load(H2)\nwith power(c, a): load(H3)",
    ),
    "six leads in star": (
        'M1 = SixLead("M1")',
        'M1.pin({"U1": a, "V1": b, "W1": c, "U2": M1["V2"], "V2": M1["W2"]})',
    ),
    "six leads in delta": (
        'M1 = SixLead("M1")',
        'M1.pin({"U1": a, "V1": b, "W1": c, "U2": b, "V2": c, "W2": a})',
    ),
    "six leads in star-delta": (
        contactors("KM", "KD", "KS") + 'M1 = SixLead("M1")',
        "with power(a, b, c), wire(KM) as (u1, v1, w1): ...\n"
        "with power(b, c, a), wire(KD) as (u2, v2, w2): ...\n"
        "with power(u2, v2, w2): feed(KS.poles)\n"
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])\n'
        'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})',
    ),
    "nine leads in parallel stars": (
        'M1 = NineLead("M1")',
        'M1.pin({("T1", "T7"): a, ("T2", "T8"): b, ("T3", "T9"): c})\n'
        'M1.pin("T4", M1["T5"]).pin("T5", M1["T6"])',
    ),
    "a part-winding motor": (
        contactors("KA", "KB") + 'M1 = TwoWindings("M1")',
        "with power(a, b, c), wire(KA): load(M1.one)\nwith power(a, b, c), wire(KB): load(M1.two)",
    ),
    "a reversing pair": REVERSING,
    "a two-speed motor with one winding": (
        contactors("KL", "KH", "KS") + 'M1 = TwoWindings("M1")',
        "with power(a, b, c), wire(KL) as (u1, v1, w1): load(M1.one)\n"
        "with power(a, b, c), wire(KH): load(M1.two)\n"
        "with power(u1, v1, w1): feed(KS.poles)\n"
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
    ),
    "a brake in the box of a motor": (
        'M1 = BrakeMotor("M1").pin(Earth, PE)',
        "with power(a, b, c): load(M1)\nwith power(a, b): load(M1.brake)",
    ),
    "either of two supplies": (
        contactors("KL", "KG") + M1,
        "with power(a, b, c), wire(KL): load(M1)\nwith power(G1, G2, G3), wire(KG): load(M1)",
    ),
    "a drive whose type takes two lines": (
        'D1 = OnePhase("D1").pin(Earth, PE).spare("output")\nH1 = Heater("H1")',
        "with power(a, b): load(D1)\nwith power(b, c): load(H1)",
    ),
    "a drive with its third line unused": (
        'D1 = Drive("D1").pin(Earth, PE).spare("output", "T/L3")\nH1 = Heater("H1")',
        'D1.pin({"R/L1": a, "S/L2": b})\nwith power(b, c): load(H1)',
    ),
}


@pytest.mark.parametrize("between", ["a wire", "a breaker", "a contactor and an overload"])
@pytest.mark.parametrize("name", RIGHT)
def test_a_load_with_the_lines_that_it_needs_has_no_finding(
    tmp_path: Path, name: str, between: str
) -> None:
    _, built = build_text(tmp_path, on_lines(between, *RIGHT[name]), "panel.py")
    # Two contactors on one motor have a warning.
    # The star point of a motor whose type pairs no leads has an error.
    others = {"contactors-both-on", "not-fed"}
    assert {code for code, *_ in wrong(built)} <= others


def test_a_line_on_two_pins_behind_each_contactor_is_an_error(tmp_path: Path) -> None:
    devices, rows = REVERSING
    text = on_lines("a wire", devices, rows).replace("L3)", "L1)").replace("(L3,", "(L1,")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [x for x in wrong(built) if x[0] == "same-supply"] == [
        ("same-supply", "error", "M1 has L1 on both T1 and T3")
    ]


def test_an_output_of_a_drive_on_two_pins_of_a_motor_is_an_error(tmp_path: Path) -> None:
    devices = f'D1 = Drive("D1").pin(Earth, PE).spare("W/T3")\n{M1}'
    rows = 'with power(a, b, c): load(D1)\nwith power(*(D1[x] for x in ("U/T1", "V/T2", "U/T1"))): load(M1)'
    _, built = build_text(tmp_path, on_lines("a wire", devices, rows), "panel.py")
    assert wrong(built) == [("same-supply", "error", "M1 has D1:U/T1 on both T1 and T3")]


def test_two_pins_on_a_minus_are_no_line_twice(tmp_path: Path) -> None:
    text = types(
        panel('V1 = Valve("V1")', "with power(P, N1, N1): load(V1)"),
        'coil = Load("T1", "T2", "T3", symbol="valve")',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert wrong(built) == []


# Loads with three pins that need fewer than three lines: the names of the pins, and the row.
COMMON = {
    "an actuator with open, close and a common": ('"OPN", "CLS", "COM"', "L1, L1, L2"),
    "two coils and a common": ('"A", "B", "COM"', "L1, L1, L2"),
    "a push-to-test lamp": ('"X1", "X2", "T"', "L1, L2, L1"),
    "a heater with two stages": ('"H1", "H2", "C"', "L1, L1, L2"),
    "a motor with a run and a start lead": ('"L", "S", "N"', "L1, L1, L2"),
    "a delta heater on two lines": ('"1", "2", "3"', "L1, L2, L2"),
}


@pytest.mark.parametrize("name", COMMON)
def test_three_pins_without_the_marks_of_three_lines_have_no_finding(
    tmp_path: Path, name: str
) -> None:
    pins, lines = COMMON[name]
    text = on_lines("a wire", 'X1 = Common("X1")', f"with power({lines}): load(X1)")
    kind = f'class Common(Device):\n    load = Load({pins}, symbol="box", default=True)\n\nL1, L2'
    _, built = build_text(tmp_path, text.replace("L1, L2", kind, 1), "panel.py")
    assert wrong(built) == []


@pytest.mark.parametrize("names", ["T1 T2 T3", "L1 L2 L3", "U V W", "U1 V1 W1", "1U 1V 1W"])
def test_the_marks_of_three_lines_need_all_three(tmp_path: Path, names: str) -> None:
    pins = ", ".join(f'"{x}"' for x in names.split())
    text = on_lines("a wire", 'X1 = Marked("X1")', "with power(L1, L2, L2): load(X1)")
    kind = f'class Marked(Device):\n    load = Load({pins}, symbol="box", default=True)\n\nL1, L2'
    _, built = build_text(tmp_path, text.replace("L1, L2", kind, 1), "panel.py")
    _, two, three = names.split()
    assert wrong(built) == [("same-supply", "error", f"X1 has L2 on both {two} and {three}")]


@pytest.mark.parametrize("between", BETWEEN)
def test_the_order_of_rows_changes_no_finding_of_a_line_twice(tmp_path: Path, between: str) -> None:
    rows = "with power(a, b, a): load(M1)"
    path, built = build_text(tmp_path, on_lines(between, M1, rows), "panel.py")
    want = [("same-supply", "error", "M1 has L1 on both T1 and T3")]
    assert [x for x in wrong(built) if x[0] == "same-supply"] == want
    for project in [reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)]:
        assert [x for x in wrong(ferrule.build(project)) if x[0] == "same-supply"] == want


def test_a_load_beside_a_motor_on_one_line_hides_nothing(tmp_path: Path) -> None:
    devices = f'CB1 = Breaker("CB1", poles=3)\nH1 = Heater("H1")\n{M1}'
    rows = "with power(a, a, a), wire(CB1) as (x, y, z): load(M1)\nwith power(x, b): load(H1)"
    _, built = build_text(tmp_path, on_lines("a wire", devices, rows), "panel.py")
    assert wrong(built) == [("same-supply", "error", "M1 has L1 on every pin")]


@pytest.mark.parametrize(
    ("wrong_wire", "code"),
    [
        ('KM.pin("5L3", L1)', "pin-two-points"),
        # The build leaves out the row, because the fuse would be a second way past KM.
        ('FU1.pin({"1": L1, "2": M1["T3"]})', "rows-joined"),
    ],
)
def test_another_mistake_on_the_way_to_a_motor_has_the_only_finding(
    tmp_path: Path, wrong_wire: str, code: str
) -> None:
    fuse = 'FU1 = Fuse("FU1")\n' if "FU1" in wrong_wire else ""
    rows = f"with power(a, b, c), wire(KM): load(M1)\n{wrong_wire}"
    text = on_lines("a breaker", f"{fuse}{contactors('KM')}{M1}", rows)
    _, built = build_text(tmp_path, text, "panel.py")
    assert [x[0] for x in wrong(built)] == [code]
