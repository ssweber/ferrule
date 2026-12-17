"""The type catalog in ferrule.hardware, and what `from ferrule import *` imports."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest
from test_volts import build as volts_build
from test_volts import mismatches, panel, three_phase

import ferrule
import ferrule.hardware
from ferrule import Device
from ferrule.built import BuiltDevice
from ferrule.hardware.generic import Contactor
from ferrule.quantities import Tolerance, Voltage, tolerance_of

FOLDER = Path(ferrule.hardware.__file__).parent
TUMBLER = FOLDER.parents[2] / "examples" / "tumbler" / "tumbler.py"
FILES = sorted(FOLDER.rglob("*.py"))
CATALOG = [p for p in FILES if p.name != "__init__.py"]


def module_name(path: Path) -> str:
    parts = path.relative_to(FOLDER).with_suffix("").parts
    return ".".join(("ferrule", "hardware", *parts))


def private_imports(path: Path) -> list[tuple[int, str]]:
    """Return each import of ferrule in *path* that a type catalog module may not make.

    A module may import a name that `ferrule.__all__` lists, and anything from
    the type catalog itself by absolute name, such as a generic type to subclass. Each entry is
    (line, what the statement imports).
    """
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "ferrule" and not in_catalog(alias.name):
                    found.append((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                found.append((node.lineno, f"from {'.' * node.level}{module} import"))
            elif module == "ferrule":
                for alias in node.names:
                    if alias.name not in ferrule.__all__:
                        found.append((node.lineno, f"from ferrule import {alias.name}"))
            elif module.split(".")[0] == "ferrule" and not in_catalog(module):
                found.append((node.lineno, f"from {module} import"))
    return found


def in_catalog(module: str) -> bool:
    return module == "ferrule.hardware" or module.startswith("ferrule.hardware.")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_a_catalog_module_imports_only_what_ferrule_exports(path: Path) -> None:
    # A shipped type can do only what a type in a shop's own file can do.
    assert private_imports(path) == [], f"{path.name} imports what ferrule.__all__ does not list"


def test_the_import_check_finds_a_private_import(tmp_path: Path) -> None:
    path = tmp_path / "shop.py"
    path.write_text(
        "from ferrule import Device, Load, Ref\n"
        "from ferrule.parts import Pin\n"
        "import ferrule.device\n"
        "from . import generic\n"
        "from ferrule.hardware.generic import Contactor\n"
        "import ferrule.hardware.automationdirect\n"
        "from ferrule.hardwarex import Thing\n",
        encoding="utf-8",
    )
    assert private_imports(path) == [
        (1, "from ferrule import Ref"),
        (2, "from ferrule.parts import"),
        (3, "import ferrule.device"),
        (4, "from . import"),
        (7, "from ferrule.hardwarex import"),
    ]


def test_the_star_import_brings_no_device_type() -> None:
    names: dict[str, object] = {}
    exec("from ferrule import *", names)
    types = [n for n, v in names.items() if isinstance(v, type) and issubclass(v, Device)]
    assert types == ["Device"]


def test_each_catalog_module_lists_the_types_it_defines() -> None:
    listed: dict[str, str] = {}
    for path in CATALOG:
        module = importlib.import_module(module_name(path))
        defined = {
            name
            for name, value in vars(module).items()
            if isinstance(value, type)
            and issubclass(value, Device)
            and value.__module__ == module.__name__
            # A private base, such as the one that Pushbutton and EStop share, is no type
            # that a drawing declares (decisions #226).
            and not name.startswith("_")
        }
        # A module may also list the connectors that it ships, such as M12_4 (decisions #224).
        connectors = {
            name for name in module.__all__ if isinstance(getattr(module, name), ferrule.Connector)
        }
        assert set(module.__all__) - connectors == defined, module.__name__
        for name in defined:
            assert name not in listed, f"{name} is in {listed.get(name)} and {module.__name__}"
            listed[name] = module.__name__
    assert listed["C0_10DD2E_D"] == "ferrule.hardware.automationdirect"
    assert listed["PlcModule"] == "ferrule.hardware.generic"
    assert listed["Contactor"] == "ferrule.hardware.generic"


# The labels of each part of the generic types that carry standard markings (decisions #213 to
# #215), and of each pin that is in no part, such as an earth, by the tag that GENERICS declares.
STANDARD = {
    "CB1": {"poles": ("1", "2", "3", "4", "5", "6")},
    "FU1": {"path": ("1", "2")},
    "R1": {"coil": ("A1", "A2"), "contact": ("13", "14")},
    "LS1": {"contact": ("13", "14")},
    "TS1": {"contact": ("11", "12")},
    "TH1": {"junction": ("+", "-")},
    "HMI1": {"power": ("+", "-"), "ethernet": ("ETH",), "": ("FG",)},
    "MTR1": {"windings": ("T1", "T2", "T3"), "": ("PE",)},
    "PS1": {"input": ("L", "N"), "pos": ("+",), "neg": ("-",), "": ("PE",)},
    "PS3": {"input": ("L1", "L2", "L3"), "pos": ("+",), "neg": ("-",), "": ("PE",)},
    "T1": {"primary": ("H1", "H2"), "x1": ("X1",), "x2": ("X2",)},
}
GENERICS = """\
from ferrule import *
from ferrule.hardware.generic import (
    HMI, Breaker, ControlRelay, Fuse, LimitSwitch, Motor, PowerSupply, TempSwitch, Thermocouple,
    Transformer
)
PE = Rail("PE", earth=True)
with Location("Main"):
    CB1 = Breaker("CB1", poles=3).unused()
    FU1 = Fuse("FU1").unused()
    R1 = ControlRelay("R1").unused()
    LS1 = LimitSwitch("LS1").unused()
    TS1 = TempSwitch("TS1").unused()
    TH1 = Thermocouple("TH1").unused()
    HMI1 = HMI("HMI1").unused()
    MTR1 = Motor("MTR1").unused("windings").pin(Earth, PE)
    PS1 = PowerSupply("PS1").unused("input", "pos", "neg").pin(Earth, PE)
    PS3 = PowerSupply("PS3", volts_in="480vac", volts_out="24vdc", phases=3).unused(
        "input", "pos", "neg"
    ).pin(Earth, PE)
    T1 = Transformer("T1", primary="480vac", secondary="24vac").unused()
