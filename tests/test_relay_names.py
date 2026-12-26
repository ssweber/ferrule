"""The names of the relays in a module: `relays="R5..R8"`, the rows, the pages, the lists and the findings."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

import page_checks
import pytest
from refused import class_mistake
from test_build import caret_text
from test_shapes import check_grid
from ways import WAYS

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.fieldlist import field_list
from ferrule.grid.page import Package, package
from ferrule.iolist import io_list
from ferrule.quantities import Wrong
from ferrule.relays import relay_names
from ferrule.wirelist import wire_list

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_10DD2E_D, RB105_DE, RS4N_DE
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load
from ferrule.relays import RelayOption
P, N = Rail.supply("P", neutral="N", volts="24vdc")
MAIN = Location("Main")
with MAIN:
    L1 = PilotLight("L1")
"""

NAMES = "R5, R6, R7, R8 = module.relays"
SPARE = '.spare("coil[2..4]", "ch[2..4]")'
MODULE = f'module = RS4N_DE("R5-8", relays="R5..R8"){SPARE}'

# A module of two relays, each with two changeover contacts, built into the type.
OWN = """\
@dataclass(kw_only=True)
class TwoRelays(Device):
    relays: RelayOption = RelayOption(None)
    moves = {"coil[1]": ("ch[1]", "ch[2]"), "coil[2]": ("ch[3]", "ch[4]")}
    def define(self):
        parts = super().define()
        for n in (1, 2):
            parts[f"coil[{n}]"] = Load(f"{n}A1", Return(f"{n}A2"))
        for n in (1, 2, 3, 4):
            parts[f"ch[{n}]"] = Contact(no=(f"{n}1", f"{n}4"), nc=(f"{n}1", f"{n}2"))
        return parts
"""


def drawing(declared: str, *rows: str, before: str = "") -> str:
    """Return a drawing that declares *declared* in MAIN and has *rows* under one power(P, ret=N)."""
    inside = "".join(f"    {line}\n" for line in declared.splitlines())
    lines = "".join(f"        {row}\n" for row in rows)
    sheet = f'with Sheet("S"):\n    with power(P, ret=N):\n{lines}' if rows else ""
    return f"{HEAD}{before}with MAIN:\n{inside}{sheet}"


def built(text: str) -> BuiltProject:
    return ferrule.build(ferrule.record(Path("panel.py"), source=text))


def findings(text: str) -> list[tuple[str, str, str]]:
    """Return the code, the message and the hint of each finding, without the infos."""
    return [(f.code, f.message, f.hint) for f in built(text).findings if f.level != "info"]


def of_names(text: str, *follow: str) -> tuple[str, str, str]:
    """Return the finding of *text*, which is its only one but for one of each code of *follow*."""
    found = findings(text)
    assert sorted(code for code, _, _ in found if code in follow) == sorted(follow)
    (one,) = [each for each in found if each[0] not in follow]
    return one


def wires(text: str) -> list[tuple[str, str]]:
    return [(str(w.start), str(w.end)) for w in built(text).wires]


def tags(pages: Package) -> list[str]:
    """Return the text at each tag of the pages, in the order of the symbols."""
    return [
        entry.text
        for page in pages.pages
        for entry in page.placed.entries
        if getattr(entry.at, "name", None) == "tag"
    ]


# ── The rows ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("named", "module"),
    [
        (["load(R5)", "with wire(R5): load(L1)"], ["coil[1]", "ch[1]"]),
        (["load(R5.coil)", "with wire(R5.ch): load(L1)"], ["coil[1]", "ch[1]"]),
        (['with wire(R5("7")): load(L1)', "load(R5)"], ["coil[1]", "ch[1]"]),
    ],
    ids=["bare", "parts", "wire number"],
)
def test_a_relay_is_the_coil_and_the_contact_of_its_channel(
    named: list[str], module: list[str]
) -> None:
    text = drawing(f"{MODULE}\n{NAMES}", *named)
    assert findings(text) == []
    coil, contact = (f"module.{part}" for part in module)
    old = text.replace(', relays="R5..R8"', "").replace(f"    {NAMES}\n", "\n")
    old = old.replace("load(R5.coil)", f"load({coil})").replace("load(R5)", f"load({coil})")
    old = old.replace("wire(R5.ch", f"wire({contact}").replace("wire(R5", f"wire({contact}")
    assert wires(text) == wires(old)


def test_the_relays_come_in_the_order_of_the_module() -> None:
    text = drawing(
        f'module = RS4N_DE("R5-8", relays="R9 R4 R1 R2").spare("ch[1..4]")\n{NAMES}',
        *(f"load({name})" for name in ("R5", "R6", "R7", "R8")),
    )
    assert [end for start, end in wires(text) if start == "P"] == [
        f"R5-8:{screw}" for screw in (5, 6, 7, 8)
    ]


def test_the_names_on_the_module_mean_the_same_parts() -> None:
    text = drawing(f"{MODULE}\n{NAMES}", "load(module.coil[1])", "with wire(R5): load(L1)")
    assert findings(text) == []


def test_a_row_picks_the_nc_side_and_one_of_several_contacts() -> None:
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]", "ch[2]")\n'
        'K1, K2 = pair.relays\nL2 = PilotLight("L2")',
        "load(K2)",
        "with wire(~K2.ch[1]): load(L1)",
        "with wire(K2.ch[2]): load(L2)",
        before=OWN,
    )
    assert findings(text) == []
    # The contacts of the second relay are the third and the fourth of the module.
    assert {("K1-2:32", "L1:X1"), ("K1-2:44", "L2:X1")} <= set(wires(text))


