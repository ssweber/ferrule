"""The code in a hint is Python, names the things of the drawing file, and clears its finding.

Each drawing of `tests/hint_drawings.py` and each edit of Tumbler runs with names that are not
the tags too, because a hint that writes the tag of `pump = Motor("MTR1")` can't be pasted.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hint_drawings import DRAWINGS, HEAD
from pasted import build, clears, codes_of, loose_names, parses, renamed, tags_as_code
from test_build import CHECKS, tumbler
from test_findings import TUMBLER_EDITS, edit
from test_stand_ins import CASES as LEFT_OUT
from test_stand_ins import HEAD as LEFT_OUT_HEAD

import ferrule
from ferrule.connect import collect
from ferrule.findings import Finding
from ferrule.hints import Code, Hint, Named, Names, New, code_list, py_name, spread

BLOCK = "the code is the form of a block, and the reader fills in each `...`"
MOVES = "the part moves to another place in the row, or to a row of its own"
SERIES = "the reader puts the contact in the row of the input"
UNMARKED = "the code goes in the power() of the row, and the caret marks another part of the row"

CHOICES = {
    ("bad-item", "common of a PLC"): "the reader picks the terminal, or names the wire",
    ("block-sheet", "module"): "the reader picks the sheet that draws the device",
    ("chained", "five coils"): "the reader picks where each wire of the chain starts",
    ("chained", "two contactors and a motor"): "the reader starts the row of one contactor again",
    (
        "contact-twice",
        "aux contact that a block can add",
    ): "the reader picks the contact or the block",
    ("contact-twice", "contact in two rows"): "the reader names the end of the first row",
    ("endpoint-outside-row", "load"): BLOCK,
    ("ends-meet", "two switches"): "the code replaces two headers, and the reader moves their rows",
    ("guard-not-in-series", "overload"): BLOCK,
    ("guard-not-in-series", "two contactors"): "the reader picks the place in the rows",
    ("line-count", "too few terminals"): "the reader picks the terminal to add",
    ("mount-misfit", "socket"): "the code is one line of a class that the reader writes",
    ("not-a-block", "wire"): BLOCK,
    ("not-fed", "terminal"): "the reader picks the row that feeds the terminal",
    ("not-source", "coil"): MOVES,
    ("not-started", "terminal"): "the reader writes the row that the terminal starts",
    ("not-tapped", "terminal in a block"): BLOCK,
    ("not-through", "coil in a wire"): MOVES,
    ("one-channel", "an unused contact"): SERIES,
    ("one-channel", "a spare contact"): SERIES,
    ("one-channel", "both contacts in one channel"): SERIES,
    ("one-channel", "the only contact"): "the reader adds a contact to the declaration",
    ("option-value", "names of relays with tags"): "the reader takes relays= out",
    ("option-value", "names set after the declaration"): "the reader takes the assignment out",
    ("power-as", "rail"): BLOCK,
    ("ret-two-points", "source"): UNMARKED,
    ("row-outside-sheet", "row"): BLOCK,
    ("screw-full", "return"): "the reader picks which wire to move",
    ("symmetric-fed", "contact"): UNMARKED,
    ("unused-point", "point"): "the reader writes the row that the point starts",
    ("wire-outside-power", "limit switch"): BLOCK,
    ("wrong-verb", "contact in a load"): BLOCK,
    ("wrong-test-output", "an unused output"): "the reader starts the row of the input again",
    ("wrong-test-output", "a spare output"): "the reader starts the row of the input again",
    ("wrong-verb", "contact of a relay of a module"): BLOCK,
}
"""The hints whose code does not clear the finding as it stands, and why.

