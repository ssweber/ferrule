"""Pushbuttons, e-stops, illuminated buttons and contact blocks.

A `Pushbutton` with `contacts=` is the quick form. An operator with
`ContactBlock`s mounted on it is the form for real parts: each block takes
the operator's tag, has a line of its own on the BOM, and prints its
position in front of its pins, as EN 50013 marks it.
"""

from __future__ import annotations

from pathlib import Path

import page_checks
import pytest
from refused import refused
from test_build import build_all, caret_text
from test_shapes import check_grid
from test_strips import wires
from ways import STYLES

import ferrule
from ferrule import symbols
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.grid.page import package
from ferrule.hardware.automationdirect import ECX1030, ECX1040

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import ECX1030, ECX1040, GCX3221_24, GCX3226_24
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
"""


def drawing(declarations: str, rows: str = "") -> str:
    """Return a drawing with *declarations* in Main and *rows* under one power(L1, ret=N) on sheet S."""
    text = HEAD + "with MAIN:\n" + declarations
    if rows:
        text += 'with Sheet("S"):\n    with power(L1, ret=N):\n' + rows
    return text


def problems(built: BuiltProject) -> list[tuple[str, str, str]]:
    return [(f.code, f.level, f.frames[0].label) for f in built.findings]


def parts(built: BuiltProject, tag: str) -> dict[str, tuple[tuple[str, ...], str]]:
    """Return the pins and the symbol of each part of device *tag*, by the name that rows use."""
    (device,) = [d for d in built.devices if d.tag == tag]
    return {p.name: (p.pins, p.symbol) for p in device.parts}


SEAL_IN = drawing(
    '    C1 = Contactor("C1", aux="NO").spare("poles")\n'
    '    PB1 = Pushbutton("PB1", "Start", contacts="NO")\n'
    '    PB2 = Pushbutton("PB2", "Stop", contacts="NC", color="red")\n'
    '    ES1 = EStop("ES1", "E-stop", contacts="NC NC").spare("contact[2]")\n',
    "        with wire(ES1.contact[1].nc, PB2.nc, Or(PB1, C1.aux)): load(C1)\n",
)


def test_a_start_stop_seal_in_row_wires_the_generic_buttons(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SEAL_IN)
    assert problems(built) == []
    assert wires(built) >= {
        ("L1", "ES1:11", "L1"),
        ("ES1:12", "PB2:11", "1"),
        ("PB2:12", "PB1:13", "2"),
        ("PB2:12", "C1:13", "2"),
        ("C1:14", "PB1:14", "3"),
        ("PB1:14", "C1:A1", "3"),
    }
    # EN 50013: the first digit is the position of the contact, the second its function.
    assert parts(built, "PB1") == {"contact[1]": (("13", "14"), "pushbutton")}
    assert parts(built, "PB2") == {"contact[1]": (("11", "12"), "pushbutton")}
    assert parts(built, "ES1") == {
        "contact[1]": (("11", "12"), "mushroom"),
        "contact[2]": (("21", "22"), "mushroom"),
    }


def test_an_estop_has_one_nc_contact_by_default_and_draws_the_mushroom(tmp_path: Path) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n    ES1 = EStop("ES1")\n',
        "        with wire(ES1.nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert ("L1", "ES1:11", "L1") in wires(built)
    assert parts(built, "ES1") == {"contact[1]": (("11", "12"), "mushroom")}


STACK = drawing(
    '    R1 = ControlRelay("R1").spare("contact")\n'
    '    R2 = ControlRelay("R2").spare("contact")\n'
    '    PB1 = Pushbutton("PB1", "Start").mount([ECX1040(), ECX1030()])\n',
    "        with wire(PB1.contact[1]): load(R1)\n        with wire(PB1.contact[2].nc): load(R2)\n",
)


def test_an_operator_with_two_stacked_blocks_numbers_each_by_its_position(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, STACK)
    assert problems(built) == []
    assert wires(built) >= {
        ("L1", "PB1:13", "L1"),
        ("PB1:14", "R1:A1", "1"),
        ("L1", "PB1:21", "L1"),
        ("PB1:22", "R2:A1", "2"),
    }
    assert parts(built, "PB1") == {
        "contact[1]": (("13", "14"), "pushbutton"),
        "contact[2]": (("21", "22"), "pushbutton"),
    }


def test_each_block_of_a_stack_takes_the_operators_tag_and_has_its_own_bom_line(
    tmp_path: Path,
) -> None:
    _, built = build_all(tmp_path, STACK)
    lines = [(part, kind, tags) for part, kind, _, _, _, tags in bom(built)]
    assert ("ECX1040", "ContactBlock", "PB1") in lines
    assert ("ECX1030", "ContactBlock", "PB1") in lines
    assert ("", "Pushbutton", "PB1") in lines


def test_two_identical_blocks_print_their_positions_and_do_not_clash(tmp_path: Path) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n'
        '    PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1040()]).spare("23", "24")\n',
        "        with wire(PB1.contact[1]): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "PB1") == {
        "contact[1]": (("13", "14"), "pushbutton"),
        "contact[2]": (("23", "24"), "pushbutton"),
    }


def test_a_lone_block_is_the_bare_name_of_its_operator(tmp_path: Path) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n'
        '    PB1 = Pushbutton("PB1").mount(ECX1040())\n',
        "        with wire(PB1): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert ("L1", "PB1:13", "L1") in wires(built)


def test_a_block_on_an_estop_replaces_its_default_contact_and_draws_the_mushroom(
    tmp_path: Path,
) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n    ES1 = EStop("ES1").mount(ECX1030())\n',
        "        with wire(ES1.nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "ES1") == {"contact[1]": (("11", "12"), "mushroom")}


@pytest.mark.parametrize(
    "declared",
    [
        'EStop("ES1")',
        'EStop("ES1").mount(ECX1030())',
        'EStop("ES1", contacts="NC")',
        'Pushbutton("ES1", contacts="NC")',
        'Pushbutton("ES1").mount(ECX1030())',
    ],
    ids=["default", "default-replaced", "written", "button", "button-block"],
)
def test_a_row_names_the_first_contact_alike_whether_a_block_brings_it_or_not(
    tmp_path: Path, declared: str
) -> None:
    text = drawing(
        f'    R1 = ControlRelay("R1").spare("contact")\n    ES1 = {declared}\n',
        "        with wire(ES1.contact[1].nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert list(parts(built, "ES1")) == ["contact[1]"]


@pytest.mark.parametrize("declared", ['EStop("ES1")', 'EStop("ES1").mount(ECX1030())'])
def test_a_bare_family_of_one_contact_names_the_one_part(tmp_path: Path, declared: str) -> None:
    text = drawing(
        f'    R1 = ControlRelay("R1").spare("contact")\n    ES1 = {declared}\n',
        "        with wire(ES1.contact.nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert ("L1", "ES1:11", "L1") in wires(built)


def test_a_momentary_mushroom_is_a_pushbutton_that_draws_the_mushroom(tmp_path: Path) -> None:
    # GCX3221: "22mm plastic momentary pushbutton with ... mushroom actuator" (tPIL-10). It does
    # not latch, so it is no e-stop.
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n    PB1 = GCX3221_24("PB1").spare("lamp")\n',
        "        with wire(PB1.nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "PB1") == {
        "contact[1]": (("11", "12"), "mushroom"),
        "lamp": (("X1", "X2"), "lamp_R"),
    }
    lines = [(part, kind) for part, kind, _, _, _, _ in bom(built)]
    assert ("GCX3221-24", "Pushbutton") in lines


def test_contacts_that_the_declaration_writes_count_and_the_blocks_number_on(
    tmp_path: Path,
) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n'
        '    PB1 = Pushbutton("PB1", contacts="NO").mount(ECX1030())\n',
        "        with wire(PB1.contact[1], PB1.contact[2].nc): load(R1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "PB1") == {
        "contact[1]": (("13", "14"), "pushbutton"),
        "contact[2]": (("21", "22"), "pushbutton"),
    }


def test_a_part_class_that_fixes_contacts_keeps_them_and_an_extra_block_numbers_on(
    tmp_path: Path,
) -> None:
    # GCX3226-24 ships with "one N.C. contact block" (tPIL-10), and the drawing adds an ECX1040.
    text = drawing(
        '    R1 = ControlRelay("R1").spare("contact")\n'
        '    R2 = ControlRelay("R2").spare("contact")\n'
        '    ES1 = GCX3226_24("ES1").mount(ECX1040()).spare("lamp")\n',
        "        with wire(ES1.contact[1].nc): load(R1)\n"
        "        with wire(ES1.contact[2]): load(R2)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "ES1") == {
        "contact[1]": (("11", "12"), "mushroom"),
        "lamp": (("X1", "X2"), "lamp_R"),
        "contact[2]": (("23", "24"), "mushroom"),
    }
    lines = [(part, kind, tags) for part, kind, _, _, _, tags in bom(built)]
    assert ("GCX3226-24", "EStop", "ES1") in lines
    assert ("ECX1040", "ContactBlock", "ES1") in lines


def test_a_subclass_that_restates_the_family_draws_its_contacts_and_blocks_alike(
    tmp_path: Path,
) -> None:
    text = HEAD + (
        "from ferrule.device import Each\n"
        "class MyStop(EStop):\n"
        "    contact = Each()\n"
        "with MAIN:\n"
        '    R1 = ControlRelay("R1").spare("contact")\n'
        '    ES1 = MyStop("ES1", contacts="NC").mount(ECX1030())\n'
        'with Sheet("S"):\n'
        "    with power(L1, ret=N):\n"
        "        with wire(ES1.contact[1].nc, ES1.contact[2].nc): load(R1)\n"
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert {symbol for _, symbol in parts(built, "ES1").values()} == {"contact"}


def test_an_illuminated_button_has_a_lamp_on_x1_x2_that_a_row_loads(tmp_path: Path) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1")\n'
        '    PB1 = Pushbutton("PB1", "Start", contacts="NO", color="green", lamp=True)\n',
        "        with wire(PB1): load(R1)\n        with wire(R1): load(PB1.lamp)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert wires(built) >= {("R1:14", "PB1:X1", "2"), ("N", "PB1:X2", "N")}
    assert parts(built, "PB1")["lamp"] == (("X1", "X2"), "lamp_G")


def test_a_button_without_lamp_has_no_lamp_part(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SEAL_IN)
    assert "lamp" not in parts(built, "PB1")


# ── Findings ──────────────────────────────────────────────────────────


def test_a_button_with_no_contacts_and_no_blocks_warns(tmp_path: Path) -> None:
    text = drawing('    PB1 = Pushbutton("PB1").spare()\n')
    _, built = build_all(tmp_path, text)
    assert problems(built) == [("no-contacts", "warning", "PB1 has no contacts")]
    (found,) = built.findings
    assert caret_text(found) == '"PB1"'
    assert found.hint == "write contacts= on PB1, or mount a contact block on it"


# A stack whose second block, an NC contact on 21-22, no row uses.
SPARE = drawing(
    '    R1 = ControlRelay("R1").spare("contact")\n'
    '    PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1030()]){tail}\n',
    "        with wire(PB1.contact[1]): load(R1)\n",
)


def hints(built: BuiltProject, code: str) -> list[str]:
    return sorted(f.hint for f in built.findings if f.code == code)


def test_the_hint_for_a_spare_block_pin_names_it_as_the_host_prints_it(tmp_path: Path) -> None:
    # With no pin wired, the contact is spare and the drawing says nothing of it.
    _, built = build_all(tmp_path, SPARE.format(tail=""))
    assert problems(built) == []
    _, built = build_all(tmp_path, SPARE.format(tail='.pin("21", L1)'))
    assert hints(built, "unconnected-pin") == [
        'connect it in a row, or declare PB1.pin("22", point), '
        'or PB1.spare("22") if it stays unwired',
    ]


def test_following_the_spare_hint_for_a_spare_block_pin_clears_it(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SPARE.format(tail='.spare("21", "22")'))
    assert problems(built) == []


def test_following_the_pin_hint_for_a_spare_block_pin_clears_it(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, SPARE.format(tail='.pin("21", L1).spare("22")'))
    assert problems(built) == []


def test_the_spare_connected_hint_names_a_block_pin_as_the_host_prints_it(
    tmp_path: Path,
) -> None:
    _, built = build_all(tmp_path, SPARE.format(tail='.spare("13", "21", "22")'))
    assert hints(built, "spare-connected") == ["remove 13 from .spare(), or remove its connection"]
    _, built = build_all(tmp_path, SPARE.format(tail='.spare("21", "22")'))
    assert hints(built, "spare-connected") == []


def test_the_pin_two_points_hint_names_a_block_pin_as_the_host_prints_it(
    tmp_path: Path,
) -> None:
    _, built = build_all(tmp_path, SPARE.format(tail='.pin("13", N).spare("21", "22")'))
    assert hints(built, "pin-two-points") == [
        "remove 13 from the .pin(), or change the connection to L1"
    ]
    _, built = build_all(tmp_path, SPARE.format(tail='.spare("21", "22")'))
    assert hints(built, "pin-two-points") == []


def record_error(tmp_path: Path, text: str) -> Finding:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    caught = refused(ferrule.record(path))
    return caught


def test_a_contacts_word_that_is_no_contact_is_an_option_value(tmp_path: Path) -> None:
    found = record_error(tmp_path, drawing('    PB1 = Pushbutton("PB1", contacts="NO XX")\n'))
    assert found.code == "option-value"
    assert caret_text(found) == 'contacts="NO XX"'


def test_a_contact_block_must_state_its_contacts(tmp_path: Path) -> None:
    found = record_error(tmp_path, drawing('    PB1 = Pushbutton("PB1").mount(ContactBlock())\n'))
    assert (found.code, found.frames[0].label, found.hint) == (
        "option-value",
        "ContactBlock needs contacts=, and the declaration leaves it out",
        'write its contacts in physical order, such as contacts="NO NC"',
    )


def test_the_ecx_blocks_follow_the_automationdirect_sheets() -> None:
    # plastic22mmmush.pdf, tPIL-10: ECX1030 is N.C. and ECX1040 is N.O. adcpilotselection.pdf,
    # tPIL-3: "Typical Wiring" marks N.C. 1-2 and N.O. 3-4.
    assert [str(one) for one in ECX1030._narrowed["contacts"]] == ["NC"]
    assert [str(one) for one in ECX1040._narrowed["contacts"]] == ["NO"]


# ── Pages ─────────────────────────────────────────────────────────────


def test_every_set_lists_the_pushbutton_and_the_mushroom() -> None:
    assert {"pushbutton", "mushroom"} <= symbols.NAMES


@pytest.mark.parametrize("text", [SEAL_IN, STACK], ids=["seal-in", "stack"])
def test_the_pages_of_the_buttons_pass_the_grid_checks(text: str) -> None:
    check_grid(text)


@pytest.mark.parametrize("preset", ["iec", "iec-level"])
@pytest.mark.parametrize("text", [SEAL_IN, STACK], ids=["seal-in", "stack"])
def test_the_iec_pages_of_the_buttons_pass_the_page_checks(
    tmp_path: Path, text: str, preset: str
) -> None:
    _, built = build_all(tmp_path, text)
    style = STYLES[preset]
    pages = package(built, style)
    assert pages.findings == ()
    assert page_checks.package_faults(built, pages, style) == []
    assert page_checks.silent_faults(pages) == []


# ── The stack limit of a GCX button ───────────────────────────────────


def gcx(blocks: str) -> str:
    """Return a GCX3226-24 with *blocks* mounted, and each of its contacts used."""
    count = 1 + blocks.count("(")
    return drawing(
        "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in range(count))
        + f'    ES1 = GCX3226_24("ES1").mount([{blocks}]).spare("lamp")\n',
        "".join(f"        with wire(ES1.contact[{n + 1}]): load(R{n})\n" for n in range(count)),
    )


def test_a_gcx_button_takes_two_blocks_behind_the_one_in_the_box(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, gcx("ECX1040(), ECX1040()"))
    assert "stack-depth" not in {f.code for f in built.findings}


def test_a_third_block_on_a_gcx_button_is_past_the_sheets_limit(tmp_path: Path) -> None:
    # "Any combination of contact blocks is allowed, up to a total of six (two blocks wide and
    # three blocks deep)": plastic22mmmush.pdf, Features.
    _, built = build_all(tmp_path, gcx("ECX1040(), ECX1040(), ECX1040()"))
    (found,) = [f for f in built.findings if f.code == "stack-depth"]
    assert (found.level, found.frames[0].label, found.hint) == (
        "warning",
        "ES1 has 3 contact blocks in one stack, and it takes 2",
        "mount at most 2 contact blocks on ES1",
    )
    assert caret_text(found) == '"ES1"'


@pytest.mark.parametrize(
    ("count", "hint"),
    [
        (1, "mount a contact block on ES1 for one more contact, or end "),
        (2, "use another part, or end "),
    ],
)
def test_the_hint_for_a_contact_in_two_rows_mounts_no_block_on_a_full_stack(
    tmp_path: Path, count: int, hint: str
) -> None:
    text = gcx(", ".join(["ECX1040()"] * count))
    extra = '    R9 = ControlRelay("R9").spare("contact")\n    ES1 = '
    text = text.replace("    ES1 = ", extra) + "        with wire(ES1.contact[2]): load(R9)\n"
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "contact-twice"]
    assert found.hint.startswith(hint)


def test_the_package_of_an_illuminated_button_reports_nothing(tmp_path: Path) -> None:
    text = drawing(
        '    R1 = ControlRelay("R1")\n'
        '    PB1 = Pushbutton("PB1", "Start", contacts="NO", lamp=True)\n',
        "        with wire(PB1): load(R1)\n        with wire(R1): load(PB1.lamp)\n",
    )
    _, built = build_all(tmp_path, text)
    assert package(built).findings == ()
