"""The sensor types, and the options that a part class fixes or narrows."""

from __future__ import annotations

import dataclasses
import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import typed_parts
from refused import class_mistake, refused
from test_build import build_all, build_text
from test_ret import R1, panel

import ferrule
from ferrule.device import REQUIRED, PartOption
from ferrule.findings import Finding
from ferrule.hardware.generic import Breaker
from ferrule.parts import Contact, Load, Return, Supply, Through, lone_returns


def parts_of(tmp_path: Path, declaration: str, classes: str = "") -> dict[str, object]:
    """Return the parts of the device that *declaration* declares as PX1, after *classes*."""
    path = tmp_path / "panel.py"
    text = panel(declaration, "pass")
    if classes:
        text = text.replace("MAIN = ", f"{classes}\nMAIN = ", 1)
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    rec = next(d for d in project.devices if d.tag == "PX1")
    return dict(rec.parts)


def sides(part: object) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    """Return the NO and the NC poles of a contact, as pin names."""
    assert isinstance(part, Contact)
    return (
        tuple((a.name, b.name) for a, b in part.poles),
        tuple((a.name, b.name) for a, b in part.nc),
    )


@pytest.mark.parametrize(
    ("options", "contacts"),
    [
        ("", {"contact[1]": ((("BN", "BK"),), ())}),
        ('switching="NPN"', {"contact[1]": ((("BU", "BK"),), ())}),
        ('contacts="NC"', {"contact[1]": ((), (("BN", "BK"),))}),
        (
            'contacts="NO NC"',
            {"contact[1]": ((("BN", "BK"),), ()), "contact[2]": ((), (("BN", "WH"),))},
        ),
        (
            'switching="NPN", contacts="NC NC"',
            {"contact[1]": ((), (("BU", "BK"),)), "contact[2]": ((), (("BU", "WH"),))},
        ),
    ],
)
def test_a_sensor_switches_its_outputs_from_the_lead_that_its_switching_names(
    tmp_path: Path, options: str, contacts: dict[str, object]
) -> None:
    unused = ", ".join(f'"{name}"' for name in contacts)
    found = parts_of(tmp_path, f'PX1 = Sensor("PX1", {options}).spare({unused})')
    power = found.pop("power")
    assert isinstance(power, Load)
    assert [(p.name, p.function) for p in power.pins] == [("BN", "Supply"), ("BU", "Return")]
    assert {name: sides(part) for name, part in found.items()} == contacts


def test_a_2_wire_sensor_is_one_contact_on_bn_and_bu(tmp_path: Path) -> None:
    found = parts_of(tmp_path, 'PX1 = Sensor2W("PX1", contacts="NC").spare("contact")')
    assert {name: sides(part) for name, part in found.items()} == {"contact": ((), (("BN", "BU"),))}


def test_the_transmitters_and_the_rtd_have_their_pins(tmp_path: Path) -> None:
    loop = parts_of(tmp_path, 'PX1 = LoopTransmitter("PX1").spare("loop")')["loop"]
    assert isinstance(loop, Through)
    assert [(p.name, p.function) for p in loop.pins] == [("+", "Supply"), ("-", None)]
    three = parts_of(tmp_path, 'PX1 = Transmitter("PX1").spare("power", "out")')
    assert {name: [p.name for p in part.pins] for name, part in three.items()} == {  # ty: ignore[missing-attribute]
        "power": ["+", "0V"],
        "out": ["OUT"],
    }
    rtd = parts_of(tmp_path, 'PX1 = Rtd("PX1").spare("element")')
    assert [p.name for p in rtd["element"].pins] == ["A", "B", "B'"]  # ty: ignore[missing-attribute]


# A PNP sensor's output under a row, and the input that it switches.
ROWS = "with power(P, ret=N1):\n    with wire({row}): load(R1)"


@pytest.mark.parametrize(("contacts", "row"), [("NO", "PX1"), ("NC", "PX1.nc")])
def test_a_row_writes_the_side_that_the_output_has(tmp_path: Path, contacts: str, row: str) -> None:
    text = panel(f'PX1 = Sensor("PX1", contacts="{contacts}")\n{R1}', ROWS.format(row=row))
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == []
    wires = {(str(w.start), str(w.end)) for w in built.wires}
    assert {("P", "PX1:BN"), ("PX1:BK", "R1:A1")} <= wires
    # The row passes the sensor's output, so ret= lands its BU too.
    assert ("N1", "PX1:BU") in wires or ("PX1:BU", "N1") in wires


