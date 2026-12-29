"""`.nc` picks the normally closed contact, and each other way to write it is a finding.

The order is the part, the index, `.nc` and the wire number: `C1.aux[2].nc("5")`. A finding
about another order, about `~` or about `not` gives that spelling in the words of the file. The
row then goes on as if it were written right, so that one mistake gives one finding.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text

import ferrule
from ferrule.findings import Finding, Where
from ferrule.hardware.generic import Contactor, ControlRelay, Pushbutton
from ferrule.names import row_name, without_side

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
MAIN = Location("Main")
with MAIN:
    estop = Pushbutton("PB1", contacts="NC")
    start = Pushbutton("PB2", contacts="NO")
    C1 = Contactor("C1", aux="NO NC NC").spare("poles").pin(Return, N)
    relays = [ControlRelay("R1", contacts="SPDT").pin(Return, N)]
    lamp = PilotLight("LT1").pin(Return, N)
    TB = Strip("TB", T=Terminals(2))
with Sheet("S"):
    with power(P):
"""


def findings(folder: Path, *lines: str) -> list[Finding]:
    """Return each finding on *lines*, the rows of the drawing.

    When a row names the estop, its declaration has no finding either, such as one that says
    that nothing uses it. The rows leave other devices of the drawing out, so the findings about
    those are not returned.
    """
    text = HEAD + "".join(f"        {line}\n" for line in lines)
    _, built = build_all(folder, text)
    counted = set(range(HEAD.count("\n") + 1, text.count("\n") + 1))
    if "estop" in "".join(lines):
        counted.add(HEAD[: HEAD.index("estop")].count("\n") + 1)
    return [f for f in built.findings if f.level != "info" and f.where.line in counted]


def one(folder: Path, *lines: str) -> tuple[str, str, str, str]:
    """Return the code, the message, the hint and the words under the caret of the one finding."""
    (found,) = findings(folder, *lines)
    return found.code, found.message, str(found.hint), caret_text(found)


# ── the spelling ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("row", "pins"),
    [
        ("estop.nc", ("11", "12")),
        ('estop.nc("5")', ("11", "12")),
        ("estop.contact.nc", ("11", "12")),
        ("C1.aux[2].nc", ("21", "22")),
        ('C1.aux[2].nc("5")', ("21", "22")),
        ('C1.aux["31..32"].nc', ("31", "32")),
        ("relays[0].nc", ("11", "12")),
        ("relays[0].contact.nc", ("11", "12")),
    ],
)
def test_nc_picks_the_closed_contact(tmp_path: Path, row: str, pins: tuple[str, str]) -> None:
    _, built = build_all(tmp_path, HEAD + f"        with wire({row}, start): load(C1)\n")
    used = {str(end) for wire in built.wires for end in (wire.start, wire.end)}
    device = {"estop": "PB1", "C1": "C1", "relays": "R1"}[row.split(".")[0].split("[")[0]]
    assert {f"{device}:{pin}" for pin in pins} <= used


TILDE = "~ does not pick the normally closed contact"
NUMBER = ".nc after the wire number"
TWICE = ".nc twice"


@pytest.mark.parametrize(
    ("item", "message", "right"),
    [
        ("~estop", TILDE, "estop.nc"),
        ('~estop("5")', TILDE, 'estop.nc("5")'),
        ("~estop.contact[1]", TILDE, "estop.contact[1].nc"),
        ('~C1.aux[2]("5", color="VIO")', TILDE, 'C1.aux[2].nc("5", color="VIO")'),
        ("~relays[0]", TILDE, "relays[0].nc"),
        ('~relays[0].contact("7")', TILDE, 'relays[0].contact.nc("7")'),
        ("~estop.nc", TILDE, "estop.nc"),
        ('estop("5").nc', NUMBER, 'estop.nc("5")'),
        ('C1.aux[2]("5").nc', NUMBER, 'C1.aux[2].nc("5")'),
        ('estop(color="VIO").nc', ".nc after the details of the wire", 'estop.nc(color="VIO")'),
        ("estop.nc.nc", TWICE, "estop.nc"),
        ('estop.nc("5").nc', TWICE, 'estop.nc("5")'),
    ],
)
def test_a_wrong_spelling_gives_one_finding_with_the_right_one(
    tmp_path: Path, item: str, message: str, right: str
) -> None:
    row = "with wire({}, start): load(C1)"
    assert one(tmp_path, row.format(item)) == ("side-spelling", message, f"write {right}", item)
    assert findings(tmp_path, row.format(right)) == []


