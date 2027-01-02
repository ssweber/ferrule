"""Groups of outputs, the current through each output and common, and the capacity check.

The CLICK ratings come from the part class C0_10DD2E_D. Every draw in these drawings is made up.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from refused import class_mistake
from test_resolve import reverse
from test_totals import X1_VALVE

import ferrule
from ferrule.build import _limit
from ferrule.built import BuiltCurrent, BuiltGroup, BuiltLimit, BuiltProject
from ferrule.connect import collect
from ferrule.hardware import automationdirect
from ferrule.parts import Group
from ferrule.quantities import Amps, Quantity, Unusable, Watts

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


def _outputs_line() -> str:
    """Return the file and line of the Group that rates the CLICK CPU's outputs (tCLP-97)."""
    path = Path(automationdirect.__file__)
    lines = path.read_text(encoding="utf-8").splitlines()
    line = next(n for n, text in enumerate(lines, 1) if 'parts["outputs"] = Group(' in text)
    return f"{path}:{line}"


TCLP_97 = _outputs_line()

TYPES = """
from ferrule.device import Device
from ferrule.parts import Contact, Group, Input, Load, Pin, Through
from ferrule.quantities import VA, Amps, Watts

class Lamp(Device):
    takes = {"fla": ("draw", "lamp")}
    lamp = Load("1", Return("2"))

class Card(Device):
    a = Through("V", "A")
    b = Through("V", "B")
    c = Through("V", "C")
    outs = Group("a", "b", "c", common="V", per_point=Amps(0.5), per_common=Amps(1.0))
"""
PLC = (
    'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): DC_0V, '
    '("V1", "V2", "24vdc"): DC_24V, Earth: PE})'
)


