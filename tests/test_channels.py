"""The rows of a safety relay's two channels, wired as panels wire them and with one mistake each.

`SafetyRelay` states that one channel needs S12, and the other one S52 and S22. S21 feeds
S22, and S11 feeds the other two. A right drawing gives no warning. The labels of the types
that a test declares come from no datasheet.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import class_mistake
from test_build import build_all, caret_text

import ferrule
from ferrule.findings import Finding

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import ECX1030
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Input, Load, Source
MAIN = Location("Main")
FIELD = Location("Field")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
"""
RELAY = (
    'SR1 = SafetyRelay("SR1").spare("13", "14", "23", "24", "33", "34", "41", "42", "S34"{spare})'
)
WITH_RESET = RELAY.replace(', "S34"', "")
SPARE_2 = '.spare("contact[2]")\n'
ES1 = '    ES1 = EStop("ES1", contacts="NC NC")\n'
ES1_ONE = '    ES1 = EStop("ES1")\n'
ES1_SPARE = ES1.replace("\n", SPARE_2)
ES2 = '    ES2 = EStop("ES2", contacts="NC NC")\n'
GS1 = '    GS1 = Pushbutton("GS1", contacts="NC NC")\n'
GS1_SPARE = GS1.replace("\n", SPARE_2)
KS1 = '    KS1 = Pushbutton("KS1", contacts="NO")\n'
LS1 = '    LS1 = LimitSwitch("LS1")\n'
LS2 = '    LS2 = LimitSwitch("LS2")\n'
LS3 = '    LS3 = LimitSwitch("LS3")\n'
CR1 = '    CR1 = ControlRelay("CR1")\n'
K1 = '    K1 = Contactor("K1", aux="NC NC").spare("coil", "poles")\n'
PB2 = '    PB2 = Pushbutton("PB2", contacts="NO")\n'
PB3 = '    PB3 = Pushbutton("PB3", contacts="NO")\n'


def drawing(field: str, rows: str, spare: str = "", relay: str = RELAY, head: str = "") -> str:
    """Return a drawing with the devices *field* and the rows *rows* of the relay SR1.

    S52 of a `SafetyRelay` is joined to S11, unless *rows* or *spare* names it.
    """
    if "SafetyRelay(" in relay and "SR1.s52" not in rows and "S52" not in spare:
        rows += "with power(SR1.s11): sense(SR1.s52)\n"
    body = "".join(f"    {line}\n" for line in rows.strip("\n").split("\n"))
    return (
        f"{HEAD}{head}with MAIN:\n    {relay.format(spare=spare)}\n"
        f'with FIELD:\n{field}    pass\nwith Sheet("S"):\n'
        f"    with power(P, ret=N): load(SR1)\n{body}"
    )


def way(kind: str, tag: str, other: str, end: str) -> str:
    """Return the hint that names both ways to put a second contact in series with *end*."""
    article = "an" if kind == "NC" else "a"
    return (
        f"add {article} {kind} contact to {tag}, or use {other} with a second {kind} contact, "
        f"and put that contact in series with {end}"
    )


