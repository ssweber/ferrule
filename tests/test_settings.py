"""Every field of the style works from ferrule.toml, through `ferrule.settings` (decisions #261)."""

from __future__ import annotations

import tomllib
import types
from collections.abc import Iterator
from dataclasses import dataclass, fields, is_dataclass, replace
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import pytest

import ferrule
from ferrule.config import Preset, preset
from ferrule.findings import Finding
from ferrule.flow import FLOWS, LEVEL, UPRIGHT, Flow
from ferrule.grid.page import draw, package
from ferrule.settings import _changed, _fields, _value, _wanted
from ferrule.style import IEC, PRESETS, Look, Pen, Style, TextLevel, Type, looked
from ferrule.svg import svg
from ferrule.tomlkeys import KeyPath, keys

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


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
    """Yield the path, the type and the value of each field of *node* and of the dataclasses in it."""
    hints = get_type_hints(type(node))
    for each in fields(node):
        value = getattr(node, each.name)
        if is_dataclass(value) and not isinstance(value, Flow):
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
        case _:
            return str(value)


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_every_field_of_the_style_can_be_set_from_the_file(folder: Path, name: str) -> None:
    """The walk reads the fields of `Style`, so it covers a field that is added later."""
    count = 0
    for path, kind, old in every_field(PRESETS[name]):
        for value in others(kind, old):
            text = f'style = "{name}"\n'
            if path == ("direction",) or path[0] == "border":
                # An upright page has no line numbers, so a level page takes every border, and
                # a border with none of them takes both directions.
                text += (
                    "border = {rail_lines = false, cites = 'zone'}\n"
                    if path == ("direction",)
                    else "direction = 'level'\n"
                )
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
    assert _changed(Style(), [(("look", "strokes"), 25)]).look == Look(strokes=25)


def test_a_field_of_a_kind_that_no_style_has_yet_can_be_read() -> None:
    """`_fields()` reads the types of any dataclass, so #231 can add `turns` to `TextLevel`."""

    @dataclass(frozen=True)
    class Turning(TextLevel):
        turns: bool = False

    assert _fields(Turning)["turns"] is bool
    assert _value(tuple[int, ...], [1, 2]) == (1, 2)
    assert _wanted(tuple[int, ...]) == "a list, and each value in it is a whole number"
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
        'style = "us"\nlabel_gap = 1.5\n[look]\ntexts = [9, 10, 12]\n[types.tag]\nsize = 11\n',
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


def test_the_grid_unit_reaches_the_pens(folder: Path) -> None:
    found = read(folder, 'style = "us"\npitch.unit = 14.4\n')
    assert found.style.pens.line.width == 2 * PRESETS["us"].pens.line.width


def test_the_file_turns_the_pages(folder: Path) -> None:
    found = read(folder, 'style = "iec"\ndirection = "level"\n')
    assert (found.style, found.findings) == (replace(PRESETS["iec"], direction=LEVEL), ())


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
    "no such direction": ('direction = "up"', "direction", '\'up\' is not "level" or "upright"'),
    "a choice or none": (
        'border.columns = "roman"',
        "columns",
        '\'roman\' is not "numbers", "letters" or "none"',
    ),
    "bool for a count or none": ("foot = false", "foot", 'false is not a whole number or "none"'),
    "a short list": ("look.texts = [6, 7]", "texts", "this list is not a list of 3 values"),
    "a list with text": ('look.texts = [6, 7, "8"]', "texts", "this list is not a list of 3"),
    "value for a table": ("border = 3", "border", "3 is not a table with the keys `columns`"),
    "text for a table or none": (
        'look = "big"',
        "look",
        "'big' is not a table with the keys `line_gap`",
    ),
    "table for a value": ("dot = {size = 1}", "dot", "a table is not a number"),
    "list of tables for a table": ("[[border]]\nrows = 1", "border", "this list is not a table"),
    "in a table": ('[text.pin]\nsize = "big"', "size", '\'big\' is not "small", "middle"'),
    "a dotted key": ('text.pin.size = "big"', "size", '\'big\' is not "small", "middle"'),
    "in an inline table": (
        'text = {pin = {bold = false, size = "big"}}',
        "size",
        '\'big\' is not "small", "middle"',
    ),
    # Values that the style refuses itself.
    "no zone rows": ('zone_rows = ""', "zone_rows", "the style can't have '' here"),
    "a size of zero": ("[types.pin]\nsize = 0", "size", "the style can't have 0.0 here"),
    "no strokes": ("look.strokes = 0", "strokes", "the style can't have 0 here"),
    "a text size of zero": ("look.texts = [0, 7, 8]", "texts", "the style can't have this list"),
    "wide posts": ("symbols.post = 40", "post", "the style can't have 40.0 here"),
    "upright with line numbers": (
        'direction = "upright"',
        "direction",
        "the style can't have 'upright' here",
    ),
}


