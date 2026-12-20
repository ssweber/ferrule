"""Probe drawings that the tests of the grid run over.

`SOURCES` holds each probe of `tests/test_ladder.py` that is written as
text, and the drawings below, by name. `SHOWN` holds the drawings where a
line starts or ends at one screw of several on a point, with the text that
each must print. `bank_blocks()` composes blocks from a bank, and
`bank_sheets()` composes sheets of several blocks from a bank that may be
full or fed by nothing.
"""

from __future__ import annotations

import re

from hypothesis import strategies as st
from test_ladder import PROBES
from test_ret import panel

# A clean drawing of the review: an Or branch from X, and a row that names X with two
# terminals in it. The branch must not join the lines of that row to each other.
BRANCH_FROM_A_ROW_WITH_TERMINALS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
P, N1 = Rail.supply("P", "N1")
with MAIN:
    TB = Strip("TB", T=Terminals(4, wires=4))
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").pin(Return, N1).spare("contact")
    R2 = ControlRelay("R2").pin(Return, N1).spare("contact")
with Sheet("S"):
    with power(P):
        with wire(LS1, TB[1], TB[2]) as X:
            load(R2)
    with power(P):
        with wire(Or(X, LS2)):
            load(R1)
"""

# As above, with a second Or row that starts from X. The two names X are two hubs, and a path
# never goes in at one and out at the other.
TWO_BRANCHES_FROM_A_ROW_WITH_TERMINALS = BRANCH_FROM_A_ROW_WITH_TERMINALS.replace(
    '    LS2 = LimitSwitch("LS2")\n',
    '    LS2 = LimitSwitch("LS2")\n    LS3 = LimitSwitch("LS3")\n'
    '    R3 = ControlRelay("R3").pin(Return, N1).spare("contact")\n',
) + ("    with power(P):\n        with wire(Or(X, LS3)):\n            load(R3)\n")

# A clean drawing of the review: R1 returns to a plain terminal, and R2 returns to R1. The name
# N1 at the end of each return stands for the rail, so it must not join the two returns.
RETURN_ON_A_TERMINAL = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    TB = Strip("TB", T=Terminals(4, wires=4))
    R1 = ControlRelay("R1").pin(Return, TB[2]).spare("contact")
    R2 = ControlRelay("R2").pin(Return, R1["A2"]).spare("contact")
with Sheet("S"):
    with power(N1): feed(TB[2])
    with power(P):
        load(R1)
        load(R2)
    with power(R2["A2"]): feed(TB[2])
"""

# The probes that `tests/test_ladder.py` writes as text, and the drawings above. The other
# probes are Tumbler and the pump.
SOURCES = {name: source for name, source in PROBES.items() if isinstance(source, str)}
SOURCES["branch from a row with terminals"] = BRANCH_FROM_A_ROW_WITH_TERMINALS
SOURCES["two branches from a row with terminals"] = TWO_BRANCHES_FROM_A_ROW_WITH_TERMINALS
SOURCES["return on a terminal"] = RETURN_ON_A_TERMINAL

