"""A timer states its delay once, and the page draws and prints that delay.

`TimerRelay` is a relay with timed contacts, and `TimerBlock` puts timed
contacts on a contactor. A row names a timed contact as it names any other.
The declaration gives the kind of delay and the time. The kind picks the mark
at each timed contact, and the coil prints both.
"""

from __future__ import annotations

import math
from decimal import Decimal
from pathlib import Path

import pytest
from test_build import caret_text
from test_contacts import contacts, declared, the_finding, through
from test_shapes import check_grid
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, package
from ferrule.quantities import Delay, Wrong, delay
from ferrule.scene import Arc, Line, Polygon, Polyline
from ferrule.style import PRESETS
from ferrule.symbols import SYMBOLS, symbol
from ferrule.under import Under

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
"""
TIMER = 'TR1 = TimerRelay("TR1"{}).spare("coil")'
BLOCK = 'M1 = Contactor("M1"{}).mount(TimerBlock({})).spare("coil", "poles")'


def build(folder: Path, text: str) -> BuiltProject:
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def drawing(declaration: str, contact: str, classes: str = "") -> str:
    """Return a drawing with *declaration*, and a row that loads R9 through *contact*."""
    return (
        f'{HEAD}{classes}with MAIN:\n    R9 = ControlRelay("R9").spare("contact")\n'
        f'    {declaration}\nwith Sheet("S"):\n    with power(L1, ret=N):\n'
        f"        with wire({contact}): load(R9)\n"
    )


# ── the text of a delay ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("30 s", "off delay 30 s"),
        ("30s", "off delay 30 s"),
        ("30 SEC", "off delay 30 s"),
        ("30 seconds", "off delay 30 s"),
        ("0.5 s", "off delay 0.5 s"),
        ("500 ms", "off delay 500 ms"),
        ("5 min", "off delay 5 min"),
        ("2 hours", "off delay 2 h"),
        ("0-30 s", "off delay 0-30 s"),
        ("0..30 s", "off delay 0-30 s"),
        ("1.5 - 3 min.", "off delay 1.5-3 min"),
        # The page prints the digits that the drawing states.
        ("1234567 ms", "off delay 1234567 ms"),
        ("0.00001 h", "off delay 0.00001 h"),
        ("1.50-3.0 s", "off delay 1.50-3.0 s"),
    ],
)
def test_a_delay_reads_a_time_or_a_range(text: str, shown: str) -> None:
    assert str(delay("off_delay", text, "off")) == shown


def test_a_delay_holds_its_ends_and_its_unit() -> None:
    assert delay("on_delay", "0-30 s", "on") == Delay("on", Decimal(0), Decimal(30), "s")
    assert delay("on_delay", "5 min", "on") == Delay("on", Decimal(5), Decimal(5), "min")


@pytest.mark.parametrize(
    ("given", "message", "hint"),
    [
        ("soon", "off_delay='soon' is not a time", '"30 s"'),
        ("", "off_delay='' is not a time", '"30 s"'),
        ("30", "off_delay='30' is not a time", 'write "30 s"'),
        (30, "off_delay=30 is not a time", 'write "30 s"'),
        ("5 parsecs", "off_delay='5 parsecs' is not a time", '"30 s"'),
        ("1 min 30 s", "off_delay='1 min 30 s' is not a time", '"30 s"'),
        ("1 30 s", "off_delay='1 30 s' is not a time", '"30 s"'),
        ("0-1 0 s", "off_delay='0-1 0 s' is not a time", '"30 s"'),
        ("-5 s", "off_delay='-5 s' is not a time", '"30 s"'),
        (True, "off_delay=True is not a time", '"30 s"'),
        ("0 s", "off_delay='0 s' is no delay", "above 0"),
        ("30-5 s", "off_delay='30-5 s' counts down", 'write the low end first: "5-30 s"'),
        ("9" * 400 + " s", "too large", '"30 s"'),
    ],
)
def test_a_text_that_is_no_time_says_what_to_write(given: object, message: str, hint: str) -> None:
    found = delay("off_delay", given, "off")
    assert isinstance(found, Wrong)
    assert message in found.message and hint in found.hint
    assert found.token == "off_delay="


# ── the types ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("declaration", "contact", "pins"),
    [
        (TIMER.format(', off_delay="30 s"'), "TR1.no", ("15", "18")),
        (TIMER.format(', off_delay="30 s"'), "TR1.nc", ("15", "16")),
        (TIMER.format(', on_delay="30 s"'), "TR1.timed.no", ("15", "18")),
        (TIMER.format(', on_delay="30 s", timed="NO"'), "TR1", ("17", "18")),
        (TIMER.format(', on_delay="30 s", timed="DPDT"'), "TR1.timed[2].nc", ("25", "26")),
        (TIMER.format(', on_delay="30 s", timed="DPDT"'), 'TR1.timed["25..28"].no', ("25", "28")),
        (TIMER.format(', on_delay="30 s", contacts="SPDT"'), "TR1.timed.no", ("15", "18")),
        (TIMER.format(', on_delay="30 s", contacts="SPDT"'), "TR1.contact.nc", ("21", "22")),
        (
            TIMER.format(', on_delay="30 s", timed={"8..6": "NO", "8..5": "NC"}'),
            "TR1.no",
            ("8", "6"),
        ),
        # The numbers of Schneider's LADT and LADR (`TimerBlock`).
        (BLOCK.format("", 'on_delay="5 s"'), "M1.timed", ("67", "68")),
        (BLOCK.format("", 'on_delay="5 s"'), "M1.timed.nc", ("55", "56")),
        (BLOCK.format("", 'off_delay="5 s"'), "M1.timed", ("57", "58")),
        (BLOCK.format("", 'off_delay="5 s"'), "M1.timed.nc", ("65", "66")),
        (BLOCK.format("", 'off_delay="5 s", timed="NO"'), "M1.timed", ("57", "58")),
        (BLOCK.format(', aux="NO"', 'on_delay="5 s"'), "M1.aux", ("13", "14")),
        (BLOCK.format(', aux="NO"', 'on_delay="5 s"'), "M1.timed", ("67", "68")),
    ],
)
def test_a_row_names_a_timed_contact(
    tmp_path: Path, declaration: str, contact: str, pins: tuple[str, str]
) -> None:
    built = build(tmp_path, drawing(declaration, contact))
    assert {f.code for f in built.findings} <= {"unconnected-pin"}
    assert through(built, "M1" if "M1" in declaration else "TR1") == pins


def test_a_timer_row_is_the_row_of_a_relay(tmp_path: Path) -> None:
    # The drawing that Sam ruled on, 2026-12-22.
    text = f"""{HEAD}with MAIN:
    start_relay = ControlRelay("CR1").spare("coil")
    fan_timer = TimerRelay("TR1", "Fan run-on", off_delay="30 s")
    fan_starter = Contactor("M1", "Fan").spare("poles")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(start_relay): load(fan_timer)
        with wire(fan_timer.no): load(fan_starter)