"""
# The labels that the Tumbler PDF prints for the devices of its stand-in classes, and the
# tag in GENERICS of the generic type that each stand-in relabels.
TUMBLER_PRINTS = {
    "CB1": ("CB1", {"poles": ("1L1", "2T1", "3L2", "4T2", "5L3", "6T3")}),
    "FU1": ("FU1", {"path": ("1L1", "2T1")}),
    "R4": ("R1", {"coil": ("A1", "A2"), "contact": ("1", "2")}),
    "LS1": ("LS1", {"contact": ("1", "2")}),
    "TS1": ("TS1", {"contact": ("1", "2")}),
    "TH1": ("TH1", {"junction": ("1", "2")}),
    "HMI1": ("HMI1", {"power": ("1", "2"), "ethernet": ("ETH",), "": ("3",)}),
    "MTR1": ("MTR1", {"windings": ("U", "V", "W"), "": ("E",)}),
}


@pytest.fixture(scope="module")
def generics(tmp_path_factory: pytest.TempPathFactory) -> dict[str, BuiltDevice]:
    path = tmp_path_factory.mktemp("generics") / "panel.py"
    path.write_text(GENERICS, encoding="utf-8")
    return {d.tag: d for d in ferrule.build(ferrule.record(path)).devices}


def labels(device: BuiltDevice) -> dict[str, tuple[str, ...]]:
    """Return the pins of each part of *device*, and under "" the pins that are in no part."""
    found = {part.name: part.pins for part in device.parts}
    loose = tuple(pin for pin in device.points if not any(pin in p for p in found.values()))
    return found | ({"": loose} if loose else {})


@pytest.mark.parametrize("tag", STANDARD)
def test_a_generic_type_carries_the_standard_markings(
    generics: dict[str, BuiltDevice], tag: str
) -> None:
    assert labels(generics[tag]) == STANDARD[tag]


def test_only_the_labels_of_a_standard_are_confirmed(tmp_path: Path) -> None:
    # No source in the repo shows the labels that Sam chose: those of Breaker, Fuse, the
    # single-phase supply and Transformer, and the earth of Motor. None shows those of HMI and
    # Thermocouple either, which follow maker practice. The Tumbler PDF prints L1, L2 and L3 on
    # its three-phase supply.
    path = tmp_path / "panel.py"
    path.write_text(GENERICS, encoding="utf-8")
    project = ferrule.record(path)
    unconfirmed = {
        tag: sorted(n for n, p in project.device(tag).pins.items() if not p.confirmed)
        for tag in STANDARD
    }
    assert unconfirmed == {
        "CB1": ["1", "2", "3", "4", "5", "6"],
        "FU1": ["1", "2"],
        "R1": [],
        "LS1": [],
        "TS1": [],
        "TH1": ["+", "-"],
        "HMI1": ["+", "-", "ETH", "FG"],
        "MTR1": ["PE"],
        "PS1": ["L", "N", "PE"],
        "PS3": ["PE"],
        "T1": ["H1", "H2", "X1", "X2"],
    }


@pytest.fixture(scope="module")
def tumbler() -> dict[str, BuiltDevice]:
    built = ferrule.build(ferrule.record(TUMBLER), lock=Path("no-such-folder") / "ferrule.lock")
    return {d.tag: d for d in built.devices}


@pytest.mark.parametrize("tag", TUMBLER_PRINTS)
def test_a_stand_in_of_tumbler_changes_only_the_labels_of_its_type(
    generics: dict[str, BuiltDevice], tumbler: dict[str, BuiltDevice], tag: str
) -> None:
    device = tumbler[tag]
    generic_tag, printed = TUMBLER_PRINTS[tag]
    generic = generics[generic_tag]
    assert labels(device) == printed
    assert [(p.name, p.role, p.symbol) for p in device.parts] == [
        (p.name, p.role, p.symbol) for p in generic.parts
    ]
    assert (device.drawn_as, device.moves) == (generic.drawn_as, generic.moves)


# The labels that the Tumbler PDF prints on PWS1 and T1, sheet 2, whose part classes list them.
PART_CLASS_PRINTS = {
    "PWS1": {"input": ("L1", "L2", "L3"), "pos": ("+",), "neg": ("-",), "": ("PE",)},
    "T1": {
        "primary": ("480v-3", "H1"),
        "x1": ("X1-1",),
        "x2": ("24v-3",),
        "": ("240v-7", "2", "115v-4"),
    },
}


@pytest.mark.parametrize("tag", PART_CLASS_PRINTS)
def test_a_part_class_of_tumbler_prints_the_labels_of_the_pdf(
    tumbler: dict[str, BuiltDevice], tag: str
) -> None:
    assert labels(tumbler[tag]) == PART_CLASS_PRINTS[tag]


def built_text(tmp_path: Path, text: str) -> ferrule.BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


@pytest.mark.parametrize(
    ("primary", "secondary", "printed"),
    [
        ("480vac", "24vac", {"primary": ("480v-3", "H1"), "x1": ("X1-1",), "x2": ("24v-3",)}),
        ("240vac", "115vac", {"primary": ("240v-7", "H1"), "x1": ("X1-1",), "x2": ("115v-4",)}),
        ("208vac", "24vac", {"primary": ("2", "H1"), "x1": ("X1-1",), "x2": ("24v-3",)}),
        # The sheet's rows give each tap several voltages, and the title says 120 and 25 V.
        ("460vac", "120vac", {"primary": ("480v-3", "H1"), "x1": ("X1-1",), "x2": ("115v-4",)}),
        ("220vac", "25vac", {"primary": ("240v-7", "H1"), "x1": ("X1-1",), "x2": ("24v-3",)}),
        ("200vac", "23vac", {"primary": ("2", "H1"), "x1": ("X1-1",), "x2": ("24v-3",)}),
    ],
)
def test_a_part_class_with_taps_lands_each_voltage_on_its_tap(
    tmp_path: Path, primary: str, secondary: str, printed: dict[str, tuple[str, ...]]
) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.automationdirect import PH50MLI\n"
        'with Location("Main"):\n'
        f'    T1 = PH50MLI("T1", primary="{primary}", secondary="{secondary}").unused()\n'
    )
    (device,) = built_text(tmp_path, text).devices
    used = {pin for pins in printed.values() for pin in pins}
    spare = ("240v-7", "480v-3", "H1", "X1-1", "2", "24v-3", "115v-4")
    assert labels(device) == printed | {"": tuple(p for p in spare if p not in used)}


DUAL_PRIMARY = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Tap, Transformer


class DualPrimary(Transformer):
    primaries = {
        240: Tap("H1", "H4", links=[("H1", "H3"), ("H2", "H4")]),
        480: Tap("H1", "H4", links=[("H2", "H3")]),
    }


L1, L2 = Rail("L1"), Rail("L2")
with Location("Main"):
    T1 = DualPrimary("T1", primary="240vac", secondary="24vac")
    T2 = DualPrimary("T2", primary="480vac", secondary="24vac")
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
with Sheet("S"):
    with power(L1, L2):
        load(T1)
        load(T2)
    with power(T1.x1, ret=T1.x2):
        load(R1)
    with power(T2.x1, ret=T2.x2):
        load(R2)
"""


