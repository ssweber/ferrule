"""With `wire_numbers = "line"`, a new wire number names the line where the pages first print it."""

from __future__ import annotations

import random
import re
import tomllib
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
import test_shapes as shapes
from crossed import HYPOTHESIS, Case, cross
from oracle import line_y
from page_drawings import motors

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.config import preset
from ferrule.grid.draw import draw
from ferrule.grid.page import package
from ferrule.numberforms import form_of
from ferrule.scene import Group, Item, Text
from ferrule.style import PRESETS, Border, Style
from ferrule.wirestarts import starts

PUMP = Path(__file__).resolve().parent.parent / "examples" / "pump" / "pump.py"
US = replace(PRESETS["us"], border="hundreds", wire_numbers="line")

BY_LINE = 'style = "us"\nborder = "hundreds"\nwire_numbers = "line"\n'
IN_SEQUENCE = 'style = "us"\nborder = "hundreds"\n'
NO_LINES = 'style = "us"\nborder = "zones"\nwire_numbers = "line"\n'
WITH_A_MISTAKE = 'style = "us"\nborder = "hundred"\nwire_numbers = "line"\n'

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""


def drawing(*rows: str, more: str = "") -> str:
    """Return a drawing with a row for each of *rows*, from its switches to a relay.

    "0 1" is the row through LS0 and LS1 to R0. "0=5" writes the number 5 at LS0. *more* has
    further declarations.
    """
    switches, body = "", ""
    for each in rows:
        parts = [part.partition("=") for part in each.split()]
        for n, _, _ in parts:
            switches += f'    LS{n} = LimitSwitch("LS{n}")\n'
        first = parts[0][0]
        switches += f'    R{first} = ControlRelay("R{first}").spare("contact")\n'
        named = ", ".join(f'LS{n}.no("{said}")' if said else f"LS{n}.no" for n, _, said in parts)
        body += f"        with wire({named}): load(R{first})\n"
    return f'{HEAD}{switches}{more}with Sheet("S", number=2):\n    with power(P, ret=N):\n{body}'


