"""An entry that a dict loses, because the file writes its key twice, is a `key-twice` error.

Python keeps only the last entry, so an earlier one, such as a wire of `.pin()`, would get lost.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from hint_drawings import HEAD
from pasted import build
from test_build import caret_text

import ferrule
from ferrule.findings import Finding

C1 = 'with MAIN: C1 = Contactor("C1", aux="NO").spare("poles").pin({})\n'
PB1 = 'with FIELD: PB1 = Pushbutton("PB1", contacts="NO", leads={}).pin({{"13": L1, "14": N}})\n'
RELAY = 'with MAIN: CR1 = ControlRelay("CR1", contacts={}).spare()\n'
LAST = "and Python keeps only the last entry, so the earlier"


def twice(folder: Path, body: str) -> list[Finding]:
    """Return the `key-twice` findings of the drawing *body*."""
    return [f for f in build(folder / "panel.py", HEAD + body) if f.code == "key-twice"]


def pins(*entries: str) -> str:
    """Return a contactor whose `.pin()` writes its coil, its screw 13 and *entries*."""
    return C1.format("{" + ", ".join(['"A1": L1', '"A2": N', '"13": L1', *entries]) + "}")


ONE_LOST = {
    "pin": (pins('"14": L2', '"14": N'), '"14"', '"14": L2'),
    "pin, a number": (pins("14: L2", "14: N"), "14", "14: L2"),
    "pin, a tuple": (
        C1.format('{("A1", "13"): L1, "A2": N, ("A1", "13"): L2, "14": N}'),
        '("A1", "13")',
        '("A1", "13"): L1',
    ),
    "pin, a function": (
        C1.format('{"A1": L1, Return: L2, "13": L1, "14": N, Return: N}'),
        "Return",
        "Return: L2",
    ),
    "pin, an f-string": (
        "n = 1\n" + pins('f"{n}4": L2', 'f"{n}4": N'),
        'f"{n}4"',
        'f"{n}4": L2',
    ),
    "pin, around a **": (
        'REST = {"13": L1}\n' + C1.format('{"A1": L1, "A2": N, "14": L2, **REST, "14": N}'),
        '"14"',
        '"14": L2',
    ),
    "a dict in a variable": (
        'PINS = {"A1": L1, "A2": N, "13": L1, "14": L2, "14": N}\n' + C1.format("PINS"),
        '"14"',
        '"14": L2',
    ),
    "a dict in a **": (
        C1.format('{"A1": L1, "A2": N, "13": L1, **{"14": L2, "14": N}}'),
        '"14"',
        '"14": L2',
    ),
    "leads": (PB1.format('{"13": "RED", "13": "BLU"}'), '"13"', '"13": "RED"'),
    "moves": (
        'class Own(Contactor):\n    moves = {"coil": ("poles",), "coil": ("aux",)}\n'
        'with MAIN: X1, X2 = Own("X1").spare(), Own("X2").spare()\n',
        '"coil"',
        '"coil": ("poles",)',
    ),
    "a connector": (
        'from ferrule.parts import Connector as Plug\nPlug("M8", {1: "BN", 1: "WH", 3: "BU"})\n',
        "1",
        '1: "BN"',
    ),
    "a dict of the user": ('COLORS = {"a": 1, "a": 2}\n', '"a"', '"a": 1'),
    "a dict in a function that never runs": (
        'def colors(): return {"a": 1, "a": 2}\n',
        '"a"',
        '"a": 1',
    ),
    "a value on several lines": (
        pins('\n    "14": (  # the lamp\n    L2)', '"14": N'),
        '"14"',
        '"14": L2',
    ),
    "a value with a call": ("D = {1: dict(), 1: dict()}\n", "1", "1: dict()"),
    "a long value": (
        f'D = {{1: "{"x" * 90}", 1: 2}}\n',
        "1",
        f'1: "{"x" * 56}...',
    ),
    "the same value": (pins('"14": N', '"14": N'), '"14"', '"14": N'),
    "a key with an operator": (
        'K = "1"\nD = {K + "4": 1, K + "4": 2, -1: 1}\n',
        'K + "4"',
        'K + "4": 1',
    ),
    "a contact": (RELAY.format('{"13..14": "NO", "13..14": "NO"}'), '"13..14"', '"13..14": "NO"'),
    "a contact whose kind is a name": (
        'NO, NC = "NO", "NC"\n' + RELAY.format('{"13..14": NO, "13..14": NO, "23..24": NC}'),
        '"13..14"',
        '"13..14": NO',
    ),
    "a contact whose key is a name": (
        'K = "13..14"\n' + RELAY.format('{K: "NO", K: "NO"}'),
        "K",
        'K: "NO"',
    ),
    "a contact on a class line": (
        'NO = "NO"\nclass Own(ControlRelay, contacts={"13..14": NO, "13..14": NO}): pass\n',
        '"13..14"',
        '"13..14": NO',
    ),
    "a label": (
        'class Own(LimitSwitch):\n    labels = {"13": "1", "13": "1", "14": "2"}\n',
        '"13"',
        '"13": "1"',
    ),
}


@pytest.mark.parametrize("case", ONE_LOST)
def test_a_lost_entry_is_reported_at_the_entry_that_replaces_it(tmp_path: Path, case: str) -> None:
    body, key, lost = ONE_LOST[case]
    (found,) = twice(tmp_path, body)
    assert (found.level, caret_text(found)) == ("error", key)
    assert found.message == f"{key} again, {LAST} {lost} is lost"
    assert found.hint == "give each entry a key of its own, or remove one of them"
    last, first = (frame.where for frame in found.frames)
    assert found.frames[1].label == "the lost entry"
    assert (first.line, first.col) < (last.line, last.col)


def test_a_key_written_three_times_is_one_finding_that_names_each_lost_entry(
    tmp_path: Path,
) -> None:
    (found,) = twice(tmp_path, pins('"14": L2', '"14": L3', '"14": N'))
    assert found.message == f'"14" again, {LAST} "14": L2 and "14": L3 are lost'
    assert [f.label for f in found.frames[1:]] == ["the lost entry"] * 2


def test_a_dict_in_a_sheet_file_is_reported_there_each_time(tmp_path: Path) -> None:
    (tmp_path / "sheet_of_repeats.py").write_text('COLORS = {"a": 1, "a": 2}\n', encoding="utf-8")
    path = tmp_path / "panel.py"
    path.write_text("import sheet_of_repeats\n", encoding="utf-8")
    for _ in range(2):
        (found,) = ferrule.record(path).findings
        assert (found.code, Path(found.where.file).name) == ("key-twice", "sheet_of_repeats.py")


NOT_LOST = {
    "the same color for one pin": PB1.format('{"13": "RED", "in": "RED"}'),
    "keys that are other objects each time": (
        'with MAIN: CR1 = ControlRelay("CR1", contacts="NO NO").spare()\n'
        'D = {CR1.contact[1]: "a", CR1.contact[1]: "b", CR1.contact[1].nc: 1, CR1.contact[1].nc: 2,\n'
        '     CR1["13"]: 1, CR1["13"]: 2, CR1.coil: 1, CR1.coil: 2, (lambda: 1): 1, (lambda: 1): 2}\n'
        "assert len(D) > 5\n"
    ),
    "a key by its name and by its text": 'K = "14"\n' + pins("K: N", '"14": N'),
    "a ** over a key": 'REST = {"14": L2}\n' + pins("**REST", '"14": N'),
    "a comprehension": C1.format('{k: L1 for k in ("A1", "A1", "13")}'),
    "keys with a call": C1.format('{next(k): L1, next(k): N, "13": L1, "14": N}').join(
        ['k = iter(("A1", "A2"))\n', ""]
    ),
    "two dicts on one line": (
        'with MAIN: C1, C2 = Contactor("C1").pin({"A1": L1, "A2": N}).spare("poles"), '
        'Contactor("C2").pin({"A1": L2}).pin({"A2": N}).spare("poles")\n'
    ),
    "the same key in a dict inside": 'D = {"a": {"a": 1}, "b": {"a": 2}}\n',
}


@pytest.mark.parametrize("case", NOT_LOST)
def test_a_dict_that_loses_nothing_is_not_reported(tmp_path: Path, case: str) -> None:
    assert twice(tmp_path, NOT_LOST[case]) == []


PIN_LATER = '.pin({"13": L1, "14": N})\n'
TWO_COLORS = {
    "the later key": (PB1.format('{"13": "RED", "14": "BLK", "in": "BLU"}'), 1, '"in"'),
    "the other order": (PB1.format('{"in": "RED", "14": "BLK", "13": "BLU"}'), 1, '"13"'),
    "a variable": ('LEADS = {"in": "RED", "13": "BLU"}\n' + PB1.format("LEADS"), 1, "leads=LEADS"),
    "an f-string": (
        "n = 1\n" + PB1.format('{"in": "RED", f"{n}3": "BLU"}'),
        1,
        'leads={"in": "RED", f"{n}3": "BLU"}',
    ),
    "beside a **": (
        'REST = {"13": "RED"}\n' + PB1.format('{**REST, "in": "BLU"}'),
        1,
        '"in"',
    ),
    "in a ** alone": (
        'REST = {"13": "RED", "in": "BLU"}\n' + PB1.format("{**REST}"),
        1,
        "leads={**REST}",
    ),
    "a tag like the key": (
        'with FIELD: X1 = Pushbutton("in", contacts="NO", leads={"13": "RED", "in": "BLU"})'
        + PIN_LATER,
        2,
        '"in"',
    ),
    "a tag like a key in a variable": (
        'LEADS = {"in": "RED", "13": "BLU"}\n'
        'with FIELD: X1 = Pushbutton("13", contacts="NO", leads=LEADS)' + PIN_LATER,
        1,
        "leads=LEADS",
    ),
    "a color like the key": (PB1.format('{"14": "in", "13": "RED", "in": "BLU"}'), 2, '"in"'),
    "a dict that a condition picks": (
        PB1.format('{"13": "RED", "in": "BLU"} if L1 else {"in": "GRN"}'),
        1,
        'leads={"13": "RED", "in": "BLU"} if L1 else {"in": "GRN"}',
    ),
    "no leads= in the call": (
        'with FIELD: PB1 = Pushbutton("PB1", contacts="NO", **{"leads": {"13": "RED", "in": "BLU"}})'
        + PIN_LATER,
        1,
        'Pushbutton("PB1", contacts="NO", **{"leads": {"13": "RED", "in": "BLU"}})',
    ),
}


@pytest.mark.parametrize("case", TWO_COLORS)
def test_two_leads_keys_for_one_pin_lose_a_color(tmp_path: Path, case: str) -> None:
    body, copy, under = TWO_COLORS[case]
    (found,) = twice(tmp_path, body)
    assert found.message == "Two keys of leads= name the pin 13, so its color RED is lost."
    assert found.hint == "write the color of 13 once"
    line = body.splitlines()[-1]
    start = -1
    for _ in range(copy):
        start = line.index(under, start + 1)
    assert (found.where.col, found.where.length) == (start + 1, len(under))


@pytest.mark.parametrize(("color", "codes"), [("5", ["text-value"]), ("None", [])])
def test_a_color_that_is_no_text_replaces_none(
    tmp_path: Path, color: str, codes: list[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEAD + PB1.format(f'{{"13": "RED", "in": {color}}}'), encoding="utf-8")
    project = ferrule.record(path)
    assert [f.code for f in project.findings] == codes
    assert project.device("PB1").leads == {"13": "RED"}


def test_a_color_after_none_is_no_second_color(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEAD + PB1.format('{"13": None, "in": "BLU"}'), encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == []
    assert project.device("PB1").leads == {"13": "BLU"}


ONE_PIN = "One .pin() puts C1:{} on {}, so it is on neither."
TWO_POINTS = [
    (pins('"14": L2', "14: N"), ONE_PIN.format("14", "L2 and on N"), "14"),
    (
        C1.format('{"A1": L1, "A2": N, ("13", "14"): L1, "14": N}'),
        ONE_PIN.format("14", "L1 and on N"),
        "14",
    ),
    (
        C1.format('{"A1": L1, "A2": L2, Return: N, "13": L1, "14": N}'),
        ONE_PIN.format("A2", "L2 and on N"),
        "A2",
    ),
    (pins('"14": L2, 14: L3, ("14",): N'), "One .pin() puts C1:14 on L2, L3 and N", "14"),
]


@pytest.mark.parametrize(("body", "message", "pin"), TWO_POINTS)
def test_two_keys_for_one_screw_in_one_pin_call(
    tmp_path: Path, body: str, message: str, pin: str
) -> None:
    findings = build(tmp_path / "panel.py", HEAD + body)
    assert "key-twice" not in {f.code for f in findings}
    (found,) = [f for f in findings if f.code == "pin-two-points"]
    assert found.message.startswith(message)
    assert found.hint == f"write {pin} once in the .pin()"


@pytest.mark.parametrize(
    "body",
    [
        pins('"14": L2') + 'C1.pin("14", N)\n',
        # One line of the file runs twice, so two calls have one place.
        pins() + 'for point in (L2, N): C1.pin({"14": point})\n',
    ],
)
def test_two_pin_calls_are_counted_as_two(tmp_path: Path, body: str) -> None:
    findings = build(tmp_path / "panel.py", HEAD + body)
    (found,) = [f for f in findings if f.code == "pin-two-points"]
    assert found.message.startswith("Two .pin()s put C1:14 on ")
    assert found.hint == "keep 14 in one .pin() only"


JOINED = """\
class Joined(Device):
    lamp = Load("1", "3")
    horn = Load("2", "4")
    link = Jumper("1", "2")