def test_the_links_of_a_tap_are_jumpers_that_the_shop_fits(tmp_path: Path) -> None:
    built = built_text(tmp_path, DUAL_PRIMARY)
    assert built.findings == []
    on = {str(pin): str(point.id) for point in built.points for pin in point.pins}
    # At 240 V, H1 and H3 are on L1, and H2 and H4 are on L2.
    assert [on[f"T1:{p}"] for p in ("H1", "H3", "H4", "H2")] == ["L1", "L1", "L2", "L2"]
    # At 480 V, the link puts the windings in series through H2 and H3, on a point of their own.
    assert on["T2:H2"] == on["T2:H3"] == "T2:H2"
    # Each link is a jumper wire with a number, so the wire list tells the shop to fit it.
    jumpers = sorted(
        (str(w.start), str(w.end), w.number != "") for w in built.wires if w.kind == "jumper"
    )
    assert jumpers == [
        ("T1:H1", "T1:H3", True),
        ("T1:H2", "T1:H4", True),
        ("T2:H2", "T2:H3", True),
    ]


@pytest.mark.parametrize(
    ("primary", "jumpers"),
    [
        ("480vac", [("T1:H2", "T1:H3")]),
        ("240vac", [("T1:H1", "T1:H3"), ("T1:H2", "T1:H4")]),
    ],
)
def test_a_transformer_with_tap_jumpers_may_be_declared_unused(
    tmp_path: Path, primary: str, jumpers: list[tuple[str, str]]
) -> None:
    # The type adds the jumpers, so the drawing can't remove them, and `.unused()` is clean.
    # The jumpers are still numbered and listed, because the shop fits them anyway.
    head = DUAL_PRIMARY.split("\n\nL1, L2")[0]
    text = (
        f"{head}\n\n"
        'with Location("Main"):\n'
        f'    T1 = DualPrimary("T1", primary="{primary}", secondary="24vac").unused()\n'
    )
    built = built_text(tmp_path, text)
    assert built.findings == []
    listed = sorted(
        (str(w.start), str(w.end)) for w in built.wires if w.kind == "jumper" and w.number
    )
    assert listed == jumpers