@pytest.mark.parametrize(("text", "caret", "words"), WRONG.values(), ids=WRONG)
def test_a_wrong_value_is_an_error_at_its_key_and_the_other_keys_apply(
    folder: Path, text: str, caret: str, words: str
) -> None:
    found = read(folder, f'style = "us"\narrow = 7  # dot = 1\n\n{text}\n')
    (fault,) = found.findings
    (frame,) = fault.frames
    assert (fault.code, fault.level, under(fault)) == ("config-value", "error", caret)
    assert fault.where.line == 4 + text.count("\n") - text.startswith("[[")
    assert words in frame.label
    assert found.style == replace(PRESETS["us"], arrow=7)


def test_the_hint_lists_the_values_that_a_key_can_have(folder: Path) -> None:
    (fault,) = read(folder, 'style = "us"\ntext.pin.size = "big"\n').findings
    assert fault.hint.startswith('`size` can be "small", "middle", "large" or "title". ')


@pytest.mark.parametrize(
    ("text", "caret", "line", "words", "keys_there"),
    [
        ("dots = 1", "dots", 2, "ferrule reads no key 'dots'", "`style`, `direction`, `foot`"),
        ("[text.pin]\nsizes = 1", "sizes", 3, "`[text.pin]` has no key 'sizes'", "`size`, `bold`"),
        ("text.pin.sizes = 1", "sizes", 2, "`[text.pin]` has no key 'sizes'", "`size`, `bold`"),
        ("[text.pinn]\nsize = 1", "pinn", 2, "`[text]` has no key 'pinn'", "`tag`, `port`"),
        ('border = {"a.b" = 1}', '"a.b"', 2, "`[border]` has no key 'a.b'", "`columns`, `rows`"),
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
    text = 'pens.x = 1\nstyle = "ansi"\ndirection = "upright"\ndot = true\npens.y = 1\narrow = 7\n'
    found = read(folder, text)
    assert [(f.code, f.where.line) for f in found.findings] == [
        ("config-key", 1),
        ("style-unknown", 2),
        ("config-value", 3),
        ("config-value", 4),
        ("config-key", 5),
    ]
    assert found.style == replace(PRESETS["us"], arrow=7)


def test_an_upright_page_takes_the_keys_that_make_room_for_it_in_any_order(folder: Path) -> None:
    text = 'style = "us"\ndirection = "upright"\n[border]\ncites = "zone"\nrail_lines = false\n'
    found = read(folder, text)
    assert (found.findings, found.style.direction, found.style.border) == ((), UPRIGHT, IEC)
    # The same keys still make room when the style refuses another one.
    found = read(folder, f"{text}[types.pin]\nsize = 0\n")
    assert [f.where.line for f in found.findings] == [7]
    assert (found.style.direction, found.style.border) == (UPRIGHT, IEC)


def test_the_style_takes_the_values_that_fit_and_says_why_it_refuses_the_rest(folder: Path) -> None:
    found = read(folder, 'style = "us"\ndirection = "upright"\nborder.rail_lines = false\n')
    (fault,) = found.findings
    assert (fault.where.line, under(fault)) == (2, "direction")
    assert "an upright page has no line numbers" in fault.hint
    assert found.style == replace(
        PRESETS["us"], border=replace(PRESETS["us"].border, rail_lines=False)
    )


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

[labels]
terminals = "split"

[look]
texts = [6.5, 7, 8]

[text.pin]
size = "middle"
bold = true

[border]
columns = "letters"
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
        assert ">A</text>" in text
