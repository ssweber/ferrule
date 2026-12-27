"""How many wires a device screw accepts: `Pin("1", wires=4)` and the `screw-full` warning."""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import class_mistake
from test_build import build_text, caret_text
from test_resolve import both_orders, shuffled
from test_ret import R1, R2, R3, panel
from test_screws import COMMONS
from test_strips import build_any, wires

import ferrule
from ferrule.built import BuiltProject
from ferrule.parts import Contact, Earth, Load, Pin, Return, Through

PIN_N1 = ".pin(Return, N1)"
R1N, R2N, R3N = (r + PIN_N1 for r in (R1, R2, R3))
R4N = R1N.replace("R1", "R4")


def typed(body: str, devices: str, sheet: str, after: str = "") -> str:
    """Return a drawing that declares the device type `Own`, whose class body is *body*."""
    text = panel(devices, sheet, after)
    head = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import Device\n"
        "from ferrule.parts import Contact, Jumper, Load, Pin, Port\n"
    )
    own = "@dataclass(kw_only=True)\nclass Own(Device):\n" + "".join(
        f"    {line}\n" for line in body.splitlines()
    )
    return head + text.replace("MAIN = ", own + "MAIN = ", 1)


def full(built: BuiltProject) -> list[str]:
    """Return the message of each screw-full warning."""
    found = [f for f in built.findings if f.code == "screw-full"]
    assert {f.level for f in found} <= {"warning"}
    return [f.message for f in found]


def has(screw: str, wires: int, accepts: int = 2) -> str:
    return f"{screw} has {wires} wires, and the screw accepts {accepts}."


OWN = 'contact = Contact(no=("1", {pin}), default=True)'
# The rows name the screw D1:2, so the build keeps all their wires on it and does not chain
# them. test_chain.py tests the chain.
FROM_OWN = 'with power(P): feed(D1)\nwith power(D1["2"]):\n'
# Rows from a named point. A Port pin holds no loose wire, so the build chains none of them.
FROM_X = "with power(P):\n    with wire(D1) as X: ...\nwith power(X):\n"


def own(pin: str, loads: int = 3) -> str:
    """Return a drawing where *loads* relays start from D1:2, which the type writes as *pin*."""
    relays = [R1N, R2N, R3N, R4N][:loads]
    rows = "".join(f"    load(R{n})\n" for n in range(1, loads + 1))
    return typed(OWN.format(pin=pin), 'D1 = Own("D1")\n' + "\n".join(relays), FROM_OWN + rows)


def linked(*relays: str) -> str:
    """Return a drawing with R5's linked terminals 1 to 4 on N1. *relays* return to R5:2."""
    tags = [relay.split(" = ")[0] for relay in relays]
    pins = "\n".join(f'{tag}.pin(Return, R5["2"])' for tag in tags)
    return panel(
        f'{COMMONS}\nR5.pin("1..4", N1, jumpered=True)\n' + "\n".join(relays) + f"\n{pins}",
        "with power(P):\n" + "\n".join(f"    load({tag})" for tag in tags),
    )