@pytest.mark.parametrize(
    ("contact", "screw"),
    [
        ('K2.ch[2]("13", color="VIO")', "44"),
        ('~K2.ch[1]("13", color="VIO")', "32"),
    ],
)
def test_a_color_on_one_of_several_contacts_is_in_the_wire_list(contact: str, screw: str) -> None:
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]", "ch[2]")\n'
        "K1, K2 = pair.relays",
        "load(K2)",
        f"with wire({contact}): load(L1)",
        before=OWN,
    )
    (row,) = [row for row in wire_list(built(text)) if row.start == f"K1-2:{screw}"]
    assert (row.number, row.end, row.color) == ("13", "L1:X1", "VIO")


def test_a_number_and_a_color_before_the_index_are_a_finding_that_moves_them() -> None:
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]", "ch[2]")\n'
        "K1, K2 = pair.relays",
        "load(K2)",
        'with wire(K2.ch("13", color="VIO")[2]): load(L1)',
        before=OWN,
    )
    assert of_names(text) == (
        "unknown-part",
        "wire number on K2.ch, which is a family and not one part",
        'write K2.ch[2]("13", color="VIO")',
    )


@pytest.mark.parametrize(
    ("contact", "number"),
    [
        ('R5("13", color="VIO")', "13"),
        ('R5("13")(color="VIO")', "13"),
        ('R5.ch("13", color="VIO")', "13"),
        ('R5("13", color="VIO").ch', "13"),
        ('R5(color="VIO")', None),
    ],
)
def test_a_color_on_a_relay_is_in_the_wire_list(contact: str, number: str | None) -> None:
    text = drawing(f"{MODULE}\n{NAMES}", "load(R5)", f"with wire({contact}): load(L1)")
    assert findings(text) == []
    rows = wire_list(built(text))
    (row,) = [row for row in rows if row.start == "R5-8:9"]
    assert (row.end, row.color) == ("L1:X1", "VIO")
    assert number is None or row.number == number
    assert [row.color for row in rows].count("VIO") == 1


def test_the_nc_side_of_a_relay_takes_a_number_and_a_color() -> None:
    own = OWN.replace('("ch[1]", "ch[2]")', '("ch[1]",)').replace(
        '("ch[3]", "ch[4]")', '("ch[2]",)'
    )
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]")\nK1, K2 = pair.relays',
        "load(K2)",
        'with wire(~K2("13", color="VIO")): load(L1)',
        before=own.replace("(1, 2, 3, 4)", "(1, 2)"),
    )
    assert findings(text) == []
    (row,) = [row for row in wire_list(built(text)) if row.start == "K1-2:22"]
    assert (row.number, row.end, row.color) == ("13", "L1:X1", "VIO")


def test_the_wire_to_the_coil_of_a_relay_has_the_color_of_its_number() -> None:
    declared = f'{MODULE}\n{NAMES}\nwith Location("Field"): LS1 = LimitSwitch("LS1")'
    text = drawing(
        declared,
        'with wire(LS1("9", color="VIO")): load(R5)',
        "with wire(R5): load(L1)",
    )
    assert findings(text) == []
    (row,) = [row for row in wire_list(built(text)) if row.end == "R5-8:5"]
    assert (row.number, row.color) == ("9", "VIO")


def test_a_relay_bound_with_a_color_gives_a_hint_no_name() -> None:
    declared = f'{MODULE}\npump = module.relays[0](color="VIO")\nR5 = module.relays[0]'
    assert of_names(drawing(declared, "load(R5)", "load(L1)"))[2].startswith("use R5.ch in a row")


def test_a_relay_with_several_contacts_leaves_a_bare_row_in_doubt() -> None:
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]", "ch[2]")\n'
        "K1, K2 = pair.relays",
        "load(K2)",
        "with wire(K2): load(L1)",
        before=OWN,
    )
    assert of_names(text) == (
        "bare-family",
        "K2 names 2 NO contacts",
        "name one by its position or its numbers: K2.ch[1] is 31..34 and K2.ch[2] is 41..44",
    )


def test_a_relay_mounted_by_the_drawing_has_a_name() -> None:
    text = drawing(
        'module = RelayModule("K1-2", relays="K1 K2").mount(socket1=RB105_DE(), socket3=RB105_DE())\n'
        'module.spare("2", "4", "6", "8", "10", "12", "14", "16", "coil[1]", "ch[1]")\n'
        "K1, K2 = module.relays",
        "load(K2)",
        "with wire(K2): load(L1)",
    )
    assert findings(text) == []
    assert ("P", "K1-2:7") in wires(text)


# ── The pages and the lists ────────────────────────────────────────────


@pytest.mark.parametrize("way", WAYS)
def test_the_page_prints_the_name_at_the_coil_and_at_the_contact(way: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}", "load(R5)", "with wire(R5): load(L1)")
    check_grid(text, WAYS[way])
    project = built(text)
    pages = package(project, WAYS[way])
    assert sorted(tags(pages)) == ["L1", "R5", "R5"]
    assert page_checks.silent_faults(pages) == []
    # Each of the two prints where the other one is.
    assert page_checks.unnamed_references(project, pages, WAYS[way]) == []


@pytest.mark.parametrize("way", WAYS)
def test_a_module_that_names_no_relays_prints_its_tag(way: str) -> None:
    text = drawing(
        f'module = RS4N_DE("R5-8"){SPARE}',
        "load(module.coil[1])",
        "with wire(module.ch[1]): load(L1)",
    )
    assert findings(text) == []
    assert sorted(tags(package(built(text), WAYS[way]))) == ["L1", "R5-8", "R5-8"]