A hint that a reader can paste may not be here: the test fails when its code clears the finding.
"""

CASES = [
    pytest.param(code, case, HEAD + body, id=f"{code}: {case}") for code, case, body in DRAWINGS
]
RENAMED = [pytest.param(False, id="names like the tags"), pytest.param(True, id="snake_case")]


def check_code(findings: list[Finding], text: str) -> None:
    """Fail when the code of a hint is no Python, or reads a name that *text* does not bind."""
    for found in findings:
        codes = codes_of(found)
        assert all(parses(code) for code in codes), (found.code, codes)
        # The reader picks what stands for `NAME`, the end of a wire, and for `point`.
        loose = loose_names(codes, text) - {"NAME", "point"}
        assert not loose, (found.code, codes, loose)


@pytest.mark.parametrize("rename", RENAMED)
@pytest.mark.parametrize(("code", "case", "text"), CASES)
def test_the_code_of_a_hint_clears_its_finding(
    tmp_path: Path, code: str, case: str, text: str, rename: bool
) -> None:
    text = renamed(text) if rename else text
    path = tmp_path / "panel.py"
    findings = build(path, text)
    check_code(findings, text)
    found = next(f for f in findings if f.code == code)
    assert codes_of(found), found.hint
    cleared = clears(path, text, found)
    if (code, case) in CHOICES:
        assert cleared is None, f"the hint can be pasted, so it is no choice: {found.hint}"
    else:
        assert cleared is not None, found.hint


def test_each_choice_is_a_drawing() -> None:
    assert CHOICES.keys() <= {(code, case) for code, case, _ in DRAWINGS}


@pytest.mark.parametrize(
    ("code", "line", "old", "new"),
    [(code, line, old, new) for code, _, line, old, new, _ in TUMBLER_EDITS],
)
def test_the_code_of_each_hint_for_tumbler_names_what_the_file_binds(
    tmp_path: Path, code: str, line: int, old: str, new: str
) -> None:
    text = renamed(edit(line, old, new))
    findings = build(tmp_path / "tumbler.py", text)
    assert code in {f.code for f in findings}
    check_code(findings, text)


DC = 'P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")\n'
# The hints of these findings name a part in their words.
IN_WORDS = {
    "volts-mismatch": """\
with MAIN: CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
""",
    "same-supply": """\
with MAIN: CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())
with Sheet("S"):
    with power(P1, ret=P1): load(CR1)
""",
    "point-current": """\
with MAIN:
    PLC1, PLC2 = C0_10DD2E_D("PLC1"), C0_10DD2E_D("PLC2")
    AI3 = C0_04THM("AI3", cpu=PLC2)
    PLC1.pin({("C1", "C2", "0V"): N1, ("V1", "V2"): P1})
with Sheet("S"):
    with power(P1, ret=N1), wire(PLC1.y[1]): load(PLC2.logic)
""",
    "polarity": """\
@dataclass(kw_only=True)
class Taps(Device):
    volts_a: str | None = None
    volts_b: str | None = None
    takes = {"volts_a": ("volts", "top", "low"), "volts_b": ("volts", "high", "low")}
    low, high, top = Source("X0"), Source("X1"), Source("X2")
with MAIN:
    T1 = Taps("T1", volts_a="48vdc", volts_b="24vdc")
    K1 = SolidStateRelay("K1", volts="24vdc").pin("3", T1.low).pin("4", T1.high)
""",
    "bypassed": """\
with MAIN:
    CR1 = ControlRelay("CR1").pin("14", L1)
    CR2 = ControlRelay("CR2").pin("A1", L1).pin("A2", N).pin("13", L1).pin("14", L1)
""",
}

TEXTS = [
    *(pytest.param(HEAD + body, id=f"{code}: {case}") for code, case, body in DRAWINGS),
    *(pytest.param(HEAD + DC + body, id=code) for code, body in IN_WORDS.items()),
    *(
        pytest.param(LEFT_OUT_HEAD + case[0], id=f"left out: {name}")
        for name, case in LEFT_OUT.items()
    ),
    *(
        pytest.param(edit(line, old, new), id=f"tumbler {line}: {code}")
        for code, _, line, old, new, _ in TUMBLER_EDITS
    ),
    *(pytest.param(tumbler(*edits), id=f"tumbler {at}: {code}") for code, at, edits, _ in CHECKS),
]


EXAMPLES = ('C1("L4,L5,L6")', "load(C1.coil)", "PLC1.ethernet", "PWS1.neg", "TB2.N", 'L1["X2"]')
"""The code in hints that shows a form, and names no thing of the drawing."""


@pytest.mark.parametrize("text", TEXTS)
def test_a_hint_with_no_code_writes_no_tag_where_code_goes(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    tags = {py_name(rec.tag) for rec in [*project.devices, *project.strips, *project.cables]}
    hints = tags_as_code(ferrule.build(project).findings, tags)
    assert [hint for hint in hints if not any(shown in hint for shown in EXAMPLES)] == []


@pytest.mark.parametrize("code", IN_WORDS)
def test_a_hint_names_a_part_in_its_words_as_the_file_does(tmp_path: Path, code: str) -> None:
    text = renamed(HEAD + DC + IN_WORDS[code])
    findings = build(tmp_path / "panel.py", text)
    assert "my_" in next(f.hint for f in findings if f.code == code)


# ── the names of a file ────────────────────────────────────────────────


def findings_of(folder: Path, text: str, name: str = "panel.py") -> list[Finding]:
    return build(folder / name, text)


def hint_of(folder: Path, text: str, code: str) -> str:
    return next(f.hint for f in findings_of(folder, text) if f.code == code)


UNPINNED = """\
from ferrule import *
from ferrule.hardware.generic import Motor
FIELD = Location("Field")
{rails}
with FIELD:
    {motor}
