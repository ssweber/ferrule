"""Apply the table of a ferrule.toml to a style preset.

```toml
style = "iec"
draw_spares = false
border = "hundreds"

[text.pin]
size = "large"

[wire_colors]
power = "BLK"
```

`applied()` walks the fields of `Style`, and of each dataclass that it holds.
A key has the name of its field, and a table has the name of the field that
holds its dataclass. No field is named here, so a field that is added to a
style works from the file too. There are two other keys. `style` names the
preset that the rest of the file changes. `wire_colors` is the table of the
shop colors, and it changes no style. It has a key for each kind of circuit in
`ferrule.colors.CIRCUITS`, and a kind that it leaves out has its NFPA 79 color.
Any other key there names a kind that a part class states with `circuit=`. Only
the build knows the parts, so it reports a name that no part has. The fields in
`ferrule.style.WORKED_OUT` are no keys, because `line` and `text` set them.

The type of a field says which values it can have:

- A whole number also counts for a decimal one. `true` and `false` are not
  numbers, and neither is `nan`.
- Each number has the range of `SIZES` or `COUNTS`, and a text has at most
  `LONGEST` characters. No page comes near the ends. Without them, a value
  such as `pitch.unit = 1e-9` could fill the memory.
- TOML has no null, so `"none"` stands for `None`.
- A tuple is a list.
- A color is text that `ferrule.colors` reads, such as "ORG" or "WHT/BLU".
- A type in `ferrule.style.NAMED`, such as the direction of a page, has names.

The style is built in three steps. The preset comes first, and then the
file's values. `looked()` then works out the pens and the sizes, so a size
in `[look]` reaches each size that comes from it. Last, the file's values go
in again. So a size that `looked()` works out, and that the file sets too,
has the file's value. `Style.check()` reads only the style at the end.

A mistake never raises. Each one is a `Fault` at its own key, and the style
has the rest of the file's values.
"""

from __future__ import annotations

import types
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from functools import cache
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

from ferrule.colors import CIRCUITS, Color, NoColor, ShopColors, read_color
from ferrule.data import nfpa_colors
from ferrule.style import INSTEAD, NAMED, WORKED_OUT, Look, Style, looked
from ferrule.tomlkeys import KeyPath

_SHOP_COLOR = Color | None
"""The type of a line in the table of the shop colors."""

STYLE_KEY = "style"
"""The key that names the preset."""

COLORS_KEY = "wire_colors"
"""The key of the table of the shop colors."""

NONE = "none"
"""The text that stands for `None` in the file."""

SIZES = (0.05, 5000)
"""The least and the most that a decimal number of the file can be. It can be 0 too."""

COUNTS = (0, 200)
"""The least and the most that a whole number of the file can be, where the style has a count."""

LONGEST = 200
"""The most characters that a text of the file can have."""


@dataclass(frozen=True)
class Fault:
    """A key that the style can't use.

    `kind` is "key" for a key that names no field, "value" for a value that
    the field can't have, and "preset" for a `style` that names no preset.
    `problem` says what is wrong. `allowed` lists the keys that the table can
    have, or the presets, or says which values the key can have.
    """

    kind: Literal["key", "value", "preset"]
    path: KeyPath
    problem: str
    allowed: str


@dataclass(frozen=True)
class Applied:
    """The style and the shop colors that a table gives, the preset that it names, or None, and the faults."""

    style: Style
    colors: ShopColors
    preset: str | None
    faults: tuple[Fault, ...]


# The path of a value, the value that the style has, and the value as the file writes it.
_Leaf = tuple[KeyPath, object, object]


class _Wrong(Exception):
    """Raised when a value is not one that its field can have."""


def applied(table: Mapping[str, object], default: str) -> Applied:
    """Return the style and the shop colors that *table* sets.

    The style comes from the preset that the table names, or else from *default*.
    """
    leaves: list[_Leaf] = []
    faults: list[Fault] = []
    _read(table, _keys(), (), leaves, faults)
    name = table.get(STYLE_KEY)
    preset = next((value for path, value, _ in leaves if path == (STYLE_KEY,)), None)
    base = preset if isinstance(preset, Style) else NAMED[Style][default]
    assert isinstance(base, Style)
    style, refused = _styled(
        base, [leaf for leaf in leaves if leaf[0][0] not in (STYLE_KEY, COLORS_KEY)]
    )
    colors: dict[str, Any] = {path[1]: v for path, v, _ in leaves if path[0] == COLORS_KEY}
    known = {name: color for name, color in colors.items() if name in CIRCUITS}
    named = {name: color for name, color in colors.items() if name not in CIRCUITS}
    return Applied(
        style,
        replace(nfpa_colors(), **known, named=named),
        name if isinstance(name, str) and preset is not None else None,
        (*faults, *refused),
    )