# The circuits that the makers print.
# Rockwell catalog S117-CA001A-EN-P, page 5-27, "Typical Wiring Diagrams" of the MSR127:
# https://vecto-bsp-virginia.s3.us-east-1.amazonaws.com/product/3807/documents/440r-n23126.pdf/440rn23126.pdf
# Pilz PNOZ X9P, page 4 of the manual. The relay has the same input terminals:
# https://www.manualslib.com/manual/2192559/Pilz-Pnoz-X9p.html?page=4
PRINTED = {
    "Rockwell: light curtain, monitored manual reset": drawing(
        '    LC1 = Sensor("LC1", contacts="NO NO")\n' + PB2 + K1,
        """
with power(P, ret=SR1.s21):
    with wire(LC1.contact[1]): sense(SR1.s52)
    with wire(LC1.contact[2]):
        sense(SR1.s12)
        with wire(PB2, K1.aux[1].nc, K1.aux[2].nc): sense(SR1.reset)
with power(SR1.s21): sense(SR1.s22)
""",
        spare=', "S11"',
        relay=WITH_RESET,
    ),
    "Rockwell: single channel e-stop, automatic reset": drawing(
        ES1_ONE,
        """
with power(SR1.s11), wire(ES1.nc), chain():
    sense(SR1.s52)
    sense(SR1.s12)
    sense(SR1.reset)
with power(SR1.s21): sense(SR1.s22)
""",
        relay=WITH_RESET,
    ),
    "Rockwell: dual channel e-stop, monitored manual reset": drawing(
        ES1 + PB2 + K1,
        """
with power(SR1.s11):
    sense(SR1.s52)
    with wire(ES1.contact[1].nc):
        sense(SR1.s12)
        with wire(PB2, K1.aux[1].nc, K1.aux[2].nc): sense(SR1.reset)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
        relay=WITH_RESET,
    ),
    "Rockwell: dual channel safety gates, automatic reset": drawing(
        LS1 + LS2 + K1,
        """
with power(SR1.s11):
    sense(SR1.s52)
    with wire(LS1.no):
        sense(SR1.s12)
        with wire(K1.aux[1].nc, K1.aux[2].nc): sense(SR1.reset)
with power(SR1.s21), wire(LS2.no): sense(SR1.s22)
""",
        relay=WITH_RESET,
    ),
    "Pilz: single-channel": drawing(
        ES1_ONE,
        """
with power(SR1.s11), wire(ES1.nc):
    sense(SR1.s12)
    sense(SR1.s52)
with power(SR1.s21): sense(SR1.s22)
""",
    ),
    "Pilz: two-channel without detection of shorts across the contacts": drawing(
        ES1,
        """
with power(SR1.s11):
    with wire(ES1.contact[1].nc): sense(SR1.s12)
    with wire(ES1.contact[2].nc): sense(SR1.s52)
with power(SR1.s21): sense(SR1.s22)
""",
    ),
    "Pilz: two-channel with detection of shorts across the contacts": drawing(
        ES1,
        """
with power(SR1.s11):
    sense(SR1.s52)
    with wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
}

# Other drawings that give no warning.
QUIET = {
    "two e-stops in series": drawing(
        ES1 + ES2,
        """
with power(SR1.s11), wire(ES1.contact[1].nc, ES2.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc, ES2.contact[2].nc): sense(SR1.s22)
""",
    ),
    "an e-stop and a gate switch in series, in another order in each channel": drawing(
        ES1 + GS1,
        """
with power(SR1.s11), wire(ES1.contact[1].nc, GS1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(GS1.contact[2].nc, ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
    "an e-stop in both channels and two switches on one gate": drawing(
        ES1 + LS1 + LS2,
        """
with power(SR1.s11), wire(ES1.contact[1].nc, LS1.no): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc, LS2.no): sense(SR1.s22)
""",
    ),
    # The build can't tell which of LS1 and LS3 is on the gate of LS2.
    "two switches in one channel and one in the other": drawing(
        LS1 + LS2 + LS3,
        """
with power(SR1.s11), wire(LS1.no, LS3.no): sense(SR1.s12)
with power(SR1.s21), wire(LS2.no): sense(SR1.s22)
""",
    ),
    "contact blocks on the e-stop": drawing(
        '    ES1 = EStop("ES1").mount([ECX1030(), ECX1030()])\n',
        """
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
    "terminals and a cable": drawing(
        ES1,
        """
with power(SR1.s11), wire(TB1[1], CBL1[1], ES1.contact[1].nc, CBL1[2], TB1[2]): sense(SR1.s12)
with power(SR1.s21), wire(TB1[3], CBL1[3], ES1.contact[2].nc, CBL1[4], TB1[4]): sense(SR1.s22)
""",
        head='with MAIN: TB1 = Strip("TB1", T=Terminals(4))\n'
        'CBL1 = Cable("CBL1", cores=4, ends=(MAIN, FIELD))\n',
    ),
    "a jumper in place of each channel": drawing(
        "",
        """
with power(SR1.s11): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
""",
    ),
    "plain 24 V in place of the test outputs": drawing(
        ES1,
        """
with power(P): sense(SR1.s52)
with power(P), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(P), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
        spare=', "S11", "S21"',
    ),
    "a spare channel": drawing(
        ES1,
        "with power(SR1.s11), wire(ES1.contact[1].nc, ES1.contact[2].nc): sense(SR1.s12)",
        spare=', "S21", "S22", "S52"',
    ),
    "a spare relay": drawing("", "", spare=', "S11", "S12", "S21", "S22", "S52"'),
    "a fuse in one channel": drawing(
        ES1 + '    FU1 = Fuse("FU1")\n',
        """
with power(SR1.s11), wire(FU1, ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
    "a key that bypasses the gate switch in one channel": drawing(
        GS1 + KS1,
        """
with power(SR1.s11), chain(), wire(Or(GS1.contact[1].nc, KS1)): sense(SR1.s12)
with power(SR1.s21), wire(GS1.contact[2].nc): sense(SR1.s22)
""",
    ),
    "the contacts of two other relays": drawing(
        '    CR1 = ControlRelay("CR1").spare("coil")\n'
        '    CR2 = ControlRelay("CR2").spare("coil")\n',
        """
with power(SR1.s11), wire(CR1): sense(SR1.s12)
with power(SR1.s21), wire(CR2): sense(SR1.s22)
""",
    ),
    "one e-stop with four contacts for two relays": drawing(
        '    ES1 = EStop("ES1", contacts="NC NC NC NC")\n',
        """
with power(P, ret=N): load(SR2)
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
with power(SR2.s11): sense(SR2.s52)
with power(SR2.s11), wire(ES1.contact[3].nc): sense(SR2.s12)
with power(SR2.s21), wire(ES1.contact[4].nc): sense(SR2.s22)
""",
        head=f"with MAIN: {RELAY.format(spare='').replace('SR1', 'SR2')}\n",
    ),
}


@pytest.mark.parametrize("text", [*PRINTED.values(), *QUIET.values()], ids=[*PRINTED, *QUIET])
def test_a_right_drawing_gives_no_warning(tmp_path: Path, text: str) -> None:
    _, built = build_all(tmp_path, text)
    assert [str(f) for f in built.findings if f.level != "info"] == []


Said = tuple[str, list[str], str]


def only(fed: str, *rest: str, tag: str = "ES1") -> str:
    """Return the message that *tag* breaks the channel of *fed*, and not the one of *rest*."""
    others = " and ".join(f"SR1:{each}" for each in rest)
    verb = "is" if len(rest) == 1 else "are"
    return f"SR1:{fed} is fed through a contact of {tag}, and {others} {verb} not."


def wrong(output: str, fed: str, own: str) -> str:
    """Return the message that *output* feeds the input *fed*, whose own test output is *own*."""
    return f"SR1:{output} feeds SR1:{fed}, and SR1:{fed} has a test output of its own, SR1:{own}."


S11_FEEDS_S22 = (
    wrong("S11", "S22", "S21"),
    ["SR1.s22", "SR1.s11"],
    "feed SR1.s22 from SR1.s21 only",
)
S11_FEEDS_S22_SPARE = (
    *S11_FEEDS_S22[:2],
    "take SR1.s21 out of .spare(), and feed SR1.s22 from it only",
)
S21_FEEDS_S12 = (
    wrong("S21", "S12", "S11"),
    ["SR1.s12", "SR1.s21"],
    "feed SR1.s12 from SR1.s11 only",
)

# Each drawing, with the message, the words at each caret and the hint of each warning.
WARNED: dict[str, tuple[str, list[Said]]] = {
    # The mistake that issue 255 names.
    "S52 joined to S11, S21 joined to S22, and an e-stop on the way to S12": (
        drawing(
            ES1,
            """
with power(SR1.s11):
    sense(SR1.s52)
    with wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "put ES1.contact[2].nc in series with SR1.s22",
            )
        ],
    ),
    "the second contact is a spare": (
        drawing(
            ES1_SPARE,
            """
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "take ES1.contact[2].nc out of .spare(), and put it in series with SR1.s22",
            )
        ],
    ),
    "the first channel has no contact": (
        drawing(
            ES1_ONE,
            """
with power(SR1.s11): sense(SR1.s12)
with power(SR1.s21), wire(ES1.nc): sense(SR1.s22)
""",
        ),
        [
            (
                only("S22", "S12"),
                ["ES1.nc", "SR1.s12"],
                way("NC", "ES1", "an e-stop", "SR1.s12"),
            )
        ],
    ),
    "two of four contacts in one channel": (
        drawing(
            '    ES1 = EStop("ES1", contacts="NC NC NC NC").spare("contact[4]")\n',
            """
with power(SR1.s11), wire(ES1.contact[1].nc, ES1.contact[2].nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "put ES1.contact[3].nc in series with SR1.s22",
            )
        ],
    ),
    "both contacts in one channel": (
        drawing(
            ES1,
            """
with power(SR1.s11), wire(ES1.contact[1].nc, ES1.contact[2].nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "move ES1.contact[2].nc, so that it is in series with SR1.s22",
            )
        ],
    ),
    "a contact on the way to each input of the second channel": (
        drawing(
            ES1,
            """
with power(SR1.s11):
    sense(SR1.s12)
    with wire(ES1.contact[1].nc): sense(SR1.s52)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
        ),
        [
            (
                only("S52", "S12"),
                ["ES1.contact[1].nc", "SR1.s12"],
                "move ES1.contact[2].nc, so that it is in series with SR1.s12",
            )
        ],
    ),
    "the other contact is in another row": (
        drawing(
            ES1 + CR1.replace("\n", '.spare("contact")\n'),
            """
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
with power(P, ret=N), wire(ES1.contact[2].nc): load(CR1)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                way("NC", "ES1", "an e-stop", "SR1.s22"),
            )
        ],
    ),
    "one contact feeds the rows of both channels": (
        drawing(
            GS1_SPARE + ES1,
            """
with power(P), wire(GS1.contact[1].nc):
    with wire(ES1.contact[1].nc): sense(SR1.s12)
    sense(SR1.s22)
""",
            spare=', "S11", "S21", "S52"',
        ),
        [
            (
                only("S12", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "put ES1.contact[2].nc in series with SR1.s22",
            )
        ],
    ),
    "one channel leaves out the e-stop of a series": (
        drawing(
            ES1_SPARE + GS1,
            """
with power(SR1.s11), wire(ES1.contact[1].nc, GS1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(GS1.contact[2].nc): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                "take ES1.contact[2].nc out of .spare(), and put it in series with SR1.s22",
            )
        ],
    ),
    "an e-stop in each channel": (
        drawing(
            ES1_ONE + ES1_ONE.replace("ES1", "ES2"),
            """
with power(SR1.s11), wire(ES1.nc): sense(SR1.s12)
with power(SR1.s21), wire(ES2.nc): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.nc", "SR1.s22"],
                way("NC", "ES1", "an e-stop", "SR1.s22"),
            ),
            (
                only("S22", "S12", tag="ES2"),
                ["ES2.nc", "SR1.s12"],
                way("NC", "ES2", "an e-stop", "SR1.s12"),
            ),
        ],
    ),
    "an e-stop in one channel, beside two switches on one gate": (
        drawing(
            ES1_ONE + LS1 + LS2,
            """
with power(SR1.s11), wire(ES1.nc, LS1.no): sense(SR1.s12)
with power(SR1.s21), wire(LS2.no): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.nc", "SR1.s22"],
                way("NC", "ES1", "an e-stop", "SR1.s22"),
            )
        ],
    ),
    "plain 24 V, with a contact in one channel": (
        drawing(
            ES1,
            """
with power(P):
    with wire(ES1.contact[1].nc): sense(SR1.s12)
    sense(SR1.s52)
with power(SR1.s21): sense(SR1.s22)
""",
            spare=', "S11"',
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s52"],
                "put ES1.contact[2].nc in series with SR1.s52",
            )
        ],
    ),
    "a relay that the e-stop drives is in one channel": (
        drawing(
            ES1 + CR1,
            """
with power(P, ret=N), wire(ES1.contact[2].nc): load(CR1)
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(CR1): sense(SR1.s22)
""",
        ),
        [
            (
                only("S12", "S52", "S22"),
                ["ES1.contact[1].nc", "SR1.s22"],
                way("NC", "ES1", "an e-stop", "SR1.s22"),
            ),
            (
                only("S22", "S12", tag="CR1"),
                ["CR1", "SR1.s12"],
                way("NO", "CR1", "a relay", "SR1.s12"),
            ),
        ],
    ),
    # A contact in the reset circuit is not on the way to an input. So it is no second switch
    # of a gate, and it doesn't count as the second contact of its own device.
    "two reset buttons in parallel after the input": (
        drawing(
            ES1 + GS1_SPARE + PB2 + PB3,
            """
with power(SR1.s11), wire(ES1.contact[1].nc):
    sense(SR1.s12)
    with wire(Or(PB2, PB3)): sense(SR1.reset)
with power(SR1.s21), wire(ES1.contact[2].nc, GS1.contact[1].nc): sense(SR1.s22)
""",
            relay=WITH_RESET,
        ),
        [
            (
                only("S22", "S12", tag="GS1"),
                ["GS1.contact[1].nc", "SR1.s12"],
                "take GS1.contact[2].nc out of .spare(), and put it in series with SR1.s12",
            )
        ],
    ),
    "the device has a contact in a loop after the input": (
        drawing(
            ES1 + PB2 + K1,
            """
with power(SR1.s11), wire(ES1.contact[1].nc):
    sense(SR1.s12)
    with wire(Or(PB2, K1.aux[1].nc)): sense(SR1.reset)
with power(SR1.s21), wire(ES1.contact[2].nc, K1.aux[2].nc): sense(SR1.s22)
""",
            relay=WITH_RESET,
        ),
        [
            (
                only("S22", "S12", tag="K1"),
                ["K1.aux[2].nc", "SR1.s12"],
                way("NC", "K1", "a contactor", "SR1.s12"),
            )
        ],
    ),
    "the device has a contact in a loop before the input": (
        drawing(
            ES1 + PB2 + K1 + '    FU1 = Fuse("FU1")\n',
            """
with power(SR1.s11), wire(ES1.contact[1].nc):
    with wire(FU1): sense(SR1.s12)
    with wire(Or(PB2, K1.aux[1].nc)): sense(SR1.reset)
with power(SR1.s21), wire(ES1.contact[2].nc, K1.aux[2].nc): sense(SR1.s22)
""",
            relay=WITH_RESET,
        ),
        [
            (
                only("S22", "S12", tag="K1"),
                ["K1.aux[2].nc", "SR1.s12"],
                way("NC", "K1", "a contactor", "SR1.s12"),
            )
        ],
    ),
    "a bypass key is no second switch of a gate": (
        drawing(
            GS1 + LS1 + KS1,
            """
with power(SR1.s11), wire(Or(GS1.contact[1].nc, KS1)): sense(SR1.s12)
with power(SR1.s21), wire(GS1.contact[2].nc, LS1.no): sense(SR1.s22)
""",
        ),
        [
            (
                only("S22", "S12", tag="LS1"),
                ["LS1.no", "SR1.s12"],
                way("NO", "LS1", "a device", "SR1.s12"),
            )
        ],
    ),
    "one test output feeds both channels": (
        drawing(
            ES1,
            """
with power(SR1.s11):
    with wire(ES1.contact[1].nc): sense(SR1.s12)
    with wire(ES1.contact[2].nc): sense(SR1.s22)
""",
            spare=', "S21"',
        ),
        [S11_FEEDS_S22_SPARE],
    ),
    "both channels through one contact": (
        drawing(
            ES1_ONE,
            """
with power(SR1.s11), wire(ES1.nc):
    sense(SR1.s12)
    sense(SR1.s22)
    sense(SR1.s52)
""",
            spare=', "S21"',
        ),
        [S11_FEEDS_S22_SPARE],
    ),
    "each test output feeds the input of the other": (
        drawing(
            ES1,
            """
with power(SR1.s21), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s11), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
        ),
        [S21_FEEDS_S12, S11_FEEDS_S22],
    ),
    # S12 and S22 are one point here, so each output feeds both.
    "two rows on S22, and one of them on S12 too": (
        drawing(
            ES1,
            """
with power(SR1.s11), wire(ES1.contact[1].nc):
    sense(SR1.s12)
    sense(SR1.s22)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
        ),
        [S21_FEEDS_S12, S11_FEEDS_S22],
    ),
    "both test outputs feed one input": (
        drawing(
            '    ES1 = EStop("ES1", contacts="NC NC NC")\n',
            """
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s11), wire(ES1.contact[2].nc): sense(SR1.s22)
with power(SR1.s21), wire(ES1.contact[3].nc): sense(SR1.s22)
""",
        ),
        [S11_FEEDS_S22],
    ),
    "a wrong test output, with the other channel on plain 24 V": (
        drawing(
            ES1,
            """
with power(P), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s11), wire(ES1.contact[2].nc): sense(SR1.s22)
""",
            spare=', "S21"',
        ),
        [S11_FEEDS_S22_SPARE],
    ),
}


def shown(found: Finding) -> Said:
    return found.problem, [caret_text(found, i) for i in range(len(found.frames))], found.hint


@pytest.mark.parametrize(("text", "expected"), WARNED.values(), ids=WARNED)
def test_a_mistake_in_one_channel_warns(tmp_path: Path, text: str, expected: list[Said]) -> None:
    _, built = build_all(tmp_path, text)
    # Some of these drawings start three rows at one screw.
    found = [f for f in built.findings if f.level != "info" and f.code != "screw-full"]
    assert sorted(map(shown, found)) == sorted(expected)
    assert {f.level for f in found} == {"warning"}
    codes = {
        "one-channel" if " is fed " in said else "wrong-test-output" for said, _, _ in expected
    }
    assert {f.code for f in found} == codes


def again(closed: str) -> str:
    """Return the hint that asks for a second contact of SS1 that closes in *closed*."""
    kind = f"contact that closes in {closed}"
    return (
        f"add a {kind} to SS1, or use a selector switch with a second {kind}, "
        "and put that contact in series with SR1.s22"
    )


@pytest.mark.parametrize(
    ("contacts", "used", "hint"),
    [
        ("HAND AUTO", "SS1.hand", again("HAND")),
        ("HAND AUTO", "SS1.off_auto", again("OFF or AUTO")),
        ("AUTO HAND HAND", "SS1.hand[2]", "put SS1.hand[3] in series with SR1.s22"),
    ],
)
def test_the_hint_names_a_selector_contact_that_closes_in_the_same_positions(
    tmp_path: Path, contacts: str, used: str, hint: str
) -> None:
    switch = f'    SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="{contacts}")\n'
    rows = f"""
with power(SR1.s11), wire(ES1.contact[1].nc, {used}): sense(SR1.s12)
with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)
"""
    _, built = build_all(tmp_path, drawing(ES1 + switch, rows))
    assert [f.hint for f in built.findings if f.code == "one-channel"] == [hint]


MODULE = "    R1 = RS4N_DE('R1-4').spare('coil[2..4]', 'ch[2..4]')\n"
FIXED = """from ferrule.hardware.automationdirect import RB105_DE, RS4N_DE
from ferrule.parts import Attach
class OneStop(EStop, contacts="NC"): pass
class OneAux(Contactor, aux="NC"): pass
class MyStop(Device):
    estop = True
    contact = Contact(nc=("11", "12"), default=True)
    blocks = Attach(kind="contact-block")
