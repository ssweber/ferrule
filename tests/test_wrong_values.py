"""Give the keywords and calls of a drawing file a value of each wrong kind.

A mistake is a finding and never a Python error from inside ferrule. So a
drawing with any of these values records and builds to the end, and a
value that is right nowhere is an error at the line that writes it.

`tolerance_of()` is not here. A type calls it in its class body, and it
raises TypeError for a wrong value, as the rest of a class body does.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross

import ferrule
from ferrule.findings import Finding

DRAWING = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN:
    TB1 = Strip("TB1", A=Bank(4))
    R1 = ControlRelay("R1")
    LS1 = LimitSwitch("LS1")
    PLC1 = C0_10DD2E_D("PLC1", "PLC")
"""
ROW = 'with Sheet("1"):\n    with power(P, ret=N):\n        '
# Each place where a user writes a value, with `?` for the value. A line that starts with a
# space goes on in the block of MAIN.
PLACES = [
    *(f'    M1 = Motor("M1", {name}=?)' for name in ("leads", "hp", "fla", "volts", "tolerance")),
    *(f'    H1 = Horn("H1", {name}=?)' for name in ("watts", "va", "ma")),
    '    F1 = Fuse("F1", amps=?)',
    '    M1 = Motor("M1", leads={"T1": ?})',
    '    M1 = Motor("M1", speed_switch=?)',
    '    M1 = Motor("M1", ?)',
    "    M1 = Motor(?)",
    '    K1 = Contactor("K1", aux=?)',
    '    K1 = Contactor("K1", single_phase=?)',
    '    T1 = Transformer("T1", primary=?, secondary="120vac")',
    '    PS1 = PowerSupply("PS1", volts_in=?)',
    '    PS1 = PowerSupply("PS1", phases=?)',
    '    PX1 = Sensor("PX1", switching=?)',
    '    PX1 = Sensor("PX1", connector=?)',
    '    PB1 = Pushbutton("PB1", contacts=?)',
    "    TB2 = Strip(?)",
    '    TB2 = Strip("TB2", A=?)',
    '    TB2 = Strip("TB2", part=?, A=Bank(4))',
    '    TB2 = Strip("TB2", color=?, A=Bank(4))',
    *(
        f'    TB2 = Strip("TB2", A={kind}({given}))'
        for kind in ("Terminals", "Bank")
        for given in ("?", "[?]", "[1, ?]", "4, wires=?", "4, level=?", "4, stop_after=?")
    ),
    '    TB2 = Strip("TB2", A=Bank(4), J=Comb(?), B=Bank(4))',
    '    TB2 = Strip("TB2", A=Bank(4), J=Comb(level=?), B=Bank(4))',
    "CBL1 = Cable(?, cores=2, ends=(MAIN, FIELD))",
    'CBL1 = Cable("CBL1", ?, cores=2, ends=(MAIN, FIELD))',
    'CBL1 = Cable("CBL1", cores=2, ends=?)',
    'CBL1 = Cable("CBL1", cores=2, ends=(MAIN, ?))',
    'CBL1 = Cable("CBL1", cores=?, ends=(MAIN, FIELD))',
    'CBL1 = Cable("CBL1", cores=[1, ?], ends=(MAIN, FIELD))',
    'CBL1 = Cable("CBL1", cores=2, ends=(MAIN, FIELD), shield=?)',
    'CBL1 = Cable("CBL1", cores=2, ends=(MAIN, FIELD)).spare(?)',
    "R1.spare(?)",
    'R1.spare("A1", ?)',
    'R1.spare("A1", note=?)',
    "TB1.spare(?)",
    "R1.pin(?, P)",
    'R1.pin("A1", ?)',
    'R1.pin({"A1": ?})',
    'R1.pin("A1", P, jumpered=?)',
    "R1.mount(?)",
    "R1.mount([?])",
    "R1.mount(front=?)",
    "TB1.mount(?)",
    'Q = Rail.supply("Q", volts=?)',
    'Q = Rail.supply("Q", neutral=?)',
    'Q = Rail.supply("Q", ?)',
    "Q = Rail.earth(?)",
    "PLACE = Location(?)",
    "with Sheet(?): ...",
    'with Sheet("1", number=?): ...',
    'with Sheet("1", show=?): ...',
    'with Sheet("1", show=[?]): ...',
    'with Sheet("1"):\n    with power(?): load(R1)',
    'with Sheet("1"):\n    with power(P, ret=?): load(R1)',
    'with Sheet("1"):\n    comment(?)',
    f"{ROW}load(?)",
    f"{ROW}sense(?)",
    f"{ROW}feed(?)",
    f"{ROW}with wire(?): load(R1)",
    f"{ROW}with wire(TB1[?]): load(R1)",
    f"{ROW}with wire(LS1.no(?)): load(R1)",
    f"{ROW}with wire(Or(?, LS1.no)): load(R1)",
    f"{ROW}with wire(Or(And(LS1.no, ?), LS1.no)): load(R1)",
]
# A thing with no list, nothing, and a number: each place gets these in every run.
COMMON = ["MAIN", "None", "5"]
OTHERS = [
    *("TB1", "TB1[1]", "TB1.A", "R1", "PLC1.y", "PLC1.outputs", "P", "True", "-1", "2.5", '"x"'),
    *('""', "[]", "[None]", "[MAIN]", "[[1]]", "[{}]", "{}", "{MAIN, FIELD}", "object()"),
]


