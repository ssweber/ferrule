"""A relay in a socket of its own, and a suppressor module in the socket.

`ControlRelay("CR1").mount(RelaySocket(), Suppressor())` plugs the relay
into a socket and the module into the socket's module face. Neither has a
tag, so both take CR1. The wire list prints the relay's pins, and the BOM
lists the socket and the module under CR1.
"""

from __future__ import annotations

import sys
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
    + "        with wire(CR1.contact[1].no): load(CR2)\n"
    + "    with power(DC_24V, ret=DC_0V):\n"
    + "        with wire(CR1.contact[2].nc): load(H1)\n"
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


def test_an_ice_cube_drawing_builds_clean(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, ICE_CUBE)
    assert without_ratings(built.findings) == []
    # Only a `.pin()` grounds the power supply. Its figure draws that wire.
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
    # No page draws a figure of the socket. The rows start at the outputs of PWS1, and no row draws
    # its other pins.
    assert [f.device for page in package(built).pages for f in page.figures] == ["PWS1"]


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


TIMER_ROWS = "    with power(P, ret=N):\n        load(TR1)\n        with wire({}): load(H1)\n"


def timer(faces: str, device: str, contact: str) -> str:
    """Return a drawing with timer *device* in a socket whose class has *faces*."""
    kind = (
        "from ferrule.parts import Attach, Input\n\n\nclass Socket(RelaySocket):\n"
        f"    {faces}\n\n\nclass Started(TimerRelay):\n"
        '    start = Input("B1")\n\n\n'
    )
    text = generic(f"    TR1 = {device}\n", TIMER_ROWS.format(contact))
    head, _, body = text.partition("MAIN = ")
    return (
        head + kind + "MAIN = " + body.replace("with MAIN:\n", 'with MAIN:\n    H1 = Horn("H1")\n')
    )


@pytest.mark.parametrize(
    ("faces", "device", "contact", "ends"),
    [
        (
            'relay = Attach("A1", "A2", "15", "16", "18", kind="relay")',
            'TimerRelay("TR1", on_delay="5 s").mount(Socket())',
            "TR1.no",
            ("15", "18"),
        ),
        (
            'relay = Attach("A1", "A2", "21", "22", "24", "15", "16", "18", kind="relay")',
            'TimerRelay("TR1", on_delay="5 s", contacts="SPDT").mount(Socket(), Suppressor())',
            "TR1.contact.nc",
            ("21", "22"),
        ),
        (
            # The screws have the numbers of an octal base, and numbers= states the pin on each.
            'relay = Attach("2", "7", "1", "4", "3", kind="relay", '
            'numbers=("A1", "A2", "15", "16", "18"))\n    module = Attach("2", "7", kind="coil")',
            'TimerRelay("TR1", off_delay="5 s").mount(Socket())',
            "TR1.no",
            ("1", "3"),
        ),
        (
            'relay = Attach("A1", "A2", "B1", "15", "16", "18", kind="relay")',
            'Started("TR1", off_delay="5 s").mount(Socket()).spare("start")',
            "TR1.no",
            ("15", "18"),
        ),
    ],
    ids=["timed", "instant contact too", "other labels", "input"],
)
def test_each_screw_of_a_socket_takes_its_pin_of_a_timer(
    tmp_path: Path, faces: str, device: str, contact: str, ends: tuple[str, str]
) -> None:
    _, built = build_all(tmp_path, timer(faces, device, contact))
    assert built.findings == []
    coil = ("2", "7") if '"7"' in faces else ("A1", "A2")
    assert wires(built) == sorted(
        [
            ("P", f"TR1:{coil[0]}"),
            ("N", f"TR1:{coil[1]}"),
            ("P", f"TR1:{ends[0]}"),
            (f"TR1:{ends[1]}", "H1:A1"),
            ("N", "H1:A2"),
        ]
    )
    assert ("", "Socket", "", "", "1", "TR1") in bom(built)