@pytest.mark.parametrize("item", ["~estop", '~estop("5")', 'estop("5").nc', "estop.nc.nc"])
def test_the_row_goes_on_with_the_closed_contact(tmp_path: Path, item: str) -> None:
    row = HEAD + "        with wire({}, start): load(C1)\n"
    _, wrong = build_all(tmp_path, row.format(item))
    _, right = build_all(tmp_path, row.format("estop.nc"))
    ends = [{(str(w.start), str(w.end)) for w in built.wires} for built in (wrong, right)]
    assert ends[0] == ends[1] != set()


@pytest.mark.parametrize(
    ("item", "message", "hint"),
    [
        ("C1.nc.aux[2]", "C1.nc has no part 'aux'", "write C1.aux[2].nc"),
        ('C1.nc.aux[2]("5")', "C1.nc has no part 'aux'", 'write C1.aux[2].nc("5")'),
        (
            "C1.aux.nc[2]",
            ".nc on C1.aux, which is a family and not one part",
            "write C1.aux[2].nc",
        ),
        ("estop.nc.reset", "PB1.nc has no part 'reset'", "write estop.nc"),
    ],
)
def test_nc_before_the_part_or_the_index_is_a_finding(
    tmp_path: Path, item: str, message: str, hint: str
) -> None:
    code, said, fix, _ = one(tmp_path, f"with wire({item}): load(C1)")
    assert (code, said, fix) == ("unknown-part", message, hint)


def test_nc_before_the_part_of_a_relay_in_a_module_is_a_finding(tmp_path: Path) -> None:
    text = """\
from ferrule import *
from ferrule.hardware.automationdirect import RS4N_DE
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    module = RS4N_DE("R5-8", relays="R5..R8")
    R5, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(P):
        with wire({}): load(R6)
"""
    _, built = build_all(tmp_path, text.format('R5.nc.ch("5")'))
    (found,) = [f for f in built.findings if f.code == "unknown-part"]
    assert (found.message, str(found.hint)) == ("R5.nc has no part 'ch'", 'write R5.ch.nc("5")')
    _, built = build_all(tmp_path, text.format('R5.ch.nc("5")'))
    assert not [f for f in built.findings if f.code in ("unknown-part", "side-spelling")]


def test_a_variable_that_holds_the_mark_gets_the_name_of_the_contact(tmp_path: Path) -> None:
    row = "with wire(stop{}, start): load(C1)"
    assert one(tmp_path, "stop = estop.nc", "with wire(~stop, start): load(C1)")[2] == (
        "write estop.nc"
    )
    assert one(tmp_path, 'stop = estop("5")', row.format(".nc"))[2] == 'write estop.nc("5")'
    assert findings(tmp_path, "stop = estop.nc", row.format('("5")')) == []


def test_a_variable_with_a_tilde_gives_one_finding_for_all_its_rows(tmp_path: Path) -> None:
    rows = ("with wire(stop, start): load(C1)", "with wire(stop, C1.aux[1]): load(lamp)")
    found = [f for f in findings(tmp_path, "stop = ~estop", *rows) if f.code == "side-spelling"]
    assert [caret_text(f) for f in found] == ["~estop"]


# ── contacts with one side, and things that are no contact ──────────────


