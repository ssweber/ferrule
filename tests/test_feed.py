"""`feed(part)` ends a row on a part, and `power(part)` starts a circuit from its load side.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_text, caret_text, codes, found
from test_ret import ends, panel, point_of
from texts import printed, without_ratings

import ferrule
from ferrule.built import BuiltProject

R1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")'
R2 = R1.replace("R1", "R2")
R3 = R1.replace("R1", "R3")
FU1 = 'FU1 = Fuse("FU1")'
FU2 = 'FU2 = Fuse("FU2")'
LS1 = 'LS1 = LimitSwitch("LS1")'

# Lines 6 to 9 declare the parts. Line 12 feeds FU1, and line 13 starts from it.
BASIC = panel(
    f"{FU1}\n{LS1}\n{R1}\n{R2}",
    "with power(P):\n    with wire(LS1.no): feed(FU1)\nwith power(FU1):\n    load(R1)\n    load(R2)",
)
STRAIGHT = panel(f"{FU1}\n{R1}", "with power(P): feed(FU1)\nwith power(FU1): load(R1)")
PASSED = panel(f"{FU1}\n{R1}", "with power(P):\n    with wire(FU1): load(R1)")


def three_lines(text: str) -> str:
    """Return *text* with three supply rails and an earth rail declared on line 5."""
    rails = 'with MAIN: L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="240vac"); PE = Rail.earth("PE")\n'
    return text.replace("with MAIN:\n", rails + "with MAIN:\n", 1)


THREE = three_lines(
    panel(
        'CB1 = Breaker("CB1", poles=3)\n'
        'C1 = Contactor("C1").pin(Return, N1)\n'
        'MTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(L1, L2, L3):\n"
        "    with wire(CB1): feed(C1.poles)\n"
        "with power(C1.poles): load(MTR1)\n"
        "with power(P): load(C1)",
    )
)
OTHER_SHEET = panel(
    f"{FU1}\n{R1}",
    "with power(FU1): load(R1)",
    'with Sheet("T"):\n    with power(P): feed(FU1)\n',
)
SINGLE_POWERS = panel(
    f"{FU1}\n{R1}\n{R2}",
    "with power(P): feed(FU1)\nwith power(FU1): load(R1)\nwith power(FU1): load(R2)",
)


def form_c(*rows: str, extra: str = "") -> str:
    """Return a file with CR1, a relay with a changeover contact, and *rows*."""
    text = panel(
        f'CR1 = FormC("CR1").pin(Return, N1){extra}\n{R1}\n{R2}',
        "with power(P): load(CR1.coil)\n" + "\n".join(rows),
    )
    return "from dataclasses import dataclass\n" + text.replace(
        "MAIN = ",
        "from ferrule.device import Device\n"
        "from ferrule.parts import Contact, Load\n"
        "@dataclass(kw_only=True)\n"
        "class FormC(Device):\n"
        '    coil = Load("A1", Return("A2"), default=True)\n'
        '    contact = Contact(no=("11", "14"), nc=("11", "12"), default=True)\n'
        "MAIN = ",
        1,
    )


FORM_C = form_c(
    "with power(P): feed(CR1.contact.no)",
    "with power(CR1.no): load(R1)",
    "with power(CR1.nc): load(R2)",
)
NC_ONLY = form_c(
    "with power(P):\n    feed(CR1.contact.nc)\n    load(R1)", "with power(CR1.contact.nc): load(R2)"
)
RET = panel(
    f'{FU1}\nR1 = ControlRelay("R1").spare("contact")',
    "with power(P): feed(FU1)\nwith power(FU1, ret=N1): load(R1)",
)
NAMED = panel(
    f"{FU1}\n{LS1}\n{R1}",
    "with power(P): feed(FU1)\n"
    "with power(FU1):\n"
    "    with wire(LS1.no) as RUN: ...\n"
    "with power(RUN): load(R1)",
)
LABELS = panel(
    f"{FU1}\n{LS1}\n{R1}",
    'with power(P):\n    with wire(LS1.no("7")): feed(FU1)\nwith power(FU1("8")): load(R1)',
)
CHAIN = panel(
    f"{FU1}\n{FU2}\n{R1}",
    "with power(FU2): load(R1)\nwith power(FU1): feed(FU2)\nwith power(P): feed(FU1)",
)

FEED_TEXTS = {
    "basic": BASIC,
    "straight": STRAIGHT,
    "three lines": THREE,
    "other sheet": OTHER_SHEET,
    "two powers": SINGLE_POWERS,
    "form C": FORM_C,
    "NC only": NC_ONLY,
    "ret": RET,
    "named": NAMED,
    "labels": LABELS,
    "chain": CHAIN,
}


def wires(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return the number and ends of each wire, in alphabetical order."""
    return sorted((w.number or "", str(w.start), str(w.end)) for w in built.wires)


