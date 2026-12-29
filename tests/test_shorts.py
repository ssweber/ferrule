"""Contacts that short a supply while they are closed, and an output card that is wired backward."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.checks import shorts
from ferrule.findings import Finding
from ferrule.project import RecordedProject

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import *

class DcMotor(Device):
    arm = Load("M+", Return("M-"), symbol="motor", default=True)

class SixLead(Device):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor")

class Drum(Device):
    a = Contact(no=("1", "2"))
    b = Contact(no=("3", "4"))

class Card(PlcModule):
    out = Through("V", "O")
    outs = Group("out", common="V")
    supply = Reference("V", "C"{plus})

P, N = Rail.supply("P", neutral="N", volts="24vdc")
P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE)
"""
NO_LOAD = ", with no load between."
CODE = "short-when-closed"


def record(tmp_path: Path, devices: str, rows: str = "pass", plus: str = "") -> RecordedProject:
    lines = [HEAD.replace("{plus}", plus).rstrip(), *(f"    {x}" for x in devices.splitlines())]
    lines += ['with Sheet("S"):', *(f"    {x}" for x in rows.splitlines())]
    path = tmp_path / "panel.py"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == [], [str(f) for f in project.findings]
    return project


def build(tmp_path: Path, devices: str, rows: str = "pass", plus: str = "") -> BuiltProject:
    return ferrule.build(record(tmp_path, devices, rows, plus))


def found(built: BuiltProject, code: str = CODE) -> list[Finding]:
    return [f for f in built.findings if f.code == code]


def said(built: BuiltProject) -> list[str]:
    """Return what each warning says before its last words, which are the same in all."""
    each = found(built)
    assert all(f.problem.endswith(NO_LOAD) for f in each)
    # Only a short with no contact in it is an error.
    assert all((f.level == "error") == (" reaches " in f.problem) for f in each)
    return sorted(f.problem.removesuffix(NO_LOAD) for f in each)


DO1 = 'DO1 = C0_16TD2("DO1", cpu=PLC1).pin("C1", N)'
R1 = 'R1 = ControlRelay("R1", contacts="NO NC")'
R2 = R1.replace("R1", "R2")
OUTPUT = 'R3 = ControlRelay("R3")'
FED = "with power(P, ret=N), wire(DO1.y[1]): load(R3)"
BY_SWITCH = (
    "with power(P, ret=N), wire(LS1.no): load(R1)\nwith power(P, ret=N), wire(LS2.no): load(R2)"
)
SELECTOR = 'S1 = Selector("S1", positions="HAND OFF AUTO", contacts="HAND AUTO")'
CROSSED = 'C1.pin({"1L1": L1, "2T1": L2})'

