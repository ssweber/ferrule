"""The note on what the coils of a transformer take for a moment, and the warning over `inrush_va=`.

Every volt-amp in these drawings is made up, except those of Tumbler and of the part class
PH50MLI, whose sources stand beside them.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import class_mistake
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import PH50MLI
from ferrule.hardware.generic import *
from ferrule.parts import Load, Source, Transform
from ferrule.quantities import VA

class Coil(ControlRelay):
    coil = Load("A1", Return("A2"), symbol="coil", default=True, draw=VA(sealed=7, inrush=75))

class Big(ControlRelay):
    coil = Load("A1", Return("A2"), symbol="coil", default=True, draw=VA(sealed=20, inrush=200))

class OnDelay(TimerRelay):
    coil = Load("A1", Return("A2"), symbol="on_delay_coil", default=True, draw=VA(5, inrush=6))

class OffDelay(TimerRelay):
    coil = Load("A1", Return("A2"), symbol="off_delay_coil", default=True, draw=VA(5, inrush=6))

class Lamp(Device):
    takes = {"va": ("draw", "lamp")}
    lamp = Load("1", Return("2"), symbol="lamp")

class MyTransformer(Transformer):
    part = "XF-1"
    va = 100
    inrush_va = 300

class CenterTap(Device):
    primary = Transform("H1", "H2", default=True)
    x1, x0, x2 = Source("X1"), Source("X0"), Source("X2")
    takes = {
        "left": ("volts", "x1", "x0"), "right": ("volts", "x0", "x2"),
        "inrush_va": ("inrush", "x1", "x0"),
    }
    left: str = "24vac"
    right: str = "24vac"

PE = Rail.earth("PE")
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
with Location("Main"):
"""


def drawing(devices: str, rows: str, xfmr: str = "", kind: str = "Transformer") -> str:
    """Return a drawing with T1 at 24 VAC and *rows* on its output. *xfmr* holds keywords for T1."""
    inside = [
        f'T1 = {kind}("T1", primary="480vac", secondary="24vac", {xfmr})',
        'A, B = T1.x1("A"), T1.x2("B")',
        *devices.strip().splitlines(),
    ]
    sheet = [
        "with power(L1, L2): load(T1)",
        "with power(A, ret=B):",
        *(f"    {line}" for line in rows.strip().splitlines()),
    ]
    return (
        HEAD
        + "".join(f"    {line}\n" for line in inside)
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet)
    )


def build(tmp_path: Path, text: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [f.message for f in built.findings if f.level == "error"] == []
    return built


def notes(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code == "coil-inrush"]


def note(built: BuiltProject) -> Finding:
    (found,) = notes(built)
    return found


def coils(count: int, kind: str = "Coil", first: int = 1) -> str:
    return "\n".join(f'K{n} = {kind}("K{n}")' for n in range(first, first + count))


def rows(*names: str) -> str:
    return "\n".join(f"load({name})" for name in names)


# ── The two figures ─────────────────────────────────────────────────────


def test_three_equal_coils_give_the_figures_of_the_issue(tmp_path: Path) -> None:
    found = note(build(tmp_path, drawing(coils(3), rows("K1", "K2", "K3"), "va=100")))
    assert found.level == "info"
    # Two coils of one size give the same figure, so the first one by name is named.
    assert found.problem == (
        "T1: one coil closing takes 89 VA for a moment (K1, with everything else on). "
        "All coils at once take 225 VA."
    )
    assert "inrush_va=" in found.hint
    assert found.frames[0].lines[0].strip().startswith("T1 = Transformer(")


def test_the_largest_inrush_closes(tmp_path: Path) -> None:
    text = drawing(f'{coils(2)}\nK3 = Big("K3")', rows("K1", "K2", "K3"))
    assert note(build(tmp_path, text)).problem == (
        "T1: one coil closing takes 214 VA for a moment (K3, with everything else on). "
        "All coils at once take 350 VA."
    )


def test_one_coil_alone_holds_nothing_in(tmp_path: Path) -> None:
    assert note(build(tmp_path, drawing(coils(1), rows("K1")))).problem == (
        "T1: one coil closing takes 75 VA for a moment (K1)."
    )


def test_another_load_counts_at_its_draw_in_both_figures(tmp_path: Path) -> None:
    text = drawing(f'{coils(2)}\nLT1 = Lamp("LT1", va=10)', rows("K1", "K2", "LT1"))
    built = build(tmp_path, text)
    assert note(built).problem == (
        "T1: one coil closing takes 92 VA for a moment (K1, with everything else on). "
        "All coils at once take 160 VA."
    )
    # The total that the rating of T1 is checked against counts each coil at its sealed VA.
    assert [s.total for s in built.supplies if s.device == "T1"] == [24]


# ── The limit ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("limit", "level"), [("88.9", "warning"), ("89", "info"), ("100", "info"), ("300", "info")]
)
def test_only_one_closing_coil_makes_a_warning(tmp_path: Path, limit: str, level: str) -> None:
    text = drawing(coils(3), rows("K1", "K2", "K3"), f"va=100, inrush_va={limit}")
    found = note(build(tmp_path, text))
    assert found.level == level
    assert found.problem.endswith(f"take 225 VA. T1 can give {limit} VA for a moment.")
    if level == "warning":
        assert found.hint == "use a T1 with an inrush rating of 89 VA or more"
    else:
        assert found.hint == "nothing to change, because T1 can give the 89 VA"