def _keys() -> dict[str, Any]:
    """Return the type of each key at the top of the file.

    The keys are `style`, the fields of `Style` that a file sets, and `wire_colors`.
    """
    looks = {k: v for k, v in _fields(Style).items() if k not in WORKED_OUT}
    return {STYLE_KEY: Style, **looks, COLORS_KEY: ShopColors}


@cache
def _fields(cls: type) -> dict[str, Any]:
    """Return the type of each key that the file can set for the dataclass *cls*, by name."""
    if cls is ShopColors:
        return dict.fromkeys(CIRCUITS, _SHOP_COLOR)
    hints = get_type_hints(cls)
    return {f.name: hints[f.name] for f in fields(cls)}  # ty: ignore[invalid-argument-type]


# ── Reading the values ────────────────────────────────────────────────


def _read(
    table: Mapping[str, object],
    allowed: Mapping[str, Any],
    above: KeyPath,
    leaves: list[_Leaf],
    faults: list[Fault],
) -> None:
    """Add each value of *table* to *leaves*, and each mistake to *faults*."""
    for key, value in table.items():
        path = (*above, key)
        kind = allowed.get(key, _SHOP_COLOR if above == (COLORS_KEY,) else None)
        if kind is None:
            where = f"`[{'.'.join(above)}]` has" if above else "ferrule reads"
            what = f"{where} no key {_shown(key)}"
            instead = INSTEAD.get(key) if not above else None
            faults.append(Fault("key", path, what, _listed(instead or allowed)))
            continue
        cls = _table_of(kind)
        if cls is not None and isinstance(value, dict):
            _read(value, _fields(cls), path, leaves, faults)
            continue
        try:
            leaves.append((path, _value(kind, value), value))
        except _Wrong:
            if kind is Style:
                names = ", ".join(_quoted(name) for name in NAMED[Style])
                problem = f"{_shown(value)} is not a style preset"
                faults.append(Fault("preset", path, problem, names))
            else:
                wanted = _wanted(kind)
                problem = f"{_shown(value)} is not {wanted}"
                allowed_here = f"`{key}` can be {wanted}"
                if cls is not None:
                    allowed_here += f". Its keys are {_listed(_fields(cls))}"
                if Color in _options(kind) and isinstance(value, str):
                    read = read_color(value)
                    assert isinstance(read, NoColor)
                    problem, allowed_here = read.problem, read.hint()
                if above == (COLORS_KEY,) and (key in (STYLE_KEY, *_fields(Style), *INSTEAD)):
                    # TOML puts a line in the table that stands above it.
                    move = f"`{key}` is a setting of the pages. Move its line"
                    if key in INSTEAD:
                        move = f"`{key}` is not a setting. Write {_listed(INSTEAD[key])} in place of it,"
                    allowed_here = (
                        f"{move} above"
                        f" `[{COLORS_KEY}]` and the other tables of settings. In pyproject.toml, put"
                        " it under `[tool.ferrule]`"
                    )
                faults.append(Fault("value", path, problem, allowed_here))


def _options(kind: Any) -> tuple[Any, ...]:
    """Return the types that *kind* allows: the members of a union, or *kind* alone."""
    return get_args(kind) if get_origin(kind) in (Union, types.UnionType) else (kind,)


def _table_of(kind: Any) -> type | None:
    """Return the dataclass that the file sets as a table for *kind*, or None."""
    for each in _options(kind):
        if isinstance(each, type) and is_dataclass(each) and each not in (*NAMED, Color):
            return each
    return None


def _value(kind: Any, value: object) -> object:
    """Return *value* from the file as a value of type *kind*. Raise `_Wrong` when it is not one."""
    options = _options(kind)
    if len(options) > 1:
        for each in options:
            try:
                return _value(each, value)
            except _Wrong:
                continue
        raise _Wrong
    if kind is types.NoneType:
        if value == NONE:
            return None
    elif get_origin(kind) is Literal:
        for each in get_args(kind):
            if type(each) is type(value) and each == value:
                return each
    elif get_origin(kind) is tuple:
        if isinstance(value, list):
            inner = get_args(kind)
            if len(inner) == len(value):
                return tuple(_value(k, v) for k, v in zip(inner, value, strict=True))
    elif kind in NAMED:
        if isinstance(value, str) and value in NAMED[kind]:
            return NAMED[kind][value]
    elif kind is Color:
        if isinstance(value, str) and isinstance(read := read_color(value), Color):
            return read
    elif kind is float:
        least, most = SIZES
        if isinstance(value, int | float) and not isinstance(value, bool):
            if value == 0 or least <= value <= most:
                return float(value)
    elif kind is int:
        least, most = COUNTS
        if type(value) is int and least <= value <= most:
            return value
    elif kind is str:
        if isinstance(value, str) and len(value) <= LONGEST:
            return value
    elif kind is bool:
        if isinstance(value, bool):
            return value
    elif not is_dataclass(kind):
        raise TypeError(f"ferrule.settings can't read a value of type {kind} from a file")
    raise _Wrong