SHORTS = {
    "output on the other rail": (
        f'{DO1}.pin("2", N)\n{OUTPUT}',
        FED,
        ["DO1.y[2] shorts P to N when it is closed"],
    ),
    "switch": ('LS1.pin("13", P).pin("14", N)', "pass", ["LS1.no shorts P to N when it is closed"]),
    "two contacts in series": (
        'LS2.pin("14", N)',
        'with power(P), wire(LS1.no) as A: ...\nLS2.pin("13", A)',
        ["LS1.no and LS2.no closed together short P to N"],
    ),
    "contacts of two relays": (
        f"{R1}\n{R2}",
        f'{BY_SWITCH}\nwith power(P), wire(R1.contact[1]) as A: ...\nR2.pin("21", A).pin("22", N)',
        ["R1.contact[1] and R2.contact[2].nc closed together short P to N"],
    ),
    "either of two contacts, and a third one": (
        'LS3.pin("14", N)',
        'with power(P), wire(Or(LS1.no, LS2.no)) as A: ...\nLS3.pin("13", A)',
        [
            "LS1.no and LS3.no closed together short P to N",
            "LS2.no and LS3.no closed together short P to N",
        ],
    ),
    "a second contact beside one that shorts": (
        'LS1.pin("13", P).pin("14", N)\nLS2.pin("13", P)',
        'with power(N), wire(LS3.no) as A: ...\nLS2.pin("14", A)',
        [
            "LS1.no shorts P to N when it is closed",
            "LS2.no and LS3.no closed together short P to N",
        ],
    ),
    "a fuse in the path": (
        'FU1 = Fuse("FU1")\nLS1.pin("14", N)',
        'with power(P), wire(FU1) as A: ...\nLS1.pin("13", A)',
        ["LS1.no shorts P to N when it is closed"],
    ),
    "a fuse alone": (
        'FU1 = Fuse("FU1").pin("1", P).pin("2", N)',
        "pass",
        ["P reaches N through FU1"],
    ),
    "two lines of 480 VAC": (
        'LS1.pin("13", L1).pin("14", L2)',
        "pass",
        ["LS1.no shorts L1 to L2 when it is closed"],
    ),
    "a contactor that joins two lines": (
        f'C1 = Contactor("C1")\n{CROSSED}',
        "with power(P, ret=N), wire(LS1.no): load(C1)",
        ["C1.poles shorts L1 to L2 when it is closed"],
    ),
    "two breakers that swap the lines": (
        'M2 = Motor("M2")\nCB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)',
        'CB2.pin({"1": L2, "3": L3, "5": L1, "2": CB1["2"], "4": CB1["4"], "6": CB1["6"]})\n'
        "with power(L1, L2, L3), wire(CB1): load(M2)",
        ["L1 reaches L2 through CB1 and CB2"],
    ),
    "a switch before the relay that it follows": (
        f'{R1}\nR1.pin("13", LS3["14"]).pin("14", N)',
        'with power(P, ret=N), wire(LS1.no): load(R1)\nLS3.pin("13", P)',
        ["LS3.no and R1.contact[1] closed together short P to N"],
    ),
    "from the 0 V to the +": (
        'LS1.pin("13", N).pin("14", P)',
        "pass",
        ["LS1.no shorts P to N when it is closed"],
    ),
    "supply outputs with no stated voltage": (
        'PS1 = PowerSupply("PS1")\nLS1.pin("13", PS1.pos()).pin("14", PS1.neg())',
        "pass",
        ["LS1.no shorts PS1:+ to PS1:- when it is closed"],
    ),
}
"""The devices and the rows of each drawing, and what its warnings say."""


@pytest.mark.parametrize("name", SHORTS)
def test_contacts_that_short_a_supply_get_one_warning(tmp_path: Path, name: str) -> None:
    devices, rows, expected = SHORTS[name]
    assert said(build(tmp_path, devices, rows)) == expected
    assert said(ferrule.build(reverse(record(tmp_path, devices, rows)))) == expected
    for seed in range(3):
        assert said(ferrule.build(shuffle(record(tmp_path, devices, rows), seed))) == expected


# A motor that K1 runs forward and K2 runs backward, each with two contacts.
BRIDGE = """\
M1 = DcMotor("M1")
K1 = ControlRelay("K1", contacts="NO NO NC")
K2 = ControlRelay("K2", contacts="NO NO NC")
"""
MOTOR_ROWS = """\
with power(P), wire(K1.contact[1]) as A: ...
with power(N), wire(K1.contact[2]) as B: ...
with power(A, ret=B): load(M1)
K2.pin("13", P).pin("14", B).pin("23", N).pin("24", A)
"""
COILS = "with power(P, ret=N), wire({}): load(K1)\nwith power(P, ret=N), wire({}): load(K2)"
BOTH_ON = ["K1.contact[1] and K2.contact[2] closed together short P to N"]


@pytest.mark.parametrize(
    ("switches", "expected"),
    [
        (("LS1.no", "LS2.no"), BOTH_ON),
        (("LS1.no, K2.contact[3].nc", "LS2.no, K1.contact[3].nc"), []),
        # K1 loses its power as soon as K2 is on, so one contact is enough.
        (("LS1.no, K2.contact[3].nc", "LS2.no"), []),
        (("S1.hand", "S1.auto"), []),
    ],
    ids=["two switches", "each locks the other out", "one locks the other out", "one selector"],
)
def test_two_relays_that_reverse_a_motor(
    tmp_path: Path, switches: tuple[str, str], expected: list[str]
) -> None:
    built = build(tmp_path, BRIDGE + SELECTOR, MOTOR_ROWS + COILS.format(*switches))
    assert said(built) == expected


# Each row joins P to N through a contact of one relay and a contact of another one.
TIMED = 'TR1 = TimerRelay("TR1", {}="5 s", contacts="NO")\n' + R2
TIMED_ROWS = """\
with power(P, ret=N), wire(LS1.no, R2.contact[2].nc): load(TR1)
with power(P, ret=N), wire(LS2.no): load(R2)
with power(P), wire({0}) as A: ...
R2.pin("13", A).pin("14", N)
"""
MODULE = 'RM1 = RS4N_DE("RM1", relays="R5..R8")\nR5, R6, R7, R8 = RM1.relays\n' + SELECTOR
MODULE_ROWS = """\
with power(P, ret=N), wire({}): load(R5)
with power(P, ret=N), wire({}): load(R6)
with power(P), wire(R5) as A: ...
with power(N), wire(R6) as B: ...
LS3.pin("13", A).pin("14", B)
"""


