"""A sensor's connector, and the cordset and extensions mounted on it.

`class CylSwitch(Sensor, connector=M8_3)` gives the sensor a plug face
whose pins carry the connector's numbers. A `Cordset` for the same
connector mounts on it with no tag, takes the sensor's tag, and brings the
flying leads that the panel wires land on. An `Extension` goes between
them. Pins pair by number at each joint.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from pathlib import Path

import pytest
from refused import refused
from test_build import build_all, caret_text
from test_strips import wires

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.device import REQUIRED, Device
from ferrule.grid.layers import AtSlot, layers
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.hardware.generic import M8_3, M8_4, M12_4
from ferrule.parts import Connector
from ferrule.style import STYLE, LabelStyle

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Connector, Pin
class CylSwitch(Sensor, switching="PNP", connector=M8_3):
    part = "CPS9Q-AP-F"
class M8Cord(Cordset, connector=M8_3):
    part = "CD08-0A-020-A1"
class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class DualProx(Sensor, contacts="NO NC", connector=M12_4):
    part = "DUAL18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12-4"
class M12Cord3(Cordset, connector=M12_4):
    part = "CD12-3"
    colors = {1: "BN", 3: "BU", 4: "BK"}
class M12Ext(Extension, connector=M12_4):
    part = "EXT12"
class M8Ext(Extension, connector=M8_3):
    part = "EXT8"
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
"""


def drawing(
    sensor: str, rows: str = "    with power(P, ret=N):\n        with wire(LS1): load(R1)\n"
) -> str:
    """Return a drawing with *sensor* declared in Main and *rows* on sheet S."""
    return HEAD + f"    {sensor}\n" + 'with Sheet("S"):\n' + rows


def problems(built: BuiltProject) -> list[tuple[str, str, str]]:
    return [(f.code, f.level, f.frames[0].label) for f in built.findings]


def test_a_wrong_number_of_a_connector_reaches_no_page_and_no_message(tmp_path: Path) -> None:
    # The cordset has three leads, so one of the sensor's four pins has no lead.
    odd = """\
from ferrule.parts import Attach
class Odd(Sensor, contacts="NO NC", connector=M12_4):
    def define(self):
        pins = ("BN", "WH", "BU", "BK")
        cord = Attach(*pins, kind="connector", plug=True, numbers=("1", "2", "3", "3"))
        return super().define() | {"cord": cord}
"""
    rows = (
        "    with power(P, ret=N):\n        with wire(LS1.contact[1]): load(R1)\n"
        "        with wire(LS1.contact[2].nc): load(R2)\n"
    )
    text = drawing('R2 = ControlRelay("R2").spare("contact")', rows).replace(
        "MAIN = Location", f"{odd}MAIN = Location"
    )
    text = text.replace("with Sheet(", '    LS1 = Odd("LS1").mount(M12Cord3())\nwith Sheet(')
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings if f.level == "error"] == [
        ("attach-numbers", "3 stands twice or more")
    ]
    (sensor,) = [d for d in built.devices if d.type == "Odd"]
    assert sensor.numbers == {}


# ── Connectors ────────────────────────────────────────────────────────


def test_the_connectors_follow_the_cordset_sheets() -> None:
    # AutomationDirect m12sensorcbl.pdf p3 and m8sensorcbl.pdf p3: the pin of each color.
    assert M12_4.pins == {"1": "BN", "2": "WH", "3": "BU", "4": "BK"}
    assert M8_3.pins == {"1": "BN", "3": "BU", "4": "BK"}
    assert M8_4.pins == {"1": "BN", "2": "WH", "3": "BU", "4": "BK"}


@pytest.mark.parametrize(
    ("pins", "message"),
    [
        ({}, "give each pin and its color"),
        ({1: "BN", "1": "BU"}, "pin 1 is written twice"),
        ({1: "BN", 2: "BN"}, "two pins have one color"),
        ({1: ""}, "pin 1 has the color ''"),
        ({True: "BN"}, "True is not a pin number"),
    ],
)
def test_a_connector_refuses_a_table_it_cannot_read(pins: dict, message: str) -> None:
    with pytest.raises(TypeError, match=message):
        Connector("M", pins)


