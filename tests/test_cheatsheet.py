"""Check `src/ferrule/cheatsheet.md` against the code.

The Python blocks of the sheet are one drawing file, and it builds without an error or a
warning. The first block is a complete drawing too. Each piece of code in a table or a sentence
is in one of the lists below, or has a test of its own, such as the commands. A piece that is
in none fails `test_each_piece_of_code_is_checked`, so nobody can add one that ferrule doesn't
have. Nothing checks the words around the code. Read them when you change the code that they
describe.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import re
import subprocess
import sys
import tomllib
from functools import cache
from pathlib import Path
from typing import get_args, get_type_hints

import pytest
import test_docs
from picture_files import BASELINE

import ferrule
from ferrule import parts
from ferrule.cli import _parser, main
from ferrule.colors import CIRCUITS
from ferrule.data import nfpa_colors
from ferrule.device import ROLES, Device
from ferrule.hardware import generic
from ferrule.parts import Load, Part
from ferrule.quantities import Kind
from ferrule.settings import applied
from ferrule.style import NAMED, PRESETS, Style
from ferrule.symbols import SYMBOLS
from ferrule.wirelist import wire_list

SHEET = Path(ferrule.__file__).with_name("cheatsheet.md")
TEXT = SHEET.read_text(encoding="utf-8")
SITE = "https://pyrung.com/ferrule/"
# The parts of the site that a script writes, so they have no page in docs/.
GENERATED = ("devices/", "devices/symbols/", "reference/")

# The keys of ferrule.toml for users, as docs/decisions.md lists them under "Drawings".
KEYS = {
    "style",
    "sheet_size",
    "sheet_layout",
    "circuits",
    "border",
    "wire_numbers",
    "comments",
    "draw_spares",
}
COLORS = "wire_colors"
# What the command that lists the types starts with.
LIST = 'python -c "'
# The name of `from ferrule import *` that the sheet leaves out. Only some device types of your
# own need it, and the guide explains it there.
LEFT_OUT = {"tolerance_of"}
# What a row writes for a contact, in the order of the table of contacts. A row of the table that
# goes away takes away what it teaches, so it goes from this list too.
ROWS = [
    *("x", "x.nc", "x.contact[1].nc", "x.contact[2].nc", "x.no", "x.nc", "x.no", "x.nc"),
    *("x.contact[1]", 'x.contact["23..24"]', "x.contact.nc", "x.contact[2].no"),
    *("x.aux", "x.aux.nc", "x.trip.nc", "x.no", "x.timed", "x.hand", "x.auto", "x.off_auto"),
]
# The parts of the language that a drawing writes after a dot, or after a wire().
DOTTED = (".pin(", ".spare(", ".mount(", ".nc", ".no", " as ")

# What each program below starts with.
START = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_10DD2E_D, RS4N_DE
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Input, Load, Pin, Source, Through
"""
DEVICES = """\
machine = Location("Machine")
with machine:
    lid = LimitSwitch("LS1")
with Location("Panel") as panel:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    DC_24V, DC_0V = Rail.supply("24vdc", neutral="0vdc", volts="24vdc")
    PE = Rail.earth("PE")
    a, b = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NO")
    lamp, motor = PilotLight("PL1"), Motor("MTR1")
    starter, overload = Contactor("M1"), Overload("OL1")
"""
ROW = 'with Sheet("S"), power(DC_24V, ret=DC_0V):\n'
MOTOR = 'with Sheet("S"), power(L1, L2, L3):\n'
STRIP = (
    'with panel:\n    TB1 = Strip("TB1", P=Bank(4), N=Bank(3), J=Comb(), N2=Bank(2), '
    'T=Terminals(3), G=Terminals(["PE"]))\n'
)
# ferrule checks the options of a device only when the device is in a location. So each piece
# that declares one goes in `panel`.
PLC = 'with panel: x = C0_10DD2E_D("PLC1")'
MODULE = 'with panel: x = RS4N_DE("R5-8")'
OWN = 'class Own(Device):\n    one = {}\nwith panel: x = Own("X1")\n'