class Twin(Device):
    one = Contact(no=("13", "14"))
    two = Contact(no=("23", "24"))
"""
TWO_NO = '    R1 = ControlRelay("R1", contacts="NO NO")\n'


@pytest.mark.parametrize(
    ("declared", "used", "other", "better", "pair"),
    [
        (MODULE, "R1.ch[1]", "a relay", TWO_NO, "R1.contact[1] R1.contact[2]"),
        (
            '    R1 = RB105_DE("R1")\n',
            "R1",
            "a relay",
            TWO_NO,
            "R1.contact[1] R1.contact[2]",
        ),
        *(
            (
                f'    R1 = {kind}("R1")\n',
                used,
                "a device",
                '    R1 = Twin("R1")\n',
                "R1.one R1.two",
            )
            for kind, used in (("LimitSwitch", "R1.no"), ("Sensor2W", "R1"))
        ),
        (
            '    R1 = MyStop("R1")\n',
            "R1.nc",
            "an e-stop",
            '    R1 = EStop("R1", contacts="NC NC")\n',
            "R1.contact[1].nc R1.contact[2].nc",
        ),
    ],
    ids=["a module", "a relay", "a switch", "a sensor", "an e-stop"],
)
def test_the_hint_names_a_device_with_two_contacts(
    tmp_path: Path, declared: str, used: str, other: str, better: str, pair: str
) -> None:
    coil = {TWO_NO: "R1", MODULE: "R1.coil[1]"}

    def rows(field: str, first: str, second: str) -> str:
        fed = coil.get(field, "R1" if "RB105" in field else "")
        load = f"with power(P, ret=N): load({fed})\n" if fed else ""
        return (
            f"\n{load}with power(SR1.s11), wire({first}): sense(SR1.s12)\n"
            f"with power(SR1.s21){second}: sense(SR1.s22)\n"
        )

    one = drawing(declared, rows(declared, used, ""), head=FIXED)
    _, built = build_all(tmp_path, one)
    (found,) = [f for f in built.findings if f.code == "one-channel"]
    kind = "NC" if used.endswith(".nc") else "NO"
    assert found.hint == way(kind, "R1", other, "SR1.s22")
    # A drawing with the device that the hint names has no finding.
    first, second = pair.split()
    two = drawing(better, rows(better, first, f", wire({second})"), head=FIXED)
    assert codes(tmp_path, two) == []


BLOCK = 'ContactBlock(contacts="NC")'
OPERATOR = ("ES1.nc", "ES1.contact[1].nc", "ES1.contact[2].nc")


@pytest.mark.parametrize(
    ("declared", "other", "mounted", "names"),
    [
        ('OneStop("ES1")', "an e-stop", f'OneStop("ES1").mount({BLOCK})', OPERATOR),
        # The face of a type of the drawing's own.
        ('MyStop("ES1")', "an e-stop", f'MyStop("ES1").mount({BLOCK})', OPERATOR),
        (
            'GCX3226_24("ES1").spare("lamp")',
            "an e-stop",
            f'GCX3226_24("ES1").mount({BLOCK}).spare("lamp")',
            OPERATOR,
        ),
        # The free face is on the back of the block.
        (
            f'EStop("ES1").mount({BLOCK})',
            "an e-stop",
            f'EStop("ES1").mount([{BLOCK}, {BLOCK}])',
            OPERATOR,
        ),
        (
            'Pushbutton("ES1", contacts="NC")',
            "a device",
            f'Pushbutton("ES1", contacts="NC").mount({BLOCK})',
            OPERATOR,
        ),
        (
            'OneAux("ES1").spare("coil", "poles")',
            "a contactor",
            'OneAux("ES1").mount(AuxBlock(aux="NC")).spare("coil", "poles")',
            ("ES1.aux.nc", 'ES1.aux["11..12"].nc', 'ES1.aux["51..52"].nc'),
        ),
    ],
    ids=[
        "an e-stop",
        "an own type",
        "a lit e-stop",
        "a stack of blocks",
        "a pushbutton",
        "a contactor",
    ],
)
def test_the_hint_adds_a_contact_to_a_device_that_takes_a_block(
    tmp_path: Path, declared: str, other: str, mounted: str, names: tuple[str, str, str]
) -> None:
    head = f"from ferrule.hardware.automationdirect import GCX3226_24\n{FIXED}"
    alone, first, second = names
    rows = (
        "\nwith power(SR1.s11), wire({}): sense(SR1.s12)\nwith power(SR1.s21){}: sense(SR1.s22)\n"
    )
    one = drawing(f"    ES1 = {declared}\n", rows.format(alone, ""), head=head)
    _, built = build_all(tmp_path, one)
    hints = [f.hint for f in built.findings if f.code == "one-channel"]
    assert hints == [way("NC", "ES1", other, "SR1.s22")]
    # A drawing with the block has no finding.
    two = drawing(f"    ES1 = {mounted}\n", rows.format(first, f", wire({second})"), head=head)
    assert codes(tmp_path, two) == []


def test_the_hint_adds_a_contact_to_a_sensor_that_can_have_two(tmp_path: Path) -> None:
    rows = """
