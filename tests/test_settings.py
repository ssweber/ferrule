"""Every field of the style works from ferrule.toml, through `ferrule.settings`."""

from __future__ import annotations

import random
import re
import tomllib
import types
from collections.abc import Iterator
from dataclasses import dataclass, fields, is_dataclass, replace
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import pytest
from ways import WAYS, reading

import ferrule
from ferrule import symbols
from ferrule.config import Preset, preset
from ferrule.findings import Finding
from ferrule.flow import FLOWS, UPRIGHT, Flow
from ferrule.grid.page import draw, package
from ferrule.settings import COUNTS, LONGEST, SIZES, _changed, _fields, _value
from ferrule.style import (
    PAPERS,
    PRESETS,
    WORKED_OUT,
    Look,
    Paper,
    Pen,
    Style,
    TextLevel,
    Type,
    looked,
)
from ferrule.svg import svg
from ferrule.tomlkeys import KeyPath, keys

EXAMPLES = Path(__file__).parent.parent / "examples"
TUMBLER = EXAMPLES / "tumbler" / "tumbler.py"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    return tmp_path


def read(folder: Path, text: str, name: str = "ferrule.toml") -> Preset:
    """Return what `preset()` reads from *text* in a file beside the drawing."""
    (folder / name).write_text(text, encoding="utf-8")
    return preset(folder / "panel.py")


def under(found: Finding) -> str:
    """Return the text under the caret of *found*."""
    (frame,) = found.frames
    assert frame.caret is not None
    line, col, length = frame.caret
    return frame.lines[line][col : col + length]


# ── Every field ───────────────────────────────────────────────────────


def every_field(node: Any, above: KeyPath = ()) -> Iterator[tuple[KeyPath, Any, object]]:
    """Yield the path, the type and the value of each field of *node* and of the dataclasses in it.

    The fields that only `looked()` sets are left out.
    """
    hints = get_type_hints(type(node))
    for each in fields(node):
        if not above and each.name in WORKED_OUT:
            continue
        value = getattr(node, each.name)
        if is_dataclass(value) and not isinstance(value, Flow | Paper):
            yield from every_field(value, (*above, each.name))
        else:
            yield (*above, each.name), hints[each.name], value


def others(kind: Any, value: object) -> list[object]:
    """Return values of type *kind* that differ from *value*: each choice of a Literal, or else one value."""
    if get_origin(kind) in (Union, types.UnionType):
        return [each for part in get_args(kind) for each in others(part, value)]
    if get_origin(kind) is Literal:
        return [each for each in get_args(kind) if each != value]
    if kind is types.NoneType:
        return [] if value is None else [None]
    if kind is float and isinstance(value, str):
        return [3.5]
    match value:
        case None:
            return [3]
        case bool():
            return [not value]
        case int():
            return [value + 1]
        case float():
            return [value * 1.25]
        case str():
            return [value + "L"]
        case tuple():
            return [tuple(each + 0.5 for each in value)]
        case Flow():
            return [each for each in FLOWS.values() if each != value]
        case Paper():
            return [each for each in PAPERS.values() if each != value]
    raise AssertionError(f"say which other value a {kind} can have")


def written(value: object) -> str:
    """Return *value* as TOML."""
    match value:
        case None:
            return '"none"'
        case bool():
            return str(value).lower()
        case str():
            return f'"{value}"'
        case tuple():
            return f"[{', '.join(map(str, value))}]"
        case Flow():
            return next(f'"{name}"' for name, each in FLOWS.items() if each == value)
        case Paper():
            return next(f'"{name}"' for name, each in PAPERS.items() if each == value)
        case _:
            return str(value)


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_every_field_of_the_style_can_be_set_from_the_file(folder: Path, name: str) -> None:
    """The walk reads the fields of `Style`, so it covers a field that is added later."""
    count = 0
    for path, kind, old in every_field(PRESETS[name]):
        for value in others(kind, old):
            text = f'style = "{name}"\n'
            # An upright page has no line numbers, so a level page takes every border, and the
            # border "zones" takes both directions. Only a page with line numbers has wire
            # numbers by line.
            if path == ("circuits",):
                text += "border = 'zones'\n"
            elif path == ("border",):
                text += "circuits = 'horizontal'\n"
            elif path == ("wire_numbers",):
                text += "circuits = 'horizontal'\nborder = 'hundreds'\n"
            found = read(folder, f"{text}{'.'.join(path)} = {written(value)}\n")
            assert found.findings == (), path
            held: Any = found.style
            for part in path:
                held = getattr(held, part)
            assert held == value, path
            count += 1
    assert count > 200


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_the_look_can_be_left_out(folder: Path, name: str) -> None:
    found = read(folder, f'style = "{name}"\nlook = "none"\n')
    assert (found.style, found.findings) == (replace(PRESETS[name], look=None), ())


