"""The words of a test of a drawing: `ferrule.panel.Panel`."""

from __future__ import annotations

import functools
import importlib
import re
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from test_gen_devices import entries

from ferrule import Panel
from ferrule.cli import main
from ferrule.engine import mover_of
from ferrule.parts import Contact, Transform
from ferrule.parts import Load as LoadPart
from ferrule.record import record

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Input, Joins, Load, Pin, Source, Transform

X, N = Rail.supply("X", neutral="N", volts="120vac")
P, M = Rail.supply("P", "M", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
"""

LINE = """\
with Location("Panel"):
    breaker = Breaker("CB1", "Pump", poles=3)
    overload = Overload("OL1", "Pump")
    starter = Contactor("M1", "Pump", aux="NO").mount(overload)
    estop = EStop("ES1")
    mode = Selector("SS1", "Pump", positions="HAND OFF AUTO", contacts="HAND AUTO")
    start = Pushbutton("PB1", "Start", contacts="NO")
with Location("Field"):
    pump = Motor("MTR1", "Pump").pin(Earth, PE)
    tank_high = LimitSwitch("LS1", "Tank high")
with Sheet("Power"):
    with power(L1, L2, L3), wire(breaker, starter, overload): load(pump)
with Sheet("Control"):
    with power(X, ret=N):
        with wire(estop.nc, Or(And(mode.hand, Or(start, starter.aux)), And(mode.auto, tank_high.no)), overload.trip.nc):
            load(starter)
"""

Load = Callable[..., ModuleType]


@pytest.fixture
def drawing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Load]:
    """Return a function that writes a drawing and imports it, as a file of tests does.

    `drawing` is the name of its `Project(...)`. A drawing with none gets one at its end. A file
    that starts with no import starts with `HEAD`.
    """
    before = set(sys.modules)
    monkeypatch.syspath_prepend(tmp_path)

    def made(text: str, name: str = "line", **others: str) -> ModuleType:
        if not any("Project(" in x for x in (text, *others.values())):
            text += '\ndrawing = Project("Line")\n'
        text = re.sub(r"^Project\(", "drawing = Project(", text, flags=re.M)
        for file, each in {name: text, **others}.items():
            plain = "from ferrule" in each or each.startswith(("from ", "import "))
            text = each if plain else HEAD + each
            path = tmp_path / f"{file.replace('.', '/')}.py"
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(text, encoding="utf-8")
        importlib.invalidate_caches()
        return importlib.import_module(name.removesuffix(".__init__"))

    yield made
    spaces = {name: vars(sys.modules[name]) for name in set(sys.modules) - before}
    paths = {x: [y.get("__file__") or "", *(y.get("__path__") or ())] for x, y in spaces.items()}
    for name in paths:
        if any(str(tmp_path) in path for path in paths[name]):
            del sys.modules[name]


def rows(devices: str, *rows: str) -> str:
    """Return a drawing with *devices*, one on each line, and *rows* on one sheet."""
    devices = textwrap.indent(textwrap.dedent(devices).strip("\n"), "    ")
    return f'with Location("Panel"):\n{devices}\nwith Sheet("One"):\n' + "".join(
        f"    {row}\n" for row in rows
    )


def said(act: Callable[[], object], error: type[Exception] = ValueError) -> str:
    """Return the whole message of the error that *act* raises."""
    with pytest.raises(error) as found:
        act()
    return str(found.value)


# ── the three tests of the issue ────────────────────────────────────────


def test_the_estop_stops_the_pump(drawing: Load) -> None:
    line = drawing(LINE)
    with Panel(line.drawing) as panel:
        panel.set(line.mode.hand)
        panel.press(line.start)
        assert panel.on(line.pump)
        panel.flip(line.estop)
        assert not panel.on(line.pump)
        panel.flip(line.estop)
        assert not panel.on(line.pump)


def test_auto_follows_the_float(drawing: Load) -> None:
    line = drawing(LINE)
    with Panel(line.drawing) as panel:
        panel.set(line.mode.auto)
        assert not panel.on(line.pump)
        panel.flip(line.tank_high)
        assert panel.on(line.pump)
        # No contact closes only in OFF, and the knob can stand there all the same.
        panel.set(line.mode.off)
        assert not panel.on(line.pump)


def test_an_overload_trips_and_its_poles_stay_closed(drawing: Load) -> None:
    line = drawing(LINE)
    with Panel(line.drawing) as panel:
        panel.set(line.mode.auto)
        panel.flip(line.tank_high, line.overload)
        assert not panel.on(line.pump)
        panel.flip(line.overload)
        assert panel.on(line.pump)
        assert panel.on(line.starter)


STAR_DELTA = rows(
    """
    stop, start = Pushbutton("PB1", contacts="NC"), Pushbutton("PB2", contacts="NO")
    delay = TimerRelay("TR1", on_delay="5 s", timed="NO NC")
    main = Contactor("K1", aux="NO").spare("poles")
    star = Contactor("K2", aux="NC").spare("poles")
    delta = Contactor("K3", aux="NC").spare("poles")
    """,
    "with power(X, ret=N):",
    "    with wire(stop.nc, Or(start, main.aux)):",
    "        load(main)",
    "        load(delay)",
    "        with wire(delay.timed.nc, delta.aux.nc): load(star)",
    "        with wire(delay.timed, star.aux.nc): load(delta)",
)


def test_a_star_delta_starter_changes_over_when_the_test_waits(drawing: Load) -> None:
    line = drawing(STAR_DELTA)
    with Panel(line.drawing) as panel:
        panel.press(line.start)
        assert (panel.on(line.star), panel.on(line.delta)) == (True, False)
        panel.wait()
        assert (panel.on(line.star), panel.on(line.delta)) == (False, True)
        panel.press(line.stop)
        assert not panel.on(line.main)


# ── each panel stands alone ─────────────────────────────────────────────


def test_each_panel_starts_at_rest(drawing: Load) -> None:
    line = drawing(LINE)
    first = Panel(line.drawing)
    first.set(line.mode.hand)
    first.press(line.start)
    second = Panel(line.drawing)
    assert first.on(line.pump)
    assert not second.on(line.pump)


def test_two_drawings_in_one_run_share_nothing(drawing: Load) -> None:
    lamp = 'lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="{}")'
    row = "with power(X, ret=N), wire(button{}): load(lamp)"
    one = drawing(rows(lamp.format("NO"), row.format("")), "one")
    two = drawing(rows(lamp.format("NC"), row.format(".nc")), "two")
    assert (Panel(one.drawing).on(one.lamp), Panel(two.drawing).on(two.lamp)) == (False, True)
    assert re.fullmatch(
        r'PilotLight\("PL1"\) of .*two\.py is not in one\.py\. Import the device from one',
        said(lambda: Panel(one.drawing).on(two.lamp)),
    )


def test_a_drawing_with_its_sheets_in_other_files(drawing: Load) -> None:
    line = drawing(
        "from ferrule import *\nfrom devices import *\nfrom control import *\n",
        devices=rows('lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="NO")').split(
            "with Sheet"
        )[0],
        control="from ferrule import *\nfrom devices import *\n"
        'with Sheet("One"), power(X, ret=N), wire(button): load(lamp)\n',
    )
    loaded = {name: sys.modules[name] for name in ("line", "devices", "control")}
    for _ in range(2):
        with Panel(line.drawing) as panel:
            panel.flip(loaded["devices"].button)
            assert panel.on(line.lamp)
    # A later test imports the same modules, so its devices are the same objects.
    assert {name: sys.modules[name] for name in loaded} == loaded


def test_devices_in_a_file_outside_the_folder_of_the_drawing(drawing: Load) -> None:
    line = drawing(
        "from ferrule import *\nfrom shared import *\n"
        'with Sheet("One"), power(X, ret=N), wire(button): load(lamp)\n',
        "panels.line",
        shared='with Location("Panel"):\n    lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="NO")\n',
    )
    with Panel(line.drawing) as panel:
        panel.flip(line.button)
        assert panel.on(line.lamp)


LAMP = """\
with Location("Panel"):
    lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="NO")
"""
ROW = 'with Sheet("One"), power({0}X, ret={0}N), wire({1}button): load({1}lamp)\n'
STAR = "from ferrule import *\n"
PLAIN = STAR + "from ferrule.hardware.generic import *\n"
IN_A_CLASS = (
    PLAIN
    + """\
with Location("Panel"):
    class tank:
        lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="NO")
"""
)
IN_A_DICT = (
    PLAIN
    + """\
def made():
    with Location("Panel"):
        return {"lamp": PilotLight("PL1"), "button": Pushbutton("PB1", contacts="NO")}
