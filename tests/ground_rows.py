"""Drawings with a ground row, for `test_ground_rows.py`, `test_shapes.py` and `test_grid.py`.

A ground row starts at the earth rail and ends on the earth pin of a
device: `with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)`. The row
that grounds a supply goes the other way, and ends on the earth rail:
`with power(T1["X2"]), wire(X1.PE): feed(PE)`.

`EARTHED` lists devices with an earth pin, and `GROUNDED` lists lines of a
supply that a panel grounds. `THROUGH` lists what the row passes.
`circuit()` makes the drawing of one of each. `pump()` makes the drawing
of a motor, from a header of `PHASES` and one of `PATHS`. `CHAINS` holds drawings with
a second row that goes on from the earth pin of each device. `SPECIAL`
holds drawings with the ground row in another place. No drawing here has an error or a
warning.
"""

from __future__ import annotations

import itertools

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
class PlugValve(GasValve):
    earth = Earth("PE")
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    PE = Rail.earth("PE")
"""

# The declaration of each device, the rows that feed it, its name in a row, and its earth pin.
EARTHED = {
    "motor": (
        'with FIELD: M1 = Motor("MTR1")',
        "with power(L1, L2, L3): load(M1)",
        "M1",
        "MTR1:PE",
    ),
    "drive": (
        'with MAIN: VFD1 = Drive("VFD1")\nwith FIELD: M1 = Motor("MTR1").pin(Earth, PE)',
        "with power(L1, L2, L3): load(VFD1.input)\nwith power(VFD1.output): load(M1)",
        "VFD1",
        "VFD1:PE",
    ),
    "supply": (
        'with MAIN: PWS1 = PowerSupply("PWS1", phases=3, volts_in="480vac", volts_out="24vdc")'
        '.spare("+", "-")',
        "with power(L1, L2, L3): load(PWS1)",
        "PWS1",
        "PWS1:PE",
    ),
    "valve": (
        'with FIELD: SV1 = PlugValve("SV1")',
        "with power(P, ret=N): load(SV1)",
        "SV1",
        "SV1:PE",
    ),
    "panel": (
        'with MAIN: H1 = HMI("H1").spare("ETH")',
        "with power(P, ret=N): load(H1)",
        "H1",
        "H1:FG",
    ),
    "transformer case": (
        'with MAIN: T1 = Transformer("T1", primary="480vac", secondary="120vac"); '
        'LT1 = PilotLight("LT1")',
        "with power(T1.x1, ret=T1.x2): load(LT1)\nwith power(L1, L2): load(T1)",
        "T1",
        "T1:PE",
    ),
}

# The header of the row to each device, and the header of the row that goes on from it.
CHAINED = {
    "nothing": ("", ""),
    "a terminal": (", wire(X1.PE)", ", wire(X1[1])"),
}

# The declaration of what gives each line, the rows that use it, the line, and its pin or rail.
GROUNDED = {
    "transformer": (
        'with MAIN: T1 = Transformer("T1", primary="480vac", secondary="120vac"); '
        'LT1 = PilotLight("LT1")',
        'with power(L1, L2): load(T1)\nwith power(T1["X1"], ret=T1["X2"]): load(LT1)',
        'T1["X2"]',
        "T1:X2",
    ),
    "neutral": (
        'with MAIN: LT1 = PilotLight("LT1")',
        "with power(P, ret=N): load(LT1)",
        "N",
        "N",
    ),
}

# The header of the row, and the places between its two ends where its wires land.
THROUGH = {
    "nothing": ("", []),
    "a terminal": (", wire(X1.PE)", ["X1:PE"]),
    "a core": (", wire(W1.GNYE)", ["W1:GNYE"]),
    "a terminal and a core": (", wire(X1.PE, W1.GNYE)", ["X1:PE", "W1:GNYE"]),
}


def drawing(devices: str, rows: str) -> str:
    """Return the text of a drawing with *devices* and one sheet of *rows*.

    It declares the strip X1 and the cable W1 when a row or a device uses them.
    """
    both = devices + rows
    strip = '    X1 = Strip("X1", G=Terminals([1, 2, 3, "PE"]))\n' if "X1" in both else ""
    if "W1" in both:
        devices += '\nW1 = Cable("W1", cores=["BN", "BK", "GY", "GNYE"], ends=(MAIN, FIELD))'
    body = "".join(f"    {row}\n" for row in rows.splitlines())
    return f'{HEAD}{strip}{devices}\nwith Sheet("S"):\n{body}'


def circuit(name: str, through: str, ground_first: bool = False) -> str:
    """Return the drawing of circuit *name* with a ground row through *through*.

    The ground row is under the rows of the circuit, or over them with *ground_first*.
    """
    header, _ = THROUGH[through]
    if name in EARTHED:
        devices, fed, tag, _ = EARTHED[name]
        ground = f"with power(PE){header}: feed({tag}.earth)"
    else:
        devices, fed, line, _ = GROUNDED[name]
        ground = f"with power({line}){header}: feed(PE)"
    return drawing(devices, "\n".join((ground, fed) if ground_first else (fed, ground)))


def chain(name: str, through: str, apart: bool) -> str:
    """Return the drawing of circuit *name*, whose earth pin a second row goes on from to a motor.

    The second row is on a sheet of its own with *apart*.
    """
    devices, fed, tag, _ = EARTHED[name]
    first, second = CHAINED[through]
    sheet = 'with Sheet("T"):\n    ' if apart else "    "
    return (
        drawing(
            devices + '\nwith FIELD: M9 = Motor("MTR9")',
            f"{fed}\nwith power(L1, L2, L3): load(M9)\nwith power(PE){first}: feed({tag}.earth)",
        )
        + f"{sheet}with power({tag}.earth){second}: feed(M9.earth)\n"
    )


MOTOR = EARTHED["motor"][0]
FED = EARTHED["motor"][1]
TWO_MOTORS = 'with FIELD: M1, M2 = Motor("MTR1"), Motor("MTR2")'
TWO_PINS = 'class Two(Motor):\n    second = Earth("PE2")\nwith FIELD: M1 = Two("MTR1")'

# The header of each row of the phases that `test_ground_rows.py` crosses with `PATHS`. The
# parts have a description and references, which stand over the ground row.
PHASES = [
    ", ".join(filter(None, parts))
    for parts in itertools.product(
        ("", "Q1"),
        ("", "K1", "K1, OL1"),
        ("", "X1[1, 2, 3]"),
        ("", "(W1.BN, W1.BK, W1.GY)"),
        ("", "X2[1, 2, 3]"),
    )
]
PATHS = {name: header for name, (header, _) in THROUGH.items()}


def pump(phases: str, path: str) -> str:
    """Return a pump whose phases go through *phases*, with a ground row through *path* under them."""
    trip = ", wire(OL1.trip.nc)" if "OL1" in phases else ""
    strip = '; X2 = Strip("X2", G=Terminals([1, 2, 3]))' if "X2" in phases else ""
    return (
        drawing(
            'with MAIN:\n    Q1 = Breaker("CB1", "Pump", poles=3); OL1 = Overload("OL1", "Pump")\n'
            '    K1 = Contactor("M1", "Pump").mount(OL1)' + strip + "\n"
            'with FIELD: M1 = Motor("MTR1", "Pump")',
            f"with power(L1, L2, L3){f', wire({phases})' if phases else ''}: load(M1)\n"
            f"with power(PE){path}: feed(M1.earth)",
        )
        + f'with Sheet("Control"):\n    with power(P, ret=N){trip}: load(K1)\n'
    )


SPECIAL = {
    "a ground row through the terminals and the cable of the phases": drawing(
        'with MAIN: Q1 = Breaker("Q1", poles=3)\n' + MOTOR,
        "with power(L1, L2, L3), wire(Q1, X1[1, 2, 3], (W1.BN, W1.BK, W1.GY)): load(M1)\n"
        "with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)",
    ),
    "a ground row and a .pin() at one earth pin": drawing(
        MOTOR + "\nM1.pin(Earth, PE)",
        f"{FED}\nwith power(PE), wire(X1.PE): feed(M1.earth)",
    ),
    "a ground row that goes on from the earth pin of a motor to the next": drawing(
        TWO_MOTORS,
        "with power(L1, L2, L3): load(M1)\nwith power(L1, L2, L3): load(M2)\n"
        "with power(PE): feed(M1.earth)\nwith power(M1.earth): feed(M2.earth)",
    ),
    "a ground row on another sheet than its motor": drawing(MOTOR, FED)
    + 'with Sheet("T"):\n    with power(PE): feed(M1.earth)\n',
    "a ground row to each of two earth rails": drawing(
        'with MAIN: SE = Rail.earth("SE"); LT1 = PilotLight("LT1")\n' + MOTOR,
        f"{FED}\nwith power(PE): feed(M1.earth)\nwith power(P, ret=N): load(LT1)\n"
        "with power(N), wire(X1[1]): feed(SE)",
    ),
    "a ground row under each of two motors": drawing(
        TWO_MOTORS,
        "with power(L1, L2, L3): load(M1)\nwith power(PE), wire(X1.PE): feed(M1.earth)\n"
        "with power(L1, L2, L3): load(M2)\nwith power(PE), wire(X1[1]): feed(M2.earth)",
    ),
    "ground rows on two pages": drawing(
        'with FIELD: M = [Motor(f"MTR{n}") for n in range(1, 13)]',
        "\n".join(
            f"with power(L1, L2, L3): load(M[{n}])\nwith power(PE): feed(M[{n}].earth)"
            for n in range(12)
        ),
    ),
    "a ground row under a motor that starts after the lines of a breaker": drawing(
        'with MAIN: CB1, CB2, CB3, CB4 = [Breaker(f"CB{n}", poles=3) for n in range(1, 5)]\n'
        'with FIELD: M1, M2 = [Motor(f"MTR{n}").pin(Earth, PE) for n in (1, 2)]; M3 = Motor("MTR3")',
        "with power(L1, L2, L3):\n"
        "    with wire(Or(CB1, CB2, CB3)):\n"
        "        with wire(CB4):\n"
        "            with power(L1, L2, L3):\n"
        "                load(M1)\n"
        "                load(M2)\n"
        "            load(M3)\n"
        "with power(PE), wire(X1.PE): feed(M3.earth)",
    ),
    "a ground row through a terminal, under the reference of a contactor": pump(
        "Q1, K1, OL1, X1[1, 2, 3], (W1.BN, W1.BK, W1.GY)", ", wire(X1.PE)"
    ),
    "a ground row through a terminal, under a contactor with no description": drawing(
        'with MAIN: K1 = Contactor("K1")\n' + MOTOR,
        "with power(L1, L2, L3), wire(K1, (W1.BN, W1.BK, W1.GY)): load(M1)\n"
        "with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)",
    )
    + 'with Sheet("Control"):\n    with power(P, ret=N): load(K1)\n',
    "a ground row through a terminal, under the output of a drive": drawing(
        'with MAIN: D1 = Drive("D1").pin(Earth, PE)\n' + MOTOR,
        "with power(D1.output): load(M1)\nwith power(PE), wire(X1.PE): feed(M1.earth)",
    )
    + 'with Sheet("Line"):\n    with power(L1, L2, L3): load(D1.input)\n',
    "a ground row straight to a motor, under the capsule of its cable": pump(
        "Q1, K1, OL1, (W1.BN, W1.BK, W1.GY)", ""
    ),
    "a ground row through a terminal, under the capsule of the cable of its motor": pump(
        "Q1, K1, OL1, (W1.BN, W1.BK, W1.GY)", ", wire(X1.PE)"
    ),
    "a ground row through a bank, whose tag stands under the number of a phase": drawing(
        'with MAIN: Q1 = Breaker("Q1", poles=3); B1 = Strip("B1", G=Bank(4))\n'
        + MOTOR
        + '\nC = Cable("C", cores=["BN", "BK", "GY", "GNYE", "WH", "RD", "OG", "G2"], ends=(MAIN, FIELD))',
        "with power(L1, L2, L3), wire(Q1, (C.WH, C.RD, C.OG)): load(M1)\n"
        "with power(PE), wire(C.G2, B1.G): feed(M1.earth)",
    ),
    "a .pin() at one earth pin of a motor and a ground row to the other": drawing(
        f'{TWO_PINS}\nM1.pin("PE", PE)',
        f"{FED}\nwith power(PE), wire(X1.PE): feed(M1.second)",
    ),
    "a ground row at one earth pin of a motor and a .pin() to the other": drawing(
        f'{TWO_PINS}\nM1.pin("PE2", PE)',
        f'{FED}\nwith power(PE), wire(X1.PE): feed(M1["PE"])',
    ),
    "a chain and a grounded neutral on the last of two pages": drawing(
        'with FIELD: M = [Motor(f"MTR{n}") for n in range(6)]\n'
        'with MAIN: Q = [Breaker(f"Q{n}", poles=3) for n in range(5)]; LT1 = PilotLight("LT1")',
        "".join(
            f"with power(L1, L2, L3), wire(Q[{n}]): load(M[{n}])\n"
            f"with power(PE): feed(M[{n}].earth)\n"
            for n in range(5)
        )
        + "with power(L1, L2, L3): load(M[5])\nwith power(P, ret=N): load(LT1)\n"
        "with power(M[4].earth), wire(X1[1]): feed(M[5].earth)\nwith power(N): feed(PE)",
    ),
    "a neutral grounded on the first of two pages": drawing(
        MOTOR + '\nwith MAIN: LT = [PilotLight(f"LT{n}") for n in range(26)]',
        "with power(N): feed(PE)\n"
        + "".join(f"with power(P, ret=N): load(LT[{n}])\n" for n in range(26))
        + f"{FED}\nwith power(PE): feed(M1.earth)",
    ),
}

CHAINS = {
    f"{name}, and on from it through {through}{' on another sheet' if apart else ''}": chain(
        name, through, apart
    )
    for name in EARTHED
    for through in CHAINED
    for apart in (False, True)
}

CIRCUITS = {
    f"{name}, its ground row through {through}{', over it' if first else ''}": circuit(
        name, through, first
    )
    for name in (*EARTHED, *GROUNDED)
    for through in THROUGH
    for first in (False, True)
}

# The drawings that `test_shapes.py` and `test_grid.py` draw with all their others.
GROUND_ROWS = SPECIAL | {
    f"{name}, its ground row through a terminal and a core": circuit(name, "a terminal and a core")
    for name in (*EARTHED, *GROUNDED)
}
