"""Contactors that feed one part, and the warning that they must not be on together."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_text, caret_text, steady
from test_feed import three_lines, wires
from test_resolve import reverse, shuffle
from test_ret import panel
from texts import without_ratings

import ferrule
from ferrule.built import BuiltProject

OL = 'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
MTR = 'MTR1 = Motor("MTR1").pin(Earth, PE)\n'
LS = "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in (1, 2, 3))
AUX = ', aux="NC"'
FORWARD = "with power(L1, L2, L3):\n    with wire(C1): feed(OL1.poles)\n"
REVERSE = "with power(L3, L2, L1):\n    with wire(C2): feed(OL1.poles)\n"
POWER = FORWARD + REVERSE
RUN = "with power(OL1.poles): load(MTR1)\n"
DIRECT = (POWER + RUN).replace(RUN, "").replace("feed(OL1.poles)", "load(MTR1)")
COILS = "with power(P, ret=N1):\n    with wire(LS1.no): load(C1)\n    with wire(LS2.no): load(C2)\n"
CROSSED = COILS.replace("LS1.no", "LS1.no, C2.aux.nc").replace("LS2.no", "LS2.no, C1.aux.nc")
NOT_BOTH = "Make sure that they cannot be on at the same time."


def drawing(
    rows: str, *, options: str = "", c1: str = "", c2: str = "", more: str = "", ol: str = OL
) -> str:
    """Return a file with the contactors C1 and C2, the overload OL1, the motor MTR1, and *rows*.

    *options* go on both contactors. *c1* and *c2* follow the declarations
    of C1 and C2, such as `.mount(OL1)`. *more* declares other devices.
    """
    devices = (
        ol
        + more
        + f'C1 = Contactor("C1"{options}){c1}\nC2 = Contactor("C2"{options}){c2}\n'
        + MTR
        + LS
    )
    spare = "".join(f"LS{n}.spare()\n" for n in (1, 2, 3) if f"LS{n}" not in rows)
    return three_lines(panel(devices, rows, spare))


def build(tmp_path: Path, text: str) -> BuiltProject:
    return build_text(tmp_path, text, "panel.py")[1]


def warned(built: BuiltProject) -> list[str]:
    """Return the problem of each contactors-both-on warning, without its second sentence."""
    found = [f for f in built.findings if f.code == "contactors-both-on"]
    assert all(f.level == "warning" and f.problem.endswith(NOT_BOTH) for f in found)
    return [f.problem.removesuffix(NOT_BOTH).strip() for f in found]


def codes(built: BuiltProject) -> list[str]:
    return [f.code for f in without_ratings(built.findings)]


PAIR = "C1 and C2 feed the same point."
APPROVED = drawing(POWER + RUN + CROSSED, options=AUX)
MOUNTED = drawing(POWER + RUN + CROSSED, options=AUX, c1=".mount(OL1)")
BARE = drawing(POWER + RUN + COILS)


# ── the rows that land ──────────────────────────────────────────────────


def test_the_approved_drawing_is_clean(tmp_path: Path) -> None:
    built = build(tmp_path, APPROVED)
    # OL1 is on neither contactor here, so nothing asks for its trip contact.
    assert without_ratings(built.findings) == []
    links = {(a, b) for _, a, b in wires(built)}
    for pin, load in (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3")):
        assert {(f"C1:{load}", f"OL1:{pin}"), (f"C2:{load}", f"OL1:{pin}")} <= links
    assert ("L1", "C1:1L1") in links
    assert ("L1", "C2:5L3") in links


def test_the_overload_may_be_mounted_on_one_contactor(tmp_path: Path) -> None:
    built = build(tmp_path, MOUNTED)
    # The trip contact is unwired in this drawing, and OL1 guards the coil of its host.
    assert codes(built) == ["guard-not-in-series"]
    links = {(a, b) for _, a, b in wires(built)}
    # OL1's plug pins sit in C1's load terminals and carry no wire. The row from C2 to
    # OL1 lands on C1:2T1, and the wire list draws it to OL1:1L1 as the row does.
    assert ("C2:2T1", "C1:2T1") in links
    assert not [link for link in links if "OL1:1L1" in link]
    drawn = {tuple(map(str, w.drawn)) for w in built.wires if w.drawn}
    assert ("C2:2T1", "OL1:1L1") in drawn


C3 = 'C3 = Contactor("C3")\n'
THIRD = "with power(L1, L2, L3):\n    with wire(C3): feed(OL1.poles)\n"
THREE = drawing(
    POWER + THIRD + RUN + COILS + "with power(P, ret=N1):\n    with wire(LS3.no): load(C3)\n",
    more=C3,
)


def test_three_contactors_make_a_warning_for_each_pair(tmp_path: Path) -> None:
    built = build(tmp_path, THREE)
    assert built.errors == []
    assert sorted(warned(built)) == [
        PAIR,
        "C1 and C3 feed the same point.",
        "C2 and C3 feed the same point.",
    ]


def test_the_rows_may_start_from_fed_contactors(tmp_path: Path) -> None:
    rows = (POWER + RUN + CROSSED).replace("with wire(C1): feed(OL1.poles)", "feed(C1.poles)")
    text = drawing(rows + "with power(C1.poles): feed(OL1.poles)\n", options=AUX)
    built = build(tmp_path, text)
    assert without_ratings(built.findings) == []
    assert wires(built) == wires(build(tmp_path, APPROVED))


# ── at a terminal ───────────────────────────────────────────────────────

TB = 'TB = Strip("TB", T=Terminals(9, wires=5))\n'
BANKS = "".join(f'T{n} = Strip("T{n}", A=Bank(4), J=Comb(), B=Bank(4))\n' for n in (1, 2, 3))
OLS = "".join(f'OL{n} = Overload("OL{n}").spare("95", "96", "97", "98")\n' for n in (1, 2))
CBS = 'CB2, CB3 = Breaker("CB2", poles=3), Breaker("CB3", poles=3)\n'
TO_TB = POWER.replace("OL1.poles", "TB[1, 2, 3]") + "with power(TB[1, 2, 3]): load(MTR1)\n"
AFTER_OL = (
    POWER.replace("wire(C1)", "wire(C1, OL1.poles)")
    .replace("wire(C2)", "wire(C2, OL2.poles)")
    .replace("feed(OL1.poles)", "load(MTR1)")
)


def at_banks(first: str, second: str) -> str:
    """Return the rows of both contactors, on place *first* and place *second* of T1, T2 and T3."""
    places = [", ".join(f"T{n}{at}" for n in (1, 2, 3)) for at in (first, second)]
    return (
        FORWARD.replace("OL1.poles", f"({places[0]})")
        + REVERSE.replace("OL1.poles", f"({places[1]})")
        + f"with power({places[1]}): load(MTR1)\n"
    )


# Each drawing has two contactors that meet. The devices, the rows and what follows the sheet.
MEET = {
    "one terminal": (TB, TO_TB),
    "the header of a row": (
        TB,
        POWER.replace("wire(C1)", "wire(C1, TB[1, 2, 3])")
        .replace("wire(C2)", "wire(C2, TB[1, 2, 3])")
        .replace("feed(OL1.poles)", "load(MTR1)"),
    ),
    "terminals that a row joins": (
        TB,
        FORWARD.replace("OL1.poles", "TB[1, 2, 3]")
        + REVERSE.replace("OL1.poles", "TB[4, 5, 6]")
        + "with power(TB[4, 5, 6]): feed(TB[1, 2, 3])\nwith power(TB[1, 2, 3]): load(MTR1)\n",
    ),
    "one bank": (BANKS, at_banks(".A", ".A")),
    "two terminals of a bank": (BANKS, at_banks("[1]", "[2]")),
    "banks that a comb joins": (BANKS, at_banks(".A", ".B")),
    "an overload each": (
        TB + OLS,
        TO_TB.replace("(C1)", "(C1, OL1.poles)").replace("(C2)", "(C2, OL2.poles)"),
    ),
    "an overload each, at the motor": (OLS, AFTER_OL),
    "a breaker each": (
        TB + CBS,
        TO_TB.replace("(C1)", "(C1, CB2.poles)").replace("(C2)", "(C2, CB3.poles)"),
    ),
    "a breaker each, at the motor": (
        CBS,
        POWER.replace("wire(C1)", "wire(C1, CB2.poles)")
        .replace("wire(C2)", "wire(C2, CB3.poles)")
        .replace("feed(OL1.poles)", "load(MTR1)"),
    ),
    # One contactor also feeds a lamp. The lamp is then on with either contactor.
    "a lamp on one contactor": (
        TB + 'PL1 = PilotLight("PL1")\n',
        TO_TB.replace("(C1)", "(C1) as (A, B, C)") + "with power(A, ret=B): load(PL1)\n",
    ),
    "a core of a cable": (
        'FIELD = Location("Field")\nCBL1 = Cable("CBL1", cores=3, ends=(MAIN, FIELD))\n',
        TO_TB.replace("TB[", "CBL1["),
    ),
}


def meeting(name: str) -> str:
    """Return the drawing *name* of `MEET`, with the coils of both contactors."""
    devices, rows = MEET[name]
    if "Cable(" not in devices:
        return drawing(rows + COILS, ol=devices)
    return drawing(rows + COILS, ol="").replace("with MAIN:\n", devices + "with MAIN:\n", 1)


@pytest.mark.parametrize("name", MEET)
def test_two_contactors_that_meet_anywhere_get_only_the_warning(tmp_path: Path, name: str) -> None:
    path, built = build_text(tmp_path, meeting(name), "panel.py")
    assert built.errors == []
    assert warned(built) == [PAIR]
    # Each contactor has its three wires to the place, and the motor is on the same points.
    starts = {a.split(":")[0] for _, a, _ in wires(built)}
    assert {"C1", "C2"} <= starts
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        again = ferrule.build(other)
        assert again.errors == []
        assert warned(again) == [PAIR]
        assert at_strips(again) == at_strips(built)


def at_strips(built: BuiltProject) -> list[str]:
    """Return the wires as `unchained` does, with only the strip where a wire ends on T1, T2 or T3.

    The build picks the terminal of a bank in the order of the rows.
    """
    return sorted(re.sub(r"\b(T[123]):\S+", r"\1", wire) for wire in unchained(built))


# C1 and C2 each have an overload, and `single_phase=True` puts their second and third poles in
# series. Both feed one transformer from TB:1 and TB:2.
SINGLE = [
    f"with power({lines}), wire(C{n}, OL{n}): feed(TB[1, 2])\n"
    for n, lines in ((1, "L1, L2"), (2, "L2, L3"))
]


@pytest.mark.parametrize("step", [1, -1])
def test_two_contactors_with_poles_in_series_may_meet_at_a_terminal(
    tmp_path: Path, step: int
) -> None:
    t1 = 'T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")\n'
    text = drawing(
        "".join(SINGLE[::step]) + "with power(TB[1, 2]): load(T1)\n",
        options=", single_phase=True",
        c1=".mount(OL1)",
        c2=".mount(OL2)",
        ol=TB + OLS + t1,
    )
    built = build(tmp_path, text)
    assert "rows-joined" not in codes(built)
    assert warned(built) == [PAIR]


# Something other than the fed part is wired behind a contactor. The devices, the two rows, the
# part that they feed, and what follows its row.
LINE_SIDE = {
    "an overload each": (
        OLS + 'DS1 = Disconnect("DS1")\n',
        [
            FORWARD.replace("(C1): feed(OL1.poles)", "(C1, OL1.poles): feed(DS1.poles)"),
            REVERSE.replace("(C2): feed(OL1.poles)", "(C2, OL2.poles): feed(DS1.poles)"),
        ],
        "DS1",
        "",
    ),
    "a breaker behind one contactor": (
        OL + 'CB1 = Breaker("CB1", poles=3)\n',
        [FORWARD, REVERSE.replace("wire(C2)", "wire(C2, CB1)")],
        "OL1",
        "",
    ),
    "a lamp behind one contactor": (
        OL + 'PL1 = PilotLight("PL1")\n',
        [FORWARD.replace("wire(C1)", "wire(C1) as (A, B, C)"), REVERSE],
        "OL1",
        "with power(A, ret=B): load(PL1)\n",
    ),
    "a motor behind one contactor": (
        OL + MTR.replace("MTR1", "MTR2"),
        [FORWARD.replace("wire(C1)", "wire(C1) as (A, B, C)"), REVERSE],
        "OL1",
        "with power(A, B, C): load(MTR2)\n",
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", LINE_SIDE)
def test_two_contactors_may_feed_the_line_side_of_a_part(
    tmp_path: Path, name: str, step: int
) -> None:
    devices, legs, part, after = LINE_SIDE[name]
    rows = "".join(legs[::step]) + f"with power({part}.poles): load(MTR1)\n{after}"
    built = build(tmp_path, drawing(rows + COILS, ol=devices))
    assert built.errors == []
    assert warned(built) == [PAIR]
    # Each contactor has its three wires to the part.
    assert len([w for w in built.wires if str(w.end).startswith(f"{part}:")]) == 6


# Rows on TB[1, 2, 3] where something other than two contactors feeds a terminal.
NOT_CONTACTORS = {
    "a breaker beside a contactor": (TO_TB.replace("wire(C2)", "wire(CB1)"), "C2.spare()"),
    "a rail beside a contactor": (
        FORWARD.replace("OL1.poles", "TB[1, 2, 3]")
        + "with power(L3, L2, L1): feed(TB[1, 2, 3])\nwith power(TB[1, 2, 3]): load(MTR1)\n",
        "C2.spare()",
    ),
    "two poles of one contactor": (
        "with power(L1, L2, L3):\n    with wire(C1) as X:\n        feed(TB[1, 2, 3])\n"
        "with power(X): feed(TB[2, 3, 1])\nwith power(TB[1, 2, 3]): load(MTR1)\n",
        "C2.spare()",
    ),
    "a contactor that another one feeds": (
        "with power(L1, L2, L3):\n    with wire(C1) as X:\n        feed(TB[1, 2, 3])\n"
        "with power(X):\n    with wire(C2): feed(TB[1, 2, 3])\n"
        "with power(TB[1, 2, 3]): load(MTR1)\n",
        "",
    ),
    "a breaker beside two contactors": (
        TO_TB + "with power(L1, L2, L3):\n    with wire(CB1): feed(TB[1, 2, 3])\n",
        "",
    ),
}
K1 = 'K1 = ControlRelay("K1").spare("coil")\n'
# A part between TB[1] and the rail P, by its two pins. Each part is wired both ways round.
BESIDE = {
    "a fuse": ("FU1", "1", "2"),
    "a breaker": ("CB1", "1", "2"),
    "a contact": ("K1", "13", "14"),
}
BACK = {
    f"{name}, {way}": f'{tag}.pin("{a}", TB[1]).pin("{b}", P)'
    for name, (tag, one, two) in BESIDE.items()
    for way, a, b in (
        ("line side on the terminal", one, two),
        ("load side on the terminal", two, one),
    )
}


@pytest.mark.parametrize("name", BACK)
def test_a_part_that_a_pin_wires_from_another_supply_gets_a_warning(
    tmp_path: Path, name: str
) -> None:
    text = drawing(TO_TB, ol=TB + FU, more=K1) + f"{BACK[name]}\n"
    built = build(tmp_path, text)
    assert "rows-joined" not in codes(built)
    # The two contactors bring one supply, so P meets one other supply here.
    (met,) = [f for f in built.findings if f.code == "supplies-meet"]
    assert met.level == "warning"


def test_a_fuse_that_a_row_feeds_from_the_terminal_is_an_error(tmp_path: Path) -> None:
    rows = TO_TB + "with power(TB[1]): feed(FU1)\n"
    text = drawing(rows, ol=TB + FU) + 'FU1.pin("2", L3)\n'
    assert "rows-joined" in {f.code for f in build(tmp_path, text).errors}


def test_a_third_contactor_gets_the_warning(tmp_path: Path) -> None:
    text = drawing(TO_TB, ol=TB + FU, more=C3) + 'C3.pin("1L1", L3).pin("2T1", TB[1])\n'
    built = build(tmp_path, text)
    assert "rows-joined" not in codes(built)
    assert sorted(warned(built)) == [
        PAIR,
        "C1 and C3 feed the same point.",
        "C2 and C3 feed the same point.",
    ]


def test_a_third_contactor_that_a_pin_wires_backwards_is_an_error(tmp_path: Path) -> None:
    text = drawing(TO_TB, ol=TB + FU, more=C3) + 'C3.pin("2T1", L3).pin("1L1", TB[1])\n'
    assert "rows-joined" in codes(build(tmp_path, text))


def beside_contactors(
    tmp_path: Path, device: str, poles: str, two: bool, step: int
) -> BuiltProject:
    """Build a motor at terminals that C1, C2 when *two*, and the *poles* of *device* feed."""
    parts = ["C1", poles, *(["C2"] if two else [])]
    ways = [f"with power(L1, L2, L3), wire({part}): feed(TB[1, 2, 3])\n" for part in parts]
    rows = "".join(ways[::step]) + "with power(TB[1, 2, 3]): load(MTR1)\n"
    return build(tmp_path, drawing(rows, ol=TB, more=device) + ("" if two else "C2.spare()\n"))


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("two", [False, True], ids=["one", "two"])
def test_a_breaker_beside_contactors_is_an_error(tmp_path: Path, two: bool, step: int) -> None:
    device = 'CB2 = Breaker("CB2", poles=3)\n'
    built = beside_contactors(tmp_path, device, "CB2.poles", two, step)
    # The check for a part that keeps a motor live names all three lines, once for each contactor.
    assert codes(built).count("rows-joined") == (2 if two else 1)
    assert warned(built) == ([PAIR] if two else [])


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("two", [False, True], ids=["one", "two"])
def test_a_disconnect_may_bypass_contactors(tmp_path: Path, two: bool, step: int) -> None:
    built = beside_contactors(tmp_path, 'DS1 = Disconnect("DS1")\n', "DS1.poles", two, step)
    assert "rows-joined" not in codes(built)
    assert codes(built).count("paths-meet") == 3
    assert warned(built) == ([PAIR] if two else [])


# A lamp that is on with the motor, and with the button.
LAMP_ROWS = (
    "with power({0}, ret=L2), wire(PB1.contact[2].nc): load(H1)\n"
    "with power(L1, ret=L2), wire(PB1.contact[1]): load(H1)\n"
)
LAMP = 'H1 = PilotLight("H1")\nPB1 = Pushbutton("PB1", contacts="NO NC")\n'


@pytest.mark.parametrize("swapped", [False, True])
def test_a_push_to_test_lamp_behind_the_overload_changes_nothing(
    tmp_path: Path, swapped: bool
) -> None:
    parts = [POWER + RUN, LAMP_ROWS.format('OL1["2T1"]')]
    built = build(tmp_path, drawing("".join(parts[:: -1 if swapped else 1]), more=LAMP))
    assert not {"rows-joined", "contact-twice"} & set(codes(built))
    assert warned(built) == [PAIR]
    assert {("C1:2T1", "OL1:1L1"), ("C2:2T1", "OL1:1L1")} <= {(a, b) for _, a, b in wires(built)}


@pytest.mark.parametrize("swapped", [False, True])
def test_a_push_to_test_lamp_at_the_terminal_of_two_contactors_changes_nothing(
    tmp_path: Path, swapped: bool
) -> None:
    """The drawing of issue 420. PB1 never closes both contacts, so L1 never reaches TB:1 there."""
    parts = [TO_TB + COILS, LAMP_ROWS.format("TB[1]")]
    built = build(tmp_path, drawing("".join(parts[:: -1 if swapped else 1]), ol=TB, more=LAMP))
    assert built.errors == []
    # The two rows of the lamp have a finding of their own.
    assert sorted(codes(built)) == ["contactors-both-on", "ends-meet"]


@pytest.mark.parametrize("name", NOT_CONTACTORS)
def test_other_rows_at_the_terminal_of_a_contactor_stay_an_error(tmp_path: Path, name: str) -> None:
    rows, after = NOT_CONTACTORS[name]
    text = drawing(rows, ol=TB + FU) + f"{after}\n"
    code = "bypassed" if name == "a rail beside a contactor" else "rows-joined"
    assert code in {f.code for f in build(tmp_path, text).errors}


# ── refused shapes ──────────────────────────────────────────────────────

FU = 'FU1 = Fuse("FU1")\nCB1 = Breaker("CB1", poles=3)\n'
CASES = {
    "a breaker beside a contactor": (
        (POWER + RUN).replace("wire(C2)", "wire(CB1)"),
        "C2.spare()",
    ),
    "a rail beside a contactor": (
        FORWARD + "with power(L3, L2, L1): feed(OL1.poles)\n" + RUN,
        "C2.spare()\nCB1.spare()",
    ),
    "one contactor twice": (
        (POWER + RUN).replace(
            "with wire(C1): feed(OL1.poles)\n",
            "with wire(C1):\n        feed(OL1.poles)\n        feed(OL1.poles)\n",
        ),
        "CB1.spare()",
    ),
    # LS3 feeds the lamp behind C1, so it also feeds the load side of C1.
    "a contact behind a contactor": (
        (POWER + RUN).replace("wire(C1)", "wire(C1) as (A, B, C)")
        + "with power(A, ret=L2): load(PL1)\nwith power(L1, ret=L2), wire(LS3.no): load(PL1)\n",
        "CB1.spare()",
    ),
    "a contactor that another one feeds": (
        FORWARD.replace(" feed(OL1.poles)\n", "\n        feed(OL1.poles)\n        feed(C2.poles)\n")
        + "with power(C2.poles): feed(OL1.poles)\n"
        + RUN,
        "CB1.spare()",
    ),
    "a third row that passes through": (
        POWER + "with power(L1, L2, L3):\n    with wire(CB1, OL1.poles): load(MTR1)\n" + RUN,
        "",
    ),
}


@pytest.mark.parametrize(("rows", "spare"), list(CASES.values()), ids=list(CASES))
def test_other_shapes_stay_an_error(tmp_path: Path, rows: str, spare: str) -> None:
    lamp = 'PL1 = PilotLight("PL1")\n' if "PL1" in rows else ""
    text = drawing(rows + COILS, more=FU + lamp) + f"FU1.spare()\n{spare}\n"
    built = build(tmp_path, text)
    assert {"contact-twice", "rows-joined"} & {f.code for f in built.errors}
    # None of the rows lands, so the contactors and the overload are not joined.
    assert not [w for w in built.wires if str(w.end) in ("OL1:1L1", "OL1:3L2", "OL1:5L3")]


def test_an_overload_mounted_on_a_third_contactor_is_refused(tmp_path: Path) -> None:
    # C3 is a third circuit at OL1's line side, and no row feeds OL1 from C3.
    c3 = 'C3 = Contactor("C3").mount(OL1)\n'
    feed = "with power(L1, L2, L3): feed(C3.poles)\n"
    built = build(tmp_path, drawing(feed + POWER + RUN + COILS, more=c3))
    assert "contact-twice" in codes(built)


# ── the warning ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("rows", [POWER + RUN, DIRECT], ids=["feed", "load"])
def test_without_contacts_a_pair_warns_once(tmp_path: Path, rows: str) -> None:
    ol = OL if rows is not DIRECT else OL.replace('"95", "96", "97", "98"', "")
    built = build(tmp_path, drawing(rows + COILS, ol=ol))
    assert built.errors == []
    assert warned(built) == [PAIR]
    finding = next(f for f in built.findings if f.code == "contactors-both-on")
    assert [caret_text(finding, n) for n in (0, 1)] == ["C1", "C2"]
    assert finding.hint == (
        "put an NC contact of C2 in series with the coil of C1 and an NC contact of C1 in series "
        "with the coil of C2"
    )


def test_load_with_contacts_is_clean(tmp_path: Path) -> None:
    ol = OL.replace('"95", "96", "97", "98"', "")
    assert (
        without_ratings(build(tmp_path, drawing(DIRECT + CROSSED, options=AUX, ol=ol)).findings)
        == []
    )


def test_one_missing_contact_is_the_only_one_named(tmp_path: Path) -> None:
    rows = POWER + RUN + COILS.replace("LS1.no", "LS1.no, C2.aux.nc")
    built = build(tmp_path, drawing(rows, options=AUX))
    finding = next(f for f in built.findings if f.code == "contactors-both-on")
    assert finding.hint == "put an NC contact of C1 in series with the coil of C2"


def test_a_contact_beside_the_coil_circuit_does_not_count(tmp_path: Path) -> None:
    rows = POWER + RUN + CROSSED.replace("LS1.no, C2.aux.nc", "Or(LS1.no, C2.aux.nc)")
    assert warned(build(tmp_path, drawing(rows, options=AUX))) == [PAIR]


def test_a_coil_with_no_power_still_warns(tmp_path: Path) -> None:
    # C2's coil is spare, so only C1's circuit exists.
    rows = POWER + RUN + "with power(P, ret=N1):\n    with wire(LS1.no, C2.aux.nc): load(C1)\n"
    text = drawing(rows, options=AUX) + 'C1.spare("aux")\nC2.spare("coil")\n'
    built = build(tmp_path, text)
    assert built.errors == []
    assert warned(built) == [PAIR]


# Each listed drawing has an error, and C1 and C2 still meet at OL1.
ERRORS = {
    "a short": "with power(P): load(R1)\nwith power(N1): load(R1)\n",
    "a .pin() on another point": "",
}


@pytest.mark.parametrize("name", list(ERRORS))
def test_an_error_does_not_hold_the_warning_back(tmp_path: Path, name: str) -> None:
    more = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    text = drawing(POWER + RUN + COILS + (ERRORS[name] or "with power(P): load(R1)\n"), more=more)
    if not ERRORS[name]:
        text += 'OL1.pin("1L1", N2)\n'
    built = build(tmp_path, text)
    assert built.errors
    assert warned(built) == [PAIR]


def test_two_contactors_with_a_motor_each_do_not_warn(tmp_path: Path) -> None:
    rows = FORWARD + RUN + "with power(L1, L2, L3):\n    with wire(C2): load(MTR2)\n" + COILS
    built = build(tmp_path, drawing(rows, more=MTR.replace("MTR1", "MTR2")))
    assert warned(built) == []


# ── a mechanical interlock ──────────────────────────────────────────────

MI = 'MI1 = MechInterlock("MI1")\n'
MOUNT = ".mount(MI1)"


def test_a_mechanical_interlock_warning_covers_the_pair(tmp_path: Path) -> None:
    built = build(tmp_path, drawing(POWER + RUN + COILS, c1=MOUNT, c2=MOUNT, more=MI))
    assert codes(built) == ["interlock-not-in-series", "interlock-not-in-series"]


def test_a_mechanical_interlock_with_contacts_is_clean(tmp_path: Path) -> None:
    built = build(
        tmp_path, drawing(POWER + RUN + CROSSED, options=AUX, c1=MOUNT, c2=MOUNT, more=MI)
    )
    assert without_ratings(built.findings) == []


def test_a_mechanical_interlock_between_coils_with_no_power_still_warns(tmp_path: Path) -> None:
    # The interlock's own rule skips a coil that has no power.
    text = drawing(POWER + RUN, c1=MOUNT, c2=MOUNT, more=MI)
    built = build(tmp_path, text + 'C1.spare("coil")\nC2.spare("coil")\n')
    assert codes(built) == ["contactors-both-on"]


def test_an_interlock_on_another_pair_covers_nothing(tmp_path: Path) -> None:
    c3 = MI + 'C3 = Contactor("C3").mount(MI1).spare()\n'
    built = build(tmp_path, drawing(POWER + RUN + COILS, c1=MOUNT, more=c3))
    assert warned(built) == [PAIR]


# ── order ───────────────────────────────────────────────────────────────

ORDERS = {"approved": APPROVED, "mounted": MOUNTED, "bare": BARE, "three": THREE}


def unchained(built: BuiltProject) -> list[str]:
    """Return the start and end of each wire as the rows draw it.

    A chain starts its wires in the order of the rows. In
    THREE, each pole of OL1 gets a wire from all three contactors, so the
    build chains them.
    """
    return sorted(" ".join(map(str, w.drawn or (w.start, w.end))) for w in built.wires)


@pytest.mark.parametrize("text", list(ORDERS.values()), ids=list(ORDERS))
def test_the_order_of_the_rows_changes_nothing(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    lock = tmp_path / "none" / "ferrule.lock"
    project = ferrule.record(path)
    forward = ferrule.build(project, lock=lock)
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        built = ferrule.build(other, lock=lock)
        assert steady(built) == steady(forward)
        others = [str(f) for f in built.findings if f.code != "chained"]
        assert sorted(others) == sorted(str(f) for f in forward.findings if f.code != "chained")
        assert unchained(built) == unchained(forward)


def test_the_order_of_the_declarations_does_not_change_the_message(tmp_path: Path) -> None:
    lines = BARE.splitlines(keepends=True)
    one = next(i for i, text in enumerate(lines) if 'Contactor("C1"' in text)
    two = next(i for i, text in enumerate(lines) if 'Contactor("C2"' in text)
    lines[one], lines[two] = lines[two], lines[one]
    assert warned(build(tmp_path, "".join(lines))) == [PAIR]