with MAIN: X1 = Joined("X1").pin(("3", "4"), L2).pin({})
"""


@pytest.mark.parametrize(
    ("given", "count"),
    [('{"1": L1, "2": N}', "one .pin() puts"), ('"1", L1).pin("2", N', "two .pin()s put")],
)
def test_two_pins_that_the_device_joins(tmp_path: Path, given: str, count: str) -> None:
    findings = build(tmp_path / "panel.py", HEAD + JOINED.format(given))
    (found,) = [f for f in findings if f.code == "pin-two-points"]
    assert found.message == (
        f"X1 joins 1 and 2 inside, and {count} them on L1 and on N, so they are on neither."
    )
    assert found.hint == "connect 1 and 2 to one point"
    assert [caret_text(found, i) for i in (0, 1)] == ["L1", "N"]


def test_a_pin_written_twice_beside_a_joined_one_gives_one_finding(tmp_path: Path) -> None:
    # Both keys name 2, and the first names 1 too. One change to the call mends all of it.
    body = JOINED.format('{("1", "2"): L1, "2": N}')
    findings = build(tmp_path / "panel.py", HEAD + body)
    assert [f.hint for f in findings if f.code == "pin-two-points"] == [
        "connect 1 and 2 to one point",
    ]


TIED = """\
class Tied(Device):
    a, b, c = Load("1", "11"), Load("2", "12"), Load("3", "13")
    first, second = Jumper("1", "2"), Jumper("2", "3")