"""
    built = build(tmp_path, text)
    assert built.findings == []


def test_a_part_class_can_fix_the_delay(tmp_path: Path) -> None:
    shop = 'class Dial(TimerRelay, off_delay="0-30 s", timed="NO"):\n    part = "K1"\n'
    built = build(tmp_path, drawing('TR1 = Dial("TR1").spare("coil")', "TR1", shop))
    assert built.findings == []
    (part,) = [p for d in built.devices if d.tag == "TR1" for p in d.parts if p.name == "timed"]
    assert part.delay == Delay("off", Decimal(0), Decimal(30), "s")


def test_a_part_class_can_add_a_control_input(tmp_path: Path) -> None:
    # The supply of such a timer is always on, and an input of its own starts the delay.
    text = f"""{HEAD}from ferrule.parts import Input
class Started(TimerRelay):
    part = "K1"
    start = Input("B1")
with MAIN:
    LS1 = LimitSwitch("LS1")
    TR1 = Started("TR1", off_delay="3 min")
    R9 = ControlRelay("R9").spare("contact")
with Sheet("S"):
    with power(L1, ret=N):
        load(TR1)
        with wire(LS1.no): sense(TR1.start)
        with wire(TR1.no): load(R9)
"""
    built = build(tmp_path, text)
    assert [f for f in built.findings if f.level == "error"] == []
    check_grid(text)


def test_a_timed_contact_is_a_contact_to_the_build(tmp_path: Path) -> None:
    built = build(
        tmp_path, drawing(TIMER.format(', on_delay="1 s", contacts="NO"'), "TR1.timed.no")
    )
    (device,) = [d for d in built.devices if d.tag == "TR1"]
    parts = {p.name: p for p in device.parts}
    assert parts["timed"].contact and parts["contact"].contact
    assert (
        parts["timed"].delay == Delay("on", Decimal(1), Decimal(1), "s")
        and parts["contact"].delay is None
    )
    assert device.moves == {"coil": ("timed", "contact")}
    assert contacts(built, "TR1")["contact"] == ("23", "24")


def test_the_coil_of_a_timer_has_a_voltage_like_any_coil(tmp_path: Path) -> None:
    text = drawing(TIMER.format(', on_delay="1 s", volts="24vdc"'), "TR1.no").replace(
        '.spare("coil")', ""
    )
    built = build(tmp_path, text + "        load(TR1)\n")
    assert "volts-mismatch" in {f.code for f in built.findings}


# ── the findings ────────────────────────────────────────────────────────


def refused(folder: Path, declaration: str, contact: str = "TR1") -> tuple[Finding, str]:
    """Return the one finding of a drawing with *declaration*, and the text that its caret marks."""
    found = the_finding(build(folder, drawing(declaration, contact)))
    return found, caret_text(found)


def test_a_timer_with_no_delay_is_a_finding(tmp_path: Path) -> None:
    found, marked = refused(tmp_path, TIMER.format(""))
    assert found.code == "option-value" and marked == 'TimerRelay("TR1")'
    assert "TimerRelay has no delay" in str(found)
    assert found.hint is not None
    assert 'on_delay="5 s"' in str(found.hint) and 'off_delay="5 s"' in str(found.hint)


def test_a_timer_with_both_delays_is_a_finding(tmp_path: Path) -> None:
    found, marked = refused(tmp_path, TIMER.format(', on_delay="1 s", off_delay="2 s"'))
    assert found.code == "option-value" and marked == 'off_delay="2 s"'
    assert "not both" in str(found)


@pytest.mark.parametrize("given", ['"soon"', "30", '"30"', '"0 s"', '"9-3 s"'])
def test_a_delay_that_is_no_time_is_one_finding(tmp_path: Path, given: str) -> None:
    found, marked = refused(tmp_path, TIMER.format(f", off_delay={given}"))
    assert found.code == "option-value" and marked == f"off_delay={given}"


def test_a_number_with_no_unit_gets_the_unit() -> None:
    for text, hint in (
        ("30", 'write "30 s" or the range of the dial, such as "0-30 s"'),
        ("0-30", 'write "0-30 s"'),
    ):
        found = delay("off_delay", text, "off")
        assert isinstance(found, Wrong) and found.hint == hint


@pytest.mark.parametrize(("line", "given"), [("off_delay", "on_delay"), ("on_delay", "off_delay")])
def test_a_delay_beside_the_one_that_the_class_fixes(tmp_path: Path, line: str, given: str) -> None:
    shop = f'class Dial(TimerRelay, {line}="0-30 s"):\n    part = "K1"\n'
    text = drawing(f'TR1 = Dial("TR1", {given}="1 s").spare("coil")', "TR1", shop)
    found = the_finding(build(tmp_path, text))
    assert (found.code, caret_text(found)) == ("option-value", f'{given}="1 s"')
    assert f"Dial has {line}='0-30 s'" in str(found)
    assert found.hint == f"leave {given}= out, or use a class that does not fix {line}="


@pytest.mark.parametrize(
    ("block", "contact"),
    [
        ("TimerBlock()", "M1.timed"),
        ('TimerBlock(on_delay="soon")', "M1.timed"),
        ('TimerBlock(on_delay="soon")', "M1.timed.nc"),
        ('TimerBlock(on_delay="soon")', 'M1.timed["67..68"]'),
        # The mistake leaves out the whole `.mount()` call.
        ('TimerBlock(on_delay="soon"), AuxBlock(aux="NC")', "M1.aux.nc"),
        ('AuxBlock(aux="NOPE")', "M1.aux.nc"),
        ('AuxBlock(aux="NOPE")', "M1.aux[5]"),
        # The second block has no socket, so its contacts are on no device.
        ('AuxBlock(aux="NO"), TimerBlock(on_delay="5 s")', "M1.timed"),
        ('TimerBlock(on_delay="5 s"), AuxBlock(aux="NC")', "M1.aux.nc"),
        ('TimerBlock(on_delay="5 s"), TimerBlock(off_delay="5 s")', 'M1.timed["57..58"]'),
    ],
)
@pytest.mark.parametrize("aux", ["NO", "NO NO"])
def test_the_mistake_of_a_block_is_its_only_finding(
    tmp_path: Path, aux: str, block: str, contact: str
) -> None:
    text = f'M1 = Contactor("M1", aux="{aux}").mount({block}).spare("coil", "poles")'
    found = the_finding(build(tmp_path, drawing(text, contact)))
    assert found.code in ("option-value", "mount-misfit")


def test_a_block_that_mounts_its_contactor_reports_once(tmp_path: Path) -> None:
    text = 'M1 = Contactor("M1").spare("coil", "poles")\n    TimerBlock(on_delay="soon").mount(M1)'
    found = the_finding(build(tmp_path, drawing(text, "M1.timed")))
    assert "'soon' is not a time" in str(found)


@pytest.mark.parametrize("tag", ["", '"B1", '])
@pytest.mark.parametrize("option", ['TimerBlock({}on_delay="5 s")', 'AuxBlock({}aux="NO")'])
@pytest.mark.parametrize(
    ("call", "code"),
    [
        ("{block}.mount(R1)", "mount-misfit"),
        ("R1.mount({block})", "mount-misfit"),
        # No device has a face of this name.
        ("{block}.mount(nose=R1)", "mount-face"),
        ("R1.mount(nose={block})", "mount-face"),
    ],
)
def test_a_block_on_a_relay_with_no_socket_gives_one_finding_whichever_device_calls(
    tmp_path: Path, call: str, code: str, option: str, tag: str
) -> None:
    text = 'R1 = ControlRelay("R1").spare("coil", "contact")\n    ' + call.format(
        block=option.format(tag)
    )
    contact = "R1.timed" if option.startswith("TimerBlock") else "R1.aux"
    assert the_finding(build(tmp_path, drawing(text, contact))).code == code


@pytest.mark.parametrize("option", ['TimerBlock(on_delay="5 s")', 'AuxBlock(aux="NO")'])
def test_the_hint_moves_the_block_and_not_the_relay(tmp_path: Path, option: str) -> None:
    kind = option.split("(")[0]
    text = f'R1 = ControlRelay("R1").spare("coil", "contact")\n    {option}.mount(R1)'
    contact = "timed" if kind == "TimerBlock" else "aux"
    found = the_finding(build(tmp_path, drawing(text, f"R1.{contact}")))
    assert found.hint == (
        f"mount the {kind} on a device with a face of kind aux-front, and not on R1"
    )
    # A contactor has such a face.
    text = f'M1 = Contactor("M1")\n    {option}.mount(M1)\n    M1.spare("coil", "poles")'
    built = build(tmp_path, drawing(text, f"M1.{contact}"))
    assert [f for f in built.findings if f.level != "info"] == []


def test_a_block_that_mounts_two_devices_and_fits_one_gives_one_finding(tmp_path: Path) -> None:
    text = (
        'R1 = ControlRelay("R1").spare("coil", "contact")\n'
        '    C1 = Contactor("C1").spare("coil", "poles")\n'
        '    AuxBlock(aux="NO").mount(C1, R1)'
    )
    for contact in ("C1.aux", "R1.aux"):
        found = the_finding(build(tmp_path, drawing(text, contact)))
        assert (found.code, caret_text(found)) == ("mount-misfit", "R1")


def test_a_spare_of_a_missing_contact_adds_no_finding(tmp_path: Path) -> None:
    text = 'M1 = Contactor("M1", aux="NO").mount(TimerBlock()).spare("coil", "poles", "timed")'
    assert "has no delay" in str(the_finding(build(tmp_path, drawing(text, "M1.aux"))))


def test_a_mistake_of_a_block_hides_no_other_name(tmp_path: Path) -> None:
    text = 'M1 = Contactor("M1").mount(TimerBlock(on_delay="soon")).spare("coil", "poles")'
    built = build(tmp_path, drawing(text, "M1.tiemd"))
    assert [f.code for f in built.findings] == ["option-value", "unknown-part"]


def test_a_position_beyond_the_list_lists_the_contacts(tmp_path: Path) -> None:
    found, _ = refused(tmp_path, TIMER.format(', on_delay="1 s"'), "TR1.timed[2]")
    assert found.code == "unknown-part"
    assert "TR1.timed.no is 15..18 and TR1.timed.nc is 15..16" in str(found.hint)


@pytest.mark.parametrize(
    ("contact", "names"),
    [
        ("TR1", "TR1.timed.no is 15..18 and TR1.contact.no is 21..24"),
        ("TR1.nc", "TR1.timed.nc is 15..16 and TR1.contact.nc is 21..22"),
    ],
)
def test_the_plain_name_of_a_timer_with_both_kinds_lists_them(
    tmp_path: Path, contact: str, names: str
) -> None:
    found, marked = refused(tmp_path, TIMER.format(', on_delay="1 s", contacts="SPDT"'), contact)
    assert (found.code, marked) == ("bare-family", contact)
    assert names in str(found.hint)


def test_the_plain_name_is_in_doubt_even_with_one_no_contact(tmp_path: Path) -> None:
    # The timed contact is the only NO one here. A reader can't see that at the row.
    found, _ = refused(tmp_path, TIMER.format(', on_delay="1 s", timed="NO", contacts="NC"'))
    assert found.code == "bare-family" and "TR1.timed" in str(found.hint)


# A type with two lists of contacts. Neither list is the one that the plain name means.
TWO = """\
from dataclasses import dataclass
from ferrule.contacts import ContactList
from ferrule.device import ContactsText, Device, Each
from ferrule.parts import Contact, Load
@dataclass(kw_only=True)
class Two(Device):
    part = "K1"
    contact_list = (
        ContactList("a", family="fast"{delayed}),
        ContactList("b", family="slow", first=2{delayed}),
    )
    a: ContactsText | None = None
    b: ContactsText | None = None
    on_delay: str | None = None
    off_delay: str | None = None
    coil = Load("A1", Return("A2"), default=True)
    fast = Each(indexed=False)
    slow = Each(indexed=False)
    def define(self):
        return super().define() | self.contact_parts()
