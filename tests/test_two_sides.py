"""A load or an input whose two sides are on two supplies.

The build warns (`supplies-apart`) when no wire joins the two supplies, grounded or not.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_build import caret_text
from test_resolve import reverse

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Group, Input, Load, Pin, Return, Source, Through
with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    TB1 = Strip("TB1", F=Bank(3), R=Bank(3), T=Bank(3))
    PB1, PB2 = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NO")
    FU1 = Fuse("FU1")
"""
CLICK = (
    'PLC1 = C0_10DD2E_D("PLC1").pin({{("C2", "0V"): AN, "24vdc": A, Earth: PE}})'
    '.spare({}, "V2", "ETH")'
)
POWER = '{0}S = PowerSupply("{0}S", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)'
# How a supply is declared: its two lines are A and AN, or B and BN.
SUPPLIES = {
    "rails": ('{0}, {0}N = Rail.supply("{0}", neutral="{0}N", volts="24vdc")', ""),
    "outputs": (
        POWER + '; {0}, {0}N = {0}S.pos("{0}"), {0}S.neg("{0}N")',
        "with power(L, ret=N): load({0}S)",
    ),
}
# How the feed gets from A to the part, and the return from the part to BN: a row of its own, and
# the name that the part is wired to.
FEEDS = {
    "from the supply": ("", "A"),
    "from a bank": ("with power(A): feed(TB1.F)", "TB1.F"),
    "through a contact": ("with power(A), wire(PB1) as FED: ...", "FED"),
}
RETURNS = {
    "to the supply": ("", "BN"),
    "to a bank": ("with power(BN): feed(TB1.R)", "TB1.R"),
    "through a contact": ("with power(BN), wire(PB2) as BACK: ...", "BACK"),
}
LAMP = 'PL1 = PilotLight("PL1", volts="24vdc")'
# The devices of each part, and the rows that wire it.
PARTS = {
    "load": (LAMP, "with power({feed}, ret={ret}): load(PL1)"),
    "input": (
        CLICK.format('"X2..X8", "Y1..Y6", "V1", "C0"'),
        'with power({feed}): sense(PLC1.x[1])\nPLC1.pin("C1", {ret})',
    ),
    "output": (
        f"{LAMP}\n" + CLICK.format('"X1..X8", "Y2..Y6", "C1"'),
        'PLC1.pin("V1", {feed}).pin("C0", AN)\n'
        "with power({feed}, ret={ret}), wire(PLC1.y[1]): load(PL1)",
    ),
}
FUSE_TIE = "with power(AN), wire(FU1): feed(TB1.T)\nwith power(BN): feed(TB1.T)"
KINDS = {f"A is {a}, B is {b}": (a, b) for a in SUPPLIES for b in SUPPLIES}


def drawing(devices: str, sheet: str) -> str:
    """Return a drawing with *devices* in the panel and *sheet* on its only sheet."""
    made = "".join(f"    {line}\n" for line in devices.splitlines() if line)
    rows = "".join(f"    {line}\n" for line in sheet.splitlines() if line)
    return f'{HEAD}{made}with Sheet("S"):\n{rows}'


def two_sides(
    part: str, kinds: tuple[str, str], feed: tuple[str, str], back: tuple[str, str], tie: str = ""
) -> str:
    """Return a drawing that puts *part* between line A of one supply and line BN of another."""
    (a, a_row), (b, b_row) = (SUPPLIES[kind] for kind in kinds)
    devices, row = PARTS[part]
    rows = [a_row.format("A"), b_row.format("B"), feed[0], back[0]]
    rows += [row.format(feed=feed[1], ret=back[1]), tie]
    return drawing("\n".join([a.format("A"), b.format("B"), devices]), "\n".join(rows))


def about(built: BuiltProject) -> list[Finding]:
    """Return the findings about the sides of a part, and every error.

    The errors about a device or an output that no row uses are left out, because a
    drawing here can leave the buttons of `HEAD` and one output of a supply unwired.
    """
    codes = ("supplies-apart", "volts-mismatch", "same-supply", "reference-supply")
    unused = ("device-unused", "unconnected-pin")
    found = [f for f in built.findings if f.code in codes or f.level == "error"]
    return [f for f in found if f.code not in unused]


