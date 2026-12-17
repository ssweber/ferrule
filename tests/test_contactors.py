"""Contactors that feed one part, and the warning that they must not be on together."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text, steady
from test_feed import three_lines, wires
from test_resolve import reverse, shuffle
from test_ret import panel

import ferrule
from ferrule.built import BuiltProject

# The overload's unused pins, declared after the contactors mount it.
OL = 'OL1.unused("95", "96", "97", "98")\n'
MTR = 'MTR1 = Motor("MTR1").pin(Earth, PE)\n'
LS = "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in (1, 2, 3))
AUX = ', aux="NC"'
FORWARD = "with power(L1, L2, L3):\n    with wire(C1): feed(OL1.poles)\n"
REVERSE = "with power(L3, L2, L1):\n    with wire(C2): feed(OL1.poles)\n"
POWER = FORWARD + REVERSE
RUN = "with power(OL1.poles): load(MTR1)\n"
DIRECT = (POWER + RUN).replace(RUN, "").replace("feed(OL1.poles)", "load(MTR1)")
COILS = "with power(P, ret=N1):\n    with wire(LS1): load(C1)\n    with wire(LS2): load(C2)\n"
CROSSED = COILS.replace("LS1", "LS1, ~C2.aux").replace("LS2", "LS2, ~C1.aux")
NOT_BOTH = "Make sure that they cannot be on at the same time."


def drawing(
    rows: str, *, options: str = "", c1: str = "", c2: str = "", more: str = "", ol: str = OL
) -> str:
    """Return a file with the contactors C1 and C2, the overload OL1, the motor MTR1, and *rows*.

    *options* go on both contactors. *c1* and *c2* follow the declarations
    of C1 and C2, such as `.mount(OL1)`. *more* declares other devices. *ol*
    declares the overload's unused pins after the rows.
    """
    devices = (
        'OL1 = Overload("OL1")\n'
        + more
        + f'C1 = Contactor("C1"{options}){c1}\nC2 = Contactor("C2"{options}){c2}\n'
        + MTR
        + LS
    )
    unused = ol + "".join(f"LS{n}.unused()\n" for n in (1, 2, 3) if f"LS{n}" not in rows)
    return three_lines(panel(devices, rows, unused))


def build(tmp_path: Path, text: str) -> BuiltProject:
    return build_text(tmp_path, text, "panel.py")[1]


def warned(built: BuiltProject) -> list[str]:
    """Return the problem of each contactors-both-on warning, without its second sentence."""
    found = [f for f in built.findings if f.code == "contactors-both-on"]
    assert all(f.level == "warning" and f.problem.endswith(NOT_BOTH) for f in found)
    return [f.problem.removesuffix(NOT_BOTH).strip() for f in found]


def codes(built: BuiltProject) -> list[str]:
    return [f.code for f in built.findings]


PAIR = "C1 and C2 feed the same point."
APPROVED = drawing(POWER + RUN + CROSSED, options=AUX)
MOUNTED = drawing(POWER + RUN + CROSSED, options=AUX, c1=".mount(OL1)")
BARE = drawing(POWER + RUN + COILS)


# ── the rows that land ──────────────────────────────────────────────────


def test_the_approved_drawing_is_clean(tmp_path: Path) -> None:
    built = build(tmp_path, APPROVED)
    # OL1 is on neither contactor here, so nothing asks for its trip contact.
    assert built.findings == []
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
    POWER + THIRD + RUN + COILS + "with power(P, ret=N1):\n    with wire(LS3): load(C3)\n", more=C3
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
    assert built.findings == []
    assert wires(built) == wires(build(tmp_path, APPROVED))


# ── refused shapes ──────────────────────────────────────────────────────

FU = 'FU1 = Fuse("FU1")\nCB1 = Breaker("CB1", poles=3)\n'
CASES = {
    "a breaker beside a contactor": (
        (POWER + RUN).replace("wire(C2)", "wire(CB1)"),
        "C2.unused()",
    ),
    "a rail beside a contactor": (
        FORWARD + "with power(L3, L2, L1): feed(OL1.poles)\n" + RUN,
        "C2.unused()\nCB1.unused()",
    ),
    "a part between a contactor and the overload": (
        (POWER + RUN).replace("wire(C2)", "wire(C2, CB1)"),
        "",
    ),
    "one contactor twice": (
        (POWER + RUN).replace(
            "with wire(C1): feed(OL1.poles)\n",
            "with wire(C1):\n        feed(OL1.poles)\n        feed(OL1.poles)\n",
        ),
        "CB1.unused()",
    ),
    "a load on the load side of a contactor": (
        (POWER + RUN).replace(
            "with wire(C1): feed(OL1.poles)\n",
            "with wire(C1):\n        feed(OL1.poles)\n        load(MTR2)\n",
        ),
        "CB1.unused()",
    ),
    "a contactor that another one feeds": (
        FORWARD.replace(" feed(OL1.poles)\n", "\n        feed(OL1.poles)\n        feed(C2.poles)\n")
        + "with power(C2.poles): feed(OL1.poles)\n"
        + RUN,
        "CB1.unused()",
    ),
    "a third row that passes through": (
        POWER + "with power(L1, L2, L3):\n    with wire(CB1, OL1.poles): load(MTR1)\n" + RUN,
        "",
    ),
}


@pytest.mark.parametrize(("rows", "unused"), list(CASES.values()), ids=list(CASES))
def test_other_shapes_stay_an_error(tmp_path: Path, rows: str, unused: str) -> None:
    mtr2 = MTR.replace("MTR1", "MTR2")
    if "MTR2" not in rows:
        mtr2 = ""
    text = drawing(rows + COILS, more=FU + mtr2) + f"FU1.unused()\n{unused}\n"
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
    assert build(tmp_path, drawing(DIRECT + CROSSED, options=AUX, ol=ol)).findings == []


def test_one_missing_contact_is_the_only_one_named(tmp_path: Path) -> None:
    rows = POWER + RUN + COILS.replace("LS1", "LS1, ~C2.aux")
    built = build(tmp_path, drawing(rows, options=AUX))
    finding = next(f for f in built.findings if f.code == "contactors-both-on")
    assert finding.hint == "put an NC contact of C1 in series with the coil of C2"


def test_a_contact_beside_the_coil_circuit_does_not_count(tmp_path: Path) -> None:
    rows = POWER + RUN + CROSSED.replace("LS1, ~C2.aux", "Or(LS1, ~C2.aux)")
    assert warned(build(tmp_path, drawing(rows, options=AUX))) == [PAIR]


def test_a_coil_with_no_power_still_warns(tmp_path: Path) -> None:
    # C2's coil is unused, so only C1's circuit exists.
    rows = POWER + RUN + "with power(P, ret=N1):\n    with wire(LS1, ~C2.aux): load(C1)\n"
    text = drawing(rows, options=AUX) + 'C1.unused("aux")\nC2.unused("coil")\n'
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
    more = 'R1 = ControlRelay("R1").pin(Return, N1).unused("contact")\n'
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
    assert built.findings == []


def test_a_mechanical_interlock_between_coils_with_no_power_still_warns(tmp_path: Path) -> None:
    # The interlock's own rule skips a coil that has no power.
    text = drawing(POWER + RUN, c1=MOUNT, c2=MOUNT, more=MI)
    built = build(tmp_path, text + 'C1.unused("coil")\nC2.unused("coil")\n')
    assert codes(built) == ["contactors-both-on"]


def test_an_interlock_on_another_pair_covers_nothing(tmp_path: Path) -> None:
    c3 = MI + 'C3 = Contactor("C3").mount(MI1).unused()\n'
    built = build(tmp_path, drawing(POWER + RUN + COILS, c1=MOUNT, more=c3))
    assert warned(built) == [PAIR]


# ── order ───────────────────────────────────────────────────────────────

ORDERS = {"approved": APPROVED, "mounted": MOUNTED, "bare": BARE, "three": THREE}


def unchained(built: BuiltProject) -> list[str]:
    """Return the start and end of each wire as the rows draw it.

    A chain starts its wires in the order of the rows (decisions #112). In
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