class Dial(TimerRelay):
    part = "K2"
    quick = Contact(no=("31", "34"))
"""


@pytest.mark.parametrize("delayed", ["", ", delayed=True"])
def test_the_plain_name_counts_the_contacts_of_every_list(tmp_path: Path, delayed: str) -> None:
    classes = TWO.replace("{delayed}", delayed)

    def plain(given: str, contact: str) -> BuiltProject:
        text = f'Q1 = Two("Q1", {given}, on_delay="5 s").spare("coil")'
        return build(tmp_path, drawing(text, contact, classes))

    found = the_finding(plain('a="NO", b="NO"', "Q1"))
    assert (found.code, found.message) == ("bare-family", "Q1 names 2 NO contacts")
    assert "Q1.fast is " in str(found.hint) and "Q1.slow is " in str(found.hint)
    # The only contact of its side is the one that the name means, whatever its list.
    for given, contact, name in (
        ('a="NC", b="NO"', "Q1", "slow"),
        ('a="NO", b="NC"', "Q1.nc", "slow"),
        ('b="NO"', "Q1", "slow"),
    ):
        built = plain(given, contact)
        (device,) = [d for d in built.devices if d.tag == "Q1"]
        assert through(built, "Q1") in {p.pins for p in device.parts if p.name == name}


def test_a_contact_that_no_list_has_is_an_instant_one(tmp_path: Path) -> None:
    text = drawing(
        'TR1 = Dial("TR1", off_delay="3 s").spare("coil")', "TR1", TWO.replace("{delayed}", "")
    )
    found = the_finding(build(tmp_path, text))
    assert found.code == "bare-family"
    assert "TR1.quick is 31..34" in str(found.hint) and "TR1.timed.no is 15..18" in str(found.hint)


@pytest.mark.parametrize(
    ("aux", "contact", "code", "hint"),
    [
        ("NO", "M1", "line-count", "name a contact that takes 1: M1.aux or M1.timed"),
        (None, "M1", "line-count", "name a contact that takes 1: M1.timed"),
        ("NO", "M1.nc", "no-nc", "name an NC contact: M1.timed.nc"),
        ("NO NC", "M1.nc", "no-nc", "name an NC contact: M1.aux.nc or M1.timed.nc"),
        (None, "M1.nc", "no-nc", "name an NC contact: M1.timed.nc"),
        (
            "NO NO",
            "M1",
            "line-count",
            "name a contact that takes 1: M1.aux[1], M1.aux[2] or M1.timed",
        ),
    ],
)
def test_the_plain_name_of_a_contactor_is_its_poles(
    tmp_path: Path, aux: str | None, contact: str, code: str, hint: str
) -> None:
    given = "" if aux is None else f', aux="{aux}"'
    built = build(tmp_path, drawing(BLOCK.format(given, 'on_delay="5 s"'), contact))
    (found,) = [f for f in built.findings if f.code == code]
    assert str(found.hint).endswith(f", or {hint}")


def test_an_instant_name_leads_to_the_timed_one(tmp_path: Path) -> None:
    found, marked = refused(tmp_path, TIMER.format(', on_delay="1 s"'), "TR1.contact")
    assert (found.code, marked) == ("unknown-part", "contact")
    assert "TR1.timed.no or TR1.timed.nc" in str(found.hint)


def test_a_timed_name_with_no_block_leads_to_the_block(tmp_path: Path) -> None:
    found, _ = refused(tmp_path, 'M1 = Contactor("M1").spare("coil", "poles")', "M1.timed")
    assert "TimerBlock(on_delay=" in str(found.hint)


# ── the symbols ─────────────────────────────────────────────────────────


def test_each_timed_contact_has_a_form_of_its_own() -> None:
    for preset in ("us", "iec"):
        names = ("contact", "on_delay_contact", "off_delay_contact")
        forms = {
            symbol(name, nc=nc, style=PRESETS[preset]).shapes for name in names for nc in (0, 1)
        }
        assert len(forms) == 6


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("way", ["on", "off"])
def test_the_us_mark_is_a_fork_on_delay_and_an_arrowhead_off_delay(way: str, nc: bool) -> None:
    # Square D Wiring Diagram Book, table 1, "Timed contacts": NOTC and NCTO end in a fork,
    # and NOTO and NCTC in an arrowhead.
    drawn = symbol(f"{way}_delay_contact", nc=nc, style=PRESETS["us"])
    (mark,) = [s for s in drawn.shapes if isinstance(s, Polyline)]
    (_, left), (_, middle), (_, right) = mark.points
    assert left == right
    assert (middle < left) == (way == "on")
    # The mark hangs below the blade.
    assert min(left, middle) > 0


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("way", ["on", "off"])
def test_the_iec_arc_is_a_dome_on_delay_and_a_dish_off_delay(way: str, nc: bool) -> None:
    # Rockwell's guide, page 3, column "International": the contact is slow to move from the arc
    # toward the center of the arc. On an upright page, the blade moves right when the coil
    # turns on, so the center is right of the arc of an on-delay, and left of that of an off-delay.
    drawn = symbol(f"{way}_delay_contact", nc=nc, style=PRESETS["iec"])
    (arc,) = [s for s in drawn.shapes if isinstance(s, Arc)]
    side = -1 if way == "on" else 1
    assert (arc.start + arc.end) / 2 % 360 == (180 if way == "on" else 0)
    # Both arcs stand left of the contact, clear of its line, and as far out as each other.
    crown = arc.cx + side * arc.r
    tips = arc.cx + side * arc.r * math.cos(math.radians((arc.end - arc.start) / 2))
    contact = symbol("contact", nc=nc, style=PRESETS["iec"])
    assert max(crown, tips) < min(0, contact.box.x)
    other = symbol(f"{'off' if way == 'on' else 'on'}_delay_contact", nc=nc, style=PRESETS["iec"])
    assert drawn.box.x == pytest.approx(other.box.x)
    # The two strokes of the double line run from the blade to the arc.
    stems = [s for s in drawn.shapes if isinstance(s, Line) and s.y1 == s.y2 and s.x1 != s.x2]
    ends = [min(s.x1, s.x2) for s in stems]
    on_arc = [s for s, end in zip(stems, ends, strict=True) if end < min(0, contact.box.x)]
    assert len(on_arc) == 2
    for stem in on_arc:
        assert math.dist((min(stem.x1, stem.x2), stem.y1), (arc.cx, arc.cy)) == pytest.approx(arc.r)


def test_only_the_iec_set_marks_the_coil_of_a_timer() -> None:
    us, iec = PRESETS["us"], PRESETS["iec"]
    for way in ("on", "off"):
        name = f"{way}_delay_coil"
        assert symbol(name, style=us).shapes == symbol("coil", style=us).shapes
        assert symbol(name, style=iec).shapes != symbol("coil", style=iec).shapes
    solid = [s for s in symbol("off_delay_coil", style=iec).shapes if isinstance(s, Polygon)]
    assert [s.fill for s in solid] == [True]


def test_each_set_has_the_symbols_of_the_timers() -> None:
    names = {f"{way}_delay_{part}" for way in ("on", "off") for part in ("contact", "coil")}
    assert all(names <= entries.keys() for entries in SYMBOLS.values())


# ── the pages ───────────────────────────────────────────────────────────

# TR1 has a contact of its own for each side. When two rows of one block start at the two sides
# of a changeover contact, `nets.check` reports the shared pin on any relay.
DEVICES = """\
with MAIN:
    CR1 = ControlRelay("CR1", "Fan call", contacts="NO NO")
    TR1 = TimerRelay("TR1", "Fan run-on", off_delay="30 s", timed="NO NC")
    TR2 = TimerRelay("TR2", "Horn wait", on_delay="0-10 min", contacts="SPDT")
    M1 = Contactor("M1", "Fan starter", aux="NO").spare("poles")
    M2 = Contactor("M2", "Pump starter").mount(TimerBlock(on_delay="5 s")).spare("poles")
    M3 = Contactor("M3").mount(TimerBlock(off_delay="500 ms")).spare("poles")
    PL1 = PilotLight("PL1", "Pump at speed", color="green")
    PL2 = PilotLight("PL2", "Pump starting", color="amber")
    PL3 = PilotLight("PL3", color="white")
    LS1 = LimitSwitch("LS1", "Fan call")
