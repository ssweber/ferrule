"""The size and the kind of a wire: from `gauge=` and `kind=`, in the wire list and on the pages.

`tests/test_wire_colors.py` tests which wires an exception covers, with colors.
The tests here state all three details at each place that takes one.
`tests/test_protection.py` tests the checks that read a gauge.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text
from test_strips import build_any
from test_wire_colors import HEAD, PANEL, REACHES, REVIEWED, SPARE, page_texts
from ways import WAYS

from ferrule import Cable
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.details import Details, Gauge, LineValues, read_gauge, read_kind
from ferrule.findings import Where
from ferrule.hardware.automationdirect import ZL_C0_CBL20, ZL_C0_CBL20_1, ZL_C0_CBL20_2
from ferrule.hardware.generic import M12_4, Cordset
from ferrule.lock import read_lock
from ferrule.project import labels_code
from ferrule.wirelist import wire_list, wire_list_csv

ALL = 'color="VIO", gauge="14 AWG", kind="high temp"'
"""The three details as a place states them."""

SAID = ("VIO", "14 AWG", "HIGH TEMP")
"""The three details as the wire list and the pages print them."""

OVEN = """\
OVEN = dict(gauge="14 AWG", kind="high temp")
with Sheet("Oven"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("22", **OVEN)):               load(R1)
        with wire(LS2.no("23", gauge="14 AWG")):       load(R2)
    with power(DC_24V), wire(LS3.no("24")):            load(R3)
R3.pin("A2", DC_0V, color="ORG", gauge="16 AWG")
"""


def built_of(tmp_path: Path, text: str) -> BuiltProject:
    return build_any(tmp_path, text)[1]


def oven(tmp_path: Path, old: str = "", new: str = "") -> BuiltProject:
    """Build the oven of the issue, with *new* in place of *old*."""
    assert old in OVEN
    return built_of(tmp_path, PANEL + OVEN.replace(old, new, 1))


def details(built: BuiltProject) -> dict[tuple[str, str], tuple[str, str, str]]:
    """Return the color, the gauge and the kind of each wire of the wire list, by its two ends."""
    return {(row.start, row.end): (row.color, row.gauge, row.kind) for row in wire_list(built)}


def stated(built: BuiltProject) -> dict[tuple[str, str], tuple[str, str, str]]:
    """Return `details()` of each wire that has a gauge or a kind."""
    return {ends: each for ends, each in details(built).items() if any(each[1:])}


def detail_codes(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the level of each finding about a detail, and of each error.

    The drawings here leave out a few devices of `PANEL`, so those errors do not count.
    """
    words = ("color", "gauge", "kind", "text-value")
    return [
        (f.code, f.level)
        for f in built.findings
        if f.code not in SPARE and (f.level == "error" or any(word in f.code for word in words))
    ]


# ── The example of the issue ────────────────────────────────────────────


def test_the_wire_list_has_the_gauge_and_the_kind(tmp_path: Path) -> None:
    built = oven(tmp_path)
    assert detail_codes(built) == []
    assert stated(built) == {
        ("LS1:14", "R1:A1"): ("BLU", "14 AWG", "HIGH TEMP"),
        ("LS2:14", "R2:A1"): ("BLU", "14 AWG", ""),
        ("0vdc", "R3:A2"): ("ORG", "16 AWG", ""),
    }
    # Nothing uses FU1 of `PANEL`, so the first line says that the build is not clean.
    _, header, *rows = wire_list_csv(built).splitlines()
    assert header == "Wire,From,To,Color,Gauge,Kind,Sheet,Source"
    assert any(row.startswith("22,LS1:14,R1:A1,BLU,14 AWG,HIGH TEMP,") for row in rows)


@pytest.mark.parametrize("way", WAYS)
def test_a_page_prints_what_a_row_states_beside_one_slash(tmp_path: Path, way: str) -> None:
    text = "".join(page_texts(oven(tmp_path), way))
    for said in ("14 AWG HIGH TEMP", "14 AWG", "ORG 16 AWG"):
        assert text.count(f">{said}<") == 1
    # The number stands alone.
    assert ">22<" in text


# ── Each place that takes a detail ──────────────────────────────────────


@pytest.mark.parametrize("case", REACHES)
def test_each_place_that_takes_a_color_takes_all_three(tmp_path: Path, case: str) -> None:
    rows, covered, _ = REACHES[case]
    built = built_of(tmp_path, REVIEWED + rows.replace('color="VIO"', ALL))
    assert {f.code for f in built.findings if f.level == "error"} <= SPARE
    assert {(str(w.start), str(w.end)) for w in built.wires if w.mark == SAID} == covered
    assert stated(built) == dict.fromkeys(covered, SAID)
    for way in WAYS:
        assert sum(p.count(f">{' '.join(SAID)}<") for p in page_texts(built, way)) == 1


PARTS = {
    "a device": ("", 'LS1.no("7", {})'),
    "a device, with no number": ("", "LS1.no({})"),
    "a part": ("", 'LS1.contact.no("7", {})'),
    "a normally closed contact": (
        'with MAIN: R9 = ControlRelay("R9", contacts="DPDT")\n',
        'R9.contact[1].nc("7", {})',
    ),
    "a contact by its position": (
        'with MAIN: R9 = ControlRelay("R9", contacts="DPDT")\n',
        'R9.contact[1].no("7", {})',
    ),
    "a relay of a module": (
        "from ferrule.hardware.automationdirect import RS4N_DE\n"
        'with MAIN: MOD = RS4N_DE("R5-8", relays="R5..R8")\n'
        "R5, R6, R7, R8 = MOD.relays\n",
        'R5("7", {})',
    ),
    "a detail in each of two calls": ("", 'LS1.no("7", color="VIO", kind="MTW")({})'),
}


@pytest.mark.parametrize("case", PARTS)
def test_a_part_that_a_row_names_takes_all_three(tmp_path: Path, case: str) -> None:
    more, part = PARTS[case]
    rows = 'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V), wire({}): load(R1)\n'
    built = built_of(tmp_path, PANEL + more + rows.format(part.format(ALL)))
    assert not [f for f in built.findings if "label" in f.code or "-place" in f.code]
    (one,) = stated(built).items()
    assert one[0][1] == "R1:A1"
    assert one[1] == SAID


def test_each_detail_can_come_from_a_call_of_its_own(tmp_path: Path) -> None:
    text = 'with wire(LS1.no("22", kind="high temp")(gauge="14 AWG")):'
    built = oven(tmp_path, 'with wire(LS1.no("22", **OVEN)):', text)
    assert details(built)["LS1:14", "R1:A1"] == ("BLU", "14 AWG", "HIGH TEMP")


def test_a_gauge_covers_each_line_of_a_part(tmp_path: Path) -> None:
    text = """\
P1, P2, P3 = Rail.supply("P1", "P2", "P3", volts="480vac")
with MAIN: C1 = Contactor("C1").spare("A1", "A2")
with FIELD: M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(P1, P2, P3), wire(C1("4,5,6", color="BRN,ORG,YEL", gauge="10 AWG")): load(M1)
"""
    listed = {
        row.number: (row.color, row.gauge) for row in wire_list(built_of(tmp_path, HEAD + text))
    }
    assert [listed[n] for n in "456"] == [("BRN", "10 AWG"), ("ORG", "10 AWG"), ("YEL", "10 AWG")]


