"""A relay in a socket of its own, and a suppressor module in the socket.

`ControlRelay("CR1").mount(RelaySocket(), Suppressor())` plugs the relay
into a socket and the module into the socket's module face. Neither has a
tag, so both take CR1. The wire list prints the relay's pins, and the BOM
lists the socket and the module under CR1.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_mount import HEAD as MOUNT_HEAD
from test_resolve import reverse
from texts import without_ratings

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.grid.page import package
from ferrule.parts import Load, Return
from ferrule.project import DeviceRec, RecordedProject

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
L1, N1 = Rail.supply("L1", neutral="N1", volts="24vac")
with MAIN:
"""
# A 24 VDC supply whose outputs give the rows DC_24V and DC_0V.
DC = (
    '    PWS1 = PowerSupply("PWS1", volts_out="24vdc").spare("input").pin(Earth, PE)\n'
    '    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
)

# An ice-cube relay drawing: two 782 relays in their sockets, one with a diode module and one
# with a varistor module. CR1's contacts switch CR2 and a horn.
ICE_CUBE = (
    HEAD
    + DC
    + '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())\n'
    + '    CR2 = ADC_782_2C_24D("CR2").mount(ADC_782_2C_SKT(), AD_BSMM_24())'
    + '.spare("contact[1]", "contact[2]")\n'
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
    assert without_ratings(built.findings) == []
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
        '    CR1 = ControlRelay("CR1").spare("contact")\n',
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


def test_a_socket_with_a_tag_of_its_own_builds_clean(tmp_path: Path) -> None:
    # The rows name the relay, and its wires land on the socket's screws. So the socket is in
    # use, and the relay's .spare("contact") covers the socket's 13 and 14.
    text = generic(
        '    CR1 = ControlRelay("CR1").mount(RelaySocket("S1")).spare("contact")\n',
        "    with power(P, ret=N): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert wires(built) == [("N", "S1:A2"), ("P", "S1:A1")]


def test_the_socket_takes_the_tag_in_either_order_of_the_calls(tmp_path: Path) -> None:
    rows = "    with power(P, ret=N): load(CR1)\n"
    one = generic(
        '    CR1 = ControlRelay("CR1").mount(RelaySocket(), Suppressor()).spare("contact")\n',
        rows,
    )
    two = generic(
        "    SKT = RelaySocket().mount(Suppressor())\n"
        '    CR1 = ControlRelay("CR1").mount(SKT).spare("contact")\n',
        rows,
    )
    _, first = build_all(tmp_path, one)
    _, second = build_all(tmp_path, two)
    assert first.findings == second.findings == []
    assert wires(first) == wires(second) == [("N", "CR1:A2"), ("P", "CR1:A1")]
    assert bom(first) == bom(second)


def test_a_suppressor_fits_the_coil_socket_of_a_contactor(tmp_path: Path) -> None:
    text = generic(
        '    C1 = Contactor("C1").mount(Suppressor("SUP1")).spare("poles")\n',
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
        '    K1 = Slim("K1").spare("contact")\n', "    with power(P, ret=N): load(K1)\n"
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
        '.spare("contact[1]", "contact[2]")\n',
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
        + '.spare("contact[1]", "contact[2]")\n'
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
    assert without_ratings(built.findings) == []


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


def test_a_supply_with_no_voltage_has_no_side(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())'
        '.spare("contact[1]", "contact[2]")\n',
        "    with power(N, ret=P): load(CR1)\n",
    ).replace('Rail.supply("P", neutral="N", volts="24vdc")', 'Rail.supply("P", "N")')
    _, built = build_all(tmp_path, text)
    assert "polarity" not in [f.code for f in built.findings]


# A transformer whose X1 and X2 give the rows the AC rails X1 and X2.
AC_SUPPLY = (
    '    T1 = Transformer("T1", primary="480vac", secondary="24vac", va=50).spare("primary")\n'
    '    X1, X2 = T1.x1("24vac-A"), T1.x2("24vac-B")\n'
)


@pytest.mark.parametrize("module", ["AD_BSMM_24", "AD_BSMD_250"])
def test_an_ac_output_has_no_side(tmp_path: Path, module: str) -> None:
    # The relay of the series with a 24 VAC coil keeps the coil that the 24 VDC class marks
    # polarized. A transformer's X1 and X2 are no + and -, so either way round is no finding.
    text = relay_with(module, "24vac", "X2, ret=X1").replace(
        "with MAIN:\n", "with MAIN:\n" + AC_SUPPLY
    )
    _, built = build_all(tmp_path, text)
    codes = [f.code for f in built.findings]
    # A diode module on AC is a rating mistake, and the only one.
    assert codes == (["volts-mismatch"] if module == "AD_BSMD_250" else [])


def rails_drawing(rails: str, rows: str) -> str:
    """Return a drawing with *rails* declared and a 782 relay with a diode module across *rows*."""
    return (
        HEAD.replace("MAIN = ", rails + "\nMAIN = ")
        + '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())'
        + '.spare("contact[1]", "contact[2]")\n'
        + 'with Sheet("S"):\n'
        + f"    with power({rows}): load(CR1)\n"
    )


def test_the_neutral_of_a_dc_supply_is_its_minus_side(tmp_path: Path) -> None:
    text = rails_drawing('V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")', "V0, ret=V24")
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "polarity"]
    assert found.message == (
        "CR1 and CR1.suppressor take + on CR1:A1 and - on CR1:A2, but the rows wire CR1:A1 "
        "to 0V and CR1:A2 to 24V"
    )
    assert found.hint == "wire CR1:A1 to 24V, and CR1:A2 to 0V"


RAILS_WITH_NO_SIDE = {
    "the right way round": (
        'V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")',
        "V24, ret=V0",
    ),
    "an AC supply": ('V24, V0 = Rail.supply("24V", neutral="0V", volts="24vac")', "V0, ret=V24"),
    "two rails at one voltage": (
        'VA, = Rail.supply("A", volts="24vdc")\nVB, = Rail.supply("B", volts="24vdc")',
        "VA, ret=VB",
    ),
    "rails that state no voltage": ('VA, VB = Rail.supply("A", "B")', "VA, ret=VB"),
    # Two supplies have no common 0 V unless the drawing joins them, so they give no side.
    "the rails of two supplies": (
        'V12, = Rail.supply("12V", volts="12vdc")\nV24, = Rail.supply("24V", volts="24vdc")',
        "V12, ret=V24",
    ),
    "the neutral of one supply and the line of another": (
        'V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")\n'
        'W24, W0 = Rail.supply("W24", neutral="W0", volts="24vdc")',
        "W0, ret=V24",
    ),
    "a supply with no voltage and the line of another": (
        'V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")\n(Z,) = Rail.supply("Z")',
        "Z, ret=V24",
    ),
}


@pytest.mark.parametrize(
    ("rails", "rows"), list(RAILS_WITH_NO_SIDE.values()), ids=list(RAILS_WITH_NO_SIDE)
)
def test_rails_that_give_no_wrong_side_give_no_finding(
    tmp_path: Path, rails: str, rows: str
) -> None:
    _, built = build_all(tmp_path, rails_drawing(rails, rows))
    assert "polarity" not in [f.code for f in built.findings]


def test_a_finding_names_the_pins_of_each_part(tmp_path: Path) -> None:
    text = (
        HEAD
        + DC
        + "".join(
            f'    CR{n} = ADC_782_2C_24D("CR{n}").spare("contact[1]", "contact[2]")\n'
            for n in (1, 2)
        )
        + 'with Sheet("S"):\n'
        + "    with power(DC_0V, ret=DC_24V):\n"
        + "        load(CR1)\n"
        + "        load(CR2)\n"
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "polarity"]
    assert found.message == (
        "CR1 and CR2 take + on CR1:A1 and CR2:A1 and - on CR1:A2 and CR2:A2, but the rows wire "
        "CR1:A1 and CR2:A1 to the - output of PWS1 and CR1:A2 and CR2:A2 to its + output"
    )


def test_a_finding_on_a_shipped_module_points_at_the_declaration_of_its_part(
    tmp_path: Path,
) -> None:
    # A part class that ships its socket and its module makes them in its own __post_init__.
    kit = (
        "class Kit(ADC_782_2C_24D):\n"
        "    def __post_init__(self):\n"
        "        super().__post_init__()\n"
        "        self.mount(ADC_782_2C_SKT(), AD_BSMD_250())\n"
    )
    text = (
        HEAD.replace("MAIN = ", kit + "MAIN = ")
        + DC
        + '    CR1 = Kit("CR1").spare("contact[1]", "contact[2]")\n'
        + 'with Sheet("S"):\n'
        + "    with power(DC_0V, ret=DC_24V): load(CR1)\n"
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "polarity"]
    declared = text.splitlines().index('    CR1 = Kit("CR1").spare("contact[1]", "contact[2]")') + 1
    assert [frame.where.line for frame in found.frames] == [declared]
    # The socket and the module ship with the part, so the BOM orders neither.
    lines = bom(built)
    assert (*SOCKET, "", "1 included with CR1") in lines
    assert (*DIODE, "", "1 included with CR1") in lines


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


def test_two_devices_that_borrow_one_tag_sort_the_same_in_any_order(tmp_path: Path) -> None:
    # The socket and the module both meet CR1's tag at the first pin, so their type and their
    # face break the tie, and not the order of the declarations.
    path = tmp_path / "panel.py"
    path.write_text(ICE_CUBE, encoding="utf-8")
    forward = ferrule.record(path)
    backward = reverse(ferrule.record(path))
    keys = [repr(rec.order()) for rec in forward.devices]
    assert len(set(keys)) == len(keys)

    def listed(project: RecordedProject) -> list[tuple[str, str]]:
        return [(rec.tag, rec.type) for rec in sorted(project.devices, key=DeviceRec.order)]

    assert listed(forward) == listed(backward)


# ── names in messages ───────────────────────────────────────────────────


def messages(tmp_path: Path, text: str, code: str) -> list[tuple[str, str]]:
    """Return the message and the hint of each finding of *code* that *text* builds."""
    _, built = build_all(tmp_path, text)
    return [(f.message, f.hint) for f in built.findings if f.code == code]


def test_a_label_clash_names_each_block_by_the_tag_it_borrows(tmp_path: Path) -> None:
    text = MOUNT_HEAD + "with MAIN:\n" + '    PB1 = Operator("PB1").mount(NOBlock(), NOBlock())\n'
    assert messages(tmp_path, text, "label-clash") == [
        (
            "PB1's NOBlock and PB1's NOBlock both print 13 and 14",
            'give the NOBlock a tag of its own, such as NOBlock("K1"), or choose a part whose '
            "labels differ from PB1's NOBlock's",
        )
    ]


def test_a_socket_in_another_location_is_named_on_its_relay(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ControlRelay("CR1").mount(SKT).spare("contact")\n',
        "    with power(P, ret=N): load(CR1)\n",
    ).replace("with MAIN:\n", 'with Location("Other"):\n    SKT = RelaySocket()\nwith MAIN:\n')
    assert messages(tmp_path, text, "mount-location") == [
        (
            "mounted on CR1's RelaySocket, which is in Other",
            "declare CR1 in the same Location block as CR1's RelaySocket",
        )
    ]


def test_a_second_module_names_the_first_by_the_tag_it_borrows(tmp_path: Path) -> None:
    text = generic(
        '    CR1 = ControlRelay("CR1").mount(RelaySocket(), Suppressor(), Suppressor())'
        '.spare("contact")\n',
        "    with power(P, ret=N): load(CR1)\n",
    )
    assert messages(tmp_path, text, "mount-misfit") == [
        (
            "CR1's Suppressor already takes the coil socket on CR1's RelaySocket",
            "remove the Suppressor from CR1.mount(), or mount it on a device with a free coil "
            "socket",
        )
    ]


def test_a_module_that_fits_no_face_is_counted_under_no_tag(tmp_path: Path) -> None:
    text = generic(
        '    C2 = Contactor("C2").mount(AD_BSMD_250()).spare("poles")\n',
        "    with power(P, ret=N): load(C2)\n",
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.hint) for f in built.findings] == [
        (
            "mount-misfit",
            "remove the AD_BSMD_250 from C2.mount(), or mount it on a device with a face of kind "
            "adc-b-module",
        )
    ]
    assert (*DIODE, "1", "") in bom(built)