def test_a_user_defines_a_connector_with_the_same_constructor() -> None:
    m12_5 = Connector("M12_5", {1: "BN", 2: "WH", 3: "BU", 4: "BK", 5: "GY"})
    assert m12_5 == Connector("M12_5", {1: "BN", 2: "WH", 3: "BU", 4: "BK", 5: "GY"})
    assert m12_5 != M12_4
    assert repr(m12_5) == "M12_5"


# ── A sensor on a cordset ─────────────────────────────────────────────


def test_a_fitted_cordset_carries_the_wires_and_has_a_bom_line(tmp_path: Path) -> None:
    _, built = build_all(
        tmp_path, drawing('LS1 = CylSwitch("LS1", "Clamp closed").mount(M8Cord())')
    )
    assert built.findings == []
    assert package(built).findings == ()
    assert {w[:2] for w in wires(built)} == {
        ("P", "LS1:BN"),
        ("LS1:BK", "R1:A1"),
        ("N", "R1:A2"),
        ("N", "LS1:BU"),
    }
    lines = bom(built)
    assert ("CPS9Q-AP-F", "Sensor", "", "", "1", "LS1") in lines
    assert ("CD08-0A-020-A1", "Cordset", "", "", "1", "LS1") in lines
    (sensor,) = [d for d in built.devices if d.tag == "LS1"]
    assert [(d.tag, d.type) for d in sensor.fitted] == [("LS1", "M8Cord")]
    assert sensor.numbers == {"BN": "1", "BU": "3", "BK": "4"}


def test_a_generic_sensor_takes_a_connector_in_the_drawing(tmp_path: Path) -> None:
    text = drawing('LS1 = Sensor("LS1", connector=M12_4).mount(Cordset(connector=M12_4))')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert {w[:2] for w in wires(built)} >= {("P", "LS1:BN"), ("LS1:BK", "R1:A1")}


def test_a_sensor_with_no_cordset_is_a_warning_and_its_rows_land_on_its_pins(
    tmp_path: Path,
) -> None:
    path, built = build_all(tmp_path, drawing('LS1 = Sensor("LS1", connector=M12_4)'))
    assert problems(built) == [
        (
            "cordset-missing",
            "warning",
            "LS1 has connector M12_4, and no cordset is mounted on it",
        )
    ]
    (found,) = built.findings
    assert found.where.file == str(path)
    assert caret_text(found) == '"LS1"'
    assert "mount a Cordset for M12_4" in found.hint
    assert {w[:2] for w in wires(built)} >= {("P", "LS1:BN"), ("LS1:BK", "R1:A1")}


def test_a_sensor_with_no_connector_has_a_pigtail(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, drawing('LS1 = Sensor("LS1")'))
    assert built.findings == []
    (sensor,) = [d for d in built.devices if d.tag == "LS1"]
    assert sensor.numbers == {}


def test_a_cordset_for_another_connector_is_an_error(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, drawing('LS1 = CylSwitch("LS1").mount(M12Cord())'))
    assert problems(built) == [
        (
            "connector-mismatch",
            "error",
            "LS1 has connector M8_3, and LS1's M12Cord takes M12_4",
        )
    ]
    (found,) = built.findings
    assert caret_text(found) == "M12Cord()"
    assert found.hint == "mount a piece for M8_3, or correct connector= on one of them"


def test_a_lead_that_the_cordset_lacks_is_an_error(tmp_path: Path) -> None:
    # The 3-wire cordset has no lead on pin 2, and the NC output of the sensor is on WH.
    text = drawing(
        'LS1 = DualProx("LS1").mount(M12Cord3()).spare("BK")',
        "    with power(P, ret=N):\n        with wire(LS1.contact[2].nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == [
        ("cordset-pin", "error", "LS1:WH needs a lead on pin 2, and LS1's M12Cord3 has none")
    ]
    assert built.findings[0].hint == "mount a cordset with a lead on pin 2, or leave WH unused"


