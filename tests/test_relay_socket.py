"""A relay in a socket of its own, and a suppressor module in the socket (decisions #220).

`ControlRelay("CR1").mount(RelaySocket(), Suppressor())` plugs the relay
into a socket and the module into the socket's module face. Neither has a
tag, so both take CR1. The wire list prints the relay's pins, and the BOM
lists the socket and the module under CR1.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_resolve import reverse

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.grid.page import package
from ferrule.parts import Load, Return

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
MAIN = Location("Main")
P, N = Rail("P"), Rail("N")
PE = Rail("PE", earth=True)
L1, N1 = Rail.supply("L1", neutral="N1", volts="24vac")
with MAIN:
"""
# A 24 VDC supply whose outputs give the rows DC_24V and DC_0V.
DC = (
    '    PWS1 = PowerSupply("PWS1", volts_out="24vdc").unused("input").pin(Earth, PE)\n'
    '    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
)

# An ice-cube relay drawing: two 782 relays in their sockets, one with a diode module and one
# with a varistor module. CR1's contacts switch CR2 and a horn.
ICE_CUBE = (
    HEAD
    + DC
    + '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())\n'
    + '    CR2 = ADC_782_2C_24D("CR2").mount(ADC_782_2C_SKT(), AD_BSMM_24())'
    + '.unused("contact[1]", "contact[2]")\n'
    + '    H1 = Horn("H1", volts="24vdc")\n'
    + 'with Sheet("S"):\n'
    + "    with power(DC_24V, ret=DC_0V): load(CR1)\n"
    + "    with power(DC_24V, ret=DC_0V):\n"
    + "        with wire(CR1.contact[1]): load(CR2)\n"
    + "    with power(DC_24V, ret=DC_0V):\n"
    + "        with wire(~CR1.contact[2]): load(H1)\n"
)

RELAY = (
    "782-2C-24D",
    "ControlRelay",
    "AutomationDirect",
    "Ice cube control relay, socket mount, 15A contact rating, 24 VDC coil, DPDT.",
)
SOCKET = (
    "782-2C-SKT",
    "RelaySocket",
    "AutomationDirect",
    "AutomationDirect relay socket, 35mm DIN rail or panel mount. "
    "For use with 782 and AD-70S2 series cube relays.",
)
DIODE = (
    "AD-BSMD-250",
    "Suppressor",
    "AutomationDirect",
    "Protection diode module for 782 series relays.",
)
MOV = (
    "AD-BSMM-24",
    "Suppressor",
    "AutomationDirect",
    "MOV module for 782 series relays that operate at 24 VAC coil voltage.",
)


def wires(built: BuiltProject) -> list[tuple[str, str]]:
    return sorted((str(w.start), str(w.end)) for w in built.wires)


def generic(devices: str, rows: str) -> str:
    """Return a drawing with *devices* in Main and *rows* on sheet S, across the rails P and N."""
    return HEAD + devices + 'with Sheet("S"):\n' + rows


def test_an_ice_cube_drawing_builds_with_no_finding(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, ICE_CUBE)
    assert built.findings == []
    assert package(built).findings == ()


def test_the_wire_list_prints_the_pins_of_the_relay(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, ICE_CUBE)
    assert wires(built) == [
        ("0vdc", "CR1:A2"),
        ("0vdc", "CR2:A2"),
        ("0vdc", "H1:A2"),
        ("24vdc", "CR1:11"),
        ("24vdc", "CR1:41"),
        ("24vdc", "CR1:A1"),
        ("CR1:14", "CR2:A1"),
        ("CR1:42", "H1:A1"),
        ("PE", "PWS1:PE"),
        ("PWS1:+", "24vdc"),
        ("PWS1:-", "0vdc"),
    ]


def test_the_bom_orders_the_relay_the_socket_and_the_module_under_its_tag(
    tmp_path: Path,
) -> None:
    _, built = build_all(tmp_path, ICE_CUBE)
    lines = bom(built)
    assert (*RELAY, "2", "CR1, CR2") in lines
    assert (*SOCKET, "2", "CR1, CR2") in lines
    assert (*DIODE, "1", "CR1") in lines
    assert (*MOV, "1", "CR2") in lines