@pytest.mark.parametrize(
    ("devices", "rows", "shorts"),
    [
        # The coil of a timer has power while the delay to turn on runs, and none while the
        # delay to turn off runs.
        (TIMED.format("on_delay"), TIMED_ROWS.format("TR1.contact"), False),
        (TIMED.format("on_delay"), TIMED_ROWS.format("TR1.timed.no"), False),
        (TIMED.format("off_delay"), TIMED_ROWS.format("TR1.contact"), False),
        (TIMED.format("off_delay"), TIMED_ROWS.format("TR1.timed.no"), True),
        (MODULE, MODULE_ROWS.format("S1.hand", "S1.auto"), False),
        (MODULE, MODULE_ROWS.format("LS1.no", "LS2.no"), True),
        (R1, 'R1.pin("13", P).pin("14", N)', False),
    ],
    ids=[
        "instant contact of an on delay",
        "timed contact of an on delay",
        "instant contact of an off delay",
        "timed contact of an off delay",
        "relays of a module on one selector",
        "relays of a module on two switches",
        "a relay with no power at its coil",
    ],
)
def test_a_relay_contact_closes_only_while_its_coil_can_have_power(
    tmp_path: Path, devices: str, rows: str, shorts: bool
) -> None:
    assert bool(said(build(tmp_path, devices, rows))) == shorts