def test_a_supply_states_the_details_of_its_circuit_and_no_page_prints_them(tmp_path: Path) -> None:
    text = PANEL.replace(
        'neutral="N", volts="120vac"', 'neutral="N", volts="120vac", gauge="12 AWG"'
    )
    text = text.replace('pos("24vdc")', 'pos("24vdc", gauge="16 AWG", kind="MTW")')
    built = built_of(tmp_path, text + OVEN.replace('color="ORG", gauge="16 AWG"', ""))
    assert detail_codes(built) == []
    by_number: dict[str, set[tuple[str, str]]] = {}
    for row in wire_list(built):
        by_number.setdefault(row.number, set()).add((row.gauge, row.kind))
    assert by_number == {
        "L1": {("12 AWG", "")},
        # The neutral is a line of the supply too.
        "N": {("12 AWG", "")},
        "24vdc": {("16 AWG", "MTW")},
        "0vdc": {("", "")},
        "PE": {("", "")},
        # A row states another value for one of the two details, or for both.
        "22": {("14 AWG", "HIGH TEMP")},
        "23": {("14 AWG", "MTW")},
        "24": {("16 AWG", "MTW")},
    }
    pages = "".join(page_texts(built, "us"))
    assert ">14 AWG<" in pages
    assert "16 AWG" not in pages and "12 AWG" not in pages and "MTW" not in pages


MADE = """\
W1 = Cable("W1", cores=["BN", 2], ends=(MAIN, FIELD))
with MAIN: TB = Strip("TB", T=Terminals(4))
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("4", {0}), TB[1], W1.BN, LS2.no("5", {0}), W1[2], TB[2]): load(R1)
"""


def test_no_detail_reaches_a_core_of_a_cable(tmp_path: Path) -> None:
    text = PANEL.replace('pos("24vdc")', 'pos("24vdc", gauge="16 AWG", kind="MTW")')
    built = built_of(tmp_path, text + MADE.format(ALL))
    assert detail_codes(built) == []
    listed = details(built)
    assert listed["LS1:14", "TB:1"] == SAID
    assert listed["TB:1", "W1:BN"] == listed["W1:BN", "LS2:13"] == ("BRN", "", "")
    # The marking of core 2 is no color, and it is a core all the same.
    assert listed["LS2:14", "W1:2"] == listed["W1:2", "TB:2"] == ("", "", "")
    assert listed["TB:2", "R1:A1"] == SAID
    for way in WAYS:
        assert sum(p.count(f">{' '.join(SAID)}<") for p in page_texts(built, way)) == 2


def test_a_supply_states_nothing_for_a_factory_lead(tmp_path: Path) -> None:
    text = PANEL.replace('LimitSwitch("LS2")', 'LimitSwitch("LS2", leads={"14": "BU"})')
    text = text.replace('pos("24vdc")', 'pos("24vdc", gauge="16 AWG", kind="MTW")')
    row = 'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V), wire(LS2.no("1")): load(R2)\n'
    built = built_of(tmp_path, text + row)
    assert details(built)["LS2:14", "R2:A1"] == ("BLU", "", "")
    assert detail_codes(built) == []


@pytest.mark.parametrize(("marking", "has"), [("BU", "BLU and "), ("1", "")])
def test_a_detail_that_reaches_only_a_factory_lead_is_a_warning(
    tmp_path: Path, marking: str, has: str
) -> None:
    lead = f'LimitSwitch("LS2", leads={{"14": "{marking}"}})'
    text = PANEL.replace('LimitSwitch("LS2")', lead)
    row = 'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V), wire(LS2.no("1", {})): load(R2)\n'
    built = built_of(tmp_path, text + row.format(ALL))
    assert details(built)["LS2:14", "R2:A1"][1:] == ("", "")
    unused = [f for f in built.findings if f.code.endswith("-unused") and f.code not in SPARE]
    unused.sort(key=lambda f: f.code)
    assert [(f.code, f.level, f.problem) for f in unused] == [
        ("color-unused", "warning", f"Wire 1 is {has}not VIO, because it is the lead LS2:14."),
        ("gauge-unused", "warning", "Wire 1 is not 14 AWG, because it is the lead LS2:14."),
        ("kind-unused", "warning", "Wire 1 is not HIGH TEMP, because it is the lead LS2:14."),
    ]
    # No place in the drawing can state a detail of a lead.
    assert [f.hint for f in unused] == ["remove color=", "remove gauge=", "remove kind="]


# Both wires of LS1 are leads.
LEADS = PANEL.replace('LimitSwitch("LS1")', 'LimitSwitch("LS1", leads={"13": "BN", "14": "BU"})')
ON_LEADS = """\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no): load(R1)
"""