found = made()
"""
)
# Each drawing has the files of one entry. The first is the one that `ferrule check` takes. The
# last word says where the test finds the lamp and the button.
IN_FILES: dict[str, tuple[dict[str, str], Callable[[Any], Any]]] = {
    "the rows import the devices as a module": (
        {
            "line": STAR + "import devices\nimport control\n",
            "devices": LAMP,
            "control": STAR + "import devices as d\n" + ROW.format("d.", "d."),
        },
        lambda line: line.devices,
    ),
    "the devices are in a class": (
        {
            "line": HEAD + "from devices import tank\n" + ROW.format("", "tank."),
            "devices": IN_A_CLASS,
        },
        lambda line: line.tank,
    ),
    "the devices are in a dict": (
        {
            "line": HEAD
            + "from devices import found\nlamp, button = found.values()\n"
            + ROW.format("", ""),
            "devices": IN_A_DICT,
        },
        lambda line: line,
    ),
    "the drawing is in a package": (
        {
            "pkg.line": STAR + "from pkg import devices as d\nX = d.X\n" + ROW.format("d.", "d."),
            "pkg.__init__": STAR,
            "pkg.devices": LAMP,
        },
        lambda line: line.d,
    ),
    "the sheets are in a package": (
        {
            "line": STAR + "from pkg import devices\nfrom pkg import control\n",
            "pkg.__init__": STAR,
            "pkg.devices": LAMP,
            "pkg.control": STAR + "from pkg import devices as d\n" + ROW.format("d.", "d."),
        },
        lambda line: line.devices,
    ),
    "the sheets of a package import with a star": (
        {
            "line": STAR + "from pkg.devices import *\nfrom pkg import control\n",
            "pkg.__init__": STAR,
            "pkg.devices": LAMP,
            "pkg.control": STAR + "from pkg.devices import *\n" + ROW.format("", ""),
        },
        lambda line: line,
    ),
    "the package has no __init__.py": (
        {
            "line": STAR + "from pkg import devices\nfrom pkg import control\n",
            "pkg.devices": LAMP,
            "pkg.control": STAR + "from pkg import devices as d\n" + ROW.format("d.", "d."),
        },
        lambda line: line.devices,
    ),
    "a package in a package has no __init__.py": (
        {
            "line": STAR + "from all.pkg import devices\nfrom all.pkg import control\n",
            "all.pkg.devices": LAMP,
            "all.pkg.control": STAR + "from all.pkg import devices as d\n" + ROW.format("d.", "d."),
        },
        lambda line: line.devices,
    ),
}


@pytest.mark.parametrize("name", IN_FILES)
def test_a_panel_reads_each_file_of_the_drawing(drawing: Load, name: str) -> None:
    files, where = IN_FILES[name]
    first, *others = files
    line = drawing(files[first], first, **{x: files[x] for x in others})
    loaded, inside = (
        dict(sys.modules),
        {x: {**vars(sys.modules[x])} for x in ("pkg",) if x in files},
    )
    for _ in range(2):
        with Panel(line.drawing) as panel:
            assert not panel.on(where(line).lamp)
            panel.flip(where(line).button)
            assert panel.on(where(line).lamp)
        assert {x: sys.modules.get(x) for x in loaded} == loaded
        assert [vars(sys.modules[x]) for x in inside] == [*inside.values()]


def test_a_file_that_only_pins_is_not_left_out(drawing: Load) -> None:
    """No finding would say that its wires are missing."""
    line: Any = drawing(
        STAR + "import control\nimport bypass\nimport devices\n",
        devices='with Location("Panel"):\n    high, lamp = LimitSwitch("LS1"), PilotLight("PL1")\n',
        control=STAR + "from devices import *\n"
        'with Sheet("One"), power(X, ret=N), wire(high.no): load(lamp)\n',
        bypass=STAR + 'import devices as d\nd.high.pin("21", d.X).pin("22", d.high["14"])\n',
    )
    assert Panel(line.drawing).on(line.devices.lamp)


def test_the_devices_of_an_installed_package_run_again(
    tmp_path: Path, drawing: Load, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shop can install the devices that all its panels have."""
    installed = tmp_path / "site-packages"
    (installed / "shop").mkdir(parents=True)
    (installed / "shop/__init__.py").write_text("", encoding="utf-8")
    (installed / "shop/devices.py").write_text(HEAD + LAMP, encoding="utf-8")
    monkeypatch.syspath_prepend(installed)
    line = drawing(STAR + "from shop import devices as d\n" + ROW.format("d.", "d."))
    with Panel(line.drawing) as panel:
        panel.flip(line.d.button)
        assert panel.on(line.d.lamp)