def test_a_table_of_a_field_that_holds_none_starts_from_its_defaults() -> None:
    assert _changed(Style(), [(("look", "strokes"), 25, 25)]).look == Look(strokes=25)


def test_a_field_of_a_kind_that_no_style_has_yet_can_be_read() -> None:
    """`_fields()` reads the types of any dataclass, so a new kind of field, such as `turns`, needs no change."""

    @dataclass(frozen=True)
    class Turning(TextLevel):
        turns: bool = False

    assert _fields(Turning)["turns"] is bool
    with pytest.raises(TypeError, match="can't read a value of type"):
        _value(dict[str, int], {})


# ── The order ─────────────────────────────────────────────────────────


def test_a_size_that_comes_from_the_look_follows_the_file(folder: Path) -> None:
    us = PRESETS["us"]
    assert us.look is not None
    found = read(folder, 'style = "us"\nlook.texts = [9, 10, 12]\n')
    assert found.style == looked(us, replace(us.look, texts=(9, 10, 12)))
    assert (us.label_gap, us.types.tag) == (3, Type(8, bold=True))
    assert (found.style.label_gap, found.style.line_clear, found.style.text_gap) == (4.5, 4.5, 3)
    assert (found.style.types.pin, found.style.types.tag) == (Type(9), Type(12, bold=True))


def test_a_size_that_the_file_sets_stands_when_the_look_changes_too(folder: Path) -> None:
    found = read(
        folder,
        'style = "us"\nlabel_gap = 1.5\n[look]\ntexts = [9, 10, 12]\n[text.tag]\nsize = 11\n',
    )
    assert (found.style.label_gap, found.style.line_clear) == (1.5, 4.5)
    assert found.style.types.tag == Type(11, bold=True)


def test_the_levels_of_a_text_and_a_line_reach_its_size_and_its_pen(folder: Path) -> None:
    found = read(
        folder,
        'style = "us"\n[text.pin]\nsize = "large"\nbold = true\n'
        '[line.detail]\nweight = "wire"\ndashed = true\n',
    )
    us = PRESETS["us"]
    assert found.style.types == replace(us.types, pin=Type(8, bold=True))
    assert found.style.pens == replace(us.pens, detail=Pen(us.pens.line.width, us.pens.link.dash))


def test_a_text_and_a_line_take_a_number_of_points(folder: Path) -> None:
    us = PRESETS["us"]
    for look in ("", 'look = "none"\n'):
        text = f'style = "us"\n{look}text.pin.size = 6.5\nline.grid.weight = 1\ntext.mark.size = "small"\n'
        found = read(folder, text)
        assert found.findings == ()
        assert found.style.types == replace(us.types, pin=Type(6.5), mark=Type(6))
        assert found.style.pens == replace(us.pens, grid=Pen(1))


@pytest.mark.parametrize(("name", "instead"), WORKED_OUT.items())
def test_a_field_that_the_look_works_out_is_no_key_and_the_hint_names_the_key_to_write(
    folder: Path, name: str, instead: str
) -> None:
    found = read(folder, f'style = "us"\n[{name}.grid]\nwidth = 2\n')
    (fault,) = found.findings
    assert (fault.code, under(fault), found.style) == ("config-key", name, PRESETS["us"])
    assert fault.hint == f"remove the key, or write one of these: `{instead}`"