def _wanted(kind: Any) -> str:
    """Return the values that *kind* allows, in words, such as `"hop" or "plain"`."""
    words: list[str] = []
    for each in _options(kind):
        if each is types.NoneType:
            words.append(f'"{NONE}"')
        elif get_origin(each) is Literal:
            words += [_quoted(value) for value in get_args(each)]
        elif get_origin(each) is tuple:
            inner = dict.fromkeys(_wanted(part) for part in get_args(each))
            words.append(f"a list of {len(get_args(each))} values, each {' or '.join(inner)}")
        elif each in NAMED:
            words += [f'"{name}"' for name in NAMED[each]]
        elif each is Color:
            words.append('a color, such as "ORG" or "WHT/BLU"')
        elif is_dataclass(each):
            words.append("a table")
        else:
            words.append(_WORDS[each])
    return " or ".join([", ".join(words[:-1]), words[-1]] if len(words) > 2 else words)


_WORDS = {
    bool: "true or false",
    int: f"a whole number ({COUNTS[0]} to {COUNTS[1]})",
    float: f"a number (0, or {SIZES[0]} to {SIZES[1]})",
    str: f"text in quotes (at most {LONGEST} characters)",
}


def _shown(value: object) -> str:
    """Return the words for a value of the file in a message. They are short, however long the value is."""
    match value:
        case bool():
            return "true" if value else "false"
        case dict():
            return "a table"
        case list():
            return "this list"
        case int() if abs(value) >= 10**20:
            # Python refuses to write out a number of thousands of digits.
            return "this number"
        case str():
            return repr(value if len(value) <= 40 else f"{value[:40]}...")
        case _:
            return str(value)


def _quoted(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) else str(value)


def _listed(names: Iterable[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


# ── Building the style ────────────────────────────────────────────────


def _styled(base: Style, leaves: list[_Leaf]) -> tuple[Style, list[Fault]]:
    """Return *base* with the values of *leaves*, and a fault for each value that the style refuses.

    A style can refuse a value because of another one, such as a border
    that prints line numbers on an upright page. Then each value that the
    style can take stays. One value can make room for another, so the rest
    are tried again until no more of them fit.
    """
    try:
        return _built(base, leaves), []
    except ValueError:
        pass
    kept: list[_Leaf] = []
    style = base
    left, tried = leaves, len(leaves) + 1
    why: dict[KeyPath, str] = {}
    while len(left) < tried:
        tried, waiting = len(left), []
        for leaf in left:
            try:
                style = _built(base, [*kept, leaf])
            except ValueError as err:
                why[leaf[0]] = str(err)
                waiting.append(leaf)
            else:
                kept.append(leaf)
        left = waiting
    return style, [
        Fault("value", path, f"the style can't have {_shown(written)} here", why[path])
        for path, _, written in left
    ]


def _built(base: Style, leaves: list[_Leaf]) -> Style:
    """Return *base* with the values of *leaves*, and with each size that the file does not set worked out.

    The foot of the page goes with the way that the circuits run
    (`Style.with_usual_foot`). So a file that turns them has the foot of the other
    way, unless it sets `foot` too.
    """
    if any(path == ("circuits",) for path, _, _ in leaves):
        base = replace(base, foot=_changed(base, leaves).with_usual_foot().foot)
    style = _changed(base, leaves)
    # With `look = "none"`, the names of sizes in `line` and `text` are those of the preset.
    style = _changed(looked(style, style.look or base.look or Look()), leaves)
    style.check()
    return style


def _changed(node: Any, leaves: list[_Leaf]) -> Any:
    """Return the dataclass *node* with the value of each leaf at its path."""
    under: dict[str, list[_Leaf]] = {}
    for (name, *rest), value, written in leaves:
        under.setdefault(name, []).append((tuple(rest), value, written))
    values: dict[str, object] = {}
    for name, inner in under.items():
        if inner[0][0]:
            held = getattr(node, name)
            if held is None:
                cls = _table_of(_fields(type(node))[name])
                assert cls is not None
                held = cls()
            values[name] = _changed(held, inner)
        else:
            values[name] = inner[0][1]
    return replace(node, **values)