def test_the_socket_and_the_module_are_drawn_with_the_relay(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, ICE_CUBE)
    assert [d.tag for d in built.devices] == ["PWS1", "CR1", "CR2", "H1"]
    (relay,) = [d for d in built.devices if d.tag == "CR1"]
    assert [(d.tag, d.type, d.included_with) for d in relay.fitted] == [
        ("CR1", "ADC_782_2C_SKT", None)
    ]
    assert [(d.tag, d.type) for d in relay.fitted[0].fitted] == [("CR1", "AD_BSMD_250")]
    # No page draws a figure of the socket.
    assert [f.device for page in package(built).pages for f in page.figures] == []


def test_a_socket_is_optional(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ControlRelay("CR1").unused("contact")\n',
        "    with power(P, ret=N): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert wires(built) == [("N", "CR1:A2"), ("P", "CR1:A1")]


def test_a_generic_socket_takes_the_tag_and_the_pins_of_its_relay(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ControlRelay("CR1").mount(RelaySocket(), Suppressor())\n',
        "    with power(P, ret=N): load(CR1)\n    with power(P, ret=N):\n"
        "        with wire(CR1): load(H1)\n",
    ).replace("with MAIN:\n", 'with MAIN:\n    H1 = Horn("H1")\n')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert wires(built) == [
        ("CR1:14", "H1:A1"),
        ("N", "CR1:A2"),
        ("N", "H1:A2"),
        ("P", "CR1:13"),
        ("P", "CR1:A1"),
    ]
    lines = bom(built)
    assert ("", "RelaySocket", "", "", "1", "CR1") in lines
    assert ("", "Suppressor", "", "", "1", "CR1") in lines


def test_the_socket_takes_the_tag_in_either_order_of_the_calls(tmp_path: Path) -> None:
    rows = "    with power(P, ret=N): load(CR1)\n"
    one = generic(
        '    CR1 = ControlRelay("CR1").mount(RelaySocket(), Suppressor()).unused("contact")\n',
        rows,
    )
    two = generic(
        "    SKT = RelaySocket().mount(Suppressor())\n"
        '    CR1 = ControlRelay("CR1").mount(SKT).unused("contact")\n',
        rows,
    )
    _, first = build_all(tmp_path, one)
    _, second = build_all(tmp_path, two)
    assert first.findings == second.findings == []
    assert wires(first) == wires(second) == [("N", "CR1:A2"), ("P", "CR1:A1")]
    assert bom(first) == bom(second)


def test_a_suppressor_fits_the_coil_socket_of_a_contactor(tmp_path: Path) -> None:
    text = generic(
        '    C1 = Contactor("C1").mount(Suppressor("SUP1")).unused("poles")\n',
        "    with power(P, ret=N): load(C1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    (contactor,) = [d for d in built.devices if d.tag == "C1"]
    (suppressor,) = [d for d in built.devices if d.tag == "SUP1"]
    assert suppressor.host == "C1"
    assert contactor.points["A1"] == suppressor.points["A1"]


def test_a_slim_relay_is_one_device_with_no_socket(tmp_path: Path) -> None:
    # A slim interface relay is one part number: a plain part class of ControlRelay.
    text = generic(
        '    K1 = Slim("K1").unused("contact")\n', "    with power(P, ret=N): load(K1)\n"
    ).replace(
        "MAIN = ",
        'class Slim(ControlRelay):\n    part = "SLIM-24"\n    volts = "24vdc"\nMAIN = ',
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert ("SLIM-24", "ControlRelay", "", "", "1", "K1") in bom(built)


# ── a module that does not suit the coil ─────────────────────────────────


def test_a_module_of_another_family_fits_no_face(tmp_path: Path) -> None:
    text = generic(
        DC + '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), Suppressor())'
        '.unused("contact[1]", "contact[2]")\n',
        "    with power(DC_24V, ret=DC_0V): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    # The misfit is the module's only finding: it takes no tag, and nothing reports that.
    assert [(f.code, f.message, caret_text(f)) for f in built.findings] == [
        ("mount-misfit", "fits no face of CR1", "Suppressor()")
    ]


def relay_with(module: str, volts: str, rail: str) -> str:
    """Return a drawing with a 782 relay for *volts* whose socket holds *module*, across *rail*.

    The class in the drawing stands in for the relay of the series with that coil.
    """
    supply = DC if "DC_" in rail else ""
    return HEAD.replace(
        "MAIN = ",
        f'class Relay(ADC_782_2C_24D):\n    part = "RELAY-{volts}"\n    volts = "{volts}"\nMAIN = ',
    ) + (
        supply
        + f'    CR1 = Relay("CR1").mount(ADC_782_2C_SKT(), {module}())'
        + '.unused("contact[1]", "contact[2]")\n'
        + 'with Sheet("S"):\n'
        + f"    with power({rail}): load(CR1)\n"
    )


def test_a_diode_module_on_an_ac_coil_is_a_volts_mismatch(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, relay_with("AD_BSMD_250", "24vac", "L1, ret=N1"))
    found = [(f.code, f.message, caret_text(f)) for f in built.findings]
    assert found == [
        (
            "volts-mismatch",
            "AD_BSMD_250 says that CR1.suppressor is built for 6..250 VDC, but CR1.suppressor "
            "is wired across 24 VAC from L1 and N1",
            "AD_BSMD_250",
        )
    ]


@pytest.mark.parametrize(
    ("volts", "rail"), [("24vdc", "DC_24V, ret=DC_0V"), ("24vac", "L1, ret=N1")]
)
def test_a_varistor_module_for_24_volts_suits_an_ac_or_a_dc_coil(
    tmp_path: Path, volts: str, rail: str
) -> None:
    _, built = build_all(tmp_path, relay_with("AD_BSMM_24", volts, rail))
    assert built.findings == []


def test_a_varistor_module_for_24_volts_does_not_suit_120_vac(tmp_path: Path) -> None:
    text = relay_with("AD_BSMM_24", "120vac", "L1, ret=N1").replace(
        'volts="24vac")', 'volts="120vac")'
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings] == [
        (
            "volts-mismatch",
            "AD_BSMM_24 says that CR1.suppressor is built for 24 VAC/DC, but CR1.suppressor "
            "is wired across 120 VAC from L1 and N1",
        )
    ]


# ── polarity ────────────────────────────────────────────────────────────


def test_a_relay_and_its_diode_wired_the_wrong_way_round_get_one_finding(
    tmp_path: Path,
) -> None:
    text = ICE_CUBE.replace(
        "    with power(DC_24V, ret=DC_0V): load(CR1)\n",
        "    with power(DC_0V, ret=DC_24V): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "polarity"]
    assert found.message == (
        "CR1 and CR1.suppressor take + on CR1:A1 and - on CR1:A2, but the rows wire CR1:A1 "
        "to the - output of PWS1 and CR1:A2 to its + output"
    )
    assert found.hint == "wire CR1:A1 to the + output of PWS1, and CR1:A2 to its - output"
    # One caret on the relay's declaration, and one on the module in its .mount() call.
    assert [caret_text(found, i) for i in range(len(found.frames))] == [
        "ADC_782_2C_24D",
        "AD_BSMD_250",
    ]


def test_a_rail_with_no_supply_output_has_no_side(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())'
        '.unused("contact[1]", "contact[2]")\n',
        "    with power(N, ret=P): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert "polarity" not in [f.code for f in built.findings]


def test_polarized_takes_true_or_false() -> None:
    assert Load("A1", Return("A2"), polarized=True).polarized
    with pytest.raises(TypeError, match="write polarized=True, or leave it out"):
        Load("A1", Return("A2"), polarized="yes")  # ty: ignore[invalid-argument-type]


# ── order ───────────────────────────────────────────────────────────────


def test_reversing_every_order_changes_no_wire_bom_line_or_finding(tmp_path: Path) -> None:
    # The socket and the module lend each other no tag in a set order: the module borrows
    # CR1 through the socket whichever of them the build reads first.
    reversed_rows = ICE_CUBE.replace(
        "    with power(DC_24V, ret=DC_0V): load(CR1)\n",
        "    with power(DC_0V, ret=DC_24V): load(CR1)\n",
    )
    for text in (ICE_CUBE, reversed_rows):
        path = tmp_path / "panel.py"
        path.write_text(text, encoding="utf-8")
        forward = ferrule.build(ferrule.record(path))
        backward = ferrule.build(reverse(ferrule.record(path)))
        assert wires(forward) == wires(backward)
        assert bom(forward) == bom(backward)
        assert sorted(f.message for f in forward.findings) == sorted(
            f.message for f in backward.findings
        )