with MAIN: X1 = Tied("X1").pin(("11", "12", "13"), L2)
"""


@pytest.mark.parametrize(
    "order", list(itertools.permutations([("1", "L1"), ("2", "N"), ("3", "L3")]))
)
def test_three_pins_that_a_device_joins_give_one_finding(
    tmp_path: Path, order: tuple[tuple[str, str], ...]
) -> None:
    pins, points = zip(*order, strict=True)
    keys = ", ".join(f'"{pin}": {point}' for pin, point in order)
    calls = "".join(f'X1.pin("{pin}", {point})\n' for pin, point in order)
    for given, count in ((f"X1.pin({{{keys}}})\n", "one .pin() puts"), (calls, "3 .pin()s put")):
        findings = build(tmp_path / "panel.py", HEAD + TIED + given)
        (found,) = [f for f in findings if f.code == "pin-two-points"]
        listed = "{}, {} and {}"
        assert found.message == (
            f"X1 joins {listed.format(*pins)} inside, and {count} them on "
            f"{listed.format(*points)}, so they are on none of them."
        )
        assert found.hint == f"connect {listed.format(*pins)} to one point"
        assert [caret_text(found, i) for i in range(3)] == list(points)


def test_a_finding_names_each_joined_pin_of_a_pin_call(tmp_path: Path) -> None:
    # The first key names two of the three joined pins.
    findings = build(tmp_path / "panel.py", HEAD + TIED + 'X1.pin({("1", "3"): L1, "2": N})\n')
    (found,) = [f for f in findings if f.code == "pin-two-points"]
    assert found.message == (
        "X1 joins 1, 3 and 2 inside, and one .pin() puts them on L1 and on N, "
        "so they are on neither."
    )
