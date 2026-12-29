"""Use each of the five types on a row. The sheets illustrate terminal roles only."""

from pathlib import Path

from test_build import build_all

from ferrule.grid.page import package
from ferrule.style import PRESETS

DRAWING = """\
from ferrule import *
from ferrule.hardware.generic import *

POLES = ("1L1", "3L2", "5L3", "2T1", "4T2", "6T3")
with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    P, N = Rail.supply("24V", "0V", volts="24vdc")
    PE = Rail.earth("PE")
    drive = Drive("VFD1").pin(Earth, PE)
    starter = SoftStarter("SS1").spare("Run")
    monitor = MonitoringRelay("PM1")
    safety = SafetyRelay("SR1").spare("33", "34", "41", "42")
    ssr = SolidStateRelay("SSR1")
    m1 = Motor("M1").pin(Earth, PE)
    m2 = Motor("M2").pin(Earth, PE)
    stop = EStop("ES1", contacts="NC NC")
    start = Pushbutton("PB1", contacts="NO")
    horn = Horn("H1")
    reset = Pushbutton("PB2", contacts="NO")
    k1, k2 = [Contactor(f"K{i}", aux="NC").spare(*POLES) for i in (1, 2)]

with Sheet("Power"):
    with power(L1, L2, L3):
        load(drive)
        with wire(starter): load(m2)
        load(monitor)
    with power(drive.output): load(m1)

with Sheet("Controls"):
    with power(P, ret=N):
        load(safety)
        load(starter)
        with wire(monitor.no): load(ssr)
        with wire(safety.out1): load(k1)
        with wire(safety.out2): load(k2)
    with power(P):
        with wire(start): sense(starter.start)
    with power(safety.s11):
        sense(safety.s52)
        with wire(stop.contact[1].nc):
            sense(safety.s12)
            with wire(reset, k1.aux.nc, k2.aux.nc): sense(safety.reset)
    with power(safety.s21):
        with wire(stop.contact[2].nc): sense(safety.s22)
    with power(L1, ret=L2):
        with wire(ssr): load(horn)
"""


def test_drive_starter_and_relays_on_power_and_control_sheets(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, DRAWING)
    assert not built.findings
    ends = {(str(w.start), str(w.end)) for w in built.wires}
    for i, (line, motor) in enumerate(zip("RST", "UVW", strict=True), 1):
        assert (f"L{i}", f"VFD1:{line}/L{i}") in ends
        assert (f"VFD1:{motor}/T{i}", f"M1:T{i}") in ends
        assert (f"L{i}", f"SS1:{2 * i - 1}L{i}") in ends
        assert (f"SS1:{2 * i}T{i}", f"M2:T{i}") in ends
        assert (f"L{i}", f"PM1:L{i}") in ends
    assert ends >= {
        ("PE", "VFD1:PE"),
        ("24V", "SS1:A1"),
        ("0V", "SS1:A2"),
        ("PB1:14", "SS1:ST"),
        ("24V", "SR1:A1"),
        ("0V", "SR1:A2"),
        ("SR1:S11", "ES1:11"),
        ("ES1:12", "SR1:S12"),
        ("SR1:S21", "ES1:21"),
        ("ES1:22", "SR1:S22"),
        ("24V", "SR1:13"),
        ("SR1:14", "K1:A1"),
        ("SR1:24", "K2:A1"),
        # Figure 1 of the MSR127 sheet: the jumper, and the reset circuit from the point of S12 to S34.
        ("SR1:S11", "SR1:S52"),
        ("ES1:12", "PB2:13"),
        ("PB2:14", "K1:11"),
        ("K1:12", "K2:11"),
        ("K2:12", "SR1:S34"),
        ("24V", "PM1:11"),
        ("PM1:14", "SSR1:3"),
        ("0V", "SSR1:4"),
        ("L1", "SSR1:1"),
        ("SSR1:2", "H1:A1"),
    }
    for preset in ("us", "iec"):
        pages = package(built, PRESETS[preset])
        assert not pages.findings
        # No show= lists the drive and the relays, so their figures are on the sheet "Devices".
        assert {page.number for page in pages.pages} == {2, 3, 4}


# Each contact here feeds a horn of its own.
CONTACTS = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    P, N = Rail.supply("24V", "0V", volts="24vdc")
    starter = SoftStarter("SS1").spare("1L1", "3L2", "5L3", "2T1", "4T2", "6T3", "ST")
    monitor = MonitoringRelay("PM1").spare("14")
    safety = SafetyRelay("SR1").spare("S11", "S12", "S21", "S22", "S52", "S34", "13", "14", "23", "24")
    h1, h2, h3, h4 = [Horn(f"H{i}") for i in range(1, 5)]

with Sheet("Power"):
    with power(L1, L2, L3): load(monitor)

with Sheet("Controls"):
    with power(P, ret=N):
        load(starter)
        load(safety)
        with wire(starter.run): load(h1)
        with wire(monitor.nc): load(h2)
        with wire(safety.out3): load(h3)
        with wire(safety.aux.nc): load(h4)
"""


def test_the_other_contacts_on_rows(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, CONTACTS)
    assert not built.findings
    ends = {(str(w.start), str(w.end)) for w in built.wires}
    assert ends >= {
        # The run contact starts at A1, which the control supply already feeds.
        ("24V", "SS1:A1"),
        ("SS1:Run", "H1:A1"),
        ("24V", "PM1:11"),
        ("PM1:12", "H2:A1"),
        ("24V", "SR1:33"),
        ("SR1:34", "H3:A1"),
        ("24V", "SR1:41"),
        ("SR1:42", "H4:A1"),
    }
    for preset in ("us", "iec"):
        pages = package(built, PRESETS[preset])
        assert not pages.findings
        # No show= lists the three relays, so their figures are on the sheet "Devices".
        assert {page.number for page in pages.pages} == {2, 3, 4}