@pytest.mark.parametrize(
    "text",
    [
        'W1 = Cable("W1", cores=["BN", "BU"], ends=(Location("Panel"), Location("Field")))\n',
        "import devices as d\nd.extra.spare()\n",
        'TB1 = Strip("TB1", terminals=4)\n',
    ],
    ids=["a cable", "only spares", "a mistake"],
)
def test_an_installed_file_is_not_left_out(
    tmp_path: Path, drawing: Load, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    installed = tmp_path / "site-packages"
    installed.mkdir()
    (installed / "shop.py").write_text(PLAIN + text, encoding="utf-8")
    monkeypatch.syspath_prepend(installed)
    line = drawing(
        STAR + "from devices import *\nimport shop\n" + ROW.format("", ""),
        devices=LAMP + '    extra = ControlRelay("K9")\n' * ("extra" in text),
    )
    ran = record(str(line.__file__))
    assert ran.cables or ran.spare_decls or ran.findings


def test_a_debugger_stays_loaded(
    tmp_path: Path, drawing: Load, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It imports more of itself when it stops at a line of the drawing."""
    debugger = ModuleType("_pydevd_bundle")
    debugger.__file__ = str(tmp_path / "extensions/_pydevd_bundle/__init__.py")
    monkeypatch.setitem(sys.modules, "_pydevd_bundle", debugger)
    line = drawing(
        HEAD + 'import sys\nassert "_pydevd_bundle" in sys.modules\n' + LAMP + ROW.format("", "")
    )
    assert not Panel(line.drawing).on(line.lamp)


def test_only_the_files_of_the_drawing_run_again(drawing: Load) -> None:
    line: Any = drawing(
        LINE,
        helper=STAR + "import line\nruns = []\n",
    )
    helper = importlib.import_module("helper")
    helper.runs.append(1)
    with Panel(line.drawing) as panel:
        panel.flip(line.breaker)
    assert sys.modules["helper"] is helper
    assert helper.runs == [1]


def test_the_files_beside_the_drawing_come_before_those_of_another_one(
    tmp_path: Path, drawing: Load, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = drawing(STAR + "from devices import *\n" + ROW.format("", ""), devices=LAMP)
    other = tmp_path / "other"
    other.mkdir()
    (other / "devices.py").write_text("raise SystemExit\n", encoding="utf-8")
    monkeypatch.syspath_prepend(other)
    with Panel(line.drawing) as panel:
        panel.flip(line.button)
        assert panel.on(line.lamp)
    assert sys.path[0] == str(other)


def test_a_block_and_its_contactor_have_one_tag(drawing: Load) -> None:
    line = drawing(
        rows(
            """
            block = TimerBlock(on_delay="5 s")
            relay = Contactor("K1", aux="NO").mount(block).spare("poles")
            lamp, late = PilotLight("PL1"), PilotLight("PL2")
            button = Pushbutton("PB1").mount([ECX1040(), ECX1030()])
            second = PilotLight("PL3")
            """,
            "with power(X, ret=N):",
            "    with wire(button): load(relay)",
            "    with wire(button.nc): load(second)",
            "    with wire(relay.aux): load(lamp)",
            "    with wire(relay.timed): load(late)",
        )
    )
    with Panel(line.drawing) as panel:
        assert panel.on(line.second)
        panel.flip(line.button)
        assert [panel.on(x) for x in (line.relay, line.block, line.lamp, line.late)] == [
            *(True, True, True),
            False,
        ]
        assert not panel.on(line.second)
        panel.wait()
        assert panel.on(line.late)


def test_two_equal_blocks_on_one_line_are_told_apart_or_refused(drawing: Load) -> None:
    line = drawing(
        rows(
            """
            a, b, c, d = [ECX1040() for _ in range(4)]
            one, two = Pushbutton("PB1").mount(a), Pushbutton("PB2").mount([b])
            both = Pushbutton("PB3").mount([c, d])
            first, second = PilotLight("PL1"), PilotLight("PL2")
            third, fourth = PilotLight("PL3"), PilotLight("PL4")
            """,
            "with power(X, ret=N):",
            "    with wire(one): load(first)",
            "    with wire(two): load(second)",
            "    with wire(both.contact[1]): load(third)",
            "    with wire(both.contact[2]): load(fourth)",
        )
    )
    lamps = (line.first, line.second, line.third, line.fourth)
    with Panel(line.drawing) as panel:
        panel.flip(line.b)
        assert [panel.on(x) for x in lamps] == [False, True, False, False]
        # One button moves both of its blocks.
        panel.flip(line.both.contact[2])
        assert [panel.on(x) for x in lamps] == [False, True, True, True]
        message = "2 blocks are ECX1040(). Name the device that holds it"
        assert said(lambda: panel.flip(line.d)) == message


def test_a_drawing_with_an_error_prints_it(
    drawing: Load,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    line = drawing(LINE.replace(".pin(Earth, PE)", ""))
    monkeypatch.chdir(tmp_path)
    head, finding = said(lambda: Panel(line.drawing)).split("\n\n")
    assert head == "line.py has 1 error:"
    assert "[unconnected-pin] error" in finding
    assert "= hint: connect it with pump.pin(Earth, PE)" in finding
    assert main(["check", "line.py"]) == 1
    assert finding in capsys.readouterr().out


# ── what moves together ─────────────────────────────────────────────────


def test_both_outputs_of_an_antivalent_sensor_move(drawing: Load) -> None:
    line = drawing(
        rows(
            """
            sensor = Sensor("PX1", contacts="NO NC")
            seen, clear = PilotLight("PL1"), PilotLight("PL2")
            """,
            "with power(P, ret=M):",
            "    with wire(sensor.contact[1]): load(seen)",
            "    with wire(sensor.contact[2].nc): load(clear)",
        )
    )
    for named in (line.sensor, line.sensor.contact[1], line.sensor.contact[2].nc):
        panel = Panel(line.drawing)
        assert (panel.on(line.seen), panel.on(line.clear)) == (False, True)
        panel.flip(named)
        assert (panel.on(line.seen), panel.on(line.clear)) == (True, False)


def test_a_part_moves_alone_when_nothing_joins_it_to_the_others(drawing: Load) -> None:
    line = drawing(
        "class TwoLevels(Device):\n"
        '    high, low = Contact(no=("1", "2")), Contact(no=("3", "4"))\n'
        + rows(
            """
            level = TwoLevels("LS1")
            full, some = PilotLight("PL1"), PilotLight("PL2")
            """,
            "with power(P, ret=M):",
            "    with wire(level.high): load(full)",
            "    with wire(level.low): load(some)",
        )
    )
    with Panel(line.drawing) as panel:
        panel.flip(line.level.low)
        assert (panel.on(line.full), panel.on(line.some)) == (False, True)
        panel.flip(line.level.high)
        assert (panel.on(line.full), panel.on(line.some)) == (True, True)
        panel.flip(line.level)
        assert (panel.on(line.full), panel.on(line.some)) == (False, False)


@pytest.mark.parametrize("moves", ["", '    moves = {"poles": ("aux",)}\n'])
@pytest.mark.parametrize("base", ["Breaker", "Disconnect"])
def test_the_aux_contact_of_a_breaker_moves_with_its_handle(
    drawing: Load, base: str, moves: str
) -> None:
    poles = ", poles=3" if base == "Breaker" else ""
    line = drawing(
        f"class Switch({base}):\n{moves}"
        '    aux = Contact(no=("11", "14"), nc=("11", "12"))\n'
        + rows(
            f"""
            switch = Switch("CB1"{poles})
            motor = Motor("MTR1").pin(Earth, PE)
            closed, opened = PilotLight("PL1"), PilotLight("PL2")
            """,
            "with power(L1, L2, L3), wire(switch.poles): load(motor)",
            "with power(X, ret=N):",
            "    with wire(switch.aux.no): load(closed)",
            "    with wire(switch.aux.nc): load(opened)",
        )
    )
    loads = (line.motor, line.closed, line.opened)
    for named in (line.switch, line.switch.aux, line.switch.poles):
        panel = Panel(line.drawing)
        assert [panel.on(x) for x in loads] == [True, True, False]
        panel.flip(named)
        assert [panel.on(x) for x in loads] == [False, False, True]


CONTROLLER = rows(
    """
    supply_fuse = Fuse("FU1")
    plc = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): M, ("V1", "V2"): P, Earth: PE})
    plc.spare("X2..X8", "Y3..Y6", "ETH")
    switch = LimitSwitch("LS1")
    one, two = PilotLight("PL1"), PilotLight("PL2")
    """,
    "with power(P), wire(supply_fuse): load(plc.logic)",
    "with power(P), wire(switch.no): sense(plc.x[1])",
    "with power(P, ret=M):",
    "    with wire(plc.y[1]): load(one)",
    "    with wire(plc.y[2]): load(two)",
)


def test_each_output_of_a_plc_moves_by_itself(drawing: Load) -> None:
    line = drawing(CONTROLLER)
    with Panel(line.drawing) as panel:
        panel.flip(line.switch)
        assert panel.on(line.plc.x[1])
        panel.flip(line.plc.y[1])
        assert (panel.on(line.one), panel.on(line.two)) == (True, False)
        panel.flip(line.plc.y[1], line.plc.y[2])
        assert (panel.on(line.one), panel.on(line.two)) == (False, True)
        panel.flip(line.supply_fuse)
        assert not panel.on(line.plc)
        assert not panel.on(line.two)
        for whole in (line.plc, line.plc.y):
            code = "plc" if whole is line.plc else "plc.y"
            assert said(lambda named=whole: panel.flip(named)) == (
                f"{code} has several outputs, and each one moves by itself. "
                "Name one, such as panel.flip(plc.y[1])"
            )
        assert said(lambda: panel.on(line.plc.x)) == (
            "plc.x has several loads or inputs. Name one, such as plc.x[1]"
        )
        assert said(lambda: panel.flip(line.plc.x[1])) == (
            "plc.x[1] is no contact and no output, so it can't move. Move what feeds it"
        )


def test_a_drive_runs_only_when_the_test_flips_its_output(drawing: Load) -> None:
    line = drawing(
        "class Vfd(Drive):\n"
        '    west, east = "R/L1 S/L2 T/L3 PE", "U/T1 V/T2 W/T3 RUN R1A R1C"\n'
        '    run, running = Input("RUN"), Contact(no=("R1A", "R1C"))\n'
        + rows(
            """
            drive, plain = Vfd("VFD1").pin(Earth, PE), Drive("VFD2").pin(Earth, PE)
            motor, other = Motor("MTR1").pin(Earth, PE), Motor("MTR2").pin(Earth, PE)
            start, lamp = Pushbutton("PB1", contacts="NO"), PilotLight("PL1")
            """,
            "with power(L1, L2, L3):",
            "    load(drive)",
            "    load(plain)",
            "with power(drive.output): load(motor)",
            "with power(plain.output): load(other)",
            "with power(P), wire(start): sense(drive.run)",
            "with power(P, ret=M), wire(drive.running): load(lamp)",
        )
    )
    with Panel(line.drawing) as panel:
        panel.flip(line.start)
        assert panel.on(line.drive.run)
        assert not panel.on(line.motor)
        panel.flip(line.drive.output)
        assert (panel.on(line.motor), panel.on(line.lamp)) == (True, False)
        panel.flip(line.drive.running, line.plain)
        assert (panel.on(line.other), panel.on(line.lamp)) == (True, True)
        assert said(lambda: panel.flip(line.drive)) == (
            "drive has several outputs, and each one moves by itself. "
            "Name one, such as panel.flip(drive.output)"
        )


THREE_LINES = (
    "class Box(Device):\n"
    '    drawn_as = "block"\n'
    '    west, east = "H1 H2 H3", "X1 X2 X3"\n'
    '    input = Transform("H1", "H2", "H3", default=True)\n'
    '    output = Source("X1", "X2", "X3")\n'
    + rows(
        """
        breaker = Breaker("CB1", poles=3)
        box, motor = Box("T1"), Motor("MTR1").pin(Earth, PE)
        """,
        "with power(L1, L2, L3), wire(breaker): load(box)",
        "with power(box.output): load(motor)",
    )
)


def test_a_transformer_with_three_phases_gives_power_at_rest(drawing: Load) -> None:
    line = drawing(THREE_LINES)
    with Panel(line.drawing) as panel:
        assert panel.on(line.motor)
        assert said(lambda: panel.flip(line.box.output)) == (
            "box.output is on while box has power, so it can't move. "
            "If box is a drive, write `drive = True` in the class Box"
        )
        panel.flip(line.breaker)
        assert not panel.on(line.motor)


def test_a_class_says_that_it_is_a_drive(drawing: Load) -> None:
    line = drawing(THREE_LINES.replace("(Device):\n", "(Device):\n    drive = True\n"))
    with Panel(line.drawing) as panel:
        assert not panel.on(line.motor)
        panel.flip(line.box.output)
        assert panel.on(line.motor)


def test_a_relay_of_a_module_has_its_own_name(drawing: Load) -> None:
    line = drawing(
        rows(
            """
            module = RS4N_DE("R5-8", relays="R5..R8")
            module.spare("coil[2..4]", "ch[2..4]")
            r5, r6, r7, r8 = module.relays
            button, lamp = Pushbutton("PB1", contacts="NO"), PilotLight("PL1")
            """,
            "with power(P, ret=M):",
            "    with wire(button): load(r5)",
            "    with wire(r5): load(lamp)",
        )
    )
    with Panel(line.drawing) as panel:
        panel.flip(line.button)
        assert panel.on(line.r5)
        assert panel.on(line.lamp)
        # Nothing feeds the coil of R6, so its contact stands where the test puts it.
        panel.flip(line.r6)
        assert said(lambda: panel.flip(line.r5)) == (
            "power moves r5, because the drawing feeds it. "
            "Move what feeds it, such as panel.flip(button)"
        )


def test_what_stays_where_a_person_puts_it_can_not_be_pressed(drawing: Load) -> None:
    line = drawing(
        "class Palm(MaintainedPushbutton):\n    pass\n"
        + rows(
            """
            estop, run = EStop("ES1"), MaintainedPushbutton("PB1", contacts="NO")
            stacked, palm = MaintainedPushbutton("PB2").mount(ECX1040()), Palm("PB3", contacts="NO")
            breaker, fuse, overload = Breaker("CB1", poles=1), Fuse("FU1"), Overload("OL1").spare("2T1", "4T2", "6T3")
            starter = Contactor("M1").mount(overload).spare("1L1", "3L2", "5L3")
            knob = Selector("SS1", positions="OFF ON", contacts="ON")
            jog = Selector("SS2", positions="OFF JOG", contacts="JOG", spring="JOG")
            relay, motion = Contactor("K1", aux="NO").spare("poles"), PilotLight("PL2")
            """,
            "with power(X, ret=N):",
            "    with wire(estop.nc, breaker, fuse, overload.trip.nc, run, stacked, palm, knob.on): load(motion)",
            "    with wire(Or(jog.jog, relay.aux)): load(relay)",
            "    load(starter)",
        )
    )
    stays = "stays where you put it, so press() can't let it go"
    with Panel(line.drawing) as panel:
        for name in ("estop", "run", "stacked", "palm", "breaker", "fuse", "overload"):
            message = f"{name} {stays}. Write panel.flip({name})"
            assert said(functools.partial(panel.press, getattr(line, name))) == message
        assert said(lambda: panel.press(line.starter)).startswith("power moves starter")
        assert said(lambda: panel.press(line.knob)) == (
            f"knob {stays}. Write panel.set(knob.off) or panel.set(knob.on)"
        )
        # The lever springs back from JOG, and the relay holds.
        panel.press(line.jog)
        assert panel.on(line.relay)


# ── a wrong use says what to write ──────────────────────────────────────

FEEDS = "Ask for a load or an input that it feeds"
KNOBS = "Write panel.set(mode.hand), panel.set(mode.off) or panel.set(mode.auto)"
WRONG: list[tuple[Callable[[Panel, Any], object], str]] = [
    (
        lambda panel, line: panel.flip(line.mode),
        f"mode has 3 positions, and flip() needs two. {KNOBS}",
    ),
    (
        lambda panel, line: panel.press(line.mode.hand),
        f"mode has 3 positions, and press() needs two. {KNOBS}",
    ),
    (
        lambda panel, line: panel.set(line.tank_high),
        "tank_high is no selector switch, so it has no position to set. "
        "Write panel.flip(tank_high)",
    ),
    (
        lambda panel, line: panel.set(line.pump),
        "pump is no selector switch, so it has no position to set",
    ),
    (
        lambda panel, line: panel.set(line.mode.off_auto),
        "mode.off_auto names 2 positions. Write panel.set(mode.off) or panel.set(mode.auto)",
    ),
    (lambda panel, line: panel.set(line.mode), f"mode names no position. {KNOBS}"),
    (lambda panel, line: panel.set(line.mode.left), f"mode.left names no position. {KNOBS}"),
    (
        lambda panel, line: panel.flip(line.starter),
        "power moves starter, because the drawing feeds it. Move what feeds it",
    ),
    (
        lambda panel, line: panel.press(line.starter.aux),
        "power moves starter.aux, because the drawing feeds it. Move what feeds it",
    ),
    (
        lambda panel, line: panel.flip(line.pump),
        "pump is no contact and no output, so it can't move. Move what feeds it",
    ),
    (
        lambda panel, line: panel.flip(line.overload.poles),
        "overload.poles is no contact and no output, so it can't move. Write panel.flip(overload)",
    ),
    (
        lambda panel, line: panel.on(line.mode.hand),
        "mode.hand is no load and no input, so on() can't say whether it has power. " + FEEDS,
    ),
    (
        lambda panel, line: panel.on(line.breaker),
        "breaker is no load and no input, so on() can't say whether it has power. " + FEEDS,
    ),
    (
        lambda panel, line: panel.on(line.starter.coyl),
        "Contactor has no part 'coyl' (hint: use one of its parts: coil, poles, aux)",
    ),
]


@pytest.mark.parametrize("n", range(len(WRONG)))
def test_a_wrong_use_says_what_to_write(drawing: Load, n: int) -> None:
    line = drawing(LINE)
    act, message = WRONG[n]
    assert said(lambda: act(Panel(line.drawing), line)) == message


@pytest.mark.parametrize(
    ("named", "text"),
    [
        (lambda line: "start", "'start'"),
        (lambda line: line.X, "<Rail 'X'>"),
        (lambda line: line.starter["A1"], '<M1["A1"]>'),
        (lambda line: None, "None"),
    ],
)
def test_what_is_no_device_is_an_error(
    drawing: Load, named: Callable[[Any], Any], text: str
) -> None:
    line = drawing(LINE)
    assert said(lambda: Panel(line.drawing).flip(named(line)), TypeError) == (
        f"{text} is no device and no part of one. Write what a row of line.py names, without quotes"
    )


def test_a_panel_takes_the_project_of_the_drawing(drawing: Load) -> None:
    line: Any = drawing(LINE)
    takes = "Panel() takes the Project of a drawing, and not "
    assert said(lambda: Panel(line), TypeError) == (
        f"{takes}the module line. Write `from line import drawing`, and then Panel(drawing)"
    )
    assert said(lambda: Panel(line.pump), TypeError) == (
        f'{takes}Motor("MTR1"). In the drawing, write `drawing = Project(...)`. In the test, '
        "import `drawing` from it, and then write Panel(drawing)"
    )
    named: Any = drawing(HEAD + 'pump = Project("Pump")\n', "plant.pump")
    assert said(lambda: Panel(named), TypeError) == (
        f"{takes}the module plant.pump. Write `from plant.pump import pump`, and then Panel(pump)"
    )
    bare: Any = drawing(HEAD + 'print(Project("Pump"))\n', "plant.bare")
    assert said(lambda: Panel(bare), TypeError) == (
        f"{takes}the module plant.bare. In bare.py, write `drawing = Project(...)`. In the test, "
        "import `drawing` from plant.bare, and then write Panel(drawing)"
    )
    assert said(lambda: Panel(sys), TypeError).startswith(  # ty: ignore[invalid-argument-type]
        f"{takes}the module sys. In sys, write `drawing = Project(...)`. "
    )
    exec('from ferrule import Project\ndrawing = Project("Pump")', space := dict[str, Any]())
    assert said(lambda: Panel(space["drawing"])) == (
        "Panel() needs a drawing in a file, and Project('Pump') is in <string>"
    )


TITLE = 'from ferrule import Project\ndrawing = Project("Line 4")\n'
MADE = "from ferrule import Project\ndef made(name):\n    return Project(name)\n"
MORE = "from devices import *\n" + ROW.format("", "")
TWO = LAMP + '    late, stop = PilotLight("PL2"), Pushbutton("PB2", contacts="NC")\n'
CONTROL = (
    STAR + 'from devices import *\nwith Sheet("Two"), power(X, ret=N), wire(stop.nc): load(late)\n'
)
LATE = 'with Location("Door"):\n    late = PilotLight("PL3").pin({"X1": X, "X2": N})\n'
BOTH = {"devices": TWO, "power": TITLE + STAR + MORE, "control": CONTROL}
OWN = {
    "devices": "",
    "power": TITLE + HEAD + LAMP + ROW.format("", ""),
    "control": HEAD.replace('"X"', '"Y"').replace('"N"', '"M"').replace('"P", "M"', '"Q", "R"')
    + 'with Location("Door"):\n    late = PilotLight("PL2")\nwith Sheet("Two"), power(X, ret=N): load(late)\n',
}
# The files of a drawing with its `Project(...)` in the wrong file, how a test gets the object, and
# what the error says. `line` is the file that `ferrule build` takes.
ELSEWHERE: dict[str, tuple[dict[str, str], str, str]] = {
    "a title block": (
        {"line": HEAD + "from title import drawing\n" + LINE, "title": TITLE},
        "from line import drawing",
        "title.py, but line.py imports title.py, and the drawing goes on in line.py",
    ),
    "a title block, and the sheets are functions": (
        {
            "line": "from title import drawing\nfrom sheets import sheet\nsheet()\n",
            "title": TITLE,
            "devices": LAMP,
            "sheets": STAR + "from devices import *\ndef sheet():\n    " + ROW.format("", ""),
        },
        "from line import drawing",
        "title.py, but line.py imports title.py, and the drawing goes on in devices.py",
    ),
    "a function": (
        {"line": HEAD + 'from title import made\ndrawing = made("Line 4")\n' + LINE, "title": MADE},
        "from line import drawing",
        "title.py, but line.py imports title.py, and the drawing goes on in line.py",
    ),
    "a function beside a sheet": (
        {
            "line": STAR + 'from power import *\ndrawing = made("Line 4")\n',
            "devices": LAMP,
            "power": MADE + STAR + MORE,
        },
        "from line import drawing",
        "power.py, and power.py alone doesn't make it",
    ),
    "a function beside a drawing": (
        {
            "line": STAR + 'from power import *\ndrawing = made("Line 4")\n',
            "devices": LAMP,
            "power": MADE + 'demo = made("Demo")\n' + STAR + MORE,
        },
        "from line import drawing",
        "power.py, and power.py alone doesn't make it",
    ),
    "one of the sheets, by a star": (
        {"line": "from power import *\nfrom control import *\n", **BOTH},
        "from line import drawing",
        "power.py, but line.py imports power.py, and the drawing goes on in control.py",
    ),
    "one of the sheets, by modules": (
        {"line": "import power\nimport control\n", **BOTH},
        "import line; drawing = line.power.drawing",
        "power.py, but line.py imports power.py, and the drawing goes on in control.py",
    ),
    "one of the sheets, and each has its own devices": (
        {"line": "from power import *\nfrom control import *\n", **OWN},
        "from line import drawing",
        "power.py, but line.py imports power.py, and the drawing goes on in control.py",
    ),
    "one of the sheets, and the test imports each": (
        {"line": "from power import *\nfrom control import *\n", **BOTH},
        "from power import drawing; from control import late",
        "power.py, but test_it.py imports power.py, and the drawing goes on in control.py",
    ),
    "the sheet, and the drawing adds only pins": (
        {"line": PLAIN + "from power import *\n" + LATE, "devices": LAMP, "power": BOTH["power"]},
        "from line import drawing",
        "power.py, but line.py imports power.py, and the drawing goes on in line.py",
    ),
    "in a package": (
        {
            "line": "from plant.main import *\n",
            "plant.__init__": "",
            "plant.main": "from .power import *\nfrom . import control\n",
            "plant.power": BOTH["power"].replace("devices", ".devices"),
            "plant.devices": TWO,
            "plant.control": CONTROL.replace("devices", ".devices"),
        },
        "from line import drawing",
        "power.py, but main.py imports power.py, and the drawing goes on in control.py",
    ),
}
CALLS = "from ferrule import Panel\n{}\ndef panel():\n    return Panel(drawing)\n"


@pytest.mark.parametrize("name", ELSEWHERE)
def test_a_project_in_another_file_is_an_error(drawing: Load, name: str) -> None:
    files, how, why = ELSEWHERE[name]
    test: Any = drawing(CALLS.format(how), "test_it", **files)
    assert said(test.panel) == (
        f'Project("Line 4") is in {why}. Write `drawing = Project(...)` in the file that '
        "`ferrule build` takes, and import `drawing` from there"
    )


def test_a_test_of_one_drawing_does_not_see_the_imports_of_other_tests(drawing: Load) -> None:
    """two.py adds a sheet to the drawing of one.py, and each test works as it does alone."""
    files = {**BOTH, "one": BOTH["power"] + "stop.spare()\nlate.spare()\n"}
    files |= {"two": "import one\nfrom one import drawing as first\n" + LATE_IN_TWO}
    first: Any = drawing(CALLS.format("from one import drawing"), "test_one", **files)
    assert len(first.panel().loads()) == 1
    second: Any = drawing(CALLS.format("from two import first as drawing"), "test_two", **files)
    assert "one.py, but two.py imports one.py, and the drawing goes on in two.py" in said(
        second.panel
    )
    assert len(first.panel().loads()) == 1


LATE_IN_TWO = PLAIN + "from devices import X, N\n" + LATE


@pytest.mark.parametrize(
    "more",
    [
        "from helper import begin",
        "import line, helper",
        "from other import drawing as second",
        "import dataclasses; import line",
        "from functions import never_called",
    ],
)
def test_the_imports_of_a_test_are_no_part_of_the_drawing(drawing: Load, more: str) -> None:
    files = {
        "line": STAR + 'drawing = Project("Line")\nfrom devices import *\n' + ROW.format("", ""),
        "devices": LAMP,
        "helper": "import line\nfrom line import drawing\ndef begin(panel): panel.flip(line.button)\n",
        "other": HEAD + 'drawing = Project("Other")\n' + LAMP + ROW.format("", ""),
        "functions": STAR + "def never_called():\n    Location('A')\n",
    }
    test: Any = drawing(
        CALLS.format(f"from line import drawing, button, lamp\n{more}"), "test_it", **files
    )
    # A name with a mistake is a finding in the file of the test, and no part of a drawing.
    with pytest.raises(ValueError, match="has no part 'lump'"):
        test.panel().on(test.lamp.lump)
    with test.panel() as panel:
        panel.flip(test.button)
        assert panel.on(test.lamp)


def test_a_drawing_with_no_sheet_yet(drawing: Load) -> None:
    line: Any = drawing(
        LAMP.replace('PilotLight("PL1")', 'PilotLight("PL1").pin({"X1": X, "X2": N})').replace(
            ', contacts="NO")', ', contacts="NO").spare()'
        )
    )
    assert Panel(line.drawing).powered() == {line.lamp}
    early: Any = drawing(LAMP, "early")
    message = said(lambda: Panel(early.drawing))
    assert message.partition("\n")[0].endswith("early.py has 2 errors:")
    assert "[device-unused] error" in message


def test_two_projects_in_the_file_are_a_finding(drawing: Load) -> None:
    line: Any = drawing(HEAD + 'drawing = Project("Line")\n' + LINE + 'second = Project("Two")\n')
    for each in (line.drawing, line.second):
        assert "The project is declared twice." in said(lambda each=each: Panel(each))


def test_two_drawings_can_share_their_sheets(drawing: Load) -> None:
    """Each one has its own `Project(...)`, and the sheets of the other one are no mistake."""
    shared = {"devices": LAMP, "power": STAR + MORE}
    other = (
        'with Location("Door"):\n    late = PilotLight("PL2")\n'
        'with Sheet("Two"), power(X, ret=N): load(late)\n'
    )
    text = PLAIN + 'drawing = Project("{}")\nfrom power import *\n'
    one: Any = drawing(text.format("One"), "one", **shared)
    two: Any = drawing(text.format("Two") + other, "two")
    for line in (one, two):
        with Panel(line.drawing) as panel:
            panel.flip(line.button)
            assert panel.on(line.lamp)


def test_relays_that_never_rest_are_an_error_with_their_names(drawing: Load) -> None:
    line = drawing(
        rows(
            """
            forward = Contactor("K1", aux="NC").spare("poles")
            reverse = Contactor("K2", aux="NC").spare("poles")
            button = Pushbutton("PB1", contacts="NO")
            """,
            "with power(X, ret=N), wire(button):",
            "    with wire(reverse.aux.nc): load(forward)",
            "    with wire(forward.aux.nc): load(reverse)",
        )
    )
    with Panel(line.drawing) as panel:
        assert said(lambda: panel.flip(line.button)) == (
            "after flip(button), these devices never rest: K1, K2. The drawing can't tell which one wins, or they never stop. "
            "Move one device at a time, or change the rows that feed them"
        )


def test_a_device_is_neither_true_nor_false_in_a_test(drawing: Load) -> None:
    line: Any = drawing(LINE)
    other = ". In a drawing, write `is not None` to ask whether there is one"
    write = "is neither true nor false. To ask whether it has power, write"

    def plain() -> None:
        assert line.pump

    def negated() -> None:
        assert not line.starter.aux

    def joined() -> None:
        assert line.pump and line.starter

    assert said(plain, TypeError) == f"MTR1 {write} panel.on(line.pump){other}"
    assert said(negated, TypeError) == f"M1.aux {write} panel.on(line.starter.aux){other}"
    assert said(joined, TypeError) == f"MTR1 {write} panel.on(...){other}"


DIRECT = rows(
    """
    plc = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): M, ("V1", "V2"): P, Earth: PE})
    plc.spare("X2..X8", "Y3..Y6", "ETH")
    relay, late, held = [ControlRelay(f"CR{n}", contacts="NO NO") for n in (1, 2, 3)]
    by_knob, by_relay = [ControlRelay(f"CR{n}").spare("contact") for n in (4, 5)]
    by_ground = ControlRelay("CR6").spare("contact")
    knob = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND")
    start, stop = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NC")
    jog, level = Pushbutton("PB3", contacts="NO"), LimitSwitch("LS1")
    guard, low, high = LimitSwitch("LS2"), PilotLight("PL1"), PilotLight("PL2")
    drive, motor = Drive("VFD1").pin(Earth, PE), Motor("MTR1").pin(Earth, PE)
    """,
    "with power(L1, L2, L3): load(drive)",
    "with power(drive.output): load(motor)",
    "with power(P): load(plc.logic)",
    "with power(P), wire(relay.contact[2]): sense(plc.x[1])",
    "with power(P, ret=M):",
    "    with wire(plc.y[1]): load(relay)",
    "    with wire(plc.y[2], stop.nc): load(late)",
    "    with wire(Or(start, held.contact[1])): load(held)",
    "    with wire(knob.hand): load(by_knob)",
    "    with wire(late.contact[1]): load(by_relay)",
    "    with wire(level.nc): load(low)",
    "    with wire(level.no): load(high)",
    "with power(M), wire(guard.no) as switched: ...",
    "with power(P, ret=switched), wire(jog): load(by_ground)",
) + ('late.spare("contact[2]")\nheld.spare("contact[2]")\nrelay.spare("contact[1]")\n')


TIMER = "class Started(TimerRelay):\n    start = Input('B1')\n" + rows(
    """
    fuse, estop, button = Fuse("FU1"), EStop("ES1"), Pushbutton("PB1", contacts="NO")
    timer, second = Started("TR1", on_delay="5 s").spare("timed"), Started("TR2", on_delay="5 s").spare("timed")
    begin = Pushbutton("PB2", contacts="NO")
    """,
    "with power(X, ret=N):",
    "    with wire(fuse): load(timer)",
    "    with wire(estop.nc): load(second)",
    "with power(X), wire(button): sense(timer.start)",
    "with power(X), wire(begin): sense(second.start)",
)
SOFT_STARTER = rows(
    """
    fuse, run = Fuse("FU1"), Pushbutton("PB1", contacts="NO")
    soft, motor = SoftStarter("SS1").spare("Run"), Motor("MTR1").pin(Earth, PE)
    """,
    "with power(L1, L2, L3), wire(soft): load(motor)",
    "with power(P, ret=M), wire(fuse): load(soft.control)",
    "with power(P), wire(run): sense(soft.start)",
)
SAFETY = rows(
    """
    fuse, estop = Fuse("FU1"), EStop("ES1", contacts="NC NC")
    reset = Pushbutton("PB1", contacts="NO")
    safety = SafetyRelay("SR1").spare("out2", "out3", "aux")
    relay = ControlRelay("CR1").spare("contact")
    """,
    "with power(safety.s11):",
    "    sense(safety.s52)",
    "    with wire(estop.contact[1].nc):",
    "        sense(safety.s12)",
    "        with wire(reset): sense(safety.reset)",
    "with power(safety.s21), wire(estop.contact[2].nc): sense(safety.s22)",
    "with power(P, ret=M):",
    "    with wire(fuse): load(safety)",
    "    with wire(safety.out1): load(relay)",
)
PARALLEL = rows(
    """
    a, b = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NC")
    estop, level = EStop("ES1"), LimitSwitch("LS1")
    estop_2, stop = EStop("ES2"), Pushbutton("PB3", contacts="NC")
    r1, r2, r3 = [ControlRelay(f"CR{n}").spare("contact") for n in (1, 2, 3)]
    """,
    "with power(X, ret=N):",
    "    with wire(Or(a, b.nc)): load(r1)",
    "    with wire(Or(estop.nc, level.no)): load(r2)",
    "    with wire(Or(estop_2.nc, stop.nc)): load(r3)",
)
FUSED = rows(
    """
    fuse, jog, suppressor = Fuse("FU1"), Pushbutton("PB1", contacts="NO"), Suppressor("RV1")
    starter, ready = Contactor("M1").mount(suppressor).spare("poles"), PilotLight("PL1")
    """,
    "with power(X), wire(fuse) as control: ...",
    "with power(control, ret=N):",
    "    load(ready)",
    "    with wire(jog): load(starter)",
)
BUZZER = rows(
    """
    button, buzzer = Pushbutton("PB1", contacts="NO"), ControlRelay("CR1", contacts="NC")
    """,
    "with power(N), wire(buzzer.nc) as back: ...",
    "with power(X, ret=back), wire(button): load(buzzer)",
)
NAMED: dict[str, tuple[str, dict[str, str]]] = {
    "alone in a row": (
        DIRECT,
        {
            "flip(relay)": "flip(plc.y[1])",
            "flip(relay.contact[1])": "flip(plc.y[1])",
            "flip(held)": "flip(start)",
            "on(plc.y[1])": "on(relay)",
            "on(start)": "on(held)",
            "on(drive.output)": "on(motor)",
            "on(level.no)": "on(high)",
            "on(level.nc)": "on(low)",
            # Another contact is open, so no flip of one part changes anything.
            "flip(late)": "",
            "flip(by_ground)": "",
            "on(plc.y[2])": "",
            "on(guard)": "",
            # A test can flip neither a switch with three positions nor a relay that a row feeds.
            "flip(by_knob)": "",
            "flip(by_relay)": "",
            "on(knob)": "",
            "on(relay.contact[2])": "",
        },
    ),
    "a timer with a start input": (
        TIMER,
        {"flip(timer)": "flip(button)", "flip(second)": "flip(begin)", "on(fuse)": "on(timer)"},
    ),
    "a soft starter": (SOFT_STARTER, {"flip(soft)": "flip(run)", "on(run)": "on(soft.start)"}),
    "a safety relay": (
        SAFETY,
        {"flip(safety)": "flip(reset)", "flip(safety.out1)": "flip(reset)", "on(safety.s11)": ""},
    ),
    "contacts in parallel": (
        PARALLEL,
        {
            "flip(r1)": "flip(b)",
            "flip(r2)": "flip(estop)",
            "flip(r3)": "",
            "on(a)": "",
            "on(b)": "on(r1)",
        },
    ),
    # The suppressor comes before the contactor in the file, and the lamp is ahead of the button.
    "behind a fuse, with a suppressor": (
        FUSED,
        {"flip(starter)": "flip(jog)", "on(jog)": "on(starter)", "on(fuse)": "on(ready)"},
    ),
    # The relay breaks its own coil, so it never rests while the button is in.
    "a relay that buzzes": (BUZZER, {"flip(buzzer)": "", "on(button)": ""}),
}


def message(panel: Panel, drawing: ModuleType, code: str) -> str:
    """Return what `panel.<code>` raises, or nothing when it is right."""
    try:
        eval(f"panel.{code}", {**vars(drawing), "panel": panel})
    except ValueError as error:
        return str(error)
    return ""


@pytest.mark.parametrize("name", NAMED)
def test_a_message_names_a_part_only_when_its_flip_works(drawing: Load, name: str) -> None:
    text, asked = NAMED[name]
    line = drawing(text)
    panel = Panel(line.drawing)
    for code, such in asked.items():
        verb, item = code[:-1].split("(")
        item = item.removesuffix(".no").removesuffix(".nc")
        flips = f"power moves {item}, because the drawing feeds it. Move what feeds it"
        asks = f"{item} is no load and no input, so on() can't say whether it has power. {FEEDS}"
        said = (flips if verb == "flip" else asks) + (such and f", such as panel.{such}")
        assert message(panel, line, code) == said


def test_a_message_follows_what_the_test_has_moved(drawing: Load) -> None:
    line = drawing(DIRECT)
    with Panel(line.drawing) as panel:
        panel.flip(line.plc.y[2])
        assert message(panel, line, "flip(late)").endswith("such as panel.flip(stop)")
        panel.flip(line.guard)
        assert message(panel, line, "flip(by_ground)").endswith("such as panel.flip(jog)")


def count_named(line: ModuleType) -> int:
    """Ask about each part of *line*, write what each message names, and return how many did."""
    panel, named = Panel(line.drawing), 0
    rest = panel._at

    def says(code: str) -> str:
        """Return the message of *code* at rest. A call that raises it moves nothing."""
        panel._at, panel._moves = rest, []
        text = message(panel, line, code)
        assert not text or (panel._at is rest and not panel._moves)
        return text

    for rec in [rec for rec in panel._devices if rec.named_on is None]:
        for part in rec.names or rec.parts:
            whole, movers = rec.part_code(part).text(panel._names), panel._movable(rec)
            # The code of a cable without a tag makes another cable, and `T1.primary` is an option.
            if "(" in whole or whole == "T1.primary":
                continue
            for code in (whole, f"{whole}.nc", f"{whole}.no"):
                _, found, act = says(f"flip({code})").partition(", such as panel.")
                if found and act.startswith("flip("):
                    assert not says(act) and panel._at[movers[part]] != rest[movers[part]], code
                    named += 1
                _, found, look = says(f"on({code})").partition(", such as panel.")
                if found:
                    load = functools.partial(eval, f"panel.{look}", {**vars(line), "panel": panel})
                    before = load()
                    assert not says(f"flip({code})") and load() != before, code
                    named += 1
    return named


DRAWINGS = [*NAMED, "LINE", "CONTROLLER", "THREE_LINES", "STAR_DELTA", "pump", "tumbler"]


def drawn(drawing: Load, name: str) -> ModuleType:
    """Return the module of the drawing *name* of this file, or of the examples."""
    if name in NAMED:
        return drawing(NAMED[name][0])
    if name in ("pump", "tumbler"):
        root = Path(__file__).resolve().parent.parent
        return drawing((root / f"examples/{name}/{name}.py").read_text(encoding="utf-8"), name)
    return drawing(globals()[name])


@pytest.mark.parametrize("name", [x for x in DRAWINGS if x != "a relay that buzzes"])
def test_what_a_message_names_does_what_it_says(drawing: Load, name: str) -> None:
    assert count_named(drawn(drawing, name)) or name in ("LINE", "STAR_DELTA")


# ── every load, and every load with power ───────────────────────────────


@pytest.mark.parametrize("name", DRAWINGS)
def test_powered_lists_each_load_that_on_says_has_power(drawing: Load, name: str) -> None:
    """It holds at rest, and after a flip of each part that a flip can move."""
    line = drawn(drawing, name)
    panel = Panel(line.drawing)
    loads, rest, seen = [*panel.loads()], panel._at, set[int]()
    # Each name that the drawing has for a load, such as `R5` and `R5.coil`, or `plc.logic`.
    codes = {
        code: item
        for spot, item in panel._listed.items()
        for code in (panel._code(*spot), spot[0].part_code(spot[1]).text(panel._names))
        # `primary` is an option of the transformer, so its part has no name.
        if code != "T1.primary"
    }
    names = {code: eval(code, {**vars(line)}) for code in codes}
    assert loads and len(codes) >= len(loads)

    def agree() -> None:
        powered = panel.powered()
        assert [x for x in loads if x in powered] == [*powered]
        assert [x in powered for x in loads] == [panel.on(x) for x in loads]
        for code, named in names.items():
            assert (named in powered) == panel.on(named) == panel.on(codes[code]), code
        # The set that a test writes, on either side.
        on = {x for x in names.values() if panel.on(x)}
        assert powered == on and on == powered and not powered != on
        seen.add(len(powered))

    agree()
    for rec in panel._devices:
        for part in panel._movable(rec) if rec.named_on is None else ():
            panel._at = rest
            code = rec.part_code(part).text(panel._names)
            if "(" not in code and not message(panel, line, f"flip({code})"):
                agree()
    # The pump of LINE needs the switch in HAND, and a flip can't turn it.
    assert len(seen) > 1 or name in ("a relay that buzzes", "LINE")
    assert repr(Panel(line.drawing).loads()) == repr(panel.loads())


TWO_COILS = (
    "class TwoCoils(Device):\n"
    "    first = Load('A1', Return('A2'))\n"
    "    second = Load('B1', Return('B2'))\n"
    "    commons = Joins('A2', 'B2')\n"
    + rows(
        "k, b = TwoCoils('K1').pin('A2', M), Pushbutton('PB1', contacts='NO')",
        "with power(P): load(k.first)",
        "with power(P), wire(b): load(k.second)",
    )
)
SECOND_SCREW = (
    "class SecondScrew(Device):\n"
    "    coil = Load('A1', Return('A2'))\n"
    "    screw, commons = Pin('A2b'), Joins('A2', 'A2b')\n"
    + rows("k = SecondScrew('K1').pin('A2b', M)", "with power(P): load(k)")
)
# The contactors of the page of MechInterlock never come to rest.
PAGES = {x: y.source for x, y in entries().items() if y.rows and x != "MechInterlock"}


@pytest.mark.parametrize("name", [*DRAWINGS, "TWO_COILS", "SECOND_SCREW", *PAGES])
def test_loads_leaves_out_no_load_that_can_be_on(drawing: Load, name: str) -> None:
    """It starts from the devices, at rest and after each move, and not from `panel.loads()`."""
    panel = Panel((drawing(PAGES[name]) if name in PAGES else drawn(drawing, name)).drawing)
    spots = [
        (rec, part)
        for rec in panel._devices
        if rec.named_on is None
        for part in rec.names or rec.parts
        if isinstance(rec.part_at(part), LoadPart | Transform)
    ]
    out = [x for x in spots if x not in panel._listed]
    rest, found = panel._at, set[str]()
    turned = [
        panel._engine.settle({**rest, mover_of(rec, x): frozenset({i})})
        for rec in panel._devices
        for x, part in rec.parts.items()
        if isinstance(part, Contact) and part.turn
        for i in range(len(part.turn.positions))
    ]
    for start in (rest, *turned):
        panel._at = start
        flips = [panel._tried(rec, [x]) for rec in panel._devices for x in panel._movable(rec)]
        for at in (start, *filter(None, flips)):
            for then in (at, panel._engine.wait(at)):
                panel._at = then
                found |= {panel._code(*x) for x in out if panel._has(*x)}
    # The only load that is left out while it is on is a suppressor.
    assert not {x for x in found if "suppressor" not in x}


SEVERAL = (
    "class Beacon(Device):\n"
    '    red, green = Load("1", Return("C")), Load("2", Return("C"))\n'
    + rows(
        """
        module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[1..4]")
        r5, r6, r7, r8 = module.relays
        suppressor, tagged = Suppressor(), Suppressor("RV1")
        starter = Contactor("M1").mount(tagged).spare("poles")
        unused = ControlRelay("CR2").mount(RelaySocket()).spare("coil", "contact")
        relay = ControlRelay("CR1").mount(RelaySocket(), suppressor).spare("contact")
        beacon = Beacon("BN1")
        button, lit = Pushbutton("PB1", contacts="NO NO NO"), Pushbutton("PB2", contacts="NO", lamp=True)
        plc = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): M, ("V1", "V2"): P, Earth: PE})
        plc.spare("X2..X8", "Y1..Y6", "ETH")
        """,
        "with power(P): load(plc.logic)",
        "with power(P), wire(button.contact[1]): sense(plc.x[1])",
        "with power(P, ret=M):",
        "    load(beacon.red)",
        "    with wire(button.contact[2]): load(beacon.green)",
        "    with wire(button.contact[3]): load(r5)",
        "    with wire(lit):",
        "        load(relay)",
        "        load(starter)",
        "    load(lit.lamp)",
    )
)


def test_the_sets_have_loads_and_no_input_spare_coil_or_suppressor(drawing: Load) -> None:
    line = drawing(SEVERAL)
    with Panel(line.drawing) as panel:
        # The order is that of the declarations.
        assert repr(panel.loads()) == (
            "{r5, starter, relay, beacon.red, beacon.green, lit.lamp, plc.logic}"
        )
        before = panel.powered()
        assert before == {line.beacon.red, line.lit, line.plc}
        panel.flip(line.button)
        assert panel.powered() - before == {line.r5, line.beacon.green}
        assert before - panel.powered() == set()
        # The next move doesn't change a set that a test keeps.
        assert repr(before) == "{beacon.red, lit.lamp, plc.logic}"
        # `on()` still answers about what the sets leave out.
        asked = (line.plc.x[1], line.module.suppressor[1], line.suppressor, line.tagged, line.r6)
        assert [panel.on(x) for x in asked] == [True, True, False, False, False]
        # The inputs are in the line that a failed assert prints.
        error = AssertionError()
        panel.__exit__(None, error, None)
        assert error.__notes__ == [
            "moves: flip(button)",
            "on: r5, beacon.red, beacon.green, lit.lamp, plc.x[1], plc.logic",
        ]


def test_each_name_of_a_load_works_in_each_operator(drawing: Load) -> None:
    line: Any = drawing(SEVERAL)
    panel = Panel(line.drawing)
    red, lit, plc = line.beacon.red, line.lit, line.plc
    powered = panel.powered()
    # Two names of one load are one load, and `len()` of a plain set counts both.
    twice = {red, lit, lit.lamp, plc, plc.logic}
    assert powered == twice and twice == powered
    assert not powered < twice and not powered > twice and not twice < powered
    assert powered <= twice and twice <= powered and powered >= twice and twice >= powered
    for two in ({plc, plc.logic}, {plc}, {plc.logic}):
        assert two < powered and powered > two and powered != two and two != powered
        assert repr(powered - powered) == "set()"
        assert repr(powered - two) == "{beacon.red, lit.lamp}"
        assert repr(powered & two) == repr(two & powered) == "{plc.logic}"
        assert repr(powered | two) == repr(two | powered) == repr(powered)
        assert repr(powered ^ two) == repr(two ^ powered) == "{beacon.red, lit.lamp}"
        assert not two - powered and not powered.isdisjoint(two)
    assert repr({plc, line.r5} - powered) == "{r5}"
    for r5 in (line.r5, line.r5.coil, line.module.relays[0], line.module.coil[1]):
        assert r5 in panel.loads() and r5 not in powered
        assert repr(powered | {r5}) == "{r5, beacon.red, lit.lamp, plc.logic}"
    assert panel.loads() & powered == powered and not panel.powered() - panel.loads()
    # Another panel of the drawing has the same loads.
    assert panel.loads() == Panel(line.drawing).loads()


NO_LOAD = (
    "is an input, a suppressor or a load that nothing feeds, "
    "and powered() and loads() have none of these. "
)
NO_SET = (
    "Compare powered() and loads() with names in braces, such as {{pump, valve}}, and not with a {}"
)
# What a test writes beside `powered`, and the message.
REFUSED: dict[str, str] = {
    "{line.plc.x[1]}": f"plc.x[1] {NO_LOAD}Write panel.on(plc.x[1])",
    "{line.r6}": f"r6 {NO_LOAD}Write panel.on(r6)",
    "{line.module.suppressor[1]}": f"module.suppressor[1] {NO_LOAD}"
    "Write panel.on(module.suppressor[1])",
    "{line.button}": "button is no load and no input, so on() can't say whether it has power. "
    "Ask for a load or an input that it feeds, such as panel.on(r5)",
    "{line.beacon}": "beacon has several loads or inputs. Name one, such as beacon.red",
    "{'lit'}": "'lit' is no device and no part of one. "
    "Write what a row of line.py names, without quotes",
}


@pytest.mark.parametrize("written", REFUSED)
@pytest.mark.parametrize("use", ["powered {} {}", "{1} {0} powered", "[*{1}][0] in powered"])
def test_a_name_that_is_no_load_is_an_error(drawing: Load, written: str, use: str) -> None:
    line = drawing(SEVERAL)
    powered = Panel(line.drawing).powered()
    for operator in ("==", "!=", "<=", ">=", "<", ">", "-", "&", "|", "^"):
        code = use.format(operator, written)
        with pytest.raises((ValueError, TypeError)) as error:
            eval(code, {"powered": powered, "line": line})
        assert str(error.value) == REFUSED[written], code


@pytest.mark.parametrize("other", ["[line.plc]", "(line.plc,)", "[]", "None", "line.plc", "'plc'"])
def test_a_set_of_loads_works_only_with_a_set(drawing: Load, other: str) -> None:
    line = drawing(SEVERAL)
    powered, kind = Panel(line.drawing).powered(), type(eval(other, {"line": line})).__name__
    for operator in ("==", "!=", "<=", "-", "&", "|", "^"):
        for code in (f"powered {operator} {other}", f"{other} {operator} powered"):
            act = functools.partial(eval, code, {"powered": powered, "line": line})
            assert said(act, TypeError) == NO_SET.format(kind), code


def test_an_empty_dict_says_how_to_look_for_no_load(drawing: Load) -> None:
    powered = Panel(drawing(SEVERAL).drawing).powered()
    for act in (lambda: powered == {}, lambda: {} == powered):
        assert said(act, TypeError) == (
            "{} is a dict, and not an empty set. Write `assert not panel.powered()`"
        )


def test_a_suppressor_is_in_neither_set_wherever_it_is(drawing: Load) -> None:
    """One has a row of its own, and one is on a valve, which moves no contacts."""
    line = drawing(
        "class Valve(Device):\n"
        '    coil = Load("A1", Return("A2"))\n'
        '    socket = Attach("A1", "A2", kind="coil")\n'
        + rows(
            """
            across, relay = Suppressor("RV1"), ControlRelay("CR1").spare("contact")
            valve = Valve("SV1").mount(Suppressor())
            """,
            "with power(P, ret=M):",
            "    load(across)",
            "    load(relay)",
            "    load(valve)",
        )
    )
    panel = Panel(line.drawing)
    assert panel.on(line.across) and panel.on(line.valve.suppressor)
    assert repr(panel.loads()) == repr(panel.powered()) == "{relay, valve}"


def test_a_valve_with_the_name_suppressor_is_a_load(drawing: Load) -> None:
    line = drawing(
        "class Fire(Device):\n"
        '    suppressor = Load("1", Return("2"), symbol="valve")\n'
        + rows('fire = Fire("F1")', "with power(P, ret=M):", "    load(fire)")
    )
    panel = Panel(line.drawing)
    assert panel.on(line.fire) and panel.powered() == panel.loads() == {line.fire}


@pytest.mark.parametrize("header", ["with wire(estop.contact[2].nc)", "if True"])
def test_a_load_ahead_of_the_estop_fails_the_test_of_it(drawing: Load, header: str) -> None:
    line = drawing(
        rows(
            """
            estop = EStop("ES1", contacts="NO NC")
            supply = PowerSupply("PS1").pin(Earth, PE).spare("+", "-")
            estop_lamp, valve = PilotLight("PL1"), SolenoidValve("SV1")
            """,
            "with power(X, ret=N):",
            "    load(supply)",
            "    with wire(estop.contact[1]): load(estop_lamp)",
            f"    {header}: load(valve)",
        )
    )
    with Panel(line.drawing) as panel:
        panel.flip(line.estop)
        right = panel.powered() == {line.supply, line.estop_lamp}
        assert right == (header != "if True")
        assert panel.on(line.valve) != right


def test_the_sets_have_the_devices_that_the_test_imported(drawing: Load) -> None:
    line = drawing(STAR + "import devices as d\n" + ROW.format("d.", "d."), devices=LAMP)
    (lamp,) = Panel(line.drawing).loads()
    assert lamp is line.d.lamp


# ── what pytest prints ──────────────────────────────────────────────────


def test_a_failed_assert_says_what_moved_and_what_is_on(drawing: Load, tmp_path: Path) -> None:
    drawing(LINE)
    (tmp_path / "test_line.py").write_text(
        textwrap.dedent(
            """\
            from ferrule import Panel

            from line import drawing, estop, mode, pump, start


            def test_fails():
                with Panel(drawing) as panel:
                    panel.set(mode.hand)
                    panel.press(start)
                    assert not panel.on(pump)


            def test_wrong():
                with Panel(drawing) as panel:
                    panel.flip(mode)


            def test_truth():
                assert pump
            """
        ),
        encoding="utf-8",
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_line.py"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    fails, wrong = run.stdout.split("test_wrong ____")
    lines = [line.removeprefix("E").strip() for line in fails.splitlines() if line[:1] == "E"]
    assert lines == [
        "assert not True",
        "+  where True = on(pump)",
        '+    where on = Panel(Project("Line")).on',
        "moves: set(mode.hand), press(start)",
        "on: starter, pump",
    ]
    # An error points at the line of the test, and shows no code of ferrule.
    assert re.search(r"^> +panel\.flip\(mode\)$", wrong, re.M)
    assert re.search(r"^> +assert pump$", wrong, re.M)
    assert not re.search(r"(panel|truth)\.py", wrong)