with power(P, ret=N): load(PX1)
with power(SR1.s11), wire(PX1): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
"""
    _, built = build_all(tmp_path, drawing('    PX1 = Sensor("PX1")\n', rows))
    hints = [f.hint for f in built.findings if f.code == "one-channel"]
    # The output of the sensor feeds S12 from its own 24 V supply, and S11 feeds S52.
    assert hints == [way("NO", "PX1", "a device", "SR1.s52")]


# ── a type of the drawing's own ─────────────────────────────────────────

OWN = """\
class Relay(Device):
    channels = {channels}
    supply = Load("A1", Return("A2"), default=True)
    s11, s21 = Source("Y1"), Source("Y2")
    s12, s22 = Input("X1"), Input("X2")
"""
TWO_OUTPUTS = '({"s12": "s11"}, {"s22": "s21"})'
ONE_OUTPUT = '({"s12": "s11"}, {"s22": "s11"})'


def own(channels: str, field: str, rows: str, spare: str = "") -> str:
    return drawing(
        field,
        rows,
        relay=f'SR1 = Relay("SR1").spare({spare})' if spare else 'SR1 = Relay("SR1")',
        head=OWN.replace("{channels}", channels),
    )


def codes(folder: Path, text: str) -> list[str]:
    _, built = build_all(folder, text)
    return [f.code for f in built.findings if f.level != "info"]


ONE_JUMPERED = """
with power(SR1.s11), wire(ES1.nc): sense(SR1.s12)
with power(SR1.s21): sense(SR1.s22)
"""


GATE = """\
class Gate(Device):
    ch1, ch2 = Contact(no=("11", "12")), Contact(no=("21", "22"))