with Sheet("S"):
    with power(L1, L2, L3): load({name})
"""
RAILS = 'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")'


def test_a_hint_names_a_device_and_a_rail_as_the_file_does(tmp_path: Path) -> None:
    rails = f'{RAILS}\nground = Rail.earth("PE")'
    text = UNPINNED.format(rails=rails, motor='pump = Motor("MTR1")', name="pump")
    (found,) = findings_of(tmp_path, text)
    assert found.message == "MTR1:PE (Earth) is unconnected"
    assert found.hint == "connect it with pump.pin(Earth, ground); an earth pin can't be a spare"


def test_a_hint_never_names_another_device(tmp_path: Path) -> None:
    # The file binds MTR1 to the motor MTR2, and MTR1 itself to no name.
    motors = 'MOTORS = [Motor("MTR1")]; MTR1 = Motor("MTR2")'
    rails = f'{RAILS}\nPE = Rail.earth("PE")'
    text = UNPINNED.format(rails=rails, motor=motors, name="MOTORS[0], MTR1")
    text = text.replace("load(MOTORS[0], MTR1)", "load(MOTORS[0])").replace(
        'Motor("MTR2")', 'Motor("MTR2").spare("T1", "T2", "T3").pin(Earth, PE)'
    )
    hint = hint_of(tmp_path, text, "unconnected-pin")
    assert hint == "connect it with MTR1_2.pin(Earth, PE); an earth pin can't be a spare"


NAMED = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
FIELD = Location("Field")
"""
ROW = 'with Sheet("S"):\n    with power(L1, L2, L3): load({})\n'
PUMP = 'with FIELD: pump = Motor("MTR1")\n'
OTHER = 'with FIELD: {} = Motor("MTR2").pin(Earth, PE).spare("T1", "T2", "T3")\n'


@pytest.mark.parametrize(
    ("body", "name"),
    [
        pytest.param(PUMP + ROW.format("pump"), "pump", id="bound once"),
        pytest.param(PUMP + ROW.format("pump") + OTHER.format("pump"), "MTR1", id="bound again"),
        pytest.param(
            f'with FIELD: motors = [Motor("MTR1")]\n{ROW.format("motors[0]")}'
            "for pump in motors: pass\n",
            "MTR1",
            id="the target of a loop",
        ),
        pytest.param(
            f'with FIELD: motors = [Motor("MTR1")]\n{ROW.format("motors[0]")}'
            "for MTR1 in motors: pass\n",
            "MTR1_2",
            id="the target of a loop is the tag",
        ),
        pytest.param(
            f'with FIELD: motors = [Motor("MTR1")]\n{ROW.format("motors[0]")}'
            "for motor in motors: pump = motor\n",
            "MTR1",
            id="bound in a loop",
        ),
        pytest.param(
            PUMP + ROW.format("pump") + "MTR1 = 3\ndel pump, MTR1\n", "MTR1_2", id="deleted"
        ),
        pytest.param(
            "def field():\n    with FIELD: MTR1 = Motor('MTR1')\n    return [MTR1]\n"
            f"motors = field()\n{ROW.format('motors[0]')}",
            "MTR1_2",
            id="bound in a function",
        ),
        pytest.param(
            PUMP + OTHER.format("MTR1") + ROW.format("pump") + "pump, MTR1 = MTR1, pump\n",
            "MTR1_2",
            id="two names that change places",
        ),
        pytest.param(
            f'with FIELD: _pump = Motor("MTR1")\n{ROW.format("_pump")}', "_pump", id="an underscore"
        ),
        pytest.param(f'with FIELD: _ = Motor("MTR1")\n{ROW.format("_")}', "MTR1", id="the name _"),
        pytest.param(
            f'with FIELD: _pump = spare = Motor("MTR1")\n{ROW.format("spare")}',
            "spare",
            id="an underscore and another name",
        ),
    ],
)
def test_a_name_counts_when_the_file_binds_it_once(tmp_path: Path, body: str, name: str) -> None:
    hint = hint_of(tmp_path, NAMED + body, "unconnected-pin")
    assert hint == f"connect it with {name}.pin(Earth, PE); an earth pin can't be a spare"