@pytest.mark.parametrize(
    "text",
    [
        "look.line_gap = 1\nsymbols.breaker_radius = 2",
        "look.line_gap = 1\nsymbols.post = 0.4",
        "look.fine = 0\nline.detail.weight = 1\nline.link.weight = 1\nline.location.weight = 1"
        "\nline.grid.weight = 1",
        "look.frame = 0\nline.outline.weight = 2",
    ],
)
def test_only_the_style_at_the_end_is_checked(folder: Path, text: str) -> None:
    """The sizes of the look alone fit no page here, and the file's own sizes make them fit."""
    found = read(folder, f'style = "us"\n{text}\n')
    assert found.findings == ()
    for line in text.split("\n"):
        path, value = line.split(" = ")
        held: Any = found.style
        for part in path.split("."):
            held = getattr(held, part)
        assert held == float(value)


def test_the_grid_unit_reaches_the_pens(folder: Path) -> None:
    found = read(folder, 'style = "us"\npitch.unit = 14.4\n')
    assert found.style.pens.line.width == 2 * PRESETS["us"].pens.line.width


def test_the_file_turns_the_pin_names(folder: Path) -> None:
    iec = PRESETS["iec"]
    found = read(folder, 'style = "iec"\n[text.pin]\nalong = true\n')
    assert (iec.types.pin.along, found.findings) == (False, ())
    assert found.style == reading(iec, pin=True)


def test_the_file_turns_the_pages(folder: Path) -> None:
    found = read(folder, 'style = "iec"\ncircuits = "horizontal"\n')
    assert (found.style, found.findings) == (WAYS["iec-level"], ())
    found = read(folder, 'style = "us"\ncircuits = "vertical"\nborder = "zones"\n')
    assert (found.style, found.findings) == (WAYS["us-upright"], ())
    found = read(folder, 'style = "iec"\nfoot = 12\ncircuits = "horizontal"\n')
    assert (found.style.foot, found.findings) == (12, ())


def test_a_pyproject_toml_sets_the_same_keys(folder: Path) -> None:
    text = (
        '[project]\nname = "x"\n[tool.ferrule]\nstyle = "us"\n[tool.ferrule.text.pin]\n'
        'size = "large"\nturn = 1\n'
    )
    found = read(folder, text, "pyproject.toml")
    assert found.style.types.pin == Type(8)
    (fault,) = found.findings
    assert (fault.code, fault.where.line, under(fault)) == ("config-key", 7, "turn")


# ── Mistakes ──────────────────────────────────────────────────────────

