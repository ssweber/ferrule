"""One mistake in a drawing gives one finding.

Each case writes a single mistake, such as `feed()` for `load()`, into a drawing with no
warning and no error. `DOUBLED` lists each mistake that still gives several findings. A
case fails when its findings differ from that list, so a fix takes its entry out.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
from crossed import HYPOTHESIS, covering
from pasted import build, codes_of, ways
from test_build import build_all

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Input, Load
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
PANEL, MACHINE = Location("Panel"), Location("Machine")
"""
DRAWINGS = {
    "a motor starter": """\
with PANEL:
    CB1 = Breaker("CB1", poles=3, amps=20)
    C1 = Contactor("C1")
    PB1 = Pushbutton("PB1", contacts="NO")
with MACHINE: M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(CB1, C1): load(M1)
    with power(P, ret=N), wire(PB1): load(C1)
""",
    "a start circuit": """\
with MACHINE: LS1 = LimitSwitch("LS1")
with PANEL:
    PB1 = Pushbutton("PB1", contacts="NO")
    TB = Strip("TB", A=Bank(6))
    R1 = ControlRelay("R1", contacts="NO NO")
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no, TB.A, Or(PB1, R1.contact[1])): load(R1)
        with wire(R1.contact[2]): load(LT1)
""",
    "a relay in a socket": """\
with PANEL:
    PB1 = Pushbutton("PB1", contacts="NO")
    R1 = ControlRelay("R1").mount(RelaySocket("S1"))
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P, ret=N), wire(PB1): load(R1)
    with power(P, ret=N), wire(R1.contact): load(LT1)
""",
    "a part that power() starts from": """\
with PANEL:
    CB1 = Breaker("CB1", poles=1, amps=5)
    LT1, LT2 = PilotLight("LT1"), PilotLight("LT2")
with Sheet("S"):
    with power(P): feed(CB1)
    with power(CB1, ret=N):
        load(LT1)
        load(LT2)
""",
    "a terminal with a return": """\
with PANEL:
    TB = Strip("TB", T=Terminals(2))
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P): feed(TB[1])
    with power(N): feed(TB[2])
    with power(TB[1], ret=TB[2]): load(LT1)
""",
    "a named point": """\
with PANEL:
    PB1 = Pushbutton("PB1", contacts="NO")
    R1 = ControlRelay("R1")
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P), wire(PB1) as X: ...
    with power(X, ret=N): load(R1)
    with power(P, ret=N), wire(R1.contact): load(LT1)
""",
    "a current sensor": """\
class Meter(Device):
    current = Input("I1", "I2")
with PANEL:
    CB1 = Breaker("CB1", poles=1, amps=5)
    CT1 = CurrentTransformer("CT1")
    PM1 = Meter("PM1")
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P, ret=N), wire(CB1, CT1): load(LT1)
    with power(CT1): sense(PM1.current)
""",
    "a motor that two contactors turn": """\
with PANEL:
    CB1 = Breaker("CB1", poles=3, amps=20)
    F, R = Contactor("F", aux="NC"), Contactor("R", aux="NC")
    OL1 = Overload("OL1").spare("trip")
    PB1, PB2 = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NO")
with MACHINE: M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(CB1) as (A, B, C):
        with wire(F): feed(OL1.poles)
    with power(C, B, A), wire(R): feed(OL1.poles)
    with power(OL1.poles): load(M1)
    with power(P, ret=N):
        with wire(PB1, R.aux.nc): load(F)
        with wire(PB2, F.aux.nc): load(R)
""",
    "a star-delta starter": """\
class SixLead(Device):
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings"), "volts": ("volts", "windings")}
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")
with PANEL:
    F1, F2 = Breaker("F1", poles=3, amps=20), Breaker("F2", poles=3, amps=12)
    F3 = Breaker("F3", poles=3)
    KM, KD = Contactor("KM", hp=7.5).spare("coil"), Contactor("KD", hp=7.5).spare("coil")
    KS = Contactor("KS", hp=7.5).spare("coil")
    OL1 = Overload("OL1", amps=(7, 10)).spare("trip")
with MACHINE: M1 = SixLead("M1", hp=10, fla=14, volts="480vac")
with Sheet("S"):
    with power(L1, L2, L3), wire(F1) as (a, b, c): ...
    with power(a, b, c), wire(F2, KM, OL1) as (u1, v1, w1): ...
    with power(b, c, a), wire(F3, KD) as (u2, v2, w2): ...
    with power(u2, v2, w2): feed(KS.poles)
    KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])
    M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})
""",
}
OTHER_VERBS = {"load": ("feed", "sense"), "feed": ("load",), "sense": ("load",)}
VALUES = ("poles", "aux", "contacts", "amps")