def test_the_nameplate_va_is_no_limit(tmp_path: Path) -> None:
    text = drawing(coils(3), rows("K1", "K2", "K3"), "va=50")
    built = build(tmp_path, text)
    assert note(built).level == "info"
    assert not [f for f in built.findings if f.code == "supply-va"]


@pytest.mark.parametrize("keyword", ["", "inrush_va=80"])
def test_a_part_class_states_the_limit_and_a_declaration_can_replace_it(
    tmp_path: Path, keyword: str
) -> None:
    text = drawing(coils(3), rows("K1", "K2", "K3"), keyword, "MyTransformer")
    built = build(tmp_path, text)
    assert note(built).level == ("warning" if keyword else "info")
    differs = [f.message for f in built.findings if f.code == "rating-differs"]
    assert differs == (
        ["T1's inrush_va= gives 80 VA for x1 and x2, but MyTransformer states 300 VA"]
        if keyword
        else []
    )


def test_a_part_class_with_another_part_number_drops_the_limit(tmp_path: Path) -> None:
    text = drawing(coils(3), rows("K1", "K2", "K3"), "", "Other").replace(
        "PE = Rail", 'class Other(MyTransformer):\n    part = "XF-2"\n\nPE = Rail', 1
    )
    assert "can give" not in note(build(tmp_path, text)).problem


def test_an_inrush_on_another_type_or_with_no_number_is_a_finding(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = drawing('F1 = Fuse("F1", inrush_va=5)', "load(F1)", "inrush_va=0")
    path.write_text(text, encoding="utf-8")
    found = {f.code: f.message for f in ferrule.build(ferrule.record(path)).findings}
    assert found["rating-keyword"] == "Fuse takes no inrush_va="
    assert found["rating-value"] == "inrush_va=0 is not above 0"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ('("rating", "x1", "x2")', "write 'inrush_va' as"),
        ('("inrush", "x1")', "describes the two outputs of a supply"),
    ],
)
def test_an_inrush_describes_two_outputs(tmp_path: Path, entry: str, message: str) -> None:
    path = tmp_path / "panel.py"
    text = HEAD.replace('("inrush", "x1", "x0")', entry) + "    pass\n"
    path.write_text(text, encoding="utf-8")
    assert message in class_mistake(ferrule.record(path))


# ── What the figures lack ───────────────────────────────────────────────


def test_no_coil_with_an_inrush_gives_no_note(tmp_path: Path) -> None:
    text = drawing('K1 = ControlRelay("K1", va=7)\nK2 = ControlRelay("K2")', rows("K1", "K2"))
    assert notes(build(tmp_path, text)) == []


def test_a_coil_with_no_inrush_is_named(tmp_path: Path) -> None:
    devices = f"""
{coils(2)}
K3 = ControlRelay("K3", va=5)
K4 = ControlRelay("K4")
SV1 = GasValve("SV1", va=10)
LT1 = Lamp("LT1", va=1)
"""
    names = rows("K1", "K2", "K3", "K4", "SV1", "LT1")
    found = note(build(tmp_path, drawing(devices, names, "inrush_va=500")))
    # K3 and SV1 count at their sealed VA, and K4 counts nothing. A lamp has no inrush to state.
    assert found.problem == (
        "T1: one coil closing takes 98 VA for a moment (K1, with everything else on). "
        "All coils at once take 166 VA. T1 can give 500 VA for a moment. "
        "K3 and SV1 state no inrush. K4 states no draw. So both figures can be higher."
    )
    assert "draw=VA(sealed=7, inrush=70)" in found.hint