@pytest.mark.parametrize(
    "star",
    [
        "from devices import *\n",
        "with FIELD:\n    from devices import *\n",
        "try: from devices import *\nfinally: pass\n",
    ],
)
def test_a_star_import_after_a_name_takes_the_name_from_both(tmp_path: Path, star: str) -> None:
    # Where the reader pastes the hint, pump is still the other motor.
    (tmp_path / "devices.py").write_text(NAMED + PUMP, encoding="utf-8")
    mine = NAMED.replace('FIELD = Location("Field")', "from devices import FIELD")
    text = f"import devices as d\n{mine}{OTHER.format('pump')}{ROW.format('d.pump')}"
    path = tmp_path / "panel.py"
    path.write_text(f"{text}{star}", encoding="utf-8")
    project = ferrule.record(path)
    (motor,) = [rec for rec in project.devices if rec.tag == "MTR1"]
    assert motor.code.text(project.names(str(path))) == "MTR1"


def test_a_sheet_file_that_is_half_saved_gives_no_names(tmp_path: Path) -> None:
    broken = "import pathlib\npathlib.Path(__file__).write_text('pump = (')\n"
    (tmp_path / "devices.py").write_text(NAMED + PUMP + broken, encoding="utf-8")
    path = tmp_path / "panel.py"
    path.write_text(f"from ferrule import *\nfrom devices import *\n{ROW.format('pump')}", "utf-8")
    project = ferrule.record(path)
    assert project.devices[0].code.text(project.names(str(tmp_path / "devices.py"))) == "MTR1"


TWO_SUPPLIES = """\
with MAIN:
    psu = PowerSupply("PS1"); psu2 = PowerSupply("PS2")
    my_c = Contactor("C1", aux="NO"); other = ControlRelay("CR2")
    lamp = ControlRelay("CR1").pin("A1", L1)
    tb = Strip("TB1", A=Terminals([5]), P=Bank(2)); lead = Cable("CBL1", cores=2)
hot, com = psu.pos("P24"), psu.neg("M24")
hot2, com2 = psu2.pos("P24"), psu2.neg("M24")
held = Rail.supply("HOLD", volts="24vdc")
@dataclass(kw_only=True)
class Swap(Device):
    line = Transform("R", Return("S"), default=True)
    low = Source("high")
    high = Source("low")
with MAIN: swap = Swap("X1"); drive = Drive("VFD1"); motor = Motor("MTR1").pin("T1", L1)
"""


@pytest.mark.parametrize(
    ("row", "to"),
    [
        ("with power(hot, ret=com): load(lamp)", "hot"),
        # Two supplies have outputs with one name.
        ("with power(hot2, ret=com2): load(lamp)", "hot2"),
        ("with power(hot, ret=com), wire(my_c.aux): load(lamp)", 'my_c["14"]'),
        ("with power(hot, ret=com), wire(my_c.aux, tb[5]): load(lamp)", "tb[5]"),
        ("with power(hot, ret=com), wire(my_c.aux, tb.P): load(lamp)", "tb.P"),
        ("with power(hot, ret=com), wire(my_c.aux, lead[1]): load(lamp)", "lead[1]"),
        # Another output has the name of this output's pin.
        ('with power(swap.high("HI"), ret=N): load(lamp)', 'swap.high("HI")'),
        # The output has three lines, and the pin is on one of them.
        ('with power(drive.output("U1,V1,W1")): load(motor)', 'drive["U/T1"]'),
        # The point has the tag of a rail.
        ("with power(L2, ret=N), wire(my_c.aux) as HOLD: load(other); load(lamp)", "HOLD"),
    ],
)
def test_a_hint_writes_the_other_point_of_a_pin_as_code(tmp_path: Path, row: str, to: str) -> None:
    body = f'{TWO_SUPPLIES}with Sheet("S"):\n    {row}\n'
    hint = hint_after_head(tmp_path, body, "pin-two-points")
    assert hint.endswith(f"change the connection to {to}")