def mistakes(text: str) -> Iterator[tuple[str, str]]:
    """Yield a name for each mistake that fits a call of *text*, and *text* with that mistake."""
    lines = text.splitlines(keepends=True)

    def change(at: ast.expr, new: str) -> str:
        assert at.end_col_offset is not None and at.end_lineno == at.lineno
        line = lines[at.lineno - 1]
        made = line[: at.col_offset] + new + line[at.end_col_offset :]
        return "".join([*lines[: at.lineno - 1], made, *lines[at.lineno :]])

    def named() -> Iterator[tuple[str, str]]:
        for call in ast.walk(ast.parse(text)):
            if not isinstance(call, ast.Call):
                continue
            name, args = ast.unparse(call.func), call.args
            code = ast.unparse(call)
            for verb in OTHER_VERBS.get(name, ()):
                yield f"{code} written {verb}()", change(call.func, verb)
            if name in ("load", "sense", "feed", "wire") and not isinstance(args[-1], ast.Call):
                part = ast.unparse(args[-1])
                plain = part.removesuffix(".nc")
                wrong = f"{plain}.nope{part.removeprefix(plain)}"
                yield f"{plain}.nope in {code}", change(args[-1], wrong)
                if name == "wire" and isinstance(args[-1], ast.Name):
                    yield f"{part}.nc in {code}", change(args[-1], f"{part}.nc")
            if name == "power" and len(args) > 1:
                short = ", ".join(map(ast.unparse, args[:-1]))
                yield f"{code} with a line too few", change(call, f"power({short})")
            if name == "power":
                kept = ", ".join(f"{x.arg}={ast.unparse(x.value)}" for x in call.keywords)
                yield f"{code} with no start", change(call, f"power({kept})")
            for keyword in call.keywords:
                if keyword.arg == "ret":
                    yield f"{code} with ret=5", change(keyword.value, "5")
                if keyword.arg in VALUES:
                    yield f"{code} with {keyword.arg}='zz'", change(keyword.value, "'zz'")

    # Two rows can hold one call, such as `power(P, ret=N)`.
    seen: Counter[str] = Counter()
    for name, made in named():
        seen[name] += 1
        yield name if seen[name] == 1 else f"{name}, call {seen[name]}", made


def codes(folder: Path, text: str) -> list[str]:
    """Return the code of each warning and error of *text*, in alphabetical order."""
    _, built = build_all(folder, HEAD + text)
    return sorted(f.code for f in built.findings if f.level != "info")


FOUND = [
    (drawing, name, made) for drawing, text in DRAWINGS.items() for name, made in mistakes(text)
]


def kind(name: str) -> str:
    """Return the kind of the mistake *name*, without the device and the part of its call."""
    for mark in (" written ", ".nope in ", " with "):
        if mark in name:
            before, _, after = name.partition(mark)
            verb = (after if mark == ".nope in " else before).split("(")[0]
            return verb + mark + after.split("(")[0]
    return ".nc"