@pytest.mark.parametrize(
    ("contacts", "row", "code"), [("NO", "PX1.nc", "no-nc"), ("NC", "PX1", "no-no")]
)
def test_a_row_that_writes_the_other_side_is_a_finding(
    tmp_path: Path, contacts: str, row: str, code: str
) -> None:
    text = panel(f'PX1 = Sensor("PX1", contacts="{contacts}")\n{R1}', ROWS.format(row=row))
    _, built = build_all(tmp_path, text)
    assert code in [f.code for f in built.findings]


# Part classes of a sensor, written in the drawing file.
PARTS = """\
class PnpNo(Sensor, switching="PNP", contacts="NO"):
    part = "PNP-NO-1"
class Selectable(Sensor, contacts=("NO", "NC")):
    part = "SEL-1"
"""


def part_text(declaration: str) -> str:
    return panel(declaration, "pass").replace("MAIN = ", f"{PARTS}MAIN = ", 1)


def record_error(tmp_path: Path, text: str) -> Finding:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    caught = refused(ferrule.record(path))
    return caught


@pytest.mark.parametrize(
    ("declaration", "options", "settings"),
    [
        (
            'Sensor("PX1")',
            {"switching": "PNP", "contacts": "NO", "connector": None},
            {"switching": "PNP", "contacts": "NO"},
        ),
        ('PnpNo("PX1")', {"switching": "PNP", "contacts": "NO", "connector": None}, {}),
        (
            'PnpNo("PX1", contacts="NO")',
            {"switching": "PNP", "contacts": "NO", "connector": None},
            {},
        ),
        (
            'Selectable("PX1", contacts="NC")',
            {"switching": "PNP", "contacts": "NC", "connector": None},
            {"switching": "PNP", "contacts": "NC"},
        ),
    ],
)
def test_a_part_class_fixes_or_narrows_an_option(
    tmp_path: Path, declaration: str, options: dict[str, str], settings: dict[str, str]
) -> None:
    text = part_text(f'PX1 = {declaration}.spare("BK")')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    rec = next(d for d in project.devices if d.tag == "PX1")
    assert rec.options == options
    assert rec.settings == settings
    built = ferrule.build(project)
    assert next(d for d in built.devices if d.tag == "PX1").settings == settings


@pytest.mark.parametrize(
    ("declaration", "message", "hint", "caret"),
    [
        (
            'PnpNo("PX1", contacts="NC")',
            "contacts='NC' is not allowed: PnpNo allows 'NO'",
            "leave contacts= out, because PnpNo is always 'NO'",
            'contacts="NC"',
        ),
        (
            'Selectable("PX1", contacts="NO NC")',
            "contacts='NO NC' is not allowed: Selectable allows 'NO' or 'NC'",
            "give contacts one of 'NO' or 'NC'",
            'contacts="NO NC"',
        ),
        (
            'Selectable("PX1")',
            "Selectable lets you choose contacts, and the declaration leaves it out",
            "give contacts one of 'NO' or 'NC'",
            'Selectable("PX1")',
        ),
    ],
)
def test_a_value_that_the_part_does_not_allow_is_option_value(
    tmp_path: Path, declaration: str, message: str, hint: str, caret: str
) -> None:
    found = record_error(tmp_path, part_text(f"PX1 = {declaration}"))
    assert (found.code, found.message, found.hint) == ("option-value", message, hint)
    line, col, length = found.frames[0].caret  # ty: ignore[not-iterable]
    assert found.frames[0].lines[line][col : col + length] == caret


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ('Sensor, switching="PNP NPN"', r"\.\.\.\): 'PNP NPN' is not a value of switching"),
        ('Sensor, contacts=("NO", 1)', r"\.\.\.\): 1 is not a value of contacts"),
        ("Sensor, contacts=()", r"Bad\(contacts=\.\.\.\): contacts=\(\) is empty"),
        ('Sensor, contacts=("NO", "NO")', "'NO' is written twice"),
        ('Sensor, contacts=["NO", "NC"]', r"contacts= is a list that .* write .* a tuple"),
        ('Sensor, contacts={"NO", "NC"}', r"contacts= is a set that .* write .* a tuple"),
        ('Sensor, contacts=("NO", ["NC"])', r"is a tuple that .* write .* a tuple of text"),
        ("Breaker, poles=[2, 3]", r"poles= is a list that .* write .* a tuple"),
        (
            'Sensor, color="red"',
            "color is not an option of Bad. Hint: use an option of Bad: switching, contacts",
        ),
        (
            'Sensor, volts="24vdc"',
            "volts is a value that the part states. Hint: write volts = '24vdc'",
        ),
        (
            "Breaker, poles=Breaker",
            r"is not a value\. Hint: write text, a number, None or a connector",
        ),
    ],
)
def test_a_class_keyword_that_the_type_does_not_allow_is_a_type_error(
    line: str, message: str
) -> None:
    namespace: dict[str, object] = {}
    source = f"from ferrule.hardware.generic import Breaker, Sensor\nclass Bad({line}): ...\n"
    with pytest.raises(TypeError, match=message):
        exec(source, namespace)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            'switching = "PNP"',
            r"class Bad\(Sensor, switching='PNP'\), and remove switching = 'PNP'",
        ),
        ('contacts = ("NO", "NC")', r"class Bad\(Sensor, contacts=\('NO', 'NC'\)\)"),
        ("poles = 1", r"class Bad\(Breaker, poles=1\), and remove poles = 1 from the body"),
    ],
)
def test_a_plain_class_attribute_for_an_option_is_a_type_error(body: str, message: str) -> None:
    namespace: dict[str, object] = {}
    base = "Breaker" if body.startswith("poles") else "Sensor"
    source = f"from ferrule.hardware.generic import {base}\nclass Bad({base}):\n    {body}\n"
    with pytest.raises(TypeError, match=message):
        exec(source, namespace)


