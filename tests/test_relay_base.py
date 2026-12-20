"""A relay in a base: the tag that it borrows, the screws that its wires land on, and its BOM line.

An RS4N-DE mounts four RB105-DE relays in its own `__post_init__`. The
relays have no tag of their own, so each takes the tag of the base.
Rows name a relay's parts on the base, as `K.coil[2]`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_mount import HEAD as MOUNT_HEAD
from test_resolve import reverse

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import RB105_DE, RS4N_DE
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MAIN:
"""

# The coil and the contact of the relay in K's second socket. Socket 2 puts the coil on
# screws 6 and 2, and the contact on 14 and 10 (tREL-13).
SECOND = (
    HEAD
    + '    K = RS4N_DE("K").spare("coil[1]", "coil[3]", "coil[4]", "ch[1]", "ch[3]", "ch[4]")\n'
    + '    R1 = ControlRelay("R1").spare("contact")\n'
    + 'with Sheet("S"):\n'
    + "    with power(P, ret=N): load(K.coil[2])\n"
    + "    with power(P): feed(K.ch[2])\n"
    + "    with power(K.ch[2], ret=N): load(R1)\n"
)
RELAY = (
    "RB105-DE",
    "ControlRelay",
    "Fuji Electric",
    "Fuji Electric card relay, socket mount, encapsulated, 24 VDC coil voltage, SPST, "
    "(1) N.O., 5A contact rating, 4-pin.",
)


def wires(built: BuiltProject) -> list[tuple[str, str]]:
    return sorted((str(w.start), str(w.end)) for w in built.wires)


def parts(built: BuiltProject, tag: str) -> dict[str, tuple[str, ...]]:
    """Return the pins that the page prints for each part of the device listed under *tag*."""
    (device,) = [d for d in built.devices if d.tag == tag]
    return {part.name: part.pins for part in device.parts}


def test_a_relay_in_a_base_lands_its_wires_on_the_screws(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SECOND)
    assert built.findings == []
    assert wires(built) == [
        ("K:10", "R1:A1"),
        ("N", "K:2"),
        ("N", "R1:A2"),
        ("P", "K:14"),
        ("P", "K:6"),
    ]
    # The page prints the screws beside the relay's symbols too.
    assert parts(built, "K")["coil[2]"] == ("6", "2")
    assert parts(built, "K")["ch[2]"] == ("14", "10")


def test_the_relays_are_listed_on_the_base_that_lends_them_its_tag(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SECOND)
    assert [d.tag for d in built.devices] == ["K", "R1"]
    (base,) = [d for d in built.devices if d.tag == "K"]
    assert [(d.tag, d.type, d.included_with) for d in base.fitted] == [("K", "RB105_DE", "K")] * 4


def test_a_relay_that_a_part_class_mounts_is_included_in_the_bom(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SECOND)
    lines = bom(built)
    base = next(i for i, line in enumerate(lines) if line[0] == "RS4N-DE")
    # The line after the base orders no relay, because the relays ship with it.
    assert lines[base + 1] == (*RELAY, "", "4 included with K")