FORWARD = 'M2 = Motor("M2").pin(Earth, PE)\nK1, K2 = Contactor("K1"{0}), Contactor("K2"{0})'
REVERSING = """\
with power(L1, L2, L3), wire(K1): load(M2)
with power(L3, L2, L1), wire(K2): load(M2)
"""
STAR_DELTA = """\
M3 = SixLead("M3")
K1, K2, K3 = Contactor("K1"), Contactor("K2", aux="NC"), Contactor("K3", aux="NC")
"""
STAR_ROWS = """\
with power(L1, L2, L3), wire(K1) as (u1, v1, w1): ...
with power(L2, L3, L1), wire(K2) as (u2, v2, w2): ...
with power(u2, v2, w2): feed(K3.poles)
K3.pin("2T1", K3["4T2"]).pin("4T2", K3["6T3"])
M3.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})
"""
STAR_COILS = COILS.replace("K2", "K3").replace("K1", "K2")
MASTER_ROWS = STAR_ROWS.replace("power(L2, L3, L1)", "power(v1, w1, u1)")
MASTER_COILS = STAR_COILS + "\nwith power(P, ret=N), wire(LS1.no): load(K1)"
RIGHT = {
    "a load between": (
        "H1 = PilotLight('H1')",
        "with power(P, ret=N), wire(LS1.no, LS2.no): load(H1)",
    ),
    "an output that feeds a relay": (f"{DO1}\n{OUTPUT}", FED),
    "the NO and the NC contact of one relay": (
        R1,
        "with power(P, ret=N), wire(LS1.no): load(R1)\n"
        'with power(P), wire(R1.contact[1]) as A: ...\nR1.pin("21", A).pin("22", N)',
    ),
    "two positions of one selector switch": (
        SELECTOR,
        "with power(P), wire(S1.hand) as A: ...\nwith power(N), wire(S1.auto) as B: ...\n"
        'LS1.pin("13", A).pin("14", B)',
    ),
    "two supplies in parallel": (
        'PS1, PS2 = PowerSupply("PS1", volts_out="24vdc"), PowerSupply("PS2", volts_out="24vdc")\n'
        'PS2.pin("-", PS1.neg())\nLS1.pin("13", PS1.pos()).pin("14", PS2.pos())',
        "pass",
    ),
    "two supplies with a main breaker each": (
        'CB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)\nM2 = Motor("M2")',
        "with power(L1, L2, L3), wire(CB1): load(M2)\n"
        'CB2.pin({"1": G1, "3": G2, "5": G3, "2": CB1["2"], "4": CB1["4"], "6": CB1["6"]})',
    ),
    "a phase monitor": (
        'PM1 = MonitoringRelay("PM1")\nH1 = PilotLight("H1")',
        "with power(L1, L2, L3): load(PM1)\nwith power(P, ret=N), wire(PM1.contact.no): load(H1)",
    ),
    "DC that brakes a motor": (
        'M2 = Motor("M2")\nPS1 = PowerSupply("PS1", volts_out="24vdc")\nK1 = Contactor("K1")\n'
        'K2 = Contactor("K2")\nK2.pin({"1L1": PS1.pos(), "3L2": PS1.neg()})',
        'with power(L1, L2, L3), wire(K1): load(M2)\nK2.pin("2T1", M2["T1"]).pin("4T2", M2["T2"])',
    ),
    "a grounded 0 V": (
        'PS1 = PowerSupply("PS1", volts_out="24vdc").pin("-", PE)\nH1 = PilotLight("H1")',
        "with power(PS1.pos, ret=PS1.neg), wire(LS1.no): load(H1)",
    ),
    "a transmitter on two wires": ('PT1 = LoopTransmitter("PT1").pin({"+": P, "-": N})', "pass"),
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_drawing_with_no_such_short_gets_no_warning(tmp_path: Path, name: str) -> None:
    assert said(build(tmp_path, *RIGHT[name])) == []


def test_the_warning_says_when_a_type_does_not_tell_what_moves_its_contacts(tmp_path: Path) -> None:
    devices = 'D1 = Drum("D1").pin({"1": P, "4": N}).pin("2", LS1["13"]).pin("3", LS1["14"])'
    (one,) = found(build(tmp_path, devices, "pass"))
    assert one.message == (
        "D1.a, D1.b and LS1.no closed together short P to N, with no load between. The drawing does "
        "not show whether D1.a and D1.b close together."
    )
    assert one.hint == (
        "put a load in series with D1.a, D1.b and LS1.no, or connect one side to another point. If "
        "they never close together, use a type that says what moves them, such as Selector"
    )


@pytest.mark.parametrize("aux", ["", ', aux="NC"'], ids=["no interlock", "interlock"])
def test_two_contactors_that_reverse_a_motor_keep_their_own_warning(
    tmp_path: Path, aux: str
) -> None:
    ways = ("LS1.no, K2.aux.nc", "LS2.no, K1.aux.nc") if aux else ("LS1.no", "LS2.no")
    built = build(tmp_path, FORWARD.format(aux), REVERSING + COILS.format(*ways))
    assert said(built) == []
    assert len(found(built, "contactors-both-on")) == (0 if aux else 1)


@pytest.mark.parametrize("locked", [True, False], ids=["interlock", "no interlock"])
def test_a_star_contactor_and_a_delta_contactor(tmp_path: Path, locked: bool) -> None:
    ways = ("LS2.no, K3.aux.nc", "LS3.no, K2.aux.nc") if locked else ("LS2.no", "LS3.no")
    coils = STAR_COILS.format(*ways)
    coils += "\nwith power(P, ret=N), wire(LS1.no): load(K1)"
    built = build(tmp_path, STAR_DELTA, STAR_ROWS + coils)
    # The two short all three pairs of lines, and one contact ends that.
    assert said(built) == (
        [] if locked else ["K2.poles and K3.poles closed together short L1 to L3"]
    )


@pytest.mark.parametrize(
    ("devices", "rows", "coils", "aux", "on"),
    [
        (STAR_DELTA, STAR_ROWS, STAR_COILS, "K3.aux", "K2.coil and K3.coil"),
        (STAR_DELTA, MASTER_ROWS, MASTER_COILS, "K3.aux", "K1.coil, K2.coil and K3.coil"),
        (BRIDGE, MOTOR_ROWS, COILS, "K2.contact[3]", "K1.coil and K2.coil"),
    ],
    ids=["star-delta", "star-delta behind a main contactor", "two relays"],
)
def test_the_hint_for_coils_that_are_on_together_ends_the_short(
    tmp_path: Path, devices: str, rows: str, coils: str, aux: str, on: str
) -> None:
    (one,) = found(build(tmp_path, devices, rows + coils.format("LS1.no", "LS2.no")))
    assert one.hint == (
        f"put an NC contact of one in series with the coil of another, so that {on} are never on "
        "together. If they may be on together, put a load in series, or connect one side to another point"
    )
    assert said(build(tmp_path, devices, rows + coils.format(f"LS1.no, {aux}.nc", "LS2.no"))) == []


INTERLOCK = 'MI1 = MechInterlock("MI1").mount(K1, K2)'


@pytest.mark.parametrize("interlock", ["", INTERLOCK], ids=["alone", "mechanical interlock"])
@pytest.mark.parametrize("contact", ["K1.aux[2].nc", "K1.aux[2]"], ids=["both off", "one on"])
def test_aux_contacts_of_two_contactors_that_reverse_a_motor(
    tmp_path: Path, contact: str, interlock: str
) -> None:
    aux = ', aux="NC NC"' if contact.endswith(".nc") else ', aux="NC NO"'
    devices = f"{FORWARD.format(aux)}\n{interlock}".replace('"K2"' + aux, '"K2", aux="NC NC"')
    rows = f"""\
{REVERSING}{COILS.format("LS1.no, K2.aux[1].nc", "LS2.no, K1.aux[1].nc")}
with power(P), wire({contact}) as A: ...
K2.pin("21", A).pin("22", N)
"""
    built = build(tmp_path, devices, rows)
    assert said(built) == [f"{contact} and K2.aux[2].nc closed together short P to N"]


def test_a_mechanical_interlock_keeps_its_own_warning(tmp_path: Path) -> None:
    coils = STAR_COILS.format("LS2.no", "LS3.no")
    devices = f'{STAR_DELTA}MI1 = MechInterlock("MI1").mount(K2, K3)'
    built = build(tmp_path, devices, STAR_ROWS + coils)
    assert said(built) == []
    assert len(found(built, "interlock-not-in-series")) == 2


def test_a_source_that_a_point_already_shorts_gets_one_finding(tmp_path: Path) -> None:
    built = build(tmp_path, 'LS1.pin("13", P).pin("14", P)\nLS2.pin("13", P).pin("14", N)', "pass")
    assert len(found(built, "bypassed")) == 1
    assert said(built) == ["LS2.no shorts P to N when it is closed"]


def test_the_warning_points_at_the_pin(tmp_path: Path) -> None:
    (one,) = found(build(tmp_path, f'{DO1}.pin("2", N)\n{OUTPUT}', FED))
    assert [f.label for f in one.frames] == ["DO1:V1 to DO1:2"]
    assert caret_text(one) == "N"
    assert one.hint == "put a load in series with DO1.y[2], or connect one side to another point"


def test_the_carets_do_not_depend_on_the_order_of_the_declarations(tmp_path: Path) -> None:
    # The pin K3:4T2 is in two calls of `.pin()`.
    rows = STAR_ROWS + STAR_COILS.format("LS2.no", "LS3.no")
    drawings = [(devices, rows) for devices, rows, _ in SHORTS.values()] + [(STAR_DELTA, rows)]
    for devices, rows in drawings:
        first = found(build(tmp_path, devices, rows))
        assert first
        for seed in range(8):
            shuffled = found(ferrule.build(shuffle(record(tmp_path, devices, rows), seed)))
            assert [x.frames for x in shuffled] == [x.frames for x in first]


def test_the_search_ends_in_a_large_tangle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    devices, rows, expected = SHORTS["two contacts in series"]
    monkeypatch.setattr(shorts, "STEPS", 10)
    assert said(build(tmp_path, devices, rows)) == expected
    monkeypatch.setattr(shorts, "STEPS", 2)
    assert said(build(tmp_path, devices, rows)) == []


# ── an output card that is wired backward ───────────────────────────────

BACKWARD = 'DO1 = C0_16TD2("DO1", cpu=PLC1).pin(("V1", "V2"), {}).pin(("C1", "C2"), {})'


def test_a_sourcing_card_that_is_wired_backward_is_an_error(tmp_path: Path) -> None:
    rows = "with power(N, ret=P), wire(DO1.y[1]): load(R3)"
    (one,) = found(build(tmp_path, f"{BACKWARD.format('N', 'P')}\n{OUTPUT}", rows), "polarity")
    assert (one.level, one.message) == (
        "error",
        "DO1 takes + on DO1:V1 and DO1:V2 and - on DO1:C1 and DO1:C2, but the rows wire "
        "DO1:V1 and DO1:V2 to N and DO1:C1 and DO1:C2 to P",
    )
    assert one.hint == "wire DO1:V1 and DO1:V2 to P, and DO1:C1 and DO1:C2 to N"
    assert caret_text(one) == "C0_16TD2"


def test_a_sourcing_card_that_is_wired_right_gets_no_finding(tmp_path: Path) -> None:
    built = build(tmp_path, f"{BACKWARD.format('P', 'N')}\n{OUTPUT}", FED)
    assert found(built, "polarity") == []


def test_the_outputs_of_the_cpu_say_which_pin_is_plus(tmp_path: Path) -> None:
    pins = 'PLC1.pin(("V1", "V2"), N).pin("C0", P)'
    (one,) = found(build(tmp_path, pins), "polarity")
    assert one.message == (
        "PLC1 takes + on PLC1:V1 and PLC1:V2 and - on PLC1:C0, but the rows wire "
        "PLC1:V1 and PLC1:V2 to N and PLC1:C0 to P"
    )


@pytest.mark.parametrize(
    ("plus", "wrong"),
    [("", ()), (', plus="V"', ("N", "P")), (', plus="C"', ("P", "N"))],
    ids=["not stated", "sourcing", "sinking"],
)
def test_a_reference_reports_only_the_side_that_it_states(
    tmp_path: Path, plus: str, wrong: tuple[str, ...]
) -> None:
    for v, c in (("P", "N"), ("N", "P")):
        built = build(tmp_path, f'X1 = Card("X1").pin("V", {v}).pin("C", {c})', plus=plus)
        assert len(found(built, "polarity")) == ((v, c) == wrong)


def test_plus_names_one_of_the_two_pins(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEAD.replace("{plus}", ', plus="X"'), encoding="utf-8")
    (one,) = ferrule.record(path).findings
    assert one.code == "part-class"
    assert "plus='X' is neither of the two pins of this Reference" in one.message
    assert one.hint == 'write plus="V" or plus="C", or leave it out'


def test_a_short_in_a_large_panel_is_found_within_the_step_limit(tmp_path: Path) -> None:
    """70 coils are switched on the P side and 70 on the N side, and one path has six switches."""
    devices = [f'S{k} = LimitSwitch("S{k}")' for k in range(1, 7)] + ['S6.pin("14", N)']
    rows = ["with power(P), wire(S1.no, S2.no, S3.no, S4.no, S5.no) as Q: ...", 'S6.pin("13", Q)']
    for side, sources in ("K", "P, ret=N"), ("M", "N, ret=P"):
        for i in range(70):
            a, b, c, d, e = (f"{x}{side}{i}" for x in "ABCDE")
            devices.append(f'{side}{i} = ControlRelay("{side}{i}", contacts="NO NC")')
            devices += [f'{x} = LimitSwitch("{x}")' for x in (a, b, c, d, e)]
            seal = f"Or(And({a}.no, {b}.no), {side}{i}.contact[1])"
            choice = f"Or({c}.no, And({d}.no, {side}{(i + 1) % 70}.contact[2].nc))"
            rows.append(f"with power({sources}), wire({e}.no, {seal}, {choice}): load({side}{i})")
    built = build(tmp_path, "\n".join(devices), "\n".join(rows))
    assert said(built) == [
        "S1.no, S2.no, S3.no, S4.no, S5.no and S6.no closed together short P to N"
    ]


def test_the_search_leaves_out_the_rows_behind_a_contact_of_the_short(tmp_path: Path) -> None:
    """E1 feeds 120 rows from P and E2 feeds 120 rows from N. Four switches join them."""
    names = ["E1", "E2", "S1", "S2", "S3", "S4"]
    devices, rows = (
        [],
        ["with power(P), wire(E1.no) as U: ...", "with power(N), wire(E2.no) as V: ..."],
    )
    for side, sources in ("K", "U, ret=N"), ("M", "V, ret=P"):
        for i in range(120):
            each = [f"{x}{side}{i}" for x in "ABCD"]
            names += each
            devices.append(f'{side}{i} = ControlRelay("{side}{i}")')
            seal = f"Or({each[0]}.no, {side}{i}.contact)"
            header = ", ".join([seal, *(f"{x}.no" for x in each[1:])])
            rows.append(f"with power({sources}), wire({header}): load({side}{i})")
    devices += [f'{x} = LimitSwitch("{x}")' for x in names]
    rows += ["with power(U), wire(S1.no, S2.no, S3.no) as W: ...", 'S4.pin("13", W).pin("14", V)']
    built = build(tmp_path, "\n".join(devices), "\n".join(rows))
    assert said(built) == [
        "E1.no, E2.no, S1.no, S2.no, S3.no and S4.no closed together short P to N"
    ]