# Drawings where a line starts or ends at one screw of several on a point, and
# the text that each must print. A strip or a cable always gives its screw in a rail's name.
_RELAY = 'R{n} = ControlRelay("R{n}").spare("contact")'
_R1, _R2 = _RELAY.format(n=1), _RELAY.format(n=2)
_BANK = 'TB = Strip("TB", P=Bank(3), N=Bank(8))'
_SWITCHES = 'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")'
_SUPPLY = (
    "from ferrule.device import Device\n"
    "from ferrule.parts import Joins, Pin, Source, Transform\n"
    "class Supply(Device):\n"
    '    inp = Transform("L", "N", default=True)\n'
    '    pos = Source("+")\n'
    '    neg = Source("-", minus=True)\n'
    '    n2 = Pin("-2")\n'
    '    jn = Joins("-", "-2")\n'
    'PS1 = Supply("PS1")'
)
_TO_R1 = _R2.replace(".spare", '.pin(Return, R1["A2"]).spare')
_BANK_RET = "with power(N1): feed(TB.N)\nwith power(P, ret=TB.N):\n    load(R1)\n    load(R2)"
_ODD = (
    "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
    "from ferrule.device import Device\nfrom ferrule.parts import Contact, Load\n"
    'class Lamp(Device):\n    lamp = Load("X1", Return("X2"))\n'
    'class Relay(Device):\n    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(nc=("21", "22"), default=True)\n'
    'P, N = Rail.supply("P", "N")\n'
    'with Location("Main"):\n'
    '    TB = Strip("TB", N=Bank(4))\n'
    '    LS1 = LimitSwitch("LS1")\n    K1 = Relay("K1")\n    LT1 = Lamp("LT1")\n'
    '    LT1.pin("X2", And(~K1, TB.N))\n'
    'with Sheet("S"):\n'
    "    with power(N): feed(TB.N)\n"
    "    with power(P, ret=TB.N):\n        with wire(LS1): load(K1)\n"
    "    with power(P, ret=TB.N):\n        load(LT1)\n"
)
SHOWN = {
    # R2's return lands on R1:A2, and R1's on the rail.
    "screws, a return to another load under a rail": (
        panel(f"{_R1}\n{_TO_R1}", "with power(P, ret=N1):\n    load(R1)\n    load(R2)"),
        ["R1 A2 / N1"],
    ),
    "screws, a return to another load under a bank": (
        panel(f"{_BANK}\n{_R1}\n{_TO_R1}", _BANK_RET),
        ["R1 A2 / N1", "TB-4 / N1"],
    ),
    "screws, a return to the second minus screw of a supply": (
        panel(
            f'{_SUPPLY}\n{_R1}.pin(Return, PS1["-2"])\n{_R2}',
            "with power(P, N1): load(PS1)\n"
            "with power(PS1.pos, ret=PS1.neg):\n    load(R1)\n    load(R2)",
        ),
        ["PS1 -2 / 2", "PS1 - / 2"],
    ),
    # The block starts at a terminal symbol that stands for the pin -2 of PS1.
    "screws, a block from the second minus screw of a supply": (
        panel(
            f"{_SUPPLY}\n{_R1}\n{_R2}",
            'with power(P, N1): load(PS1)\nwith power(PS1["-2"], ret=PS1.pos):\n'
            "    load(R1)\n    load(R2)",
        ),
        ["PS1 -2"],
    ),
    "screws, an odd return through a contact to a bank": (_ODD, ["TB / N", "TB-2"]),
    "screws, two loads from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n    load(R2)",
        ),
        ["TB-1", "TB-2"],
    ),
    "screws, an Or row from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}\n{_SWITCHES}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n"
            "    with wire(Or(LS1, LS2)): load(R2)",
        ),
        ["TB-1", "TB-2"],
    ),
    "screws, one load returns to a bank": (
        panel(
            f"{_BANK}\n{_R1}", "with power(N1): feed(TB.N)\nwith power(P, ret=TB.N):\n    load(R1)"
        ),
        ["TB-4 / N1"],
    ),
    # The build lands R1 on TB-4 and R2 on TB-5. The bar TB-4 to TB-5 is the trunk, so the rail
    # names TB-4, the first terminal, and R2's line draws TB-5 on it.
    "screws, two loads return to a bank": (
        panel(f"{_BANK}\n{_R1}\n{_R2}", _BANK_RET),
        ["TB-4 / N1", "TB-5"],
    ),
    # The build lands R1 on TB-1 and the nested block's R2 on TB-2. The bar TB-1 to TB-2 is the
    # trunk, so the rail names TB-1, and the nested block's line draws TB-2.
    "screws, a nested block from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n"
            "    with power(TB.P, ret=N2):\n        load(R2)",
        ),
        ["TB-1 / P", "TB-2"],
    ),
    # The nested block's line comes from the rail P, and the build lands R2 on TB-1. The feed
    # prints TB-1 once, and R2's line prints it again.
    "screws, a nested block from a bank under a rail": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P, ret=N1):\n    feed(TB.P)\n    load(R1)\n    with power(TB.P):\n"
            "        load(R2)",
        ),
        ["TB-1", "TB-1"],
    ),
}