def test_a_relay_that_the_drawing_mounts_is_ordered(tmp_path: Path) -> None:
    text = (
        HEAD
        + '    K = RelayModule("K").mount(socket2=RB105_DE())'
        + '.spare("1", "3", "4", "5", "7", "8", "9", "11", "12", "13", "15", "16")\n'
        + '    K.spare("ch")\n'
        + 'with Sheet("S"):\n'
        + "    with power(P, ret=N): load(K.coil)\n"
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert wires(built) == [("N", "K:2"), ("P", "K:6")]
    assert (*RELAY, "1", "K") in bom(built)


def test_a_relay_with_no_base_keeps_its_own_pins(tmp_path: Path) -> None:
    text = (
        HEAD
        + '    K1 = RB105_DE("K1").spare("ch")\n'
        + 'with Sheet("S"):\n'
        + "    with power(P, ret=N): load(K1)\n"
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert wires(built) == [("N", "K1:A2"), ("P", "K1:A1")]
    assert parts(built, "K1") == {"coil": ("A1", "A2"), "ch": ("13", "14")}
    assert (*RELAY, "1", "K1") in bom(built)


def test_a_return_pinned_on_the_base_reaches_the_coil_of_each_relay(tmp_path: Path) -> None:
    text = (
        HEAD
        + '    K = RS4N_DE("K").pin(Return, N).spare("ch[1]", "ch[2]", "ch[3]", "ch[4]")\n'
        + 'with Sheet("S"):\n'
        + "    with power(P):\n"
        + "".join(f"        load(K.coil[{n}])\n" for n in (1, 2, 3, 4))
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert [end for start, end in wires(built) if start == "N"] == ["K:1", "K:2", "K:3", "K:4"]


# ── polarity ────────────────────────────────────────────────────────────


def rs4n_across(rows: str) -> str:
    """Return a drawing with K's second coil across *rows*, on the rails of one 24 VDC supply."""
    return (
        HEAD.replace(
            "MAIN = ", 'V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")\nMAIN = '
        )
        + '    K = RS4N_DE("K").spare("coil[1]", "coil[3]", "coil[4]", "ch[1..4]")\n'
        + 'with Sheet("S"):\n'
        + f"    with power({rows}): load(K.coil[2])\n"
    )


def test_a_coil_of_an_rs4n_de_wired_the_wrong_way_round_is_reported(tmp_path: Path) -> None:
    # Socket 2 puts the coil on screws 6 (+) and 2 (-), as page tREL-13 marks them.
    _, built = build_all(tmp_path, rs4n_across("V0, ret=V24"))
    (found,) = [f for f in built.findings if f.code == "polarity"]
    # The coil is not polarized, but the message names it, because the row names it.
    assert found.message == (
        "K.suppressor[2], across K.coil[2], takes + on K:6 and - on K:2, but the rows wire K:6 "
        "to 0V and K:2 to 24V"
    )
    assert found.hint == "wire K:6 to 24V, and K:2 to 0V"
    assert caret_text(found) == "RS4N_DE"


def test_a_coil_of_an_rs4n_de_wired_the_right_way_round_is_not_reported(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, rs4n_across("V24, ret=V0"))
    assert built.findings == []


# ── a device with no tag that takes none ────────────────────────────────


UNTAGGED = {
    "mounted with no device": (
        HEAD + "    RB105_DE().spare()\n",
        [
            (
                "RB105_DE",
                "it is mounted with no device, so nothing gives it a tag",
                'give it a tag, such as RB105_DE("K1"), or mount it on the device that holds it',
            )
        ],
    ),
    "mounted with a device that has no tag": (
        HEAD + "    RelayModule().mount(socket1=RB105_DE()).spare()\n",
        [
            (
                "RelayModule",
                "no device that it is mounted with has a tag",
                'give one of them a tag, such as RelayModule("K1")',
            ),
            (
                "RB105_DE",
                "no device that it is mounted with has a tag",
                'give one of them a tag, such as RB105_DE("K1")',
            ),
        ],
    ),
    "mounted with two devices": (
        MOUNT_HEAD
        + "with MAIN:\n"
        + '    PB1 = Operator("PB1").mount([NOBlock(), EndBlock("B3")])\n',
        [
            (
                "NOBlock",
                "it is mounted with PB1 and B3, so it could take the tag of any of them",
                'give it a tag of its own, such as NOBlock("K1")',
            )
        ],
    ),
    "in a socket with no tag": (
        HEAD + "    RelaySocket().mount(Suppressor())\n",
        [
            (
                "RelaySocket",
                "no device that it is mounted with has a tag",
                'give one of them a tag, such as RelaySocket("K1")',
            ),
            (
                "Suppressor",
                "no device that it is mounted with has a tag",
                'give one of them a tag, such as Suppressor("K1")',
            ),
        ],
    ),
}


@pytest.mark.parametrize(("text", "expected"), list(UNTAGGED.values()), ids=list(UNTAGGED))
def test_a_device_with_no_tag_that_borrows_none_is_reported(
    tmp_path: Path, text: str, expected: list[tuple[str, str, str]]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    found = [f for f in project.findings if f.code == "untagged"]
    assert [(caret_text(f), f.message, f.hint) for f in found] == expected
    # Each case declares the devices with no tag on its last line.
    assert {f.where.line for f in found} == {len(text.splitlines())}


# ── order ───────────────────────────────────────────────────────────────


def test_reversing_every_order_changes_no_screw_that_a_relay_lands_on(tmp_path: Path) -> None:
    # A jumper joins the screws on one side of K's contacts in a loop through R1, and the
    # row through ch[2] comes from another rail. The relays in K share its tag, and the
    # build reads them in the order of their sockets, so each point keeps its name.
    text = (
        HEAD.replace(
            'P, N = Rail.supply("P", neutral="N", volts="24vdc")',
            'P, N, M = Rail.supply("P", "N", "M", volts="24vac")',
        )
        + '    K = RS4N_DE("K").spare("1", "2", "3", "4", "5", "6", "7", "8", "11", "12")\n'
        + "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in (1, 2, 3))
        + '    K.pin("13..16", R1["A1"], jumpered=True)\n'
        + '    R1.pin("A1", K["16"])\n'
        + 'with Sheet("S"):\n'
        + "    with power(P, ret=N):\n"
        + "        with wire(K.ch[1]): load(R2)\n"
        + "    with power(M, ret=N):\n"
        + "        with wire(K.ch[2]): load(R3)\n"
        + "    with power(P, ret=N): load(R1)\n"
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    forward = ferrule.build(ferrule.record(path))
    backward = ferrule.build(reverse(ferrule.record(path)))
    assert "linked-apart" in [f.code for f in forward.findings]
    assert wires(forward) == wires(backward)
    assert points(forward) == points(backward)
    assert sorted(f.code for f in forward.findings) == sorted(f.code for f in backward.findings)


def points(built: BuiltProject) -> list[tuple[str, list[str]]]:
    """Return each point's id with its pins, sorted."""
    return sorted((str(p.id), sorted(map(str, p.pins))) for p in built.points)