def test_the_wire_list_and_the_bom_keep_the_module() -> None:
    project = built(drawing(f"{MODULE}\n{NAMES}", "load(R5)", "with wire(R5): load(L1)"))
    assert ("P", "R5-8:5") in [(str(w.start), str(w.end)) for w in project.wires]
    lines = {line[0]: line[-2:] for line in bom(project)}
    assert lines["RS4N-DE"] == ("1", "R5-8")
    assert lines["RB105-DE"] == ("", "4 included with R5-8")


def test_the_io_list_names_the_relay_as_the_page_does() -> None:
    text = drawing(
        f'{MODULE}\n{NAMES}\nPLC1 = C0_10DD2E_D("PLC1").spare("ETH")', "with wire(R5): load(L1)"
    )
    text += "    with power(P):\n        with wire(PLC1.y[1]): load(R5)\n"
    (row,) = [row for row in io_list(built(text)) if row[1] == "y[1]"]
    assert row[6] == "R5"


def test_the_field_list_names_the_relay_as_the_page_does() -> None:
    text = drawing(
        f'{MODULE}\n{NAMES}\nwith Location("Field"): LS1 = LimitSwitch("LS1")',
        "with wire(LS1): load(R5)",
        "with wire(R5): load(L1)",
    )
    assert [row[6] for row in field_list(built(text)) if row[4] == "R5-8:5"] == ["R5"]


# ── print() ────────────────────────────────────────────────────────────


def printed(declared: str) -> str:
    """Return what the last line of *declared*, a print(), shows."""
    with contextlib.redirect_stdout(io.StringIO()) as out:
        ferrule.record(Path("panel.py"), source=drawing(declared))
    return out.getvalue()


def test_print_lists_the_relays_by_name() -> None:
    declared = 'module = RelayModule("K1-2", relays="K1 K2").mount(socket1=RB105_DE(), socket2=RB105_DE())\n'
    assert printed(f"{declared}pump, K2 = module.relays\nprint(module)").splitlines()[:5] == [
        "K1-2  RelayModule",
        "  K1.coil  5-1        load(pump)",
        "  K1.ch    13-9   NO  pump",
        "  K2.coil  6-2        load(K2)",
        "  K2.ch    14-10  NO  K2",
    ]
    # With no name for a relay in the file, the code names the part on the module.
    assert printed(f"{declared}print(module)").splitlines()[1:3] == [
        "  K1.coil  5-1        load(module.coil[1])",
        "  K1.ch    13-9   NO  module.ch[1]",
    ]


# ── The names that `relays=` lists ─────────────────────────────────────


@pytest.mark.parametrize(
    ("given", "names"),
    [
        ("R5..R8", ["R5", "R6", "R7", "R8"]),
        ("R5..8", ["R5", "R6", "R7", "R8"]),
        ("R08..R11", ["R08", "R09", "R10", "R11"]),
        ("1CR9..1CR10", ["1CR9", "1CR10"]),
        ("R5 R6  R9 R10", ["R5", "R6", "R9", "R10"]),
        ("1CR 2CR", ["1CR", "2CR"]),
        ("R5", ["R5"]),
    ],
)
def test_the_text_lists_the_names(given: str, names: list[str]) -> None:
    assert relay_names(given) == tuple(names)


@pytest.mark.parametrize(
    ("given", "message", "hint"),
    [
        ("", "it names no relay", 'name each relay, such as relays="R5..R8"'),
        (
            "R5, R6",
            "a mark between the names",
            'write only spaces between them: relays="R5 R6"',
        ),
        (
            ["R5", "R6"],
            "['R5', 'R6'] is not text",
            'write the names in one text, relays="R5 R6"',
        ),
        (4, "4 is not text", 'write the names in one text, such as relays="R5..R8"'),
        (
            "R8..R5",
            "R8..R5 counts down",
            'write the run upward, relays="R5..R8", or list the names in the order of the '
            "module with spaces between them",
        ),
        (
            "R5...R8",
            "'R5...R8' is not a run of names",
            'write a run as relays="R5..R8", or list the names with spaces between them',
        ),
        ("R5 R6 R5", "it names R5 twice", "give each relay a name of its own"),
        (
            "R1..R99999999",
            "R1..R99999999 is 99999999 names",
            'name each relay of the module once, such as relays="R5..R8"',
        ),
        (
            "R5..R7 R10",
            "a run and other names in one text",
            'write the run out: relays="R5 R6 R7 R10"',
        ),
    ],
)
def test_a_text_that_lists_no_names_is_wrong(given: object, message: str, hint: str) -> None:
    assert relay_names(given) == Wrong(message, hint, "relays=")


# ── The findings ───────────────────────────────────────────────────────


USED = ("load(R5)", "with wire(R5): load(L1)")


@pytest.mark.parametrize("given", ["R5, R6, R7, R8", "R8..R5", ""])
def test_names_that_cant_be_read_are_one_finding_and_the_file_runs_on(given: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}".replace("R5..R8", given), *USED)
    assert of_names(text)[0] == "option-value"


@pytest.mark.parametrize(
    ("given", "label"),
    [
        ("R5..R7", "3 names, and R5-8 has 4 relays"),
        ("R5..R9", "5 names, and R5-8 has 4 relays"),
        ("R5-R8", "1 name, and R5-8 has 4 relays"),
    ],
)
def test_a_module_with_another_number_of_relays_is_one_finding(given: str, label: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}".replace("R5..R8", given), *USED)
    hint = 'name each relay once, in the order of the module, such as relays="R5..R8"'
    assert of_names(text) == ("option-value", label, hint)