"""
ROWS = {
    "each contact in a row of its own": """\
        with wire(LS1.no): load(CR1)
        with wire(CR1.contact[1]): load(TR1)
        with wire(TR1): load(M1)
        with wire(TR1.nc): load(PL3)
        with wire(CR1.contact[2]): load(TR2)
        with wire(TR2.timed.no): load(M2)
        with wire(TR2.contact.no): load(M3)
        with wire(M2.timed): load(PL1)
        with wire(M2.timed.nc): load(PL2)
""",
    "timed contacts in series": """\
        with wire(LS1.no): load(CR1)
        with wire(CR1.contact[1]):
            load(TR1)
            load(TR2)
        with wire(TR1, TR2.timed.no): load(M2)
        with wire(M2.timed.nc): load(M3)
        with wire(M2.timed, M3.timed.nc, TR2.contact.no): load(PL1)
""",
    "timed contacts in parallel": """\
        with wire(LS1.no): load(CR1)
        with wire(Or(CR1.contact[1], TR1)): load(TR1)
        with wire(Or(TR1.nc, And(CR1.contact[2], TR2.timed.no), TR2.contact.nc)):
            load(TR2)
            load(M2)
        with wire(Or(M2.timed, M1.aux)): load(M1)
        with wire(Or(M2.timed.nc, M3.timed), LS1.no): load(M3)