@pytest.mark.parametrize(
    ("contacts", "missing", "screws"),
    [
        ("", "15, 16 and 18", '"15", "16", "18"'),
        (', contacts="SPDT"', "15, 16, 18, 21, 22 and 24", '"15", "16", "18", "21", "22", "24"'),
    ],
)
def test_the_generic_socket_warns_about_the_contacts_of_a_timer_and_the_hint_mends_it(
    tmp_path: Path, contacts: str, missing: str, screws: str
) -> None:
    device = f'TimerRelay("TR1", on_delay="5 s"{contacts}).mount(RelaySocket())'
    text = timer("pass", device, "TR1.timed.no")
    _, built = build_all(tmp_path, text)
    (found,) = built.findings
    assert (found.code, found.level) == ("mount-misfit", "warning")
    assert found.message == (
        f"TR1's RelaySocket has no screw for {missing} of TR1, and TR1 has no pin 13 or 14 for "
        "the screws of TR1's RelaySocket"
    )
    line = f'relay = Attach("A1", "A2", {screws}, kind="relay")'
    assert line in str(found.hint)
    # A socket class with the line of the hint has no finding.
    _, built = build_all(
        tmp_path, timer(line, device.replace("RelaySocket", "Socket"), "TR1.timed.no")
    )
    assert built.findings == []


@pytest.mark.parametrize(
    ("kind", "name", "delay"),
    [("TimerRelay", "timed", ', on_delay="5 s"'), ("ControlRelay", "contact", "")],
)
def test_the_plug_has_the_pins_of_a_contact_that_define_replaces(
    tmp_path: Path, kind: str, name: str, delay: str
) -> None:
    faces = (
        'relay = Attach("A1", "A2", "7", "8", kind="relay")\n\n\n'
        f"class Own({kind}):\n    def define(self):\n"
        f'        return super().define() | {{"{name}": Contact(no=("7", "8"))}}'
    )
    text = timer(faces, f'Own("TR1"{delay}).mount(Socket())', "TR1")
    _, built = build_all(tmp_path, text.replace("import Attach,", "import Attach, Contact,"))
    assert built.findings == []
    assert ("TR1:8", "H1:A1") in wires(built)


TWICE = """\
class Twice(RelaySocket):
    relay = Attach("A1", "A2", "13", "14", kind="relay", numbers=("A1", "A2", "13", "13"))
"""
IN_DEFINE = """\
class Twice(Device):
    def define(self):
        screws = {f"s{n}": Pin(str(n)) for n in range(1, 5)}
        held = Attach("1", "2", "3", "4", kind="relay", numbers=("A1", "A2", "13", "13"))
        return super().define() | screws | {"relay": held}
"""
# The first entry names a part with two pins, so the face has more pins than entries.
OF_A_PART = """\
class Twice(Device):
    coil = Load("A1", Return("A2"), symbol="coil")
    c, d = Pin("13"), Pin("14")
    relay = Attach("coil", "13", "14", kind="relay", numbers=("A1", "A2", "13", "14"))
"""


@pytest.mark.parametrize(
    ("kind", "problem"),
    [
        (TWICE, "13 stands twice or more"),
        (IN_DEFINE, "13 stands twice or more"),
        (OF_A_PART, "coil names the pins A1 and A2, and one number goes with one pin"),
    ],
    ids=["class", "define", "an entry that names a part"],
)
@pytest.mark.parametrize("tag", ["", '"XS1"'], ids=["untagged", "tagged"])
def test_wrong_numbers_of_a_socket_are_one_finding_for_all_its_relays(
    tmp_path: Path, kind: str, problem: str, tag: str
) -> None:
    text = (
        "from ferrule.device import Device\nfrom ferrule.parts import Attach, Load, Pin\n"
        + HEAD.replace("MAIN = ", f"{kind}MAIN = ")
        + '    H1, H2 = PilotLight("H1"), PilotLight("H2")\n'
        + f'    K1 = ControlRelay("K1").mount(Twice({tag}))\n'
        + '    K2 = ControlRelay("K2").mount(Twice())\n'
        + 'with Sheet("S"):\n    with power(P, ret=N):\n        load(K1); load(K2)\n'
        + "        with wire(K1): load(H1)\n        with wire(K2): load(H2)\n"
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings] == [("attach-numbers", problem)]


