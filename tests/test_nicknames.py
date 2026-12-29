"""The nickname file of a CLICK program: reading it, the I/O list's names, and the checks both ways.

`examples/tumbler/tumbler.nicknames.csv` names every wired I/O point of
Tumbler. Its names are stand-ins, not names from the PDF. The other cases
change a copy of it.
"""

from __future__ import annotations

import codecs
import json
from pathlib import Path

import pytest
from test_build import build_text, caret_text
from test_resolve import reverse

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.iolist import io_list
from ferrule.nicknames import ClickAddress, read_click_address, read_nicknames
from ferrule.parts import Input, Source, Through

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
TUMBLER = EXAMPLES / "tumbler" / "tumbler.py"
NICKNAMES = EXAMPLES / "tumbler" / "tumbler.nicknames.csv"
NO_LOCK = Path("no-such-folder") / "ferrule.lock"
HEADER = "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment\n"
CODES = ("io-unnamed", "nickname-unwired", "nickname-file", "address-twice")


def build(nicknames: Path | None) -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER), lock=NO_LOCK, nicknames=nicknames)


def named(built: BuiltProject) -> list[str]:
    """Return the concise form of each finding about nicknames, by its file's name."""
    return [f.concise() for f in built.findings if f.code in CODES]


def changed(tmp_path: Path, drop: str = "", add: str = "") -> Path:
    """Return a copy of Tumbler's nickname file without the row of *drop*, with *add* at the end."""
    lines = NICKNAMES.read_text(encoding="utf-8").splitlines(keepends=True)
    path = tmp_path / "names.csv"
    kept = "".join(n for n in lines if not drop or not n.startswith(drop))
    path.write_text(kept + add, encoding="utf-8")
    return path


# ── Addresses ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "address", "shown"),
    [
        ("X001", ClickAddress("X", 1), "X001"),
        ("x1", ClickAddress("X", 1), "X001"),
        (" Y6 ", ClickAddress("Y", 6), "Y006"),
        ("X101", ClickAddress("X", 101), "X101"),
        ("DS12", ClickAddress("DS", 12), "DS12"),
        ("df003", ClickAddress("DF", 3), "DF3"),
        ("XD0u", ClickAddress("XD", 0, "u"), "XD0u"),
    ],
)
def test_a_click_address_reads_in_any_case_and_prints_as_click_writes_it(
    text: str, address: ClickAddress, shown: str
) -> None:
    assert read_click_address(text) == address
    assert str(address) == shown


@pytest.mark.parametrize("text", ["", "X", "001", "X1.2", "X-1", "C1u", "XD1u", "X１"])
def test_a_text_that_is_not_a_click_address_reads_as_none(text: str) -> None:
    assert read_click_address(text) is None


def test_a_part_keeps_its_address_as_the_type_writes_it() -> None:
    # Each family of PLC writes its addresses its own way, so the part does not read them.
    assert Input("X1", address=" x1 ").address == "x1"
    assert Input("DI1", address="DI-0.1.1.1").address == "DI-0.1.1.1"
    assert Through("V1", "Y1", address="Y001").address == "Y001"
    assert Source("AO1", address="%QW64").address == "%QW64"
    assert Input("CH1+", "CH1-").address is None
    with pytest.raises(TypeError, match='address="X001"'):
        Input("X1", address=" ")
    with pytest.raises(TypeError, match="PLC address"):
        Through("V1", "Y1", address=1)  # ty: ignore[invalid-argument-type]


# ── Tumbler ───────────────────────────────────────────────────────────


def test_tumbler_names_every_wired_point_and_the_io_list_prints_the_names() -> None:
    built = build(NICKNAMES)
    assert named(built) == []
    # C1 and DS1 hold the program's own data. No channel states them, so they join nothing.
    assert built.nicknames["PLC1.x[1]"] == "DoorClosed"
    assert "AutoMode" not in built.nicknames.values()
    rows = {row[1]: row for row in io_list(built) if row[0] == "PLC1"}
    assert {part: row[2:4] for part, row in rows.items()} == {
        "x[1]": ("X001", "DoorClosed"),
        "x[2]": ("X002", "LintScreenIn"),
        "x[3]": ("X003", "AirflowProven"),
        "x[4]": ("X004", "RotateProx"),
        "x[5]": ("X005", "RotateFB"),
        "x[6]": ("X006", "BlowerFB"),
        "x[7]": ("X007", ""),
        "x[8]": ("X008", ""),
        "y[1]": ("Y001", "RotateRun"),
        "y[2]": ("Y002", "BlowerRun"),
        "y[3]": ("Y003", "CallForHeat"),
        "y[4]": ("Y004", "Horn"),
        "y[5]": ("Y005", ""),
        "y[6]": ("Y006", ""),
    }