WRONG = {
    # The line of the file, the text under the caret, and the words that the message has.
    "bool for a number": ("dot = true", "dot", "true is not a number"),
    "text for a number": ('dot = "2"', "dot", "'2' is not a number"),
    "nan": ("dot = nan", "dot", "nan is not a number"),
    "infinity": ("dot = -inf", "dot", "-inf is not a number"),
    "a number past the largest float": (f"dot = 1{'0' * 400}", "dot", "is not a number"),
    "number for a bool": ("draw_spares = 1", "draw_spares", "1 is not true or false"),
    "bool for a count": ("zone_columns = true", "zone_columns", "true is not a whole number"),
    "decimal for a count": ("zone_columns = 2.0", "zone_columns", "2.0 is not a whole number"),
    "number for a text": ("zone_rows = 3", "zone_rows", "3 is not text in quotes"),
    "a date": ("dot = 1979-05-27 07:32:00", "dot", "is not a number"),
    "no such choice": ('crossing = "jump"', "crossing", '\'jump\' is not "hop" or "plain"'),
    "no such direction": (
        'circuits = "up"',
        "circuits",
        '\'up\' is not "horizontal" or "vertical"',
    ),
    "no such paper": (
        'sheet_size = "A5"',
        "sheet_size",
        '\'A5\' is not "11x17", "letter", "legal", "A3" or "A4"',
    ),
    "a number for the paper": ("sheet_size = 17", "sheet_size", '17 is not "11x17", "letter"'),
    "a table for the paper": (
        "sheet_size = {width = 100, height = 100}",
        "sheet_size",
        'a table is not "11x17", "letter"',
    ),
    "no such layout": (
        'sheet_layout = "upright"',
        "sheet_layout",
        '\'upright\' is not "landscape" or "portrait"',
    ),
    "bool for a count or none": (
        "foot = false",
        "foot",
        'false is not a whole number (0 to 200) or "none"',
    ),
    "a short list": ("look.texts = [6, 7]", "texts", "this list is not a list of 3 values"),
    "a list with text": ('look.texts = [6, 7, "8"]', "texts", "this list is not a list of 3"),
    "value for a table": ("labels = 3", "labels", "3 is not a table"),
    "text for a table or none": (
        'look = "big"',
        "look",
        "'big' is not a table",
    ),
    "table for a value": ("dot = {size = 1}", "dot", "a table is not a number"),
    "list of tables for a table": ("[[labels]]\nleads = 1", "labels", "this list is not a table"),
    "a table for the border": (
        '[border]\ncites = "zone"',
        "border",
        'a table is not "both", "zones", "lines" or "hundreds"',
    ),
    "a dotted key of the border": (
        "border.rail_lines = false",
        "border",
        'a table is not "both", "zones", "lines" or "hundreds"',
    ),
    "in a table": ('[text.pin]\nsize = "big"', "size", '\'big\' is not "small", "middle"'),
    "a dotted key": ('text.pin.size = "big"', "size", '\'big\' is not "small", "middle"'),
    "in an inline table": (
        'text = {pin = {bold = false, size = "big"}}',
        "size",
        '\'big\' is not "small", "middle"',
    ),
    # Values outside the range of every number and text of the file.
    "a huge number": ("pitch.unit = 1e300", "unit", "1e+300 is not a number (0, or 0.05 to 5000)"),
    "a tiny number": ("pitch.unit = 1e-9", "unit", "1e-09 is not a number (0, or 0.05 to 5000)"),
    "a negative number": ("symbols.blade_over = -2", "blade_over", "-2 is not a number"),
    "a huge count": ("zone_columns = 1000000", "zone_columns", "is not a whole number (0 to 200)"),
    "a count past the largest float": (
        f"look.line_gap = 1{'0' * 400}",
        "line_gap",
        "this number is not a whole number",
    ),
    "a number too long to print": (f"dot = 0x{'f' * 5000}", "dot", "this number is not a number"),
    "a long text": (f'crossing = "{"x" * 5000}"', "crossing", f"'{'x' * 40}...' is not"),
    "a long text for a text": (f'zone_rows = "{"x" * 201}"', "zone_rows", "(at most 200"),
    # Values that the style refuses itself.
    "a page as wide as its margins": ("margin = 612", "margin", "the style can't have 612 here"),
    "a page as high as its title band": (
        "title_height = 728",
        "title_height",
        "the style can't have 728 here",
    ),
    "no zone rows": ('zone_rows = ""', "zone_rows", "the style can't have '' here"),
    "a size of zero": ("[text.pin]\nsize = 0", "size", "the style can't have 0 here"),
    "no strokes": ("look.strokes = 0", "strokes", "the style can't have 0 here"),
    "a text size of zero": ("look.texts = [0, 7, 8]", "texts", "the style can't have this list"),
    "wide posts": ("symbols.post = 40", "post", "the style can't have 40 here"),
    "upright with line numbers": (
        'circuits = "vertical"',
        "circuits",
        "the style can't have 'vertical' here",
    ),
}


@pytest.mark.parametrize(("text", "caret", "words"), WRONG.values(), ids=WRONG)
def test_a_wrong_value_is_an_error_at_its_key_and_the_other_keys_apply(
    folder: Path, text: str, caret: str, words: str
) -> None:
    found = read(folder, f'style = "us"\narrow_length = 7  # dot = 1\n\n{text}\n')
    (fault,) = found.findings
    (frame,) = fault.frames
    assert (fault.code, fault.level, under(fault)) == ("config-value", "error", caret)
    assert fault.where.line == 4 + text.count("\n") - text.startswith(("[[", "[border]"))
    assert words in frame.label
    assert found.style == replace(PRESETS["us"], arrow_length=7)