# The usual run has each drawing and each kind of mistake at least once.
SAMPLE = set(covering([(drawing, kind(name)) for drawing, name, _ in FOUND], long={0}))
# Each mistake that gives several findings, with their codes. A fix takes an entry out, and no
# change adds one.
DOUBLED: dict[tuple[str, str], str] = {
    ("a relay in a socket", "R1.nope in load(R1)"): "unconnected-pin unconnected-pin unknown-part",
    (
        "a relay in a socket",
        "R1.contact.nope in wire(R1.contact)",
    ): "unconnected-pin unconnected-pin unknown-part",
    ("a part that power() starts from", "feed(CB1) written load()"): "not-fed wrong-verb",
    ("a terminal with a return", "power(TB[1], ret=TB[2]) with ret=5"): "bad-item not-started",
    ("a terminal with a return", "load(LT1) written feed()"): "not-started wrong-verb",
    ("a terminal with a return", "load(LT1) written sense()"): "not-started wrong-verb",
    (
        "a motor that two contactors turn",
        "Pushbutton('PB1', contacts='NO') with contacts='zz'",
    ): "contactors-both-on option-value",
    (
        "a motor that two contactors turn",
        "Pushbutton('PB2', contacts='NO') with contacts='zz'",
    ): "contactors-both-on option-value",
    (
        "a motor that two contactors turn",
        "power(L1, L2, L3) with a line too few",
    ): "contact-twice line-count",
    ("a motor that two contactors turn", "CB1.nc in wire(CB1)"): "contact-twice no-nc",
    (
        "a motor that two contactors turn",
        "power(C, B, A) with a line too few",
    ): "contact-twice line-count",
    ("a motor that two contactors turn", "R.nc in wire(R)"): "contact-twice no-nc",
    (
        "a motor that two contactors turn",
        "power(P, ret=N) with ret=5",
    ): "bad-item contactors-both-on",
    ("a motor that two contactors turn", "F.nc in wire(F)"): "contact-twice no-nc",
    (
        "a motor that two contactors turn",
        "R.aux.nope in wire(PB1, R.aux.nc)",
    ): "contactors-both-on unknown-part",
    ("a motor that two contactors turn", "load(F) written feed()"): "contactors-both-on no-default",
    (
        "a motor that two contactors turn",
        "load(F) written sense()",
    ): "contactors-both-on no-default",
    ("a motor that two contactors turn", "F.nope in load(F)"): "contactors-both-on unknown-part",
    (
        "a motor that two contactors turn",
        "F.aux.nope in wire(PB2, F.aux.nc)",
    ): "contactors-both-on unknown-part",
    ("a motor that two contactors turn", "load(R) written feed()"): "contactors-both-on no-default",
    (
        "a motor that two contactors turn",
        "load(R) written sense()",
    ): "contactors-both-on no-default",
    ("a motor that two contactors turn", "R.nope in load(R)"): "contactors-both-on unknown-part",
    (
        "a star-delta starter",
        "Breaker('F3', poles=3) with poles='zz'",
    ): "contactor-hp option-value overload-range protection-current",
    (
        "a star-delta starter",
        "Breaker('F1', poles=3, amps=20) with poles='zz'",
    ): "device-unused option-value",
    (
        "a star-delta starter",
        "Breaker('F2', poles=3, amps=12) with poles='zz'",
    ): "contactor-hp option-value",
    ("a star-delta starter", "F1.nope in wire(F1)"): "device-unused unknown-part",
    ("a star-delta starter", "power(a, b, c) with a line too few"): "contactor-hp line-count",
    ("a star-delta starter", "OL1.nope in wire(F2, KM, OL1)"): "contactor-hp unknown-part",
    ("a star-delta starter", "OL1.nc in wire(F2, KM, OL1)"): "contactor-hp no-nc",
    (
        "a star-delta starter",
        "power(b, c, a) with a line too few",
    ): "contactor-hp line-count overload-range protection-current",
    (
        "a star-delta starter",
        "KD.nope in wire(F3, KD)",
    ): "contactor-hp overload-range protection-current unknown-part",
    (
        "a star-delta starter",
        "KD.nc in wire(F3, KD)",
    ): "contactor-hp no-nc overload-range protection-current",
    (
        "a part that power() starts from",
        "power(CB1, ret=N) with no start",
    ): "not-started power-empty",
    ("a named point", "power(X, ret=N) with no start"): "power-empty unconnected-pin unused-point",
    (
        "a terminal with a return",
        "power(TB[1], ret=TB[2]) with no start",
    ): "not-started not-started power-empty",
    ("a current sensor", "power(CT1) with no start"): "power-empty unconnected-pin unconnected-pin",
    (
        "a motor that two contactors turn",
        "power(L1, L2, L3) with no start",
    ): "contact-twice power-empty",
    (
        "a motor that two contactors turn",
        "power(P, ret=N) with no start",
    ): "contactors-both-on power-empty",
    (
        "a motor that two contactors turn",
        "power(C, B, A) with no start",
    ): "contact-twice power-empty",
    (
        "a motor that two contactors turn",
        "power(OL1.poles) with no start",
    ): "not-started power-empty",
    ("a star-delta starter", "power(a, b, c) with no start"): "contactor-hp power-empty",
    (
        "a star-delta starter",
        "power(b, c, a) with no start",
    ): "contactor-hp overload-range power-empty protection-current",
}