def test_a_device_that_borrows_its_tag_adds_no_second_unused_finding(tmp_path: Path) -> None:
    # PB1.spare() clears the block too, so one finding with that hint is enough.
    text = MOUNT_HEAD + "with MAIN:\n" + '    PB1 = Operator("PB1").mount(NOBlock())\n'
    assert messages(tmp_path, text, "device-unused") == [
        (
            "no row, .pin() or cable uses it",
            "use it in a row, or declare PB1.spare() if it is installed and not wired",
        )
    ]


def test_a_same_supply_finding_names_the_part_of_a_relay_on_its_base(tmp_path: Path) -> None:
    # The relay borrows K1, so "K1" alone would name the base.
    unused = '"ch[1]", "ch[2]", "ch[3]", "ch[4]", "coil[2]", "coil[3]", "coil[4]"'
    text = generic(
        DC + f'    K1 = RS4N_DE("K1").spare({unused})\n',
        "    with power(DC_24V, ret=DC_24V): load(K1.coil[1])\n",
    )
    # The base's suppressor across the same screws joins the coil's finding.
    assert messages(tmp_path, text, "same-supply") == [
        (
            "K1.coil[1] and K1.suppressor[1] have 24vdc on both sides",
            "change power() or ret= so that K1.coil[1] and K1.suppressor[1] are between the two "
            "sides of their supply",
        )
    ]


def test_a_relay_and_its_diode_on_one_supply_get_one_same_supply_finding(
    tmp_path: Path,
) -> None:
    text = ICE_CUBE.replace(
        "    with power(DC_24V, ret=DC_0V): load(CR1)\n",
        "    with power(DC_24V, ret=DC_24V): load(CR1)\n",
    )
    assert messages(tmp_path, text, "same-supply") == [
        (
            "CR1 and CR1.suppressor have 24vdc on both sides",
            "change power() or ret= so that CR1 and CR1.suppressor are between the two sides "
            "of their supply",
        )
    ]