@pytest.mark.parametrize(
    ("row", "code", "message", "hint"),
    [
        (
            "with wire(~start): load(C1)",
            "no-nc",
            "no normally closed side",
            "write start for its normally open side, or use a contact with an NC side",
        ),
        (
            "load(~C1)",
            "no-nc",
            "~ on a part that is not a contact",
            "remove the ~ and write load(C1)",
        ),
        (
            "load(C1.nc)",
            "no-nc",
            ".nc on a part that is not a contact",
            "remove .nc and write load(C1)",
        ),
        (
            "with wire(start, ~TB[1]): load(C1)",
            "nc-point",
            "TB[1] is a terminal, not a contact",
            "remove the ~ and write TB[1]",
        ),
        (
            "with wire(start, TB[1].nc): load(C1)",
            "nc-point",
            "TB[1] is a terminal, not a contact",
            "remove .nc and write TB[1]",
        ),
        (
            "with power(P.nc), wire(start): load(C1)",
            "nc-point",
            "P is a rail, not a contact",
            "remove .nc and write P",
        ),
        (
            "with wire(~Or(start, C1.aux[1])): load(C1)",
            "nc-point",
            "~ on a group of contacts",
            "write .nc on each contact that is normally closed, such as Or(PB1.nc, PB2.nc)",
        ),
    ],
)
def test_nc_on_something_with_no_closed_side(
    tmp_path: Path, row: str, code: str, message: str, hint: str
) -> None:
    assert one(tmp_path, row)[:3] == (code, message, hint)


# ── .no and not ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("item", "hint"),
    [
        ("start.no", "write start for the normally open contact"),
        ('start.no("5")', 'write start("5") for the normally open contact'),
        ('C1.aux.no("5")', 'write C1.aux("5") for the normally open contact'),
        ("C1.aux.no", "write C1.aux for the normally open contact"),
        ("C1.aux[1].no", "write C1.aux[1] for the normally open contact"),
        ("C1.aux[2].no", "C1.aux[2] has no normally open side; use a contact with an NO side"),
    ],
)
def test_no_is_a_finding_that_says_to_write_the_plain_name(
    tmp_path: Path, item: str, hint: str
) -> None:
    code, _, said, _ = one(tmp_path, f"with wire({item}): load(C1)")
    assert (code, said) == ("unknown-part", hint)


NOT = " is neither true nor false, so Python can't choose by it"


@pytest.mark.parametrize(
    ("row", "right"),
    [
        ("with wire(not estop, start): load(C1)", "estop.nc"),
        ('with wire(not estop.contact[1]("5"), start): load(C1)', 'estop.contact[1].nc("5")'),
        ("with wire(Or(not estop, start)): load(C1)", "estop.nc"),
    ],
)
def test_not_is_a_finding_that_gives_the_spelling(tmp_path: Path, row: str, right: str) -> None:
    code, message, hint, caret = one(tmp_path, row)
    assert (code, message.endswith(NOT), hint) == ("no-truth", True, f"write {right}")
    assert caret.startswith("not estop")


def test_not_on_the_end_of_a_row_says_to_remove_it(tmp_path: Path) -> None:
    code, message, hint, caret = one(tmp_path, "load(not lamp)")
    assert (code, message, caret) == ("no-truth", f"LT1{NOT}", "not lamp")
    assert hint == "remove the `not` and write lamp"


@pytest.mark.parametrize(
    ("rows", "right"),
    [
        (['with wire(start("7").nc): load(C1)'], 'start("7")'),
        (["with wire(start.nc.nc): load(C1)"], "start"),
        (["with wire(~~start): load(C1)"], "start"),
        (["s = ~start", "with wire(s): load(C1)"], "start"),
        (['with wire(~start.nc("7")): load(C1)'], 'start("7")'),
    ],
)
def test_a_wrong_spelling_on_a_contact_with_no_closed_side_is_one_finding(
    tmp_path: Path, rows: list[str], right: str
) -> None:
    code, _, hint, _ = one(tmp_path, *rows)
    end = "for its normally open side, or use a contact with an NC side"
    assert (code, hint) == ("no-nc", f"write {right} {end}")