def findings(tmp_path: Path, place: str, value: str) -> list[Finding]:
    """Return the findings of the drawing with *value* at *place*."""
    path = tmp_path / "panel.py"
    path.write_text(f"{DRAWING}{place.replace('?', value)}\n", encoding="utf-8")
    return ferrule.build(ferrule.record(path)).findings


@pytest.mark.parametrize(
    ("place", "value"),
    [
        *(pytest.param(p, value, id=f"{p}-{value}") for p in PLACES for value in COMMON),
        *cross({p: p for p in PLACES}, {value: value for value in OTHERS}),
    ],
)
def test_no_value_stops_the_run(tmp_path: Path, place: str, value: str) -> None:
    findings(tmp_path, place, value)


@pytest.mark.parametrize("place", PLACES)
def test_a_value_that_is_right_nowhere_is_an_error(tmp_path: Path, place: str) -> None:
    line = DRAWING.count("\n") + 1 + place[: place.index("?")].count("\n")
    errors = [f for f in findings(tmp_path, place, "object()") if f.level == "error"]
    assert line in {site.where.line for f in errors for site in f.frames}


@pytest.mark.parametrize(
    ("place", "value"),
    [
        *((f'    H1 = Horn("H1", {name}=?)', "5") for name in ("watts", "va", "ma")),
        ('    F1 = Fuse("F1", amps=?)', "5"),
        ('R1.spare("A1", ?)', '"A2"'),
        ('R1.spare("A1", note=?)', '"for later"'),
    ],
)
def test_a_right_value_at_these_places_is_no_error(tmp_path: Path, place: str, value: str) -> None:
    wrong = {
        "rating-keyword",
        "rating-value",
        "unknown-part",
        "unknown-pin",
        "pin-what",
        "text-value",
    }
    assert not wrong & {f.code for f in findings(tmp_path, place, value)}


@pytest.mark.parametrize("ends", ["MAIN", "None", "5", "{MAIN, FIELD}", "(MAIN,)", "[]"])
def test_ends_that_are_not_a_pair_get_one_finding(tmp_path: Path, ends: str) -> None:
    built = findings(tmp_path, 'CBL1 = Cable("CBL1", cores=2, ends=?)', ends)
    (found,) = [f for f in built if f.code == "cable-ends"]
    assert found.message == "needs two Locations or two ports"


@pytest.mark.parametrize("leads", ["5", '"WHT"', '["WHT"]', "[]", '""', "False", "MAIN"])
def test_leads_that_are_not_a_dict_are_a_finding(tmp_path: Path, leads: str) -> None:
    found = findings(tmp_path, '    M1 = Motor("M1", leads=?)', leads)
    (wrong,) = [f for f in found if f.code == "option-value"]
    assert wrong.hint == ('write the color of each lead in a dict, such as leads={"1": "WHT/BRN"}')


# All objects of this class have one hash, so a set holds them in the order in which they come.
ONE_HASH = """\
class Mark:
    def __init__(self, text): self.text = text
    def __hash__(self): return 1
    def __repr__(self): return self.text
"""


@pytest.mark.parametrize("value", ["MARKS", "frozenset(MARKS)", "[MARKS]"])
@pytest.mark.parametrize(
    "place",
    [
        '    TB2 = Strip("TB2", A=Bank(4), J=Comb(level=?), B=Bank(4))',
        '    PX1 = Sensor("PX1", switching=?)',
    ],
)
def test_a_message_prints_a_set_in_one_order(tmp_path: Path, place: str, value: str) -> None:
    def messages(marks: str) -> list[tuple[str, str]]:
        line = place.replace("?", value)
        path = tmp_path / "panel.py"
        path.write_text(f"{ONE_HASH}MARKS = {marks}\n{DRAWING}{line}\n", encoding="utf-8")
        return [(f.message, f.hint) for f in ferrule.build(ferrule.record(path)).findings]

    found = messages('{Mark("a"), Mark("b")}')
    assert found == messages('{Mark("b"), Mark("a")}')
    assert any("{a, b}" in message for message, _ in found)