def found(tmp_path: Path, text: str) -> list[Finding]:
    """Return `about()` of the build of *text*, after a check that its order changes nothing."""
    path, lock = tmp_path / "panel.py", tmp_path / "none" / "ferrule.lock"
    path.write_text(text, "utf-8")
    built = about(ferrule.build(ferrule.record(path), lock=lock))
    turned = about(ferrule.build(reverse(ferrule.record(path)), lock=lock))
    assert sorted((f.message, str(f.hint)) for f in built) == sorted(
        (f.message, str(f.hint)) for f in turned
    )
    return built


APART = (
    "no wire joins the two supplies, so it gets no current, or its current returns through "
    "the ground"
)
HINT = (
    " between the two sides of one supply. If the two are meant to be one supply, tie the minus "
    "outputs of the two power supplies with a wire, or declare the rails in one Rail.supply()"
)
GROUNDS = {
    "not grounded": "",
    "both grounded": "with power(AN): feed(PE)\nwith power(BN): feed(PE)",
}


@pytest.mark.parametrize(
    ("part", "kinds", "feed", "back", "ground"),
    cross({name: name for name in PARTS}, KINDS, FEEDS, RETURNS, GROUNDS),
)
def test_a_part_between_two_supplies_that_no_wire_joins_gets_a_warning(
    tmp_path: Path,
    part: str,
    kinds: tuple[str, str],
    feed: tuple[str, str],
    back: tuple[str, str],
    ground: str,
) -> None:
    (only,) = found(tmp_path, two_sides(part, kinds, feed, back, ground))
    assert (only.code, only.level) == ("supplies-apart", "warning")
    name, at = ("PLC1.x[1]", " at PLC1:C1") if part == "input" else ("PL1", "")
    one = "A" if kinds[0] == "rails" else "A (AS:+)"
    two = "BN" if kinds[1] == "rails" else "BN (BS:-)"
    assert only.message == f"{name} has {one} on one side and {two}{at} on the other, and {APART}"
    assert only.hint == f"wire {name}{HINT}"


@pytest.mark.parametrize(
    ("part", "kinds", "feed", "back"),
    cross({name: name for name in PARTS}, KINDS, FEEDS, RETURNS),
)
def test_a_part_between_two_joined_supplies_gets_no_warning(
    tmp_path: Path, part: str, kinds: tuple[str, str], feed: tuple[str, str], back: tuple[str, str]
) -> None:
    assert not found(tmp_path, two_sides(part, kinds, feed, back, FUSE_TIE))


# A lamp of 120 V or 24 V between the AC supply L, N, the DC supply A, AN and the UPS U, UN. The
# N, the AN and the UN are grounded. The voltage of the first two lamps is right.
GROUNDED = {
    "L to 0 V": ("120vac", "L", "AN", "L on one side and AN (AS:-)"),
    "24 V to N": ("24vdc", "A", "N", "A (AS:+) on one side and N"),
    "0 V to N": ("24vdc", "AN", "N", "AN (AS:-) on one side and N"),
    "L to the line of a UPS": ("120vac", "L", "U", "L on one side and U"),
}


@pytest.mark.parametrize(("volts", "feed", "ret", "sides"), GROUNDED.values(), ids=GROUNDED)
def test_a_load_that_returns_through_the_ground_gets_a_warning(
    tmp_path: Path, volts: str, feed: str, ret: str, sides: str
) -> None:
    text = drawing(
        f'{PS1}\n{UPS}\nPL1 = PilotLight("PL1", volts="{volts}")',
        "with power(L, ret=N): load(AS)\nwith power(N): feed(PE)\nwith power(AN): feed(PE)\n"
        f"with power(UN): feed(PE)\nwith power({feed}, ret={ret}): load(PL1)",
    )
    (only,) = found(tmp_path, text)
    assert (only.code, only.level) == ("supplies-apart", "warning")
    assert only.message == f"PL1 has {sides} on the other, and {APART}"


PS1 = SUPPLIES["outputs"][0].format("A")
# A second supply whose minus is on the minus of the first.
TIED = SUPPLIES["outputs"][0].format("B").replace("(Earth, PE)", '(Earth, PE).pin("-", AN)')
FED = "with power(L, ret=N): load(AS)\nwith power(L, ret=N): load(BS)"
T1 = (
    'T1 = Transformer("T1", primary="120vac", secondary="24vac")\nX1, X2 = T1.x1("X1"), T1.x2("X2")'
)
PL1, PL2 = 'PL1 = PilotLight("PL1")', 'PL2 = PilotLight("PL2")'
UPS = 'U, UN = Rail.supply("U", neutral="UN", volts="120vac")'
INPUT = CLICK.format('"X2..X8", "Y1..Y6", "V1", "C0"') + '.pin("C1", AN)'