def test_a_lead_that_the_connector_lacks_is_an_error(tmp_path: Path) -> None:
    # M8_3 has no pin 2, so the second output of a sensor on it has no way out.
    text = HEAD.replace(
        "class M12Cord(",
        'class Dual8(Sensor, contacts="NO NC", connector=M8_3):\n    pass\nclass M12Cord(',
    )
    text += '    LS1 = Dual8("LS1").mount(M8Cord()).spare("BK")\n'
    text += 'with Sheet("S"):\n    with power(P, ret=N):\n        with wire(LS1.contact[2].nc): load(R1)\n'
    _, built = build_all(tmp_path, text)
    assert problems(built) == [("cordset-pin", "error", "LS1:WH has no pin on the M8_3 connector")]


def test_a_lead_with_no_sensor_pin_is_spare(tmp_path: Path) -> None:
    # A 3-wire sensor on a 4-wire cordset leaves the WH lead on pin 2 empty.
    text = drawing('LS1 = Sensor("LS1", connector=M12_4).mount(M12Cord())')
    _, built = build_all(tmp_path, text)
    assert built.findings == []


def test_a_cordset_may_give_a_lead_its_own_color(tmp_path: Path) -> None:
    # A 5-pin cordset whose sheet puts GN/YE on pin 5. The sensor's lead on pin 5 is GY, and
    # the panel wire lands on the cordset's GNYE lead.
    text = HEAD.replace(
        "MAIN = ",
        'M12_5 = Connector("M12_5", {1: "BN", 2: "WH", 3: "BU", 4: "BK", 5: "GY"})\n'
        "class Five(Sensor, connector=M12_5):\n"
        "    gy = Pin('GY')\n"
        "class Cord5(Cordset, connector=M12_5):\n"
        '    colors = {1: "BN", 2: "WH", 3: "BU", 4: "BK", 5: "GNYE"}\n'
        "MAIN = ",
    )
    text += '    LS1 = Five("LS1").mount(Cord5())\n'
    text += 'with Sheet("S"):\n    with power(P, ret=N):\n        with wire(LS1): load(R1)\n'
    text += "    LS1.pin('GY', N)\n"
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert ("N", "LS1:GNYE") in {w[:2] for w in wires(built)}


def test_colors_on_a_pin_that_the_connector_lacks_stop_the_class() -> None:
    from ferrule.hardware.generic import Cordset

    with pytest.raises(TypeError, match="M8_3 has no pin 2"):

        class Bad(Cordset, connector=M8_3):  # pyright: ignore[reportUnusedClass]
            colors = {1: "BN", 2: "WH"}


@dataclass(kw_only=True)
class Socket(Device):
    """A type of a shop's own with a required connector. `make lint` type-checks this module."""

    connector: Connector = REQUIRED


def test_a_type_of_your_own_marks_its_connector_required() -> None:
    (option,) = [f for f in fields(Socket) if f.name == "connector"]
    assert option.default is REQUIRED