def cases() -> list[object]:
    seen: Counter[tuple[str, str]] = Counter()
    found: list[object] = []
    for drawing, name, made in FOUND:
        pair = (drawing, kind(name))
        seen[pair] += 1
        usual = pair in SAMPLE and seen[pair] == 1 or (drawing, name) in DOUBLED
        marks = () if usual else HYPOTHESIS
        found.append(pytest.param(drawing, name, made, id=f"{drawing}: {name}", marks=marks))
    return found


@pytest.mark.parametrize("drawing", DRAWINGS)
def test_each_drawing_has_no_finding_before_the_mistake(tmp_path: Path, drawing: str) -> None:
    assert codes(tmp_path, DRAWINGS[drawing]) == []


@pytest.mark.parametrize(("drawing", "name", "made"), cases())
def test_a_mistake_gives_one_finding(tmp_path: Path, drawing: str, name: str, made: str) -> None:
    found = codes(tmp_path, made)
    if (drawing, name) in DOUBLED:
        assert found == DOUBLED[drawing, name].split()
        assert len(found) > 1, "the mistake gives one finding now, so take its entry out of DOUBLED"
    else:
        assert len(found) == 1


CONTACTOR = 'with PANEL: C1 = Contactor("C1")'
RELAY = 'with PANEL: R1 = ControlRelay("R1").mount(RelaySocket("S1"))'


@pytest.mark.parametrize(
    ("devices", "row", "still"),
    [
        (f'{CONTACTOR}.spare("poles")', "power(P, ret=N): feed(C1)", []),
        (f'{CONTACTOR}.spare("poles")', "power(P, ret=N): sense(C1)", []),
        # No ret= reaches the return of the coil.
        (f'{CONTACTOR}.spare("poles")', "power(P): feed(C1)", ["C1:A2"]),
        # Three lines can only mean the poles.
        (CONTACTOR, "power(L1, L2, L3): feed(C1)", ["C1:A1", "C1:A2"]),
        # A row in load() or sense() never means the poles.
        (
            CONTACTOR,
            "power(P, ret=N): sense(C1)",
            [
                "C1:1L1",
                "C1:2T1",
                "C1:3L2",
                "C1:4T2",
                "C1:5L3",
                "C1:6T3",
            ],
        ),
        # No row connects the screws of the contact in the socket.
        (RELAY, "power(P, ret=N): feed(R1)", ["S1:13", "S1:14"]),
        # Another row connects the coil, and it has no ret=.
        (RELAY, "power(P): load(R1); feed(R1)", ["S1:13", "S1:14", "S1:A2"]),
    ],
)
def test_a_pin_that_is_open_for_another_reason_keeps_its_finding(
    tmp_path: Path, devices: str, row: str, still: list[str]
) -> None:
    text = f'{HEAD}{devices}\nwith Sheet("S"):\n    with {row}\n'
    _, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings].count("no-default") == 1
    pins = [f.message.split(" ")[0] for f in built.findings if f.code == "unconnected-pin"]
    assert sorted(pins) == still