@pytest.mark.parametrize("key", ["page_width", "page_height"])
def test_the_hint_for_a_page_in_points_names_the_settings_of_the_paper(
    folder: Path, key: str
) -> None:
    found = read(folder, f'style = "us"\n{key} = 792\n')
    (fault,) = found.findings
    assert (fault.code, fault.where.line, under(fault)) == ("config-key", 2, key)
    assert fault.hint == (
        'remove the key, or write one of these: `sheet_size = "letter"`, `sheet_layout = "portrait"`'
    )
    assert found.style == PRESETS["us"]


@pytest.mark.parametrize("key", ["page_width", "page_height"])
def test_a_page_in_points_under_a_table_gets_the_settings_and_their_place(
    folder: Path, key: str
) -> None:
    found = read(folder, f'style = "us"\n[wire_colors]\n{key} = 792\n')
    (fault,) = found.findings
    assert (fault.code, fault.where.line, under(fault)) == ("config-value", 3, key)
    assert fault.hint.startswith(
        f'`{key}` is not a setting. Write `sheet_size = "letter"`, `sheet_layout = "portrait"`'
        " in place of it, above `[wire_colors]`"
    )
    # The hint works when it is typed in.
    typed = 'style = "us"\nsheet_size = "letter"\nsheet_layout = "portrait"\n[wire_colors]\n'
    fixed = read(folder, typed)
    assert fixed.findings == ()
    assert (fixed.style.page_width, fixed.style.page_height) == (612, 792)


def test_the_hint_for_a_page_with_no_room_names_the_paper(folder: Path) -> None:
    (fault,) = read(folder, 'style = "us"\nsheet_size = "A4"\ntitle_height = 560\n').findings
    assert "Choose a larger `sheet_size`" in f"{fault.message} {fault.hint}"


def test_the_hint_lists_the_values_that_a_key_can_have(folder: Path) -> None:
    (fault,) = read(folder, 'style = "us"\ntext.pin.size = "big"\n').findings
    assert fault.hint.startswith(
        '`size` can be "small", "middle", "large", "title" or a number (0, or 0.05 to 5000). '
    )


@pytest.mark.parametrize(
    ("text", "caret", "line", "words", "keys_there"),
    [
        ("dots = 1", "dots", 2, "ferrule reads no key 'dots'", "`style`, `circuits`, `foot`"),
        ("[text.pin]\nsizes = 1", "sizes", 3, "`[text.pin]` has no key 'sizes'", "`size`, `bold`"),
        ("text.pin.sizes = 1", "sizes", 2, "`[text.pin]` has no key 'sizes'", "`size`, `bold`"),
        ("[text.pinn]\nsize = 1", "pinn", 2, "`[text]` has no key 'pinn'", "`tag`, `port`"),
        ('labels = {"a.b" = 1}', '"a.b"', 2, "`[labels]` has no key 'a.b'", "`terminals`, `leads`"),
    ],
)
def test_an_unknown_key_is_a_warning_at_the_key_and_lists_the_keys_there(
    folder: Path, text: str, caret: str, line: int, words: str, keys_there: str
) -> None:
    found = read(folder, f'style = "us"\n{text}\n')
    (fault,) = found.findings
    assert (fault.code, fault.level, fault.where.line) == ("config-key", "warning", line)
    assert (under(fault), fault.frames[0].label) == (caret, words)
    assert keys_there in fault.hint
    assert found.style == PRESETS["us"]


def test_each_mistake_has_a_finding_in_the_order_of_the_file(folder: Path) -> None:
    text = (
        'pitch.x = 1\nstyle = "ansi"\ncircuits = "vertical"\n'
        "dot = true\npitch.y = 1\narrow_length = 7\n"
    )
    found = read(folder, text)
    assert [(f.code, f.where.line) for f in found.findings] == [
        ("config-key", 1),
        ("style-unknown", 2),
        ("config-value", 3),
        ("config-value", 4),
        ("config-key", 5),
    ]
    assert found.style == replace(PRESETS["us"], arrow_length=7)


