"""An `Or` that joins its branches at the devices on the machine: the `or-jumpered` note.

`Or` merges its branches before what comes next in the row. So `Or(LS1.no, LS2.no), TB.A` puts a
jumper between the two switches, and one wire runs to the panel.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_resolve import reverse
from texts import printed

import ferrule
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
PANEL, MACHINE = Location("Panel"), Location("Machine")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
W1 = Cable("W1", cores=["BK", "WH"], ends=(MACHINE, PANEL))
"""
MACHINE = {
    **{tag: f'{tag} = LimitSwitch("{tag}")' for tag in ("LS1", "LS2", "LS3", "LS4")},
    "hoa": 'hoa = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")',
    "LD1": 'LD1 = LimitSwitch("LD1", leads={"14": "BK"})',
    "LD2": 'LD2 = LimitSwitch("LD2", leads={"14": "BK"})',
    "CB1": 'CB1 = Breaker("CB1", poles=3)',
    "CB2": 'CB2 = Breaker("CB2", poles=3)',
    "PL1": 'PL1 = PilotLight("PL1")',
    "TJ": 'TJ = Strip("TJ", T=Terminals(4))',
}
IN_PANEL = {
    "TB": 'TB = Strip("TB", A=Bank(6))',
    "TC": 'TC = Strip("TC", T=Terminals(6, wires=4))',
    "R1": 'R1 = ControlRelay("R1")',
    "R2": 'R2 = ControlRelay("R2")',
    "TD": 'TD = Strip("TD", T=Terminals(6))',
    **{tag: f'{tag} = Pushbutton("{tag}", contacts="NO")' for tag in ("PB1", "PB2", "PB3")},
    "MTR1": 'MTR1 = Motor("MTR1")',
    "CT1": 'CT1 = CurrentTransformer("CT1").spare()',
}


def drawing(*rows: str) -> str:
    """Return a drawing with *rows* on its sheet, and the devices that they name."""
    text = "\n".join(rows)

    def block(location: str, devices: dict[str, str]) -> str:
        used = [code for name, code in devices.items() if re.search(rf"\b{name}\b", text)]
        return f"with {location}:\n" + "".join(f"    {code}\n" for code in [*used, "..."])

    sheet = "".join(f"    {line}\n" for line in text.splitlines())
    return (
        HEAD + block("MACHINE", MACHINE) + block("PANEL", IN_PANEL) + f'with Sheet("S"):\n{sheet}'
    )


def row(header: str, end: str = "load(R1)") -> str:
    return f"with power(P, ret=N), wire({header}): {end}"


def notes(tmp_path: Path, text: str) -> list[Finding]:
    """Return the `or-jumpered` and `chained` findings of *text*, whose rows must have no error of their own."""
    _, built = build_all(tmp_path, text)
    errors = [f.message for f in built.errors if f.code != "unconnected-pin"]
    assert errors == []
    return [f for f in built.findings if f.code in JUMPERS]


JUMPERS = ("chained", "or-jumpered")
ONE_WIRE = "{} are jumpered together in Machine, and share the wire to Panel"
WORDS = "for a wire from each, end each branch of this Or at a Bank in Panel"


def write(code: str, end: str) -> str:
    return f"for a wire from each, write {code} in place of this Or and {end}"


