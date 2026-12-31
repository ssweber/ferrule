"""What a row can take is neither true nor false, and a file that asks gets one finding.

Python asks in `start and estop.nc`, `start or aux`, `not start` and `if start:`. The first three
would lose a contact with no word about it. The device reports the question itself, so the finding
also stands under an alias, in a helper, in a tuple and in `.pin()`.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from test_build import build_all, caret_text

import ferrule
from ferrule.cli import main
from ferrule.findings import Finding
from ferrule.hardware.generic import Pushbutton
from ferrule.truth import NoTruth

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    estop = Pushbutton("PB1", contacts="NC NC")
    start = Pushbutton("PB2", contacts="NO NO")
    aux = Pushbutton("PB3", contacts="NO")
    K1, K2 = ControlRelay("K1").spare("contact"), ControlRelay("K2").spare("contact")
    TB = Strip("TB", T=Terminals(3))
"""
TAIL = """\
with Sheet("Used"):
    with power(P, ret=N), wire(start.contact[2], estop.contact[2].nc, aux): load(K2)
"""
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def of(tmp_path: Path, *rows: str, above: str = "") -> list[Finding]:
    """Return each finding about the rows, in a drawing where another row uses each contact."""
    text = f'{HEAD}{above}\nwith Sheet("S"):\n' + "".join(f"    {row}\n" for row in rows) + TAIL
    _, built = build_all(tmp_path, text)
    # Another row uses each contact, so nothing but the rule tells of a lost one.
    usual = ("unconnected-pin", "contact-twice", "supplies-meet", "paths-meet", "device-twice")
    return [f for f in built.findings if f.level == "error" and f.code not in usual]


def row(item: str) -> str:
    return f"with power(P, ret=N), wire({item}): load(K1)"


TEST = "test whether there is one, write `is not None`"
SERIES = f"write contacts in series with commas, as in wire(PB1, PB2). To {TEST}"
PARALLEL = f"write contacts in parallel as Or(PB1, PB2). To {TEST}"
BOTH = (
    "write contacts in series with commas, as in wire(PB1, PB2), and write contacts in parallel "
    f"as Or(PB1, PB2). To {TEST}"
)
ALL = (
    "write contacts in series with commas, as in wire(PB1, PB2), write contacts in parallel as "
    "Or(PB1, PB2), and pick a normally closed contact with .nc, as in PB1.nc. "
    f"To {TEST}"
)
TWO = "start.contact[1] and estop.contact[1].nc"


@pytest.mark.parametrize(
    ("line", "caret", "hint"),
    [
        (row(TWO), TWO, SERIES),
        (row("start.contact[1] or aux"), "start.contact[1] or aux", PARALLEL),
        (row("aux or start.contact[1] and aux"), "aux or start.contact[1] and aux", BOTH),
        (row('aux("5") and aux and aux'), 'aux("5") and aux and aux', SERIES),
        (row("Or(aux and aux, aux)"), "aux and aux", SERIES),
        (row("(aux and aux) if P is not N else aux"), "aux and aux", SERIES),
        (row('(aux or aux)("5")'), "aux or aux", PARALLEL),
        (row("(aux and aux).nc"), "aux and aux", SERIES),
        (row(f"~({TWO})"), TWO, SERIES),
        (row(f"s := {TWO}"), TWO, SERIES),
        (
            "with power(P, ret=N), wire(aux): load(K1 and K2)",
            "K1 and K2",
            f"write one load() for each. To {TEST}",
        ),
        (
            "with power(P): feed((TB[1] and TB[2], TB[3]))",
            "TB[1] and TB[2]",
            SERIES,
        ),
        (
            "with power(P or N): feed(TB[1])",
            "P or N",
            "write the lines of one supply with commas, as in power(L1, L2), and one power() for "
            f"each starting point. To {TEST}",
        ),
        (
            "with power(P, ret=N or P): load(K1)",
            "N or P",
            f"name one point, such as ret=DC_0V. To {TEST}",
        ),
        ('K1.pin("A2", N and P)', "N and P", SERIES),
    ],
)
def test_and_or_or_between_items_is_one_finding(
    tmp_path: Path, line: str, caret: str, hint: str
) -> None:
    (found,) = of(tmp_path, line)
    assert found.message.endswith(" is neither true nor false, so Python can't choose by it")
    assert (found.code, caret_text(found), str(found.hint)) == ("no-truth", caret, hint)