def test_a_wired_point_with_no_nickname_is_a_warning_at_its_row(tmp_path: Path) -> None:
    built = build(changed(tmp_path, drop="X004"))
    [found] = [f for f in built.findings if f.code == "io-unnamed"]
    assert found.level == "warning"
    assert found.concise() == (
        "tumbler.py:176:51: warning[io-unnamed]: PLC1.x[4] is at X004, which has no nickname"
    )
    assert caret_text(found) == "PLC1.x[4]"
    assert found.hint == "name X004 in the PLC program, and export the nickname file again"
    assert not built.errors


def test_an_output_with_no_nickname_is_a_warning_at_the_row_that_starts_from_it(
    tmp_path: Path,
) -> None:
    built = build(changed(tmp_path, drop="Y002"))
    [found] = [f for f in built.findings if f.code == "io-unnamed"]
    assert found.where.line == 183
    assert caret_text(found) == 'PLC1.y[2]("10")'


def test_a_nickname_on_a_spare_channel_is_a_warning_in_the_nickname_file(tmp_path: Path) -> None:
    path = changed(tmp_path, add='X007,BIT,"SpareIn7",0,No,""\n')
    [found] = [f for f in build(path).findings if f.code == "nickname-unwired"]
    assert found.concise() == (
        "names.csv:14:1: warning[nickname-unwired]: SpareIn7 names X007, but no row wires "
        "PLC1.x[7], the channel there"
    )
    assert caret_text(found) == "X007"
    assert found.hint == "wire PLC1.x[7], or remove the nickname of X007"


def test_a_nickname_on_an_address_that_no_channel_states_is_not_checked(tmp_path: Path) -> None:
    # An expansion module states no address until the drawing states its slot, so its
    # wired points would warn with no way to fix them.
    path = changed(tmp_path, add='X101,BIT,"Slot1In1",0,No,""\nY009,BIT,"Out9",0,No,""\n')
    assert named(build(path)) == []


def test_a_row_with_a_blank_nickname_names_nothing(tmp_path: Path) -> None:
    path = changed(tmp_path, drop="X004", add='X004,BIT,"",0,No,"A comment only"\n')
    assert [f.code for f in build(path).findings if f.code in CODES] == ["io-unnamed"]


def test_the_findings_do_not_change_when_the_drawing_is_reordered(tmp_path: Path) -> None:
    path = changed(tmp_path, drop="X004", add='X007,BIT,"SpareIn7",0,No,""\n')
    first = build(path)
    again = ferrule.build(reverse(ferrule.record(TUMBLER)), lock=NO_LOCK, nicknames=path)
    assert [f.message for f in again.findings if f.code in CODES] == [
        f.message for f in first.findings if f.code in CODES
    ]
    assert io_list(again) == io_list(first)


# ── Addresses that more than one channel states ───────────────────────