def drawing(devices: str, sheet: str) -> str:
    """Return a drawing with a 24 VDC supply, *devices* in Main and *sheet* in S."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import *\n"
        f"{TYPES}\n"
        'MAIN = Location("Main")\n'
        'PE = Rail.earth("PE")\n'
        'P, N = Rail.supply("P", "N")\n'
        "with MAIN:\n"
        '    PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3)\n'
        '    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


def build(tmp_path: Path, devices: str, sheet: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def group(built: BuiltProject, device: str, name: str) -> BuiltGroup:
    return next(g for g in built.groups if g.device == device and g.name == name)


def rounded(current: BuiltCurrent | None) -> BuiltCurrent | None:
    """Return *current* with its amps rounded, so that a sum such as 0.4 × 3 compares equal."""
    if current is None:
        return None
    return BuiltCurrent(current.part, round(current.amps, 9), current.counted, current.uncounted)


def capacity(built: BuiltProject) -> list[tuple[str, str, str, str]]:
    """Return each capacity finding as (code, level, message, hint)."""
    codes = ("point-current", "common-current")
    return [(f.code, f.level, f.message, f.hint) for f in built.findings if f.code in codes]


# ── Groups ──────────────────────────────────────────────────────────────


def test_a_click_lists_its_groups_with_the_ratings_of_its_part_class(tmp_path: Path) -> None:
    built = build(tmp_path, PLC, "pass")
    assert [(g.name, g.parts, g.common_pins, g.output) for g in built.groups] == [
        ("inputs", ("x[1]", "x[2]", "x[3]", "x[4]"), ("C1",), False),
        ("inputs2", ("x[5]", "x[6]", "x[7]", "x[8]"), ("C2",), False),
        ("outputs", tuple(f"y[{n}]" for n in range(1, 7)), ("V1", "V2"), True),
    ]
    outputs = group(built, "PLC1", "outputs")
    assert outputs.per_point == BuiltLimit(0.1, TCLP_97)
    assert outputs.per_common == BuiltLimit(0.6, TCLP_97)
    # An input group records its common only.
    inputs = group(built, "PLC1", "inputs")
    assert (inputs.per_point, inputs.per_common, inputs.currents, inputs.common) == (
        None,
        None,
        (),
        None,
    )


def test_the_built_project_writes_a_group_rating_that_gives_no_amps_as_none() -> None:
    # No drawing reaches this case: a group's rating parses only as Amps.
    limit = BuiltLimit(0.1, TCLP_97)
    assert [_limit(x) for x in (limit, Unusable("no amps"), None)] == [limit, None, None]


def test_a_rating_in_the_type_rates_the_group(tmp_path: Path) -> None:
    built = build(tmp_path, 'CD1 = Card("CD1").spare("a", "b", "c", "V")', "pass")
    outs = group(built, "CD1", "outs")
    line = drawing("", "").splitlines().index(TYPES.splitlines()[-1]) + 1
    path = str(tmp_path / "panel.py")
    assert outs.per_point == BuiltLimit(0.5, f"{path}:{line}")
    assert outs.per_common == BuiltLimit(1.0, f"{path}:{line}")


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: Group(common="V"), "Group needs one part or more."),
        (lambda: Group("a", common=()), "Group needs a common pin."),
        (
            lambda: Group("a", common=5),  # ty: ignore[invalid-argument-type]
            "Group: common=5 is not a pin name.",
        ),
        (
            lambda: Group("a", common=("V", 5)),  # ty: ignore[invalid-argument-type]
            r"Group: common=\('V', 5\) is not a pin name.",
        ),
    ],
)
def test_a_group_with_nothing_or_a_wrong_common_raises(
    make: Callable[[], Group], message: str
) -> None:
    with pytest.raises(TypeError, match=message):
        make()


@pytest.mark.parametrize(
    ("keywords", "message"),
    [
        ("per_point=0.5", "per_point=0.5 is not Amps"),
        ("per_common=Watts(5)", "per_common=Watts(watts=5) is not Amps"),
        ("per_point=Amps(-1)", "amps=-1 is not above 0"),
        ("per_point=Amps()", "Amps() has no current"),
    ],
)
def test_a_wrong_rating_on_a_group_is_a_rating_value_finding(
    tmp_path: Path, keywords: str, message: str
) -> None:
    written = f'outs = Group("a", common="V", {keywords})'
    devices = f'class Bad(Device):\n    a = Through("V", "A")\n    {written}\nBAD = Bad("BAD")'
    built = build(tmp_path, devices, "pass")
    found = [(f.code, f.message, f.where.line) for f in built.findings if f.code == "rating-value"]
    line = [x.strip() for x in drawing(devices, "pass").splitlines()].index(written) + 1
    assert found == [("rating-value", message, line)]
    outs = group(built, "BAD", "outs")
    assert (outs.per_point, outs.per_common) == (None, None)


def test_a_rating_on_an_input_group_is_a_rating_value_finding(tmp_path: Path) -> None:
    devices = (
        "class Bad(Device):\n"
        '    i = Input("I")\n'
        '    ins = Group("i", common="C", per_point=Amps(0.1), per_common=Amps(0.4))\n'
        '    c = Load("C", Return("D"))\n'
        'BAD = Bad("BAD").spare("i", "C", "D")'
    )
    built = build(tmp_path, devices, "pass")
    found = [(f.code, f.message, f.hint) for f in built.findings if f.code == "rating-value"]
    assert found == [
        ("rating-value", "an input group takes no per_point=", "remove per_point="),
        ("rating-value", "an input group takes no per_common=", "remove per_common="),
    ]
    ins = group(built, "BAD", "ins")
    assert (ins.output, ins.per_point, ins.per_common) == (False, None, None)


def test_one_rating_rates_its_own_bound_only(tmp_path: Path) -> None:
    devices = (
        "class One(Device):\n"
        '    a = Through("V", "A")\n'
        '    outs = Group("a", common="V", per_common=Amps(2))\n'
        'ONE = One("ONE").spare("a", "V")'
    )
    outs = group(build(tmp_path, devices, "pass"), "ONE", "outs")
    assert outs.per_point is None
    assert outs.per_common is not None and outs.per_common.amps == 2


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('outs = Group("a", "i", common="V")', "list only Through parts, or only Input parts"),
        (
            'one = Group("a", common="V")\n    two = Group("a", common="V")',
            "a is in two Groups of Bad, one and two",
        ),
        # A common on only some outputs: b's pole sits on its own supply pin W.
        (
            'b = Through("W", "B")\n    outs = Group("a", "b", common="V")',
            "the pole W-B of b has no pin in common=",
        ),
        # A common that no output's pole has.
        (
            'c0 = Pin("C0")\n    outs = Group("a", common="C0")',
            "the pole V-A of a has no pin in common=",
        ),
        ('outs = Group("a", common=("V", "A"))', "the pole V-A of a has both pins in common="),
    ],
)
def test_a_group_that_contradicts_its_type_is_a_finding(
    tmp_path: Path, body: str, message: str
) -> None:
    devices = (
        "class Bad(Device):\n"
        '    a = Through("V", "A")\n'
        '    i = Input("I")\n'
        f"    {body}\n"
        'BAD = Bad("BAD")'
    )
    assert message in class_mistake(build(tmp_path, devices, "pass"))


# ── The current through an output ───────────────────────────────────────


@pytest.mark.parametrize(
    ("ma", "found"),
    [
        (50, []),
        (80, []),
        (
            90,
            [
                (
                    "point-current",
                    "warning",
                    "PLC1.y[1] carries 0.09 A to SV1, 90% of its rating of 0.1 A per point",
                    "drive SV1 through an interposing relay to stay under 80% of the rating",
                )
            ],
        ),
        (
            100,
            [
                (
                    "point-current",
                    "warning",
                    "PLC1.y[1] carries 0.1 A to SV1, 100% of its rating of 0.1 A per point",
                    "drive SV1 through an interposing relay to stay under 80% of the rating",
                )
            ],
        ),
        (
            150,
            [
                (
                    "point-current",
                    "error",
                    "PLC1.y[1] carries 0.15 A to SV1, over its rating of 0.1 A per point",
                    "drive SV1 through an interposing relay",
                )
            ],
        ),
    ],
    ids=["under", "at-80", "near", "at-rating", "over"],
)
def test_an_output_is_checked_against_its_rating_per_point(
    tmp_path: Path, ma: int, found: list[tuple[str, str, str, str]]
) -> None:
    devices = f'{PLC}\nSV1 = GasValve("SV1", ma={ma})'
    built = build(
        tmp_path, devices, "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(SV1)"
    )
    assert capacity(built) == found
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", ma / 1000, ("SV1.coil",), ()
    )


def test_the_point_finding_points_at_the_row_that_names_the_output(tmp_path: Path) -> None:
    devices = f'{PLC}\nSV1 = GasValve("SV1", ma=150)'
    row = "with wire(PLC1.y[1]): load(SV1)"
    sheet = f"with power(DC_24V, ret=DC_0V):\n    {row}"
    built = build(tmp_path, devices, sheet)
    (found,) = [f for f in built.findings if f.code == "point-current"]
    assert found.where.line == drawing(devices, sheet).splitlines().index(f"        {row}") + 1
    assert found.frames[0].caret == (0, row.index("PLC1.y[1]"), len("PLC1.y[1]"))


def test_a_common_over_its_sum_is_an_error_while_every_point_is_under(tmp_path: Path) -> None:
    devices = 'CD1 = Card("CD1").pin("V", DC_24V)\n' + "\n".join(
        f'SV{n} = GasValve("SV{n}", ma=400)' for n in range(1, 4)
    )
    sheet = "with power(DC_24V, ret=DC_0V):\n" + "".join(
        f"    with wire(CD1.{p}): load(SV{n})\n" for n, p in enumerate("abc", start=1)
    )
    built = build(tmp_path, devices, sheet)
    assert capacity(built) == [
        (
            "common-current",
            "error",
            "CD1's outs carry 1.2 A together, over their rating of 1 A per common",
            "move a load to an output on another common, or drive loads through interposing relays",
        )
    ]
    assert rounded(group(built, "CD1", "outs").common) == BuiltCurrent(
        None, 1.2, ("SV1.coil", "SV2.coil", "SV3.coil"), ()
    )


def test_six_click_outputs_at_their_rating_fill_the_common_without_an_error(
    tmp_path: Path,
) -> None:
    devices = f"{PLC}\n" + "\n".join(f'SV{n} = GasValve("SV{n}", ma=100)' for n in range(1, 7))
    sheet = "with power(DC_24V, ret=DC_0V):\n" + "".join(
        f"    with wire(PLC1.y[{n}]): load(SV{n})\n" for n in range(1, 7)
    )
    built = build(tmp_path, devices, sheet)
    found = capacity(built)
    assert [code for code, level, _, _ in found if level == "error"] == []
    assert (
        "common-current",
        "warning",
        "PLC1's outputs carry 0.6 A together, 100% of their rating of 0.6 A per common",
        "move a load to an output on another common, or drive loads through interposing relays",
    ) in found


def test_a_load_through_a_contact_and_a_terminal_counts_on_its_output(tmp_path: Path) -> None:
    devices = (
        f"{PLC}\n"
        'LS1 = LimitSwitch("LS1")\n'
        'TB = Strip("TB", T=Terminals(2))\n'
        'SV1 = GasValve("SV1", ma=60)\n'
        'SV2 = GasValve("SV2", ma=60)'
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]):\n"
        "        load(SV1)\n"
        "        with wire(LS1.no, TB[1]): load(SV2)"
    )
    built = build(tmp_path, devices, sheet)
    # SV2 counts whether LS1 is open or closed, because every load counts as on at once.
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", 0.12, ("SV1.coil", "SV2.coil"), ()
    )
    assert capacity(built) == [
        (
            "point-current",
            "error",
            "PLC1.y[1] carries 0.12 A to SV1 and SV2, over its rating of 0.1 A per point",
            "drive SV1 and SV2 through an interposing relay",
        )
    ]


# Each row puts SV1 (50 mA) on PLC1.y[1] and SV2 (500 mA) on a point that FD1 feeds.
# y[1] carries SV1 alone, so the build reports nothing.
LOADS = 'SV1 = GasValve("SV1", ma=50)\nSV2 = GasValve("SV2", ma=500)'
FED_ELSEWHERE = f"{PLC}\n{LOADS}"
ONLY_SV1 = BuiltCurrent("y[1]", 0.05, ("SV1.coil",), ())
# FD1 is a part of each kind that feeds a point: a fuse, an E-stop contact, a fuse type that
# names no symbol, and a disconnect.
FEEDERS = {
    "fuse": 'FD1 = Fuse("FD1")',
    "e-stop": 'FD1 = Pushbutton("FD1", contacts="NO")',
    "fuse-type-without-a-symbol": (
        'class PlainFuse(Device):\n    path = Through("1", "2")\nFD1 = PlainFuse("FD1")'
    ),
    "disconnect": (
        "class Disconnect(Device):\n"
        '    poles = Through("L1", "T1", symbol="disconnect")\n'
        'FD1 = Disconnect("FD1")'
    ),
}
FEEDER = pytest.mark.parametrize("feeder", FEEDERS.values(), ids=FEEDERS.keys())


@FEEDER
def test_a_hand_contact_fed_from_another_point_adds_no_load(tmp_path: Path, feeder: str) -> None:
    # HAND/AUTO: LS1 feeds SV1 from FD1's output, where SV2 sits.
    devices = f'{FED_ELSEWHERE}\n{feeder}\nLS1 = LimitSwitch("LS1")'
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(FD1) as F1: load(SV2)\n"
        "    with wire(Or(PLC1.y[1], And(F1, LS1.no))): load(SV1)"
    )
    built = build(tmp_path, devices, sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == ONLY_SV1
    assert capacity(built) == []


@FEEDER
def test_another_output_in_parallel_adds_no_load_from_its_common(
    tmp_path: Path, feeder: str
) -> None:
    # CD1.a also feeds SV1. Its common sits on SV2's point, after FD1. It is a relay output,
    # because two transistor outputs may not be in parallel.
    devices = (
        f"{FED_ELSEWHERE}\n{feeder}\n"
        'class RelayCard(Card):\n    a = Through("V", "A", symmetric=True)\n'
        'CD1 = RelayCard("CD1").spare("b", "c")'
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(FD1) as F1: load(SV2)\n"
        "    with wire(Or(PLC1.y[1], And(F1, CD1.a))): load(SV1)"
    )
    built = build(tmp_path, devices, sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == ONLY_SV1
    assert rounded(group(built, "CD1", "outs").currents[0]) == BuiltCurrent(
        "a", 0.05, ("SV1.coil",), ()
    )
    assert capacity(built) == []


@FEEDER
def test_a_path_back_to_the_outputs_own_common_adds_no_load(tmp_path: Path, feeder: str) -> None:
    # The common sits on SV2's point, and LS1 feeds SV1 from there too.
    devices = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): DC_0V, '
        '("V2", "24vdc"): DC_24V, Earth: PE})\n'
        f'{LOADS}\n{feeder}\nLS1 = LimitSwitch("LS1")'
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(FD1) as F1: load(SV2)\n"
        "with power(F1, ret=DC_0V):\n"
        "    with wire(Or(PLC1.y[1], LS1.no)): load(SV1)"
    )
    built = build(tmp_path, devices, sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == ONLY_SV1
    assert capacity(built) == []


def test_an_output_that_feeds_another_common_of_its_group_carries_its_loads(
    tmp_path: Path,
) -> None:
    # y[1] feeds V2, so it carries what y[5] feeds as well as SV1.
    devices = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): DC_0V, '
        '("V1", "24vdc"): DC_24V, Earth: PE})\n'
        'SV1 = GasValve("SV1", ma=60)\nSV2 = GasValve("SV2", ma=60)'
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        "with power(Y1, ret=DC_0V):\n"
        "    with wire(PLC1.y[5]): load(SV2)"
    )
    built = build(tmp_path, devices, sheet)
    outputs = group(built, "PLC1", "outputs")
    assert rounded(outputs.currents[0]) == BuiltCurrent("y[1]", 0.12, ("SV1.coil", "SV2.coil"), ())
    assert rounded(outputs.currents[4]) == BuiltCurrent("y[5]", 0.06, ("SV2.coil",), ())
    assert rounded(outputs.common) == BuiltCurrent(None, 0.12, ("SV1.coil", "SV2.coil"), ())
    assert [(code, level) for code, level, *_ in capacity(built)] == [("point-current", "error")]


def test_a_load_behind_a_fuse_that_only_pins_connect_has_a_sum_of_its_own(tmp_path: Path) -> None:
    # No row passes FU3, so the walk stops at it. SV2 behind it goes off with y[1], so y[1]
    # carries it. The build adds no load that the walk misses to SV1.
    devices = f'{FED_ELSEWHERE}\nFU3 = Fuse("FU3")\nTB = Strip("TB", T=Terminals(1))'
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        "with power(TB[1], ret=DC_0V):\n"
        "    load(SV2)\n"
        'FU3.pin("1", Y1).pin("2", TB[1])'
    )
    built = build(tmp_path, devices, sheet)
    outputs = group(built, "PLC1", "outputs")
    left = (
        "SV1.coil: the build can't tell how much of its current adds to this sum",
        "FU3.poles: no row passes it",
    )
    assert rounded(outputs.currents[0]) == BuiltCurrent("y[1]", 0.5, ("SV2.coil",), left)
    assert rounded(outputs.common) == BuiltCurrent(None, 0.5, ("SV2.coil",), left)
    assert [(level, message) for _, level, message, _ in capacity(built)] == [
        (
            "warning",
            "PLC1's outputs may carry 0.5 A for SV2, 83% of their rating of 0.6 A per common",
        ),
        ("error", "PLC1.y[1] may carry 0.5 A for SV2, over its rating of 0.1 A per point"),
    ]


def test_fla_gives_a_current_on_an_output_whose_voltage_is_unknown(tmp_path: Path) -> None:
    devices = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({("V1", "V2"): P, Earth: PE})\nLP1 = Lamp("LP1", fla=0.2)'
    )
    built = build(tmp_path, devices, "with power(P, ret=N):\n    with wire(PLC1.y[2]): load(LP1)")
    lamp = next(x for x in built.loads if x.device == "LP1")
    assert (lamp.volts, lamp.amps) == (None, 0.2)
    assert capacity(built) == [
        (
            "point-current",
            "error",
            "PLC1.y[2] carries 0.2 A to LP1, over its rating of 0.1 A per point",
            "drive LP1 through an interposing relay",
        )
    ]


def test_a_load_with_no_current_is_listed_as_not_counted(tmp_path: Path) -> None:
    devices = f'{PLC}\nSV1 = GasValve("SV1")\nSV2 = GasValve("SV2", watts=12)'
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]): load(SV1)\n"
        "with power(DC_24V, ret=P):\n"
        "    with wire(PLC1.y[2]): load(SV2)"
    )
    built = build(tmp_path, devices, sheet)
    outputs = group(built, "PLC1", "outputs")
    # SV2's watts need a voltage, and P gives none. Each listing gives its reason.
    no_draw = "SV1.coil: states no draw"
    unusable = "SV2.coil: the build can't tell the voltage"
    assert outputs.currents[:2] == (
        BuiltCurrent("y[1]", 0.0, (), (no_draw,)),
        BuiltCurrent("y[2]", 0.0, (), (unusable,)),
    )
    assert outputs.common == BuiltCurrent(None, 0.0, (), (no_draw, unusable))
    assert capacity(built) == []


def test_the_order_of_rows_and_declarations_changes_no_current(tmp_path: Path) -> None:
    devices = [
        PLC,
        'CD1 = Card("CD1").pin("V", DC_24V).spare("C")',
        'LS1 = LimitSwitch("LS1")',
        'SV1 = GasValve("SV1", ma=90)',
        'SV2 = GasValve("SV2", ma=300)',
        'SV3 = GasValve("SV3", ma=450)',
        'SV4 = GasValve("SV4")',
    ]
    rows = [
        "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(SV1)",
        "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1], LS1.no): load(SV4)",
        "with power(DC_24V, ret=DC_0V):\n    with wire(CD1.a): load(SV2)",
        "with power(DC_24V, ret=DC_0V):\n    with wire(CD1.b): load(SV3)",
    ]

    def facts(built: BuiltProject) -> tuple[object, ...]:
        return sorted(built.groups, key=lambda g: (g.device, g.name)), sorted(capacity(built))

    forward = build(tmp_path, "\n".join(devices), "\n".join(rows))
    backward = build(tmp_path, "\n".join(devices[::-1]), "\n".join(rows[::-1]))
    reversed_rows = ferrule.build(reverse(ferrule.record(tmp_path / "panel.py")))
    assert facts(forward) == facts(backward) == facts(reversed_rows)
    assert sorted(code for code, *_ in capacity(forward)) == ["point-current", "point-current"]


# PX1 draws 15 mA for its own power, from BN to BU.
PROX = f'{PLC}\nPX1 = Sensor("PX1", ma=15).pin("BU", DC_0V)\nSV1 = GasValve("SV1", ma=50)'


def test_a_prox_in_parallel_with_an_output_adds_nothing_to_it(tmp_path: Path) -> None:
    # PX1's output BK is on y[1]'s point, but PX1 draws from DC_24V through BN.
    sheet = "with power(DC_24V, ret=DC_0V):\n    with wire(Or(PLC1.y[1], PX1)): load(SV1)"
    built = build(tmp_path, PROX.replace("ma=50", "ma=90"), sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", 0.09, ("SV1.coil",), ()
    )
    assert [(code, level) for code, level, *_ in capacity(built)] == [("point-current", "warning")]


def test_a_prox_pinned_in_parallel_with_an_output_adds_nothing_to_it(tmp_path: Path) -> None:
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        'PX1.pin({"BN": DC_24V, "BK": Y1})'
    )
    built = build(tmp_path, PROX, sheet)
    # No row passes PX1's output, so it is listed. Its draw is not on y[1] either way.
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", 0.05, ("SV1.coil",), ("PX1.contact[1]: no row passes it",)
    )


def test_a_prox_powered_from_an_output_counts_on_it(tmp_path: Path) -> None:
    sheet = "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1], PX1): load(SV1)"
    built = build(tmp_path, PROX, sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", 0.065, ("PX1.power", "SV1.coil"), ()
    )


def test_an_input_with_its_own_draw_counts_on_the_output_that_feeds_it(tmp_path: Path) -> None:
    # MON1 senses y[1] and draws 60 mA from it, through S to R.
    devices = (
        f'{PLC}\nSV1 = GasValve("SV1", ma=50)\n'
        "class Monitor(Device):\n"
        '    takes = {"ma": ("draw", "sense")}\n'
        '    sense = Input("S")\n'
        '    ret = Return("R")\n'
        'MON1 = Monitor("MON1", ma=60).pin("R", DC_0V)'
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        "with power(Y1):\n"
        "    sense(MON1)"
    )
    built = build(tmp_path, devices, sheet)
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", 0.11, ("MON1.sense", "SV1.coil"), ()
    )
    assert [(code, level) for code, level, *_ in capacity(built)] == [("point-current", "error")]


NO_PIN_TYPES = {
    "two-wire switch": (
        "class Part(Device):\n"
        '    takes = {"ma": ("draw", "path")}\n'
        '    path = Through("1", "2")\n'
        'SW1 = Part("SW1", ma=20)',
        "SW1.path",
        "SW1",
    ),
    "prox with no Supply pin": (
        "class Part(Device):\n"
        '    takes = {"ma": ("draw", "path")}\n'
        '    path = Through("BN", "BK")\n'
        '    ret = Return("BU")\n'
        'SW1 = Part("SW1", ma=20).pin("BU", DC_0V)',
        "SW1.path",
        "SW1",
    ),
    "contact with a draw": (
        "class Part(Device):\n"
        '    takes = {"ma": ("draw", "co")}\n'
        '    co = Contact(no=("C", "NO"), nc=("C", "NC"))\n'
        '    ret = Return("R")\n'
        'SW1 = Part("SW1", ma=20).pin("R", DC_0V).spare("NC")',
        "SW1.co",
        "SW1.no",
    ),
}


@pytest.mark.parametrize("devices, listed, item", NO_PIN_TYPES.values(), ids=NO_PIN_TYPES)
def test_a_part_with_a_draw_and_no_pin_to_count_it_through_is_listed(
    tmp_path: Path, devices: str, listed: str, item: str
) -> None:
    devices = f'{PLC}\nSV1 = GasValve("SV1", ma=50)\n{devices}'
    sheet = f"with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1], {item}): load(SV1)"
    built = build(tmp_path, devices, sheet)
    text = f"{listed}: no pin to count its draw through"
    outputs = group(built, "PLC1", "outputs")
    assert rounded(outputs.currents[0]) == BuiltCurrent("y[1]", 0.05, ("SV1.coil",), (text,))
    assert rounded(outputs.common) == BuiltCurrent(None, 0.05, ("SV1.coil",), (text,))
    assert capacity(built) == []
    # A part with a pin of its own on 0 V draws from the supply, and no contact turns it off.
    (supply,) = built.supplies
    assert (listed in supply.counted) == (".pin(" in devices.split("SW1 = ")[1])


SINKS = {
    "sink_row": (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        "with power(DC_24V, ret=Y1):\n"
        "    load(SV2)"
    ),
    "sink_pin": (
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(PLC1.y[1]) as Y1: load(SV1)\n"
        "with power(DC_24V):\n"
        "    load(SV2)\n"
        "SV2.pin(Return, Y1)"
    ),
}


@pytest.mark.parametrize("sheet", SINKS.values(), ids=SINKS)
def test_a_load_with_only_its_return_on_an_output_is_listed(tmp_path: Path, sheet: str) -> None:
    # SV2 sinks into y[1]'s point. The walk goes downstream only, so SV2 is listed.
    devices = f'{PLC}\nSV1 = GasValve("SV1", ma=50)\nSV2 = GasValve("SV2", ma=30)'
    built = build(tmp_path, devices, sheet)
    text = "SV2.coil: only its Return is on this point"
    outputs = group(built, "PLC1", "outputs")
    assert rounded(outputs.currents[0]) == BuiltCurrent("y[1]", 0.05, ("SV1.coil",), (text,))
    assert rounded(outputs.common) == BuiltCurrent(None, 0.05, ("SV1.coil",), (text,))


# ── The poles that rows pass ────────────────────────────────────────────

SINGLE_PHASE = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", "N")
with MAIN:
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    C1 = Contactor("C1", single_phase=True).mount(OL1).pin(Return, N).spare("A1")
    T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")
with Sheet("S"):
    with power(L1, N):
        with wire(C1, OL1("1,2")): load(T1)
"""