@pytest.mark.parametrize(
    ("item", "start"),
    [("P.nc", "power(P)"), ("~P", "power(P)"), ('C1["21"].nc', 'power(C1["21"])')],
)
def test_a_second_hint_does_not_repeat_the_wrong_spelling(
    tmp_path: Path, item: str, start: str
) -> None:
    found = findings(tmp_path, f"with wire({item}, start): load(C1)")
    (hint,) = [str(f.hint) for f in found if f.code != "nc-point"]
    assert start in hint and f"({item})" not in hint


# ── the names of parts ──────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["nc", "no"])
def test_a_part_cannot_be_called_nc_or_no(tmp_path: Path, name: str) -> None:
    text = "\n".join(
        [
            "from ferrule import *",
            "from ferrule.device import Device",
            "from ferrule.parts import Through",
            "class Switch(Device):",
            f'    {name} = Through("1", "2")',
            'with Location("Main"): S1 = Switch("S1")',
        ]
    )
    _, built = build_all(tmp_path, text + "\n")
    (found,) = [f for f in built.findings if f.code == "part-name"]
    assert found.message == (
        f"a part can't be called '{name}', because a row writes .no or .nc for a side of a contact"
    )
    assert str(found.hint) == f"rename the part, such as {name}_pin"


# ── the text of a reference ─────────────────────────────────────────────


def test_a_reference_prints_the_spelling() -> None:
    with ferrule.Location("Main"):
        contactor, relay = Contactor("C1", aux="NO NC"), ControlRelay("R1", contacts="SPDT")
        estop = Pushbutton("PB1", contacts="NC")
    assert repr(contactor.aux[2].nc("5")) == '<C1.aux[2].nc("5")>'
    assert repr(contactor.aux.nc) == "<C1.aux.nc>"
    assert repr(relay.nc) == "<R1.nc>"
    assert repr(estop.nc("5")) == '<PB1.nc("5")>'


@pytest.mark.parametrize(
    ("text", "spelled"),
    [
        ("~estop", "estop.nc"),
        ("not estop", "estop.nc"),
        ('~C1.aux["21..22"]("5")', 'C1.aux["21..22"].nc("5")'),
        ("C1.nc.aux[2]", "C1.aux[2].nc"),
        ("panel['door'].nc", "panel['door'].nc"),
        # A call that writes no wire number of this contact.
        ('C1.nc("5").aux[2]', None),
        ('relay("R1").contact("5").nc', None),
        ('pick("5").nc("5")', None),
        ("panel[next(names)].nc", None),
        ("(stop := estop.nc)", None),
        ("(a if b else c).nc", None),
        ("[estop][0].nc", None),
        ("Or(LS1.no, LS2.no)", None),
        ("a and b", None),
        ("estop(", None),
    ],
)
def test_a_hint_writes_another_side_only_after_a_plain_name(text: str, spelled: str | None) -> None:
    # A wire number that the contact has stands in a call at the end of the name.
    call = text.find('("5")')
    called = None if call < 0 else Where("panel.py", 1, 1, call + len('("5")'))
    at = Where("panel.py", 1, 1, len(text))
    row = row_name(text, at, sided=True, labeled=call >= 0, called=called)
    assert (None if row is None else row.with_side(".nc")) == spelled


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("estop.nc", "estop"),
        ('C1.aux[2].nc("5")', 'C1.aux[2]("5")'),
        ('~estop.nc.nc("5")', 'estop("5")'),
        ('estop.no("5")', 'estop("5")'),
        ("~estop", "estop"),
        ("estop", "estop"),
        ("nc", "nc"),
        ("Or(a.nc, b)", "Or(a.nc, b)"),
    ],
)
def test_without_side(text: str, plain: str) -> None:
    assert without_side(text) == plain
