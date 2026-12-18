"""Part classes of strip items: wires from the part's rating, and jumper bars in the BOM (#232)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text, found

import ferrule
from ferrule.bars import Bar, bars
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.declare import TerminalPart, Terminals
from ferrule.hardware.automationdirect import KN_T12

# A part of one wire on each terminal, as a drawing's own module would state it.
ONE_WIRE = (
    "class ONE(Terminals):\n"
    '    part = "ONE-1"\n'
    '    maker = "Shop"\n'
    "    wires = 1\n"
    '    jumpers = {2: "ONE-2J", 5: "ONE-5J"}\n'
)


def drawing(items: str, n: int, classes: str = "", land: str = "TB[1]") -> str:
    """Return a drawing with the strip TB of *items* on line 12, and *n* loads on *land*.

    One wire from P feeds *land*, so *land* has n + 1 wires.
    """
    relays = "".join(
        f'    R{i} = ControlRelay("R{i}").pin(Return, N).spare("contact")\n'
        for i in range(1, n + 1)
    )
    rows = "".join(f"    load(R{i})\n" for i in range(1, n + 1))
    head = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import KN_T12\n"
    )
    # The class body has five lines, so the strip is on line 12 with or without it.
    body = classes or "\n" * 5
    return (
        f"{head}{body}"
        'MAIN = Location("Main")\n'
        f'P, N = Rail("P"), Rail("N")\nwith MAIN:\n    TB = Strip("TB", {items})\n{relays}'
        f'with Sheet("S"):\n    with power(P): feed({land})\n    with power({land}):\n'
        + "".join(f"    {row}\n" for row in rows.splitlines())
    )


def build(tmp_path: Path, text: str) -> tuple[Path, BuiltProject]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.build(ferrule.record(path))


def test_the_kn_t12_states_its_sheet() -> None:
    # Page tTBL-3 of https://cdn.automationdirect.com/static/specs/konnectsinglereva.pdf, and
    # the jumper chart on page tTBL-73.
    rated = KN_T12._rated
    assert rated is not None
    assert (rated.part, rated.maker, rated.generic) == ("KN-T12", "AutomationDirect", "Terminals")
    assert (rated.wires, rated.levels, rated.kind, rated.amps) == (2, 1, "plain", 20.0)
    assert rated.jumpers == ((2, "KN-2J12"), (3, "KN-3J12"), (4, "KN-4J12"), (10, "KN-10J12"))
    assert rated.part_class == "ferrule.hardware.automationdirect.KN_T12"


def test_a_terminal_with_no_part_accepts_two(tmp_path: Path) -> None:
    path, built = build(tmp_path, drawing("T=Terminals(4)", 2))
    finding = found(built.findings, "terminal-full", path, 16)
    assert finding.level == "warning"
    assert finding.problem == "TB:1 has 3 wires, and the terminal accepts 2."
    assert finding.hint == (
        "one wire per clamp is shop practice: join two wires in a twin ferrule, or jumper to "
        "the next terminal. Or land a wire on another terminal, use a Bank for this point, or "
        "write wires=3 in its Terminals(...) if the part accepts that many"
    )
    assert built.errors == []


def test_wires_written_on_a_terminal_with_no_part(tmp_path: Path) -> None:
    _, built = build(tmp_path, drawing("T=Terminals(4, wires=3)", 2))
    assert built.findings == []


def test_a_terminal_takes_its_wires_from_its_part(tmp_path: Path) -> None:
    _, built = build(tmp_path, drawing("T=Terminals(KN_T12(4))", 1))
    assert built.findings == []
    path, built = build(tmp_path, drawing("T=Terminals(ONE(4))", 1, ONE_WIRE))
    (finding,) = built.findings
    assert (finding.code, finding.level) == ("terminal-full", "warning")
    assert finding.problem == "TB:1 has 2 wires, and the terminal accepts 1."
    assert "use a part whose terminals accept 2" in finding.hint
    assert "twin ferrule" in finding.hint


def test_a_bank_takes_its_wires_from_its_part(tmp_path: Path) -> None:
    text = drawing('A=Bank(ONE([3]))', 1, ONE_WIRE, land="TB[3]")
    _, built = build(tmp_path, text)
    (finding,) = built.findings
    assert (finding.code, finding.level) == ("terminal-full", "warning")
    assert finding.problem == "TB:3 has 2 wires, and it has room for 1 wire."
    assert "add terminals to TB.A, or use a part whose terminals accept 2" in finding.hint


def test_wires_written_on_a_part_replace_its_rating_with_a_warning(tmp_path: Path) -> None:
    path, built = build(tmp_path, drawing("T=Terminals(ONE(4), wires=2)", 1, ONE_WIRE))
    finding = found(built.findings, "rating-differs", path, 12)
    assert finding.level == "warning"
    assert caret_text(finding) == "wires=2"
    assert finding.frames[0].label == "wires=2, but ONE states 1"
    # The second frame points at the class's own line.
    assert finding.frames[1].where.line == 7
    # The terminal accepts the two wires that the drawing writes.
    assert [f.code for f in built.findings] == ["rating-differs"]


def test_wires_on_the_item_inside_a_bank_is_a_mistake(tmp_path: Path) -> None:
    # A bank's wires= has one place, the Bank (#232).
    items = 'A=Bank(KN_T12(4, wires=3), wires=4)'
    path, built = build(tmp_path, drawing(items, 1, land="TB.A"))
    finding = found(built.findings, "strip-item", path, 12)
    assert finding.level == "error"
    assert caret_text(finding) == "wires=3"
    assert finding.frames[0].label == "wires=3 on the item inside the Bank"
    assert finding.hint == 'write it on the Bank: Bank("A", KN_T12(...), wires=3)'
    # The Bank's own wires=4 still differs from the part's rating.
    assert sorted(f.code for f in built.findings) == ["rating-differs", "strip-item"]


def test_a_plain_terminals_inside_a_bank_is_a_mistake(tmp_path: Path) -> None:
    # Bank("A", Terminals(4)) is Bank("A", 4) written another way (#232).
    path, built = build(tmp_path, drawing('A=Bank(Terminals(4))', 1, land="TB.A"))
    finding = found(built.findings, "strip-item", path, 12)
    assert caret_text(finding) == "Terminals"
    assert finding.frames[0].label == "T=Terminals(...) inside a Bank states no part"
    assert finding.hint == ('write Bank("A", 4), or put a part class of terminals inside the Bank')
    assert [f.code for f in built.findings] == ["strip-item"]


def col_of(items: str, text: str, nth: int = 0) -> int:
    """Return the 1-based column of the *nth* copy of *text* on the strip line of `drawing`."""
    line = f'    TB = Strip("TB", {items})'
    at = -1
    for _ in range(nth + 1):
        at = line.index(text, at + 1)
    return at + 1


def test_a_finding_about_an_item_points_at_that_item(tmp_path: Path) -> None:
    # Another item writes wires= first, and the caret still marks the item that the label names.
    items = "T=Terminals(2, wires=4), T2=Terminals(KN_T12(4), wires=3)"
    path, built = build(tmp_path, drawing(items, 1))
    finding = found(built.findings, "rating-differs", path, 12)
    assert caret_text(finding) == "wires=3"
    assert finding.frames[0].where.col == col_of(items, "wires=3")


def test_the_findings_of_a_bank_and_its_inner_item_point_at_each(tmp_path: Path) -> None:
    items = 'A=Bank(KN_T12(4, wires=3), wires=4)'
    path, built = build(tmp_path, drawing(items, 1, land="TB.A"))
    differs = found(built.findings, "rating-differs", path, 12)
    assert (caret_text(differs), differs.frames[0].where.col) == (
        "wires=4",
        col_of(items, "wires=4"),
    )
    inner = found(built.findings, "strip-item", path, 12)
    assert (caret_text(inner), inner.frames[0].where.col) == ("wires=3", col_of(items, "wires=3"))


def test_two_fuse_items_give_a_finding_each(tmp_path: Path) -> None:
    fuse = ONE_WIRE.replace("    wires = 1\n", '    kind = "fuse"\n')
    items = "T=Terminals(ONE(2)), T2=Terminals(ONE(3))"
    _, built = build(tmp_path, drawing(items, 1, fuse))
    kinds = [f for f in built.findings if f.code == "strip-kind"]
    assert [f.frames[0].where.col for f in kinds] == [col_of(items, "ONE"), col_of(items, "ONE", 1)]


def test_a_variable_wires_is_marked_where_it_is_written(tmp_path: Path) -> None:
    # The caret is the keyword in the item's own call, not a copy of its value in a later item.
    items = "T=Terminals(KN_T12(4), wires=W), T2=Terminals(KN_T12(2), wires=3)"
    path, built = build(tmp_path, drawing(items, 1, "W = 3\n\n\n\n\n"))
    differs = [f for f in built.findings if f.code == "rating-differs"]
    assert [(caret_text(f), f.frames[0].where.col) for f in differs] == [
        ("wires=W", col_of(items, "wires=W")),
        ("wires=3", col_of(items, "wires=3")),
    ]


def test_a_bank_in_a_variable_is_marked_where_the_list_names_it(tmp_path: Path) -> None:
    # The item has no call to mark, so the caret is the item, never a later item of its class.
    fuse = (
        ONE_WIRE.replace("    wires = 1\n", '    kind = "fuse"\n') + 'P_BANK = Bank("P", ONE(3))\n'
    )
    items = "P_BANK, ONE(2)"
    path, built = build(tmp_path, drawing(items, 1, fuse))
    kinds = [f for f in built.findings if f.code == "strip-kind"]
    assert [(caret_text(f), f.frames[0].where.col) for f in kinds] == [
        ("P_BANK", col_of(items, "P_BANK")),
        ("ONE", col_of(items, "ONE")),
    ]
    assert {f.frames[0].where.line for f in kinds} == {13}


def test_wires_written_with_spaces_is_marked_in_its_item(tmp_path: Path) -> None:
    items = "T=Terminals(KN_T12(4, wires = 3)), T2=Terminals(2, wires=3)"
    path, built = build(tmp_path, drawing(items, 1))
    (differs,) = [f for f in built.findings if f.code == "rating-differs"]
    assert (caret_text(differs), differs.frames[0].where.col) == (
        "wires = 3",
        col_of(items, "wires = 3"),
    )


def test_a_list_that_unpacks_another_marks_the_strip(tmp_path: Path) -> None:
    # The elements of a list with * don't line up with its items, so the caret is the strip.
    items = "*NONE, KN_T12(4, wires=3), *TWO"
    head = "NONE = []\nTWO = [Terminals(2), Terminals(2)]\n\n\n\n"
    path, built = build(tmp_path, drawing(items, 1, head))
    differs = found(built.findings, "rating-differs", path, 12)
    assert caret_text(differs) == f'Strip("TB", {items})'
    assert differs.frames[0].label == "item 1 (TB:1-4): wires=3, but KN_T12 states 2"


def test_items_that_a_strip_class_lists_are_marked_in_the_class(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\nfrom ferrule.hardware.automationdirect import KN_T12\n"
        "class TBX(Strip):\n"
        "    items = [KN_T12(4, wires=3), KN_T12(2, wires=3)]\n"
        'MAIN = Location("Main")\nwith MAIN:\n    TB = TBX("TB")\n'
    )
    path, built = build(tmp_path, text)
    differs = [f for f in built.findings if f.code == "rating-differs"]
    line = "    items = [KN_T12(4, wires=3), KN_T12(2, wires=3)]"
    first = line.index("wires=3") + 1
    assert [(f.frames[0].where.line, f.frames[0].where.col) for f in differs] == [
        (4, first),
        (4, line.index("wires=3", first) + 1),
    ]
    assert {caret_text(f) for f in differs} == {"wires=3"}


def test_items_of_a_list_the_build_cant_read_are_named_in_the_label(tmp_path: Path) -> None:
    # The caret can only mark the strip, so the label names each item, and none merge.
    fuse = ONE_WIRE.replace("    wires = 1\n", '    kind = "fuse"\n')
    items = 'P=Bank(ONE(2))] + [KN_T12(n, wires=3) for n in (2, 3)] + [ONE(1)'
    path, built = build(tmp_path, drawing(items, 1, fuse))
    labels = sorted(f.frames[0].label for f in built.findings if f.level == "warning")
    assert labels == [
        "item 1 (TB.P): ONE is a fuse terminal, and the build treats it as a plain one",
        "item 2 (TB:3-4): wires=3, but KN_T12 states 2",
        "item 3 (TB:5-7): wires=3, but KN_T12 states 2",
        "item 4 (TB:8): ONE is a fuse terminal, and the build treats it as a plain one",
    ]


def test_a_bank_names_the_bars_of_its_size(tmp_path: Path) -> None:
    items = 'A=Bank(KN_T12(10)), B=Bank(KN_T12(3)), C=Bank(KN_T12(3)), T=Terminals(KN_T12(2))'
    _, built = build(tmp_path, drawing(items, 1, land="TB.A"))
    assert built.findings == []
    lines = [line for line in bom(built) if line[1] != "ControlRelay"]
    assert lines == [
        (
            "KN-T12",
            "Terminals",
            "AutomationDirect",
            "Single-level screw connection terminal block, 26-12 AWG, 5 mm wide",
            "18",
            "TB",
        ),
        (
            "KN-10J12",
            "Jumper bar",
            "AutomationDirect",
            "10-pole jumper bar",
            "1",
            "TB:A",
        ),
        (
            "KN-3J12",
            "Jumper bar",
            "AutomationDirect",
            "3-pole jumper bar",
            "2",
            "TB:B, TB:C",
        ),
    ]


def test_bars_cover_the_whole_bank(tmp_path: Path) -> None:
    # One wire lands on the bank of 7, and the BOM still sizes the bar from all 7 terminals.
    path, built = build(tmp_path, drawing('A=Bank(KN_T12(7))', 1, land="TB.A"))
    assert [(b.bank, b.part, b.poles, b.joins) for b in built.strips[0].bars] == [
        ("A", "KN-10J12", 10, 7)
    ]
    finding = found(built.findings, "bar-cut", path, 12)
    assert finding.level == "warning"
    assert caret_text(finding) == '"A"'
    assert finding.problem == (
        "TB:A has 7 terminals. The BOM lists a 10-pole KN-10J12, cut to join 7."
    )
    assert finding.hint == (
        "cut the bar, or give the bank a size that the bars of KN-T12 fit: 2, 3, 4, 10 poles"
    )
    assert [line[0] for line in bom(built) if line[1] == "Jumper bar"] == ["KN-10J12"]


def test_a_bank_with_no_part_keeps_a_line_with_no_part(tmp_path: Path) -> None:
    _, built = build(tmp_path, drawing('A=Bank(4)', 1, land="TB.A"))
    assert built.strips[0].bars == ()
    lines = [line for line in bom(built) if line[1] != "ControlRelay"]
    assert lines == [("", "Strip", "", "", "4", "TB"), ("", "Jumper bars", "", "", "1", "TB:A")]


@pytest.mark.parametrize(
    ("terminals", "found_bars"),
    [
        (1, []),
        (2, [Bar("J2", 2, 2)]),
        (4, [Bar("J5", 5, 4)]),
        (5, [Bar("J5", 5, 5)]),
        # Each bar after the first starts on the last terminal of the bar before it.
        (9, [Bar("J5", 5, 5), Bar("J5", 5, 5)]),
        (10, [Bar("J5", 5, 5), Bar("J5", 5, 5), Bar("J2", 2, 2)]),
        (11, [Bar("J5", 5, 5), Bar("J5", 5, 5), Bar("J5", 5, 3)]),
    ],
)
def test_bars_of_a_bank(terminals: int, found_bars: list[Bar]) -> None:
    assert bars(terminals, ((2, "J2"), (5, "J5"))) == found_bars


def test_a_part_with_no_bars_names_none() -> None:
    assert bars(10, ()) == []


def test_a_fuse_terminal_is_drawn_as_a_plain_one(tmp_path: Path) -> None:
    fuse = ONE_WIRE.replace("    wires = 1\n", '    kind = "fuse"\n')
    path, built = build(tmp_path, drawing("T=Terminals(ONE(4))", 1, fuse))
    finding = found(built.findings, "strip-kind", path, 12)
    assert finding.level == "warning"
    assert (
        finding.frames[0].label == "ONE is a fuse terminal, and the build treats it as a plain one"
    )
    assert built.errors == []


@pytest.mark.parametrize(
    "items",
    [
        'P=Bank(KN_T12(X.nope))',
        'P=Bank(X.nope)',
        "T=Terminals(KN_T12(4), wires=X.nope)",
        "Bank(X.nope, 4)",
        "Bank(X.nope, KN_T12(4))",
    ],
)
def test_a_stand_in_in_a_strip_item_gives_one_finding(tmp_path: Path, items: str) -> None:
    # The unknown name is the one finding, and the strip is left out with nothing more (#230).
    other = 'OTHER = Location("Other")\nwith OTHER:\n    X = Strip("X", T=Terminals(2))\n\n\n'
    _, built = build(tmp_path, drawing(items, 1, other))
    assert [f.code for f in built.findings if f.level != "info"] == ["unknown-part"]


@pytest.mark.parametrize(
    ("stated", "listed"),
    [('P=Bank(KN_T12(4))', 'P=Bank(4)'), ("T=Terminals(4)", 'P=Bank(KN_T12(4))')],
)
def test_a_bank_of_a_part_counts_its_terminals(tmp_path: Path, stated: str, listed: str) -> None:
    # A strip part class and its declaration count the terminals in a bank of a part.
    text = (
        "from ferrule import *\nfrom ferrule.hardware.automationdirect import KN_T12\n"
        f'class TBX(Strip):\n    part = "TBX-1"\n    items = [{stated}]\n'
        f'MAIN = Location("Main")\nwith MAIN:\n    TB = TBX("TB", [{listed}])\n'
    )
    _, built = build(tmp_path, text)
    assert [f.message for f in built.findings if f.code == "strip-item"] == []


def test_two_terminal_classes_with_one_part_number_warn(tmp_path: Path) -> None:
    # #210: one part number names one part, so one class describes it.
    classes = (
        'class A1(Terminals):\n    part = "X-1"\n    wires = 1\n'
        'class A2(Terminals):\n    part = "X-1"\n'
    )
    path, built = build(tmp_path, drawing("A1(2), A2(2)", 1, classes))
    (found,) = [f for f in built.findings if f.code == "part-twice"]
    assert found.level == "warning"
    assert [(f.where.line, f.label) for f in found.frames] == [
        (5, "A1 states part number X-1"),
        (8, "A2 states part number X-1"),
    ]
    assert [caret_text(found, n) for n in range(2)] == ["part", "part"]


def test_a_device_class_and_a_terminal_class_with_one_part_number_warn(tmp_path: Path) -> None:
    # A terminal class can't be a subclass of a relay's class, so the hint asks for two numbers.
    classes = (
        'class Z(Terminals):\n    part = "CR-9"\nclass CR9(ControlRelay):\n    part = "CR-9"\n\n'
    )
    text = drawing("Z(2)", 1, classes).replace('R1 = ControlRelay("R1")', 'R1 = CR9("R1")')
    _, built = build(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "part-twice"]
    assert found.hint == "give each of CR9 and Z its own part number, from the part's sheet"


def test_two_cable_classes_with_one_part_number_warn(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\n"
        'class C1(Cable):\n    part = "C-1"\n    cores = 2\n'
        'class C2(Cable):\n    part = "C-1"\n    cores = 3\n'
        'A, B = Location("A"), Location("B")\nW1, W2 = C1("W1"), C2("W2")\n'
    )
    _, built = build(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "part-twice"]
    assert [(f.where.line, f.label) for f in found.frames] == [
        (3, "C1 states part number C-1"),
        (6, "C2 states part number C-1"),
    ]


def test_a_variant_with_its_own_part_number_states_its_own_ratings() -> None:
    class KN_T12X(KN_T12):
        part = "KN-T12X"

    rated = KN_T12X._rated
    assert isinstance(rated, TerminalPart)
    assert (rated.part, rated.maker, rated.catalog) == ("KN-T12X", "AutomationDirect", None)
    assert (rated.wires, rated.amps, rated.jumpers) == (None, None, ())


def test_a_subclass_that_keeps_the_part_keeps_its_ratings() -> None:
    class Grey(KN_T12):
        pass

    assert Grey._rated is KN_T12._rated


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("wires = 4", "the class states no part number"),
        ('part = "X"\n    wires = 0', "0 is not a whole number above 0"),
        ('part = "X"\n    levels = 1.5', "1.5 is not a whole number above 0"),
        ('part = "X"\n    kind = "relay"', "'relay' is not a kind of terminal"),
        ('part = "X"\n    amps = -1', "-1 is not a number of amps above 0"),
        ('part = "X"\n    jumpers = [2, 3]', "write a dict from the number of poles"),
        ('part = "X"\n    jumpers = {1: "J1"}', "1 is not a number of poles"),
        ('part = "X"\n    jumpers = {2: ""}', "the 2-pole bar needs its part number"),
        ('part = "X"\n    wires: int = 2', "with no annotation"),
        ('part = ""', "the text is blank"),
    ],
)
def test_a_wrong_rating_stops_the_class_statement(body: str, message: str) -> None:
    namespace = {"Terminals": Terminals}
    with pytest.raises(TypeError, match=message):
        exec(f"class X(Terminals):\n    {body}\n", namespace)


def test_a_subclass_that_keeps_the_part_states_no_rating() -> None:
    with pytest.raises(TypeError, match="keeps the part number KN-T12"):

        class Grey(KN_T12):
            wires = 4