@pytest.mark.parametrize(
    ("devices", "row"),
    [
        (f'{RELAY}.spare("contact")', "power(ret=N): load(R1)"),
        (f'{RELAY}.spare("contact")', "power(5, ret=N): load(R1)"),
        (f'{RELAY}.spare("contact")', "power(P, ret=5): load(R1)"),
        ('with PANEL: TB = Strip("TB", T=Terminals(3))', "power(): feed((TB[1], TB[1], TB[2]))"),
        ('with PANEL: LT1 = PilotLight("LT1")', "power(ret=N), wire(()): load(LT1)"),
    ],
)
def test_a_power_with_a_mistake_is_the_only_error_of_its_row(
    tmp_path: Path, devices: str, row: str
) -> None:
    text = f'{HEAD}{devices}\nwith Sheet("S"):\n    with {row}\n'
    _, built = build_all(tmp_path, text)
    (only,) = [f for f in built.findings if f.level == "error"]
    assert only.code == ("bad-item" if "5" in row else "power-empty")


def test_a_row_that_means_the_contact_hides_the_open_coil_until_it_says_so(tmp_path: Path) -> None:
    text = f'{HEAD}{CONTACTOR.replace("Contactor", "ControlRelay")}; LT1 = PilotLight("LT1")\n' + (
        'with Sheet("S"):\n'
        "    with power(P, ret=N): feed(C1)\n    with power(C1.contact, ret=N): load(LT1)\n"
    )
    _, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings if f.level != "info"] == ["no-default"]
    _, built = build_all(tmp_path, text.replace("feed(C1)", "feed(C1.contact)"))
    pins = [f.message.split(" ")[0] for f in built.findings if f.code == "unconnected-pin"]
    assert pins == ["C1:A1", "C1:A2"]


# The mistakes whose hint gives the verb or the name that the row needs. For `C1.nope`, the hint
# lists the parts of C1 in words.
TYPED = [
    pytest.param(made, id=f"{drawing}: {name}")
    for drawing, name, made in FOUND
    if " written " in name or re.match(r".*[.\]].*\.nope in ", name)
]


@pytest.mark.parametrize("made", TYPED)
def test_the_code_of_the_hint_leaves_no_finding(tmp_path: Path, made: str) -> None:
    text = HEAD + made
    path = tmp_path / "panel.py"
    first = next(
        f for f in build(path, text) if f.code in ("no-default", "wrong-verb", "unknown-part")
    )
    assert codes_of(first), first.hint

    def clean(pasted: str) -> bool:
        try:
            return all(f.level == "info" for f in build(path, pasted))
        except Exception:  # the code is at a place where it doesn't fit
            return False

    assert any(clean(pasted) for pasted in dict.fromkeys(ways(text, first))), first.hint


def test_a_closed_contact_has_no_open_side_to_write(tmp_path: Path) -> None:
    text = (
        f'{HEAD}with PANEL: PB1, LT1 = Pushbutton("PB1", contacts="NC"), PilotLight("LT1")\n'
        'with Sheet("S"):\n    with power(P, ret=N), wire(PB1.contact.no): load(LT1)\n'
    )
    (found,) = [f for f in build(tmp_path / "panel.py", text) if f.code == "unknown-part"]
    assert found.hint == "PB1.contact has no normally open side; use a contact with an NO side"
    assert codes_of(found) == []