# Each piece of code of the sheet that is no drawing alone, with a drawing around it. `{}` is
# the place of the piece. None is for a piece that declares a rail of `DEVICES`, so its program
# has no other line.
PIECES = {
    'with Sheet("Power"):': "{}\n    with power(DC_24V, ret=DC_0V): load(lamp)",
    "with power(L1, L2, L3):": 'with Sheet("S"):\n    {} load(motor)',
    "with power(DC_24V, ret=DC_0V):": 'with Sheet("S"):\n    {} load(lamp)',
    "with wire(a, b):": ROW + "    {} load(lamp)",
    "with chain():": ROW + "    {} load(lamp)",
    "with wire(a) as NAME:": ROW + "    {} ...\n    with power(NAME): load(lamp)",
    "power(NAME)": ROW + "    with wire(a) as NAME: ...\n    with {}: load(lamp)",
    "with wire(a) as (A, B, C):": (
        "a = overload\n" + MOTOR + "    {} ...\n    with power(A, B, C): load(motor)"
    ),
    "load(x)": "x = lamp\n" + ROW + "    {}",
    "sense(x)": OWN.format('Input("X1")') + ROW + "    {}",
    "feed(x)": STRIP + "x = TB1.P\n" + ROW + "    {}",
    "Or(a, b)": ROW + "    with wire({}): load(lamp)",
    "And(a, b)": ROW + "    with wire(Or({}, lid.no)): load(lamp)",
    'comment("text")': ROW + "    {}\n    load(lamp)",
    'x.pin("A2", DC_0V)': "x = starter\n{}",
    'x.spare("Y4")': PLC + "\n{}",
    "x.mount(y)": "x, y = starter, overload\n{}",
    "load(starter)": ROW + "    {}",
    "wire(starter)": MOTOR + "    with {}: load(motor)",
    "print(starter)": "{}",
    'aux={"25..26": "NO"}': (
        'with panel: x = Contactor("M9", {})\n' + ROW + "    with wire(x.aux): load(lamp)"
    ),
    'L, N = Rail.supply("L", neutral="N", volts="120vac")': "with panel: {}",
    'L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="208y/120vac")': None,
    'PE = Rail.earth("PE")': None,
    'DC_24V = x.pos("24vdc")': 'with panel: x = PowerSupply("PS1")\n{}',
    "x.pin(Earth, PE)": "x = motor\n{}",
    "x.pin(Return, DC_0V)": "x = lamp\n{}",
    'x.pin({("C1", "C2"): DC_0V, "V1": DC_24V, Earth: PE})': PLC + "\n{}",
    'x.spare("X3", "X4")': PLC + "\n{}",
    'x.spare("5..8")': MODULE + "\n{}",
    'x.spare("poles")': "x = starter\n{}",
    "x.spare()": "x = starter\n{}",
    "TB1.P": STRIP + ROW + "    with wire(lid.no, {}): load(lamp)",
    'TB1["2.."]': STRIP + 'with Sheet("S"), power(DC_24V, ret={}): load(lamp)',
    "TB1[10]": STRIP + ROW + "    with wire(lid.no, {}): load(lamp)",
    "TB1[10, 11, 12]": STRIP + MOTOR + "    with wire({}): load(motor)",
    'TB1["10..12"]': STRIP + MOTOR + "    with wire({}): load(motor)",
    "TB1.PE": STRIP + 'with Sheet("S"), power(PE), wire({}): feed(motor.earth)',
    "TB1": STRIP + 'with Sheet("S", show=[{}]): ...',
    'show=["photo.jpg"]': 'with Sheet("S", {}): ...',
    "W2[1, 2, 3]": (
        'W2 = Cable("W2", cores=3, ends=(panel, machine))\n'
        "with machine: pump = Motor('MTR2')\n" + MOTOR + "    with wire({}): load(pump)"
    ),
    'Cable("NET1", ends=(plc.ethernet, hmi.ethernet))': (
        'with panel: plc, hmi = C0_10DD2E_D("PLC1"), HMI("HMI1")\n{}'
    ),
    'lid.no("101")': ROW + "    with wire({}): load(lamp)",
    'lid.no("101", color="VIO")': ROW + "    with wire({}): load(lamp)",
    'lid.no(gauge="14 AWG", kind="high temp")': ROW + "    with wire({}): load(lamp)",
    'overload("1,2,3")': MOTOR + "    with wire({}): load(motor)",
    'x.pin("A1", DC_24V, color="VIO")': "x = starter\n{}",
    'Rail.supply("L", neutral="N", volts="120vac", color="ORG", gauge="14 AWG")': "with panel: {}",
    'Breaker("CB1", poles=3, main=True)': "with panel: {}",
    r'PressureSwitch("PS2", "Lube pressure\ncloses at 40 psi")': "with panel: {}",
    'class MySwitch(LimitSwitch): labels = {"13": "1", "14": "2"}': (
        '{}\nwith panel: my = MySwitch("LS2")\n' + ROW + "    with wire(my.no): load(lamp)"
    ),
    'Load("1", Return("2"))': OWN + ROW + "    load(x)",
    "default=True": (
        'class Own(Device):\n    one = Load("1", Return("2"), {})\n    two = Load("3", "4")\n'
        'with panel: x = Own("X1")\n' + ROW + "    load(x)"
    ),
    'Contact(no=("3", "4"), nc=("3", "5"))': OWN + ROW + "    with wire(x.one.no): load(lamp)",
    'Through("1", "2")': OWN + ROW + "    with wire(x): load(lamp)",
    'Input("X1", volts="24vdc")': OWN + ROW + "    sense(x)",
    'Source("+")': OWN + 'with Sheet("S"), power(x, ret=DC_0V): load(lamp)',
    'Earth("PE")': OWN + 'with Sheet("S"), power(PE): feed(x.one)',
    'Pin("C1")': OWN + 'x.pin("C1", DC_0V)',
}
# What the sections "Commands" and "ferrule.toml" name in their sentences, beside the commands,
# the options, the files, the keys and the values that a test below compares with the code.
NAMED_THERE = {"ferrule.toml", "check", "build", "lock", "uv run", "TB1:2"}
NAMED_THERE |= {COLORS, 'border = "zones"'}
# What the build says about a drawing that connects only a few of its pins.
UNFINISHED = {"unconnected-pin", "device-unused", "contacts-unused", "not-started", "not-fed"}
# Python's own words, and the name of a style without its quotes.
PLAIN = {"and", "or", "not", "if", "with", "us", "iec"}