# ── Which transformer ───────────────────────────────────────────────────


def test_a_transformer_behind_another_one_has_a_note_of_its_own(tmp_path: Path) -> None:
    devices = f"""
T2 = Transformer("T2", primary="24vac", secondary="120vac")
X, Y = T2.x1("X"), T2.x2("Y")
{coils(3)}
"""
    text = drawing(devices, rows("K1")) + (
        "    with power(A, B): load(T2)\n"
        "    with power(X, ret=Y):\n        load(K2)\n        load(K3)\n"
    )
    assert [f.problem for f in notes(build(tmp_path, text))] == [
        "T1: one coil closing takes 75 VA for a moment (K1). "
        "T2 states no draw. So the figure can be higher.",
        "T2: one coil closing takes 82 VA for a moment (K2, with everything else on). "
        "All coils at once take 150 VA.",
    ]


def test_a_coil_on_two_transformers_is_named_and_not_counted(tmp_path: Path) -> None:
    devices = f"""
T2 = Transformer("T2", primary="480vac", secondary="24vac")
X, Y = T2.x1("X"), T2.x2("Y")
F1, F2 = Fuse("F1"), Fuse("F2")
LS1, LS2, LS3, LS4 = [LimitSwitch(f"LS{{n}}") for n in range(1, 5)]
{coils(2)}
"""
    text = (
        drawing(devices, "load(K1)")
        + """\
    with power(L1, L2): load(T2)
    with power(X):
        with wire(F1) as XF: ...
    with power(Y):
        with wire(F2) as YF: ...
    with power(B):
        with wire(Or(LS3.no, And(YF, LS4.no))) as BACK: ...
    with power(A, ret=BACK):
        with wire(Or(LS1.no, And(XF, LS2.no))): load(K2)
"""
    )
    assert note(build(tmp_path, text)).problem == (
        "T1: one coil closing takes 75 VA for a moment (K1). "
        "The build did not count K2: T1 and T2 feed it at once. So the figure can be higher."
    )
    limited = note(build(tmp_path, text.replace('"24vac", )', '"24vac", inrush_va=80)', 1)))
    assert "nothing to change for the loads that the build counts" in limited.hint


def test_a_coil_on_a_dc_supply_gets_no_note(tmp_path: Path) -> None:
    devices = """
PS1 = PowerSupply("PS1", volts_in="24vac", volts_out="24vdc", amps=1).pin(Earth, PE)
P, M = PS1.pos("P"), PS1.neg("M")
K1 = ControlRelay("K1", watts=2)
"""
    text = drawing(devices, "load(PS1)") + "    with power(P, ret=M): load(K1)\n"
    assert notes(build(tmp_path, text)) == []


def test_a_winding_with_a_center_tap_names_its_output(tmp_path: Path) -> None:
    text = HEAD + (
        '    T1 = CenterTap("T1", inrush_va=80)\n'
        f"    {coils(1)}\n    {coils(1, first=2)}\n"
        'with Sheet("S"):\n'
        "    with power(L1, L2): load(T1)\n"
        "    with power(T1.x1, ret=T1.x0): load(K1)\n"
        "    with power(T1.x2, ret=T1.x0): load(K2)\n"
    )
    found = notes(build(tmp_path, text))
    assert [f.problem.split(" for a moment")[0] for f in found] == [
        "T1's output x1/x0: one coil closing takes 75 VA",
        "T1's output x0/x2: one coil closing takes 75 VA",
    ]
    assert ["can give 80 VA" in f.problem for f in found] == [True, False]