@pytest.mark.parametrize(
    ("above", "line"),
    [
        ("from ferrule import wire as series", f"with power(P, ret=N), series({TWO}): load(K1)"),
        ("series = wire", f"with power(P, ret=N), series({TWO}): load(K1)"),
        (
            "import functools",
            f"with power(P, ret=N), functools.partial(wire, {TWO})(): load(K1)",
        ),
        ("from ferrule import Or as Any1", row(f"Any1({TWO}, aux)")),
        ("from ferrule import load as coil", "with power(P, ret=N), wire(aux): coil(K1 and K2)"),
        (f"pick = {TWO}", row("pick")),
        ("def both(one, two):\n    return one and two", row(f"both({TWO.replace(' and', ',')})")),
        ("def both(one, two):\n    return one and two", row("both(aux, aux), both(aux, aux)")),
        ("import os", f"for _ in range(3):\n        {row(TWO)}"),
        (f"pick = [one for one in [{TWO.replace(' and', ',')}] if one]", row("pick[0]")),
        ("if start: pass", row("aux")),
        ("if not start.contact[1] or aux: pass", row("aux")),
        ("while aux: break", row("aux")),
        ("assert aux", row("aux")),
        ("def row(contact=None):\n    if contact: return contact", row("row(aux)")),
    ],
)
def test_the_finding_does_not_depend_on_how_the_file_calls_the_row(
    tmp_path: Path, above: str, line: str
) -> None:
    (found,) = [f for f in of(tmp_path, line, above=above) if f.code != "duplicate-tag"]
    assert found.code == "no-truth"
    test = above.startswith(("if", "while", "assert", "pick = [", "def row"))
    assert not test or str(found.hint) == f"to {TEST}"


@pytest.mark.parametrize(
    ("above", "asked"),
    [("seen = bool(aux)", "bool(aux)"), ("seen = any([aux, K1])", "any([aux, K1])")],
)
def test_a_form_that_is_not_known_gets_the_hint_for_each(
    tmp_path: Path, above: str, asked: str
) -> None:
    (found,) = of(tmp_path, row("aux"), above=above)
    assert (found.code, caret_text(found), str(found.hint)) == ("no-truth", asked, ALL)


@pytest.mark.parametrize(
    ("item", "hint"),
    [
        ("estop.contact[1]", "write estop.contact[1].nc"),
        ('estop.contact[1]("5")', 'write estop.contact[1].nc("5")'),
        ("aux", "write aux for its normally open side, or use a contact with an NC side"),
        ("P", "remove the `not` and write P"),
        ("TB[1]", "remove the `not` and write TB[1]"),
        ("K1.coil", "remove the `not` and write K1.coil"),
        (
            "Or(aux, aux)",
            "write .nc on each contact that is normally closed, such as Or(PB1.nc, PB2.nc)",
        ),
    ],
)
def test_not_gives_the_spelling_of_nc_or_what_nc_would_say(
    tmp_path: Path, item: str, hint: str
) -> None:
    (found,) = of(tmp_path, row(f"not {item}"))
    assert (found.code, caret_text(found), str(found.hint)) == ("no-truth", f"not {item}", hint)
    (found,) = of(tmp_path, row("off"), above=f"off = not {item}")
    assert (found.code, str(found.hint)) == ("no-truth", hint)


def test_not_on_a_plain_value_has_no_hint_about_nc(tmp_path: Path) -> None:
    for item in ("not flag", "flag"):
        (found,) = of(
            tmp_path, row(item), above="flag = False" if item == "flag" else "flag = True"
        )
        assert (found.code, str(found.hint)) == (
            "bad-item",
            "name a device or one of its parts, such as wire(PB1)",
        )


@pytest.mark.parametrize(
    ("above", "item"),
    [
        ('by = {"b": aux}', 'by.get("jog") or aux'),
        ("class Panel:\n    guard = None\nself = Panel()", "self.guard or aux"),
        ("def pick(n): return None", "pick(1) or aux"),
        ("guards = [aux]", "len(guards) == 1 and guards[0]"),
        ("guards = [aux]", "guards and guards[0]"),
        ("guards = [aux]", "K1 not in guards and aux"),
        ("import enum\nclass Mode(enum.Enum):\n    A = 1\nmode = Mode.A", "mode is Mode.A and aux"),
        ("import os", 'os.environ.get("X") or aux'),
        ("flag, unset = True, None", "flag and aux"),
        ("flag, unset = True, None", "unset or aux"),
        ("flag, unset = True, None", "aux if flag else start.contact[1]"),
        ("contact = aux", "contact if contact is not None else start.contact[1]"),
    ],
)
def test_ordinary_python_with_no_item_on_the_left_has_no_finding(
    tmp_path: Path, above: str, item: str
) -> None:
    assert of(tmp_path, row(item), above=above) == []