OWN_PART = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load, Return, Through

class Own({base}):
    {body}

P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Panel"):
    X1 = Own("X1"{args}
    H1 = Horn("H1", volts="24vdc")
with Sheet("S"):
    with power(P, ret=N):
        {row}
"""


@pytest.mark.parametrize(
    ("base", "name", "part", "args", "row"),
    [
        (
            "Pushbutton",
            "lamp",
            'Load("A1", Return("A2"))',
            ', contacts="NO")',
            "with wire(X1): load(X1.lamp); load(H1)",
        ),
        # An option that has no default is fixed on the class line.
        (
            "Breaker, poles=1",
            "poles",
            'Through("1", "2")',
            ")",
            "with wire(X1): load(H1)",
        ),
    ],
)
@pytest.mark.parametrize("note", ["", ": object"])
def test_a_part_in_the_body_for_an_option_goes_in_define(
    tmp_path: Path, base: str, name: str, part: str, args: str, row: str, note: str
) -> None:
    def drawing(body: str) -> Path:
        path = tmp_path / "panel.py"
        path.write_text(OWN_PART.format(base=base, body=body, args=args, row=row), "utf-8")
        return path

    said = class_mistake(ferrule.record(drawing(f"{name}{note} = {part}")))
    assert "return it from define()" in said
    assert "class Own(" not in said
    # The advice works.
    assert f'return {{**super().define(), "{name}": ...}}' in said
    body = f'def define(self): return {{**super().define(), "{name}": {part}}}'
    built = ferrule.build(ferrule.record(drawing(body)))
    assert built.findings == []


@pytest.mark.parametrize(
    ("base", "name"),
    [("Motor", "speed_switch"), ("Contactor", "single_phase")],
)
def test_a_part_in_the_body_for_an_option_that_builds_no_such_part_needs_another_name(
    base: str, name: str
) -> None:
    source = (
        f"from ferrule.hardware.generic import {base}\nfrom ferrule.parts import Contact\n"
        f"class Own({base}):\n    {{}} = Contact(no=('83', '84'))\n"
    )
    message = (
        rf"Own\.{name}: .* a row can't name a part by it\. Hint: give Contact\(.*\) another name\."
    )
    with pytest.raises(TypeError, match=message):
        exec(source.format(name), {})
    exec(source.format("extra"), {})


def test_a_part_in_the_body_for_an_option_with_no_default_needs_another_name() -> None:
    own = "class Own(Bad):\n    ports = Contact(no=('1', '2'))\n"
    source = ANNOTATED.format(body="ports: int") + "from ferrule.parts import Contact\n" + own
    with pytest.raises(TypeError, match=r"Own\.ports: .* give Contact\(.*\) another name\."):
        exec(source, {})


ANNOTATED = """\
from dataclasses import dataclass
from typing import Literal
from ferrule.hardware.generic import Sensor
@dataclass(kw_only=True)
class Bad(Sensor):
    {body}
"""


def test_an_annotation_that_restates_an_inherited_option_is_a_type_error() -> None:
    source = ANNOTATED.format(body='switching: Literal["NPN"] = "NPN"')
    with pytest.raises(
        TypeError,
        match=r"Bad\.switching: switching is an option that Bad inherits, .* "
        r"class Bad\(Sensor, switching='NPN'\), and remove switching: \.\.\. from the body",
    ):
        exec(source, {})


def test_an_annotation_that_adds_a_field_of_its_own_is_an_option() -> None:
    namespace: dict[str, Any] = {}
    exec(ANNOTATED.format(body='beam: Literal["thru", "diffuse"] = "thru"'), namespace)
    assert (
        next(f for f in dataclasses.fields(namespace["Bad"]) if f.name == "beam").default == "thru"
    )
    # A part class of the new type may narrow the field like any inherited option.
    exec("class Narrow(Bad, beam='diffuse'): ...", namespace)
    assert namespace["Narrow"]._narrowed == {"beam": ("diffuse",)}


def test_a_restated_part_option_shows_its_default_in_the_hint() -> None:
    source = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import PartOption\n"
        "from ferrule.hardware.generic import Breaker\n"
        "@dataclass(kw_only=True)\n"
        "class Bad(Breaker):\n"
        "    poles: int = {value}\n"
    )
    with pytest.raises(TypeError, match=r"class Bad\(Breaker, poles=2\), and remove poles: \.\.\."):
        exec(source.format(value="PartOption(2)"), {})
    # A PartOption with no default shows the values that the type allows.
    with pytest.raises(
        TypeError,
        match=r"write poles=1, 2 or 3 on the class line, such as class Bad\(Breaker, poles=1\), "
        r"and remove poles: \.\.\.",
    ):
        exec(source.format(value="PartOption()"), {})


MIXIN = """\
from typing import Generic, TypeVar
from ferrule.hardware.generic import Sensor
T = TypeVar("T")
class Shelved:
    shelf = None
    def __init_subclass__(cls, shelf=None, **rest):
        super().__init_subclass__(**rest)
        cls.shelf = shelf
class Stocked({bases}, shelf="B4", switching="NPN"):
    part = "STOCKED-1"
"""


@pytest.mark.parametrize(
    "bases", ["Sensor, Shelved", "Shelved, Sensor", "Sensor, Shelved, Generic[T]"]
)
def test_a_mixin_takes_its_own_class_keywords(bases: str) -> None:
    namespace: dict[str, Any] = {}
    exec(MIXIN.format(bases=bases), namespace)
    stocked = namespace["Stocked"]
    assert stocked.shelf == "B4"
    assert stocked._narrowed == {"switching": ("NPN",)}


def test_a_generic_part_class_takes_its_options_on_the_class_line() -> None:
    # Generic's __init_subclass__ is written in C, so it has no signature to read.
    namespace: dict[str, Any] = {}
    source = MIXIN.format(bases="Sensor, Shelved")
    exec(source + 'class M6(Sensor, Generic[T], switching="NPN"): ...\n', namespace)
    assert namespace["M6"]._narrowed == {"switching": ("NPN",)}


@pytest.mark.parametrize("bases", ["Sensor, Shelved", "Shelved, Sensor"])
def test_a_keyword_that_no_class_takes_is_no_option_beside_a_mixin(bases: str) -> None:
    source = MIXIN.format(bases=bases).replace('shelf="B4"', 'aisle="B4"')
    with pytest.raises(TypeError, match="aisle is not an option of Stocked"):
        exec(source, {})


def test_a_misspelled_option_beside_a_mixin_that_reads_any_keyword_is_no_option() -> None:
    source = (
        "from ferrule.hardware.generic import Sensor\n"
        "class Tagged:\n    def __init_subclass__(cls, **words): pass\n"
        'class Bad(Sensor, Tagged, switchin="NPN"): ...\n'
    )
    with pytest.raises(TypeError, match="switchin is not an option of Bad"):
        exec(source, {})


# A breaker's poles are a required PartOption, and a part class fixes them.
ONE_POLE = """\
class QO120(Breaker, poles=1):
    part = "QO120"
class TwoOrThree(Breaker, poles=(2, 3)):
    part = "TWO-OR-THREE"
"""


def test_a_required_part_option_reports_a_default_once_a_part_class_fixes_it() -> None:
    namespace: dict[str, object] = {}
    exec(f"from ferrule.hardware.generic import Breaker\n{ONE_POLE}", namespace)
    one, two = namespace["QO120"], namespace["TwoOrThree"]
    option = vars(Breaker)["poles"]
    assert isinstance(option, PartOption)
    # The generated __init__ of Breaker reads the marker as the default, so it demands nothing.
    assert option.__get__(None, Breaker) is REQUIRED
    # The part class that fixes one value has that value as its default. A choice has none.
    assert option.__get__(None, one) == 1
    assert one.poles == 1  # ty: ignore[missing-attribute]
    assert option.__get__(None, two) is REQUIRED


def test_a_part_class_that_fixes_a_required_part_option_declares_with_no_keyword(
    tmp_path: Path,
) -> None:
    text = panel('CB1 = QO120("CB1").spare("poles")', "pass").replace(
        "MAIN = ", f"{ONE_POLE}MAIN = ", 1
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    rec = next(d for d in project.devices if d.tag == "CB1")
    assert rec.options == {"poles": 1}
    assert [(a.name, b.name) for a, b in rec.parts["poles"].poles] == [("1", "2")]  # ty: ignore[missing-attribute]


@pytest.mark.parametrize(
    ("declaration", "message", "hint"),
    [
        (
            'Breaker("CB1")',
            "Breaker needs poles=, and the declaration leaves it out",
            "give poles one of 1, 2 or 3",
        ),
        (
            'TwoOrThree("CB1")',
            "TwoOrThree lets you choose poles, and the declaration leaves it out",
            "give poles one of 2 or 3",
        ),
    ],
)
def test_a_required_option_left_out_is_option_value(
    tmp_path: Path, declaration: str, message: str, hint: str
) -> None:
    text = panel(f"CB1 = {declaration}", "pass").replace("MAIN = ", f"{ONE_POLE}MAIN = ", 1)
    found = record_error(tmp_path, text)
    assert (found.code, found.message, found.hint) == ("option-value", message, hint)


def test_the_return_of_a_power_load_goes_with_the_row() -> None:
    sensor = {
        "power": Load(Supply("BN"), Return("BU")),
        "contact": Contact(no=("BN", "BK")),
    }
    pins = {"BN": Supply("BN"), "BU": Return("BU"), "BK": Contact(no=("BN", "BK")).pins[1]}
    assert lone_returns(sensor, pins) == ("BU",)
    # An NPN output holds BU, so a row through it brings BU itself.
    npn = {"power": sensor["power"], "contact": Contact(no=("BU", "BK"))}
    assert lone_returns(npn, pins) == ()
    # A coil's A1 is no Supply pin, so its A2 stays with the coil.
    coil = {"coil": Load("A1", Return("A2")), "contact": Contact(no=("13", "14"))}
    coil_pins = {p.name: p for part in coil.values() for p in part.pins}
    assert lone_returns(coil, coil_pins) == ()


def test_a_module_of_part_classes_with_class_keywords_type_checks() -> None:
    if importlib.util.find_spec("ty") is None:
        pytest.skip("ty is a dev dependency")
    module = Path(typed_parts.__file__)
    checked = subprocess.run(
        [sys.executable, "-m", "ty", "check", "--project", str(module.parents[1]), str(module)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "ty: ignore" not in module.read_text(encoding="utf-8")


def test_the_module_narrows_what_its_class_lines_say() -> None:
    narrowed = {
        cls.__name__: dict(cls._narrowed)
        for cls in (
            typed_parts.PnpNoSensor,
            typed_parts.SelectableSensor,
            typed_parts.OnePole,
            typed_parts.TwoOrThreePoles,
            typed_parts.VoltsTransmitter,
            typed_parts.SelectableTransmitter,
        )
    }
    assert narrowed == {
        "PnpNoSensor": {"switching": ("PNP",), "contacts": ("NO",)},
        "SelectableSensor": {"contacts": ("NO", "NC")},
        "OnePole": {"poles": (1,)},
        "TwoOrThreePoles": {"poles": (2, 3)},
        "VoltsTransmitter": {"signal": ("0..10vdc",)},
        "SelectableTransmitter": {"signal": ("4..20ma", "0..10vdc")},
    }