# Ordinary panels, each with its devices and its sheet.
QUIET = {
    "a load between two lines of one supply": (
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\nPL1 = PilotLight("PL1")',
        "with power(L1, ret=L2): load(PL1)",
    ),
    "a dry contact of another panel": (
        f'{PS1}\n{PL1}\nwith Location("Other"): K1 = Pushbutton("K1", contacts="NO")',
        "with power(L, ret=N): load(AS)\nwith power(A, ret=AN), wire(TB1.F, K1, TB1.R): load(PL1)",
    ),
    "a minus tied by a .pin()": (
        f"{PS1}\n{TIED}\n{PL1}",
        f"{FED}\nwith power(B, ret=AN): load(PL1)",
    ),
    "minuses tied on a bank": (
        f"{PS1}\n{POWER.format('B')}; B = BS.pos('B')\n{PL1}",
        f"{FED}\nwith power(AN): feed(TB1.F)\nwith power(BS['-']): feed(TB1.F)\n"
        "with power(B, ret=AN): load(PL1)",
    ),
    "a grounded secondary": (
        f"{T1}\n{PL1}",
        "with power(L, N): load(T1)\nwith power(X2): feed(PE)\nwith power(X1, ret=X2): load(PL1)",
    ),
    "a floating secondary": (
        f"{T1}\n{PL1}",
        "with power(L, N): load(T1)\nwith power(X1, ret=X2): load(PL1)",
    ),
    "a rail whose other side is not declared": (
        f'(H,) = Rail.supply("H", volts="120vac")\n{PL1}',
        "with power(H, ret=N): load(PL1)",
    ),
    "a part that two supplies feed through contacts": (
        f"{UPS}\n{PL1}",
        "with power(L), wire(PB1): feed(TB1.F)\nwith power(U), wire(PB2): feed(TB1.F)\n"
        "with power(TB1.F, ret=N): load(PL1)",
    ),
    "a transmitter on the supply of the input": (
        f'{PS1}\n{INPUT}\nPT1 = Transmitter("PT1")',
        "with power(L, ret=N): load(AS)\nwith power(A, ret=AN): load(PT1)\n"
        "with power(PT1.out): sense(PLC1.x[1])",
    ),
    "a signal loop with a supply of its own": (
        f'{PS1}\n{TIED}\n{INPUT}\nPT1 = LoopTransmitter("PT1")',
        f"{FED}\nwith power(B), wire(PT1): sense(PLC1.x[1])",
    ),
}


@pytest.mark.parametrize(("devices", "sheet"), list(QUIET.values()), ids=list(QUIET))
def test_an_ordinary_panel_gets_no_finding(tmp_path: Path, devices: str, sheet: str) -> None:
    assert not found(tmp_path, drawing(devices, sheet))


def drive(dcm: str, inputs: str, relay: str = "") -> str:
    """Return a drive with a 24 V output, whose 0 V pin *dcm* is on AN, and its 480 V supply.

    *inputs* declares the group of its input. *relay* is the rail that feeds the common of its
    relay, or empty when the relay is spare.
    """
    pins, spare = (f', "RC": {relay}', "") if relay else ("", ', "r1"')
    return (
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
        'class Vfd(Drive):\n    west = "R/L1 S/L2 T/L3 PE +24V DCM FWD"\n    east = "U/T1 V/T2 W/T3 RA RC"\n'
        f'    v24 = Source("+24V")\n    dcm = {dcm}\n    fwd = Input("FWD")\n'
        f'    r1 = Through("RC", "RA")\n    outs = Group("r1", common="RC")\n    {inputs}\n'
        f'VFD1 = Vfd("VFD1").pin({{Earth: PE, "DCM": AN{pins}}}).spare("output"{spare})'
    )