def section(heading: str) -> str:
    """Return the text under *heading*, up to the next heading."""
    (found,) = re.findall(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", TEXT, re.M | re.S)
    return found


def table(text: str) -> list[list[str]]:
    """Return the cells of each row of the only table in *text*, without its two head lines."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines[2:]]


def codes(text: str) -> list[str]:
    """Return each piece of code between backticks in *text*, outside the blocks."""
    return re.findall(r"`([^`\n]+)`", re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S))


def blocks(language: str) -> list[str]:
    """Return the text of each fenced block of *language*, in order."""
    return re.findall(rf"^```{language}\n(.*?)^```$", TEXT, re.M | re.S)


def built(folder: Path, text: str) -> ferrule.BuiltProject:
    """Return the build of the drawing *text*, in which no line has a mistake.

    A warning or an error that only says that the drawing is not finished is no mistake here.
    """
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    result = ferrule.build(ferrule.record(path))
    wrong = [
        f"{found.code}: {found.message}"
        for found in result.findings
        if found.level != "info" and found.code not in UNFINISHED
    ]
    assert wrong == [], text
    return result


def contacts() -> list[tuple[str, str, str]]:
    """Return each contact of the table: the declaration of its device, the code in a row, and its pins."""
    return [
        (declaration.strip("`"), row, pins)
        for declaration, rows in table(section("Contacts"))
        for row, pins in re.findall(r"`([^`]+)` ([^,]+)", rows)
    ]


@pytest.mark.parametrize("whole", [False, True], ids=["first block", "whole sheet"])
def test_the_blocks_are_a_drawing_that_builds(
    whole: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drawing = blocks("python") if whole else blocks("python")[:1]
    (tmp_path / "panel.py").write_text("\n".join(drawing), encoding="utf-8")
    (style,) = blocks("toml")
    (tmp_path / "ferrule.toml").write_text(style, encoding="utf-8")
    assert main(["build", "--strict", str(tmp_path / "panel.py")]) == 0, capsys.readouterr().out
    # The sheet names each kind of file that the build writes.
    written = {re.sub(r"page-[\d.]+\.svg", "page-2.svg", path.name) for path in tmp_path.iterdir()}
    named = {code for code in codes(section("Commands")) if code.startswith("panel.")}
    assert written - {"panel.py", "ferrule.toml"} == named - {"panel.ferrule.lock"}


@pytest.mark.parametrize(("declaration", "row", "pins"), contacts())
def test_a_row_lands_on_the_pins_of_the_table(
    declaration: str, row: str, pins: str, tmp_path: Path
) -> None:
    text = f"""{START}
with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    {declaration}
    light = PilotLight("PL9")
with Sheet("S"), power(L, ret=N), wire({row}):
    load(light)
"""
    wires = wire_list(built(tmp_path, text))
    ends = {end for wire in wires for end in (wire.start, wire.end)}
    tag = declaration.split('"')[1]
    assert {end for end in ends if end.startswith(f"{tag}:")} == {
        f"{tag}:{pin}" for pin in pins.split("-")
    }


def test_the_table_has_each_form_of_a_contact() -> None:
    assert [row for _, row, _ in contacts()] == ROWS


@pytest.mark.parametrize("piece", PIECES)
def test_a_piece_of_code_does_what_ferrule_accepts(piece: str, tmp_path: Path) -> None:
    around = PIECES[piece]
    (tmp_path / "photo.jpg").write_bytes(BASELINE)
    if around is None:
        built(tmp_path, f"{START}\n{piece}\n")
    else:
        built(tmp_path, f"{START}{DEVICES}{around.replace('{}', piece)}\n")


def test_the_words_that_name_a_part_are_those_of_its_role() -> None:
    names = {**vars(parts), "Earth": ferrule.Earth}
    seen = {}
    for part, _, words in table(section("A device type of your own")):
        made = eval(part.strip("`"), names)
        if isinstance(made, Part):
            verbs = {code.removesuffix("()") for code in codes(words)}
            allowed = {verb for verb, roles in ROLES.items() if made.role in roles}
            seen[part] = verbs == allowed
    assert len(seen) == 5 and all(seen.values()), seen


def test_the_sheet_has_every_word_of_the_language() -> None:
    code = "\n".join([*blocks("python"), *codes(TEXT)])
    words = [name for name in ferrule.__all__ if not re.search(rf"\b{name}\b", code)]
    assert set(words) == LEFT_OUT
    assert [each for each in DOTTED if each not in code] == []


def options(command: str) -> set[str]:
    """Return each option of *command* but --help."""
    (commands,) = (
        action for action in _parser()._actions if isinstance(action, argparse._SubParsersAction)
    )
    return {o for o in commands.choices[command]._option_string_actions if o.startswith("--")} - {
        "--help"
    }


def test_the_commands_and_their_options_exist() -> None:
    text = section("Commands")
    commands = [row[0].strip("`").split() for row in table(text)]
    names = "init cheatsheet check build lock unlock"
    assert [name for _, name, *_ in commands] == names.split()
    for _, *arguments in commands:
        _parser().parse_args(arguments)
    named = {code for code in codes(text) if code.startswith("--")}
    # The sheet leaves out two options, and `--help` lists them.
    assert named - {"--help"} == options("build") - {"--json", "--nicknames"}
    assert options("build") - options("check") == {"--out"}
    assert options("lock") == options("build")


def test_the_command_prints_the_sheet(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["cheatsheet"]) == 0
    assert capsys.readouterr().out == TEXT
    # A file or a pipe on Windows is written in the code page of the computer, and every code
    # page has the ASCII characters.
    assert TEXT.isascii()


def test_the_command_ends_well_when_its_pipe_closes_early() -> None:
    """`ferrule cheatsheet | head -1` reads one line."""
    command = [sys.executable, "-m", "ferrule", "cheatsheet"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as ran:
        assert ran.stdout is not None and ran.stderr is not None
        assert ran.stdout.readline().strip() == b"# ferrule cheat sheet"
        ran.stdout.close()
        assert ran.stderr.read() == b""
    assert ran.returncode == 0


def test_the_table_of_ferrule_toml_has_each_key_for_users() -> None:
    hints = get_type_hints(Style)
    text = section("ferrule.toml")
    rows = {key.strip("`"): row for key, *row in table(text)}
    assert set(rows) == KEYS
    of_iec = set()
    for key, (_, values) in rows.items():
        kind = Style if key == "style" else hints[key]
        if kind is bool:
            allowed = {"true": True, "false": False}
        else:
            named = NAMED.get(kind) or {value: value for value in get_args(kind)}
            allowed = {f'"{name}"': value for name, value in named.items()}
        assert set(codes(values)) == set(allowed), key
        us, iec = (
            PRESETS["us"] if key == "style" else getattr(PRESETS[style], key)
            for style in ("us", "iec")
        )
        assert allowed[codes(values)[0]] == us, key
        if iec != us:
            of_iec |= {name for name, value in allowed.items() if value == iec}
    (said,) = re.findall(r"^The defaults of `iec` are ([^.]+)\.", text, re.M)
    assert set(codes(said)) == of_iec


def test_the_colors_are_the_defaults() -> None:
    (block,) = blocks("toml")
    stated = tomllib.loads(block)
    assert set(stated[COLORS]) == set(CIRCUITS)
    assert applied(stated, "iec").faults == ()
    assert applied(stated, "us").colors == nfpa_colors()


@cache
def keywords() -> set[str]:
    """Return each keyword that a declaration accepts."""
    types = [vars(generic)[name] for name in generic.__all__]
    calls = [
        ferrule.Project,
        ferrule.Sheet,
        ferrule.power,
        Load,
        *(t for t in types if isinstance(t, type)),
    ]
    return {name for call in calls for name in inspect.signature(call).parameters}


def is_known(code: str) -> bool:
    """Say whether *code* is a name, a value or a keyword that ferrule has."""
    name = re.sub(r"\((\.\.\.)?\)$", "", code)
    if name in ferrule.__all__ or any(name == each.strip(" (") for each in DOTTED):
        return True
    if re.fullmatch(r"\w+=", code):
        return code[:-1] in keywords()
    if re.fullmatch(r'"\w+"', code):
        # The name of a symbol, or the kind of a value in `takes`.
        return code.strip('"') in {*SYMBOLS["ansi"], *get_args(Kind)}
    if code.startswith("python -m pydoc "):
        name = code.removeprefix("python -m pydoc ferrule.hardware.generic.")
        return issubclass(getattr(generic, name), Device)
    module = code.removeprefix("ferrule.hardware.")
    if module in ("generic", "automationdirect"):
        return importlib.import_module(f"ferrule.hardware.{module}").__all__ != []
    if code in ("NO", "NC", "SPDT", "DPDT"):
        return True  # The table of contacts has a declaration with each.
    # A name that the drawing of the sheet declares.
    return re.search(rf"^ *{code} *=", "\n".join(blocks("python")), re.M) is not None


def test_the_command_that_lists_the_types_prints_each(capsys: pytest.CaptureFixture[str]) -> None:
    (command,) = (code for code in codes(TEXT) if code.startswith(LIST))
    exec(command.removeprefix(LIST).removesuffix('"'), {})
    assert capsys.readouterr().out.split() == generic.__all__


def test_the_words_of_a_test_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lines of the table, in order, are one test of the drawing of the sheet."""
    head = codes(section("Tests").split("|")[0])[:2]
    first, *moves = [code for row in table(section("Tests")) for code in codes(row[0])]
    mode = (
        "from ferrule.hardware.generic import Selector\nwith panel:\n    mode = Selector("
        '"SS9", positions="HAND OFF AUTO", contacts="AUTO")\n    auto = PilotLight("PL9")\n'
        'with Sheet("Mode"), power(DC_24V, ret=DC_0V), wire(mode.auto): load(auto)\n'
    )
    (tmp_path / "panel.py").write_text("\n".join([*blocks("python"), mode]), encoding="utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    # At the end, this puts back the `panel` of before, or none. Other tests have a panel.py too.
    monkeypatch.setitem(sys.modules, "panel", None)
    del sys.modules["panel"]
    names: dict[str, object] = {}
    exec("\n".join([*head, "from panel import auto, fault, lid, mixer, mode, plc, start"]), names)
    looks = "assert panel.on(fault) and panel.on(auto)"
    exec("\n    ".join([first, *moves, looks]), names)


def test_each_piece_of_code_is_checked() -> None:
    of_tables = {part for line in contacts() for part in line[:2]}
    # The tests of the commands and of ferrule.toml compare each of these with the code.
    commands, settings = section("Commands"), section("ferrule.toml")
    compared = {code for code in codes(commands) if code.startswith(("--", "panel."))}
    compared |= {code for row in table(commands) for code in codes(row[0])}
    compared |= {code for row in table(settings) for cell in row for code in codes(cell)}
    assert set(codes(commands + settings)) - compared <= NAMED_THERE | PLAIN
    of_tests = {*codes(section("Tests"))} - {"panel"}
    done = of_tables | compared | of_tests | NAMED_THERE | PLAIN
    pieces = [code for code in codes(TEXT) if code not in done and not code.startswith(LIST)]
    assert [code for code in pieces if code not in PIECES and not is_known(code)] == []
    assert [code for code in PIECES if code not in pieces] == []


def test_each_link_is_the_address_of_a_page_of_the_site() -> None:
    """The links work from the installed file too, so each one is a full address."""
    links = re.findall(r"\]\(([^)]+)\)", TEXT)
    assert links
    for link in links:
        assert link.startswith(SITE), link
        page, _, anchor = link.removeprefix(SITE).partition("#")
        assert page.endswith("/"), link
        if page in GENERATED or not test_docs.DOCS.exists():
            continue
        text = (test_docs.DOCS / f"{page.rstrip('/')}.md").read_text(encoding="utf-8")
        slugs = {
            re.sub(r"[^\w\- ]", "", heading).strip().lower().replace(" ", "-")
            for heading in re.findall(r"^#+ (.+)$", text, re.M)
        }
        assert not anchor or anchor in slugs, link


@pytest.mark.skipif(not test_docs.DOCS.exists(), reason="docs/ is not in the sdist")
def test_the_page_of_the_docs_includes_the_file_of_the_package() -> None:
    page = (test_docs.DOCS / "cheatsheet.md").read_text(encoding="utf-8")
    assert page == '--8<-- "src/ferrule/cheatsheet.md"\n'
    assert SHEET == test_docs.DOCS.parent / "src" / "ferrule" / "cheatsheet.md"
