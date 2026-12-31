from pathlib import Path

import ferrule
from ferrule.built import BuiltProject

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load

class SixLeadMotor(Device):
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings"), "volts": ("volts", "windings")}
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor")

with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    KM = Contactor("KM", hp=10).spare("coil")
    KD = Contactor("KD", hp=10).spare("coil")
    KS = Contactor("KS", hp=10).spare("coil")
    F4 = Breaker("F4", poles=3, amps=2)
    M1 = SixLeadMotor("M1", hp=10, fla=14, volts="480vac").pin(Earth, PE)
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(KM) as (u1, v1, w1): ...
    with power(L2, L3, L1):
        with wire(KD) as (u2, v2, w2): ...
    with power(u2, v2, w2):
        with wire(F4): feed(KS.poles)
    KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])
    M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})
"""


def build(tmp_path: Path) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(HEAD, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def carried(built: BuiltProject) -> dict[str, list[float]]:
    return {x.device: [round(p.amps, 4) for p in x.poles] for x in built.protections}


def test_star_side_breaker_counts_star_current(tmp_path: Path) -> None:
    built = build(tmp_path)
    assert carried(built)["F4"] == [4.6667, 4.6667, 4.6667]
    assert any("F4 may carry 4.6667 A" in f.message for f in built.findings)


def test_star_contactor_with_a_partially_switched_main_counts_star_current(tmp_path: Path) -> None:
    source = HEAD.replace('KS = Contactor("KS", hp=10)', 'KS = Contactor("KS", hp=3.3)')
    source = source.replace(
        '    KM = Contactor("KM", hp=10).spare("coil")\n    KD = Contactor("KD", hp=10).spare("coil")\n',
        '    K1 = Contactor("K1", hp=20).spare("coil", "6T3")\n    KM = Contactor("KM", hp=7.5).spare("coil")\n    KD = Contactor("KD", hp=7.5).spare("coil")\n',
    )
    source = source.replace(
        "    with power(L1, L2, L3):\n        with wire(KM) as (u1, v1, w1): ...\n",
        "    with power(L1, L2, L3):\n        with wire(K1) as (a, b, c): ...\n    with power(a, b, L3):\n        with wire(KM) as (u1, v1, w1): ...\n",
    )
    source = source.replace(
        "with power(L2, L3, L1):\n        with wire(KD) as (u2, v2, w2): ...",
        "with power(b, L3, a):\n        with wire(KD) as (u2, v2, w2): ...",
    )
    path = tmp_path / "panel.py"
    path.write_text(source, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert any("KS is rated 3.3 hp" in f.message and "star" in f.message for f in built.findings)