def test_a_starter_with_its_single_phase_jumper_may_be_declared_unused(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import Contactor, Overload\n"
        'with Location("Main"):\n'
        '    OL1 = Overload("OL1").unused()\n'
        '    C1 = Contactor("C1", single_phase=True).mount(OL1).unused()\n'
    )
    built = built_text(tmp_path, text)
    assert built.findings == []
    listed = [(str(w.start), str(w.end)) for w in built.wires if w.kind == "jumper" and w.number]
    assert listed == [("OL1:4T2", "C1:5L3")]


def test_a_pin_of_a_tap_keeps_its_flags_when_the_tap_is_spare(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import Tap, Transformer\n"
        "class Taps(Transformer):\n"
        '    primaries = {240: Tap("H1", Pin("H3", confirmed=False)), 480: Tap("H1", "H2")}\n'
        'with Location("Main"):\n'
        '    T1 = Taps("T1", primary="480vac", secondary="24vac").unused()\n'
        '    T2 = Taps("T2", primary="240vac", secondary="24vac").unused()\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    spare, used = project.device("T1").pins["H3"], project.device("T2").pins["H3"]
    assert (spare.spare, spare.confirmed) == (True, False)
    assert (used.spare, used.confirmed) == (False, False)


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ('primary="24vdc"', "primary='24vdc' is not one AC voltage"),
        ('primary="100..240vac"', "primary='100..240vac' is not one AC voltage"),
        ('primary="24vac/dc"', "primary='24vac/dc' is not one AC voltage"),
        ('secondary="24vdc"', "secondary='24vdc' is not one AC voltage"),
        ('secondary="100..240vac"', "secondary='100..240vac' is not one AC voltage"),
        ('secondary="24vac/dc"', "secondary='24vac/dc' is not one AC voltage"),
        ("primary=480", "primary=480 is not a voltage"),
    ],
)
def test_each_winding_of_the_generic_transformer_takes_one_ac_voltage(
    tmp_path: Path, given: str, message: str
) -> None:
    options = {"primary": 'primary="480vac"', "secondary": 'secondary="24vac"'}
    options[given.split("=")[0]] = given
    path = tmp_path / "panel.py"
    path.write_text(
        "from ferrule import *\n"
        "from ferrule.hardware.generic import Transformer\n"
        'with Location("Main"):\n'
        f'    T1 = Transformer("T1", {", ".join(options.values())})\n',
        encoding="utf-8",
    )
    with pytest.raises(ferrule.OptionError) as caught:
        ferrule.record(path)
    found = caught.value.finding
    name = given.split("=")[0]
    assert (found.code, found.message) == ("option-value", message)
    assert found.hint == f'give {name} one AC voltage, such as "480vac"'


