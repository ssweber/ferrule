"""A range of indexed parts, such as `.unused("ch[1..4]")`, in `.pin()` and `.unused()` (#222)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_text, caret_text
from test_ret import CARD, JUMPERED, panel

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import UnknownName

LISTED = '.unused("ch[1]", "ch[2]", "ch[3]", "ch[4]")'
# The parts of an RS4N-DE as the hint of `unknown-pin` lists them.
PARTS = "suppressor[1..4], coil[1..4], ch[1..4]"


def wires(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return each wire of *built* as its two ends and its number."""
    return [(str(w.start), str(w.end), w.number or "") for w in built.wires]


def findings(built: BuiltProject) -> list[tuple[str, int, str]]:
    """Return each finding of *built* as its code, its line and its message."""
    return [(f.code, f.where.line, f.message) for f in built.findings]


def refusal(tmp_path: Path, key: str) -> UnknownName:
    """Return the stop that `.unused(key)` on an RS4N-DE raises."""
    path = tmp_path / "panel.py"
    path.write_text(panel(CARD + f'K = RS4N_DE("K").unused({key})', "pass"), encoding="utf-8")
    with pytest.raises(UnknownName) as caught:
        ferrule.record(path)
    return caught.value


def test_unused_with_a_range_of_parts_is_listing_each_part(tmp_path: Path) -> None:
    assert LISTED in JUMPERED
    _, listed = build_text(tmp_path, JUMPERED, "listed.py")
    path, ranged = build_text(tmp_path, JUMPERED.replace(LISTED, '.unused("ch[1..4]")'), "range.py")
    decls = [(d.device.tag, d.pins) for d in ferrule.record(path).unused_decls if d.pins]
    assert decls == [("K", ("13", "9", "14", "10", "15", "11", "16", "12"))]
    assert wires(ranged) == wires(listed)
    assert findings(ranged) == findings(listed)


def test_pin_with_a_range_of_parts_is_listing_each_part(tmp_path: Path) -> None:
    ranged_text = JUMPERED.replace(LISTED, '.pin("ch[1..2]", N1).unused("ch[3..4]")')
    listed_text = JUMPERED.replace(LISTED, '.pin(("ch[1]", "ch[2]"), N1).unused("ch[3]", "ch[4]")')
    path, ranged = build_text(tmp_path, ranged_text, "range.py")
    _, listed = build_text(tmp_path, listed_text, "listed.py")
    decls = [(d.device.tag, d.pins) for d in ferrule.record(path).pin_decls if d.what != '"1..4"']
    assert decls == [("K", ("13", "9", "14", "10"))]
    assert wires(ranged) == wires(listed)
    assert findings(ranged) == findings(listed)


@pytest.mark.parametrize(
    ("key", "message", "hint"),
    [
        ('"ch[1..9]"', "RS4N_DE has no part ch[5]", f"use a part ({PARTS})"),
        ('"coil[0..2]"', "RS4N_DE has no part coil[0]", f"use a part ({PARTS})"),
        (
            '"ch[4..1]"',
            '"ch[4..1]" counts down',
            f'write the low end first, "ch[1..4]", or use a part ({PARTS})',
        ),
        (
            '"ch[9..1]"',
            '"ch[9..1]" counts down',
            f'write the low end first, "ch[1..9]", or use a part ({PARTS})',
        ),
    ],
    ids=["past the last part", "before the first part", "counts down", "counts down past"],
)
def test_a_bad_range_of_parts_is_unknown_pin_on_the_key(
    tmp_path: Path, key: str, message: str, hint: str
) -> None:
    finding = refusal(tmp_path, key).finding
    assert (finding.code, finding.where.line) == ("unknown-pin", 7)
    assert caret_text(finding) == key
    assert (finding.message, finding.hint) == (message, hint)


def test_a_range_across_the_brackets_is_an_unknown_name(tmp_path: Path) -> None:
    finding = refusal(tmp_path, '"ch[1]..ch[4]"').finding
    assert (finding.code, caret_text(finding)) == ("unknown-pin", '"ch[1]..ch[4]"')
    assert finding.message == "RS4N_DE has no pin or part 'ch[1]..ch[4]'"


def test_the_parts_that_a_refusal_lists_are_accepted(tmp_path: Path) -> None:
    hint = refusal(tmp_path, '"zz"').finding.hint
    found = re.search(r"or a part \((.*)\)$", hint)
    assert found is not None, hint
    parts = found[1].split(", ")
    assert parts == PARTS.split(", ")
    keys = ", ".join(f'"{part}"' for part in parts)
    _, built = build_text(tmp_path, panel(CARD + f'K = RS4N_DE("K").unused({keys})', "pass"))
    assert not [f for f in built.findings if f.code.startswith("unknown")]


def test_an_unknown_part_lists_the_parts_as_a_row_writes_them(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(panel(CARD + 'K = RS4N_DE("K")\nK.foo', "pass"), encoding="utf-8")
    with pytest.raises(UnknownName) as caught:
        ferrule.record(path)
    # A family of four parts lists each one, as `family_text()` does.
    assert caught.value.finding.hint == (
        "use one of its parts: suppressor[1], suppressor[2], suppressor[3], suppressor[4], "
        "coil[1], coil[2], coil[3], coil[4], ch[1], ch[2], ch[3], ch[4]"
    )