def test_a_line_that_runs_on_through_a_jumper_records_each_pole_it_passes(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SINGLE_PHASE, encoding="utf-8")
    col = collect(ferrule.record(path))
    steps = sorted((col.nodes[a].text, col.nodes[b].text) for a, b in col.steps)
    # Line 2 leaves the overload at 4T2 and returns through the third pole of each part.
    assert steps == [
        ("C1:1L1", "C1:2T1"),
        ("C1:3L2", "C1:4T2"),
        ("C1:5L3", "C1:6T3"),
        ("OL1:1L1", "OL1:2T1"),
        ("OL1:3L2", "OL1:4T2"),
        ("OL1:5L3", "OL1:6T3"),
    ]


# ── Tumbler ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("declaration", "coil", "draw", "amps", "uncounted"),
    [
        # The RS4N-DE's diode and LED across the coil state no draw.
        (
            'RS4N_DE("R5")',
            "coil[1]",
            Watts(0.2),
            0.2 / 24,
            ("R5.suppressor[1]: states no draw",),
        ),
        # A base with one relay, the drawing's own, in its first socket. A lone relay's coil
        # takes no number.
        ('RelayModule("R5").mount(socket1=RB105_DE(ma=50))', "coil", Amps(0.05), 0.05, ()),
    ],
    ids=["part-class", "drawing"],
)
def test_a_relay_module_coil_draws_its_part_class_draw_unless_the_drawing_states_one(
    tmp_path: Path,
    declaration: str,
    coil: str,
    draw: Quantity,
    amps: float,
    uncounted: tuple[str, ...],
) -> None:
    devices = f'{PLC}\nR5 = {declaration}.pin("1", DC_0V)'
    built = build(
        tmp_path,
        devices,
        f"with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(R5.{coil})",
    )
    found = next(x for x in built.loads if x.device == "R5" and x.part == coil)
    assert isinstance(found.amps, float)
    assert (found.draw, round(found.amps, 9)) == (draw, round(amps, 9))
    assert rounded(group(built, "PLC1", "outputs").currents[0]) == BuiltCurrent(
        "y[1]", round(amps, 9), (f"R5.{coil}",), uncounted
    )