@pytest.mark.parametrize(
    "body",
    [
        'def relay(tag): return ControlRelay(tag)\nstop = relay("CR1")\n',
        '[stop] = [ControlRelay(tag) for tag in ("CR1",)]\n',
        'for tag in ("CR1",): ControlRelay(tag)\n',
        'def strip(tag): return Strip(tag, P=Bank(2))\nstop = strip("CR1")\n',
    ],
)
def test_a_hint_repeats_no_variable_of_a_declaration(tmp_path: Path, body: str) -> None:
    assert hint_after_head(tmp_path, body, "outside-location").endswith('("CR1", ...)')


@pytest.mark.parametrize(
    ("call", "code"),
    [
        ('AuxBlock(tag=None,aux="NO")', 'AuxBlock("K1", aux="NO")'),
        ('AuxBlock(None,aux="NO")', 'AuxBlock("K1", aux="NO")'),
        ('AuxBlock(aux="NO", tag = None)', 'AuxBlock("K1", aux="NO")'),
        (
            'AuxBlock(aux="NO", description="a tag=None, b")',
            'aux="NO", description="a tag=None, b")',
        ),
        ('(lambda kind: AuxBlock(aux=kind))("NO")', 'AuxBlock("K1", ...)'),
    ],
)
def test_the_tag_in_a_hint_takes_the_place_of_a_tag_of_none(
    tmp_path: Path, call: str, code: str
) -> None:
    body = f"with MAIN: block = {call}\nblock.pin('53', L1).pin('54', N)\n"
    assert code in hint_after_head(tmp_path, body, "untagged")


def test_a_name_from_a_star_import_counts_until_the_file_binds_it_again(tmp_path: Path) -> None:
    (tmp_path / "devices.py").write_text(NAMED + PUMP, encoding="utf-8")
    text = f"from ferrule import *\nfrom devices import *\n{ROW.format('pump')}L1.pin\n"
    for more, name in (("", "pump"), ("pump = 3\n", "MTR1")):
        path = tmp_path / "panel.py"
        path.write_text(text.replace("L1.pin\n", more), encoding="utf-8")
        project = ferrule.record(path)
        assert project.devices[0].code.text(project.names(str(path))) == name


@pytest.mark.parametrize("on", ["relays[0]", 'panel["fan"]', "drives.fan", "relays[-1]"])
@pytest.mark.parametrize(
    ("row", "code", "hint"),
    [
        ("sense({}.coil)", "wrong-verb", "end the row on it with load({}.coil)"),
        ("load({}.coil[3])", "unknown-part", "write {}.coil"),
    ],
)
def test_a_hint_that_replaces_code_repeats_its_words(
    tmp_path: Path, on: str, row: str, code: str, hint: str
) -> None:
    body = (
        "from types import SimpleNamespace\n"
        'with MAIN: relays = [ControlRelay("CR1")]\n'
        'panel, drives = {"fan": relays[0]}, SimpleNamespace(fan=relays[0])\n'
        f'with Sheet("S"):\n    with power(L1, ret=N): {row.format(on)}\n'
    )
    assert hint_after_head(tmp_path, body, code) == hint.format(on)