# Each drawing, and its screw-full messages.
COUNTED: dict[str, tuple[str, list[str]]] = {
    "two wires": (own('"2"', 2), []),
    "three wires": (own('"2"'), [has("D1:2", 3)]),
    "four wires": (own('"2"', 4), [has("D1:2", 4)]),
    "a pin that accepts three": (own('Pin("2", wires=3)'), []),
    "a pin that accepts three, with four wires": (
        own('Pin("2", wires=3)', 4),
        [has("D1:2", 4, 3)],
    ),
    "a pin that accepts one": (own('Pin("2", wires=1)', 2), [has("D1:2", 2, 1)]),
    "a Return pin that accepts three": (
        typed(
            'coil = Load("A1", Return("A2", wires=3), default=True)',
            f'D1 = Own("D1")\n{R1}\n{R2}',
            'with power(P, ret=N1): load(D1)\nwith power(P, ret=D1["A2"]):\n'
            "    load(R1)\n    load(R2)",
        ),
        [],
    ),
    "a Return pin that accepts two": (
        typed(
            'coil = Load("A1", Return("A2"), default=True)',
            f'D1 = Own("D1")\n{R1}\n{R2}',
            'with power(P, ret=N1): load(D1)\nwith power(P, ret=D1["A2"]):\n'
            "    load(R1)\n    load(R2)",
        ),
        [has("D1:A2", 3)],
    ),
    "wires from a named screw": (
        panel(
            f"{R1N}\n{R2N}\n{R3N}",
            'with power(P): load(R1)\nwith power(R1["A1"]):\n    load(R2)\n    load(R3)',
        ),
        [has("R1:A1", 3)],
    ),
    "wires of .pin()": (
        panel(
            f'{R1N}\n{R2}\n{R3}\nR2.pin(Return, R1["A2"])\nR3.pin(Return, R1["A2"])',
            "with power(P):\n    load(R1)\n    load(R2)\n    load(R3)",
        ),
        [has("R1:A2", 3)],
    ),
    "wires of ret=": (
        panel(
            f"{R1N}\n{R2}\n{R3}",
            'with power(P): load(R1)\nwith power(P, ret=R1["A2"]):\n    load(R2)\n    load(R3)',
        ),
        [has("R1:A2", 3)],
    ),
    # A wire of a rail does not end on a screw, so many returns on N1 are no finding.
    "a rail": (
        panel(
            f"{R1N}\n{R2N}\n{R3N}\n{R4N}",
            "with power(P):\n    load(R1)\n    load(R2)\n    load(R3)\n    load(R4)",
        ),
        [],
    ),
    "earth wires": (
        typed(
            'ground = Earth("G", wires=1)\ncoil = Load("1", Return("2"), default=True)',
            'PE = Rail.earth("PE")\nA1 = Own("A1").pin(Return, N1).pin(Earth, PE)\n'
            'A2 = Own("A2").pin(Return, N1).pin(Earth, A1["G"])',
            "with power(P):\n    load(A1)\n    load(A2)",
        ),
        [has("A1:G", 2, 1)],
    ),
    # R5:2 has two supplied links beside its wires. Only the wires count.
    "two wires beside supplied links": (linked(R1, R2), []),
    "three wires beside supplied links": (linked(R1, R2, R3), [has("R5:2", 3)]),
    # The wire list shows a jumper that the type declares, so it counts as a wire. The wires
    # of R1 and R2 start at pin 3.
    "a jumper of the type": (
        typed(
            'contact = Contact(no=("1", "2"), default=True)\nother = Pin("3")\n'
            'link = Jumper("2", "3")',
            f'D1 = Own("D1")\n{R1N}\n{R2N}',
            'with power(P): feed(D1)\nwith power(D1["3"]):\n    load(R1)\n    load(R2)',
        ),
        [has("D1:3", 3)],
    ),
    "a labeled supply output": (
        panel(
            'PE = Rail.earth("PE")\n'
            f'PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE).spare("-")\n{R1N}\n{R2N}\n{R3N}',
            'with power(PWS1.pos("24vdc")):\n    load(R1)\n    load(R2)\n    load(R3)\n'
            "with power(P, N1, N2): load(PWS1)",
        ),
        [],
    ),
    # The pins of a Port hold no loose wire.
    "a port": (
        typed(
            'eth = Port("2")\ncontact = Contact(no=("1", "2"), default=True)',
            f'D1 = Own("D1")\n{R1N}\n{R2N}\n{R3N}',
            FROM_X + "    load(R1)\n    load(R2)\n    load(R3)",
        ),
        [],
    ),
    "two screws of one device": (
        typed(
            'a = Contact(no=("1", "2"))\nb = Contact(no=("3", "4"))',
            f'D1 = Own("D1")\n{R1N}\n{R2N}\n{R3N}\n{R4N}\n'
            + "\n".join(R1N.replace("R1", f"R{n}") for n in (5, 6)),
            "with power(P):\n    feed(D1.a)\n    feed(D1.b)\n"
            'with power(D1["2"]):\n    load(R1)\n    load(R2)\n    load(R3)\n'
            'with power(D1["4"]):\n    load(R4)\n    load(R5)\n    load(R6)',
        ),
        [has("D1:2", 3), has("D1:4", 3)],
    ),
}


@pytest.mark.parametrize(("text", "messages"), COUNTED.values(), ids=COUNTED)
def test_a_screw_with_more_wires_than_it_accepts(
    tmp_path: Path, text: str, messages: list[str]
) -> None:
    _, built = build_any(tmp_path, text)
    assert full(built) == messages
    assert not built.errors


@pytest.mark.parametrize("text", [c[0] for c in COUNTED.values()], ids=COUNTED)
def test_the_count_is_the_wires_of_the_wire_list(tmp_path: Path, text: str) -> None:
    _, built = build_any(tmp_path, text)
    for message in full(built):
        screw = message.split(" has ")[0]
        listed = [w for w in built.wires if screw in (str(w.start), str(w.end))]
        assert message.startswith(f"{screw} has {len(listed)} wires,")


