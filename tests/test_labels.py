"""The `labels` dict of a stand-in class, which relabels its type's pins."""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import class_mistake, refused
from test_build import caret_text
from texts import without_ratings

import ferrule
from ferrule.findings import Finding
from ferrule.hardware.generic import LimitSwitch
from ferrule.parts import Through
from ferrule.project import RecordedProject

TYPES = """
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_04THM, C0_10DD2E_D
from ferrule.parts import Attach, Contact, Jumper, Load, Pin

class PrintedFuse(Fuse):
    labels = {"1": "LINE", "2": "LOAD"}

class PrintedBreaker(Breaker):
    labels = {"1": "L1", "2": "T1", "3": "L2", "4": "T2", "5": "L3", "6": "T3"}

class PrintedOverload(Overload):
    labels = {"1L1": "L1", "2T1": "T1", "3L2": "L2", "4T2": "T2", "5L3": "L3", "6T3": "T3"}

class PrintedCard(RelayModule):
    labels = {
        "1": "C1", "2": "C2", "3": "C3", "4": "C4", "5": "A1", "6": "A2", "7": "A3", "8": "A4"
    }

class PaddedCard(RelayModule):
    labels = {"1": "X01", "2": "X02"}

class PrintedContactor(Contactor):
    labels = {"1L1": "L1", "2T1": "T1", "3L2": "L2", "4T2": "T2", "5L3": "L3", "6T3": "T3"}

class SwitchBlock(Device):
    parts_on_host = True
    aux = Contact(no=("54", "53"), nc=("61", "62"))
    plug = Attach(kind="aux-front", plug=True)

class PrintedAux(SwitchBlock):
    labels = {"54": "X1", "53": "X2", "61": "X3", "62": "X4"}

class PrintedTemp(TempSwitch):
    labels = {"11": "1", "12": "2"}

class PrintedCpu(C0_10DD2E_D):
    labels = {"C1": "c1", "V1": "v1", "V2": "v2"}

class PrintedThm(C0_04THM):
    labels = {"Common-1": "COM1", "Common-2": "COM2", "Common-3": "COM3"}

class Bridge(Device):
    a = Pin("x1", label="IN")
    b = Pin("x2", label="OUT")
    link = Jumper("IN", "OUT")

class PrintedBridge(Bridge):
    labels = {"x1": "1", "x2": "2"}

class Guarded(Device):
    coil = Load("A1", Return("A2"))
    trip = Contact(nc=("95", "96"), guards="A1")

class PrintedGuarded(Guarded):
    labels = {"A1": "X1", "95": "1"}

class TypoSwitch(LimitSwitch):
    labels = {"13": "1", "41": "2"}

class TwiceSwitch(LimitSwitch):
    labels = {"13": "1", "14": "1"}

class LabeledRelay(ControlRelay, contacts="NO NC"):
    labels = {"A1": "13", "13": "1", "14": "2", "22": "4"}

class ClashSwitch(LimitSwitch):
    labels = {"13": "14"}

class SwapSwitch(LimitSwitch):
    labels = {"13": "14", "14": "13"}

class SharedThm(C0_04THM):
    labels = {"Common-1": "Common"}

class Coiled(Device):
    coil = Load(Pin("x1", label="IN"), Return("x2"))
    socket = Attach(kind="trip-block")

class PrintedCoiled(Coiled):
    labels = {"x1": "1"}

class TripBlock(Device):
    plug = Attach(kind="trip-block", plug=True)
    trip = Contact(nc=("95", "96"), guards="plug:IN")
"""