# A block from a bank with one child of each kind: a row, a load, a sense and a feed with no
# row, an `Or` row, and two nested blocks, the second with a `ret=` of its own. The build gives
# the two branches of the `Or` a terminal each, because TB-3 has room for one more wire only.
EVERY_KIND = "screws, a block from a bank with a child of each kind"
SHOWN[EVERY_KIND] = (
    "from ferrule.hardware.automationdirect import *\n"
    + panel(
        'TB = Strip("TB", P=Bank(10), N=Bank(4))\n'
        'TB2 = Strip("TB2", T=Terminals(2))\n'
        'PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, 6))
        + "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, 4)),
        "with power(P): feed(TB.P)\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1): load(R1)\n"
        "    load(R2)\n"
        "    sense(PLC1.x[1])\n"
        "    feed(TB2[1])\n"
        "    with wire(Or(LS2, LS3)): load(R3)\n"
        "    with power(TB.P):\n"
        "        load(R4)\n"
        "    with power(TB.P, ret=N2):\n"
        "        load(R5)",
    ),
    ["TB-1", "TB-1", "TB-2", "TB-2", "TB-3", "TB-3", "TB-4", "TB-4", "TB-5"],
)

# A block from a bank of twenty loads runs onto two more pages. The build lands two loads on
# each terminal from TB-2 to TB-10, and the last load on TB-11. Each load's line draws its
# terminal on every page, as on the first.
ACROSS_PAGES = "screws, a block from a bank across three pages"
SHOWN[ACROSS_PAGES] = (
    panel(
        'TB = Strip("TB", P=Bank(30), N=Bank(6))\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, 21)),
        "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n"
        + "".join(f"    load(R{n})\n" for n in range(1, 21)),
    ),
    ["TB-1", "TB-1", *(f"TB-{n}" for n in range(2, 11) for _ in range(2)), "TB-11"],
)
SOURCES.update({name: source for name, (source, _) in SHOWN.items()})
TEXTS = sorted(SOURCES)


@st.composite
def bank_blocks(draw: st.DrawFn) -> str:
    """Return a drawing with one block from a bank, made of children that Hypothesis picks.

    Each child is one of these:

    - a row, or a load, a sense or a feed with no row
    - a row that starts from an output of the PLC
    - a row that runs from a terminal of TB2 into an output of the PLC, which brings a wire
      of its own into V1
    - an `Or` row, with two or three branches, where a branch may be an `And` of two
      switches
    - a nested block, with or without a `ret=` of its own, that holds children of the same
      kinds, up to two levels deep

    Up to 30 children make some blocks run onto more pages.
    """
    counts = {"R": 0, "LS": 0, "X": 0, "Y": 0, "TB2": 0}

    def next_tag(kind: str) -> str:
        counts[kind] += 1
        return f"{kind}{counts[kind]}"

    def child(depth: int) -> list[str]:
        kinds = ["load", "row", "or", "sense", "output", "terminal output", "feed"]
        kind = draw(st.sampled_from(kinds + (["power", "power ret"] if depth else [])))
        if (
            kind == "sense"
            and counts["X"] >= 8
            or kind in ("output", "terminal output")
            and counts["Y"] >= 6
            or kind in ("feed", "terminal output")
            and counts["TB2"] >= 8
        ):
            kind = "load"
        match kind:
            case "load":
                return [f"load({next_tag('R')})"]
            case "row":
                return [f"with wire({next_tag('LS')}): load({next_tag('R')})"]
            case "or":
                branches = []
                for _ in range(draw(st.integers(2, 3))):
                    if draw(st.booleans()):
                        branches.append(next_tag("LS"))
                    else:
                        branches.append(f"And({next_tag('LS')}, {next_tag('LS')})")
                return [f"with wire(Or({', '.join(branches)})): load({next_tag('R')})"]
            case "sense":
                return [f"sense(PLC1.x[{next_tag('X')[1:]}])"]
            case "output":
                return [f"with wire(PLC1.y[{next_tag('Y')[1:]}]): load({next_tag('R')})"]
            case "terminal output":
                terminal, output = next_tag("TB2")[3:], next_tag("Y")[1:]
                return [f"with wire(TB2[{terminal}], PLC1.y[{output}]): load({next_tag('R')})"]
            case "feed":
                return [f"feed(TB2[{next_tag('TB2')[3:]}])"]
            case _:
                ret = ", ret=N2" if kind == "power ret" else ""
                body = [line for _ in range(draw(st.integers(1, 3))) for line in child(depth - 1)]
                return [f"with power(TB.P{ret}):", *(f"    {line}" for line in body)]

    body = [line for _ in range(draw(st.integers(1, 30))) for line in child(2)]
    return bank("".join(f"{line}\n" for line in body))