@pytest.mark.parametrize("text", list(FEED_TEXTS.values()), ids=list(FEED_TEXTS))
def test_a_feed_text_has_no_findings(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert without_ratings(built.findings) == []


def test_feed_lands_on_the_line_side_and_power_starts_from_the_load_side(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BASIC, "panel.py")
    assert [(e[0], e[2], e[3]) for e in ends(built, "FU1:1")] == [("LS1:14", 2, 12)]
    assert {end[0] for end in ends(built, "FU1:2")} == {"R1:A1", "R2:A1"}
    assert point_of(built, "FU1:1") != point_of(built, "FU1:2")


def test_a_fed_part_builds_the_wires_of_a_part_in_a_header(tmp_path: Path) -> None:
    _, fed = build_text(tmp_path, STRAIGHT, "panel.py")
    _, passed = build_text(tmp_path, PASSED, "panel.py")
    assert wires(fed) == wires(passed)
    assert [(p.name, p.pins) for p in fed.points] == [(p.name, p.pins) for p in passed.points]


def test_three_lines_land_on_the_poles_in_order(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, THREE, "panel.py")
    line = ("1L1", "3L2", "5L3")
    load = ("2T1", "4T2", "6T3")
    assert [e[0] for pin in line for e in ends(built, f"C1:{pin}")] == [
        "CB1:2",
        "CB1:4",
        "CB1:6",
    ]
    assert [e[0] for pin in load for e in ends(built, f"C1:{pin}")] == [
        "MTR1:T1",
        "MTR1:T2",
        "MTR1:T3",
    ]


def test_the_feed_may_be_on_a_later_sheet(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OTHER_SHEET, "panel.py")
    # Sheet S is number 2, and sheet T is number 3.
    assert [(e[0], e[2]) for e in ends(built, "FU1:1")] == [("P", 3)]
    assert [(e[0], e[2]) for e in ends(built, "FU1:2")] == [("R1:A1", 2)]


def test_power_says_which_side_of_a_changeover_contact(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, FORM_C, "panel.py")
    assert point_of(built, "CR1:11") == "P"
    assert [e[0] for e in ends(built, "CR1:14")] == ["R1:A1"]
    assert [e[0] for e in ends(built, "CR1:12")] == ["R2:A1"]


def test_a_side_that_no_power_starts_from_is_spare(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NC_ONLY, "panel.py")
    assert [e[0] for e in ends(built, "CR1:12")] == ["R2:A1"]
    assert ends(built, "CR1:14") == []


# Each text, and the problem and hint of the one finding.
NOT_STARTED = {
    "fuse": (
        panel(FU1, "with power(P): feed(FU1)"),
        "No power() starts from FU1.",
        'start a row from it with power(FU1), or declare FU1.spare("2") if its load side is '
        "left open",
    ),
    "poles": (
        three_lines(
            panel(
                'C1 = Contactor("C1").spare("A1", "A2")',
                "with power(L1, L2, L3): feed(C1.poles)",
            )
        ),
        "No power() starts from C1.poles.",
        'start a row from it with power(C1.poles), or declare C1.spare("2T1", "4T2", "6T3") if '
        "its load side is left open",
    ),
    # A header uses the NC side, and nothing starts from the NO side that the feed names.
    "other side in a header": (
        form_c(
            "with power(P):\n    feed(CR1.contact.no)\n    load(R1)\n"
            "    with wire(CR1.contact.nc): load(R2)"
        ),
        "No power() starts from CR1.contact.no.",
        'start a row from it with power(CR1.contact.no), or declare CR1.spare("14") if its load '
        "side is left open",
    ),
    "other side only": (
        form_c(
            "with power(P):\n    feed(CR1.contact.no)\n    load(R1)",
            "with power(CR1.contact.nc): load(R2)",
        ),
        "power() starts only from CR1.contact.nc, and this feed() names CR1.contact.no.",
        "write feed(CR1.contact.nc)",
    ),
    "other side only, NC fed": (
        form_c(
            "with power(P):\n    feed(CR1.contact.nc)\n    load(R2)",
            "with power(CR1.contact.no): load(R1)",
        ),
        "power() starts only from CR1.contact.no, and this feed() names CR1.contact.nc.",
        "write feed(CR1.contact.no)",
    ),
}
# Nothing starts from the part, and a declaration or a shared side says that this is fine.
STARTED_OR_OPEN = {
    "load side spare": panel(
        FU1.replace('Fuse("FU1")', 'Fuse("FU1").spare("2")'), "with power(P): feed(FU1)"
    ),
    # Y1 and Y2 share V1, and Y2's load side is spare.
    "output spare": panel(
        f'PLC1 = C0_10DD2E_D("PLC1").spare("Y2")\n{R1}',
        "with power(P):\n    feed(PLC1.y[1])\n    feed(PLC1.y[2])\nwith power(PLC1.y[1]): load(R1)",
    ).replace("MAIN = ", "from ferrule.hardware.automationdirect import *\nMAIN = ", 1),
    "load side pinned": panel(
        f"{FU1}\n{LS1}\n{R1}",
        "with power(P):\n    feed(FU1)\n    with wire(LS1.no) as X: load(R1)",
        'FU1.pin("2", X)\n',
    ),
    "one feed, both sides started": form_c(
        "with power(P): feed(CR1.contact.no)",
        "with power(CR1.contact.no): load(R1)",
        "with power(CR1.contact.nc): load(R2)",
    ),
}


@pytest.mark.parametrize(
    ("text", "problem", "hint"), list(NOT_STARTED.values()), ids=list(NOT_STARTED)
)
def test_a_fed_part_that_nothing_starts_from(
    tmp_path: Path, text: str, problem: str, hint: str
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    finding = next(f for f in built.findings if f.code == "not-started")
    # The fed part's load side has one finding.
    assert [f.code for f in built.errors] == ["not-started"]
    assert (finding.problem, finding.hint) == (problem, hint)
    assert caret_text(finding) in text


@pytest.mark.parametrize("text", list(STARTED_OR_OPEN.values()), ids=list(STARTED_OR_OPEN))
def test_a_fed_part_that_needs_no_power(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert "not-started" not in [f.code for f in built.findings]


def test_ret_lands_the_return_of_a_row_that_starts_from_a_fed_part(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, RET, "panel.py")
    assert [e[:2] for e in ends(built, "R1:A2")] == [("N1", "N1")]


def test_numbers_in_a_header_and_in_power_name_the_two_sides(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, LABELS, "panel.py")
    assert point_of(built, "FU1:1") == "7"
    assert point_of(built, "FU1:2") == "8"


def test_a_wire_number_in_feed_is_an_error(tmp_path: Path) -> None:
    text = STRAIGHT.replace("feed(FU1)", 'feed(FU1("9"))')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "label-endpoint", path, 9)
    assert finding.hint == (
        "write the number on the last part of the wire header; for the wire that leaves the "
        "part, write it in power()"
    )
    assert codes(built) == [("label-endpoint", 9)]


def test_two_numbers_for_one_line_of_a_fed_part_are_an_error(tmp_path: Path) -> None:
    text = STRAIGHT.replace("power(FU1)", 'power(FU1("8,9"))')
    _, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("label-count", 10)]


# ── mistakes ────────────────────────────────────────────────────────────

UNFED = panel(f"{FU1}\n{R1}", "with power(FU1): load(R1)")
UNFED_PASSED = panel(
    f"{FU1}\n{R1}\n{R2}",
    "with power(P):\n    with wire(FU1): load(R1)\nwith power(FU1): load(R2)",
)
UNFED_POLES = three_lines(
    panel(
        'C1 = Contactor("C1").pin(Return, N1)\nMTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(C1): load(MTR1)\nwith power(P): load(C1)",
    )
)
UNFED_SIDE = form_c("with power(P): load(R2)", "with power(CR1.nc): load(R1)")
TWO_FEEDS = panel(
    f"{FU1}\n{LS1}\n{R1}",
    "with power(P):\n    feed(FU1)\n    with wire(LS1.no): feed(FU1)\nwith power(FU1): load(R1)",
)
FEED_AND_WIRE = panel(
    f"{FU1}\n{R1}\n{R2}",
    "with power(P):\n    feed(FU1)\n    with wire(FU1): load(R1)\nwith power(FU1): load(R2)",
)
COUNT = three_lines(
    panel(
        'CB1 = Breaker("CB1", poles=3)\nMTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(L1, L2): feed(CB1)\nwith power(CB1): load(MTR1)",
    )
)
LOOP = panel(f"{FU1}\n{R1}", "with power(FU1):\n    feed(FU1)\n    load(R1)")
RING = panel(
    f"{FU1}\n{FU2}\n{R1}",
    "with power(FU1):\n    feed(FU2)\n    load(R1)\nwith power(FU2): feed(FU1)",
)
# Each mistake: its text, and the code, the line and the hint of its finding.
FEED_MISTAKES = {
    "unfed": (UNFED, "not-fed", 9, "end a row on it with feed(FU1)"),
    "unfed but passed": (UNFED_PASSED, "not-fed", 12, "`as NAME`"),
    "unfed poles": (UNFED_POLES, "not-fed", 10, "feed(C1.poles)"),
    "unfed side": (UNFED_SIDE, "not-fed", 19, "feed(CR1.contact.nc)"),
    "two feeds": (TWO_FEEDS, "contact-twice", 12, "feed FU1 from one row only"),
    "feed and wire": (FEED_AND_WIRE, "contact-twice", 12, "power(FU1)"),
    "line count": (COUNT, "line-count", 10, ""),
    "loop": (LOOP, "not-fed", 9, "from a rail or a supply output"),
    "ring": (RING, "not-fed", 10, "from a rail or a supply output"),
}


@pytest.mark.parametrize(
    "text, code, line, hint", list(FEED_MISTAKES.values()), ids=list(FEED_MISTAKES)
)
def test_a_feed_mistake(tmp_path: Path, text: str, code: str, line: int, hint: str) -> None:
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, code, path, line)
    assert finding.level == "error"
    assert hint in finding.hint