def drawing(devices: str, sheet: str = "") -> str:
    """Return a drawing with the stand-ins of TYPES, *devices* in Main and *sheet* in S."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        f"{TYPES}\n"
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
        'with Location("Main"):\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in (sheet or "pass").splitlines())
    )


def record(tmp_path: Path, devices: str, sheet: str = "") -> RecordedProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet), encoding="utf-8")
    return ferrule.record(path)


def coded(project: RecordedProject, code: str) -> list[Finding]:
    return [f for f in project.findings if f.code == code]


def stopped(tmp_path: Path, devices: str, sheet: str = "") -> Finding:
    """Return the one finding that the recorder gave for the name it could not read."""
    return refused(record(tmp_path, devices, sheet))


# ── what a stand-in renames ─────────────────────────────────────────────


def test_a_stand_in_renames_the_pins_that_it_lists(tmp_path: Path) -> None:
    project = record(tmp_path, 'CB1 = PrintedBreaker("CB1", poles=2).spare("L1", "T1", "T2")')
    cb1 = project.device("CB1")
    assert list(cb1.pins) == ["L1", "T1", "L2", "T2"]
    poles = cb1.parts["poles"]
    assert isinstance(poles, Through)
    assert [(a.name, b.name) for a, b in poles.poles] == [("L1", "T1"), ("L2", "T2")]
    # The part keeps its symbol and protects, and the class states the new labels.
    assert poles.symbol == "breaker"
    assert poles.protects
    assert all(pin.confirmed for pin in cb1.pins.values())


def test_a_row_names_a_screw_by_its_new_label(tmp_path: Path) -> None:
    devices = 'FU1 = PrintedFuse("FU1")\nR1 = ControlRelay("R1").spare("13", "14")'
    sheet = 'with power(P): feed(FU1)\nwith power(FU1["LOAD"], ret=N): load(R1)'
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert without_ratings(built.findings) == []
    assert {str(w.id) for w in built.wires} == {"P>FU1:LINE", "FU1:LOAD>R1:A1", "N>R1:A2"}


def test_a_pin_that_keeps_its_name_keeps_its_flag(tmp_path: Path) -> None:
    devices = (
        'class Printed(HMI):\n    labels = {"+": "1", "-": "2", "FG": "3"}\n'
        'HMI1 = Printed("HMI1").spare()'
    )
    pins = record(tmp_path, devices).device("HMI1").pins
    assert {name: pin.confirmed for name, pin in pins.items()} == {
        "1": True,
        "2": True,
        "3": True,
        "ETH": False,
    }


def test_two_keys_may_swap_two_labels(tmp_path: Path) -> None:
    project = record(tmp_path, 'LS1 = SwapSwitch("LS1").spare()')
    assert list(project.device("LS1").pins) == ["14", "13", "21", "22"]
    assert project.findings == []


def test_the_labels_rename_the_attachments_and_the_jumpers(tmp_path: Path) -> None:
    ol1 = record(tmp_path, 'OL1 = PrintedOverload("OL1").spare()').device("OL1")
    assert list(ol1.pins) == ["L1", "T1", "L2", "T2", "L3", "T3", "95", "96", "97", "98"]
    assert ol1.attach["top"].pins == ("L1", "L2", "L3")
    # The end on the host names a pin of the host's type, so the overload's labels leave it.
    assert ol1.jumpers["single_phase"].ends == ("T2", "top:5L3")
    assert ol1.jumpers["single_phase"].when == "single_phase"


def test_a_jumper_end_written_as_a_printed_label_names_the_new_label(tmp_path: Path) -> None:
    jb1 = record(tmp_path, 'JB1 = PrintedBridge("JB1").spare()').device("JB1")
    assert list(jb1.pins) == ["1", "2"]
    assert jb1.jumpers["link"].ends == ("1", "2")


def test_the_labels_rename_the_faces_and_the_links(tmp_path: Path) -> None:
    k1 = record(tmp_path, 'K1 = PrintedCard("K1").spare()').device("K1")
    assert k1.sides["west"] == ("C1", "C2", "C3", "C4", "A1", "A2", "A3", "A4")
    assert k1.sides["east"] == ("9", "13", "10", "14", "11", "15", "12", "16")
    assert k1.links == (("C1", "C2", "C3", "C4"), ("13", "14", "15", "16"))
    # The first socket holds a relay's coil on 5 and 1, which the card prints as A1 and C1.
    assert k1.attach["socket1"].pins[:2] == ("A1", "C1")


def test_the_labels_rename_the_nc_poles(tmp_path: Path) -> None:
    contact = record(tmp_path, 'TS1 = PrintedTemp("TS1").spare()').device("TS1").parts["contact"]
    assert isinstance(contact, Through)
    assert [(a.name, b.name) for a, b in contact.nc] == [("1", "2")]
    assert contact.poles == ()


def test_the_labels_rename_the_commons_of_the_groups(tmp_path: Path) -> None:
    plc1 = record(tmp_path, 'PLC1 = PrintedCpu("PLC1").spare()').device("PLC1")
    assert plc1.groups["inputs"].common == ("c1",)
    assert plc1.groups["inputs2"].common == ("C2",)
    assert plc1.groups["outputs"].common == ("v1", "v2")
    assert plc1.sides["east"][0] == "v1"


def test_the_labels_rename_the_pins_that_the_type_joins(tmp_path: Path) -> None:
    devices = 'PLC1 = C0_10DD2E_D("PLC1").spare()\nAI1 = PrintedThm("AI1", cpu=PLC1).spare()'
    assert record(tmp_path, devices).device("AI1").joins == (("COM1", "COM2", "COM3"),)


def test_the_labels_rename_a_guard_on_the_device(tmp_path: Path) -> None:
    g1 = record(tmp_path, 'G1 = PrintedGuarded("G1").spare()').device("G1")
    assert g1.parts["trip"].guards == "X1"
    assert list(g1.pins) == ["X1", "A2", "1", "96"]


# ── a fitted device and its host ────────────────────────────────────────


def test_a_host_jumper_lands_on_the_pin_that_the_host_renamed(tmp_path: Path) -> None:
    # Overload's jumper names top:5L3, the pin of Contactor that PrintedContactor prints L3.
    devices = (
        'OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
        'C1 = PrintedContactor("C1", single_phase=True).mount(OL1).pin(Return, N).spare("A1")\n'
        'T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")'
    )
    sheet = 'with power(P, N):\n    with wire(C1, OL1("1,2")): load(T1)'
    path = tmp_path / "panel.py"
    text = drawing(devices, sheet).replace('volts="24vdc"', 'volts="240vac"')
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.findings == []
    (jumper,) = [w for w in built.wires if w.kind == "jumper"]
    assert (str(jumper.start), str(jumper.end)) == ("OL1:4T2", "C1:L3")


AUX = 'AUX1 = PrintedAux("AUX1")\nC1 = Contactor("C1").mount(AUX1).pin({pin}, P)'


def test_a_host_names_the_pins_of_its_block_by_their_new_labels(tmp_path: Path) -> None:
    (decl,) = record(tmp_path, AUX.format(pin='"X2"')).pin_decls
    assert (decl.device.tag, decl.pins) == ("AUX1", ("X2",))


@pytest.mark.parametrize(
    ("pin", "label", "hint"),
    [
        ('"53"', "PrintedAux.labels renames 53 to X2", 'write "X2", the label that C1 prints'),
        (
            '"61..62"',
            "PrintedAux.labels renames 61 and 62 to X3 and X4",
            'write "X3..X4", the labels that C1 prints',
        ),
    ],
    ids=["name", "range"],
)
def test_a_host_reports_a_pin_of_its_block_that_labels_renamed(
    tmp_path: Path, pin: str, label: str, hint: str
) -> None:
    # The block's pins are named on its host, so the host reads the block's `labels`.
    err = stopped(tmp_path, AUX.format(pin=pin))
    assert err.frames[0].label == label
    assert err.hint == hint


# ── names that the labels renamed ───────────────────────────────────────


@pytest.mark.parametrize(
    ("line", "label", "hint"),
    [
        (
            'K1 = PrintedCard("K1").pin("1..4", P).spare()',
            "PrintedCard.labels renames 1, 2, 3 and 4 to C1, C2, C3 and C4",
            'write "C1..C4", the labels that K1 prints',
        ),
        (
            'K1 = PrintedCard("K1").pin("8..10", P).spare()',
            "PrintedCard.labels renames 8 to A4",
            'write ("A4", "9", "10"), the labels that K1 prints',
        ),
        (
            'K1 = PaddedCard("K1").pin("1..2", P).spare()',
            "PaddedCard.labels renames 1 and 2 to X01 and X02",
            'write ("X01", "X02"), the labels that K1 prints',
        ),
        (
            'K1 = PrintedCard("K1").spare("3")',
            "PrintedCard.labels renames 3 to C3",
            'write "C3", the label that K1 prints',
        ),
        (
            'FU1 = PrintedFuse("FU1", leads={"1": "RED"})',
            "PrintedFuse.labels renames 1 to LINE",
            'write "LINE", the label that FU1 prints',
        ),
    ],
    ids=["range", "part of a range", "padded range", "name", "leads"],
)
def test_a_name_of_the_type_that_labels_renamed_names_the_new_label(
    tmp_path: Path, line: str, label: str, hint: str
) -> None:
    err = stopped(tmp_path, line)
    assert err.code == "unknown-pin"
    assert err.frames[0].label == label
    assert err.hint == hint


def test_a_screw_of_the_type_that_labels_renamed_names_the_new_label(tmp_path: Path) -> None:
    err = stopped(tmp_path, 'FU1 = PrintedFuse("FU1")', "with power(P, N):\n    feed(FU1['1'])")
    assert err.frames[0].label == "PrintedFuse.labels renames 1 to LINE"
    assert err.hint == 'write "LINE", the label that FU1 prints'


def test_a_subclass_of_a_stand_in_names_the_class_that_writes_labels(tmp_path: Path) -> None:
    devices = 'class Later(PrintedFuse):\n    pass\nFU1 = Later("FU1", leads={"1": "RED"})'
    err = stopped(tmp_path, devices)
    assert err.frames[0].label == "PrintedFuse.labels renames 1 to LINE"


# ── mistakes in the labels ──────────────────────────────────────────────


def test_a_key_that_no_device_has_points_at_the_key(tmp_path: Path) -> None:
    devices = 'LS1 = TypoSwitch("LS1").spare()\nLS2 = TypoSwitch("LS2").spare()'
    (found,) = coded(record(tmp_path, devices), "labels-pin")
    assert found.level == "error"
    assert found.frames[0].label == "no pin 41"
    assert caret_text(found) == '"41"'
    assert found.problem == "TypoSwitch.labels renames 41, and LS1 and LS2 have no pin 41."
    assert found.hint == "name a pin by its name in LimitSwitch: 13 14 21 22"


def test_the_keys_of_a_stand_in_of_a_stand_in_name_the_pins_of_the_type(tmp_path: Path) -> None:
    devices = 'class Again(PrintedFuse):\n    labels = {"LINE": "X"}\nFU1 = Again("FU1").spare()'
    (found,) = coded(record(tmp_path, devices), "labels-pin")
    assert found.hint == "name a pin by its name in Fuse: 1 2"


def test_a_key_that_only_some_devices_have_is_no_mistake(tmp_path: Path) -> None:
    devices = (
        'CB1 = PrintedBreaker("CB1", poles=1).spare()\nCB2 = PrintedBreaker("CB2", poles=3).spare()'
    )
    project = record(tmp_path, devices)
    assert project.findings == []
    assert list(project.device("CB1").pins) == ["L1", "T1"]


def test_a_label_that_two_keys_give_points_at_the_second(tmp_path: Path) -> None:
    project = record(tmp_path, 'S1 = TwiceSwitch("S1").spare()\nS2 = TwiceSwitch("S2").spare()')
    # Two devices of the class make one finding.
    (found,) = coded(project, "labels-twice")
    assert found.frames[0].label == "1 again"
    assert caret_text(found) == '"14"'
    assert found.problem == (
        "TwiceSwitch.labels gives 13 and 14 the label 1, and each pin needs a label of its own."
    )
    assert found.hint == "give 14 another label"
    # The second key is dropped, so 14 keeps its name.
    assert list(project.device("S1").pins) == ["1", "14", "21", "22"]


def test_the_number_of_a_listed_contact_goes_in_the_dict_and_not_in_labels(tmp_path: Path) -> None:
    project = record(tmp_path, 'R1 = LabeledRelay("R1").spare()\nR2 = LabeledRelay("R2").spare()')
    # Two devices of the class make one finding.
    (found,) = coded(project, "labels-contact")
    assert caret_text(found) == '"13"'
    assert found.problem == (
        "LabeledRelay.labels renames 13, 14 and 22. Write the numbers of a contact in contacts=, "
        "not in labels."
    )
    assert found.hint == (
        'write class LabeledRelay(..., contacts={"1..2": "NO", "21..4": "NC"}), '
        "and remove 13, 14 and 22 from labels"
    )
    # The contacts keep their numbers, so a coil pin can't take one of them.
    assert list(project.device("R1").pins) == ["A1", "A2", "13", "14", "21", "22"]
    assert [f.code for f in project.findings] == ["labels-contact", "labels-twice"]


def test_a_label_that_a_contact_has_is_not_fixed_by_labels(tmp_path: Path) -> None:
    devices = (
        'class CoilOn13(Contactor, aux={"13..14": "NO"}):\n    labels = {"A1": "13"}\n'
        'C1 = CoilOn13("C1").spare()'
    )
    (found,) = coded(record(tmp_path, devices), "labels-twice")
    assert found.hint == (
        "give A1 another label, or give the contact with 13 other numbers in aux=, "
        'such as {"25..26": "NO"}'
    )


def test_a_label_that_a_pin_keeps_as_its_name_points_at_the_key(tmp_path: Path) -> None:
    project = record(tmp_path, 'LS1 = ClashSwitch("LS1").spare()')
    (found,) = coded(project, "labels-twice")
    assert found.frames[0].label == "14 is another pin"
    assert caret_text(found) == '"13"'
    assert (
        found.problem == "ClashSwitch.labels gives 13 the label 14, and the pin 14 keeps that name."
    )
    assert found.hint == "rename 14 too, or give 13 another label"
    assert list(project.device("LS1").pins) == ["13", "14", "21", "22"]


def test_an_unknown_pin_comes_with_the_findings_about_its_labels(tmp_path: Path) -> None:
    # The key 41 is a typo for 14, so the row's "2" names no pin. A second finding says why.
    project = record(tmp_path, 'LS1 = TypoSwitch("LS1").pin("2", P)')
    assert refused(project).code == "unknown-pin"
    (related,) = coded(project, "labels-pin")
    assert related.code == "labels-pin"
    assert related.problem == "TypoSwitch.labels renames 41, and LS1 has no pin 41."
    assert caret_text(related) == '"41"'


def test_an_unknown_pin_brings_only_the_missing_key_whose_label_it_names(
    tmp_path: Path,
) -> None:
    # CB1 has pins 3 to 6, so keys 3 to 6 are no mistake. Key 3 gives L2, the unknown name.
    devices = (
        'CB1 = PrintedBreaker("CB1", poles=3).spare()\n'
        'CB2 = PrintedBreaker("CB2", poles=1).pin("L2", P)'
    )
    project = record(tmp_path, devices)
    assert refused(project).code == "unknown-pin"
    assert [f.problem for f in coded(project, "labels-pin")] == [
        "PrintedBreaker.labels renames 3, and CB2 has no pin 3."
    ]


def test_a_name_that_no_missing_key_gives_brings_no_second_labels_pin(tmp_path: Path) -> None:
    # The key 41 is still a mistake, and the finding about it shows once.
    project = record(tmp_path, 'LS1 = TypoSwitch("LS1").pin("9", P)')
    assert refused(project).code == "unknown-pin"
    assert [f.problem for f in coded(project, "labels-pin")] == [
        "TypoSwitch.labels renames 41, and LS1 has no pin 41."
    ]


def test_a_key_written_twice_points_at_the_second(tmp_path: Path) -> None:
    repeats = (
        'class RepeatSwitch(LimitSwitch):\n    labels = {"13": "1", "14": "2", "13": "3"}\n'
        'LS1 = RepeatSwitch("LS1").spare()'
    )
    project = record(tmp_path, repeats)
    assert coded(project, "labels-twice") == []
    (found,) = coded(project, "key-twice")
    line = found.frames[0].lines[0]
    assert found.frames[0].caret == (0, line.rindex('"13"'), 4)
    assert found.message == (
        '"13" again, and Python keeps only the last entry, so the earlier "13": "1" is lost'
    )
    assert list(project.device("LS1").pins) == ["3", "2", "21", "22"]


def test_a_label_that_a_kept_pin_prints_is_another_pin(tmp_path: Path) -> None:
    devices = 'PLC1 = C0_10DD2E_D("PLC1").spare()\nAI1 = SharedThm("AI1", cpu=PLC1).spare()'
    project = record(tmp_path, devices)
    (found,) = coded(project, "labels-twice")
    assert found.frames[0].label == "Common is another pin"
    assert caret_text(found) == '"Common-1"'
    assert found.problem == (
        "SharedThm.labels gives Common-1 the label Common, and the pin Common-2 prints that label."
    )
    assert found.hint == "rename Common-2 too, or give Common-1 another label"
    assert "Common-1" in project.device("AI1").pins


@pytest.mark.parametrize(
    ("labels", "key"),
    [('{"13": "µµµµ", "41": "2"}', '"41"'), ('{"13": "1", "−": "2"}', '"−"')],
    ids=["text before", "key"],
)
def test_a_caret_on_a_key_counts_characters(tmp_path: Path, labels: str, key: str) -> None:
    devices = f'class Wide(LimitSwitch):\n    labels = {labels}\nLS1 = Wide("LS1").spare()'
    (found,) = coded(record(tmp_path, devices), "labels-pin")
    assert caret_text(found) == key


def test_a_caret_on_the_labels_line_counts_characters(tmp_path: Path) -> None:
    # A dict that is not written in place has no keys to point at, so the caret is on `labels`.
    devices = 'class Ünit(LimitSwitch): labels = dict(Z9="1")\nLS1 = Ünit("LS1").spare()'
    (found,) = coded(record(tmp_path, devices), "labels-pin")
    assert caret_text(found) == "labels"


def test_a_face_that_names_a_new_label_says_which_name_to_write(tmp_path: Path) -> None:
    devices = (
        "class FacedCard(RelayModule):\n"
        '    labels = {"1": "C1", "2": "C2"}\n'
        '    west = "C1 C2 3 4 5 6 7 8"\n'
        'K1 = FacedCard("K1").spare()'
    )
    advice = "Write the type's names 1 and 2, which FacedCard.labels renames to C1 and C2."
    assert advice in class_mistake(record(tmp_path, devices))


@pytest.mark.parametrize(
    ("host", "misfits"),
    [("Coiled", []), ("PrintedCoiled", ["H1 has no pin IN for TB1.trip to guard"])],
)
def test_a_host_guard_written_as_a_label_that_the_host_renamed_is_a_misfit(
    tmp_path: Path, host: str, misfits: list[str]
) -> None:
    # TripBlock guards plug:IN, the label that Coiled prints on x1. PrintedCoiled prints 1 there.
    devices = f'TB1 = TripBlock("TB1").spare()\nH1 = {host}("H1").mount(TB1).spare()'
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    found = [f for f in built.findings if f.code == "mount-misfit"]
    assert [f.frames[0].label for f in found] == misfits
    assert [f.hint for f in found] == ["mount TB1 on a device with a pin IN" for _ in misfits]


def test_a_label_with_a_colon_is_warned_at_its_key(tmp_path: Path) -> None:
    devices = 'class Colon(LimitSwitch):\n    labels = {"14": "2:3"}\nLS1 = Colon("LS1").spare()'
    (warned,) = coded(record(tmp_path, devices), "name-colon")
    assert warned.level == "warning"
    assert warned.frames[0].lines == ('labels = {"14": "2:3"}',)
    assert caret_text(warned) == '"2:3"'
    assert warned.hint.startswith('name the pin without a colon, such as "23"')


def test_labels_that_are_not_a_dict_of_text_raise_type_error() -> None:
    with pytest.raises(TypeError, match=r"Spaced\.labels: '1 2' is not a dict"):

        class Spaced(LimitSwitch):
            labels = "1 2"  # ty: ignore[invalid-assignment]

    with pytest.raises(
        TypeError, match=r"Numbered\.labels: \{13: '1'\} is not a dict from each pin"
    ):

        class Numbered(LimitSwitch):
            labels = {13: "1"}  # ty: ignore[invalid-assignment]

    with pytest.raises(
        TypeError, match=r"Annotated\.labels: .* write it as a plain class attribute"
    ):

        class Annotated(LimitSwitch):
            labels: dict[str, str] = {"13": "1"}  # ty: ignore[incompatible-attribute-override]