def test_the_warning_shows_the_wires_and_says_how_to_fix_it(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, own('"2"'))
    (finding,) = built.findings
    assert (finding.code, finding.level) == ("screw-full", "warning")
    assert [caret_text(finding, n) for n in range(len(finding.frames))] == [
        "R1",
        "R2",
        "R3",
    ]
    assert finding.hint == (
        'move a wire to a terminal, start one of the wires at another screw, such as R1["A1"], '
        'or write Pin("2", wires=3) in the type Own if the screw accepts that many'
    )


def test_the_hint_names_no_screw_when_none_has_room(tmp_path: Path) -> None:
    # Each relay's coil input accepts one wire, so no wire can start there.
    text = own('"2"').replace(
        "MAIN = ",
        '@dataclass(kw_only=True)\nclass OneWire(ControlRelay):\n    a1 = Pin("A1", wires=1)\n'
        "MAIN = ",
        1,
    )
    text = text.replace('ControlRelay("R', 'OneWire("R')
    _, built = build_any(tmp_path, text)
    (finding,) = built.findings
    assert finding.hint == (
        'move a wire to a terminal, or write Pin("2", wires=3) in the type Own if the screw '
        "accepts that many"
    )


def test_the_hint_names_the_function_of_the_pin(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, COUNTED["a Return pin that accepts two"][0])
    (finding,) = [f for f in built.findings if f.code == "screw-full"]
    assert 'write Return("A2", wires=3) in the type Own' in finding.hint


def test_a_chain_from_screw_to_screw_has_no_warning(tmp_path: Path) -> None:
    text = panel(
        f"{R1N}\n{R2N}\n{R3N}\n{R4N}",
        "with power(P): load(R1)\n"
        + "\n".join(f'with power(R{n}["A1"]): load(R{n + 1})' for n in (1, 2, 3)),
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []


@pytest.mark.parametrize("wrong", ["0", "-1", "True", '"2"', "2.0", 'float("inf")'])
def test_a_wrong_number_is_one_finding(tmp_path: Path, wrong: str) -> None:
    text = own(f'Pin("2", wires={wrong})')
    _, built = build_any(tmp_path, text)
    (finding,) = built.findings
    assert (finding.code, finding.level) == ("pin-wires", "error")
    assert "is not a number of wires" in finding.message
    assert caret_text(finding) == f"wires={wrong}"
    assert finding.hint == "write how many wires the screw accepts, such as wires=4"


@pytest.mark.parametrize("wrong", [0, -1, True, "2", 2.0, float("inf")])
def test_a_wrong_number_outside_a_recording(wrong: object) -> None:
    with pytest.raises(TypeError, match=r"Pin\(wires=\.\.\.\): .* is not a number of wires"):
        Pin("1", wires=wrong)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match=r"Return\(wires=\.\.\.\)"):
        Return("1", wires=wrong)  # ty: ignore[invalid-argument-type]


def test_how_many_wires_a_pin_accepts() -> None:
    assert Pin("1").accepts == 2
    assert Pin("1", wires=4).accepts == 4
    assert Earth("PE", wires=3).accepts == 3


MERGED = {
    "the part and then the list": 'contact = Contact(no=("1", {pin}))\nterminals = ("1", "2")',
    "the list and then the part": 'contact = Contact(no=("1", "2"))\nterminals = ("1", {pin})',
    "an attribute of its own": 'contact = Contact(no=("1", "2"))\nscrew = {pin}',
    "two parts with the same pin": 'a = Contact(no=("1", {pin}))\nb = Contact(no=("3", "2"))',
}


@pytest.mark.parametrize("body", MERGED.values(), ids=MERGED)
def test_the_number_survives_the_merge_of_a_pin(tmp_path: Path, body: str) -> None:
    sheet = 'with power(P): feed(D1.{name})\nwith power(D1["2"]):\n'
    name = "a" if "a = " in body else "contact"
    text = typed(
        body.format(pin='Pin("2", wires=3, confirmed=False)'),
        f'D1 = Own("D1").spare("3")\n{R1N}\n{R2N}\n{R3N}\n{R4N}'
        if name == "a"
        else f'D1 = Own("D1")\n{R1N}\n{R2N}\n{R3N}\n{R4N}',
        sheet.format(name=name) + "    load(R1)\n    load(R2)\n    load(R3)\n    load(R4)",
    )
    _, built = build_any(tmp_path, text)
    assert full(built) == [has("D1:2", 4, 3)]