SOCKET_FACE = '    relay = Attach({pins}, kind="relay", numbers={numbers})\n'
SOCKET_TYPE = """\
class Mine(Device):
    coil = Load("A1", Return("A2"), symbol="coil")
    c, d = Pin("13"), Pin("14")
"""
IN_SOCKET = (
    "from ferrule.device import Device\nfrom ferrule.parts import Attach, Load, Pin\n"
    + HEAD.replace("MAIN = ", "{kind}MAIN = ")
    + """    H1 = PilotLight("H1")
    K1 = ControlRelay("K1").mount(Mine())
with Sheet("S"):
    with power(P, ret=N):
        load(K1)
        with wire(K1): load(H1)
"""
)
PINS = '"A1", "A2", "13", "14"'
NO_LIST = ', in a list such as numbers=["1", "2"]'


@pytest.mark.parametrize(
    ("pins", "numbers", "problem", "more"),
    [
        (
            '"coil", "13", "14"',
            '("A1", "13", "14")',
            "coil names the pins A1 and A2, and one number goes with one pin",
            "",
        ),
        (PINS, "5", "numbers=5 is not a list of numbers", NO_LIST),
        (PINS, '"A1"', "numbers='A1' is not a list of numbers", NO_LIST),
        (PINS, '{"A1"}', "numbers={'A1'} is not a list of numbers", NO_LIST),
        (PINS, '{"A1": 1}', "numbers={'A1': 1} is not a list of numbers", NO_LIST),
        (PINS, "()", "the face has 4 pins and 0 numbers", ""),
        (PINS, '("A1",)', "the face has 4 pins and 1 number", ""),
    ],
    ids=["one number for a part", "a number", "a text", "a set", "a dict", "none", "one"],
)
def test_each_way_that_numbers_are_wrong_is_one_finding(
    tmp_path: Path, pins: str, numbers: str, problem: str, more: str
) -> None:
    face = SOCKET_FACE.format(pins=pins, numbers=numbers)
    text = IN_SOCKET.replace("{kind}", SOCKET_TYPE + face)
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings] == [("attach-numbers", problem)]
    (found,) = built.findings
    assert caret_text(found) == f"numbers={numbers}"
    assert found.hint == (
        f"write one number for each pin of Attach({PINS}, ...), and each number once{more}"
    )
    # A drawing that does what the hint says has no finding.
    face = SOCKET_FACE.format(pins=PINS, numbers=f"[{PINS}]")
    _, built = build_all(tmp_path, IN_SOCKET.replace("{kind}", SOCKET_TYPE + face))
    assert built.findings == []


def test_wrong_numbers_in_a_module_are_reported_in_each_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Python runs the module once, and then keeps it for the next drawing.
    shop = tmp_path / "shop"
    shop.mkdir()
    face = SOCKET_FACE.format(pins=PINS, numbers='("A1", "A1", "13", "14")')
    (shop / "shop_sockets.py").write_text(
        "from ferrule import Return\nfrom ferrule.device import Device\n"
        f"from ferrule.parts import Attach, Load, Pin\n{SOCKET_TYPE}{face}",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(shop))
    try:
        for name in ("one", "two"):
            folder = tmp_path / name
            folder.mkdir()
            text = IN_SOCKET.replace("{kind}", "from shop_sockets import Mine\n")
            _, built = build_all(folder, text)
            (found,) = built.findings
            assert (found.code, found.message) == ("attach-numbers", "A1 stands twice or more")
            assert Path(found.where.file).name == "shop_sockets.py"
            assert found.where.line == 7
    finally:
        sys.modules.pop("shop_sockets", None)