def test_an_upright_page_takes_the_keys_that_make_room_for_it_in_any_order(folder: Path) -> None:
    text = 'style = "us"\ncircuits = "vertical"\nborder = "zones"\n'
    found = read(folder, text)
    assert (found.findings, found.style.circuits, found.style.border) == ((), UPRIGHT, "zones")
    # The same keys still make room when the style refuses another one.
    found = read(folder, f"{text}[text.pin]\nsize = 0\n")
    assert [f.where.line for f in found.findings] == [5]
    assert (found.style.circuits, found.style.border) == (UPRIGHT, "zones")


def test_the_style_takes_the_values_that_fit_and_says_why_it_refuses_the_rest(folder: Path) -> None:
    found = read(folder, 'style = "us"\ncircuits = "vertical"\nborder = "lines"\n')
    (fault,) = found.findings
    assert (fault.where.line, under(fault)) == (2, "circuits")
    assert "a page with vertical circuits has no line numbers" in fault.hint
    assert found.style == replace(PRESETS["us"], border="lines")


@pytest.mark.parametrize("border", ["both", "lines", "hundreds"])
@pytest.mark.parametrize("fix", ['border = "zones"', 'circuits = "horizontal"'])
def test_the_hint_for_line_numbers_on_an_upright_page_works_in_the_file(
    folder: Path, border: str, fix: str
) -> None:
    text = f'style = "iec"\nborder = "{border}"\n'
    (fault,) = read(folder, text).findings
    assert (fault.where.file, fault.where.line) == (str(folder / "ferrule.toml"), 2)
    assert under(fault) == "border"
    assert f"`{fix}`" in fault.hint
    key = fix.split(" ")[0]
    kept = "".join(line for line in text.splitlines(True) if not line.startswith(key))
    assert read(folder, f"{kept}{fix}\n").findings == ()


def test_a_number_of_thousands_of_digits_is_a_finding(folder: Path) -> None:
    """`tomllib` raises a plain ValueError for it."""
    (fault,) = read(folder, f"dot = {'1' * 5000}\n").findings
    assert fault.code == "config-unreadable"


def test_a_caret_stands_after_a_comment_with_a_unicode_line_separator(folder: Path) -> None:
    """Only a line break ends a line of TOML."""
    (fault,) = read(folder, 'style = "us" # a\u2028b\x85c\n\ndots = 1\n').findings
    assert (fault.where.line, under(fault)) == (3, "dots")


# ── The places of the keys ────────────────────────────────────────────

FORMS = r'''
# a comment = 1
plain = 1 # [not.a.table]
"quoted key" = "a # b = c" # = "
'literal.key' = 'c:\temp'
"esc\"\u0041" = "\\"
a . "b c" . d = 1979-05-27 07:32:00
many = """
fake = 1
[fake]
\""" two quotes: """""
raw = @@@
fake = 1@@@''
empty = ""
list = [ # one
  1, "]", [2, 3], { inner = 1, deep = [ { x = 1 } ] },
  # fake = 1
]
inline = { x = 1, y.z = "}", w = {}, v = [] }
[ table . "x y" ] # c
1234 = true
[table]
k-_ = -1.5e3
[[rows]]
first = 1
[[rows]]
second = 2
'''.replace("@@@", "'''")


def paths(table: dict[str, Any], above: KeyPath = ()) -> set[KeyPath]:
    """Return the path of each key and table of *table*, with the keys of a list of tables under its name."""
    found: set[KeyPath] = set()
    for key, value in table.items():
        path = (*above, key)
        found.add(path)
        if isinstance(value, dict):
            found |= paths(value, path)
        elif path == ("rows",):
            for each in value:
                found |= paths(each, path)
    return found


@pytest.mark.parametrize("ending", ["", "\n"], ids=["no end of line", "end of line"])
def test_the_place_of_each_key_is_where_the_file_writes_it(ending: str) -> None:
    text = FORMS.strip("\n") + ending
    found = keys(text)
    assert set(found) == paths(tomllib.loads(text))
    lines = text.split("\n")
    for path, key in found.items():
        shown = lines[key.line - 1][key.col - 1 :][: key.length]
        assert next(iter(tomllib.loads(f"{shown} = 1"))) == path[-1]
    assert found["table", "x y", "1234"].line == found["table", "x y"].line + 1


# ── The pages ─────────────────────────────────────────────────────────


