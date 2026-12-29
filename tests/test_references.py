"""A Reference part: the CLICK's C0 must be on the other side of the supply that V1 or V2 is on.

The CLICK C0-10DD2E-D wiring diagram puts V1 and V2 on the + of their
supplies, and C0 on the 0 V that the loads and the minus of both supplies
share. Each drawing here has PWS1 at 24 VDC and T1 at 24 VAC (test_totals).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text
from test_resolve import reverse
from test_totals import build, drawing, facts

import ferrule
from ferrule.built import BuiltProject

SPARES = '"X1..X8", "Y2..Y6", "ETH"'
PWS2 = 'PWS2 = PowerSupply("PWS2", volts_out="24vdc", phases=3).pin(Earth, PE)\nB_24V, B_0V = PWS2.pos("b24"), PWS2.neg("b0")'
FU1 = 'FU1 = Fuse("FU1")'
SV1 = 'SV1 = GasValve("SV1", ma=50)'
# y[1] drives SV1 from V1, and V1 is on DC_24V unless a case pins it elsewhere.
ROW = "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(SV1)"
FUSED = (
    "with power(DC_24V):\n    with wire(FU1) as F: ...\n"
    "with power(F, ret=DC_0V):\n    with wire(PLC1.y[1]): load(SV1)"
)
V1_ON = "the other side of the supply that PLC1:V1 is on"
V2_ON = "the other side of the supply that PLC1:V2 is on"
BOTH_ON = "the other side of the supply that PLC1:V1 and PLC1:V2 are on"


def click(pins: str, spares: str = SPARES) -> str:
    """Return the declaration of a CLICK with the `.pin()` entries *pins* and the spares *spares*."""
    entries = ", ".join(e for e in ('("C1", "C2", "0V"): DC_0V, "24vdc": DC_24V', pins) if e)
    return f'PLC1 = C0_10DD2E_D("PLC1").pin({{{entries}, Earth: PE}}).spare({spares})'


def found(built: BuiltProject) -> list[str]:
    """Return the label of each reference-supply finding."""
    return [f.message for f in built.findings if f.code == "reference-supply"]


# Each drawing: its devices, its sheet and the labels that the check reports.
CASES = {
    "C0 on 0 V": (click('("V1", "V2"): DC_24V, "C0": DC_0V'), ROW, []),
    "C0 on +": (
        click('("V1", "V2", "C0"): DC_24V'),
        ROW,
        [f"PLC1:C0 is not on {BOTH_ON}"],
    ),
    "V2 spare, C0 on 0 V": (
        click('"V1": DC_24V, "C0": DC_0V', SPARES + ', "V2"'),
        ROW,
        [],
    ),
    "V2 spare, C0 on +": (
        click('("V1", "C0"): DC_24V', SPARES + ', "V2"'),
        ROW,
        [f"PLC1:C0 is not on {V1_ON}"],
    ),
    "fused V1, C0 on 0 V": (
        click('"C0": DC_0V', SPARES + ', "V2"'),
        FUSED + '\nPLC1.pin("V1", F)',
        [],
    ),
    "C0 on the second supply's 0 V": (
        f"{PWS2}\n" + click('("V1", "V2"): DC_24V, "C0": B_0V'),
        ROW,
        [f"PLC1:C0 is not on {BOTH_ON}"],
    ),
    "C0 on the second supply's +": (
        f"{PWS2}\n" + click('("V1", "V2"): DC_24V, "C0": B_24V'),
        ROW,
        [f"PLC1:C0 is not on {BOTH_ON}"],
    ),
    "C0 on an AC line": (
        click('("V1", "V2"): DC_24V, "C0": AC_B'),
        ROW,
        [f"PLC1:C0 is not on {BOTH_ON}"],
    ),
    # The wiring diagram: V2 on a second supply whose minus shares C0's point.
    "two supplies, one 0 V": (
        PWS2.replace(".pin(Earth, PE)", '.pin(Earth, PE).pin("-", DC_0V)')
        + "\n"
        + click('"V1": DC_24V, "V2": B_24V, "C0": DC_0V'),
        ROW,
        [],
    ),
    "C0 on V1's supply, V2 on a second supply": (
        PWS2.replace(".pin(Earth, PE)", '.pin(Earth, PE).pin("-", DC_0V)')
        + "\n"
        + click('"V1": DC_24V, "V2": B_24V, "C0": DC_24V'),
        ROW,
        [f"PLC1:C0 is not on {V1_ON}", f"PLC1:C0 is not on {V2_ON}"],
    ),
    "DC Rail.supply(), C0 on its line": (
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
        + click('("V1", "V2", "C0"): P').replace('"24vdc": DC_24V', '"24vdc": P'),
        "with power(P, ret=N):\n    with wire(PLC1.y[1]): load(SV1)",
        [f"PLC1:C0 is not on {BOTH_ON}"],
    ),
    # C0 gets 240 VAC or 120 VAC from V1's supply, so it is on the other side of it either way.
    "AC Rail.supply(), C0 on L2 or on the neutral": (
        'L4, L5, X = Rail.supply("L4", "L5", neutral="X", volts="120/240vac")\n'
        'S1, S2 = LimitSwitch("S1"), LimitSwitch("S2")\n' + click('("V1", "V2"): L4'),
        "with power(L5):\n    with wire(S1.no) as F: ...\n"
        'S2.pin("13", X).pin("14", F)\nPLC1.pin("C0", F)\n' + ROW,
        [],
    ),
    # Two of three DC rails can be 24 V or 48 V apart, so no check starts.
    "DC Rail.supply() of three rails, C0 on the line of V1": (
        'P, M, N = Rail.supply("P", "M", neutral="N", volts="24vdc")\n'
        + click('("V1", "V2", "C0"): P').replace('"24vdc": DC_24V', '"24vdc": P'),
        "with power(P, ret=N):\n    with wire(PLC1.y[1]): load(SV1)",
        [],
    ),
    "DC Rail.supply(), C0 on its neutral": (
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
        + click('("V1", "V2"): P, "C0": N').replace('"24vdc": DC_24V', '"24vdc": P'),
        "with power(P, ret=N):\n    with wire(PLC1.y[1]): load(SV1)",
        [],
    ),
    # A sinking module is wired this way, so this check does not judge which side is +. The
    # polarity check reports the CLICK, whose outputs are sourcing.
    "V1 on 0 V, C0 on +": (
        click('("V1", "V2"): DC_0V, "C0": DC_24V', '"X1..X8", "Y1..Y6", "ETH"'),
        "pass",
        [],
    ),
}


def text_of(devices: str, sheet: str) -> tuple[str, str]:
    """Return *devices* with SV1 and FU1 added when the sheet names them, and *sheet*."""
    extra = [line for line in (SV1, FU1) if line.split(" ")[0] in sheet and line not in devices]
    return "\n".join([*extra, devices]), sheet


@pytest.mark.parametrize(("devices", "sheet", "labels"), list(CASES.values()), ids=list(CASES))
def test_c0_must_be_across_the_supply_of_v1_and_v2(
    tmp_path: Path, devices: str, sheet: str, labels: list[str]
) -> None:
    built = build(tmp_path, *text_of(devices, sheet))
    assert found(built) == labels
    assert not [f for f in built.findings if f.code == "same-supply"]
    reversed_built = ferrule.build(reverse(ferrule.record(tmp_path / "panel.py")))
    assert found(reversed_built) == labels


@pytest.mark.parametrize(
    ("pins", "after"),
    [('"C0": DC_24V', 'PLC1.pin("V1", F)'), ("", 'PLC1.pin(("V1", "C0"), F)')],
    ids=["C0 on the line side", "C0 on the load side"],
)
def test_fused_v1_with_c0_on_either_side_of_the_fuse_is_reported(
    tmp_path: Path, pins: str, after: str
) -> None:
    devices = f"{FU1}\n{SV1}\n" + click(pins, SPARES + ', "V2"')
    built = build(tmp_path, devices, f"{FUSED}\n{after}")
    assert found(built) == [f"PLC1:C0 is not on {V1_ON}"]


def test_the_finding_points_at_c0_and_says_what_to_do(tmp_path: Path) -> None:
    built = build(tmp_path, SV1 + "\n" + click('("V1", "V2"): DC_24V, "C0": AC_B'), ROW)
    (first,) = [f for f in built.findings if f.code == "reference-supply"]
    assert (first.level, caret_text(first)) == ("error", "AC_B")
    assert first.hint == (
        "connect PLC1:C0 to the other side of PWS1, the supply that PLC1:V1 and PLC1:V2 are on"
    )


def test_c0_marked_spare_is_reported_when_v1_is_powered(tmp_path: Path) -> None:
    built = build(tmp_path, SV1 + "\n" + click('"V1": DC_24V', SPARES + ', "V2", "C0"'), ROW)
    (first,) = [f for f in built.findings if f.code == "reference-supply"]
    assert first.message == f"PLC1:C0 is not on {V1_ON}"
    assert first.hint == (
        'remove "C0" from .spare(), and connect PLC1:C0 to the other side of PWS1, '
        "the supply that PLC1:V1 is on"
    )


def test_c0_left_unconnected_is_an_unconnected_pin(tmp_path: Path) -> None:
    built = build(tmp_path, SV1 + "\n" + click('("V1", "V2"): DC_24V'), ROW)
    ours = [(f.code, f.message, f.hint) for f in built.findings if "PLC1:C0" in f.message]
    assert ours == [
        (
            "unconnected-pin",
            "PLC1:C0 is unconnected",
            'connect it in a row, or declare PLC1.pin("C0", point), or PLC1.spare("C0") '
            "if it stays unwired",
        )
    ]


def test_a_reference_part_is_in_no_total_and_no_output_current(tmp_path: Path) -> None:
    built = build(tmp_path, SV1 + "\n" + click('("V1", "V2"): DC_24V, "C0": DC_0V'), ROW)
    assert facts(built, "PWS1") == (0.17, ("PLC1.logic", "SV1.coil"), ())
    outputs = next(g for g in built.groups if g.device == "PLC1" and g.name == "outputs")
    assert outputs.common is not None
    assert (outputs.common.counted, outputs.common.uncounted) == (("SV1.coil",), ())
    assert not [x for x in built.loads if x.device == "PLC1" and x.part.startswith("outputs")]


def test_a_row_cannot_name_a_reference_part(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    devices = SV1 + "\n" + click('("V1", "V2"): DC_24V, "C0": DC_0V')
    path.write_text(drawing(devices, "with power(DC_24V): load(PLC1.outputs_v1)"), "utf-8")
    project = ferrule.record(path)
    (wrong,) = [f for f in project.findings if f.code == "wrong-verb"]
    assert wrong.hint == "no row names it; connect its pins with .pin() in the device's declaration"