def test_a_keyword_dict_can_give_the_return(tmp_path: Path) -> None:
    above = 'opts = {"other": P}'
    line = 'with power(P, ret=opts.get("ret") or N), wire(aux): load(K1)'
    assert of(tmp_path, line, above=above) == []


def test_two_mistakes_on_a_line_are_two_findings(tmp_path: Path) -> None:
    found = of(tmp_path, row("aux and aux, start.contact[1] or aux"))
    assert [caret_text(f) for f in found] == ["aux and aux", "start.contact[1] or aux"]


def test_bool_outside_a_recording_stops_a_test_and_no_import() -> None:
    """A test asks in a function, and it has no findings. The rows of a file run at its top."""
    with ferrule.Location("Main"):
        button = Pushbutton("PB1", contacts="NC")
    exec(compile("assert bool(button) and bool(button.nc)", "line.py", "exec"), {"button": button})
    for asked in (button, button.nc):
        with pytest.raises(TypeError, match="is neither true nor false"):
            bool(asked)


@pytest.mark.parametrize("name", ["pump", "tumbler"])
def test_ferrule_asks_for_no_truth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Build each output of an example. Its file asks for none either."""

    def refuse(item: NoTruth) -> bool:
        raise AssertionError(f"something asks whether {item!r} is true")

    shutil.copytree(EXAMPLES / name, tmp_path / name, ignore=shutil.ignore_patterns("*.pdf"))
    monkeypatch.chdir(tmp_path / name)
    monkeypatch.setattr(NoTruth, "__bool__", refuse)
    assert main(["build", f"{name}.py"]) == 0


# ── .no on a rail and a point, and what can't be called nc or no ────────


@pytest.mark.parametrize(
    ("rows", "message", "hint"),
    [
        (
            ["with power(P.no, ret=N): load(K1)"],
            "P is a rail, not a contact",
            "remove .no and write P",
        ),
        (
            [
                "with power(P), wire(aux) as X, wire(aux): ...",
                "with power(X.no, ret=N): load(K1)",
            ],
            "X is a named point, not a contact",
            "remove .no and write X",
        ),
    ],
)
def test_no_on_a_rail_or_a_named_point(
    tmp_path: Path, rows: list[str], message: str, hint: str
) -> None:
    (found,) = [f for f in of(tmp_path, *rows) if f.code == "nc-point"]
    assert (found.message, str(found.hint)) == (message, hint)


WHY = "because a row writes .no or .nc for a side of a contact"


@pytest.mark.parametrize("name", ["nc", "no"])
@pytest.mark.parametrize(
    "declared",
    ['TX = Strip("TX", {}=Bank(2))', 'class Own(Strip): {} = Bank(2)\n    TX = Own("TX")'],
)
def test_a_group_of_a_strip_is_not_called_nc_or_no(
    tmp_path: Path, declared: str, name: str
) -> None:
    above = f'with Location("Box"):\n    {declared.format(name)}\n'
    (found,) = of(tmp_path, row(f"TX.{name}"), above=above)
    assert found.message == f"a group can't be called '{name}'"
    assert found.hint == f"give the group another name, {WHY}"


@pytest.mark.parametrize("name", ["nc", "no"])
@pytest.mark.parametrize(
    "body",
    [
        "    {}: int = 2",
        "    {} = 4",
        "    def {}(self): return 1",
        "    @property\n    def {}(self): return 1",
    ],
)
def test_an_attribute_of_a_device_type_is_not_called_nc_or_no(
    tmp_path: Path, body: str, name: str
) -> None:
    above = (
        "from ferrule.device import Device\nfrom ferrule.parts import Contact\n"
        f'class Own(Device):\n    contact = Contact(no=("1", "2"))\n{body.format(name)}'
    )
    (found,) = [f for f in of(tmp_path, row("aux"), above=above) if f.code == "part-name"]
    assert found.message == f"a device type can't call an attribute '{name}', {WHY}"
    assert found.hint == "rename it"
    # A caret stands under the name in an assignment. For a method, the finding has the line alone.
    assert "def" in body or caret_text(found) == name