def test_tumbler_draws_with_several_keys_set(folder: Path) -> None:
    found = read(
        folder,
        """\
style = "us"
draw_spares = false
crossing = "plain"
label_gap = 4
dot = "big"
border = "hundreds"

[labels]
terminals = "split"

[look]
texts = [6.5, 7, 8]

[text.pin]
size = "middle"
bold = true
""",
    )
    assert [(f.code, f.where.line) for f in found.findings] == [("config-value", 5)]
    built = ferrule.build(ferrule.record(TUMBLER))
    pages = package(built, found.style)
    before = package(built, PRESETS["us"])
    assert pages.pages
    # No wire is lost, and nothing new is wrong but the bold pin names that the file asks for.
    new = {f.code for f in pages.findings} - {f.code for f in before.findings}
    assert new <= {"look-principle"}
    for page in pages.pages:
        text = svg(draw(built, page), found.style)
        assert "text.pin{font-size:7px;font-weight:bold}" in text
        # The page that has only tables of strips numbers no line.
        numbered = re.search(rf">{page.label}\d\d</text>", text) is not None
        assert numbered == (not page.tables), page.label


def odd(kind: Any, rng: random.Random) -> object:
    """Return a value that the file accepts for *kind*, often at an end of its range."""
    if get_origin(kind) in (Union, types.UnionType):
        return odd(rng.choice(get_args(kind)), rng)
    if get_origin(kind) is Literal:
        return rng.choice(get_args(kind))
    if get_origin(kind) is tuple:
        return tuple(odd(each, rng) for each in get_args(kind))
    if kind is types.NoneType:
        return None
    if kind is bool:
        return rng.random() < 0.5
    if kind is int:
        return rng.choice([*COUNTS, 1, rng.randint(*COUNTS)])
    if kind is float:
        return rng.choice([0, *SIZES, 1, 10 ** rng.uniform(-1.3, 3.69)])
    if kind is str:
        return rng.choice(["", "A", "W" * LONGEST])
    assert kind in (Flow, Paper)
    return rng.choice(list((FLOWS if kind is Flow else PAPERS).values()))


@pytest.mark.parametrize("seed", range(40))
def test_a_page_draws_with_any_three_values_that_the_file_accepts(folder: Path, seed: int) -> None:
    """Each value is accepted or is a finding, and the pages draw with no Python error."""
    rng = random.Random(seed)
    name = rng.choice(sorted(PRESETS))
    chosen = rng.sample(list(every_field(PRESETS[name])), 3)
    lines = [f"{'.'.join(path)} = {written(odd(kind, rng))}" for path, kind, _ in chosen]
    found = read(folder, "\n".join([f'style = "{name}"', *lines]) + "\n")
    assert {f.code for f in found.findings} <= {"config-value"}, lines
    built = ferrule.build(ferrule.record(EXAMPLES / "pump" / "pump.py"))
    for page in package(built, found.style).pages:
        svg(draw(built, page), found.style)


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_every_symbol_draws_with_any_one_size_at_zero(name: str) -> None:
    style = PRESETS[name]
    drawn = 0
    for each in fields(style.symbols):
        changed = replace(style, symbols=replace(style.symbols, **{each.name: 0}))
        try:
            changed.check()
        except ValueError:
            continue  # the file refuses this value
        drawn += 1
        for kind in symbols.NAMES:
            for nc in (False, True):
                symbols.symbol(kind, 1, nc, changed)
    assert drawn > 30


@pytest.mark.parametrize("name", sorted(PRESETS))
@pytest.mark.parametrize("stub", [0, 1, 2])
def test_a_jumper_of_a_block_has_room_on_the_stubs(folder: Path, name: str, stub: int) -> None:
    """A jumper on the face of a block can touch the stub of another point, as on Tumbler."""
    text = f'style = "{name}"\npitch.figure_stub = {stub}\npitch.figure_terminal = 13\n'
    found = read(folder, text)
    refused = [f for f in found.findings if "figure_stub" in f.message + (f.hint or "")]
    assert [f.code for f in refused] == (["config-value"] if stub < 2 else [])
    assert package(ferrule.build(ferrule.record(TUMBLER)), found.style).pages