""",
}


def sheet(rows: str) -> str:
    """Return a drawing with the timers of `DEVICES` that *rows* use, on one sheet."""
    lines = DEVICES.splitlines(keepends=True)
    used = [line for line in lines[1:] if line.split()[0] in rows]
    text = HEAD + lines[0] + "".join(used)
    return f'{text}with Sheet("S"):\n    with power(L1, ret=N):\n{rows}'


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("name", ROWS)
def test_a_sheet_of_timers_checks_clean(name: str, way: str) -> None:
    check_grid(sheet(ROWS[name]), WAYS[way])


def texts_of(built: BuiltProject, found: Package) -> dict[str, list[str]]:
    """Return the texts that each coil of *found* prints in its description, by tag."""
    out: dict[str, list[str]] = {}
    for page in found.pages:
        glyphs = page.placed.grid.glyphs
        for entry in page.placed.entries:
            if not isinstance(entry.at, AtSlot) or entry.at.name != "description":
                continue
            glyph = glyphs[entry.at.glyph]
            if glyph.device is not None and glyph.part == "coil":
                out.setdefault(glyph.device, []).append(entry.text)
    return out


@pytest.mark.parametrize("way", sorted(WAYS))
def test_the_coil_prints_the_delay_above_its_description(tmp_path: Path, way: str) -> None:
    built = build(tmp_path, sheet(ROWS["each contact in a row of its own"]))
    printed = texts_of(built, package(built, WAYS[way]))
    assert printed["TR1"] == ["OFF DELAY 30 S", "Fan run-on"]
    assert printed["TR2"] == ["ON DELAY 0-10 MIN", "Horn wait"]
    # The contactor itself closes at once, so its coil says that the delay is its timer's.
    assert printed["M2"][0] == "TIMER ON DELAY 5 S"
    assert printed["M3"] == ["TIMER OFF DELAY 500 MS"]
    assert printed["CR1"] == ["Fan call"] and printed["M1"][0] == "Fan starter"


def test_the_mark_and_the_text_come_from_one_delay(tmp_path: Path) -> None:
    for way in ("on", "off"):
        built = build(tmp_path, drawing(TIMER.format(f', {way}_delay="5 s"'), "TR1.no"))
        (device,) = [d for d in built.devices if d.tag == "TR1"]
        symbols = {p.name: p.symbol for p in device.parts}
        assert symbols == {"coil": f"{way}_delay_coil", "timed": f"{way}_delay_contact"}
        said = Under(built, PRESETS["us"]).rating_of("TR1", "coil", symbols["coil"])
        assert said == f"{way.upper()} DELAY 5 S"


def test_a_contact_that_define_writes_has_the_delay_too(tmp_path: Path) -> None:
    shop = (
        "from ferrule.parts import Contact\n"
        'class Dial(TimerRelay):\n    part = "K1"\n    def define(self):\n'
        '        return super().define() | {"timed": Contact(no=("1", "3"))}\n'
    )
    text = drawing('TR1 = Dial("TR1", off_delay="3 s").spare("coil")', "TR1", shop)
    built = build(tmp_path, text)
    assert built.findings == [] and through(built, "TR1") == ("1", "3")
    (device,) = [d for d in built.devices if d.tag == "TR1"]
    symbols = {p.name: p.symbol for p in device.parts}
    assert symbols == {"coil": "off_delay_coil", "timed": "off_delay_contact"}


@pytest.mark.parametrize(
    "body",
    [
        '    moves = {"coil": ("poles",)}\n',
        '    timed = Each(symbol="limit_switch", indexed=False)\n',
    ],
)
def test_the_coil_of_any_contactor_prints_the_delay_of_its_block(tmp_path: Path, body: str) -> None:
    shop = f'from ferrule.device import Each\nclass Old(Contactor):\n    part = "K1"\n{body}'
    text = drawing(BLOCK.format("", 'on_delay="5 s"').replace("Contactor", "Old"), "M1.timed", shop)
    built = build(tmp_path, text)
    (device,) = [d for d in built.devices if d.tag == "M1"]
    timed = [p for p in device.parts if p.delay is not None]
    assert {p.symbol for p in timed} == {"on_delay_contact"}
    assert {p.name for p in timed} <= set(device.moves["coil"])
    assert Under(built, PRESETS["us"]).rating_of("M1", "coil", "coil") == "TIMER ON DELAY 5 S"


# A part class whose define() returns the contacts under another name, or writes its own.
CARD = """\
from ferrule.device import Each
from ferrule.parts import Contact
class Card(TimerRelay):
    part = "K1"
    moves = {{"coil": ("ch",)}}
    ch = Each(indexed=False)
    def define(self):
        parts = super().define()
        return {{"coil": parts["coil"], "ch": {ch}}}