def test_a_module_that_names_no_relays_says_how() -> None:
    text = drawing(f'module = RS4N_DE("R5-8"){SPARE}\n{NAMES}', *USED)
    assert of_names(text) == (
        "option-value",
        "no names, and R5-8 has 4 relays",
        "name each relay once, in the order of the module, such as "
        'RS4N_DE("R5-8", relays="R5..R8")',
    )


@pytest.mark.parametrize(
    ("show", "caret"),
    [
        ("[R5]", "R5"),
        ("R5", "R5"),
        ("[R5, R6]", "R5"),
        ("[R5.coil]", "R5.coil"),
        ("[R5.ch]", "R5.ch"),
        ("[module.coil[1]]", "module.coil[1]"),
        ("module.relays", "module.relays"),
    ],
)
def test_a_relay_in_show_is_a_finding_that_names_the_module(show: str, caret: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}", *USED).replace('Sheet("S")', f'Sheet("S", show={show})')
    assert of_names(text) == ("show-item", "R5 is a relay of R5-8", "list the module, module")
    (found,) = [found for found in built(text).findings if found.code == "show-item"]
    assert caret_text(found) == caret


def test_an_index_past_the_names_adds_no_python_error() -> None:
    text = drawing(MODULE.replace("R5..R8", "R5..R7"), "load(module.relays[3])", "load(L1)")
    assert of_names(text)[0] == "option-value"


def test_a_module_outside_a_location_is_one_finding() -> None:
    text = drawing("L2 = PilotLight('L2').spare()", *USED, before=f"{MODULE}\n{NAMES}\n")
    assert of_names(text)[0] == "outside-location"


RELAY = "RB105_DE()"
BOTH = f".mount(socket1={RELAY}, socket2={RELAY})"
PAIR = 'module = RelayModule("K1-2"{})'
READ = "\nK1, K2 = module.relays"
K_USED = ("load(K1)", "with wire(K2): load(L1)")
ABOVE = "mount the relays on K1-2 with .mount() above this line"


@pytest.mark.parametrize(
    ("declared", "want"),
    [
        (
            PAIR.format("") + READ,
            (
                "option-value",
                "K1-2 has no relays here",
                f"{ABOVE}, and name the relays in the declaration with relays=",
            ),
        ),
        (
            PAIR.format("") + READ + f"\nmodule{BOTH}",
            (
                "option-value",
                "K1-2 has no relays here",
                f"{ABOVE}, and name the relays in the declaration with relays=",
            ),
        ),
        (
            PAIR.format(', relays="K1 K2"') + READ + f"\nmodule{BOTH}",
            ("option-value", "K1-2 has no relays here", ABOVE),
        ),
        (
            PAIR.format(', relays="K1 K2"')
            + f".mount(socket1={RELAY}){READ}\nmodule.mount(socket2={RELAY})",
            ("option-value", "K1-2 has 1 relay here", ABOVE),
        ),
    ],
    ids=["never mounted", "mounted later", "named and mounted later", "one mounted later"],
)
def test_relays_that_are_read_before_they_are_mounted_are_one_finding(
    declared: str, want: tuple[str, str, str]
) -> None:
    assert of_names(drawing(declared, *K_USED)) == want


def test_a_relay_mounted_after_the_names_are_given_needs_a_name() -> None:
    spare = '\nmodule.spare("4", "8", "12", "16", "coil[2..3]", "ch[1]", "ch[3]")'
    module = PAIR.format(', relays="K1 K2"')
    declared = f"{module}{BOTH}{READ}\nmodule.mount(socket3={RELAY}){spare}"
    assert of_names(drawing(declared, *K_USED)) == (
        "option-value",
        "2 names, and K1-2 has 3 relays",
        'name each relay once, in the order of the module, such as relays="K1..K3"',
    )


def test_a_type_in_which_no_coil_moves_a_contact_says_so() -> None:
    before = OWN.replace(next(line for line in OWN.splitlines() if "moves =" in line), "")
    text = drawing('module = TwoRelays("K1-2")' + READ, *K_USED, before=before)
    assert of_names(text) == (
        "option-value",
        "K1-2 has no relays here",
        "say in the moves of TwoRelays which contacts each coil moves, and name the relays in the "
        "declaration with relays=",
    )


FOUR = "RS4N_DE('K1-4'{})"
NAMED = 'module = RS4N_DE("K1-4", relays="K1..K4")\n'


@pytest.mark.parametrize("names", [None, "K1", "K1..K5", "K1, K2"])
@pytest.mark.parametrize(
    "read",
    [
        "K1, K2, K3, K4 = module.relays",
        "[K1, K2, K3, K4] = module.relays",
        "K1, K2, *_ = module.relays",
        "K1, *_, K2 = module.relays",
        "K1, K2, K3, K4, *_ = module.relays",
        "rs = K1, K2, K3, K4 = module.relays",
        "rs = module.relays\nK1, K2, K3, K4 = rs",
        "K1, K2 = module.relays[:2]",
        "K1, K2 = module.relays[0], module.relays[1]",
        "K1, K2 = module.relays[8], module.relays[-9]",
        "for K1, K2, K3, K4 in [module.relays]: pass",
    ],
)
def test_every_way_to_unpack_the_relays_runs_after_a_mistake(names: str | None, read: str) -> None:
    option = "" if names is None else f', relays="{names}"'
    module = f"module = {FOUR.format(option)}\n"
    assert of_names(drawing(module + read, *K_USED))[0] == "option-value"
    # The same module outside a Location is left out whole.
    text = drawing("pass", *K_USED, before=f"{module}{read}\n")
    assert of_names(text)[0] == "outside-location"