"""


@pytest.mark.parametrize(
    ("rows", "hint"),
    [
        (
            "with power(SR1.s11), wire(G1.ch1): sense(SR1.s12)\nwith power(SR1.s21): sense(SR1.s22)\n",
            "use a free contact of G1 that opens with it, or use a device with a second NO contact, "
            "and put that contact in series with SR1.s22",
        ),
        (
            "with power(SR1.s11), wire(G1.ch1, G1.ch2): sense(SR1.s12)\n"
            "with power(SR1.s21): sense(SR1.s22)\n",
            "move G1.ch2, so that it is in series with SR1.s22",
        ),
    ],
)
def test_the_hint_for_contacts_that_a_type_declares_one_by_one(
    tmp_path: Path, rows: str, hint: str
) -> None:
    text = own(TWO_OUTPUTS, '    G1 = Gate("G1")\n', rows).replace(
        "class Relay", f"{GATE}class Relay", 1
    )
    _, built = build_all(tmp_path, text)
    assert [f.hint for f in built.findings if f.code == "one-channel"] == [hint]


def test_the_channels_of_an_own_type_are_enough_for_the_rule(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, own(TWO_OUTPUTS, ES1_ONE, ONE_JUMPERED))
    (found,) = [f for f in built.findings if f.level != "info"]
    assert found.code == "one-channel"
    assert found.problem == "SR1:X1 is fed through a contact of ES1, and SR1:X2 is not."


@pytest.mark.parametrize(
    ("pin", "expected"), [("reset", ["supplies-meet"]), ("s12", ["wrong-test-output"])]
)
def test_two_test_outputs_that_meet_at_an_input_get_one_warning(
    tmp_path: Path, pin: str, expected: list[str]
) -> None:
    """The reset input is in no channel, so `wrong-test-output` says nothing about it."""
    rows = (
        f"with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.{pin})\n"
        f"with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.{pin})\n"
    )
    found = codes(tmp_path, drawing(ES1, rows))
    assert [code for code in found if code in ("supplies-meet", "wrong-test-output")] == expected


def test_a_type_with_no_channels_gets_no_rule(tmp_path: Path) -> None:
    assert codes(tmp_path, own("()", ES1_ONE, ONE_JUMPERED)) == []


def test_labels_rename_the_pins_and_keep_the_channels(tmp_path: Path) -> None:
    text = drawing(
        ES1_ONE,
        f"{ONE_JUMPERED}with power(SR1.s11): sense(SR1.s52)\n",
        relay=RELAY.replace("SafetyRelay", "Other"),
        head='class Other(SafetyRelay): labels = {"S11": "Y1", "S12": "Y2"}\n',
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.level != "info"]
    assert found.problem == (
        "SR1:Y2 is fed through a contact of ES1, and SR1:S52 and SR1:S22 are not."
    )


def test_one_output_can_feed_both_channels_of_a_type_that_states_it(tmp_path: Path) -> None:
    rows = """