class Panel:
    """A drawing in a folder of its own, which the `ferrule` command builds."""

    def __init__(self, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.folder, self.capsys = folder, capsys
        self.lock = folder / "panel.ferrule.lock"
        self.settings(BY_LINE)

    def settings(self, text: str) -> None:
        (self.folder / "ferrule.toml").write_text(text, encoding="utf-8")

    def run(self, command: str, text: str | None = None, *args: str, errors: int | None = 0) -> str:
        """Save *text*, run *command* on it, and return what it printed.

        It fails when the command doesn't find as many *errors*. None allows any number.
        """
        path = self.folder / "panel.py"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        self.capsys.readouterr()
        main([command, str(path), *args])
        out = self.capsys.readouterr().out
        said = f"\n{errors} error"
        assert command in ("check", "unlock") or errors is None or said in f"\n{out}", out
        return out

    def numbers(self, command: str, text: str | None = None) -> dict[str, str]:
        """Run *command* on *text*, and return the number of each wire that starts at a switch."""
        self.run(command, text)
        lines = (self.folder / "panel.wires.csv").read_text("utf-8").splitlines()
        rows = [line.split(",") for line in lines if "DRAFT: " not in line]
        return {start: number for number, start, *_ in rows if start.startswith("LS")}

    def retired(self) -> list[str] | None:
        return tomllib.loads(self.lock.read_text("utf-8")).get("retired")


@pytest.fixture
def panel(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Panel:
    return Panel(tmp_path, capsys)


def numbered(path: Path, style: Style) -> tuple[BuiltProject, BuiltProject]:
    """Return the build of the drawing at *path* in sequence, and with numbers that name lines."""
    project = ferrule.record(path)
    built = ferrule.build(project)
    return built, ferrule.build(project, starts=starts(built, style))


def texts(items: tuple[Item, ...]) -> Iterator[Text]:
    for item in items:
        if isinstance(item, Group):
            yield from texts(item.items)
        elif isinstance(item, Text):
            yield item


def first_places(built: BuiltProject, style: Style) -> dict[str, tuple[str, float]]:
    """Return the page and the height of the first place where the rows print each number over a line."""
    found: dict[str, tuple[str, float]] = {}
    for page in package(built, style).pages:
        drawn = [t for t in texts(draw(page.placed, built).items) if t.role == "number"]
        for text in sorted(drawn, key=lambda text: text.y):
            found.setdefault(text.text, (page.label, text.y))
    return found


def test_the_pump_has_the_numbers_of_its_lines(panel: Panel) -> None:
    panel.run("build", PUMP.read_text("utf-8"))
    lines = (panel.folder / "panel.wires.csv").read_text("utf-8").splitlines()
    found = {line.split(",")[1]: line.split(",")[0] for line in lines if "," in line}
    assert (found["CB1:2"], found["OL1:2T1"], found["CB1:4"]) == ("2081", "2082", "2101")
    assert (found["LS1:14"], found["CR1:14"], found["OL1:96"]) == ("3101", "4171", "4172")
    assert found["L1"] == "L1"
    # The margin prints the line that the numbers start with.
    page = (panel.folder / "panel.page-2.svg").read_text("utf-8")
    assert ">208</text>" in page and ">2081</text>" in page


LONG = "A long description of the switch at the far end"
DOOR = "Infeed guard door"


def long_rows() -> str:
    """Return a sheet on one page with so many wires on a line that they have numbers like 4022-10."""
    said = dict.fromkeys((3, 5, 6, 28), DOOR) | dict.fromkeys((12, 17, 19), LONG)
    parts = "".join(
        f'    LS{n} = LimitSwitch("LS{n}"{f", {said[n]!r}" if n in said else ""})\n'
        for n in range(1, 30)
    )
    parts += "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in (15, 27, 30))

    def row(first: int, last: int) -> str:
        return ", ".join(f"LS{n}.no" for n in range(first, last + 1))

    return (
        f'{HEAD}{parts}with Sheet("S", number=40):\n    with power(P, ret=N):\n'
        f"        with wire({row(1, 3)}, Or(And(LS4.no, LS5.no), LS6.no), {row(7, 14)}): load(R15)\n"
        f"        with wire({row(16, 20)}, Or(LS21.no, LS22.no), {row(23, 26)}): load(R27)\n"
        f"        with wire({row(28, 29)}): load(R30)\n"
    )


# These sheets have extra pages. A number such as 2.3191 is wider than the stand-in of the first
# layout, and that moves a wire to another line. So they need the second layout.
MOVED = (
    "a wire that the build names at two places, seed 529",
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis",
)


def _drawings() -> list[Case]:
    """Return the drawings of `tests/test_shapes.py`. The usual run takes `MOVED` and generated ones."""
    rows = {name: shapes.drawing(text) for name, text in shapes.SHAPES.items()} | shapes.PINNED
    found: list[Case] = [
        pytest.param(text, id=name, marks=[] if name in MOVED else [HYPOTHESIS])
        for name, text in rows.items()
    ]
    for name, text in shapes.generated().items():
        marks = [] if shapes.usual(name) else [HYPOTHESIS]
        found.append(pytest.param(text, id=name, marks=marks))
    return found


BORDERS: dict[str, Border] = {"both": "both", "lines": "lines", "hundreds": "hundreds"}


@pytest.mark.parametrize(
    ("text", "border"),
    [*cross(_drawings(), BORDERS), pytest.param(long_rows(), "lines", id="long rows")],
)
def test_each_new_number_names_the_line_where_the_final_page_first_prints_it(
    tmp_path: Path, text: str, border: Border
) -> None:
    (tmp_path / "panel.py").write_text(text, encoding="utf-8")
    style = replace(US, border=border)
    _, built = numbered(tmp_path / "panel.py", style)
    new = [p.name for p in built.points if p.origin == "derived" and p.name is not None]
    assert len(set(new)) == len(new)
    places = first_places(built, style)
    for name in new:
        # The page can be an extra one of its sheet, such as 2.1 in the number 2.1091.
        named = re.fullmatch(r"(\d+(?:\.\d+)?)(\d\d)(?:\d|-\d\d+)", name)
        if named is None:
            assert name.isdecimal() and name not in places, name
            continue
        page, y = places[name]
        assert page == named[1], name
        # The number stands over its line, by less than the space between two lines.
        assert 0 < line_y(int(named[2]), style) - y < style.grid, name


def test_the_new_numbers_change_nothing_else_in_the_build() -> None:
    plain, built = numbered(PUMP, US)
    assert [w.id for w in built.wires] == [w.id for w in plain.wires]
    assert [(p.id, p.origin) for p in built.points] == [(p.id, p.origin) for p in plain.points]
    assert [f.message for f in built.findings] == [f.message for f in plain.findings]


def test_a_second_build_of_a_draft_gives_the_same_numbers(panel: Panel) -> None:
    text = drawing("0 1", "2")
    assert panel.numbers("build", text) == panel.numbers("build")


def test_the_numbers_follow_a_draft_and_stay_after_a_lock(panel: Panel) -> None:
    draft = panel.numbers("build", drawing("0 1"))
    moved = panel.numbers("build", drawing("2", "0 1"))
    assert draft["LS0:14"] != moved["LS0:14"]
    locked = panel.numbers("lock", drawing("0 1"))
    assert locked == draft
    after = panel.numbers("lock", drawing("2", "0 1"))
    assert {pin: after[pin] for pin in locked} == locked
    # The row above stands on the line that the first row had.
    assert after["LS2:14"] == locked["LS0:14"][:-1] + "3"
    assert panel.retired() == []


def test_a_written_number_stays_and_the_count_skips_it(panel: Panel) -> None:
    plain = panel.numbers("build", drawing("0 1 2"))
    line = plain["LS0:14"][:-1]
    assert list(plain.values()) == [f"{line}1", f"{line}2", f"{line}3"]
    found = panel.numbers("build", drawing(f"0 1 2={line}1"))
    assert list(found.values()) == [f"{line}2", f"{line}3", f"{line}1"]


def test_the_tenth_wire_on_a_line_has_a_dash(panel: Panel) -> None:
    found = panel.numbers("build", drawing(" ".join(map(str, range(12)))))
    line = found["LS0:14"][:-1]
    counts = [*map(str, range(1, 10)), "-10", "-11", "-12"]
    assert list(found.values()) == [f"{line}{each}" for each in counts]


def test_a_number_on_an_extra_page_starts_with_the_label_of_the_page(tmp_path: Path) -> None:
    (tmp_path / "panel.py").write_text(motors(20), encoding="utf-8")
    _, built = numbered(tmp_path / "panel.py", US)
    found = {page.label for page in package(built, US).pages}
    assert "2.1" in found
    assert any(re.fullmatch(r"2\.1\d\d\d", p.name or "") for p in built.points)


def test_a_wire_that_no_row_draws_gets_the_lowest_free_plain_number(tmp_path: Path) -> None:
    """The build has an error, because no row feeds the terminal. It numbers the wires all the same."""
    more = (
        '    TB = Strip("TB", T=Terminals(2, wires=2))\n'
        '    LSX = LimitSwitch("LSX").pin("13", P).pin("14", TB[1])\n'
        '    H1 = Horn("H1").pin(Return, N).pin("A1", TB[1])\n'
    )
    (tmp_path / "panel.py").write_text(drawing("0=1", more=more), encoding="utf-8")
    _, built = numbered(tmp_path / "panel.py", US)
    assert {w.number for w in built.wires if "LSX:14" in map(str, (w.start, w.end))} == {"2"}


@pytest.mark.parametrize("command", ["lock", "unlock"])
def test_a_number_that_leaves_the_lock_never_comes_back(panel: Panel, command: str) -> None:
    old = panel.numbers("lock", drawing("0", "1"))
    gone = old["LS0:14"]
    if command == "unlock":
        panel.run("unlock", None, gone)
    else:
        panel.run("lock", drawing("1"))
    assert panel.retired() == [gone]
    # Another switch stands on the line of the first row, and its wire is the first one there.
    found = panel.numbers("lock", drawing("2", "1"))
    assert found == {"LS2:14": f"{gone[:-1]}2", "LS1:14": old["LS1:14"]}
    assert panel.retired() == [gone]
    lock = panel.lock.read_text("utf-8")
    assert (
        f'highest_used = "{max(map(int, [*old.values(), *found.values()]))}"\nretired = ["{gone}"]\n'
        in lock
    )
    # A person can write the number in a row again.
    panel.run("lock", drawing(f"2={gone}", "1"))
    assert panel.retired() == [f"{gone[:-1]}2"]


def write_from_python(panel: Panel, text: str) -> bool:
    """Save *text*, and say whether `write_lock()` changed its lock."""
    path = panel.folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.write_lock(ferrule.build(ferrule.record(path)))


@pytest.mark.parametrize("settings", [IN_SEQUENCE, NO_LINES, WITH_A_MISTAKE, BY_LINE])
@pytest.mark.parametrize("way", ["lock", "unlock", "python"])
def test_a_number_never_comes_back_whatever_the_settings_are_when_it_leaves(
    panel: Panel, settings: str, way: str
) -> None:
    gone = panel.numbers("lock", drawing("0", "1"))["LS0:14"]
    assert panel.retired() == []
    panel.settings(settings)
    if way == "unlock":
        panel.run("unlock", None, gone)
    elif way == "python":
        assert write_from_python(panel, drawing("1"))
    elif settings == WITH_A_MISTAKE:
        # It can hide how to number the wires, so nothing leaves the lock.
        before = panel.lock.read_bytes()
        out = panel.run("lock", drawing("1"), errors=1)
        assert "Did not write" in out and "Fix the errors" in out
        assert panel.lock.read_bytes() == before
        return
    else:
        panel.run("lock", drawing("1"))
    assert panel.retired() == [gone]
    panel.settings(BY_LINE)
    assert panel.numbers("lock", drawing("2", "1"))["LS2:14"] == f"{gone[:-1]}2"


@pytest.mark.parametrize(
    "table", ['[removed]\n"{}" = ["LS7:14"]\n', '[numbers]\n"{}" = ["LS7:14", "R7:A1"]\n']
)
def test_the_numbers_of_a_lock_of_0_1_never_come_back(panel: Panel, table: str) -> None:
    gone = panel.numbers("build", drawing("2"))["LS2:14"]
    panel.lock.write_text(table.format(gone), "utf-8")
    assert panel.numbers("lock", drawing("2"))["LS2:14"] == f"{gone[:-1]}2"
    assert panel.retired() == [gone]


def test_a_number_that_left_the_lock_before_the_first_lock_by_line_can_come_back(
    panel: Panel,
) -> None:
    """A lock in sequence doesn't list such a number. `docs/getting-started/look.md` says so."""
    first = panel.numbers("build", drawing("2"))["LS2:14"]
    panel.settings(IN_SEQUENCE)
    panel.run("lock", drawing(f"0={first}"))
    panel.run("lock", drawing("1"))
    panel.settings(BY_LINE)
    assert panel.numbers("lock", drawing("2"))["LS2:14"] == first
    # From then on, the lock lists each number that leaves it. The count in sequence gave LS1 the
    # number after the first one.
    panel.run("lock", drawing("3"))
    assert panel.retired() == [str(int(first) + 1), first]


def test_the_first_lock_by_line_adds_the_list_to_a_lock_in_sequence(panel: Panel) -> None:
    panel.settings(IN_SEQUENCE)
    assert panel.numbers("lock", drawing("0", "1")) == {"LS0:14": "1", "LS1:14": "2"}
    before = panel.lock.read_text("utf-8")
    assert panel.retired() is None and "The next new number is above highest_used." in before
    panel.settings(BY_LINE)
    out = panel.run("build")
    assert "DRAFT: the lock has no list of retired numbers yet. Run" in out
    assert "DRAFT" not in panel.run("lock")
    after = before.replace(
        "The next new number is above highest_used.", "A number under retired is not used again."
    ).replace('highest_used = "2"\n', 'highest_used = "2"\nretired = []\n')
    assert panel.lock.read_text("utf-8") == after
    assert "already fits" in panel.run("lock")


def test_the_count_in_sequence_skips_a_retired_number(panel: Panel) -> None:
    gone = panel.numbers("lock", drawing("0"))["LS0:14"]
    panel.run("unlock", None, gone)
    # A person can lower highest_used after a mistake.
    lock = panel.lock.read_text("utf-8").replace(f'used = "{gone}"', f'used = "{int(gone) - 1}"')
    panel.lock.write_text(lock, "utf-8")
    panel.settings(IN_SEQUENCE)
    assert panel.numbers("lock", drawing("2")) == {"LS2:14": str(int(gone) + 1)}
    assert panel.retired() == [gone]


def test_a_rail_that_leaves_the_lock_is_no_retired_number(panel: Panel) -> None:
    panel.run("lock", drawing("0"))
    panel.run("unlock", None, "P")
    assert panel.retired() == []


def test_a_rail_with_the_name_of_a_number_does_not_free_the_number(panel: Panel) -> None:
    gone = panel.numbers("lock", drawing("0", "1"))["LS0:14"]
    named = drawing("0", "1").replace('"P"', f'"{gone}"')
    assert named != drawing("0", "1")
    assert panel.numbers("lock", named)["LS0:14"] != gone
    assert panel.retired() == [gone]
    panel.run("lock", drawing("0", "1"))
    assert gone not in panel.numbers("lock", drawing("3", "0", "1")).values()


@pytest.mark.parametrize(
    "settings", [WITH_A_MISTAKE, "wire_numbers = \n", 'wire_numbers = "lines"']
)
def test_a_mistake_in_the_settings_keeps_a_new_lock_from_being_written(
    panel: Panel, settings: str
) -> None:
    panel.settings(settings)
    out = panel.run("lock", drawing("0"), errors=1)
    assert "Did not write" in out and "Fix the errors" in out and "DRAFT: " not in out
    assert not panel.lock.exists()
    # The pages say that nothing is locked.
    assert "DRAFT" in (panel.folder / "panel.page-2.svg").read_text("utf-8")


@pytest.mark.parametrize(
    "seed", [*range(4), *(pytest.param(n, marks=HYPOTHESIS) for n in range(4, 40))]
)
def test_no_number_comes_back_in_random_edits(panel: Panel, seed: int) -> None:
    """Each edit changes the rows and the settings, and then locks, unlocks or writes from Python."""
    pick = random.Random(seed)
    gone: set[str] = set()
    had: dict[str, str] = {}
    for _ in range(9):
        panel.settings(pick.choice([BY_LINE, BY_LINE, IN_SEQUENCE, NO_LINES, WITH_A_MISTAKE]))
        switches = [str(n) for n in range(6) if pick.random() < 0.6] or ["0"]
        pick.shuffle(switches)
        cut = pick.randint(1, len(switches))
        rows = drawing(" ".join(switches[:cut]), *switches[cut:])
        way = pick.choice(["lock", "lock", "unlock", "python"])
        if way == "unlock" and had:
            panel.run("unlock", None, pick.choice([*had.values()]))
        elif way == "python":
            write_from_python(panel, rows)
        else:
            panel.run("lock", rows, errors=None)
        if not panel.lock.exists():
            continue
        wires = tomllib.loads(panel.lock.read_text("utf-8"))["wires"]
        now = {wire: number for wire, number in wires.items() if number not in ("P", "N")}
        assert not gone & {*now.values()}
        # A wire that stays in the lock keeps its number.
        assert {w: had[w] for w in had.keys() & now.keys()} == {
            w: now[w] for w in had.keys() & now.keys()
        }
        gone |= {*had.values()} - {*now.values()}
        had = now


def test_a_wrong_line_of_retired_numbers_is_an_error(panel: Panel) -> None:
    panel.run("lock", drawing("0"))
    text = panel.lock.read_text("utf-8")
    for value in ('"2091"', "[1.5]", '["2091", ""]'):
        panel.lock.write_text(text.replace("retired = []", f"retired = {value}"), "utf-8")
        out = panel.run("check")
        assert "error" in out and "not a list of wire numbers" in out
    panel.lock.write_text(text.replace("retired = []", "retired = [7]  # mine"), "utf-8")
    panel.run("lock")
    assert 'retired = ["7"]  # mine\n' in panel.lock.read_text("utf-8")


def test_a_lock_of_numbers_in_sequence_has_no_retired_numbers(panel: Panel) -> None:
    panel.settings('style = "us"\n')
    assert panel.numbers("lock", drawing("0", "1")) == {"LS0:14": "1", "LS1:14": "2"}
    assert panel.numbers("lock", drawing("2", "1")) == {"LS2:14": "3", "LS1:14": "2"}
    assert "retired" not in panel.lock.read_text("utf-8")


@pytest.mark.parametrize(
    "settings", ['style = "iec"\n', 'style = "us"\nborder = "zones"\n'], ids=["iec", "zones"]
)
def test_pages_without_line_numbers_count_up_and_an_info_says_so(
    panel: Panel, settings: str
) -> None:
    panel.settings(f'{settings}wire_numbers = "line"\n')
    assert panel.numbers("lock", drawing("0 1")) == {"LS0:14": "1", "LS1:14": "2"}
    assert "retired" not in panel.lock.read_text("utf-8")
    found = preset(panel.folder / "panel.py")
    assert form_of(found.style) is None
    (info,) = found.findings
    line = settings.count("\n") + 1
    assert (info.code, info.level, info.where.line) == ("wire-numbers-sequential", "info", line)
    assert info.message == ("the pages have no line numbers, so the wires are numbered in sequence")
    assert 'border = "hundreds"' in info.hint and 'circuits = "horizontal"' in info.hint
    # The hint works when it is typed in.
    name = settings.splitlines()[0]
    panel.settings(f'{name}\nborder = "hundreds"\ncircuits = "horizontal"\nwire_numbers = "line"\n')
    fixed = preset(panel.folder / "panel.py")
    assert fixed.findings == () and form_of(fixed.style) is not None


def test_a_build_from_python_counts_up(tmp_path: Path) -> None:
    (tmp_path / "ferrule.toml").write_text('style = "us"\nwire_numbers = "line"\n', "utf-8")
    (tmp_path / "panel.py").write_text(drawing("0 1"), encoding="utf-8")
    built = ferrule.build(ferrule.record(tmp_path / "panel.py"))
    assert [p.name for p in built.points if p.origin == "derived"] == ["1", "2"]