def bank(children: str) -> str:
    """Return a drawing with one block from a bank, as `bank_blocks()` makes it, that holds *children*.

    *children* are the lines of the block, each indented as at the top
    of a file. The drawing declares each relay and each switch that they
    name.
    """
    relays = max((int(n) for n in re.findall(r"\bR(\d+)\b", children)), default=0)
    switches = max((int(n) for n in re.findall(r"\bLS(\d+)\b", children)), default=0)
    devices = (
        'TB = Strip("TB", P=Bank(80), N=Bank(4))\n'
        'TB2 = Strip("TB2", T=Terminals(8))\n'
        'PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, relays + 1))
        + "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, switches + 1))
    )
    sheet = "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n"
    return "from ferrule.hardware.automationdirect import *\n" + panel(
        devices, sheet + "".join(f"    {line}\n" for line in children.splitlines())
    )


# The sizes of the bank of `bank_sheets()`: one terminal, which fills at once, a few, and room.
BANK_SIZES = (1, 4, 80)


@st.composite
def bank_sheets(
    draw: st.DrawFn,
    fed: bool = True,
    size: int = 80,
    back: bool = False,
    two: bool = False,
    later: bool = False,
) -> str:
    """Return a drawing of one to four blocks from the bank TB.P, made of children that Hypothesis picks.

    Each bank has *size* terminals. With *fed*, a block from the rail P
    feeds it first. Without, nothing feeds it, which the build reports
    as `not-fed`, and the sheet must still draw clean. A bank of one
    terminal is full after its second wire (`strip-too-small`), so the
    build lands the other wires on the bank itself. With *back*, each
    block returns to the bank TB.N, which the rail N1 feeds with *fed*,
    and otherwise to the rail N1. With *two*, a second strip TC has a
    bank TC.P of the same size, fed as TB.P is, and each block, nested
    ones included, starts from TB.P or TC.P. So a block from one bank
    nests in a block from the other, on the same point, and its line must
    come from its own bank's terminals and bars. With
    *later*, the drawing has two to four blocks, and those after the first
    one or more are on a second sheet, S2. So a block on S2 goes on along
    the bars from terminals that S picked, and a full bank lands on its
    own pin on both sheets.

    Each child is one of these:

    - a load, or a row of one switch or of up to five in series
    - an `Or` row, with two to five branches, where a branch may be an
      `And` of two switches
    - a row that starts from an output of the PLC, outside the body of a
      row, where V1 would join the row's point to the bank's (`rows-joined`), when there is
      one bank
    - a sense, with or without a switch before it
    - a row with a body of one to three such children
    - a nested block, with or without a `ret=` of its own, that holds one
      to five children of the same kinds, up to three levels deep

    The sheet has about 30 children at most.
    """
    counts = {"R": 0, "LS": 0, "X": 0, "Y": 0, "children": 0}

    def next_tag(kind: str) -> str:
        counts[kind] += 1
        return f"{kind}{counts[kind]}"

    def child(depth: int, in_row: bool = False) -> list[str]:
        counts["children"] += 1
        # An output in the body of a row would join V1 to the row's point (rows-joined).
        # With two banks, V1 would join their points when nothing feeds them.
        kinds = ["load", "row", "series", "or", "sense"] + ([] if in_row or two else ["output"])
        if depth > 0:
            kinds += ["row with a body"]
            if not in_row:
                kinds += ["power", "power ret"]
        kind = draw(st.sampled_from(kinds))
        if kind == "sense" and counts["X"] >= 8 or kind == "output" and counts["Y"] >= 6:
            kind = "row"
        if counts["children"] >= 30 and kind in ("row with a body", "power", "power ret"):
            kind = "load"
        match kind:
            case "load":
                return [f"load({next_tag('R')})"]
            case "row":
                return [f"with wire({next_tag('LS')}): load({next_tag('R')})"]
            case "series":
                switches = ", ".join(next_tag("LS") for _ in range(draw(st.integers(2, 5))))
                return [f"with wire({switches}): load({next_tag('R')})"]
            case "or":
                branches = []
                for _ in range(draw(st.integers(2, 5))):
                    if draw(st.booleans()):
                        branches.append(next_tag("LS"))
                    else:
                        branches.append(f"And({next_tag('LS')}, {next_tag('LS')})")
                return [f"with wire(Or({', '.join(branches)})): load({next_tag('R')})"]
            case "sense":
                sense = f"sense(PLC1.x[{next_tag('X')[1:]}])"
                return [f"with wire({next_tag('LS')}): {sense}" if draw(st.booleans()) else sense]
            case "output":
                return [f"with wire(PLC1.y[{next_tag('Y')[1:]}]): load({next_tag('R')})"]
            case "row with a body":
                body = [f"load({next_tag('R')})"]
                for _ in range(draw(st.integers(1, 3))):
                    body += child(depth - 1, in_row=True)
                return [f"with wire({next_tag('LS')}):", *(f"    {line}" for line in body)]
            case _:
                ret = ", ret=N2" if kind == "power ret" else ""
                body = [line for _ in range(draw(st.integers(1, 5))) for line in child(depth - 1)]
                return [f"with power({source()}{ret}):", *(f"    {line}" for line in body)]

    def source() -> str:
        return draw(st.sampled_from(["TB.P", "TC.P"])) if two else "TB.P"

    blocks = []
    ret = "TB.N" if back else "N1"
    for _ in range(draw(st.integers(2 if later else 1, 4))):
        depth = draw(st.integers(1, 3))
        body = [line for _ in range(draw(st.integers(1, 8))) for line in child(depth)]
        blocks.append(
            f"with power({source()}, ret={ret}):\n" + "".join(f"    {line}\n" for line in body)
        )
    split = draw(st.integers(1, len(blocks) - 1)) if later else len(blocks)
    return bank_sheet("".join(blocks[:split]), fed, size, "".join(blocks[split:]))