NOTED = {
    "a bank": (
        row("Or(LS1.no, LS2.no), TB.A"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        write("Or(And(LS1.no, TB.A), And(LS2.no, TB.A))", "TB.A"),
    ),
    "a terminal": (
        row("Or(LS1.no, LS2.no), TD[1]"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "a wire number, and two switches in a branch": (
        row('Or(LS1.no("7"), And(LS3.no, LS2.no)), TB.A'),
        ONE_WIRE.format("LS1.no and LS2.no"),
        write('Or(And(LS1.no("7"), TB.A), And(LS3.no, LS2.no, TB.A))', "TB.A"),
    ),
    "a branch that ends at the bank already": (
        row("Or(LS1.no, LS2.no, And(LS3.no, TB.A)), TB.A"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        write("Or(And(LS1.no, TB.A), And(LS2.no, TB.A), And(LS3.no, TB.A))", "TB.A"),
    ),
    "three switches": (
        row("Or(LS1.no, LS2.no, LS3.no), TB.A"),
        ONE_WIRE.format("LS1.no, LS2.no and LS3.no"),
        write("Or(And(LS1.no, TB.A), And(LS2.no, TB.A), And(LS3.no, TB.A))", "TB.A"),
    ),
    "two loads": (
        row("Or(LS1.no, LS2.no)", "\n    load(R1)\n    load(R2)"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "three switches and no terminal": (
        row("Or(LS1.no, LS2.no, LS3.no)"),
        ONE_WIRE.format("LS1.no, LS2.no and LS3.no"),
        WORDS,
    ),
    "a seal-in around two switches": (
        row("Or(R1.contact[1], And(LS4.no, Or(LS1.no, LS2.no))), TB.A"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "factory leads": (
        row("Or(LD1.no, LD2.no), TB.A"),
        ONE_WIRE.format("LD1.no and LD2.no"),
        write("Or(And(LD1.no, TB.A), And(LD2.no, TB.A))", "TB.A"),
    ),
    "no terminal in the row": (
        row("Or(LS1.no, LS2.no)"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "a current sensor before the bank": (
        row("Or(LS1.no, LS2.no), CT1, TB.A"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "a bank and a contact in an And": (
        row("Or(LS1.no, LS2.no), And(TB.A, R2.contact[1])"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "a contact in the panel": (
        row("Or(LS1.no, LS2.no), R2.contact[1]"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "a core on the way": (
        row("Or(LS1.no, LS2.no), W1.BK, TC[1]"),
        ONE_WIRE.format("LS1.no and LS2.no"),
        WORDS,
    ),
    "an Or at the end of a branch": (
        row("Or(LS1.no, And(LS4.no, Or(LS2.no, LS3.no))), TB.A"),
        ONE_WIRE.format("LS1.no, LS2.no and LS3.no"),
        write(
            "Or(And(LS1.no, TB.A), And(LS4.no, Or(And(LS2.no, TB.A), And(LS3.no, TB.A))))", "TB.A"
        ),
    ),
    "two contacts of one switch": (
        row("Or(hoa.hand, hoa.auto), TB.A"),
        ONE_WIRE.format("SS1.hand and SS1.auto"),
        write("Or(And(hoa.hand, TB.A), And(hoa.auto, TB.A))", "TB.A"),
    ),
    "three poles": (
        "with power(L1, L2, L3), wire(Or(CB1, CB2), TC[1, 2, 3]): load(MTR1)",
        ONE_WIRE.format("CB1 and CB2"),
        f"{WORDS} for each line",
    ),
}


@pytest.mark.parametrize(("rows", "message", "hint"), NOTED.values(), ids=NOTED)
def test_an_or_that_puts_a_jumper_out_on_the_machine_gets_one_note(
    tmp_path: Path, rows: str, message: str, hint: str
) -> None:
    (note,) = notes(tmp_path, drawing(rows))
    assert (note.level, note.message, note.hint) == ("info", message, hint)
    caret = caret_text(note)
    assert caret is not None and caret.startswith("Or(")


QUIET = {
    "each branch ends at the bank": row("Or(And(LS1.no, TB.A), And(LS2.no, TB.A))"),
    "each branch ends at one terminal": row("Or(And(LS1.no, TC[1]), And(LS2.no, TC[1]))"),
    "each branch ends at a terminal of its own": row("Or(And(LS1.no, TD[1]), And(LS2.no, TD[2]))"),
    "contacts in the panel that feed a lamp on the machine": row("Or(PB1, PB2), TB.A", "load(PL1)"),
    "switches on the machine beside a strip of its own": "\n".join(
        ("with power(P): feed(TJ[1])", row("Or(LS1.no, LS2.no), TB.A"))
    ),
    "a seal-in in the panel": row("Or(PB1, R1.contact[1])"),
    "a seal-in around a switch on the machine": row("Or(LS1.no, R1.contact[1])"),
    "relay contacts that feed a lamp on the machine": row(
        "Or(R1.contact[1], R2.contact[1])", "load(PL1)"
    ),
    "a switch comes next on the machine": row("Or(LS1.no, LS2.no), LS3.no, TB.A"),
    "a terminal comes next on the machine": row("Or(LS1.no, LS2.no), TJ[1], TB.A"),
}


@pytest.mark.parametrize("rows", QUIET.values(), ids=QUIET)
def test_an_or_with_no_jumper_out_on_the_machine_gets_no_note(tmp_path: Path, rows: str) -> None:
    assert notes(tmp_path, drawing(rows)) == []


def test_devices_with_no_location_get_no_note(tmp_path: Path) -> None:
    text = drawing(row("Or(LS1.no, LS2.no), TB.A"))
    text = text.replace("with MACHINE:\n", "if True:\n")
    _, built = build_all(tmp_path, text)
    assert "or-jumpered" not in {f.code for f in built.findings}


def test_switches_with_cordsets_get_no_note(tmp_path: Path) -> None:
    # The wires land on the loose leads of the cordsets. No drawing says where these leads end.
    plug = 'Attach("13", "14", kind="connector", plug=True, numbers=("1", "4"))'
    types = (
        "from dataclasses import dataclass\nfrom ferrule.parts import Attach, Connector\n"
        "@dataclass(kw_only=True)\nclass PlugSwitch(LimitSwitch):\n"
        f"    connector: Connector = M8_3\n    cord = {plug}\n"
        "class Cord(Cordset, connector=M8_3): ...\n"
    )
    text = drawing(row("Or(LS1.no, LS2.no), TB.A"))
    text = re.sub(r"= LimitSwitch\((.*?)\)", r"= PlugSwitch(\1).mount(Cord())", text)
    _, built = build_all(tmp_path, text.replace("PANEL, MACHINE", types + "PANEL, MACHINE", 1))
    assert ("LS1:BK", "TB:1") in {(printed(w.start), printed(w.end)) for w in built.wires}
    assert [f.code for f in built.errors if f.code != "unconnected-pin"] == []
    assert "or-jumpered" not in {f.code for f in built.findings}


@pytest.mark.parametrize(
    "rows",
    [
        row("Or(LS1.no, LS2.no, R1.contact[1]), TB.A"),
        row("Or(PB1, PB2, PB3), TB.A", "load(PL1)"),
        "\n".join(
            (row("Or(LS1.no, LS2.no, LS3.no), TB.A"), 'with power(LS1["14"], ret=N): load(R2)')
        ),
    ],
    ids=["a contact in the panel", "in the panel", "a coil at the screw of one"],
)
def test_a_chain_past_other_screws_keeps_its_chained_finding(tmp_path: Path, rows: str) -> None:
    _, built = build_all(tmp_path, drawing(rows))
    assert [f.code for f in built.findings if f.code in JUMPERS] == ["chained"]


START = "Or(PB1, PB2, R1.contact[1])"
FREE = "if you'd rather not chain these wires, "


@pytest.mark.parametrize(
    ("header", "hint"),
    [
        (
            f"{START}, TB.A",
            "write Or(And(PB1, TB.A), And(PB2, TB.A), And(R1.contact[1], TB.A)) in place of this "
            "Or and TB.A",
        ),
        (START, "end each branch of this Or at a Bank"),
        (f"{START}, TC[1]", "end each branch of this Or at a Bank"),
    ],
    ids=["a bank", "no terminal", "a terminal"],
)
def test_a_chain_between_the_branches_of_an_or_says_to_end_each_at_a_bank(
    tmp_path: Path, header: str, hint: str
) -> None:
    (note,) = notes(tmp_path, drawing(row(header)))
    assert (note.code, note.hint) == ("chained", FREE + hint)
    caret = caret_text(note)
    assert caret is not None and caret.startswith("Or(")


@pytest.mark.parametrize("end", ["", ", TB.A", ", TC[1]"])
def test_a_start_circuit_that_ends_each_branch_at_a_bank_has_no_chain(
    tmp_path: Path, end: str
) -> None:
    ended = "Or(And(PB1, TB.A), And(PB2, TB.A), And(R1.contact[1], TB.A))"
    assert notes(tmp_path, drawing(row(f"{ended}{end}"))) == []


def test_loads_after_an_or_leave_the_chain_when_each_branch_ends_at_a_bank(tmp_path: Path) -> None:
    loads = "\n    load(R1)\n    load(R2)\n    load(PL1)"
    (note,) = notes(tmp_path, drawing(row("Or(PB1, PB2)", loads)))
    assert note.hint == f"{FREE}end each branch of this Or at a Bank"
    assert notes(tmp_path, drawing(row("Or(And(PB1, TB.A), And(PB2, TB.A))", loads))) == []


def test_two_ors_that_name_one_jumper_from_both_ends_get_a_note_each(tmp_path: Path) -> None:
    # The first Or runs the jumper from Y to X, and the second from X to Y.
    found = notes(
        tmp_path,
        drawing(
            "with power(P), wire(LS1.no) as X: ...",
            "with power(P), wire(LS2.no) as Y: ...",
            row("Or(X, Y), TB.A"),
            row("Or(Y, X), R1.contact[1]", "load(R2)"),
        ),
    )
    assert [f.message for f in found] == [
        ONE_WIRE.format("LS1.no and LS2.no"),
        ONE_WIRE.format("LS2.no and LS1.no"),
    ]
    assert found[0].hint == write("Or(And(X, TB.A), And(Y, TB.A))", "TB.A")


def test_the_order_of_the_rows_changes_no_note(tmp_path: Path) -> None:
    text = drawing(
        row("Or(LS1.no, LS2.no), TB.A"),
        row("Or(LS3.no, LS4.no)", "load(R2)"),
        "with power(P, ret=N), wire(R1.contact[1]): load(PL1)",
    )
    path, built = build_all(tmp_path, text)
    project = ferrule.record(path)
    reverse(project)
    turned = ferrule.build(project)

    def said(findings: list[Finding]) -> list[tuple[str, str]]:
        return sorted((f.message, f.hint) for f in findings if f.code == "or-jumpered")

    assert len(said(built.findings)) == 2
    assert said(turned.findings) == said(built.findings)


def test_the_code_of_the_note_gives_each_switch_a_wire_of_its_own(tmp_path: Path) -> None:
    def leaving(header: str) -> set[tuple[str, str]]:
        _, built = build_all(tmp_path, drawing(row(header)))
        ends = [(printed(wire.start), printed(wire.end)) for wire in built.wires]
        return {(a, b.split(":")[0]) for a, b in ends if a in ("LS1:14", "LS2:14")}

    assert leaving("Or(LS1.no, LS2.no), TB.A") == {("LS2:14", "LS1"), ("LS1:14", "TB")}
    fixed = "Or(And(LS1.no, TB.A), And(LS2.no, TB.A))"
    assert leaving(fixed) == {("LS1:14", "TB"), ("LS2:14", "TB")}
