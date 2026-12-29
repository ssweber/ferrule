"""The colors of the cores of a cable, which `Cable(colors=[...])` or its class states."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text

from ferrule.wirelist import wire_list

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Colors")
MAIN, MACH = Location("Main"), Location("Machine")
{cable}
with MAIN:
    P, M = Rail.supply("P", neutral="M", volts="24vdc")
with MACH:
    H1 = Horn("H1")
with Sheet("Rows"):
    with power(P, ret=M), wire(W1[1]): load(H1)
"""


def built_with(tmp_path: Path, cable: str):
    return build_all(tmp_path, PANEL.format(cable=cable))[1]


def core_colors(built) -> set[str]:
    """Return the color that the wire list has for each wire on a core of W1."""
    return {row.color for row in wire_list(built) if "W1" in row.start + row.end}


def test_the_wire_list_has_the_color_of_the_core(tmp_path: Path) -> None:
    built = built_with(
        tmp_path, 'W1 = Cable("W1", cores=3, colors=["BK"] * 2 + ["GN"], ends=(MAIN, MACH))'
    )
    (cable,) = built.cables
    assert cable.colors == {"1": "BK", "2": "BK", "3": "GN"}
    assert [cable.printed(core) for core in cable.cores] == [("1", "BK"), ("2", "BK"), ("3", "GN")]
    assert core_colors(built) == {"BLK"}


def test_a_class_states_the_colors_of_its_cores(tmp_path: Path) -> None:
    kind = 'class Four(Cable):\n    cores = (1, "GNYE")\n    colors = ("BK", "GN/YE")\n'
    built = built_with(tmp_path, kind + 'W1 = Four("W1", ends=(MAIN, MACH))')
    (cable,) = built.cables
    # A core whose marking is its color prints it once.
    assert [cable.printed(core) for core in cable.cores] == [("1", "BK"), ("GNYE",)]
    assert core_colors(built) == {"BLK"}
    assert [f.code for f in built.findings if f.level != "info"] == []


def test_without_colors_a_core_has_only_its_marking(tmp_path: Path) -> None:
    built = built_with(tmp_path, 'W1 = Cable("W1", cores=[1, "BU"], ends=(MAIN, MACH))')
    (cable,) = built.cables
    assert cable.colors == {}
    assert [cable.printed(core) for core in cable.cores] == [("1",), ("BU",)]
    assert core_colors(built) == {""}


@pytest.mark.parametrize(
    ("stated", "code", "label", "hint", "caret", "kept"),
    [
        (
            'cores=4, colors=["BK", "WH", "RD"]',
            "cable-colors",
            "3 colors for 4 cores",
            "state one color for each core",
            'colors=["BK", "WH", "RD"]',
            {},
        ),
        (
            'colors=["BK", "WH"]',
            "cable-colors",
            "2 colors for a cable with no cores=",
            "add cores=2",
            'colors=["BK", "WH"]',
            {},
        ),
        (
            'cores=2, colors="BK"',
            "cable-colors",
            "'BK' is not a list of colors",
            'list one color for each core, such as colors=["BK", "WH"]',
            'colors="BK"',
            {},
        ),
        (
            'cores=[1, "BN"], colors=["BK", "BU"]',
            "cable-colors",
            "the core BN is BRN by its marking, and not BU",
            'write "BN" as the color of that core',
            'colors=["BK", "BU"]',
            {"1": "BK"},
        ),
        (
            'cores=2, colors=["BK", "BLEU"]',
            "color-unknown",
            "'BLEU' is not a color",
            'write "BLU"',
            '"BLEU"',
            {"1": "BK", "2": "BLEU"},
        ),
    ],
)
def test_a_mistake_in_the_colors_is_a_warning(
    tmp_path: Path, stated: str, code: str, label: str, hint: str, caret: str, kept: dict[str, str]
) -> None:
    cable = f'W1 = Cable("W1", {stated}, ends=(MAIN, MACH))'
    text = PANEL.format(cable=cable)
    if "cores" not in stated:
        text = text.replace(", wire(W1[1])", "")
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code in ("cable-colors", "color-unknown")]
    assert (found.code, found.level, found.frames[0].label) == (code, "warning", label)
    assert str(found.hint).startswith(hint)
    assert caret_text(found) == caret
    assert built.cables[0].colors == kept


@pytest.mark.parametrize(
    ("body", "keyword", "code", "label"),
    [
        ("cores = 2\n    colors = ('BK',)", "", "cable-colors", "1 color for 2 cores"),
        ("cores = 1\n    colors = ('BLEU',)", "", "color-unknown", "'BLEU' is not a color"),
        ("cores = 1\n    colors = ('BK',)", ", colors=['WH']", "cable-colors", "Own states its"),
    ],
)
def test_a_mistake_in_the_colors_of_a_class_keeps_the_cable(
    tmp_path: Path, body: str, keyword: str, code: str, label: str
) -> None:
    text = f'class Own(Cable):\n    {body}\nW1 = Own("W1"{keyword}, ends=(MAIN, MACH))\n'
    built = built_with(tmp_path, text + 'W2 = Own("W2", ends=(MAIN, MACH))')
    (found,) = [f for f in built.findings if f.code == code]
    assert (found.level, label in found.message) == ("warning", True)
    assert [cable.tag for cable in built.cables] == ["W1", "W2"]


def test_wrong_cores_give_no_second_finding(tmp_path: Path) -> None:
    built = built_with(
        tmp_path, 'W1 = Cable("W1", cores=[1, 1], colors=["BK", "WH"], ends=(MAIN, MACH))'
    )
    assert [f.code for f in built.findings if f.code.startswith("cable")] == ["cable-cores"]


@pytest.mark.parametrize("colors", ['["OG", "BU"]', '["OG"] * 8'])
def test_a_link_between_two_ports_takes_no_colors(tmp_path: Path, colors: str) -> None:
    text = f"""\
from ferrule import *
from ferrule.hardware.generic import *
Project("Link")
with Location("Main"): A = HMI("A").spare()
with Location("Door"): B = HMI("B").spare()
E1 = Cable("E1", cores=8, colors={colors}, ends=(A.ethernet, B.ethernet))
with Sheet("Cables", show=[E1]): ...
"""
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "cable-colors"]
    assert found.level == "warning"
    assert "a link between two ports" in found.frames[0].label
    assert "remove colors=" in str(found.hint)