def bank_sheet(blocks: str, fed: bool = True, size: int = 80, later: str = "") -> str:
    """Return a drawing of *blocks*, as `bank_sheets()` makes it, from a bank of *size* terminals.

    *blocks* are the lines of the sheet, each indented as at the top of a
    file, and *later* the lines of a second sheet, S2, when it is not
    empty. With *fed*, a block from the rail P feeds the bank TB.P before
    them, one feeds TC.P when they name it, and one from the rail N1 feeds
    TB.N when they name it. The drawing declares each relay and each
    switch that they name.
    """
    both = blocks + later
    relays = max((int(n) for n in re.findall(r"\bR(\d+)\b", both)), default=0)
    switches = max((int(n) for n in re.findall(r"\bLS(\d+)\b", both)), default=0)
    devices = (
        f'TB = Strip("TB", P=Bank({size}), N=Bank({size}))\n'
        + (f'TC = Strip("TC", P=Bank({size}))\n' if "TC.P" in both else "")
        + 'PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, relays + 1))
        + "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, switches + 1))
    )
    feed = "with power(P): feed(TB.P)\n" if fed else ""
    if fed and "TC.P" in both:
        feed += "with power(P): feed(TC.P)\n"
    if fed and "TB.N" in both:
        feed += "with power(N1): feed(TB.N)\n"
    after = 'with Sheet("S2"):\n' + "".join(f"    {line}\n" for line in later.splitlines())
    return "from ferrule.hardware.automationdirect import *\n" + panel(
        devices, feed + blocks, after if later else ""
    )