# ── No contact is read ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("devices", "sheet", "figures"),
    [
        pytest.param(
            'M1 = Big("M1", contacts="NC")\nM2 = Big("M2", contacts="NC")',
            "with wire(M2.nc): load(M1)\nwith wire(M1.nc): load(M2)",
            ("220 VA", "M1", "400 VA"),
            id="a reversing pair",
        ),
        pytest.param(
            """
PB1 = Pushbutton("PB1", contacts="NC")
PB2 = Pushbutton("PB2", contacts="NO")
KM = Coil("KM", contacts="NO")
KS = Big("KS", contacts="NC")
KD = Coil("KD", contacts="NC")
KT = OnDelay("KT", on_delay="5 s")
""",
            """
with wire(PB1.nc, Or(PB2, KM)):
    load(KM)
    load(KT)
    with wire(KT.nc, KD.nc): load(KS)
    with wire(KT.no, KS.nc): load(KD)
""",
            ("219 VA", "KS", "356 VA"),
            id="a star-delta start",
        ),
        pytest.param(
            """
PB2 = Pushbutton("PB2", contacts="NO")
K1 = Big("K1")
KT = OffDelay("KT", off_delay="30 s", contacts={"21..22": "NC"})
LT1 = Lamp("LT1", va=40)
""",
            """
with wire(PB2):
    load(K1)
    load(KT)
with wire(KT.contact.nc): load(LT1)
""",
            ("245 VA", "K1", "246 VA"),
            id="a lamp on an off-delay timer",
        ),
        pytest.param(
            """
PB2 = Pushbutton("PB2", contacts="NO")
KT = OffDelay("KT", off_delay="30 s", contacts={"21..22": "NC"})
K1 = Coil("K1")
K2 = Big("K2")
""",
            """
with wire(PB2): load(KT)
with wire(KT.timed.no): load(K1)
with wire(KT.contact.nc): load(K2)
""",
            ("212 VA", "K2", "281 VA"),
            id="a fan that runs on",
        ),
    ],
)
def test_the_figures_add_every_load_whatever_the_contacts(
    tmp_path: Path, devices: str, sheet: str, figures: tuple[str, str, str]
) -> None:
    one, closing, every = figures
    assert note(build(tmp_path, drawing(devices, sheet))).problem == (
        f"T1: one coil closing takes {one} for a moment ({closing}, with everything else on). "
        f"All coils at once take {every}."
    )


# ── A drawing that states the sealed VA ─────────────────────────────────


def test_a_va_on_the_declaration_is_another_coil_than_that_of_the_class(tmp_path: Path) -> None:
    text = drawing('K1 = Coil("K1", va=9)\nK2 = Coil("K2")', rows("K1", "K2"))
    # The class states 75 VA for its coil of 7 VA. Nothing states the inrush of a coil of 9 VA.
    assert note(build(tmp_path, text)).problem == (
        "T1: one coil closing takes 84 VA for a moment (K2, with everything else on). "
        "K1 states no inrush. So the figure can be higher."
    )


@pytest.mark.parametrize("va", [7, 9])
def test_a_va_that_hides_the_inrush_of_a_part_class_gets_a_warning(tmp_path: Path, va: int) -> None:
    text = drawing(f'K1 = Bought("K1", va={va})', "load(K1)").replace(
        "PE = Rail",
        "class Bought(ControlRelay):\n"
        '    part = "CR-1"\n'
        '    coil = Load("A1", Return("A2"), symbol="coil", default=True, draw=VA(7, inrush=75))\n\n'
        "PE = Rail",
        1,
    )
    (found,) = [f for f in build(tmp_path, text).findings if f.code == "rating-differs"]
    assert found.message == (
        f"K1's va= gives {va} VA for coil, but Bought states 7 VA sealed, 75 VA inrush"
    )
    assert "remove va= to use the value of Bought" in found.hint


# ── The order of the file ───────────────────────────────────────────────


def test_the_order_of_the_file_changes_nothing(tmp_path: Path) -> None:
    devices = f"""
{coils(3, first=9)}
K2 = Coil("K2")
K8 = ControlRelay("K8")
K12 = ControlRelay("K12")
K6 = ControlRelay("K6", va=5)
K20 = ControlRelay("K20", va=5)
"""
    text = drawing(devices, rows("K9", "K10", "K11", "K2", "K8", "K12", "K6", "K20"))
    expected = note(build(tmp_path, text)).problem
    # Names stand in natural order, K2 before K10.
    assert "(K2, with everything else on)" in expected
    assert "K6 and K20 state no inrush. K8 and K12 state no draw." in expected
    path = tmp_path / "panel.py"
    mixed = [reverse(ferrule.record(path)), *(shuffle(ferrule.record(path), n) for n in range(5))]
    assert [note(ferrule.build(project)).problem for project in mixed] == [expected] * 6


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_closes_one_contactor_at_a_time() -> None:
    found = note(ferrule.build(ferrule.record(TUMBLER)))
    # 95 VA for one contactor, 9 VA for the other one and 0.2 VA for R4. T1 is a 50 VA transformer.
    assert found.level == "info"
    assert found.problem == (
        "T1: one coil closing takes 104.2 VA for a moment (C1, with everything else on). "
        "All coils at once take 190.2 VA. T1 can give 259 VA for a moment. "
        "R4 states no inrush. R3.call states no draw. "
        "The build did not count SV1: the build can't tell the voltage across it. "
        "So both figures can be higher."
    )