@pytest.mark.parametrize("option", ["", ', relays="K1"', ', relays="K1..K4"'])
def test_a_list_of_the_relays_has_one_for_each_relay(option: str) -> None:
    module = f"module = {FOUR.format(option)}\nK1, K2, K3, K4 = list(module.relays)"
    module += '\nmodule.spare("coil[2..4]", "ch[1]", "ch[3..4]")'
    codes = [] if "K4" in option else ["option-value"]
    assert sorted(code for code, _, _ in findings(drawing(module, *K_USED))) == codes


def test_the_names_that_a_left_out_module_states_count_its_relays() -> None:
    before = 'module = RS4N_DE("K1-4", relays="K1..K4")\nK1, K2, K3, K4 = list(module.relays)\n'
    assert of_names(drawing("pass", *K_USED, before=before))[0] == "outside-location"


@pytest.mark.parametrize(
    ("read", "label"),
    [
        ("K1, K2 = module.relays", "2 names for 4 relays"),
        ("K1, K2, K3 = module.relays", "3 names for 4 relays"),
        ("K1, K2, K3, K4, K5 = module.relays", "5 names for 4 relays"),
        ("K1, K2, K3, K4, K5, *_ = module.relays", "5 names for 4 relays"),
        ("rs = K1, K2, K3 = module.relays", "3 names for 4 relays"),
        ("K1, K2, K3 = module.relays[:2]", "3 names for 2 relays"),
        ("K1, K2 = module.relays[1], module.relays[4]", "relays takes a position from 0 to 3"),
        ('K1, K2 = module.relays[1], module.relays["K2"]', "relays takes a position from 0 to 3"),
    ],
)
def test_a_wrong_number_of_names_for_the_relays_is_one_finding(read: str, label: str) -> None:
    hint = "write a name for each relay, such as K1, K2, K3, K4 = module.relays"
    assert of_names(drawing(NAMED + read, *K_USED)) == ("option-value", label, hint)


def test_a_star_takes_the_relays_that_no_name_takes() -> None:
    module = f'{NAMED}K1, *_, K4 = module.relays\nmodule.spare("coil[2..4]", "ch[1..3]")'
    text = drawing(module, "load(K1)", "with wire(K4): load(L1)")
    assert findings(text) == []
    assert ("K1-4:12", "L1:X1") in wires(text)


def test_a_misspelled_relays_unpacks_after_its_finding() -> None:
    text = drawing(f"{NAMED}K1, K2, K3, K4 = module.relay", *K_USED)
    assert of_names(text)[:2] == (
        "unknown-part",
        "RS4N_DE has no part 'relay'",
    )


@pytest.mark.parametrize(
    ("mounted", "read"),
    [
        # The whole call is left out, so without a read no row can name a relay.
        (f"socket1={RELAY}, socket2=L1.nope", READ),
        *(
            (f"socket1={RELAY}, socket2={other}", read)
            for other in ('"CR2"', 'ControlRelay("CR2")', "ControlRelay()")
            for read in (READ, "")
        ),
    ],
)
def test_a_relay_that_is_not_mounted_is_the_only_finding(mounted: str, read: str) -> None:
    empty = ", ".join(f'"{n}"' for n in range(1, 17) if n not in (1, 5))
    declared = PAIR.format(', relays="K1 K2"') + f".mount({mounted}).spare({empty}){read}"
    # Screws 1 and 5 are the coil of the relay that is mounted.
    rows = K_USED if read else ("load(module.coil)", "load(L1)")
    found = of_names(drawing(declared, *rows))
    assert found[0] in ("unknown-part", "mount-item", "mount-misfit")


# ── A read that a later line changes ───────────────────────────────────


HOSTS = """\
from ferrule.parts import Attach
@dataclass(kw_only=True)
class Mod(RelayModule):
    left = Attach(kind="a", plug=True)
    right = Attach(kind="b", plug=True)
@dataclass(kw_only=True)
class HostA(PilotLight):
    seat = Attach(kind="a")
@dataclass(kw_only=True)
class HostB(PilotLight):
    seat = Attach(kind="b")
"""


def test_a_mistake_that_a_later_mount_heals_hides_no_early_read() -> None:
    # The first call leaves a plug of the module free. The last one fills it.
    first = 'HA, HB = HostA("HA"), HostB("HB")\nmod = Mod("K1-2", relays="K1 K2")\nHA.mount(mod)'
    mounted, read = f"mod.mount({RELAY}, {RELAY})", "K1, K2 = mod.relays"
    last = f'HB.mount(mod)\nHA.spare()\nHB.spare()\nmod.spare({FREE}, "ch[1]")'
    rows = ("load(K1)", "load(K2)", "with wire(K2): load(L1)")
    early = drawing("\n".join([first, read, mounted, last]), *rows, before=HOSTS)
    early = early.replace('Sheet("S")', 'Sheet("S", show=[mod])')
    assert of_names(early) == (
        "option-value",
        "K1-2 has no relays here",
        "mount the relays on K1-2 with .mount() above this line",
    )
    right = drawing("\n".join([first, mounted, read, last]), *rows, before=HOSTS)
    assert findings(right) == []