EACH_NC = "write .nc on each contact that is normally closed, such as Or(PB1.nc, PB2.nc)"


@pytest.mark.parametrize(
    ("row", "label", "hint"),
    [
        (
            "wire(Or(PB1.nc, LS2.no).no): load(R1)",
            "a group of contacts has no part 'no'",
            "leave out .no",
        ),
        (
            "wire(And(PB1.nc, LS2.no).no): load(R1)",
            "a group of contacts has no part 'no'",
            "leave out .no",
        ),
        ("wire(Or(PB1.nc, LS2.no).nc): load(R1)", "a group of contacts has no part 'nc'", EACH_NC),
        (
            "wire(PB1.nc, LS2.no): sense(PLC1.x.no)",
            "PLC1.x has no part 'no'",
            "name one of its parts: PLC1.x[1] to PLC1.x[8]",
        ),
        (
            "wire(PB1.nc, LS2.no, TB.A.no): load(R1)",
            "TB.A is a terminal, not a contact",
            "remove .no and write TB.A",
        ),
        (
            "wire(TB[1, 2].no, PB1.nc, LS2.no): load(R1)",
            "a list of terminals or cores has no part 'no'",
            "leave out .no",
        ),
        (
            'wire(TB["1..2"].no, PB1.nc, LS2.no): load(R1)',
            "a list of terminals or cores has no part 'no'",
            "leave out .no",
        ),
    ],
)
def test_a_dot_too_many_is_one_finding(tmp_path: Path, row: str, label: str, hint: str) -> None:
    """The run goes on after a dot on something that has no parts, and nothing else is reported."""
    spare = '"contact"' if "load(R1)" in row else '"coil", "contact"'
    text = (
        f'{HEAD}with MACHINE:\n    PB1 = Pushbutton("PB1", contacts="NC")\n    LS2 = LimitSwitch("LS2")\n'
        f'with PANEL:\n    R1 = ControlRelay("R1").spare({spare})\n    TB = Strip("TB", A=Bank(4))\n'
        '    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare()\n'
        f'with Sheet("S", show=[PLC1]):\n    with power(P, ret=N), {row}\n'
    )
    found = [f for f in build(tmp_path / "panel.py", text) if f.level != "info"]
    code = "nc-point" if "is a terminal" in label else "unknown-part"
    assert [(f.code, f.message, f.hint) for f in found] == [(code, label, hint)]


def test_a_dot_after_an_index_that_two_contacts_have(tmp_path: Path) -> None:
    text = (
        f"{HEAD}with PANEL:\n"
        '    C1 = Contactor("C1", aux={"13..14": "NO", "23..24": "NO", "31..32": "NC", "41..42": "NC", '
        '"83..84": "NO"}).mount(AuxBlock(aux="NO NC"))\n    R1 = ControlRelay("R1")\n'
        'with Sheet("S"):\n    with power(P, ret=N), wire(C1.aux[5].no): load(R1)\n'
    )
    (found,) = [f for f in build(tmp_path / "panel.py", text) if f.code == "unknown-part"]
    assert found.message == "C1.aux[5] has no part 'no'"
    assert '"83..84"' in found.hint and '"53..54"' in found.hint


def test_a_closed_side_that_a_pole_does_not_have(tmp_path: Path) -> None:
    text = (
        f'{HEAD}with PANEL: C1 = Contactor("C1").spare("coil")\nwith MACHINE: M1 = Motor("M1").pin(Earth, PE)\n'
        'with Sheet("S"):\n    with power(L1, L2, L3), wire(C1.poles.nc): load(M1)\n'
    )
    found = [f for f in build(tmp_path / "panel.py", text) if f.level != "info"]
    assert [(f.code, f.hint) for f in found] == [("no-nc", "remove .nc and write C1.poles")]


def test_each_doubled_mistake_is_a_case() -> None:
    assert DOUBLED.keys() <= {(drawing, name) for drawing, name, _ in FOUND}