def unused(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return the code, the caret and the problem of each detail that no wire takes."""
    details = {f"{detail}-unused": f"remove {detail}=" for detail in TWO}
    each = [f for f in built.findings if f.code in details]
    assert all((f.level, f.hint) == ("warning", details[f.code]) for f in each)
    return [(f.code, caret_text(f), f.problem) for f in each]


@pytest.mark.parametrize("detail", ["color", "gauge", "kind"])
def test_a_supply_that_reaches_only_leads_has_no_use_for_a_detail(
    tmp_path: Path, detail: str
) -> None:
    said = TWO[detail][1]
    text = LEADS.replace('pos("24vdc")', f'pos("24vdc", {said})')
    why = f"PS1:+ reaches only factory leads and cable cores, such as LS1:13, so {said} has no effect."
    assert unused(built_of(tmp_path, text + ON_LEADS)) == [(f"{detail}-unused", said, why)]
    # A wire that the shop makes takes the detail, before the leads or after them.
    plain = "        with wire(LS2.no): load(R2)\n"
    head = ON_LEADS[: ON_LEADS.index("        with wire")]
    for rows in (ON_LEADS + plain, head + plain + ON_LEADS[len(head) :]):
        assert unused(built_of(tmp_path, text + rows)) == []


def test_a_supply_that_reaches_only_cores_has_no_use_for_a_detail(tmp_path: Path) -> None:
    text = """\
L1, N = Rail.supply("L1", neutral="N", volts="24vdc", gauge="14 AWG")
W1 = Cable("W1", cores=["BN", "BU"], ends=(MAIN, FIELD))
with FIELD: SV1 = GasValve("SV1", leads={"1": "BK", "2": "BK"})
with Sheet("S"):
    with power(L1, ret=N), wire(W1.BN): load(SV1)
"""
    problem = (
        "L1 and N reach only factory leads and cable cores, such as SV1:1, so "
        'gauge="14 AWG" has no effect.'
    )
    assert unused(built_of(tmp_path, HEAD + text)) == [("gauge-unused", 'gauge="14 AWG"', problem)]


def test_a_supply_whose_lead_has_the_stated_color_is_no_finding(tmp_path: Path) -> None:
    text = LEADS.replace('pos("24vdc")', 'pos("24vdc", color="BRN")')
    assert unused(built_of(tmp_path, text + ON_LEADS)) == []


def test_a_supply_that_reaches_no_wire_is_no_finding(tmp_path: Path) -> None:
    text = LEADS.replace('pos("24vdc")', 'pos("24vdc", gauge="14 AWG")')
    assert unused(built_of(tmp_path, text)) == []


def test_a_call_that_states_a_detail_for_a_supply_that_uses_it_is_no_finding(
    tmp_path: Path,
) -> None:
    text = """\
(L1, N1), (L2, N2) = (
    Rail.supply(f"L{i}", neutral=f"N{i}", volts="120vac", gauge="14 AWG") for i in (1, 2)
)
with FIELD: LS1, LS2 = LimitSwitch("LS1", leads={"13": "BN", "14": "BU"}), LimitSwitch("LS2")
with FIELD: SV1, SV2 = (GasValve(f"SV{i}", leads={"1": "BK", "2": "BK"}) for i in (1, 2))
with Sheet("S"):
    with power(L1, ret=N1), wire(LS1.no): load(SV1)
    with power(L2, ret=N2), wire(LS2.no): load(SV2)
"""
    assert unused(built_of(tmp_path, HEAD + text)) == []


def test_two_kinds_on_a_supply_that_reaches_only_leads_are_one_finding(tmp_path: Path) -> None:
    rows = ON_LEADS.replace("DC_24V", 'PS1.pos("24vdc", kind="{}")')
    more = "    with power(" + rows.split("    with power(")[1].replace(
        "LS1.no): load(R1)", "LS1.no): ..."
    )
    built = built_of(tmp_path, LEADS + rows.format("MTW") + more.format("THHN"))
    assert [f.code for f in built.findings if "kind" in f.code] == ["two-kinds"]


def test_green_on_a_supply_that_reaches_only_leads_is_one_finding(tmp_path: Path) -> None:
    text = LEADS.replace('pos("24vdc")', 'pos("24vdc", color="GRN")')
    built = built_of(tmp_path, text + ON_LEADS)
    assert [f.code for f in built.findings if "color" in f.code or "green" in f.code] == [
        "color-unused"
    ]


@pytest.mark.parametrize("said", ['color="ORG"', 'gauge="24 AWG"', 'kind="mtw"'])
def test_the_wire_list_has_no_detail_that_no_wire_can_take(tmp_path: Path, said: str) -> None:
    built = built_of(tmp_path, LEADS.replace('pos("24vdc")', f'pos("24vdc", {said})') + ON_LEADS)
    # A gauge that thin has a `thin-gauge` warning where a wire takes it.
    assert detail_codes(built) == [(f"{said.partition('=')[0]}-unused", "warning")]
    assert details(built) == details(built_of(tmp_path, LEADS + ON_LEADS))


def test_two_kinds_for_a_number_that_is_only_a_lead_are_unused_and_no_conflict(
    tmp_path: Path,
) -> None:
    text = """\
with FIELD: SV1 = GasValve("SV1", leads={"1": "BK", "2": "BK"})
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("6", kind="a")): load(SV1)
        with wire(LS2.no("6", kind="b")): load(SV1)
"""
    assert [code for code, _ in detail_codes(built_of(tmp_path, PANEL + text))] == [
        "kind-unused",
        "kind-unused",
    ]


def test_no_fuse_check_reads_a_gauge_on_a_core(tmp_path: Path) -> None:
    text = PANEL.replace('Fuse("FU1")', 'Fuse("FU1", amps=10)')
    rows = MADE.replace("LS1.no(", "FU1(").replace('LS2.no("5", {0})', 'LS2.no("5")')
    built = built_of(tmp_path, text + rows.format('gauge="18 AWG"'))
    # The wire from FU1 to the terminal is on the same point as core BN.
    assert detail_codes(built) == [("wire-gauge", "error")]
    text = text.replace('LimitSwitch("LS2")', 'LimitSwitch("LS2", leads={"13": "BN"})')
    row = 'with wire(FU1("4", gauge="18 AWG"), LS2.no("5")): load(R1)'
    rows = f'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V):\n        {row}\n'
    assert detail_codes(built_of(tmp_path, text + rows)) == [("gauge-unused", "warning")]


# ── The size of a cable's cores ─────────────────────────────────────────

# FU1 feeds LS1 and LS2 through a cable each. The class of the cables states the size.
SIZED = """\
class Tray(Cable):
    gauge = "{size}"
    cores = ["BN", "BU"]
W1 = Tray("W1", ends=(MAIN, FIELD))
W2 = Tray("W2", ends=(MAIN, FIELD))
with MAIN: TB = Strip("TB", T=Terminals(8))
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(FU1("5")):
        with wire(TB[1], W1.BN, LS1.no("6"), W1.BU, TB[2]): load(R1)
        with wire(TB[3], W2.BN, LS2.no("7"), W2.BU, TB[4]): load(R2)
"""


def sized(tmp_path: Path, size: str, amps: float, old: str = "", new: str = "") -> BuiltProject:
    """Build `SIZED` with cores of *size* behind a fuse of *amps*, and with *new* in place of *old*."""
    text = PANEL.replace('Fuse("FU1")', f'Fuse("FU1", amps={amps})') + SIZED.format(size=size)
    assert old in text
    return built_of(tmp_path, text.replace(old, new, 1))


def test_a_wire_on_a_core_has_the_size_that_the_class_of_the_cable_states(tmp_path: Path) -> None:
    built = sized(tmp_path, "18 AWG", 5)
    assert detail_codes(built) == []
    listed = {ends: said[1] for ends, said in details(built).items()}
    assert {ends for ends, size in listed.items() if size} == {
        ends for ends in listed if any(end.startswith(("W1:", "W2:")) for end in ends)
    }
    assert set(listed.values()) == {"", "18 AWG"}
    assert [cable.gauge for cable in built.cables] == ["18 AWG", "18 AWG"]
    # The class states no description, so the BOM has the size there.
    assert ("", "Cable", "", "18 AWG", "1", "W1") in bom(built)
    # No page prints the size, because no row states it.
    assert not any(wire.mark for wire in built.wires)


def test_a_size_that_a_row_states_on_a_core_alone_is_a_warning(tmp_path: Path) -> None:
    old, new = 'LS1.no("6"), W1.BU, TB[2]', 'LS1.no("6", gauge="16 AWG"), W1.BU'
    built = sized(tmp_path, "18 AWG", 5, old, new)
    # The wire from W1:BU to R1 is on the core too.
    assert [problem for _, _, problem in unused(built)] == [
        "Wire 6 is 18 AWG and not 16 AWG, because it is the core W1:BU."
    ]
    built = sized(tmp_path, "16 AWG", 5, old, new)
    assert unused(built) == []


def test_a_supply_that_states_the_size_of_its_cores_is_no_finding(tmp_path: Path) -> None:
    text = """\
class Tray(Cable): gauge = "18 AWG"
L1, N = Rail.supply("L1", neutral="N", volts="24vdc", gauge="{}")
W1 = Tray("W1", cores=["BN", "BU"], ends=(MAIN, FIELD))
with FIELD: SV1 = GasValve("SV1", leads={{"1": "BK", "2": "BK"}})
with Sheet("S"):
    with power(L1, ret=N), wire(W1.BN): load(SV1)
"""
    assert unused(built_of(tmp_path, HEAD + text.format("18 AWG"))) == []
    assert [code for code, *_ in unused(built_of(tmp_path, HEAD + text.format("14 AWG")))] == [
        "gauge-unused"
    ]


def test_a_wire_between_cores_of_two_sizes_has_both(tmp_path: Path) -> None:
    text = """\