@pytest.mark.parametrize(
    ("later", "tags"),
    [
        ("module.mount(K1)", ["K1-2"]),
        (
            'other = RelayModule("K3-4", relays="K3 K4")\nK3, K4 = other.relays\n'
            "module.mount(K3)\nother.mount(K1)",
            ["K1-2", "K3-4"],
        ),
    ],
)
def test_a_module_that_mounts_a_relay_it_does_not_have_is_reported(
    later: str, tags: list[str]
) -> None:
    text = drawing(PAIR.format(', relays="K1 K2"') + f"{READ}\n{later}", *K_USED)
    said = [message for code, message, _ in findings(text) if code == "option-value"]
    assert sorted(said) == [f"{tag} has no relays here" for tag in tags]


# ── Drawings without `relays=` ─────────────────────────────────────────


FED = '.pin("1", N).pin("5", P).spare("coil[2..4]", "ch[1..4]")'


@pytest.mark.parametrize(
    ("declared", "rows", "codes"),
    [
        (f'module = RS4N_DE("K1-4").pin("99", N){FED}', (), ["block-sheet", "unknown-pin"]),
        (f'module = RS4N_DE("K1-4"){FED}.spare("zz")', (), ["block-sheet", "unknown-pin"]),
        (
            'module = C0_10DD2E_D("PLC1").pin("zz", N).pin("C1", N)',
            (),
            ["block-sheet", "unknown-pin"],
        ),
        (
            f'module = RelayModule("K1-2").mount(socket1={RELAY}, socket2=L1.nope)'
            '.pin("1", N).pin("5", P)'
            + ".spare({})".format(", ".join(f'"{n}"' for n in range(1, 17) if n not in (1, 5))),
            (),
            ["block-sheet", "unknown-part"],
        ),
        (f'module = RS4N_DE("K1-4"){FED}', ("load(module.nope)",), ["unknown-part"]),
        (
            'CR1 = ControlRelay("CR1").mount(RelaySocket("S1"))',
            ("load(CR1)", "feed(CR1)"),
            ["no-default", "unconnected-pin", "unconnected-pin"],
        ),
        (
            'module = RS4N_DE("K1-4").spare("coil[1..4]")',
            ("feed(module)",),
            ["no-default", *["unconnected-pin"] * 8],
        ),
    ],
    ids=["pin", "spare", "card", "mount", "row", "feed a relay in a socket", "feed a module"],
)
def test_a_drawing_without_the_option_keeps_each_true_finding(
    declared: str, rows: tuple[str, ...], codes: list[str]
) -> None:
    found = findings(drawing(declared, "load(L1)", *rows))
    assert sorted(code for code, _, _ in found) == codes


# Each row names the module, and a mistake keeps the row off the sheet. The value is the code
# of that mistake.
ROW_MISTAKES = {
    "with power(P, ret=N): load(module.coyl[1])": "unknown-part",
    "with power(P, ret=N): load(module.coil[7])": "unknown-part",
    "with power(P, ret=N): load(module.coil)": "bare-family",
    'with power(P, ret=N): load(module.coil[1], "x")': "endpoint-count",
    "with power(L1.nope, ret=N): load(module.coil[1])": "unknown-part",
    "with power(P, ret=N), wire(module.ch[1], L1.nope): load(L1)": "unknown-part",
    "load(module.coil[1])": "endpoint-outside-row",
    "with MAIN: load(module.coil[1])": "row-in-location",
}


@pytest.mark.parametrize("row", ROW_MISTAKES)
def test_a_block_whose_only_row_has_a_mistake_is_not_reported_too(row: str) -> None:
    declared = f'module = RS4N_DE("K1-4"){FED}'
    text = drawing(declared, "load(L1)")
    assert [code for code, _, _ in findings(text)] == ["block-sheet"]
    wrong = f"{text}    {row}\n"
    if row.startswith("with MAIN"):
        wrong = f"{text}{row}\n"
    assert [code for code, _, _ in findings(wrong)] == [ROW_MISTAKES[row]]


@pytest.mark.parametrize("shown", ["module.coil[1]", "module.coyl[1]"])
def test_a_block_that_show_names_with_a_mistake_is_not_reported_too(shown: str) -> None:
    text = drawing(f'module = RS4N_DE("K1-4"){FED}', "load(L1)")
    ((code, _, _),) = findings(text.replace('Sheet("S")', f'Sheet("S", show=[{shown}])'))
    assert code == ("show-item" if shown == "module.coil[1]" else "unknown-part")


def test_a_block_in_a_row_outside_a_sheet_is_not_reported_too() -> None:
    text = drawing(f'module = RS4N_DE("K1-4"){FED}', "load(L1)")
    text += "with power(P, ret=N): load(module.coil[1])\n"
    assert of_names(text)[0] == "row-outside-sheet"


# ── Relays that have tags already ──────────────────────────────────────

# The screws of the two sockets that `BOTH` leaves empty.
FREE = ", ".join(f'"{n}"' for n in (3, 4, 7, 8, 11, 12, 15, 16))


@pytest.mark.parametrize(("one", "two"), [("K1", "K2"), ("Q1", "Q2")])
@pytest.mark.parametrize("option", ["", ', relays="K1 K2"'])
def test_relays_with_tags_have_names_already(one: str, two: str, option: str) -> None:
    mounted = f'.mount(socket1=RB105_DE("{one}"), socket2=RB105_DE("{two}"))'
    text = drawing(PAIR.format(option) + mounted + READ, *K_USED)
    left = "relays= and " if option else ""
    assert of_names(text) == (
        "option-value",
        f"K1-2 holds {one} and {two}, and a tag is a name already",
        "write each of these relays in the rows by the name of its own declaration, "
        f'such as {one} = RB105_DE("{one}"). Then leave {left}module.relays out',
    )
    # The drawing after the hint has no mistake in the names.
    lines = f'{one} = RB105_DE("{one}")\n{two} = RB105_DE("{two}")\n'
    used = f".mount(socket1={one}, socket2={two}).spare({FREE})"
    rows = (f"load({one})", f"load({two})", f"with wire({one}, {two}): load(L1)")
    text = drawing(lines + PAIR.format("") + used, *rows)
    assert findings(text.replace('Sheet("S")', 'Sheet("S", show=[module])')) == []