def test_a_subclass_sets_the_number_of_a_shipped_type(tmp_path: Path) -> None:
    body = 'a2 = Return("A2", wires=3)'
    text = typed(
        body,
        f'D1 = Own("D1")\n{R1}\n{R2}',
        'with power(P, ret=N1): load(D1.coil)\nwith power(P, ret=D1["A2"]):\n'
        "    load(R1)\n    load(R2)",
        "",
    ).replace("class Own(Device)", "class Own(ControlRelay)")
    text = text.replace('Own("D1")', 'Own("D1").spare("contact")')
    _, built = build_any(tmp_path, text)
    assert built.findings == []


# The catalog types whose parts depend on the declaration: the arguments of a declaration,
# and a pin to set the number on.
DEFINED = {
    "Breaker": [("poles=3", "1")],
    "Fuse": [("poles=3", "1")],
    "Reactor": [("poles=3", "A1")],
    "FootSwitch": [('contacts="NO NC"', "13")],
    "PowerSupply": [("", "N"), ("phases=3", "L2")],
    "Transformer": [('primary="480vac", secondary="24vac"', "X2")],
    "RelayModule": [("", "2")],
    "RS4N_DE": [("", "6")],
    "RB105_DE": [("", "14")],
    "RelaySocket": [("", "14")],
    "ControlRelay": [("", "14"), ('contacts="DPDT"', "24")],
    "C0_10DD2E_D": [("", "C1")],
    "C0_04THM": [("", "Common-1")],
    "C0_04AD_1": [("", "0V-1")],
    "C0_16ND3": [("", "C1")],
    "C0_16TD2": [("", "V1")],
    "Contactor": [('aux="NO"', "A2")],
    "AuxBlock": [('aux="NO NC"', "53")],
    "TimerRelay": [('on_delay="5 s"', "18"), ('off_delay="5 s", contacts="SPDT"', "24")],
    "TimerBlock": [('on_delay="5 s"', "55"), ('off_delay="5 s"', "57")],
    "Motor": [('speed_switch="NO"', "T1")],
    "Sensor": [("", "BK"), ('contacts="NO NC"', "BK")],
    "Sensor2W": [('contacts="NC"', "BN")],
    "Cordset": [("connector=M12_4", "BK")],
    "Extension": [("connector=M8_3", "4")],
    "Selector": [('positions="OFF ON", contacts="ON"', "14")],
    "ContactBlock": [('contacts="NO"', "3"), ('contacts="NC"', "2")],
    "ZL_C0_CBL20": [("", "P1-1")],
}


def catalog_with_define() -> set[str]:
    """Return the name of each catalog type that writes its own `define()`."""
    from ferrule.hardware import automationdirect, generic

    return {
        name
        for module in (generic, automationdirect)
        for name in module.__all__
        if "define" in vars(getattr(module, name))
    }


def subclassed(kind: str, args: str, pin: str) -> str:
    """Return a drawing with a device of *kind* and one of a subclass that repeats *pin*."""
    return (
        "from dataclasses import dataclass\n"
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import *\n"
        "from ferrule.parts import Pin\n"
        "@dataclass(kw_only=True)\n"
        f"class Big({kind}):\n"
        f'    extra = Pin("{pin}", wires=3)\n'
        'with Location("Main"):\n'
        f'    A = {kind}("A", {args}).spare()\n'
        f'    B = Big("B", {args}).spare()\n'
    )


def test_the_list_holds_every_catalog_type_with_a_define() -> None:
    assert catalog_with_define() == set(DEFINED)


# The types that fix the number of wires on the pin. A cordset's lead takes one.
FIXED = {"Cordset"}