def test_a_connector_on_a_type_whose_hints_do_not_evaluate_is_still_checked(
    tmp_path: Path,
) -> None:
    # Missing is never imported, so the type's hints do not evaluate. The check reads the
    # text of the annotation of `connector` instead.
    text = (
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "@dataclass(kw_only=True)\n"
        "class Odd(Sensor):\n"
        "    extra: Missing | None = None\n"
        'with Location("Main"):\n'
        '    LS1 = Odd("LS1", connector="M12")\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    found = refused(ferrule.record(path))
    assert (found.code, found.frames[0].label) == (
        "option-value",
        "connector='M12' is not a connector",
    )


def test_a_hint_that_evaluates_only_after_a_later_class_is_still_checked(tmp_path: Path) -> None:
    # The class line of Large reads the hints before Later exists. The declaration reads them again.
    text = (
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "from typing import Literal\n"
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "@dataclass(kw_only=True)\n"
        "class Odd(Sensor):\n"
        '    size: Literal["S", "L"] = "S"\n'
        '    tone: Literal["low", "high"] = "low"\n'
        "    extra: Later | None = None\n"
        'class Large(Odd, size="L"): ...\n'
        "class Later: ...\n"
        'with Location("Main"):\n'
        '    LS1 = Large("LS1", tone="loud")\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    found = refused(ferrule.record(path))
    assert (found.code, found.where.line) == ("option-value", 14)


@pytest.mark.parametrize(
    ("sensor", "label", "caret"),
    [
        (
            'LS1 = Sensor("LS1", connector=M12_4).mount(Cordset())',
            "Cordset needs connector=, and the declaration leaves it out",
            "Cordset()",
        ),
        (
            'LS1 = Sensor("LS1", connector="M12").mount(Cordset(connector=M12_4))',
            "connector='M12' is not a connector",
            'connector="M12"',
        ),
        (
            'LS1 = Sensor("LS1", connector=M12_4).mount(Cordset(connector=None))',
            "connector=None is not a connector",
            "connector=None",
        ),
    ],
)
def test_a_connector_that_is_left_out_or_not_a_connector_is_a_finding(
    tmp_path: Path, sensor: str, label: str, caret: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(sensor), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert (found.code, found.frames[0].label) == ("option-value", label)
    assert caret_text(found) == caret


# ── Extensions and cordsets ───────────────────────────────────────────


def test_a_chain_of_an_extension_and_a_cordset_carries_the_wires(tmp_path: Path) -> None:
    text = drawing('LS1 = Prox18("LS1", "Part present").mount([M12Ext(), M12Cord()])')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert package(built).findings == ()
    assert {w[:2] for w in wires(built)} >= {("P", "LS1:BN"), ("LS1:BK", "R1:A1"), ("N", "LS1:BU")}
    lines = bom(built)
    assert ("EXT12", "Extension", "", "", "1", "LS1") in lines
    assert ("CD12-4", "Cordset", "", "", "1", "LS1") in lines
    (sensor,) = [d for d in built.devices if d.tag == "LS1"]
    assert sensor.numbers["BK"] == "4"


def test_a_joint_of_two_connectors_in_a_chain_is_an_error(tmp_path: Path) -> None:
    text = drawing('LS1 = Prox18("LS1").mount([M12Ext(), M8Cord()])')
    _, built = build_all(tmp_path, text)
    assert problems(built) == [
        (
            "connector-mismatch",
            "error",
            "LS1's M12Ext has connector M12_4, and LS1's M8Cord takes M8_3",
        )
    ]
    assert caret_text(built.findings[0]) == "M8Cord()"


def test_a_three_wire_cordset_after_an_extension_builds_clean(tmp_path: Path) -> None:
    # Pin 2 of the extension has neither a sensor lead nor a cordset lead on it.
    text = drawing('LS1 = Prox18("LS1").mount([M12Ext(), M12Cord3()])')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert ("LS1:BK", "R1:A1") in {w[:2] for w in wires(built)}


def test_a_lead_that_the_end_of_a_chain_lacks_is_an_error(tmp_path: Path) -> None:
    text = drawing(
        'LS1 = DualProx("LS1").mount([M12Ext(), M12Cord3()]).spare("BK")',
        "    with power(P, ret=N):\n        with wire(LS1.contact[2].nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    # The row names WH, so the finding names WH, though the wire lands on pin 2 of M12Ext.
    assert problems(built) == [
        ("cordset-pin", "error", "LS1:WH needs a lead on pin 2, and LS1's M12Cord3 has none")
    ]
    assert built.findings[0].hint == "mount a cordset with a lead on pin 2, or leave WH unused"


def test_a_chain_with_no_flying_leads_is_a_warning(tmp_path: Path) -> None:
    text = drawing('LS1 = Prox18("LS1").mount(M12Ext())')
    _, built = build_all(tmp_path, text)
    codes = [(f.code, f.level) for f in built.findings]
    assert codes == [("cordset-missing", "warning")]
    (found,) = [f for f in built.findings if f.code == "cordset-missing"]
    assert found.frames[0].label == "LS1 ends in LS1's M12Ext, which has no flying leads"


# ── Sensor outputs that meet ──────────────────────────────────────────


def test_two_sensor_outputs_that_meet_are_an_error(tmp_path: Path) -> None:
    text = drawing(
        'LS1 = Sensor("LS1")\n    LS2 = Sensor("LS2")\n    TB1 = Strip("TB1", T=Terminals(4))',
        "    with power(P, ret=N):\n"
        "        with wire(LS1): feed(TB1[1])\n"
        "        with wire(LS2): feed(TB1[1])\n"
        "    with power(TB1[1], ret=N): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert "rows-joined" in {f.code for f in built.errors}
    assert "paths-meet" not in {f.code for f in built.findings}


def test_a_sensor_output_that_meets_a_contact_is_a_warning(tmp_path: Path) -> None:
    # Only two transistor outputs that meet are the error. A contact beside one stays allowed.
    text = drawing(
        'LS1 = Sensor("LS1")\n    PB1 = LimitSwitch("PB1")\n    TB1 = Strip("TB1", T=Terminals(4))',
        "    with power(P, ret=N):\n"
        "        with wire(LS1): feed(TB1[1])\n"
        "        with wire(PB1.no): feed(TB1[1])\n"
        "    with power(TB1[1], ret=N): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    codes = {(f.code, f.level) for f in built.findings}
    assert ("paths-meet", "warning") in codes
    assert "rows-joined" not in {code for code, _ in codes}


def test_two_sensors_in_an_or_are_an_error(tmp_path: Path) -> None:
    text = drawing(
        'LS1 = Sensor("LS1")\n    LS2 = Sensor("LS2")',
        "    with power(P, ret=N):\n        with wire(Or(LS1, LS2)): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert [f.message for f in built.errors] == [
        "LS1.contact[1] and LS2.contact[1] are solid-state outputs, and this Or would join them "
        "in parallel."
    ]


# ── Pin labels ────────────────────────────────────────────────────────


LEADS: dict[str, LabelStyle] = {
    "color": LabelStyle(leads="color"),
    "pin": LabelStyle(leads="pin"),
    "both": LabelStyle(leads="both"),
}

# A cordset whose sheet gives other colors, one of them the sensor's BK on another pin.
OTHER = '\nclass OtherCord(Cordset, connector=M12_4):\n    colors = {1: "RD", 2: "WH", 3: "BK", 4: "OG"}'

# The pins of LS1 that the page prints: BN, and BK into R1 on the row, and BU on the stub
# to N. Each prints as the lead of the cordset that it sits on.
PRINTED = {
    ("M12Cord", "color"): {"BN", "BK", "BU"},
    ("M12Cord", "pin"): {"1", "4", "3"},
    ("M12Cord", "both"): {"1 BN", "4 BK", "3 BU"},
    ("OtherCord", "color"): {"RD", "OG", "BK"},
    ("OtherCord", "pin"): {"1", "4", "3"},
    ("OtherCord", "both"): {"1 RD", "4 OG", "3 BK"},
}


@pytest.mark.parametrize(("cord", "setting"), PRINTED)
def test_the_style_says_how_a_lead_on_a_connector_prints(
    tmp_path: Path, cord: str, setting: str
) -> None:
    text = drawing(f'LS1 = Prox18("LS1").mount({cord}())').replace("MAIN = ", f"{OTHER}\nMAIN = ")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    style = replace(STYLE, labels=LEADS[setting])
    (sheet,) = [s for s in built.sheets if s.blocks]
    grid = composed(built, sheet, style)
    index = next(i for i, g in enumerate(grid.glyphs) if g.device == "LS1")
    texts = {
        e.text
        for e in layers(grid, built, style)
        if e.layer == "pins" and isinstance(e.at, AtSlot) and e.at.glyph == index and e.text
    }
    assert texts == PRINTED[cord, setting]
    # The wire list prints the color of the lead with every setting.
    blue = "BK" if cord == "OtherCord" else "BU"
    assert ("N", f"LS1:{blue}") in {w[:2] for w in wires(built)}