def test_the_names_of_relays_with_tags_are_one_finding_when_no_row_reads_them() -> None:
    declared = 'K1 = RB105_DE("K1")\npump = RB105_DE("K2")\n' + PAIR.format(', relays="K1 K2"')
    declared += f".mount(socket1=K1, socket2=pump).spare({FREE})"
    text = drawing(declared, "load(K1)", "load(pump)", "with wire(K1, pump): load(L1)")
    text = text.replace('Sheet("S")', 'Sheet("S", show=[module])')
    assert of_names(text) == (
        "option-value",
        "K1-2 holds K1 and K2, and a tag is a name already",
        "write each of these relays in the rows by the name of its own declaration, "
        'such as K1 = RB105_DE("K1"). Then leave relays= out',
    )


@pytest.mark.parametrize("use", ['K1.pin("1", N)', "K1.spare()", "K1.mount(L1)", "K1.coil"])
def test_a_relay_that_a_later_line_takes_off_the_module_stops_no_run(use: str) -> None:
    declared = (
        'r = RB105_DE()\nmodule = RelayModule("K1-2", relays="K1").mount(socket1=r)\n'
        '(K1,) = module.relays\nother = RelayModule("K3-4", relays="K3").mount(socket1=r)\n'
    )
    codes = {code for code, _, _ in findings(drawing(declared + use, "load(L1)"))}
    assert "mount-twice" in codes
    assert "unknown-part" not in codes


def test_an_empty_slice_of_the_relays_has_no_position() -> None:
    read = "K1, K2, K3, K4 = module.relays\nK5 = module.relays[4:][0]"
    _, label, _ = of_names(drawing(NAMED + read, *K_USED))
    assert label == "no relay is at that position"


def test_a_module_can_name_only_the_relays_without_a_tag() -> None:
    module = f"{PAIR}.mount(socket1=Q1, socket2={RELAY}).spare({FREE})\n"
    declared = f'Q1 = RB105_DE("Q1")\n{module}'
    rows = ("load(Q1)", "load(K2)", "with wire(Q1, K2): load(L1)")
    right = declared.format(', relays="K2"') + "(K2,) = module.relays"
    assert findings(drawing(right, *rows)) == []
    wrong = declared.format(', relays="K1 K2"') + "K1, K2 = module.relays"
    assert of_names(drawing(wrong, *rows)) == (
        "option-value",
        "K1-2 holds Q1, and a tag is a name already",
        "write each of these relays in the rows by the name of its own declaration, "
        'such as Q1 = RB105_DE("Q1"). '
        "Then name only the other relays in relays=",
    )


# ── The option set after the declaration ───────────────────────────────


@pytest.mark.parametrize("option", ["", ', relays="R1..R4"'])
@pytest.mark.parametrize("read", ["K1, K2, *_ = module.relays", ""])
def test_names_set_after_the_declaration_are_one_finding(option: str, read: str) -> None:
    module = f'module = RS4N_DE("K1-4"{option}).spare("coil[2..4]", "ch[1]", "ch[3..4]")'
    rows = K_USED if read else ("load(module.coil[1])", "with wire(module.ch[2]): load(L1)")
    text = drawing(f'{module}\nmodule.relays = "K1..K4"\n{read}', *rows)
    assert of_names(text) == (
        "option-value",
        "K1-4 is declared already, so this names no relay",
        'name the relays in the declaration, such as RS4N_DE("K1-4", relays="K1..K4")',
    )
    if option and read:
        # The names of the declaration stay, so the rows are drawn.
        assert ("K1-4:10", "L1:X1") in wires(text)


# ── One mistake is one finding ─────────────────────────────────────────


def test_a_colon_in_each_name_of_a_run_is_one_warning() -> None:
    text = drawing(f"{MODULE}\n{NAMES}".replace("R5..R8", "R:5..R:8"), *USED)
    code, message, hint = of_names(text)
    assert (code, message) == ("name-colon", "a colon makes 'R:5' read like a pin")
    assert hint.startswith('write the name without a colon, such as relays="R5 R6 R7 R8".')


@pytest.mark.parametrize(
    "written", ["R5.mount(RB105_DE())", "R5.mount([RB105_DE()])", "R5.mount(socket1=RB105_DE())"]
)
def test_a_device_mounted_on_a_relay_of_a_module_is_one_finding(written: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}\n{written}", *USED)
    assert of_names(text) == (
        "unknown-part",
        "R5 is a relay of R5-8, and .mount() is for the module",
        "write module.mount(...)",
    )


def test_names_that_do_not_fit_the_module_clash_with_nothing() -> None:
    text = drawing(
        f'{MODULE}\n{NAMES}\nR9 = ControlRelay("R9").spare()'.replace("R5..R8", "R5..R9"), *USED
    )
    assert of_names(text)[1] == "5 names, and R5-8 has 4 relays"