# These mistakes have one finding and no other.
@pytest.mark.parametrize("name", ["unfed", "unfed but passed", "unfed side"])
def test_a_mistake_is_reported_once(tmp_path: Path, name: str) -> None:
    text, code, line, _ = FEED_MISTAKES[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [(code, line)]


def test_the_not_fed_finding_points_at_the_part(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, UNFED, "panel.py")
    finding = found(built.findings, "not-fed", path, 9)
    assert finding.message == "no feed() ends on FU1"
    assert caret_text(finding) == "FU1"
    assert finding.hint == (
        "end a row on it with feed(FU1), or put it in a wire() header: with wire(FU1): ..."
    )


def test_a_feed_with_a_mistake_does_not_also_make_power_unfed(tmp_path: Path) -> None:
    text = THREE.replace("feed(C1.poles)", "feed(C1)")
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    assert [(f.code, f.where.line) for f in project.findings] == [("no-default", 12)]
    assert [f for f in ferrule.build(project).findings if f.code == "not-fed"] == []


# power() reads the mark on a Source first, and then the mark on a Through part.
BOTH = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Source, Through


@dataclass(kw_only=True)
class Both(Device):
    out = Source("+", default=True)
    path = Through("1", "2", default=True)


MAIN = Location("Main")
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with MAIN:
    B1 = Both("B1")
    R1 = ControlRelay("R1").pin(Return, N1).spare("contact")
    R2 = ControlRelay("R2").pin(Return, N1).spare("contact")
with Sheet("S"):
    with power(P):
        with wire(B1): load(R1)
    with power(B1): load(R2)
"""


def test_a_source_and_a_through_part_may_both_be_marked(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH, "panel.py")
    assert [f.code for f in built.errors] == []
    assert [e[0] for e in ends(built, "B1:+")] == ["R2:A1"]
    assert [e[0] for e in ends(built, "B1:2")] == ["R1:A1"]


# No terminal of K1's channels is marked as the common. The .pin() on 13 says that 13 is fed.
# The relay in K1's first socket has the contact, and the screws under it are 9 and 13.
SPARE_K1 = '"1", "2", "3", "4", "5", "6", "7", "8", "10", "14", "11", "15", "12", "16"'
SYMMETRIC = panel(
    "from ferrule.hardware.automationdirect import RS4N_DE\n"
    f'K1 = RS4N_DE("K1").spare({SPARE_K1}).pin("{{pin}}", P)\n{R1}',
    "with power(P): feed(K1.ch[1])\nwith power(K1.ch[1]): load(R1)",
)
SHARED = form_c(
    "with power(P): feed(CR1.contact.no)",
    "with power(CR1.contact.no): load(R1)",
    "with power(CR1.contact.nc): load(R2)",
)


def test_a_bare_name_in_power_means_the_marked_contact(tmp_path: Path) -> None:
    _, bare = build_text(tmp_path, FORM_C, "panel.py")
    _, named = build_text(tmp_path, SHARED, "panel.py")
    assert wires(bare) == wires(named)


@pytest.mark.parametrize(("pin", "load"), [("13", "9"), ("9", "13")])
def test_power_starts_from_the_side_of_a_symmetric_contact_that_is_not_fed(
    tmp_path: Path, pin: str, load: str
) -> None:
    _, built = build_text(tmp_path, SYMMETRIC.replace("{pin}", pin), "panel.py")
    assert built.findings == []
    assert point_of(built, f"K1:{pin}") == "P"
    assert [e[0] for e in ends(built, f"K1:{load}")] == ["R1:A1"]


def test_a_lock_keeps_the_numbers_of_both_sides(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, BASIC, "panel.py")
    ferrule.write_lock(built)
    path.write_text(BASIC.replace("    load(R1)\n", "", 1), encoding="utf-8")
    again = ferrule.build(ferrule.record(path))
    for pin in ("FU1:1", "FU1:2"):
        assert point_of(again, pin) == point_of(built, pin)


# The feed lands on a contactor that has an overload mounted on it.
MOUNTED = three_lines(
    panel(
        'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
        'C1 = Contactor("C1").mount(OL1).spare("A1", "A2")\n'
        'MTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(L1, L2, L3): feed(C1.poles)\n"
        "with power(C1.poles):\n    with wire(OL1): load(MTR1)",
    )
)


def test_a_mounted_overload_follows_a_fed_contactor(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, MOUNTED, "panel.py")
    assert [f.code for f in built.errors] == []
    assert [e[0] for pin in ("2T1", "4T2", "6T3") for e in ends(built, f"OL1:{pin}")] == [
        "MTR1:T1",
        "MTR1:T2",
        "MTR1:T3",
    ]
    assert [w for w in built.wires if "C1:2T1" in (str(w.start), str(w.end))] == []


def test_contacts_unused_counts_a_power_on_the_contact(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, FORM_C, "panel.py")
    assert "contacts-unused" not in [f.code for f in built.findings]


# ── the recorder ────────────────────────────────────────────────────────

# Each row that the recorder refuses, with the code and the hint of its finding.
REFUSED = {
    "load": ("feed(R1.coil)", "wrong-verb", "load(R1.coil)"),
    "input": ("feed(PLC1.x[1])", "wrong-verb", "sense(PLC1.x[1])"),
    "source": ("feed(PWS1.pos)", "wrong-verb", "power(PWS1.pos)"),
    "string": ('feed("FU1")', "bad-item", "feed(C1.poles)"),
    "two parts": ("feed(FU1, LS1.no)", "endpoint-count", "one feed() for each"),
    "contactor": ("feed(C1)", "no-default", "C1.poles"),
    "relay": ("feed(R1)", "no-default", "R1.contact"),
    ".nc in feed": ("feed(PB1.nc)", "no-nc", "write PB1"),
    "no .nc in feed": ("feed(TS1)", "no-no", "TS1.nc"),
    ".nc in power": ("with power(PB1.nc): load(R1)", "no-nc", "write PB1"),
    "no .nc in power": ("with power(TS1): load(R1)", "no-no", "TS1.nc"),
    ".nc on a Source": ("with power(PWS1.pos.nc): load(R1)", "no-nc", "power(PWS1.pos)"),
    "load of a Through": ("load(FU1)", "wrong-verb", "feed(FU1)"),
    "power of a Load": ("with power(R1.coil): load(R1)", "not-source", "load(R1.coil)"),
}


def refused(tmp_path: Path, row: str) -> tuple[Path, ferrule.RecordedProject]:
    text = panel(
        f"{FU1}\n{LS1}\n"
        'TS1, PB1 = TempSwitch("TS1"), Pushbutton("PB1", contacts="NO")\n'
        'R1 = ControlRelay("R1")\n'
        'C1 = Contactor("C1")\n'
        'PWS1 = PowerSupply("PWS1", phases=3)\n'
        'PLC1 = C0_10DD2E_D("PLC1")',
        row if row.startswith("with ") else f"with power(P): {row}",
    ).replace("with MAIN:", "from ferrule.hardware.automationdirect import *\nwith MAIN:", 1)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.record(path)


@pytest.mark.parametrize(("row", "code", "hint"), list(REFUSED.values()), ids=list(REFUSED))
def test_the_recorder_refuses(tmp_path: Path, row: str, code: str, hint: str) -> None:
    path, project = refused(tmp_path, row)
    finding = found(project.findings, code, path, 15)
    assert finding.level == "error"
    assert hint in finding.hint


@pytest.mark.parametrize(
    ("text", "code", "line"),
    [
        (STRAIGHT.replace("    R1 = ", "    feed(FU1)\n    R1 = "), "row-in-location", 7),
        (STRAIGHT + "feed(FU1)\n", "endpoint-outside-row", 11),
    ],
    ids=["in a Location", "outside a row"],
)
def test_feed_belongs_in_a_row(tmp_path: Path, text: str, code: str, line: int) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    found(ferrule.record(path).findings, code, path, line)


@pytest.mark.parametrize("source", ['PWS1.pos("24vdc")', "PWS1.pos"])
def test_a_supply_output_feeds_a_part(tmp_path: Path, source: str) -> None:
    text = panel(
        f'PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3", "-").pin(Earth, PE)\n{FU1}\n{R1}',
        f"with power({source}): feed(FU1)\nwith power(FU1): load(R1)",
    )
    _, built = build_text(tmp_path, three_lines(text), "panel.py")
    assert "not-fed" not in codes_of(built)
    assert [e[0] for e in ends(built, "FU1:2")] == ["R1:A1"]


def test_a_transformer_output_feeds_a_part(tmp_path: Path) -> None:
    text = panel(
        f'T1 = Transformer("T1", primary="240vac", secondary="24vac")\n{FU1}\n{R1}',
        'with power(T1.x1("24vac")): feed(FU1)\nwith power(FU1): load(R1)',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert "not-fed" not in codes_of(built)


def codes_of(built: BuiltProject) -> list[str]:
    """Return the code of each finding."""
    return [f.code for f in built.findings]


# The feed brings two lines to a contactor that three poles of an overload are mounted on.
SINGLE_PHASE = three_lines(
    panel(
        'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
        'C1 = Contactor("C1", single_phase=True).mount(OL1).spare("A1", "A2")\n'
        'T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")',
        "with power(L1, L2): feed(C1.poles)\nwith power(C1.poles):\n    with wire(OL1): load(T1)",
    )
)


def test_a_fed_single_phase_contactor_has_its_jumper(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SINGLE_PHASE, "panel.py")
    passed = SINGLE_PHASE.replace(
        "    with power(L1, L2): feed(C1.poles)\n    with power(C1.poles):\n",
        "    with power(L1, L2):\n",
    ).replace("wire(OL1)", "wire(C1, OL1)")
    _, headed = build_text(tmp_path, passed, "passed.py")
    assert built.findings == []
    assert wires(built) == wires(headed)
    jumpers = printed([(w.start, w.end) for w in built.wires if w.kind == "jumper"])
    assert jumpers == [("OL1:4T2", "C1:5L3")]


# ── two rows on one line-side point ─────────────────────────────────────

LS2 = LS1.replace("LS1", "LS2")
TYPES = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Joins, Jumper, Load, Pin, Source, Through


@dataclass(kw_only=True)
class Shared(Device):
    a = Through("1", "2")
    b = Through("1", "3")


@dataclass(kw_only=True)
class Tied(Device):
    a = Through("1", "2")
    b = Through("3", "4")
    link = Jumper("1", "3")


@dataclass(kw_only=True)
class Joined(Device):
    a = Through("1", "2")
    b = Through("3", "4")
    inside = Joins("1", "3")


@dataclass(kw_only=True)
class Outputs(Device):
    a = Through("1", "2")
    b = Through("3", "4")
    inside = Joins("2", "4")


@dataclass(kw_only=True)
class OutToIn(Device):
    a = Through("1", "2")
    b = Through("5", "3")
    inside = Joins("2", "5")


@dataclass(kw_only=True)
class Chain(Device):
    a = Through("1", "2")
    b = Through("5", "3")
    link = Jumper("2", "5")


@dataclass(kw_only=True)
class Bridged(Device):
    a = Through("1", "2")
    link = Jumper("1", "2")


@dataclass(kw_only=True)
class Ring(Device):
    a = Through("1", "2")
    b = Through("3", "1")
    c = Through("1", "4")
    link = Jumper("2", "3")


@dataclass(kw_only=True)
class FromSource(Device):
    out = Source("+")
    a = Through("1", "2")
    link = Jumper("+", "1")


@dataclass(kw_only=True)
class TiedCoil(Device):
    coil = Load("A1", Return("A2"), default=True)
    a = Through("3", "4")
    link = Jumper("A1", "3")


@dataclass(kw_only=True)
class FormC(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("11", "14"), nc=("11", "12"), default=True)


"""


def types(text: str) -> str:
    """Return *text* with the device types of `TYPES`."""
    return TYPES + text.split("\n", 2)[2]


def pair(device: str, first: str, second: str, *rows: str, one: bool = False) -> str:
    """Return a file where LS1 and LS2 bring *first* and *second*, or one rail brings both."""
    if one:
        devices = f"{device}\n{R1}\n{R2}"
        sheet = [f"with power(P):\n    {first}\n    {second}"]
    else:
        devices = f"{device}\n{LS1}\n{LS2}\n{R1}\n{R2}"
        # A row that has its own wire() gets the switch in that header.
        fed = [
            row.replace("with wire(", f"with wire({switch}.no, ", 1)
            if row.startswith("with wire(")
            else f"with wire({switch}.no): {row}"
            for switch, row in (("LS1", first), ("LS2", second))
        ]
        sheet = ["with power(P):\n    " + "\n    ".join(fed)]
    return types(panel(devices, "\n".join([*sheet, *rows])))


CR = 'CR1 = FormC("CR1").pin(Return, N1).spare("A1")'
SH = 'D1 = Shared("D1")'
TI = 'D1 = Tied("D1")'
JO = 'D1 = Joined("D1")'
CH = 'D1 = Chain("D1")'
K8 = (
    'K1 = RelayModule("K1").spare("1", "2", "3", "4", "5", "6", "7", "8")'
    '.spare("10", "14", "11", "15", "12", "16")'
)
SIDES = ("with power(CR1.no): load(R1)", "with power(CR1.nc): load(R2)")
AB = ("with power(D1.a): load(R1)", "with power(D1.b): load(R2)")
# A row that feeds OL1, which is mounted on C1, when another row passes through C1.
MOUNT_TWO = three_lines(
    panel(
        'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
        'C1 = Contactor("C1").mount(OL1).spare("A1", "A2")\n'
        'CB1 = Breaker("CB1", poles=3)\n'
        'MTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(L1, L2, L3):\n"
        "    feed(C1.poles)\n"
        "    with wire(CB1): feed(OL1.poles)\n"
        "with power(OL1.poles): load(MTR1)",
    )
)
# Each text, and the pin that the finding names.
JOINED = {
    "changeover feeds": (
        pair(CR, "feed(CR1.contact.no)", "feed(CR1.contact.nc)", *SIDES),
        "CR1:11",
    ),
    "changeover feed and header": (
        pair(CR, "feed(CR1.contact.no)", "with wire(CR1.contact.nc): load(R2)", SIDES[0]),
        "CR1:11",
    ),
    "shared pin": (pair(SH, "feed(D1.a)", "feed(D1.b)", *AB), "D1:1"),
    "shared pin and header": (
        pair(SH, "feed(D1.a)", "with wire(D1.b): load(R2)", AB[0]),
        "D1:1",
    ),
    "jumper": (pair(TI, "feed(D1.a)", "feed(D1.b)", *AB), "D1:1"),
    "jumper and header": (
        pair(TI, "feed(D1.b)", "with wire(D1.a): load(R1)", AB[1]),
        "D1:1",
    ),
    "jumper to a coil": (
        pair(
            'D1 = TiedCoil("D1").pin(Return, N1)',
            "feed(D1.a)",
            "load(D1.coil)",
            AB[0],
            "with power(D1.a): load(R2)",
        ),
        "D1:3",
    ),
    "mounted": (MOUNT_TWO, "OL1:1L1"),
    "two headers": (
        pair(CR, "with wire(CR1.contact.no): load(R1)", "with wire(CR1.contact.nc): load(R2)"),
        "CR1:11",
    ),
    # LS2 goes through D1.a to pin 2, which the jumper ties to pin 5. LS1 lands on pin 5.
    "through a part and a jumper": (
        pair(
            CH,
            "feed(D1.b)",
            "with wire(D1.a): load(R1)",
            "with power(D1.b): load(R2)",
        ),
        "D1:5",
    ),
    "two feeds, one through a jumper": (
        pair(
            CH,
            "feed(D1.b)",
            "feed(D1.a)",
            "with power(D1.a): load(R1)",
            "with power(D1.b): load(R2)",
        ),
        "D1:5",
    ),
    # No wire reaches pin 2, so the Joins alone would put LS2's circuit on LS1's point.
    "through a part and a Joins": (
        pair(
            'D1 = OutToIn("D1").spare("2")',
            "feed(D1.b)",
            "feed(D1.a)",
            "with power(D1.b):\n    load(R1)\n    load(R2)",
        ),
        "D1:5",
    ),
    # One mistake, one finding: the two rails are not a second one.
    "two rails": (
        types(
            panel(
                f"{SH}\n{R1}\n{R2}",
                "with power(P): feed(D1.a)\nwith power(N2): feed(D1.b)\n" + "\n".join(AB),
            )
        ),
        "D1:1",
    ),
    # P reaches the common straight and through LS1, and LS1 is not bypassed as well.
    "one rail, straight and through a switch": (
        types(
            panel(
                f"{CR}\n{LS1}\n{R1}\n{R2}",
                "with power(P):\n    feed(CR1.contact.no)\n"
                "    with wire(LS1.no): feed(CR1.contact.nc)\n" + "\n".join(SIDES),
            )
        ),
        "CR1:11",
    ),
    "numbers": (
        pair(CR, "feed(CR1.contact.no)", "feed(CR1.contact.nc)", *SIDES)
        .replace("wire(LS1.no)", 'wire(LS1.no("7"))')
        .replace("wire(LS2.no)", 'wire(LS2.no("7"))'),
        "CR1:11",
    ),
}
# The rows bring the same point, so there is nothing to report.
ONE_POINT = {
    "changeover feeds": pair(CR, "feed(CR1.contact.no)", "feed(CR1.contact.nc)", *SIDES, one=True),
    "changeover feed and header": pair(
        CR, "feed(CR1.contact.no)", "with wire(CR1.contact.nc): load(R2)", SIDES[0], one=True
    ),
    "shared pin": pair(SH, "feed(D1.a)", "feed(D1.b)", *AB, one=True),
    "shared pin and header": pair(SH, "feed(D1.a)", "with wire(D1.b): load(R2)", AB[0], one=True),
    "jumper": pair(TI, "feed(D1.a)", "feed(D1.b)", *AB, one=True),
    "two headers": pair(
        CR, "with wire(CR1.contact.no): load(R1)", "with wire(CR1.contact.nc): load(R2)", one=True
    ),
    # LS1 and LS2 meet at the coil, which is tied to D1:3. Both then feed E1.
    "rows that already meet at a coil": types(
        panel(
            f'D1 = TiedCoil("D1").pin(Return, N1)\nE1 = Shared("E1")\n{LS1}\n{LS2}\n{R1}\n'
            f"{R2}\n{R1.replace('R1', 'R3')}",
            "with power(P):\n"
            "    with wire(LS1.no):\n        load(D1.coil)\n        feed(D1.a)\n        feed(E1.a)\n"
            "    with wire(LS2.no):\n        load(D1.coil)\n        feed(E1.b)\n"
            "with power(D1.a): load(R1)\nwith power(E1.a): load(R2)\nwith power(E1.b): load(R3)",
        )
    ),
    # The device joins its two outputs, so they are one circuit.
    "outputs joined inside": types(
        panel(
            f'D1 = Outputs("D1")\nE1 = Shared("E1")\n{LS1}\n{LS2}\n{R1}\n{R2}',
            "with power(P):\n"
            "    with wire(LS1.no, D1.a): feed(E1.a)\n"
            "    with wire(LS2.no, D1.b): feed(E1.b)\n"
            "with power(E1.a): load(R1)\nwith power(E1.b): load(R2)",
        )
    ),
}
# LS1 brings X to V1, and LS2 brings Y to it. R1's .pin() says that X and Y are one point.
WRONG_PIN = panel(
    f'PLC1 = C0_10DD2E_D("PLC1")\n{LS1}\n{LS2}\n{R1}\n{R2}\n{R3}',
    "with power(P):\n"
    "    with wire(LS1.no) as X:\n        load(R1)\n        feed(PLC1.y[1])\n"
    "    with wire(LS2.no) as Y: feed(PLC1.y[2])\n"
    "with power(PLC1.y[1]): load(R2)\nwith power(PLC1.y[2]): load(R3)",
    'R1.pin("A1", Y)\n',
).replace("MAIN = ", "from ferrule.hardware.automationdirect import *\nMAIN = ", 1)
# Drawings that have a finding of another kind, and no rows-joined.
OTHER_JOINS = {
    "joined line pins": (pair(JO, "feed(D1.a)", "feed(D1.b)", *AB), "linked-apart"),
    "bridged pole": (
        types(
            panel(
                f'D1 = Bridged("D1")\n{R1}',
                "with power(P): feed(D1.a)\nwith power(D1.a): load(R1)",
            )
        ),
        "bypassed",
    ),
    "bridged pole, joined": (
        types(
            panel(
                f'D1 = Bridged("D1")\n{LS1}\n{LS2}\n{R1}',
                "with power(P):\n    with wire(LS1.no): feed(D1.a)\n    with wire(LS2.no): load(R1)\n"
                "with power(D1.a): load(R1)",
            )
        ),
        "bypassed",
    ),
    "two feeds of one side": (TWO_FEEDS, "contact-twice"),
    "two headers on one side": (
        panel(
            f"{FU1}\n{LS1}\n{LS2}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no, FU1): load(R1)\n    with wire(LS2.no, FU1): load(R2)",
        ),
        "contact-twice",
    ),
}
# The two poles and the jumper lead from D1:1 back to D1:1. LS1 is the only circuit there.
RING = types(
    panel(
        f'D1 = Ring("D1").spare("3")\n{LS1}\n{R1}',
        "with power(P):\n    with wire(LS1.no): feed(D1.c)\nwith power(D1.c): load(R1)",
    )
)
# A jumper ties the line side of D1.a to D1's own source, and LS1 lands there.
TO_SOURCE = types(
    panel(
        f'D1 = FromSource("D1")\n{LS1}\n{R1}',
        "with power(P):\n    with wire(LS1.no): feed(D1.a)\nwith power(D1.a): load(R1)",
    )
)


@pytest.mark.parametrize(("text", "pin"), list(JOINED.values()), ids=list(JOINED))
def test_rows_with_two_points_on_one_line_side(tmp_path: Path, text: str, pin: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    # One mistake makes one finding.
    assert [f.code for f in built.findings] == ["rows-joined"]
    joined = built.findings[0]
    assert joined.level == "error"
    # The message names two supplies, and two circuits of one supply have no name.
    points = "N2 and P" if text == JOINED["two rails"][0] else "different points"
    assert joined.problem == f"These lines come from {points}, and {pin} would connect them."
    assert joined.hint == (
        "start these lines from one point, or use a part with a line side of its own"
    )
    lines = [f.where.line for f in joined.frames]
    assert len(lines) == 2
    assert lines == sorted(lines)


def test_the_rows_that_would_join_are_left_out(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, JOINED["changeover feeds"][0], "panel.py")
    assert ends(built, "CR1:11") == []
    assert ends(built, "LS1:14") == []
    assert ends(built, "LS2:14") == []
    # The rows that start from the part stand.
    assert [e[0] for e in ends(built, "CR1:14")] == ["R1:A1"]


def test_a_row_that_is_already_there_stands(tmp_path: Path) -> None:
    # LS2's load() places the coil, and LS1's feed() lands on a pin that the coil is tied to.
    _, built = build_text(tmp_path, JOINED["jumper to a coil"][0], "panel.py")
    assert point_of(built, "D1:A1") == point_of(built, "LS2:14") is not None
    assert ends(built, "LS1:14") == []


def test_a_wrong_pin_does_not_make_two_rows_one_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, WRONG_PIN, "panel.py")
    errors = [f.code for f in built.findings if f.code != "unconnected-pin"]
    assert sorted(errors) == ["pin-two-points", "rows-joined"]
    assert point_of(built, "R1:A1") == point_of(built, "LS1:14")
    assert "LS2:14" not in [
        str(pin) for p in built.points if "R1:A1" in printed(p.pins) for pin in p.pins
    ]


# Two rows end at one coil in these drawings, also in the one that follows the hints.
ENDS_MEET = {"bridged pole, joined", "jumpered load pins, none started"}


@pytest.mark.parametrize("name", OTHER_JOINS)
def test_another_finding_covers_the_rows(tmp_path: Path, name: str) -> None:
    text, code = OTHER_JOINS[name]
    _, built = build_text(tmp_path, text, "panel.py")
    more = ["ends-meet"] if name in ENDS_MEET else []
    assert sorted(f.code for f in built.findings) == sorted([code, *more])


def test_poles_in_a_ring_bring_no_second_circuit(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, RING, "panel.py")
    assert "rows-joined" not in [f.code for f in built.findings]
    assert point_of(built, "D1:1") == point_of(built, "LS1:14")


def test_a_third_row_beside_a_part_used_twice_has_its_own_finding(tmp_path: Path) -> None:
    text = types(
        panel(
            f"{SH}\n{LS1}\n{LS2}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no) as X: ...\n    with wire(LS2.no): feed(D1.a)\n"
            "with power(X):\n    feed(D1.a)\n    feed(D1.b)\n" + "\n".join(AB),
        )
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert sorted(f.code for f in built.findings) == ["contact-twice", "rows-joined"]


def test_a_row_that_meets_a_source_inside_the_device(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TO_SOURCE, "panel.py")
    line = TO_SOURCE[: TO_SOURCE.index("feed(D1.a)")].count("\n") + 1
    finding = found(built.findings, "rows-joined", path, line)
    assert codes(built) == [("rows-joined", line)]
    assert len(finding.frames) == 1
    assert finding.problem == (
        "This row comes from another point than D1:+, and D1:1 would connect them."
    )


@pytest.mark.parametrize("text", list(ONE_POINT.values()), ids=list(ONE_POINT))
def test_rows_that_bring_one_point_to_one_line_side(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings if f.level == "error"] == []


@pytest.mark.parametrize("one", [True, False], ids=["one rail", "two switches"])
def test_plc_outputs_that_share_a_supply_terminal(tmp_path: Path, one: bool) -> None:
    text = pair(
        'PLC1 = C0_10DD2E_D("PLC1")',
        "feed(PLC1.y[1])",
        "feed(PLC1.y[2])",
        "with power(PLC1.y[1]): load(R1)",
        "with power(PLC1.y[2]): load(R2)",
        one=one,
    ).replace("MAIN = ", "from ferrule.hardware.automationdirect import *\nMAIN = ", 1)
    _, built = build_text(tmp_path, text, "panel.py")
    joined = [f.problem for f in built.findings if f.code == "rows-joined"]
    expected = (
        [] if one else ["These lines come from different points, and PLC1:V1 would connect them."]
    )
    assert joined == expected


def test_a_named_point_and_its_source_are_one_point(tmp_path: Path) -> None:
    text = panel(
        f"{CR}\n{LS1}\n{R1}\n{R2}",
        "with power(P):\n    with wire(LS1.no) as X:\n        feed(CR1.contact.no)\n"
        "with power(X): feed(CR1.contact.nc)\n" + "\n".join(SIDES),
    )
    _, built = build_text(tmp_path, TYPES + text.split("\n", 2)[2], "panel.py")
    assert "rows-joined" not in [f.code for f in built.findings]


def test_two_feeds_of_one_side_have_one_kind_of_finding(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_FEEDS, "panel.py")
    assert "rows-joined" not in [f.code for f in built.findings]


# ── rings ───────────────────────────────────────────────────────────────

FU3 = FU1.replace("FU1", "FU3")
# Each text, and the number of not-fed findings in it.
RINGS = {
    "ring of three": (
        panel(
            f"{FU1}\n{FU2}\n{FU3}\n{R1}",
            "with power(FU1):\n    feed(FU2)\n    load(R1)\n"
            "with power(FU2): feed(FU3)\nwith power(FU3): feed(FU1)",
        ),
        1,
    ),
    "ring with a part after it": (
        panel(
            f"{FU1}\n{FU2}\n{FU3}\n{R1}",
            "with power(FU1):\n    feed(FU2)\n    feed(FU3)\n"
            "with power(FU2): feed(FU1)\nwith power(FU3): load(R1)",
        ),
        1,
    ),
    "two rings": (
        panel(
            f'{FU1}\n{FU2}\n{FU3}\nFU4 = Fuse("FU4")\n{R1}\n{R2}',
            "with power(FU1):\n    feed(FU2)\n    load(R1)\nwith power(FU2): feed(FU1)\n"
            "with power(FU3):\n    feed(FU4)\n    load(R2)\nwith power(FU4): feed(FU3)",
        ),
        2,
    ),
    "ring of three poles": (
        three_lines(
            panel(
                'CB1 = Breaker("CB1", poles=3)\nCB2 = Breaker("CB2", poles=3)\n'
                'MTR1 = Motor("MTR1").pin(Earth, PE)',
                "with power(CB1):\n    feed(CB2)\n    load(MTR1)\nwith power(CB2): feed(CB1)",
            )
        ),
        1,
    ),
}
# LS2 reaches R1 beside FU1, and it does not feed FU1.
BACKFED = panel(
    f"{FU1}\n{LS1}\n{LS2}\n{R1}",
    "with power(FU1):\n    with wire(LS1.no) as X: ...\n"
    "with power(P):\n    with wire(LS2.no) as Y: ...\n"
    "with power(X): feed(FU1)\n"
    "with power(FU1): load(R1)\n"
    "with power(Y): load(R1)",
)


@pytest.mark.parametrize(("text", "count"), list(RINGS.values()), ids=list(RINGS))
def test_a_ring_of_fed_parts_is_one_finding(tmp_path: Path, text: str, count: int) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings].count("not-fed") == count


def test_a_source_beside_a_ring_does_not_feed_it(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, BACKFED, "panel.py")
    finding = found(built.findings, "not-fed", path, 11)
    assert caret_text(finding) == "FU1"


def test_the_not_fed_hint_ends_the_header_at_the_part(tmp_path: Path) -> None:
    text = panel(
        f"{FU1}\n{LS1}\n{R1}\n{R2}",
        "with power(P):\n    with wire(FU1, LS1.no): load(R1)\nwith power(FU1): load(R2)",
    )
    path, built = build_text(tmp_path, text, "panel.py")
    assert found(built.findings, "not-fed", path, 13).hint == (
        "end the wire header at FU1, name that point with `as NAME`, and start from power(NAME)"
    )


# A feed between two headers has one hint in any order of the rows.
def test_the_contact_twice_hint_does_not_depend_on_the_rows(tmp_path: Path) -> None:
    rows = ["feed(FU1)", "with wire(FU1): load(R1)"]
    hints = set()
    for first, second in (rows, rows[::-1]):
        text = panel(
            f"{FU1}\n{R1}\n{R2}",
            f"with power(P):\n    {first}\n    {second}\nwith power(FU1): load(R2)",
        )
        _, built = build_text(tmp_path, text, "panel.py")
        hints |= {f.hint for f in built.findings if f.code == "contact-twice"}
    assert len(hints) == 1


# ── the hints of not-started and not-fed ─────────────────────────────────

LOAD_TYPES = """\
from ferrule.device import Device
from ferrule.parts import Jumper, Pin, Through


@dataclass(kw_only=True)
class SharedLoad(Device):
    a = Through("1", Pin("3", wires=3))
    b = Through("2", "3")


@dataclass(kw_only=True)
class TiedLoad(Device):
    a = Through("1", "2")
    b = Through("3", Pin("4", wires=3))
    link = Jumper("2", "4")


"""


def load_types(device: str, powers: str) -> str:
    """Return a file where LS1 feeds D1.a and LS2 feeds D1.b, with *powers* after them."""
    text = types(
        panel(
            f"{device}\n{LS1}\n{LS2}\n{R1}\n{R2}",
            "with power(P):\n    with wire(LS1.no): feed(D1.a)\n    with wire(LS2.no): feed(D1.b)\n"
            + powers
            + "\n    load(R1)\n    load(R2)",
        )
    )
    return text.replace("MAIN = ", LOAD_TYPES + "MAIN = ", 1)


def starter(sheet: str, option: str = "", lines: str = "L1, L2, L3") -> str:
    """Return a file where a feed lands on C1, which has OL1 mounted on it, and then *sheet*."""
    return three_lines(
        panel(
            'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
            f'C1 = Contactor("C1"{option}).mount(OL1).spare("A1", "A2")\n{MTR}\n{XFMR}',
            f"with power({lines}): feed(C1.poles)\n{sheet}",
        )
    )


MTR = 'MTR1 = Motor("MTR1").pin(Earth, PE)'
XFMR = 'T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")'
STRAY = "with power(L1, L2, L3): load(MTR1)"
STRAY2 = "with power(L1, L2): load(T1)"
C1_HINT = (
    "start a row from it with power(C1.poles), and pass through OL1.poles in a wire() header, or "
    "declare OL1.spare({pins}) if its load side is left open"
)
# Each text, the hints of its not-started findings, and the rows that follow the power() hint.
# Nothing else is wrong in a text.
STARTS = {
    "mounted": (
        starter(f"{STRAY}\n{STRAY2}"),
        [C1_HINT.format(pins='"2T1", "4T2", "6T3"')],
        "    with power(C1.poles):\n        with wire(OL1.poles): load(MTR2)\n",
        'MTR2 = Motor("MTR2").pin(Earth, PE)',
    ),
    "single phase": (
        starter(f"{STRAY}\n{STRAY2}", ", single_phase=True", "L1, L2"),
        [C1_HINT.format(pins='"2T1", "6T3"')],
        "    with power(C1.poles):\n        with wire(OL1.poles): load(T2)\n",
        XFMR.replace("T1", "T2"),
    ),
    "shared load pin": (
        load_types('D1 = SharedLoad("D1")', "with power(D1.a):"),
        ["start a row from it with power(D1.b)"],
        "    with power(D1.b): load(R3)\n",
        R1.replace("R1", "R3"),
    ),
    "shared load pin, none started": (
        load_types('D1 = SharedLoad("D1")', "with power(P):"),
        [
            f'start a row from it with power(D1.{part}), or declare D1.spare("3") if its load '
            "side is left open"
            for part in ("a", "b")
        ],
        "    with power(D1.a): load(R3)\n    with power(D1.b): load(R3)\n",
        R1.replace("R1", "R3"),
    ),
    "jumpered load pins": (
        load_types('D1 = TiedLoad("D1")', "with power(D1.a):"),
        ["start a row from it with power(D1.b)"],
        "    with power(D1.b): load(R3)\n",
        R1.replace("R1", "R3"),
    ),
    "jumpered load pins, none started": (
        load_types('D1 = TiedLoad("D1")', "with power(P):"),
        ["start a row from it with power(D1.a)", "start a row from it with power(D1.b)"],
        "    with power(D1.a): load(R3)\n    with power(D1.b): load(R3)\n",
        R1.replace("R1", "R3"),
    ),
    "poles partly spare": (
        three_lines(
            panel(
                'C1 = Contactor("C1").spare("A1", "A2", "2T1")',
                "with power(L1, L2, L3): feed(C1.poles)",
            )
        ),
        [
            'start a row from it with power(C1.poles), or declare C1.spare("4T2", "6T3") if its '
            "load side is left open"
        ],
        None,
        "",
    ),
}
MOUNTED_START = starter(f"with power(OL1.poles): load(MTR1)\n{STRAY2}")


@pytest.mark.parametrize("name", STARTS)
def test_following_a_not_started_hint_builds_clean(tmp_path: Path, name: str) -> None:
    text, hints, rows, device = STARTS[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["not-started"] * len(hints)
    assert [f.hint for f in built.findings] == hints
    if rows is not None:
        more = f'with MAIN:\n    {device}\nwith Sheet("T"):\n{rows}'
        _, started = build_text(tmp_path, text + more, "started.py")
        meet = ["ends-meet"] if name in ENDS_MEET else []
        assert [f.code for f in without_ratings(started.findings)] == meet
    declared = {m[1] for m in (re.search(r"declare (.*) if", hint) for hint in hints) if m}
    if declared:
        _, opened = build_text(tmp_path, text + "\n".join(sorted(declared)) + "\n", "open.py")
        assert opened.findings == []


def test_power_on_a_part_mounted_on_a_fed_part(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, MOUNTED_START, "panel.py")
    assert [f.code for f in built.findings] == ["not-fed"]
    finding = built.findings[0]
    assert finding.hint == (
        "start from C1.poles, and pass through OL1.poles: with power(C1.poles), "
        "wire(OL1.poles): ..."
    )
    fixed = MOUNTED_START.replace(
        "power(OL1.poles): load(MTR1)",
        "power(C1.poles):\n        with wire(OL1.poles): load(MTR1)",
    )
    _, started = build_text(tmp_path, fixed, "started.py")
    assert without_ratings(started.findings) == []


@pytest.mark.parametrize("name", ["other side only", "other side only, NC fed"])
def test_following_a_hint_to_feed_the_other_side_builds_clean(tmp_path: Path, name: str) -> None:
    text, _, hint = NOT_STARTED[name]
    wrong = re.search(r"feed\(.*?\)", text)
    assert wrong is not None
    _, built = build_text(tmp_path, text.replace(wrong[0], hint.removeprefix("write ")), "panel.py")
    assert built.findings == []


# ── rows on one source line ─────────────────────────────────────────────

FU12 = f"{FU1}\n{FU2}"
LS3 = LS1.replace("LS1", "LS3")
SW3 = f"{LS1}\n{LS2}\n{LS3}\n{R1}\n{R2}"
PLC2 = 'PLC1 = C0_10DD2E_D("PLC1")'
# The rows in a loop, and the same rows written out. Each has `{rows}` in its panel.
LOOPS: dict[str, tuple[str, str, str]] = {
    "headers on one terminal": (
        f"{PLC2}\n{LS1}\n{LS2}\n{R1}\n{R2}",
        "with power(P):\n    for sw, y, r in ((LS1, 1, R1), (LS2, 2, R2)):\n"
        "        with wire(sw.no, PLC1.y[y]): load(r)",
        "with power(P):\n    with wire(LS1.no, PLC1.y[1]): load(R1)\n"
        "    with wire(LS2.no, PLC1.y[2]): load(R2)",
    ),
    "two places": (
        f'E1 = Shared("E1")\nE2 = Shared("E2")\n{LS1}\n{LS2}\n{R1}\n{R2}',
        "with power(P):\n    with wire(LS1.no) as X: ...\n    with wire(LS2.no) as Y: ...\n"
        "for e, r in ((E1, R1), (E2, R2)):\n"
        "    with power(X): feed(e.a)\n    with power(Y): feed(e.b)\n"
        "    with power(e.a): load(r)\n    with power(e.b): load(r)",
        "with power(P):\n    with wire(LS1.no) as X: ...\n    with wire(LS2.no) as Y: ...\n"
        "with power(X): feed(E1.a)\nwith power(Y): feed(E1.b)\n"
        "with power(E1.a): load(R1)\nwith power(E1.b): load(R1)\n"
        "with power(X): feed(E2.a)\nwith power(Y): feed(E2.b)\n"
        "with power(E2.a): load(R2)\nwith power(E2.b): load(R2)",
    ),
    "one feed line for both rows": (
        f"{SH}\n{LS1}\n{LS2}\n{R1}\n{R2}",
        "with power(P):\n    for sw, part in ((LS1, D1.a), (LS2, D1.b)):\n"
        "        with wire(sw.no): feed(part)\n" + "\n".join(AB),
        "with power(P):\n    with wire(LS1.no): feed(D1.a)\n    with wire(LS2.no): feed(D1.b)\n"
        + "\n".join(AB),
    ),
    "not started": (
        FU12,
        "with power(P):\n    for fu in (FU1, FU2): feed(fu)",
        "with power(P):\n    feed(FU1)\n    feed(FU2)",
    ),
    "not fed": (
        f"{FU12}\n{R1}\n{R2}",
        "for fu, r in ((FU1, R1), (FU2, R2)):\n    with power(fu): load(r)",
        "with power(FU1): load(R1)\nwith power(FU2): load(R2)",
    ),
    "ring": (
        FU12,
        "for a, b in ((FU1, FU2), (FU2, FU1)):\n    with power(a): feed(b)",
        "with power(FU1): feed(FU2)\nwith power(FU2): feed(FU1)",
    ),
    "And in two circuits": (
        SW3,
        "with power(P):\n    G = And(LS1.no, LS2.no)\n    with wire(G): load(R1)\n"
        "    with wire(LS3.no, G): load(R2)",
        "with power(P):\n    with wire(LS1.no, LS2.no): load(R1)\n    with wire(LS3.no, LS1.no, LS2.no): load(R2)",
    ),
    "And in one circuit": (
        SW3,
        "with power(P):\n    G = And(LS1.no, LS2.no)\n    with wire(G): load(R1)\n"
        "    with wire(G): load(R2)",
        "with power(P):\n    with wire(LS1.no, LS2.no): load(R1)\n    with wire(LS1.no, LS2.no): load(R2)",
    ),
    "Or in two circuits": (
        SW3,
        "with power(P):\n    G = Or(LS1.no, LS2.no)\n    with wire(G): load(R1)\n"
        "    with wire(LS3.no, G): load(R2)",
        "with power(P):\n    with wire(Or(LS1.no, LS2.no)): load(R1)\n"
        "    with wire(LS3.no, Or(LS1.no, LS2.no)): load(R2)",
    ),
    "And inside an Or": (
        SW3,
        "with power(P):\n    G = And(LS1.no, LS2.no)\n    with wire(Or(G, LS3.no)): load(R1)\n"
        "    with wire(G): load(R2)",
        "with power(P):\n    with wire(Or(And(LS1.no, LS2.no), LS3.no)): load(R1)\n"
        "    with wire(LS1.no, LS2.no): load(R2)",
    ),
    "nested And and Or twice": (
        SW3,
        "with power(P):\n    G = Or(And(LS1.no, Or(LS2.no, LS3.no)))\n    with wire(G): load(R1)\n"
        "    with wire(G): load(R2)",
        "with power(P):\n    with wire(Or(And(LS1.no, Or(LS2.no, LS3.no)))): load(R1)\n"
        "    with wire(Or(And(LS1.no, Or(LS2.no, LS3.no)))): load(R2)",
    ),
    "And twice in one header": (
        SW3,
        "with power(P):\n    G = And(LS1.no)\n    with wire(G, G): load(R1)",
        "with power(P):\n    with wire(LS1.no, LS1.no): load(R1)",
    ),
    "And twice beside another row": (
        f"{SH}\n{SW3}",
        "with power(P):\n    G = And(D1.a)\n    with wire(LS1.no, G): load(R1)\n"
        "    with wire(LS2.no, G): load(R1)\n    with wire(LS3.no, D1.b): load(R2)",
        "with power(P):\n    with wire(LS1.no, D1.a): load(R1)\n    with wire(LS2.no, D1.a): load(R1)\n"
        "    with wire(LS3.no, D1.b): load(R2)",
    ),
    "one wire block twice": (
        SW3,
        "with power(P):\n    w = wire(LS1.no)\n    with w: load(R1)\n    with w: load(R2)",
        "with power(P):\n    with wire(LS1.no): load(R1)\n    with wire(LS1.no): load(R2)",
    ),
    "helper function": (
        f"{SH}\n{SW3}",
        "def row(sw, part):\n    with wire(sw.no): feed(part)\n\n"
        "with power(P):\n    row(LS1, D1.a)\n    row(LS2, D1.b)\n" + "\n".join(AB),
        "with power(P):\n    with wire(LS1.no): feed(D1.a)\n    with wire(LS2.no): feed(D1.b)\n"
        + "\n".join(AB),
    ),
    "helper function that takes an And": (
        SW3,
        "def row(gate, coil):\n    with wire(gate): load(coil)\n\n"
        "with power(P):\n    G = And(LS1.no, LS2.no)\n    row(G, R1)\n    row(And(LS3.no, G), R2)",
        "with power(P):\n    with wire(LS1.no, LS2.no): load(R1)\n    with wire(LS3.no, LS1.no, LS2.no): load(R2)",
    ),
    "used twice": (
        f"{FU1}\n{LS1}\n{LS2}\n{R1}",
        "with power(P):\n    for sw in (LS1, LS2):\n        with wire(sw.no): feed(FU1)\n"
        "with power(FU1): load(R1)",
        "with power(P):\n    with wire(LS1.no): feed(FU1)\n    with wire(LS2.no): feed(FU1)\n"
        "with power(FU1): load(R1)",
    ),
}


def loop_text(devices: str, rows: str) -> str:
    """Return a file with *rows*, the types of `TYPES` and the CLICK PLC."""
    return types(panel(devices, rows)).replace(
        "MAIN = ", "from ferrule.hardware.automationdirect import *\nMAIN = ", 1
    )


@pytest.mark.parametrize(("devices", "loop", "out"), list(LOOPS.values()), ids=list(LOOPS))
def test_a_loop_has_the_findings_of_its_rows_written_out(
    tmp_path: Path, devices: str, loop: str, out: str
) -> None:
    said = []
    for name, rows in (("loop.py", loop), ("out.py", out)):
        _, built = build_text(tmp_path, loop_text(devices, rows), name)
        findings = [f for f in built.findings if not f.code.startswith("unconnected")]
        assert findings
        said.append(sorted((f.code, f.problem, f.hint, len(f.frames)) for f in findings))
    assert said[0] == said[1]


def test_an_and_in_two_rows_of_one_circuit_is_used_twice(tmp_path: Path) -> None:
    devices, loop, _ = LOOPS["And in one circuit"]
    _, built = build_text(tmp_path, loop_text(devices, loop), "panel.py")
    codes = [f.code for f in built.findings if not f.code.startswith(("unconnected", "device"))]
    assert codes == ["contact-twice", "contact-twice"]


@pytest.mark.parametrize("parts", ["a, b", "b, c"])
def test_rows_that_meet_beside_a_bridged_pole(tmp_path: Path, parts: str) -> None:
    one, two = parts.split(", ")
    bridged = """\
@dataclass(kw_only=True)
class Fan(Device):
    a = Through("1", "2")
    b = Through("1", "3")
    c = Through("1", "4")
    link = Jumper("1", "2")


"""
    rows = (
        f"with power(P):\n    with wire(LS1.no): feed(D1.{one})\n"
        f"    with wire(LS2.no): feed(D1.{two})\n"
        f"with power(D1.{one}): load(R1)\nwith power(D1.{two}): load(R2)"
    )
    text = types(panel(f'D1 = Fan("D1")\n{LS1}\n{LS2}\n{R1}\n{R2}', rows))
    codes = []
    for name, types_text in (
        ("bridged.py", bridged),
        ("open.py", bridged.replace('    link = Jumper("1", "2")\n', "")),
    ):
        _, built = build_text(tmp_path, text.replace("MAIN = ", types_text + "MAIN = ", 1), name)
        codes.append({f.code for f in built.findings} - {"unconnected-pin"})
    # The rows also meet without the jumper, so each mistake has a finding.
    assert codes == [{"bypassed", "rows-joined"}, {"rows-joined"}]


MOTORS = f"{MTR}\n{MTR.replace('MTR1', 'MTR2')}"
TWO_MOTORS = (
    'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
    f'C1 = Contactor("C1").mount(OL1).spare("A1", "A2")\n{MOTORS}'
)


def test_power_on_a_mounted_part_that_a_row_passes_through(tmp_path: Path) -> None:
    rows = (
        "with power(L1, L2, L3): feed(C1.poles)\n"
        "with power(C1.poles):\n    with wire(OL1.poles): load(MTR1)\n"
        "with power(OL1.poles): load(MTR2)"
    )
    _, built = build_text(tmp_path, three_lines(panel(TWO_MOTORS, rows)), "panel.py")
    assert [f.code for f in built.findings] == ["not-fed"]
    assert built.findings[0].hint == (
        "end the wire header at OL1.poles, name that point with `as NAME`, and start from "
        "power(NAME)"
    )
    fixed = rows.replace("wire(OL1.poles): load(MTR1)", "wire(OL1.poles) as X: load(MTR1)")
    fixed = fixed.replace("power(OL1.poles)", "power(X)")
    _, started = build_text(tmp_path, three_lines(panel(TWO_MOTORS, fixed)), "fixed.py")
    assert without_ratings(started.findings) == []


def test_two_powers_on_one_mounted_part(tmp_path: Path) -> None:
    rows = (
        "with power(L1, L2, L3): feed(C1.poles)\n"
        "with power(OL1.poles): load(MTR1)\nwith power(OL1.poles): load(MTR2)"
    )
    _, built = build_text(tmp_path, three_lines(panel(TWO_MOTORS, rows)), "panel.py")
    assert [f.code for f in built.findings] == ["not-fed", "not-fed"]
    assert {f.hint for f in built.findings} == {
        "pass through OL1.poles in one row and name its end: with power(C1.poles), "
        "wire(OL1.poles) as NAME: ..., and start each row from power(NAME)"
    }
    fixed = rows.replace("power(OL1.poles)", "power(X)").replace(
        "feed(C1.poles)\n",
        "feed(C1.poles)\nwith power(C1.poles):\n    with wire(OL1.poles) as X: ...\n",
    )
    _, started = build_text(tmp_path, three_lines(panel(TWO_MOTORS, fixed)), "fixed.py")
    assert without_ratings(started.findings) == []


def pinned(device: str, pins: tuple[str, ...], more: str = "") -> str:
    """Return a file where C1 is fed, and `.pin()` connects *pins* of *device* to named points."""
    points = {"2T1": "X", "4T2": "Y", "6T3": "Z"}
    switches = "\n".join(f'S{i} = LimitSwitch("S{i}")' for i in (1, 2, 3))
    rows = [
        f"with power(L{i}):\n    with wire(S{i}.no) as {x}: load(T{i})"
        for i, x in enumerate(points.values(), start=1)
    ]
    coils = "\n".join(
        f'T{i} = ControlRelay("T{i}").pin(Return, L1).spare("contact")' for i in (1, 2, 3)
    )
    text = three_lines(
        panel(
            'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
            'C1 = Contactor("C1").mount(OL1).spare("A1", "A2")\n' + f"{switches}\n{coils}",
            "\n".join([*rows, "with power(L1, L2, L3): feed(C1.poles)"]),
        )
    )
    return text + "".join(f'{device}.pin("{p}", {points[p]})\n' for p in pins) + more


@pytest.mark.parametrize("device", ["C1", "OL1"])
def test_pin_on_the_load_side_or_on_the_part_mounted_there(tmp_path: Path, device: str) -> None:
    _, every = build_text(tmp_path, pinned(device, ("2T1", "4T2", "6T3")), "every.py")
    codes = {f.code for f in every.findings}
    assert "not-started" not in codes
    _, one = build_text(tmp_path, pinned(device, ("2T1",)), "one.py")
    hints = [f.hint for f in one.findings if f.code == "not-started"]
    assert hints == [C1_HINT.format(pins='"4T2", "6T3"')]
    # A pin past the .pin() on C1 is open by itself, whatever the hint says.
    past = [f.frames[0].label for f in one.findings if f.code == "unconnected-pin"]
    assert past == (["OL1:2T1 is unconnected"] if device == "C1" else [])
    unused = 'OL1.spare("4T2", "6T3")\n'
    _, opened = build_text(tmp_path, pinned(device, ("2T1",), unused), "open.py")
    assert [f.code for f in opened.findings] == ["unconnected-pin"] * len(past)