class Thin(Cable): gauge = "18 AWG"
class Thick(Cable): gauge = "16 AWG"
BOX = Location("Box")
W1 = Thin("W1", cores=["BN"], ends=(MAIN, BOX))
W2 = Thick("W2", cores=["BN"], ends=(BOX, FIELD))
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(FU1("5"), W1.BN, W2.BN, LS1.no("6")): load(R1)
"""
    fused = PANEL.replace('Fuse("FU1")', 'Fuse("FU1", amps=8)')
    built = built_of(tmp_path, fused + text)
    assert details(built)["W1:BN", "W2:BN"] == ("BRN", "18 AWG, 16 AWG", "")
    # A fuse of 10 A at most may protect 16 AWG, and one of 7 A at most 18 AWG.
    (error,) = [f for f in built.findings if f.code == "wire-gauge"]
    assert [frame.label for frame in error.frames] == ["18 AWG cores", "FU1 is rated 8 A"]


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
def test_the_fuse_check_reads_the_size_of_the_cores(tmp_path: Path, turned: bool) -> None:
    first, second = (f'{w} = Tray("{w}", ends=(MAIN, FIELD))\n' for w in ("W1", "W2"))
    old, new = first + second, second + first if turned else first + second
    built = sized(tmp_path, "18 AWG", 10, old, new)
    # The two cables are one finding, because one fuse is too large for both.
    assert detail_codes(built) == [("wire-gauge", "error")]
    (error,) = [f for f in built.findings if f.code == "wire-gauge"]
    assert error.problem == (
        "FU1 protects 18 AWG wire at 10 A, and NEC 240.4(D) allows 7 A at most on 18 AWG copper."
    )
    assert error.hint == "use a cable with 16 AWG cores, or use a FU1 rated 7 A or less"
    assert [frame.label for frame in error.frames] == ["18 AWG cores"] * 2 + ["FU1 is rated 10 A"]
    assert caret_text(error).startswith('Tray("W2"' if turned else 'Tray("W1"')
    assert detail_codes(sized(tmp_path, "18 AWG", 7, old, new)) == []
    assert detail_codes(sized(tmp_path, "16 AWG", 10, old, new)) == []


@pytest.mark.parametrize("size", ["18 AWG", "8 AWG"])
def test_a_gauge_and_a_cable_of_one_size_under_one_fuse_are_one_finding(
    tmp_path: Path, size: str
) -> None:
    text = PANEL.replace('Fuse("FU1")', 'Fuse("FU1", amps=10)')
    text = text.replace('pos("24vdc")', f'pos("24vdc", gauge="{size}")')
    built = built_of(tmp_path, text + SIZED.format(size=size))
    code = "wire-gauge" if size == "18 AWG" else "gauge-unchecked"
    (finding,) = [f for f in built.findings if f.code in ("wire-gauge", "gauge-unchecked")]
    assert finding.code == code
    assert [frame.label for frame in finding.frames][:3] == [size, f"{size} cores", f"{size} cores"]
    if code == "wire-gauge":
        assert finding.hint == (
            'write gauge="16 AWG" and use a cable with 16 AWG cores, or use a FU1 rated 7 A or less'
        )


# PX1 plugs into an extension, and the extension into a cordset. No wire lands on the extension.
EXTENDED = """\
class Ext(Extension, connector=M12_4): gauge = "18 AWG"
class Cord(Cordset, connector=M12_4): gauge = "16 AWG"
with FIELD: PX1 = Sensor("PX1", connector=M12_4).mount([Ext(), Cord()])
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(FU1("5"), PX1("6")): load(R1)
"""
# A ZIPLink cable carries wire 10 from the module ZL1 to the card.
ZIPLINK = """\
from ferrule.hardware.automationdirect import *
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin("C1", DC_0V)
    PLC1.spare("ETH", "24vdc", "0V", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8", "V1")
    PLC1.spare("Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
with Sheet("S"):
    with power(DC_24V), wire(FU1("9"), LS1.no("10")): sense(PLC1.x[1])
"""


@pytest.mark.parametrize(
    ("text", "code", "caret"),
    [(EXTENDED, "wire-gauge", "Ext()"), (ZIPLINK, "gauge-unchecked", "ZL_C0_CBL20()")],
    ids=["an extension", "a ZIPLink cable"],
)
def test_the_fuse_check_reads_a_cable_that_plugs_in_at_both_ends(
    tmp_path: Path, text: str, code: str, caret: str
) -> None:
    fused = PANEL.replace('Fuse("FU1")', 'Fuse("FU1", amps=10)')
    built = built_of(tmp_path, fused + text)
    assert [f for f, _ in detail_codes(built)] == [code]
    (finding,) = [f for f in built.findings if f.code == code]
    assert caret_text(finding) == caret
    # A row that no fuse protects gives no finding.
    row = text.replace('FU1("5")', 'LS3.no("5")').replace('FU1("9")', 'LS3.no("9")')
    assert detail_codes(built_of(tmp_path, fused + row)) == []


def test_a_thin_core_gets_the_note_and_no_warning(tmp_path: Path) -> None:
    built = sized(tmp_path, "22 AWG", 2)
    assert detail_codes(built) == [("gauge-unchecked", "info")]
    (note,) = [f for f in built.findings if f.code == "gauge-unchecked"]
    assert note.hint == "check by hand that 22 AWG wire may be protected at 2 A"


def test_a_core_that_no_fuse_protects_gets_no_finding(tmp_path: Path) -> None:
    built = sized(tmp_path, "22 AWG", 2, 'wire(FU1("5"))', 'wire(LS3.no("5"))')
    assert detail_codes(built) == []


PREMADE = {
    "a cordset": (
        "class Cord(Cordset, connector=M12_4):{}\n"
        'with FIELD: PX1 = Sensor("PX1", connector=M12_4).mount(Cord())\n',
        {"PX1:BN", "PX1:BU", "PX1:BK"},
    ),
    # The pins of a field box are the cores of its cable.
    "a field box": (
        "class Box(FieldBox, connector=M12_4):{}\n"
        '    BN, BU, WH = Pin("BN", wires=1), Pin("BU", wires=1), Pin("WH")\n'
        '    port1 = Attach("BN", "BU", "WH", kind="connector", numbers=["1", "3", "4"])\n'
        '    port2 = Attach("BN", "BU", kind="connector", numbers=["1", "3"])\n'
        "with FIELD:\n"
        '    PX1 = Sensor("PX1", connector=M12_4)\n'
        '    BOX1 = Box("BOX1").mount(port1=PX1)\n',
        {"BOX1:BN", "BOX1:BU", "BOX1:WH"},
    ),
}


@pytest.mark.parametrize("case", PREMADE)
def test_the_class_of_a_premade_cable_states_the_size_of_its_cores(
    tmp_path: Path, case: str
) -> None:
    text, cores = PREMADE[case]
    head = "from ferrule.parts import Attach, Pin\n"
    rows = (
        'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V), wire(FU1("5"), PX1("6")): load(R1)\n'
    )
    fused = PANEL.replace('Fuse("FU1")', 'Fuse("FU1", amps=10)')
    said = '\n    part = "P-1"\n    gauge = "18 AWG"'
    built = built_of(tmp_path, head + fused + text.format(said) + rows)
    sizes = {end: said[1] for ends, said in details(built).items() for end in ends}
    assert {end: sizes[end] for end in cores} == dict.fromkeys(cores, "18 AWG")
    assert detail_codes(built) == [("wire-gauge", "error")]
    assert [(row[3], row[5]) for row in bom(built) if row[0] == "P-1"] == [
        ("18 AWG", min(cores).partition(":")[0])
    ]
    plain = built_of(tmp_path, head + fused + text.format('\n    part = "P-1"') + rows)
    assert {row.gauge for row in wire_list(plain)} == {""}
    assert detail_codes(plain) == []


class Series(Cable):
    gauge = "18 AWG"


class Four(Series):
    part = "S-4"
    cores = 4


class Other(Four):
    part = "S-4-X"


class SameCable(Four):
    description = "the same part"


class Shielded(Cable):
    """A class that states no size."""


class Mixed(Shielded, Series):
    part = "T-6"


class CordSeries(Cordset, connector=M12_4):
    gauge = "22 AWG"


class Cord2(CordSeries):
    part = "C-2"


class Cord5(Cord2):
    part = "C-5"


@pytest.mark.parametrize(
    ("cls", "size"),
    [
        (Cable, None),
        (Series, "18 AWG"),
        (Four, "18 AWG"),
        # Another part number has a size of its own, or none.
        (Other, None),
        (SameCable, "18 AWG"),
        # The second base states the size.
        (Mixed, "18 AWG"),
        (Cordset, None),
        (Cord2, "22 AWG"),
        (Cord5, None),
        (ZL_C0_CBL20, "24 AWG"),
        (ZL_C0_CBL20_1, "24 AWG"),
        (ZL_C0_CBL20_2, "24 AWG"),
    ],
)
def test_a_class_inherits_the_size_of_a_series_and_not_of_another_part(
    cls: type[Cable] | type[Cordset], size: str | None
) -> None:
    assert cls._gauge == (None if size is None else read_gauge(size))
    assert cls.gauge == size


@pytest.mark.parametrize("base", [Cable, Cordset])
@pytest.mark.parametrize("wrong", ["18", 18, "17 AWG", "", "18 AWG,16 AWG"])
def test_a_wrong_size_in_a_class_raises(base: type, wrong: object) -> None:
    with pytest.raises(
        TypeError, match=r"^Bad\.gauge: .* is not a wire size\. Hint: write one size in AWG"
    ):
        type("Bad", (base,), {"gauge": wrong})


@pytest.mark.parametrize("base", [Cable, Cordset])
def test_an_annotated_size_in_a_class_raises(base: type) -> None:
    with pytest.raises(TypeError, match="write it as a plain class attribute"):
        type("Bad", (base,), {"gauge": "18 AWG", "__annotations__": {"gauge": "str"}})


def test_a_pin_keeps_the_details_of_the_number_that_it_does_not_state(tmp_path: Path) -> None:
    rows = """\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1", color="VIO", gauge="14 AWG")) as ONE: load(R1)
R2.pin("A1", ONE, gauge="16 AWG")
R2.pin("A2", DC_0V)
"""
    built = built_of(tmp_path, PANEL + rows)
    assert detail_codes(built) == []
    each = {
        end: said
        for ends, said in details(built).items()
        for end in ends
        if end in ("R1:A1", "R2:A1")
    }
    assert each == {"R1:A1": ("VIO", "14 AWG", ""), "R2:A1": ("VIO", "16 AWG", "")}


def test_a_drawing_that_states_none_has_two_empty_columns(tmp_path: Path) -> None:
    built = built_of(
        tmp_path, PANEL + 'with Sheet("S"):\n    with power(DC_24V, ret=DC_0V): load(R1)\n'
    )
    assert stated(built) == {}
    assert not any(wire.mark for wire in built.wires)


# ── Findings ────────────────────────────────────────────────────────────

TWICE = """\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("1", {})): load(R1)
        with wire(LS2.no("1", {})): load(R1)
"""
TWO = {
    "gauge": ("error", 'gauge="14 AWG"', 'gauge="16 AWG"', ("14 AWG", "16 AWG")),
    "kind": ("warning", 'kind="high temp"', 'kind="MTW"', ("HIGH TEMP", "MTW")),
    "color": ("warning", 'color="ORG"', 'color="VIO"', ("ORG", "VIO")),
}


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("detail", TWO)
def test_two_values_for_one_number_are_a_finding_in_each_order(
    tmp_path: Path, detail: str, turned: bool
) -> None:
    level, one, two, (first, second) = TWO[detail]
    if turned:
        one, two, first, second = two, one, second, first
    built = built_of(tmp_path, PANEL + TWICE.format(one, two))
    (found,) = [f for f in built.findings if f.code.startswith("two-")]
    assert (found.code, found.level) == (f"two-{detail}s", level)
    assert found.problem == f"Wire 1 is {second} at one place and {first} at another."
    assert [caret_text(found, i) for i in (0, 1)] == [two, one]
    # The list has neither value.
    assert {getattr(row, detail) for row in wire_list(built) if row.number == "1"} == {""}


def test_two_values_on_two_pins_are_a_finding(tmp_path: Path) -> None:
    text = 'R3.pin("A2", DC_0V, gauge="14 AWG")\nR3.pin("A2"'
    built = oven(tmp_path, 'R3.pin("A2"', text)
    assert detail_codes(built) == [("two-gauges", "error")]


# Two supplies whose circuits meet on wire 5, each with its own fuse.
MEET = """\
L1, N1 = Rail.supply("L1", neutral="N1", volts="120vac"{})
L2, N2 = Rail.supply("L2", neutral="N2", volts="120vac"{})
with MAIN: FU1, FU2, R1 = Fuse("FU1", amps=10), Fuse("FU2", amps=10), ControlRelay("R1")
with Sheet("S"):
"""
MEETING = [
    '    with power(L1, ret=N1), wire(FU1("5")): load(R1)\n',
    '    with power(L2), wire(FU2("5")): load(R1)\n',
]


def meet(tmp_path: Path, one: str, two: str, turned: bool) -> BuiltProject:
    """Build two supplies that state *one* and *two*, with the rows turned round when *turned*."""
    said = [f", {each}" if each else "" for each in (one, two)]
    rows = MEETING[::-1] if turned else MEETING
    return built_of(tmp_path, HEAD + MEET.format(*said) + "".join(rows))


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize(
    ("one", "two", "listed", "codes"),
    [
        ('gauge="18 AWG"', 'gauge="18 AWG"', "18 AWG", ["wire-gauge", "wire-gauge"]),
        ('gauge="18 AWG"', 'gauge="16 AWG"', "", ["two-gauges"]),
        ('gauge="18 AWG"', "", "18 AWG", ["wire-gauge", "wire-gauge"]),
        ("", 'gauge="18 AWG"', "18 AWG", ["wire-gauge", "wire-gauge"]),
        ('kind="MTW"', 'kind="mtw"', "MTW", []),
        ('kind="MTW"', 'kind="THHN"', "", ["two-kinds"]),
        ('kind="MTW"', "", "MTW", []),
        ("", 'kind="MTW"', "MTW", []),
    ],
)
def test_where_two_circuits_meet_the_wire_has_what_a_supply_states(
    tmp_path: Path, one: str, two: str, listed: str, codes: list[str], turned: bool
) -> None:
    built = meet(tmp_path, one, two, turned)
    column = "gauge" if "gauge" in one + two else "kind"
    assert {getattr(row, column) for row in wire_list(built) if row.number == "5"} == {listed}
    assert [code for code, _ in detail_codes(built)] == codes


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("detail", TWO)
def test_two_supplies_that_state_two_values_for_one_wire_are_a_finding(
    tmp_path: Path, detail: str, turned: bool
) -> None:
    level, one, two, (first, second) = TWO[detail]
    built = meet(tmp_path, one, two, turned)
    (found,) = [f for f in built.findings if f.code.startswith("two-")]
    assert (found.code, found.level) == (f"two-{detail}s", level)
    assert found.problem == f"Wire 5 is {second} at one place and {first} at another."
    assert [caret_text(found, i) for i in (0, 1)] == [two, one]
    assert found.hint == (
        f"two supplies feed this wire, L1 and L2, so write {one} on both. Or write {detail}= "
        "beside the number of this wire and of each wire after it"
    )


# Two supplies that one place in the file declares, and the names of their lines.
ONE_PLACE = {
    "a function": (
        "def feed(name, **more):\n"
        '    return Rail.supply(name, neutral="N" + name, volts="120vac", **more)\n'
        'L1, N1 = feed("L1", {one})\n'
        'L2, N2 = feed("L2", {two})\n',
        "**more",
        ("L1", "L2"),
    ),
    "a comprehension": (
        "SAID = [dict({one}), dict({two})]\n"
        '(L1, N1), (L2, N2) = [Rail.supply(f"L{{i}}", neutral=f"N{{i}}", volts="120vac", '
        "{detail}=d['{detail}']) for i, d in enumerate(SAID, 1)]\n",
        "{detail}=d['{detail}']",
        ("L1", "L2"),
    ),
    "two outputs in a loop": (
        'AC, N = Rail.supply("AC", neutral="N", volts="120vac")\n'
        "with MAIN:\n"
        '    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)\n'
        '    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)\n'
        'with Sheet("Power"):\n'
        "    with power(AC, ret=N): load(PS1)\n"
        "    with power(AC, ret=N): load(PS2)\n"
        "SAID = [(PS1, dict({one})), (PS2, dict({two}))]\n"
        "L1, L2 = [p.pos(f\"24v{{p.tag}}\", {detail}=d['{detail}']) for p, d in SAID]\n"
        'N1 = PS1.neg("0v")\n',
        "{detail}=d['{detail}']",
        ("PS1:+", "PS2:+"),
    ),
}
FEEDS = MEET[MEET.index("with MAIN") :] + "".join(MEETING)


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
@pytest.mark.parametrize("detail", TWO)
@pytest.mark.parametrize("case", ONE_PLACE)
def test_two_supplies_that_one_place_declares_are_two_supplies(
    tmp_path: Path, case: str, detail: str, turned: bool
) -> None:
    declared, caret, names = ONE_PLACE[case]
    level, one, two, (first, second) = TWO[detail]
    if turned:
        one, two, names = two, one, names[::-1]
    text = declared.format(one=one, two=two, detail=detail)
    built = built_of(tmp_path, HEAD + text + FEEDS)
    assert detail_codes(built) == [(f"two-{detail}s", level)]
    (found,) = [f for f in built.findings if f.code.startswith("two-")]
    assert found.problem == f"Wire 5 is {first} and also {second}, from one call."
    assert found.hint.startswith(f"two supplies feed this wire, {names[0]} and {names[1]}, so ")
    assert len(found.frames) == 1
    assert caret_text(found) == caret.format(detail=detail)
    assert {getattr(row, detail) for row in wire_list(built) if row.number == "5"} == {""}
    # The same value on both supplies is right.
    same = declared.format(one=one, two=one, detail=detail)
    built = built_of(tmp_path, HEAD + same + FEEDS)
    assert not [f for f in built.findings if f.code.startswith("two-")]


def test_one_supply_output_that_states_two_sizes_is_one_finding(tmp_path: Path) -> None:
    rows = """\
with Sheet("S"):
    with power(PS1.pos("24vdc", gauge="14 AWG"), ret=DC_0V), wire(LS1.no("1")): load(R1)
    with power(PS1.pos("24vdc", gauge="16 AWG"), ret=DC_0V), wire(LS2.no("2")): load(R2)
"""
    built = built_of(tmp_path, PANEL + rows)
    (found,) = [f for f in built.findings if f.code == "two-gauges"]
    assert found.problem == "Wire 24vdc is 16 AWG at one place and 14 AWG at another."
    assert found.hint == 'keep one gauge: write gauge="14 AWG" at both places, or remove one'


def test_a_loop_that_states_two_sizes_for_one_number_is_a_finding(tmp_path: Path) -> None:
    rows = """\
with Sheet("S"):
    for switch, size in ((LS1.no, "14 AWG"), (LS2.no, "16 AWG")):
        with power(DC_24V, ret=DC_0V), wire(switch("1", gauge=size)): load(R1)
"""
    built = built_of(tmp_path, PANEL + rows)
    (found,) = [f for f in built.findings if f.code == "two-gauges"]
    assert found.problem == "Wire 1 is 14 AWG and also 16 AWG, from one call."
    assert found.hint == 'keep one gauge: write gauge="14 AWG" for both, or remove one'


def test_a_size_that_is_too_thin_on_each_line_of_a_supply_is_one_warning(tmp_path: Path) -> None:
    built = meet(tmp_path, 'gauge="24 AWG"', "", False)
    assert [f.code for f in built.findings if f.code == "thin-gauge"] == ["thin-gauge"]


def test_a_row_decides_the_details_of_a_wire_that_two_supplies_feed(tmp_path: Path) -> None:
    text = MEET.format(', gauge="16 AWG"', ', gauge="14 AWG"')
    rows = "".join(MEETING).replace('FU1("5")', 'FU1("5", gauge="12 AWG")')
    built = built_of(tmp_path, HEAD + text + rows)
    assert detail_codes(built) == []
    assert {row.gauge for row in wire_list(built) if row.number == "5"} == {"12 AWG"}


def test_two_supplies_that_meet_on_two_wires_are_one_finding(tmp_path: Path) -> None:
    text = MEET.format(', gauge="16 AWG"', ', gauge="14 AWG"')
    rows = "".join(MEETING).replace('FU1("5")', 'FU1("5"), LS1.no("6")')
    rows = rows.replace('FU2("5")', 'FU2("6")')
    rows += '    with power(L1, ret=N1), wire(FU1("5"), LS1.no("6"), LS2.no("7")): load(R2)\n'
    more = 'with FIELD: LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
    more += 'with MAIN: R2 = ControlRelay("R2")\nwith Sheet('
    built = built_of(tmp_path, HEAD + (text + rows).replace("with Sheet(", more))
    problems = [f.problem for f in built.findings if f.code == "two-gauges"]
    assert problems == ["Wire 5 is 14 AWG at one place and 16 AWG at another."]


REVERSING = """\
with MAIN: KF, KR = Contactor("KF").spare("A1", "A2"), Contactor("KR").spare("A1", "A2")
with FIELD: M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(A1, B1, C1), wire(KF("4,5,6")): load(M1)
    with power({}), wire(KR("4,5,6")): load(M1)
"""


@pytest.mark.parametrize("last", ["C1, B1, A1", "C2, B2, A2"], ids=["one supply", "two supplies"])
def test_two_lines_of_one_list_of_colors_that_meet_are_no_finding(
    tmp_path: Path, last: str
) -> None:
    text = "".join(
        f'A{i}, B{i}, C{i} = Rail.supply("A{i}", "B{i}", "C{i}", volts="480vac", '
        'color="BRN,ORG,YEL")\n'
        for i in (1, 2)
    )
    built = built_of(tmp_path, HEAD + text + REVERSING.format(last))
    found = [f.hint for f in built.findings if f.code == "two-colors"]
    # The two supplies have one list already, so the hint doesn't tell the user to write it.
    assert found == (
        []
        if last.startswith("C1")
        else [
            "two supplies feed this wire, A1 and C2, so state the same color for it on both. Or "
            "write color= beside the number of this wire and of each wire after it"
        ]
    )


LISTS = """\
A1, B1, C1 = Rail.supply("A1", "B1", "C1", volts="480vac", color="BRN,ORG,YEL")
A2, B2, C2 = Rail.supply("A2", "B2", "C2", volts="480vac", color="{}")
"""


@pytest.mark.parametrize("turned", [False, True], ids=["as written", "turned"])
def test_two_supplies_that_have_a_color_in_common_for_a_wire_are_no_finding(
    tmp_path: Path, turned: bool
) -> None:
    # Wire 4 is BRN or YEL behind the reversing pair, and BRN behind KX.
    rows = REVERSING.format("C1, B1, A1").replace(
        "with FIELD", 'with MAIN: KX = Contactor("KX").spare("A1", "A2")\nwith FIELD', 1
    )
    more = '    with power(A2, B2, C2), wire(KX("4,5,6")): load(M1)\n'
    sheet = 'with Sheet("S"):\n'
    rows = rows.replace(sheet, sheet + more) if turned else rows + more
    built = built_of(tmp_path, HEAD + LISTS.format("BRN,ORG,YEL") + rows)
    assert not [f for f in built.findings if f.code == "two-colors"]
    # Another list has no color in common on any of the three wires.
    built = built_of(tmp_path, HEAD + LISTS.format("BLK,RED,BLU") + rows)
    assert [f.code for f in built.findings if f.code == "two-colors"] == ["two-colors"]


@pytest.mark.parametrize(
    ("other", "same"),
    [("BLK,RED,BLU", 'write color="BRN,ORG,YEL"'), ("BLK", "state the same color for it")],
)
def test_the_hint_has_the_whole_list_of_colors_when_it_is_right_at_both_places(
    tmp_path: Path, other: str, same: str
) -> None:
    built = built_of(tmp_path, HEAD + LISTS.format(other) + REVERSING.format("A2, B2, C2"))
    (found,) = [f for f in built.findings if f.code == "two-colors"]
    assert found.hint.startswith(f"two supplies feed this wire, A1 and A2, so {same} on both")


def test_two_supplies_that_one_line_declares_get_one_finding(tmp_path: Path) -> None:
    # The two supplies have one place, so only their names can say that they are the same pair.
    lists = (
        '(A1, B1, C1), (A2, B2, C2) = (Rail.supply(f"A{i}", f"B{i}", f"C{i}", volts="480vac", '
        'color=c) for i, c in ((1, "BRN,ORG,YEL"), (2, "BLK,RED,BLU")))\n'
    )
    built = built_of(tmp_path, HEAD + lists + REVERSING.format("A2, B2, C2"))
    assert len([f for f in built.findings if f.code == "two-colors"]) == 1


def test_the_hint_has_no_list_that_gives_a_line_the_color_of_a_neutral(tmp_path: Path) -> None:
    supplies = (
        'L1, N1 = Rail.supply("L1", neutral="N1", volts="120vac", color="ORG,WHT/ORG")\n'
        'X1, X2 = Rail.supply("X1", "X2", volts="240vac", color="BLK,RED")\n'
        'with MAIN: FU1, FU2, R1 = Fuse("FU1"), Fuse("FU2"), ControlRelay("R1")\n'
        'with Sheet("S"):\n'
        '    with power(L1, ret=N1), wire(FU1("5")): load(R1)\n'
        '    with power(X1), wire(FU2("5")): load(R1)\n'
    )
    built = built_of(tmp_path, HEAD + supplies)
    (found,) = [f for f in built.findings if f.code == "two-colors"]
    assert "state the same color for it" in found.hint


def test_the_hint_has_no_list_when_the_wire_is_on_another_line_of_it(tmp_path: Path) -> None:
    # Wire 4 comes from A1 and from C2, and the list of supply 2 has BLK twice.
    built = built_of(tmp_path, HEAD + LISTS.format("BLK,RED,BLK") + REVERSING.format("C2, B2, A2"))
    hints = [f.hint for f in built.findings if f.code == "two-colors"]
    assert hints and all("state the same color for it" in hint for hint in hints)


def test_the_second_half_of_the_hint_removes_the_finding(tmp_path: Path) -> None:
    rows = REVERSING.format("A2, B2, C2").replace('KF("4,5,6")', 'KF("4,5,6", color="BRN,ORG,YEL")')
    built = built_of(tmp_path, HEAD + LISTS.format("BLK,RED,BLU") + rows)
    assert not [f for f in built.findings if f.code == "two-colors"]
    listed = {row.number: row.color for row in wire_list(built)}
    assert [listed[n] for n in "456"] == ["BRN", "ORG", "YEL"]


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ('gauge="14 AWG"', 'gauge="14awg"'),
        ('kind="high temp"', 'kind=" High  Temp "'),
    ],
)
def test_one_value_at_two_places_is_no_finding(tmp_path: Path, one: str, two: str) -> None:
    built = built_of(tmp_path, PANEL + TWICE.format(one, two))
    assert detail_codes(built) == []
    assert len({row[4:6] for row in wire_list(built) if row.number == "1"}) == 1


@pytest.mark.parametrize("detail", TWO)
def test_a_pin_that_states_the_value_of_its_number_is_no_finding(
    tmp_path: Path, detail: str
) -> None:
    same = TWO[detail][1]
    rows = f"""\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1", {same})) as ONE: ...
R1.pin("A1", ONE, {same})
R1.pin("A2", DC_0V)
"""
    assert detail_codes(built_of(tmp_path, PANEL + rows)) == []


SIZES = (
    "The sizes are 30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 8, 6, 4, 3, 2, 1, 1/0, 2/0, 3/0 and "
    "4/0"
)


@pytest.mark.parametrize(
    "wrong", ['"14"', "14", '"17 AWG"', '"5/0 AWG"', '"14 AWG,16 AWG"', '"2.5 mm2"', '""', "True"]
)
def test_a_wrong_size_is_an_error_that_lists_the_sizes(tmp_path: Path, wrong: str) -> None:
    built = oven(tmp_path, 'LS2.no("23", gauge="14 AWG")', f'LS2.no("23", gauge={wrong})')
    (error,) = [f for f in built.findings if "gauge" in f.code]
    assert (error.code, error.level) == ("gauge-unknown", "error")
    assert caret_text(error) == f"gauge={wrong}"
    assert error.message.endswith(" is not a wire size")
    assert error.hint == f'write one size in AWG, such as gauge="14 AWG". {SIZES}'
    assert details(built)["LS2:14", "R2:A1"] == ("BLU", "", "")


def test_a_wrong_size_in_a_dict_has_its_caret_on_the_dict_of_its_own_call(tmp_path: Path) -> None:
    two = 'with wire(LS1.no("22", **OVEN), LS2.no("25", gauge="16 AWG")):'
    rows = OVEN.replace('with wire(LS1.no("22", **OVEN)):', two).replace("14 AWG", "17 AWG", 1)
    built = built_of(tmp_path, PANEL + rows)
    (error,) = [f for f in built.findings if f.code == "gauge-unknown"]
    assert caret_text(error) == "**OVEN"


@pytest.mark.parametrize(
    ("dicts", "call", "caret"),
    [
        ('A = dict(color="VIO")\nB = dict(gauge="17 AWG")', "**A, **B", "**B"),
        ('A = {"color": "VIO"}\nB = {"gauge": "17 AWG"}', "**A, **B", "**B"),
        ('A = {"color": "VIO"}\nB = {"gauge": "17 AWG"}', "**A)(**B", "**B"),
        ('B = {"gauge": "17 AWG"}', '**dict(color="VIO"), **B', "**B"),
        # The source shows no key of either dict.
        ('A = dict([("color", "VIO")])\nB = dict([("gauge", "17 AWG")])', "**A, **B", "call"),
    ],
)
def test_the_caret_of_a_wrong_size_is_on_the_dict_that_has_it(
    tmp_path: Path, dicts: str, call: str, caret: str
) -> None:
    text = f'with wire(LS1.no("22", {call})):'
    rows = OVEN.replace('with wire(LS1.no("22", **OVEN)):', text)
    built = built_of(tmp_path, PANEL + dicts + "\n" + rows)
    (error,) = [f for f in built.findings if f.code == "gauge-unknown"]
    assert caret_text(error) == (f'LS1.no("22", {call})' if caret == "call" else caret)


@pytest.mark.parametrize(
    ("contact", "caret"),
    [
        ('LS1.no("22", gauge="14 AWG")(gauge="17 AWG")', 'gauge="17 AWG"'),
        ('LS1.no("22", gauge="17 AWG")(gauge="14 AWG")', 'gauge="17 AWG"'),
        ('LS1.no("22", gauge="14 AWG")(**B)', "**B"),
        # The source shows no key of `C`, and the second call has nothing else.
        ('LS1.no("22", **A)(**C)', "**C"),
        ('LS1.no("22", gauge="17 AWG")(\n            gauge="14 AWG")', 'gauge="17 AWG"'),
        ('LS1.no("22")(\n            gauge="17 AWG")', 'gauge="17 AWG"'),
        # The place of a call over several lines has only its first line, so both calls fit it.
        ('LS1.no("22",\n            gauge="17 AWG")(\n            gauge="14 AWG")', 'LS1.no("22",'),
    ],
)
def test_the_caret_of_a_wrong_size_is_on_the_call_that_states_it(
    tmp_path: Path, contact: str, caret: str
) -> None:
    dicts = """\
A = dict(gauge="14 AWG")
B = dict(gauge="17 AWG")
C = dict([("gauge", "17 AWG")])
"""
    rows = OVEN.replace('LS1.no("22", **OVEN)', contact)
    built = built_of(tmp_path, PANEL + dicts + rows)
    (error,) = [f for f in built.findings if f.code == "gauge-unknown"]
    assert caret_text(error) == caret


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("14 AWG", "14"),
        ("14awg", "14"),
        (" 1/0  AWG ", "1/0"),
        ("014 AWG", None),
        ("14 AWG x", None),
    ],
)
def test_a_size_reads_in_any_case_and_with_any_spaces(text: str, size: str | None) -> None:
    assert read_gauge(text) == (None if size is None else Gauge(size))


@pytest.mark.parametrize("wrong", ['""', '"  "', "5"])
def test_a_kind_that_is_blank_or_no_text_is_a_warning(tmp_path: Path, wrong: str) -> None:
    built = oven(tmp_path, 'gauge="14 AWG")):  ', f"kind={wrong})):  ")
    (warning,) = [f for f in built.findings if f.code == "text-value"]
    assert (warning.level, caret_text(warning)) == ("warning", f"kind={wrong}")
    assert "\n" not in str(read_kind("high\n temp"))


PLACES = {
    "a rail": ("power(DC_24V,", "power(PE({}),"),
    "a group": ('LS1.no("22", **OVEN)', "Or(LS1.no, LS2.no)({})"),
    "the end of a row": ("load(R3)", "load(R3({}))"),
}


@pytest.mark.parametrize("case", PLACES)
def test_a_detail_that_no_wire_can_take_there_is_a_warning(tmp_path: Path, case: str) -> None:
    old, new = PLACES[case]
    built = oven(tmp_path, old, new.format(ALL))
    found = [f for f in built.findings if f.code.endswith("-place")]
    assert sorted((f.code, f.level) for f in found) == [
        ("color-place", "warning"),
        ("gauge-place", "warning"),
        ("kind-place", "warning"),
    ]
    assert {caret_text(f) for f in found} == set(ALL.split(", "))


def test_a_detail_on_an_earth_rail_is_a_warning_that_says_where_to_state_it(tmp_path: Path) -> None:
    built = oven(tmp_path, "OVEN =", f'P2 = Rail.earth("P2", {ALL})\nOVEN =')
    found = [f for f in built.findings if f.code == "rail-kind"]
    assert [f.level for f in found] == ["warning"] * 3
    assert "[wire_colors]" in found[0].hint
    assert all("on the .pin() of each ground wire" in f.hint for f in found[1:])


@pytest.mark.parametrize("detail", TWO)
def test_a_number_whose_only_wire_has_the_value_of_a_pin_is_a_warning(
    tmp_path: Path, detail: str
) -> None:
    _, one, two, (first, second) = TWO[detail]
    rows = f"""\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1", {one})) as ONE: ...
R1.pin("A1", ONE, {two})
R1.pin("A2", DC_0V)
"""
    built = built_of(tmp_path, PANEL + rows)
    (warning,) = [f for f in built.findings if f.code == f"{detail}-unused"]
    assert (warning.level, caret_text(warning)) == ("warning", one)
    assert warning.problem == (
        f"Wire 1 is {second} and not {first}, because a .pin() states another {detail} for it."
    )


def test_code_that_ferrule_writes_has_each_detail_as_the_file_states_it() -> None:
    at = Where("panel.py", 1)
    details = Details(gauge=LineValues((Gauge("14"),), "14awg", at), kind=LineValues((), "Hot", at))
    assert labels_code(("22",), details) == '("22", gauge="14awg", kind="Hot")'


def test_a_hint_writes_the_dict_that_the_row_writes(tmp_path: Path) -> None:
    panel = PANEL.replace('LimitSwitch("LS1")', 'Pushbutton("LS1", contacts="NO")')
    built = built_of(tmp_path, panel + OVEN.replace('LS1.no("22", **OVEN)', 'LS1.nc("22", **OVEN)'))
    (error,) = [f for f in built.findings if f.code == "no-nc"]
    assert error.hint.startswith('write LS1("22", **OVEN) for its normally open side')


def test_the_lock_has_no_gauges(tmp_path: Path) -> None:
    path = tmp_path / "ferrule.lock"
    path.write_text('[gauges]\n"LS1:14" = "16 AWG"\n', encoding="utf-8")
    lock = read_lock(path)
    assert [(f.code, f.level) for f in lock.findings] == [("lock-unknown", "warning")]
    assert lock.ok