def test_feed_takes_the_contact_of_a_relay_and_not_its_name() -> None:
    text = drawing(f"{MODULE}\npump, *_ = module.relays", "load(pump)", "load(L1)", "feed(pump)")
    # The two screws of the contact in the socket, as for a relay with a tag on a base.
    assert of_names(text, "unconnected-pin", "unconnected-pin") == (
        "no-default",
        "R5 has no default part for feed()",
        "end the row with load(pump) for its coil, or name the part, such as pump.ch; "
        "its parts are coil, ch",
    )
    relay = drawing('CR1 = ControlRelay("CR1")', "load(CR1)", "load(L1)", "feed(CR1)")
    assert of_names(relay)[0] == "no-default"


@pytest.mark.parametrize(
    ("contact", "hint"),
    [
        (
            '~K2.ch["31..34"]',
            'write K2.ch["31..34"], or ~K2.ch["31..32"] for its normally closed side',
        ),
        (
            'K2.ch["41..42"]',
            'write ~K2.ch["41..42"], or K2.ch["41..44"] for its normally open side',
        ),
        ('K2.ch["34..31"]', 'write K2.ch["31..34"]'),
    ],
)
def test_a_hint_with_the_numbers_of_a_contact_names_the_relay(contact: str, hint: str) -> None:
    text = drawing(
        'pair = TwoRelays("K1-2", relays="K1 K2").spare("coil[1]", "ch[1]", "ch[2]")\n'
        "K1, K2 = pair.relays",
        "load(K2)",
        f"with wire({contact}): load(L1)",
        before=OWN,
    )
    assert of_names(text)[2] == hint


@pytest.mark.parametrize(("option", "name"), [("", "R5-8"), (', relays="R5..R8"', "R5")])
def test_the_check_of_the_channels_names_the_relay(option: str, name: str) -> None:
    text = drawing(
        f'module = RS4N_DE("R5-8"{option}){SPARE}\n'
        'SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")',
        "load(module.coil[1])",
        "load(L1)",
    )
    text += "    with power(SR1.s11), wire(module.ch[1]): sense(SR1.s12)\n"
    text += "    with power(SR1.s21): sense(SR1.s22)\n"
    (said,) = [message for code, message, _ in findings(text) if code == "one-channel"]
    assert f"is fed through a contact of {name}, and" in said


@pytest.mark.parametrize("first", [True, False])
def test_a_name_that_another_device_has_is_a_duplicate_tag(first: bool) -> None:
    lines = [MODULE, 'taken = ControlRelay("R7").spare()']
    text = drawing("\n".join([*(lines if first else lines[::-1]), NAMES]), *USED)
    assert of_names(text) == (
        "duplicate-tag",
        "R7 names a relay of R5-8 and another device.",
        "give the relay or the device another name, because the pages print both",
    )


def test_a_name_that_two_modules_have_is_a_duplicate_tag() -> None:
    other = 'other = RS4N_DE("R8-11", relays="R8..R11").spare()'
    text = drawing(f"{MODULE}\n{NAMES}\n{other}", *USED)
    text = text.replace('Sheet("S")', 'Sheet("S", show=[other])')
    assert of_names(text)[:2] == ("duplicate-tag", "R8-11 and R5-8 both name a relay R8.")


def test_a_relay_with_the_tag_of_its_module_is_a_duplicate_tag() -> None:
    text = drawing(f"{MODULE}\n{NAMES}".replace('"R5-8"', '"R5"'), *USED)
    assert of_names(text)[:2] == ("duplicate-tag", "R5 is the tag of the module too")


def test_the_only_relay_of_a_module_can_have_its_tag() -> None:
    empty = ", ".join(f'"{n}"' for n in range(1, 17) if n not in (1, 5, 9, 13))
    module = 'module = RelayModule("R5", relays="R5").mount(socket1=RB105_DE())'
    text = drawing(f"{module}.spare({empty})\n(R5,) = module.relays", *USED)
    assert findings(text) == []


@pytest.mark.parametrize(
    ("written", "label", "hint"),
    [
        ("R5.nope", "R5 has no part 'nope'", "use R5.coil or R5.ch"),
        (
            "R5.nc",
            "R5 has no part 'nc'",
            "R5 has no normally closed side; use a contact with an NC side",
        ),
        (
            'R5.pin("5", P)',
            "R5 is a relay of R5-8, and .pin() is for the module",
            'write module.pin("5", point)',
        ),
        (
            "R5.spare()",
            "R5 is a relay of R5-8, and .spare() is for the module",
            'write module.spare("coil[1]", "ch[1]")',
        ),
        ('R5["13"]', "13 is a screw of the module R5-8", 'write module["13"]'),
        ("R5[1.5]", "R5 takes no index", "write R5"),
    ],
)
def test_a_part_that_a_relay_does_not_have(written: str, label: str, hint: str) -> None:
    text = drawing(f"{MODULE}\n{NAMES}\n{written}", *USED)
    assert of_names(text) == ("unknown-part", label, hint)


def test_a_finding_names_the_relay_as_the_page_and_its_hint_as_the_file() -> None:
    declared = f"{MODULE}\npump, R6, R7, R8 = module.relays"
    assert of_names(drawing(declared, "load(pump)", "load(L1)")) == (
        "contacts-unused",
        "R5.coil is in a row, and R5.ch is in none",
        'use pump.ch in a row, or declare module.spare("ch[1]") if it stays unwired',
    )


def test_the_option_has_one_name(tmp_path: Path) -> None:
    text = HEAD + OWN.replace("relays: RelayOption", "names: RelayOption")
    said = class_mistake(ferrule.record(tmp_path / "panel.py", source=text))
    assert said == "a RelayOption can't be called names. Hint: call the RelayOption relays."