@pytest.mark.parametrize(
    ("kind", "args", "pin"),
    [
        (kind, args, pin)
        for kind, cases in DEFINED.items()
        if kind not in FIXED
        for args, pin in cases
    ],
)
def test_a_subclass_sets_the_number_on_a_catalog_type(
    tmp_path: Path, kind: str, args: str, pin: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(subclassed(kind, args, pin), encoding="utf-8")
    # An RS4N_DE also records the four relays that it ships.
    plain, big = [d for d in ferrule.record(path).devices if d.included_with is None]
    assert big.pins[pin].wires == 3
    # The subclass changes nothing else: the same pins, in the same order.
    assert list(big.pins) == list(plain.pins)
    others = {name: p for name, p in big.pins.items() if name != pin}
    assert others == {name: p for name, p in plain.pins.items() if name != pin}


@pytest.mark.parametrize("kind", sorted(FIXED))
def test_a_subclass_cannot_change_a_number_that_the_type_fixes(tmp_path: Path, kind: str) -> None:
    args, pin = DEFINED[kind][0]
    path = tmp_path / "panel.py"
    path.write_text(subclassed(kind, args, pin), encoding="utf-8")
    assert f"pin {pin} has two numbers of wires" in class_mistake(ferrule.record(path))


@pytest.mark.parametrize("kind", DEFINED)
def test_a_subclass_pin_that_the_type_lacks_is_not_dropped(tmp_path: Path, kind: str) -> None:
    args, pin = DEFINED[kind][0]
    path = tmp_path / "panel.py"
    path.write_text(subclassed(kind, args, pin).replace(f'"{pin}"', '"ZZ"', 1), encoding="utf-8")
    # A type that lists its terminals refuses the pin, and so does a type that lists its
    # faces. Any other type gets the pin, and a drawing that uses the device then reports
    # it as unconnected.
    refuses = {"PowerSupply": "ZZ is in no list"} | dict.fromkeys(
        ("RelayModule", "RS4N_DE", "C0_10DD2E_D", "C0_04THM", "C0_04AD_1", "C0_16ND3", "C0_16TD2"),
        "does not list ZZ",
    )
    if kind in refuses:
        assert refuses[kind] in class_mistake(ferrule.record(path))
    else:
        _, big = ferrule.record(path).devices
        assert big.pins["ZZ"].wires == 3


def test_the_hint_names_a_subclass_of_a_catalog_type(tmp_path: Path) -> None:
    text = panel(
        f"{R1N}\n{R2}\n{R3}",
        'with power(P): load(R1)\nwith power(P, ret=R1["A2"]):\n    load(R2)\n    load(R3)',
    )
    _, built = build_any(tmp_path, text)
    (finding,) = built.findings
    assert 'write Return("A2", wires=3) in a subclass of ControlRelay if' in finding.hint


def test_a_wrong_number_on_a_copied_pin_is_one_finding(tmp_path: Path) -> None:
    # confirmed=False copies each pin of the part, and the copy must not report again.
    body = 'contact = Contact(no=("1", Pin("2", wires=0)), default=True, confirmed=False)'
    text = typed(body, f'D1 = Own("D1")\n{R1N}', FROM_OWN + "    load(R1)")
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["pin-wires"]


def test_two_numbers_on_one_pin(tmp_path: Path) -> None:
    text = own('Pin("2", wires=3)').replace(
        "default=True)\n", 'default=True)\n    other = Pin("2", wires=4)\n', 1
    )
    assert "pin 2 has two numbers of wires: 3 and 4" in class_mistake(build_any(tmp_path, text))


def test_a_wrong_number_beside_a_right_one(tmp_path: Path) -> None:
    text = own('Pin("2", wires=0)').replace(
        "default=True)\n", 'default=True)\n    other = Pin("2", wires=4)\n', 1
    )
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["pin-wires"]


def test_the_number_changes_no_wire_point_number_or_lock(tmp_path: Path) -> None:
    results = []
    for pin in ('"2"', 'Pin("2", wires=3)', 'Pin("2", wires=1)'):
        folder = tmp_path / str(len(results))
        folder.mkdir()
        path, built = build_text(folder, own(pin), "panel.py")
        ferrule.write_lock(built)
        points = {(p.name, p.origin, frozenset(p.pins)) for p in built.points}
        lock = path.with_name("ferrule.lock").read_text(encoding="utf-8")
        results.append((wires(built), points, lock))
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize("name", COUNTED)
def test_the_order_changes_nothing(tmp_path: Path, name: str) -> None:
    text = COUNTED[name][0]
    forward, backward = both_orders(tmp_path, text)
    assert forward == backward
    forward, mixed = shuffled(tmp_path, text, 2)
    assert forward == mixed


def test_parts_keep_the_number() -> None:
    contact = Contact(no=("1", Pin("2", wires=3)), confirmed=False)
    assert [p.wires for p in contact.pins] == [None, 3]
    assert [p.confirmed for p in contact.pins] == [False, False]
    assert [p.wires for p in Through("1", Pin("2", wires=3)).pins] == [None, 3]
    assert [p.wires for p in Load("1", Return("2", wires=3)).pins] == [None, 3]
