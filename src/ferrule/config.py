"""Read the style and the shop colors of a project from ferrule.toml or pyproject.toml.

```toml
# ferrule.toml, beside the drawing file
style = "us"
draw_spares = false

[text.pin]
size = "large"

[wire_colors]
neutral = "GRY"

# or pyproject.toml
[tool.ferrule]
style = "iec"
```

`preset(drawing)` looks in the drawing file's folder, then in each folder
above it, and reads the first file that it finds:

- a `ferrule.toml`, which counts whatever it holds;
- a `pyproject.toml` with a `[tool.ferrule]` table. A pyproject.toml
  without one is passed over, as ruff passes over one without
  `[tool.ruff]`.

In one folder, ferrule.toml counts before pyproject.toml. The search
stops at the first folder that holds `.git` or `.hg`, after it looks
there. Without one, it stops at the home folder. So a file above the
project's repository is never read.

The file's `style` names a preset of `ferrule.style.PRESETS`. `us` draws
ANSI symbols on level pages, and `iec` draws IEC symbols on upright pages,
with the circuits down the page. The table `wire_colors` states the colors of
the shop's wires, which the wire list prints. A line there can have the name of
any circuit that a part class names, so the build reports a name that no part
has (`circuit_unnamed` in checks/colors.py). Every other key sets a field of
the style, such as `draw_spares`.
`ferrule.settings` applies the keys.

Each mistake is a finding at the line of its key. The other keys still
apply, and the pages still draw, in `us` when the file names no preset that
ferrule has:

- `style-default`, an info: no file names a preset, so the pages draw in
  `us`.
- `style-unknown`, an error: `style` is not the name of a preset.
- `config-value`, an error: a key has a value that its field can't have, or
  that the style refuses, such as line numbers on an upright page.
- `config-key`, a warning: a key names no field. The build reports one too, for a
  line of `wire_colors` whose circuit no part names.
- `wire-numbers-sequential`, an info: `wire_numbers` asks for numbers that name
  something that the pages don't print, such as the line on an upright page. So
  the wires are numbered in sequence.
- `config-unreadable`, an error: ferrule can't read the file, the file
  is not valid TOML, or `tool.ferrule` is not a table.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, assert_never

from ferrule.carets import place, reader
from ferrule.colors import ShopColors
from ferrule.data import nfpa_colors
from ferrule.findings import Finding, Where, finding, site
from ferrule.numberforms import form_of
from ferrule.settings import COLORS_KEY, Fault, applied
from ferrule.style import INSTEAD, STYLE, Style
from ferrule.tomlkeys import Key, KeyPath, keys

# The preset that a project draws in when no file names one.
DEFAULT = "us"


@dataclass(frozen=True)
class Preset:
    """The style that a project draws in, and what reading it found.

    `name` is the name of the preset in `PRESETS`. `style` is that preset
    with the settings of the file. `file` is the file that ferrule read, or
    None when it found none. `findings` lists the mistakes, and the note
    that the pages draw in `us`. `colors` are the shop colors, with the
    NFPA 79 color for each circuit that the file states none for.
    """

    name: str
    style: Style
    file: Path | None
    findings: tuple[Finding, ...] = ()
    colors: ShopColors = field(default_factory=nfpa_colors)


def preset(drawing: Path) -> Preset:
    """Return the style preset of the project whose drawing file is *drawing*."""
    for folder in _folders(drawing):
        for name, table in (("ferrule.toml", None), ("pyproject.toml", "tool.ferrule")):
            file = folder / name
            if file.is_file() and (found := _read(file, table)) is not None:
                return found
    return _default(drawing)


def _folders(drawing: Path) -> list[Path]:
    """Return the folders that `preset()` looks in, the drawing file's own first.

    The list ends at the first folder that holds `.git` or `.hg`, the root
    of the project's repository. A file above that root belongs to another
    project. Without a repository, the list ends at the home folder, or
    at the root of the drive when the drawing is not under the home folder.
    """
    try:
        home: Path | None = Path.home().resolve()
    except RuntimeError:  # no home folder can be found
        home = None
    found: list[Path] = []
    for folder in [drawing.resolve().parent, *drawing.resolve().parents]:
        found.append(folder)
        if (folder / ".git").exists() or (folder / ".hg").exists() or folder == home:
            break
    return found


def _read(file: Path, table: str | None) -> Preset | None:
    """Return the preset that *file* names, or None when *table* is set and the file has no such table."""
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as err:
        return _broken(file, Where(str(file), 0), f"ferrule can't read {file.name}: {err}", "")
    try:
        data: dict[str, Any] = tomllib.loads(text)
    except (ValueError, RecursionError) as err:
        # A number of thousands of digits is a plain ValueError, and lists in lists in lists go
        # too deep for Python.
        at = re.search(r"at line (\d+)", str(err))
        where = Where(str(file), int(at[1]) if at else 0)
        return _broken(file, where, f"{file.name} is not valid TOML: {err}", text)
    above: KeyPath = ()
    if table is not None:
        tool = data.get("tool")
        if not isinstance(tool, dict) or "ferrule" not in tool:
            return None
        data = tool["ferrule"]
        if not isinstance(data, dict):
            where = _at(file, keys(text), ("tool", "ferrule"))
            return _broken(file, where, "`tool.ferrule` is not a table", text)
        above = ("tool", "ferrule")
    places = keys(text)
    found: list[Finding] = []
    copied = data.get("tool") if table is None else None
    if isinstance(copied, dict) and "ferrule" in copied:
        # A `[tool.ferrule]` header copied from a pyproject.toml into ferrule.toml.
        line = _at(file, places, ("tool", "ferrule")).line
        found.append(
            finding(
                "config-key",
                site(
                    Where(str(file), line),
                    "ferrule.toml has no `tool.ferrule` table",
                    text.split("\n")[line - 1].strip(),
                ),
                hint=(
                    'write `style = "us"` or `style = "iec"` at the top of ferrule.toml,'
                    " without the `[tool.ferrule]` header"
                ),
                level="warning",
            )
        )
        data = {key: value for key, value in data.items() if key != "tool"}
    settings = applied(data, DEFAULT)
    faults = [(_at(file, places, (*above, *each.path)), each) for each in settings.faults]
    faults.sort(key=lambda each: (each[0].line, each[0].col))
    found += [_fault(fault, where) for where, fault in faults]
    form = form_of(settings.style)
    if form is not None and not form.printed(settings.style):
        found.append(
            finding(
                "wire-numbers-sequential",
                site(
                    _at(file, places, (*above, "wire_numbers")),
                    f"{form.lacking}, so the wires are numbered in sequence",
                ),
                hint=form.hint,
                level="info",
            )
        )
    if "style" not in data:
        found.append(_unset(file, file))
    placed = tuple(place(found, reader({str(file): text})))
    table_of_colors = data.get(COLORS_KEY)
    lines = {
        name: _at(file, places, (*above, COLORS_KEY, name))
        for name in (table_of_colors if isinstance(table_of_colors, dict) else ())
        # A name of the shop's own with a wrong value has a finding, and it is not in the colors.
        if settings.colors.has(name)
    }
    colors = replace(settings.colors, places=lines)
    return Preset(settings.preset or DEFAULT, settings.style, file, placed, colors)


def _at(file: Path, places: dict[KeyPath, Key], path: KeyPath) -> Where:
    """Return where *file* writes the key at *path*."""
    key = places[path]
    return Where(str(file), key.line, key.col, key.length)


def _fault(fault: Fault, where: Where) -> Finding:
    """Return the finding for *fault*, whose key is at *where*."""
    match fault.kind:
        case "key":
            hint = f"remove the key, or write one of these: {fault.allowed}"
            if len(fault.path) == 1 and fault.path[0] not in INSTEAD:
                hint += ". The title-block data goes in `Project(...)` in the drawing file"
            return finding("config-key", site(where, fault.problem), hint=hint, level="warning")
        case "value":
            hint = f"{fault.allowed}. ferrule ignores this key until you change it"
            return finding("config-value", site(where, fault.problem), hint=hint)
        case "preset":
            hint = (
                f"write one of {fault.allowed}. The pages draw in the {DEFAULT} preset until you do"
            )
            return finding("style-unknown", site(where, fault.problem), hint=hint)
        case _:
            assert_never(fault.kind)


def _default(drawing: Path) -> Preset:
    """Return the preset `us` for a project that has no file, with the `style-default` note at *drawing*."""
    return Preset(DEFAULT, STYLE, None, tuple(place([_unset(None, drawing)], reader({}))))


def _unset(file: Path | None, at: Path) -> Finding:
    """Return the `style-default` note at *at*. *file* is the file that names no preset, or None."""
    hint = (
        f'add `style = "{DEFAULT}"` or `style = "iec"` to {file.name}'
        if file is not None and file.name == "ferrule.toml"
        else f'add `style = "{DEFAULT}"` or `style = "iec"` under `[tool.ferrule]` in'
        " pyproject.toml, or to a ferrule.toml beside the drawing file"
    )
    return finding(
        "style-default",
        Where(str(at), 0),
        problem=f"no style preset is set, so the pages draw in the {DEFAULT} preset",
        hint=hint,
        level="info",
    )


def _broken(file: Path, where: Where, problem: str, text: str) -> Preset:
    """Return the preset `us` with a `config-unreadable` error at *where*."""
    found = finding(
        "config-unreadable",
        where,
        problem=problem,
        hint=f"fix {file.name}. The pages draw in the {DEFAULT} preset until you do",
    )
    return Preset(DEFAULT, STYLE, file, tuple(place([found], reader({str(file): text}))))