@pytest.mark.parametrize("plug", ["relay", "octal"])
@pytest.mark.parametrize(
    ("kind", "delay", "pins"),
    [
        ("TimerRelay", ', on_delay="5 s"', '"A1", "A2", "15", "16", "18"'),
        ("ControlRelay", "", '"A1", "A2", "13", "14"'),
    ],
)
def test_a_relay_with_a_plug_of_its_own_gets_no_second_one(
    tmp_path: Path, kind: str, delay: str, pins: str, plug: str
) -> None:
    faces = (
        f'relay = Attach({pins}, kind="{plug}")\n\n\n'
        f'class Own({kind}):\n    base = Attach({pins}, kind="{plug}", plug=True)'
    )
    contact = "TR1.no" if kind == "TimerRelay" else "TR1"
    text = timer(faces, f'Own("TR1"{delay}).mount(Socket())', contact)
    _, built = build_all(tmp_path, text)
    assert built.findings == []


def test_a_relay_with_the_plug_of_a_clip_still_fits_its_socket(tmp_path: Path) -> None:
    head = (
        "from ferrule.device import Device\nfrom ferrule.parts import Attach\n"
        "class Led(ControlRelay):\n"
        '    led = Attach("coil", kind="led-clip", plug=True)\n'
        'class Clip(Device):\n    seat = Attach(kind="led-clip")\nMAIN = '
    )
    text = HEAD.replace("MAIN = ", head) + (
        '    H1 = PilotLight("H1")\n    K1 = Led("K1").mount(RelaySocket(), Clip())\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n        load(K1)\n'
        "        with wire(K1): load(H1)\n"
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []


def test_a_relay_with_a_contact_that_its_plug_lacks_gets_no_second_plug(tmp_path: Path) -> None:
    pins = '"A1", "A2", "15", "16", "18"'
    head = (
        "from ferrule.parts import Attach\n"
        f'class Socket(RelaySocket):\n    relay = Attach({pins}, kind="relay")\n'
        f'class Own(TimerRelay):\n    base = Attach({pins}, kind="relay", plug=True)\nMAIN = '
    )
    text = HEAD.replace("MAIN = ", head) + (
        '    H1, H2 = PilotLight("H1"), PilotLight("H2")\n'
        '    K1 = Own("K1", on_delay="5 s", contacts="SPDT").mount(Socket())\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n        load(K1)\n'
        "        with wire(K1.timed.no): load(H1)\n        with wire(K1.contact.no): load(H2)\n"
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []


@pytest.mark.parametrize("tag", ["", '"S1"'])
@pytest.mark.parametrize(
    ("mount", "contacts", "code"),
    [
        (
            'ADC_782_2C_24D("K1").mount(RelaySocket({}))',
            '"contact[1]", "contact[2]"',
            "mount-misfit",
        ),
        ('ControlRelay("K1").mount(ADC_782_2C_SKT({}))', '"contact"', "mount-misfit"),
        ('ControlRelay("K1").mount(sokt=RelaySocket({}))', '"contact"', "mount-face"),
    ],
)
def test_a_relay_mounted_on_the_wrong_socket_gives_one_finding(
    tmp_path: Path, mount: str, contacts: str, code: str, tag: str
) -> None:
    # The mistake leaves the socket out, so nothing says that the socket is unused.
    text = generic(
        f"    K1 = {mount.format(tag)}.spare({contacts})\n",
        "    with power(P, ret=N): load(K1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == [code]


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
            "choose a part for PB1's NOBlock whose labels differ from PB1's NOBlock's, or mount "
            "it on another host",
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


# A relay with no tag of its own, in the socket XS1. Each case has the contacts of the relay,
# the part of XS1 that a row reads, the part that no row reads, and the row.
READS = {
    "the coil": ('"NO"', "XS1.coil", "contact", "load(H1); load(part)"),
    "a contact": ('"NO"', "XS1.contact", "coil", "\n        with wire(part): load(H1)"),
    "an NC contact": (
        '{"13..14": "NC"}',
        "XS1.contact.nc",
        "coil",
        "\n        with wire(part): load(H1)",
    ),
}
# The lines after the declarations. {again} plugs the relay into a second socket.
ORDERS = {
    "one socket": "{read}{row}",
    "the row before the second mount": "{read}{row}{again}",
    "the row after the second mount": "{read}{again}{row}",
    "the part read after the second mount": "{again}{read}{row}",
}


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("read", READS)
def test_a_relay_in_two_sockets_is_one_finding_in_any_order(
    tmp_path: Path, read: str, order: str
) -> None:
    contacts, part, unread, row = READS[read]
    text = (
        HEAD
        + f'    H1 = PilotLight("H1")\n    relay = ControlRelay(contacts={contacts})\n'
        + f'    XS1 = RelaySocket("XS1").mount(relay).spare("{unread}")\n'
        + ORDERS[order].format(
            read=f"part = {part}\n",
            row=f'with Sheet("S"):\n    with power(P, ret=N): {row}\n',
            again='with MAIN: XS2 = RelaySocket("XS2").mount(relay)\n',
        )
    )
    _, built = build_all(tmp_path, text)
    twice = [
        (
            "mount-twice",
            "the ControlRelay is mounted on XS1 and XS2, and it has one plug.",
            "mount the ControlRelay once, on one device",
        )
    ]
    found = [(f.code, f.message, f.hint) for f in without_ratings(built.findings)]
    assert found == ([] if order == "one socket" else twice)


def test_a_relay_in_two_sockets_of_one_module_is_one_finding(tmp_path: Path) -> None:
    module = '    m = RelayModule("K1-4").mount(socket1=relay)\n'
    # The mistake explains nothing about the screws of the other sockets.
    spare = '    m.spare("2..4", "6..8", "10..12", "14..16")\n'
    for again in ("socket2=relay", "socket1=RB105_DE()"):
        text = generic(
            f"    relay = RB105_DE()\n{module}    held = m.coil\n    m.mount({again})\n{spare}",
            "    with power(P, ret=N): load(held)\n",
        )
        _, built = build_all(tmp_path, text)
        assert [f.code for f in built.findings] == ["mount-twice"], again


# The rows of the relays K1 and K2 of one module, by the relay alone and by its parts.
RELAY_ROWS = {
    "alone": "load(K1); load(K2)\n        with wire(K1): load(H1)\n        with wire(K2): load(H2)",
    "parts": "load(K1.coil); load(K2.coil)\n        with wire(K1.ch): load(H1)\n"
    "        with wire(K2.ch): load(H2)",
}


@pytest.mark.parametrize("late", [False, True], ids=["mount above the rows", "mount below"])
@pytest.mark.parametrize("rows", RELAY_ROWS)
def test_a_named_relay_in_two_modules_is_one_finding_in_any_order(
    tmp_path: Path, rows: str, late: bool
) -> None:
    spare = '.spare("3..4", "7..8", "11..12", "15..16")'
    again = (
        'with MAIN: other = RelayModule("K3-4").mount(socket1=relay)'
        '.spare("2..4", "6..8", "10..12", "14..16")\n'
    )
    text = (
        HEAD
        + '    H1, H2 = PilotLight("H1"), PilotLight("H2")\n    relay = RB105_DE()\n'
        + '    m = RelayModule("K1-2", relays="K1 K2")'
        + f".mount(socket1=relay, socket2=RB105_DE()){spare}\n    K1, K2 = m.relays\n"
    )
    sheet = f'with Sheet("S"):\n    with power(P, ret=N):\n        {RELAY_ROWS[rows]}\n'
    _, built = build_all(tmp_path, text + (sheet + again if late else again + sheet))
    assert [f.code for f in without_ratings(built.findings)] == ["mount-twice"]
    # K2 stays on its own screws, and does not take the place of K1.
    assert ("K1-2:10", "H2:X1") in wires(built)


@pytest.mark.parametrize(
    "rows",
    [
        "load(K1); load(K2)\n        with wire(K1): load(H1)\n        with wire(K2): load(H2)",
        "load(K1.coil); load(K3.coil)\n        with wire(K1.ch): load(H1)\n"
        "        with wire(K2.ch): load(H2)",
        "load(K1)\n        with wire(K1.ch[1], K1.ch.nc): load(H1)\n        load(K2.nope)",
        "load(m.coil[1]); load(m.coil[2]); load(m.coil[3])\n"
        "        with wire(m.ch[1]): load(H1)\n        with wire(m.ch[2]): load(H2)",
        "load(m.coil[2]); load(m.coil[7])\n        with wire(m.ch[2]): load(H2)",
    ],
    ids=["alone", "parts", "wrong rows", "positions", "a wrong position"],
)
def test_the_order_of_a_second_mount_changes_no_finding(tmp_path: Path, rows: str) -> None:
    # The module has empty sockets and unused relays, which are mistakes of their own.
    text = (
        HEAD
        + '    H1, H2 = PilotLight("H1"), PilotLight("H2")\n    relay = RB105_DE()\n'
        + '    m = RelayModule("K1-4", relays="K1 K2 K3")'
        + ".mount(socket1=relay, socket2=RB105_DE(), socket3=RB105_DE())\n"
        + "    K1, K2, K3 = m.relays\n"
    )
    again = 'with MAIN: other = RelayModule("K5-8").mount(socket1=relay)\n'
    sheet = f'with Sheet("S"):\n    with power(P, ret=N):\n        {rows}\n'
    said = []
    for later in (again + sheet, sheet + again):
        _, built = build_all(tmp_path, text + later)
        said.append(sorted((f.code, f.message, str(f.hint)) for f in built.findings))
    assert said[0] == said[1]
    assert [code for code, _, _ in said[0]].count("mount-twice") == 1
    # A name that the relay doesn't have can mean any screw, so it hides the whole module.
    missed = "K1-4:4 is unconnected" in [message for _, message, _ in said[0]]
    assert missed == ("nope" not in rows and "coil[7]" not in rows)
    assert ("unknown-part" in [code for code, _, _ in said[0]]) != missed


@pytest.mark.parametrize("late", [False, True], ids=["mount above the rows", "mount below"])
@pytest.mark.parametrize("relays", [2, 3])
def test_rows_by_position_on_a_relay_in_two_modules_add_no_finding(
    tmp_path: Path, relays: int, late: bool
) -> None:
    def free(held: int) -> str:
        """Return a .spare() of the screws of the sockets after the first *held*, which have a relay."""
        screws = [f'"{4 * i + n}"' for i in range(4) for n in range(held + 1, 5)]
        return f".spare({', '.join(screws)})"

    others = "".join(f", socket{i}=RB105_DE()" for i in range(2, relays + 1))
    lamps = "".join(f'    H{i} = PilotLight("H{i}")\n' for i in range(1, relays + 1))
    text = HEAD + lamps + "    relay = RB105_DE()\n"
    text += f'    m = RelayModule("K1-4").mount(socket1=relay{others}){free(relays)}\n'
    again = f'with MAIN: other = RelayModule("K5-8").mount(socket1=relay){free(1)}\n'
    sheet = 'with Sheet("S"):\n    with power(P, ret=N):\n' + "".join(
        f"        load(m.coil[{i}])\n        with wire(m.ch[{i}]): load(H{i})\n"
        for i in range(1, relays + 1)
    )
    _, built = build_all(tmp_path, text + (sheet + again if late else again + sheet))
    assert [f.code for f in without_ratings(built.findings)] == ["mount-twice"]


@pytest.mark.parametrize(
    ("first", "second", "row"),
    [
        # A socket with a tag of its own has no part once its relay is lost.
        (
            'ADC_782_2C_SKT("K1").mount(relay)',
            'ADC_782_2C_SKT("K3").mount(relay)',
            "load(K1)",
        ),
        (
            'RelayModule("K1").mount(socket1=relay, socket2=RB105_DE())'
            '.spare("2..4", "6..8", "10..12", "14..16")',
            'RelayModule("K3").mount(socket1=relay).spare("2..4", "6..8", "10..12", "14..16")',
            "load(K1.coil[1])",
        ),
    ],
    ids=["the socket", "a coil by its position"],
)
def test_a_row_on_the_lost_relay_gives_no_finding_of_its_own(
    tmp_path: Path, first: str, second: str, row: str
) -> None:
    kind = "ADC_782_2C_24D" if "782" in first else "RB105_DE"
    head = f'{HEAD}    relay = {kind}()\n    K1 = {first}\n    H1 = PilotLight("H1")\n'
    again = f"with MAIN: K3 = {second}\n"
    rows = f'with Sheet("S"):\n    with power(P, ret=N): {row}; load(H1)\n'
    use = 'with Sheet("T"):\n    with power(P, ret=N): feed(K3)\n'
    for later in (again + rows + use, rows + again + use):
        _, built = build_all(tmp_path, head + later)
        found = [f.code for f in without_ratings(built.findings) if f.level == "error"]
        assert found == ["mount-twice"], later


def test_a_part_read_after_the_second_mount_hides_no_other_screw(tmp_path: Path) -> None:
    text = (
        HEAD
        + '    H1 = PilotLight("H1")\n    relay = RB105_DE()\n'
        + '    m = RelayModule("K1-4").mount(socket1=relay)\n'
    )
    read, again = "coil, ch = m.coil, m.ch\n", 'other = RelayModule("K5-8").mount(socket1=relay)\n'
    rows = (
        'with Sheet("S"):\n    with power(P, ret=N):\n        load(coil)\n'
        "        with wire(ch): load(H1)\n"
    )
    said = []
    for lines in (read + "with MAIN: " + again, "with MAIN: " + again + read):
        _, built = build_all(tmp_path, text + lines + rows)
        said.append(sorted((f.code, f.message) for f in built.findings))
    assert said[0] == said[1]
    # The empty sockets of the module have screws with no wire.
    assert ("unconnected-pin", "K1-4:2 is unconnected") in said[0]


def test_a_part_mounted_twice_hides_no_other_mistake(tmp_path: Path) -> None:
    text = generic(
        '    S = Suppressor()\n    H1 = PilotLight("H1")\n'
        '    C1 = Contactor("C1", aux="NO").mount(S)\n'
        '    C2 = Contactor("C2", aux="NO").mount(S).spare("poles")\n',
        "    with power(P, ret=N): load(C1); load(H1)\n",
    )
    _, built = build_all(tmp_path, text)
    found = without_ratings(built.findings)
    said = [f.message for f in found if f.code == "unconnected-pin"]
    poles = ["1L1", "2T1", "3L2", "4T2", "5L3", "6T3"]
    # The suppressor goes on A1 and A2. It explains nothing about any other pin.
    assert sorted(said) == sorted(
        f"{pin} is unconnected" for pin in [*(f"C1:{pole}" for pole in poles), "C2:13", "C2:14"]
    )
    assert sorted({f.code for f in found}) == ["contacts-unused", "mount-twice", "unconnected-pin"]


def test_a_part_in_a_variable_stays_the_same_part_when_a_relay_joins_the_module(
    tmp_path: Path,
) -> None:
    # The second relay plugs into the socket before the first one, so K1-4.coil[1] is its coil.
    text = generic(
        '    m = RelayModule("K1-4").mount(socket2=RB105_DE())\n'
        "    coil, contact = m.coil, m.ch\n"
        '    m.mount(socket1=RB105_DE()).spare("coil[1]", "ch[1]", "3..4", "7..8", "11..12")\n'
        '    m.spare("15..16")\n'
        '    H1 = PilotLight("H1")\n',
        "    with power(P, ret=N): load(coil)\n"
        '    with power(P, ret=N), wire(contact("5")): load(H1)\n',
    )
    _, built = build_all(tmp_path, text)
    assert without_ratings(built.findings) == []
    assert {end for wire in wires(built) for end in wire if "K1-4" in end} == {
        *("K1-4:6", "K1-4:2", "K1-4:14", "K1-4:10")
    }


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