def test_a_part_class_draw_that_gives_no_current_is_listed_with_its_reason(
    tmp_path: Path,
) -> None:
    devices = f'{PLC}\n{X1_VALVE}\nSV1 = Valve("SV1")'
    sheet = "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(SV1)"
    built = build(tmp_path, devices, sheet)
    listed = ("SV1.coil: VA on DC give no current, so state watts or amps",)
    assert group(built, "PLC1", "outputs").currents[0] == BuiltCurrent("y[1]", 0.0, (), listed)


def test_tumbler_outputs_carry_the_relay_coils_of_the_part_class() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    outputs = group(built, "PLC1", "outputs")
    # 200 mW at 24 VDC is 0.00833 A per coil.
    coil = round(0.2 / 24, 9)
    # The base's diode and LED across each coil state no draw, so they are listed uncounted.
    led = [f"R5-8.suppressor[{n}]: states no draw" for n in range(1, 5)]
    assert [rounded(c) for c in outputs.currents] == [
        BuiltCurrent("y[1]", coil, ("R5.coil",), (led[0],)),
        BuiltCurrent("y[2]", coil, ("R6.coil",), (led[1],)),
        BuiltCurrent("y[3]", coil, ("R7.coil",), (led[2],)),
        BuiltCurrent("y[4]", coil, ("R8.coil",), (led[3],)),
        BuiltCurrent("y[5]", 0.0, (), ()),
        BuiltCurrent("y[6]", 0.0, (), ()),
    ]
    assert rounded(outputs.common) == BuiltCurrent(
        None, round(4 * 0.2 / 24, 9), tuple(f"R{n}.coil" for n in range(5, 9)), tuple(led)
    )
    assert capacity(built) == []