def test_a_part_class_narrows_the_phases_of_a_supply(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        "from ferrule import *\n"
        "from ferrule.hardware.automationdirect import PSR_24_120_3\n"
        'with Location("Main"):\n'
        '    PWS1 = PSR_24_120_3("PWS1", phases=1)\n',
        encoding="utf-8",
    )
    with pytest.raises(ferrule.OptionError) as caught:
        ferrule.record(path)
    found = caught.value.finding
    assert (found.code, found.message) == (
        "option-value",
        "phases=1 is not allowed: PSR_24_120_3 allows 3",
    )


def test_a_generic_supply_with_three_phases_gives_24_vdc(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import ControlRelay, PowerSupply\n"
        'L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)\n'
        'with Location("Main"):\n'
        '    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(\n'
        "        Earth, PE\n"
        "    )\n"
        '    R1 = ControlRelay("R1", volts="24vdc").unused("contact")\n'
        'with Sheet("S"):\n'
        "    with power(L1, L2, L3):\n"
        "        load(PS1)\n"
        "    with power(PS1.pos, ret=PS1.neg):\n"
        "        load(R1)\n"
    )
    built = built_text(tmp_path, text)
    assert built.findings == []
    on = {str(pin): str(point.id) for point in built.points for pin in point.pins}
    assert [on[f"PS1:{p}"] for p in ("L1", "L2", "L3")] == ["L1", "L2", "L3"]
    out = next(point for point in built.points if "PS1:+" in map(str, point.pins))
    assert (out.supplies, out.volts) == (("PS1",), Voltage(24, 24, ac=False, dc=True))


# A part class whose sheet prints L1 and L2/N on its input.
WIDE_INPUT = """\
from ferrule import *
from ferrule.hardware.generic import PowerSupply


class WideInput(PowerSupply):
    part = "W-1"
    input = Transform("L1", Return("L2/N"), symbol="power_supply", default=True)


with Location("Main"):
    PS1 = WideInput("PS1").unused("input", "pos", "neg").pin(Earth, Rail("PE", earth=True))
"""


def test_a_supply_whose_part_class_restates_its_input_draws_those_pins_on_the_west_face(
    tmp_path: Path,
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(WIDE_INPUT, encoding="utf-8")
    device = ferrule.record(path).device("PS1")
    assert list(device.pins) == ["L1", "L2/N", "+", "-", "PE"]
    assert device.sides["west"] == ("L1", "L2/N")
    assert device.sides["east"] == ("+", "-", "PE")


# A part class whose sheet lets its coil run 20 % low, where the "contactor-coil" row says 15 %.
WIDE_COIL = (
    "class WideCoil(Contactor):\n"
    '    coil = Load("A1", Return("A2"), symbol="coil", default=True, tolerance=(0.20, 0.10))\n'
)


@pytest.mark.parametrize(
    ("kind", "band", "found"),
    [
        (
            "Contactor",
            Tolerance(0.15, 0.10),
            [
                "C1 is built for 240 VAC -15%/+10% (204..264 V) "
                "but is wired across 208 VAC ±5% (197.6..218.4 V) from L1 and L2"
            ],
        ),
        ("WideCoil", Tolerance(0.20, 0.10), []),
    ],
    ids=["type-default", "part-class"],
)
def test_a_part_class_restates_the_coil_tolerance_from_its_own_sheet(
    tmp_path: Path, kind: str, band: Tolerance, found: list[str]
) -> None:
    # The row is one maker's figure, and the generic Contactor uses it for every contactor.
    assert Contactor.coil.stated == {"tolerance": tolerance_of("contactor-coil")}
    devices = f'C1 = {kind}("C1", volts="240vac").unused("poles")'
    rails = WIDE_COIL + three_phase("208vac")
    built = volts_build(tmp_path, panel(devices, "with power(L1, ret=L2): load(C1)", rails))
    (device,) = built.devices
    assert [v.quantity for v in device.values if v.kind == "tolerance"] == [band]
    assert [message for _, message, _ in mismatches(built)] == found