"""


def test_a_timed_contact_keeps_its_delay_under_another_name(tmp_path: Path) -> None:
    text = drawing(
        'TR1 = Card("TR1", off_delay="3 s").spare("coil")',
        "TR1.no",
        CARD.format(ch='parts["timed"]'),
    )
    built = build(tmp_path, text)
    assert built.findings == [] and through(built, "TR1") == ("15", "18")
    (device,) = [d for d in built.devices if d.tag == "TR1"]
    assert {p.name: p.symbol for p in device.parts} == {
        "coil": "off_delay_coil",
        "ch": "off_delay_contact",
    }
    assert Under(built, PRESETS["iec"]).rating_of("TR1", "coil", "off_delay_coil") == (
        "OFF DELAY 3 S"
    )


def test_a_delay_that_no_contact_has_is_a_finding(tmp_path: Path) -> None:
    text = drawing(
        'TR1 = Card("TR1", off_delay="3 s").spare("coil")',
        "TR1.ch",
        CARD.format(ch='Contact(no=("1", "3"))'),
    )
    found = the_finding(build(tmp_path, text))
    assert (found.code, caret_text(found)) == ("option-value", 'off_delay="3 s"')
    assert "Card has the off delay 3 s, and none of its contacts is timed" in str(found)
    assert 'timed="NO"' in str(found.hint) and "super().define()" in str(found.hint)


def test_a_list_that_the_declaration_leaves_out_is_a_finding(tmp_path: Path) -> None:
    classes = TWO.replace("{delayed}", ", delayed=True")
    text = drawing('Q1 = Two("Q1", on_delay="5 s").spare("coil")', "Q1", classes)
    found = the_finding(build(tmp_path, text))
    assert found.code == "option-value" and 'a="NO"' in str(found.hint)


def test_a_second_timer_block_leaves_the_contacts_of_the_first(tmp_path: Path) -> None:
    tall = (
        "from ferrule.parts import Attach\nclass Tall(TimerBlock):\n"
        '    part = "K1"\n    front = Attach(kind="aux-front")\n'
    )
    blocks = '[Tall(on_delay="5 s"), TimerBlock(off_delay="7 s")]'
    text = f'M1 = Contactor("M1").mount({blocks}).spare("coil", "poles")'
    built = build(tmp_path, drawing(text, "M1.timed", tall))
    found = the_finding(built)
    assert found.code == "bare-family"
    assert "67..68" in str(found.hint) and "57..58" in str(found.hint)
    (device,) = [d for d in built.devices if d.tag == "M1"]
    timed = {p.pins: str(p.delay) for p in device.parts if p.delay is not None}
    assert timed == {
        ("55", "56"): "on delay 5 s",
        ("67", "68"): "on delay 5 s",
        ("57", "58"): "off delay 7 s",
        ("65", "66"): "off delay 7 s",
    }


@pytest.mark.parametrize("used", [True, False])
def test_the_check_and_the_page_read_the_same_moves(tmp_path: Path, used: bool) -> None:
    text = drawing('M1 = Contactor("M1").mount(TimerBlock(on_delay="5 s"))', "M1.timed")
    if not used:
        text = text.replace("wire(M1.timed)", "wire(R8)").replace(
            "    M1 =", '    R8 = ControlRelay("R8").spare("coil")\n    M1 ='
        )
    built = build(tmp_path, text + "        load(M1)\n")
    codes = [f.code for f in built.findings]
    assert ("contacts-unused" in codes) == (not used)
    (device,) = [d for d in built.devices if d.tag == "M1"]
    assert device.moves == {"coil": ("poles", "timed[5]", "timed[6]")}


def test_the_coil_of_a_type_with_no_moves_moves_every_contact(tmp_path: Path) -> None:
    classes = TWO.replace('"slow", first=2{delayed}', '"slow", first=2, delayed=True')
    classes = classes.replace("{delayed}", "")
    text = drawing('Q1 = Two("Q1", a="NO", b="NO", on_delay="5 s")', "Q1.fast", classes)
    built = build(tmp_path, text + "        load(Q1)\n")
    assert "contacts-unused" not in {f.code for f in built.findings}
    (device,) = [d for d in built.devices if d.tag == "Q1"]
    assert device.moves == {"coil": ("fast", "slow")}


def test_a_relay_prints_no_delay(tmp_path: Path) -> None:
    built = build(tmp_path, drawing(declared("ControlRelay", '"NO"'), "C1"))
    assert Under(built, PRESETS["us"]).rating_of("C1", "coil", "coil") is None