with power(SR1.s11):
    with wire(ES1.contact[1].nc): sense(SR1.s12)
    with wire(ES1.contact[2].nc): sense(SR1.s22)
"""
    assert codes(tmp_path, own(TWO_OUTPUTS, ES1, rows, '"Y2"')) == ["wrong-test-output"]
    assert codes(tmp_path, own(ONE_OUTPUT, ES1, rows, '"Y2"')) == []
    one = rows.replace("with wire(ES1.contact[2].nc): ", "")
    assert codes(tmp_path, own(ONE_OUTPUT, ES1_SPARE, one, '"Y2"')) == ["one-channel"]


OPTION = """\
@dataclass(kw_only=True)
class Relay(Device):
    two: bool = False
    channels = ({"s12": "s11"}, {"s22": "s21"})
    supply = Load("A1", Return("A2"), default=True)
    s11, s12 = Source("Y1"), Input("X1")

    def define(self):
        more = {"s21": Source("Y2"), "s22": Input("X2")} if self.two else {}
        return super().define() | more
"""


def test_an_option_can_leave_out_a_channel(tmp_path: Path) -> None:
    one = drawing(
        ES1_ONE,
        "with power(SR1.s11), wire(ES1.nc): sense(SR1.s12)",
        relay='SR1 = Relay("SR1")',
        head=OPTION,
    )
    assert codes(tmp_path, one) == []
    two = drawing(ES1_ONE, ONE_JUMPERED, relay='SR1 = Relay("SR1", two=True)', head=OPTION)
    assert codes(tmp_path, two) == ["one-channel"]


FORM = "write a tuple with a dict for each of two or more channels"


@pytest.mark.parametrize(
    ("channels", "said"),
    [
        ('({"s12": "s11"}, {"s22": "s12"})', "'s12' is not a Source part of the type"),
        ('({"s12": "s11"}, {"s23": "s21"})', "'s23' is not an Input part of the type"),
        ('({"S12": "s11"}, {"s22": "s21"})', "'S12' is not an Input part of the type"),
        ('({"s12": "s11"}, {"s22": "s21", "s12": "s11"})', "'s12' stands in two channels"),
        ('{"s12": "s11", "s22": "s21"}', FORM),
        ('({"s12": "s11", "s22": "s21"},)', FORM),
        ('[{"s12": "s11"}, {"s22": "s21"}]', FORM),
        ('({"s12": "s11"}, {})', FORM),
        ('({"s12": "s11"}, {"s22": 5})', FORM),
        ('({"s12": "s11"}, {"s22": ("s11", "s21")})', FORM),
        ('"s11 s12"', FORM),
        ('("s11", "s12")', FORM),
        ("5", FORM),
        ("None", FORM),
    ],
)
def test_channels_that_the_type_cannot_have_are_a_finding(
    tmp_path: Path, channels: str, said: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(own(channels, "", ""), encoding="utf-8")
    assert said in class_mistake(ferrule.record(path))


# ── the order of the file, and what stands beside the channels ──────────


def test_the_order_of_the_rows_changes_no_warning(tmp_path: Path) -> None:
    rows = [
        "with power(SR1.s11), wire(ES1.contact[1].nc, GS1.contact[1].nc): sense(SR1.s12)\n",
        "with power(SR1.s21): sense(SR1.s22)\n",
    ]
    said = []
    for order in (rows, rows[::-1]):
        _, built = build_all(tmp_path, drawing(ES1_SPARE + GS1_SPARE, "".join(order)))
        said.append(sorted((f.code, f.problem, f.hint) for f in built.findings))
    assert said[0] == said[1]
    assert [code for code, _, _ in said[0]].count("one-channel") == 2


def test_a_contact_after_the_input_is_not_in_the_channel(tmp_path: Path) -> None:
    # The second contact of the e-stop is in the reset circuit. It doesn't open S21 to S22.
    rows = """
with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
with power(SR1.s21), wire(GS1.contact[1].nc):
    sense(SR1.s22)
    with wire(ES1.contact[2].nc): sense(SR1.reset)
"""
    text = drawing(ES1 + GS1_SPARE, rows, relay=WITH_RESET)
    assert codes(tmp_path, text) == ["one-channel", "one-channel"]


def test_one_contact_in_the_rows_of_both_channels_is_one_error(tmp_path: Path) -> None:
    rows = """
with power(SR1.s11), wire(ES1.nc): sense(SR1.s12)
with power(SR1.s21), wire(ES1.nc): sense(SR1.s22)
"""
    assert codes(tmp_path, drawing(ES1_ONE, rows)) == ["contact-twice"]


def test_no_text_says_that_a_drawing_is_safe(tmp_path: Path) -> None:
    for text, _ in WARNED.values():
        _, built = build_all(tmp_path, text)
        for found in built.findings:
            if found.code == "screw-full":
                continue  # Its hint can name the type SafetyRelay.
            assert "safe" not in f"{found.code} {found.problem} {found.hint}".lower()