PLAIN, RETURN = 'Pin("DCM")', 'Pin("DCM", function="Return")'
FWD = 'inputs = Group("fwd", common="DCM")'
OWN_FEED = (
    "with power(L1, L2, L3): load(VFD1)\nwith power(VFD1.v24), wire(PB1): sense(VFD1.fwd)\n"
    "with power(VFD1.v24, ret=AN): load(PL1)"
)
# Devices that feed a part from their own 24 V, or from their own analog output. The 0 V of each
# is on AN.
OWN = {
    "a drive with a plain common": (drive(PLAIN, FWD), OWN_FEED),
    "a drive with a Return common": (drive(RETURN, FWD), OWN_FEED),
    "a drive with a Return pin in no group": (drive(RETURN, ""), OWN_FEED),
    "a drive with a plain pin in no group": (drive(PLAIN, ""), OWN_FEED),
    "an analog card": (
        'class Ao(PlcModule):\n    v1 = Source("V1+")\n    com = Pin("COM")\n'
        'AO1 = Ao("AO1").pin("COM", AN)',
        "with power(AO1.v1, ret=AN): load(PL1)",
    ),
    "an analog card whose input returns to its 0 V": (
        'class Aio(PlcModule):\n    v1 = Source("V1+")\n    ai = Input("AI", Return("COM"))\n'
        'AO1 = Aio("AO1").pin("COM", AN).spare("AI")',
        "with power(AO1.v1, ret=AN): load(PL1)",
    ),
    "an AC PLC with NPN inputs": (
        'class Plc(PlcModule):\n    terminals = ("L", "N", "24V", "0V", "1M", "I0")\n'
        '    logic = Load("L", Return("N"))\n    v24 = Source("24V")\n'
        '    m = Pin("0V")\n    i0 = Input("I0")\n    ins = Group("i0", common="1M")\n'
        'PLC1 = Plc("PLC1").pin({"L": L, "N": N, "0V": AN})\nPLC1.pin("1M", PLC1.v24)',
        "with power(AN), wire(PB1): sense(PLC1.i0)\nwith power(A, ret=AN): load(PL1)",
    ),
}


@pytest.mark.parametrize(("devices", "rows"), OWN.values(), ids=OWN)
@pytest.mark.parametrize("ground", ["", "\nwith power(AN): feed(PE)"])
def test_a_device_that_feeds_a_part_itself_gets_no_warning(
    tmp_path: Path, devices: str, rows: str, ground: str
) -> None:
    text = drawing(f"{PS1}\n{PL1}\n{devices}", f"with power(L, ret=N): load(AS)\n{rows}{ground}")
    assert not found(tmp_path, text)


@pytest.mark.parametrize("group", [FWD, ""])
def test_the_relay_common_of_a_drive_joins_no_supplies(tmp_path: Path, group: str) -> None:
    text = drawing(
        f"{PS1}\n{PL1}\n{PL2}\n{drive(PLAIN, group, relay='L')}",
        f"with power(L, ret=N): load(AS)\n{OWN_FEED.replace('PL1', 'PL2')}\n"
        "with power(L, ret=AN), wire(VFD1.r1): load(PL1)",
    )
    (only,) = found(tmp_path, text)
    assert only.message == f"PL1 has L on one side and AN (AS:-) on the other, and {APART}"


def test_the_loads_between_two_supplies_share_one_finding(tmp_path: Path) -> None:
    text = drawing(
        f'{UPS}\n{PL1}\n{PL2}\nPL10 = PilotLight("PL10")',
        "with power(L, ret=UN):\n    load(PL1)\n    load(PL10)\nwith power(L, ret=UN): load(PL2)",
    )
    (only,) = found(tmp_path, text)
    assert only.message == (
        "PL1, PL2 and PL10 have L on one side and UN on the other, and no wire joins the two "
        "supplies, so they get no current, or their current returns through the ground"
    )
    assert [caret_text(only, i) for i in range(len(only.frames))] == ["UN", "UN"]
    assert only.hint == f"wire PL1, PL2 and PL10{HINT}"


def test_a_motor_with_one_line_of_another_supply_gets_a_warning(tmp_path: Path) -> None:
    lines = 'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")'
    text = drawing(
        f'{lines}\nMTR1 = Motor("MTR1").pin(Earth, PE)', "with power(L, L2, L3): load(MTR1)"
    )
    (only,) = found(tmp_path, text)
    assert only.message == f"MTR1 has L on one side and L2 and L3 on the other, and {APART}"


def test_the_finding_about_an_input_points_at_its_row(tmp_path: Path) -> None:
    text = two_sides(
        "input", ("rails", "rails"), FEEDS["from the supply"], RETURNS["to the supply"]
    )
    (only,) = found(tmp_path, text)
    assert caret_text(only).startswith("PLC1.x")