def test_a_name_for_a_part_with_wire_numbers_is_not_the_part(tmp_path: Path) -> None:
    body = (
        'with MAIN:\n    M1 = Contactor("M1", aux="NO")\n    CR1 = ControlRelay("CR1")\n'
        'seal = M1.aux("5")\n'
        'with Sheet("S"):\n    with power(L1, ret=N), wire(seal): load(CR1)\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(HEAD + body, encoding="utf-8")
    project = ferrule.record(path)
    names = project.names(str(path))
    (row,) = [el for el in collect(project).uses if el.part == "aux"]
    assert row.code.text(names) == "seal"
    assert row.plain_code.text(names) == "M1.aux"


def test_the_name_of_an_earth_rail_that_a_hint_declares_is_free(tmp_path: Path) -> None:
    rails = f'{RAILS}\nPE = "the shop\'s ground"'
    text = UNPINNED.format(rails=rails, motor='MTR1 = Motor("MTR1")', name="MTR1")
    assert hint_of(tmp_path, text, "unconnected-pin") == (
        'connect it with PE2 = Rail.earth("PE2") and MTR1.pin(Earth, PE2); '
        "an earth pin can't be a spare"
    )


def test_a_rail_whose_name_is_no_python_name_gets_one(tmp_path: Path) -> None:
    text = 'from ferrule import *\nRail.supply("0V", volts="24vdc")\n'
    assert hint_of(tmp_path, text, "supply-one-line") == (
        "declare the return in the same call, such as "
        '_0V, N = Rail.supply("0V", neutral="N", volts="24vdc")'
    )


def test_a_hint_in_a_sheet_file_has_the_names_of_that_file(tmp_path: Path) -> None:
    (tmp_path / "devices.py").write_text(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        f"{RAILS}\n"
        'with Location("Main"): coil = Contactor("M1", aux="NO")\n',
        encoding="utf-8",
    )
    (tmp_path / "sheet_one.py").write_text(
        "from ferrule import *\nfrom devices import L1, L2, L3, coil as starter\n"
        'with Sheet("One"):\n    with power(L1, L2, L3): feed(starter)\n',
        encoding="utf-8",
    )
    findings = findings_of(tmp_path, "import devices\nimport sheet_one\n")
    hints = {(f.code, Path(f.where.file).name): f.hint for f in findings}
    assert hints["no-default", "sheet_one.py"].startswith(
        "end the row with load(starter) for its coil, or name the part, such as starter.poles;"
    )
    assert "coil.pin(Return, point)" in hints["unconnected-pin", "devices.py"]


# ── the small value that a hint is ─────────────────────────────────────


def test_a_code_writes_the_name_or_the_tag() -> None:
    motor, rail = object(), object()
    code = Code(Named(motor, "MTR1"), ".pin(Earth, ", Named(rail, "PE"), ")")
    assert str(code) == "MTR1.pin(Earth, PE)"
    assert code.text(Names({motor: "pump"})) == "pump.pin(Earth, PE)"
    # The file uses the tag of the rail for something else.
    assert code.text(Names({motor: "PE"}, frozenset({"PE"}))) == "PE.pin(Earth, PE_2)"


@pytest.mark.parametrize(
    ("tag", "taken", "name"),
    [
        ("R5-8", (), "R5_8"),
        ("1AH", (), "_1AH"),
        ("if", (), "if_"),
        ("PE", ("PE", "PE_2"), "PE_3"),
    ],
)
def test_a_free_name_is_one_that_python_takes(tag: str, taken: tuple[str, ...], name: str) -> None:
    assert Names({}, frozenset(taken)).free(tag) == name


def test_a_new_name_counts_up() -> None:
    names = Names({}, frozenset({"PE", "PE2", "L1"}))
    assert [names.new(name) for name in ("PE", "L1", "N")] == ["PE3", "L2", "N"]


def test_a_new_thing_has_one_name_in_its_code_and_its_tag() -> None:
    code = Code(New("PE"), " = Rail.earth(", New("PE", quoted=True), ")")
    assert str(code) == 'PE = Rail.earth("PE")'
    assert code.text(Names({}, frozenset({"PE"}))) == 'PE2 = Rail.earth("PE2")'


def test_a_hint_joins_words_and_code() -> None:
    codes = [Code("A"), Code("B"), Code("C")]
    hint = Hint("write ", spread(codes, last=" or "), "")
    assert str(hint) == "write A, B or C"
    assert str(code_list(codes)) == "A, B, C"


# ── what the hints of single findings say ──────────────────────────────


def hint_after_head(folder: Path, body: str, code: str) -> str:
    return hint_of(folder, HEAD + body, code)


def test_a_rail_with_no_name_is_a_finding(tmp_path: Path) -> None:
    (found,) = findings_of(tmp_path, "from ferrule import *\nPE = Rail.earth()\n")
    assert (found.code, found.message) == ("rail-name", "the rail has no name")
    assert found.hint == 'give the rail a name in quotes, such as Rail.earth("PE")'


def test_a_run_with_a_prefix_is_named_as_the_row_writes_it(tmp_path: Path) -> None:
    body = 'with MAIN: TB = Strip("TB", T=Terminals(["A1", "A2", "A3"]))\nTB["A1..A3"]\n'
    found = next(f for f in findings_of(tmp_path, HEAD + body) if f.code == "unknown-part")
    assert found.message == 'TB has no TB["A1..A3"]'
    assert found.hint == "write (TB.A1, TB.A2, TB.A3)"


def test_a_pin_with_the_tag_in_front_loses_the_tag(tmp_path: Path) -> None:
    body = 'with MAIN: relay = ControlRelay("CR1").pin("CR1:A1", L1)\n'
    hint = hint_after_head(tmp_path, body, "unknown-pin")
    assert hint == 'leave the tag out, and write "A1"'


@pytest.mark.parametrize(
    ("declared", "fix"),
    [
        ('Pushbutton("PB1")', "give it a contact in its declaration"),
        ('Empty("PB1")', "give its type a part"),
    ],
)
def test_a_device_with_no_part_is_not_asked_for_a_part(
    tmp_path: Path, declared: str, fix: str
) -> None:
    body = (
        "class Empty(Device):\n    pass\n"
        f'with MAIN:\n    PB1 = {declared}\n    CR1 = ControlRelay("CR1")\n'
        'with Sheet("S"):\n    with power(L1, ret=N), wire(PB1): load(CR1)\n'
    )
    hint = hint_after_head(tmp_path, body, "no-default")
    assert hint == f"PB1 has no part to name; {fix}"


def test_a_module_whose_terminals_are_all_tied_gets_no_group_of_terminals(tmp_path: Path) -> None:
    body = (
        'with MAIN:\n    PLC1 = C0_10DD2E_D("PLC1")\n'
        '    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])\n'
        'with FIELD: MTR1 = Motor("MTR1")\n'
        'with Sheet("S"):\n    with power(L1, L2, L3), wire(ZL1): load(MTR1)\n'
    )
    assert hint_after_head(tmp_path, body, "bare-strip") == (
        "mounting ties each terminal of ZL1 to a pin of the device plugged into it, so name the "
        "terminal of the pin that each line goes to, or land the row on another strip"
    )


@pytest.mark.parametrize(
    ("statement", "line"),
    [
        ("class Valve(Device): pass", "from ferrule.device import Device"),
        ('screw = Pin("SV1")', "from ferrule.parts import Pin"),
        ('pump = Motor("MTR1")', "from ferrule.hardware.generic import Motor"),
    ],
)
def test_a_name_that_the_file_did_not_import_says_which_line_to_add(
    tmp_path: Path, statement: str, line: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(f"from ferrule import *\n{statement}\n", encoding="utf-8")
    with pytest.raises(NameError) as raised:
        ferrule.record(path)
    assert raised.value.__notes__ == [f"Add this line at the top of the file: {line}"]


def test_a_name_that_ferrule_does_not_have_gets_no_line(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text("from ferrule import *\nload(PUMP)\n", encoding="utf-8")
    with pytest.raises(NameError) as raised:
        ferrule.record(path)
    assert not hasattr(raised.value, "__notes__")


def test_a_stale_lock_entry_names_the_strip_with_the_longest_tag(tmp_path: Path) -> None:
    text = HEAD + (
        "with MAIN:\n"
        '    first = Strip("TB", T=Terminals(2)).spare(1, 2)\n'
        '    second = Strip("TB 1", T=Terminals(1), P=Bank(2))\n'
        '    CR1 = ControlRelay("CR1").spare("contact")\n'
        'with Sheet("S"):\n    with power(L1, ret=N), wire(second.P): load(CR1)\n'
    )
    # The last entry names the bank P, so a row that names a whole strip did not write it.
    (tmp_path / "ferrule.lock").write_text(
        '[terminals]\n"TB 1 LS1:13" = "1"\n"TB LS1:13" = "2"\n"TB 1:P LS1:13" = "3"\n',
        encoding="utf-8",
    )
    stale = [f for f in findings_of(tmp_path, text) if f.code == "lock-stale"]
    hints = {f.where.line: f.hint.split(" in the row")[0] for f in stale}
    assert (hints[2], hints[3]) == ("write second[1]", "write first[2]")
    assert hints[4].startswith("if the row is gone, delete the entry with ferrule unlock ")