TWO_CPUS = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
PE = Rail.earth("PE")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    PLC1 = (C0_10DD2E_D("PLC1")
            .pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
            .spare("X2", "X3", "X4", "X5", "X6", "X7", "X8", "Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))
    PLC2 = (C0_10DD2E_D("PLC2")
            .pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
            .spare("X2", "X3", "X4", "X5", "X6", "X7", "X8", "Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))
    LS1 = LimitSwitch("LS1", "Door one")
    LS5 = LimitSwitch("LS5", "Door two")
with Sheet("S"):
    with power(P):
        with wire(LS1.no): sense(PLC1.x[1])
        with wire(LS5.no): sense(PLC2.x[1])
"""


def test_two_cpus_that_state_one_address_join_neither_and_warn_once(tmp_path: Path) -> None:
    names = tmp_path / "names.csv"
    names.write_text(HEADER + 'X001,BIT,"DoorOne",0,No,""\n', encoding="utf-8")
    path = tmp_path / "cpus.py"
    path.write_text(TWO_CPUS, encoding="utf-8")
    built = ferrule.build(ferrule.record(path), lock=NO_LOCK, nicknames=names)
    [found] = [f for f in built.findings if f.code in CODES]
    assert found.code == "address-twice"
    assert found.level == "warning"
    assert found.problem.startswith("PLC1 and PLC2 state the same addresses: X001, X002, ")
    assert [(f.where.line, f.token) for f in found.frames] == [(9, '"PLC1"'), (12, '"PLC2"')]
    assert found.frames[0].label == "14 channels of PLC1"
    assert built.nicknames == {}
    assert {row[0]: row[3] for row in io_list(built) if row[1] == "x[1]"} == {
        "PLC1": "Door one",
        "PLC2": "Door two",
    }


SAME_SPELLING = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Input

class First(Device):
    ch = Input("X1", address="X001")

class Second(Device):
    ch = Input("X1", address="X002")

P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    a = First("IO-1")
    b = Second("IO_1")
with Sheet("S"):
    with power(P):
        sense(a.ch)
        comment("Second input")
        sense(b.ch)
"""


@pytest.mark.parametrize("both", [True, False])
def test_a_channel_keeps_its_nickname_when_tags_have_one_python_spelling(
    tmp_path: Path, both: bool
) -> None:
    path = build_text(tmp_path, SAME_SPELLING, "inputs.py")[0]
    names = NICKNAMES if both else changed(tmp_path, drop="X002")
    built = ferrule.build(ferrule.record(path), lock=NO_LOCK, nicknames=names)
    assert [f.code for f in built.findings] == ([] if both else ["io-unnamed"])
    assert {row[0]: row[3] for row in io_list(built)} == {
        "IO-1": "DoorClosed",
        "IO_1": "LintScreenIn" if both else "Second input",
    }
    # IO_1.ch could mean either channel, even if only one has a nickname.
    assert "IO_1.ch" not in built.nicknames
    data = json.loads(json.dumps(built.as_dict()))
    assert data["channel_names"]["IO-1"]["ch"] == "DoorClosed"
    assert data["channel_names"].get("IO_1", {}).get("ch") == ("LintScreenIn" if both else None)


CARD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input
class Card(Device):
    a = Input("A", address="X1")
    b = Input("B", address="x001")
    c = Input("C", address="DI-0.1.1.1")
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
PE = Rail.earth("PE")
with MAIN:
    LS1, LS2, LS3 = LimitSwitch("LS1", "One"), LimitSwitch("LS2", "Two"), LimitSwitch("LS3", "Three")
    IO1 = Card("IO1")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no): sense(IO1.a)
        with wire(LS2.no): sense(IO1.b)
        with wire(LS3.no): sense(IO1.c)
"""


def test_one_device_that_states_an_address_twice_joins_it_to_neither(tmp_path: Path) -> None:
    names = tmp_path / "names.csv"
    names.write_text(HEADER + 'X001,BIT,"First",0,No,""\n', encoding="utf-8")
    path = build_text(tmp_path, CARD, "card.py")[0]
    built = ferrule.build(ferrule.record(path), lock=NO_LOCK, nicknames=names)
    [found] = [f for f in built.findings if f.code in CODES]
    assert found.problem == "IO1 states X001 on more than one channel."
    assert found.frames[0].label == "a, b of IO1"
    assert found.hint == "state each address on one channel of IO1. The build names none of them"
    # An address that is not in CLICK's form prints as the type writes it, and joins nothing.
    assert [row[1:4] for row in io_list(built)] == [
        ("a", "X1", "One"),
        ("b", "x001", "Two"),
        ("c", "DI-0.1.1.1", "Three"),
    ]


# ── A file that does not read ─────────────────────────────────────────


def test_a_missing_file_is_a_warning_and_the_build_checks_nothing(tmp_path: Path) -> None:
    built = build(tmp_path / "none.csv")
    [found] = named(built)
    assert "warning[nickname-file]: can't read the nickname file" in found
    assert built.nicknames == {}


def test_a_file_without_the_needed_columns_is_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text("Addr,Name\nX001,DoorClosed\n")
    read = read_nicknames(path)
    assert read.rows is None
    assert [f.message for f in read.findings] == ["the header has no Address or Nickname column"]
    assert named(build(path)) == [
        "names.csv:1: warning[nickname-file]: the header has no Address or Nickname column"
    ]


def test_a_utf16_file_is_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_bytes(codecs.BOM_UTF16_LE + (HEADER + "X001,BIT,A,0,No,\n").encode("utf-16-le"))
    read = read_nicknames(path)
    assert read.rows is None
    assert [f.message for f in read.findings] == ["the nickname file is UTF-16 text"]


def test_a_bad_row_is_a_warning_and_the_reader_keeps_the_others(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text(
        HEADER
        + 'X001,BIT,"DoorClosed",0,No,""\n'
        + 'X1.5,BIT,"Half",0,No,""\n'
        + ",,,,,\n"
        + 'x1,BIT,"Again",0,No,""\n'
        + 'Y001,BIT,"RotateRun",0,No,""\n'
    )
    read = read_nicknames(path)
    assert read.names == {"X001": "DoorClosed", "Y001": "RotateRun"}
    assert [(f.code, f.where.line, f.message) for f in read.findings] == [
        ("nickname-file", 3, "'X1.5' is not an address"),
        ("nickname-file", 5, "X001 is named again here, after line 2"),
    ]


@pytest.mark.parametrize(
    ("row", "line"),
    [
        ('X002,BIT,"Lint"x,0,No,""\nY001,BIT,"RotateRun",0,No,""\n', 3),
        ('X002,BIT,"Lint,0,No,\nY001,BIT,"RotateRun",0,No,\n', 4),
    ],
)
def test_a_row_that_is_not_csv_ends_the_reading_with_a_warning(
    tmp_path: Path, row: str, line: int
) -> None:
    path = tmp_path / "names.csv"
    path.write_text(HEADER + 'X001,BIT,"DoorClosed",0,No,""\n' + row)
    read = read_nicknames(path)
    assert read.names == {"X001": "DoorClosed"}
    assert [(f.code, f.where.line) for f in read.findings] == [("nickname-file", line)]
    assert read.findings[0].message.startswith("not CSV: ")


def test_a_comment_over_several_lines_keeps_the_line_of_each_row(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text(HEADER + 'X001,BIT,"DoorClosed",0,No,"two\nlines"\nX1.5,BIT,"Half",0,No,""\n')
    read = read_nicknames(path)
    assert read.names == {"X001": "DoorClosed"}
    assert [f.where.line for f in read.findings] == [4]


def test_a_cp1252_file_reads_as_click_writes_it(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_bytes((HEADER + 'X001,BIT,"Café",0,No,"\x81"\n').encode("latin-1"))
    assert read_nicknames(path).names == {"X001": "Café"}


def test_a_utf8_file_with_a_byte_order_mark_reads(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_bytes(codecs.BOM_UTF8 + (HEADER + 'X001,BIT,"Café",0,No,""\n').encode())
    assert read_nicknames(path).names == {"X001": "Café"}


def test_a_file_with_a_utf8_mark_that_is_not_utf8_is_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_bytes(codecs.BOM_UTF8 + (HEADER + 'X001,BIT,"Café",0,No,""\n').encode("cp1252"))
    read = read_nicknames(path)
    assert read.names == {"X001": "Café"}
    assert [(f.where.line, f.message) for f in read.findings] == [
        (1, "the file starts with a UTF-8 mark, but is not UTF-8")
    ]


def test_an_unquoted_text_initial_value_does_not_shift_the_rows(tmp_path: Path) -> None:
    # CLICK writes a Text initial value of one character without quotes, even a double quote.
    path = tmp_path / "names.csv"
    path.write_text(
        HEADER
        + 'TXT1,TEXT,"Quote",",No,""\nTXT2,TEXT,"Comma",,,No,""\nX001,BIT,"DoorClosed",0,No,""\n'
    )
    read = read_nicknames(path)
    assert read.findings == []
    assert read.names == {"TXT1": "Quote", "TXT2": "Comma", "X001": "DoorClosed"}


def test_the_reader_puts_quotes_back_only_under_clicks_header(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text(
        "Address,Nickname,Data Type,Initial Value,Retentive,Address Comment\n"
        'TXT1,"Quote",TEXT,",No,""\n',
        encoding="utf-8",
    )
    read = read_nicknames(path)
    assert [f.message.startswith("not CSV: ") for f in read.findings] == [True]


# ── The command ───────────────────────────────────────────────────────


def test_the_command_reads_the_nickname_file_and_writes_the_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(TUMBLER.read_text(encoding="utf-8"), encoding="utf-8")
    nicknames = changed(tmp_path, drop="X004")
    assert main(["build", str(path), "--nicknames", str(nicknames), "--concise"]) == 0
    assert "warning[io-unnamed]: PLC1.x[4] is at X004" in capsys.readouterr().out
    text = (tmp_path / "tumbler.io.csv").read_text(encoding="utf-8")
    assert "PLC1,x[1],X001,DoorClosed,X1,1,LS1,Door\n" in text
    # With no nickname, the name is the description of the device that the channel reaches.
    assert "PLC1,x[4],X004,Rotate,X4,4,LS4,Rotate\n" in text
    assert main(["check", str(path), "--nicknames", str(nicknames), "--strict"]) == 1
