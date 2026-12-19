"""Read the style of a project from ferrule.toml or pyproject.toml (decisions #173, #234, #236).

```toml
# ferrule.toml, beside the drawing file
style = "us"
draw_spares = false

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
project's repository is never read. The file's
`style` names a preset of `ferrule.style.PRESETS`. `us` draws ANSI symbols
on level pages, and `iec` draws IEC symbols on upright pages, with the
circuits down the page (decisions #243). `draw_spares` says
whether the pages draw the spare conductors that have no note, and it is
true when the file does not set it (`Style.draw_spares`, decisions #236).
Each mistake is a finding, and the pages still draw, in `us` when the file
names no preset that ferrule has:

- `style-default`, an info: no file names a preset, so the pages draw in
  `us`.
- `style-unknown`, an error: `style` is not the name of a preset.
- `config-value`, an error: `draw_spares` is not true or false. The pages
  then draw the spares.
- `config-key`, a warning: the file sets a key other than these two.
- `config-unreadable`, an error: ferrule can't read the file, the file
  is not valid TOML, or `tool.ferrule` is not a table.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ferrule.carets import place, reader
from ferrule.findings import Finding, Where, finding, site
from ferrule.style import PRESETS, STYLE, Style

# The preset that a project draws in when no file names one (decisions #180).
DEFAULT = "us"
# The keys that ferrule reads from its table.
KEYS = ("style", "draw_spares")


@dataclass(frozen=True)
class Preset:
    """The style that a project draws in, and what reading it found.

    `name` is the name of the preset in `PRESETS`. `style` is that preset
    with the file's `draw_spares`. `file` is the file that
    names the preset, or None when no file names one. `findings` lists the
    mistakes, and the note that the pages draw in `us`.
    """

    name: str
    style: Style
    file: Path | None
    findings: tuple[Finding, ...] = ()


def preset(drawing: Path) -> Preset:
    """Return the style preset of the project whose drawing file is *drawing*."""
    for folder in _folders(drawing):
        for name, table in (("ferrule.toml", None), ("pyproject.toml", "tool.ferrule")):
            file = folder / name
            if file.is_file() and (found := _read(file, drawing, table)) is not None:
                return found
    return _default(drawing, None)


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


def _read(file: Path, drawing: Path, table: str | None) -> Preset | None:
    """Return the preset that *file* names, or None when *table* is set and the file has no such table."""
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as err:
        return _broken(file, Where(str(file), 0), f"ferrule can't read {file.name}: {err}", "")
    try:
        data: dict[str, Any] = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        at = re.search(r"at line (\d+)", str(err))
        where = Where(str(file), int(at[1]) if at else 0)
        return _broken(file, where, f"{file.name} is not valid TOML: {err}", text)
    if table is not None:
        tool = data.get("tool")
        if not isinstance(tool, dict) or "ferrule" not in tool:
            return None
        data = tool["ferrule"]
        if not isinstance(data, dict):
            where = Where(str(file), _line_of(text, None, "tool.ferrule") or 0)
            return _broken(file, where, "`tool.ferrule` is not a table", text)
    found: list[Finding] = []
    for key, value in data.items():
        if table is None and key == "tool" and isinstance(value, dict) and "ferrule" in value:
            # A `[tool.ferrule]` header copied from a pyproject.toml into ferrule.toml.
            line = _line_of(text, None, "tool.ferrule") or 0
            header = text.splitlines()[line - 1].strip() if line else ""
            found.append(
                finding(
                    "config-key",
                    site(Where(str(file), line), "ferrule.toml has no tables", header),
                    hint=(
                        'write `style = "us"` or `style = "iec"` at the top of ferrule.toml,'
                        " without the `[tool.ferrule]` header"
                    ),
                    level="warning",
                )
            )
        elif key not in KEYS:
            where = Where(str(file), _line_of(text, table, key) or 0)
            found.append(
                finding(
                    "config-key",
                    site(where, f"ferrule reads no key {key!r}", key),
                    hint=(
                        "remove the key. The file sets only `style` and `draw_spares`, and the"
                        " title-block data goes in `Project(...)` in the drawing file"
                    ),
                    level="warning",
                )
            )
    draw_spares = data.get("draw_spares", STYLE.draw_spares)
    if not isinstance(draw_spares, bool):
        where = Where(str(file), _line_of(text, table, "draw_spares") or 0)
        found.append(
            finding(
                "config-value",
                site(where, f"{draw_spares!r} is not true or false", "draw_spares"),
                hint="write `draw_spares = true` or `draw_spares = false`, with no quotes. The"
                " pages draw the spare conductors until you do",
            )
        )
        draw_spares = STYLE.draw_spares
    if "style" not in data:
        default = _default(drawing, file, found, text)
        return replace(default, style=replace(default.style, draw_spares=draw_spares))
    name = data["style"]
    if isinstance(name, str) and name in PRESETS:
        style = replace(PRESETS[name], draw_spares=draw_spares)
        return Preset(name, style, file, tuple(place(found, reader({str(file): text}))))
    where = Where(str(file), _line_of(text, table, "style") or 0)
    shown = ", ".join(f'"{n}"' for n in PRESETS)
    found.append(
        finding(
            "style-unknown",
            site(where, f"{name!r} is not a style preset", "style"),
            hint=f"write one of {shown}. The pages draw in the {DEFAULT} preset until you do",
        )
    )
    style = replace(STYLE, draw_spares=draw_spares)
    return Preset(DEFAULT, style, file, tuple(place(found, reader({str(file): text}))))


def _default(
    drawing: Path, file: Path | None, found: list[Finding] | None = None, text: str = ""
) -> Preset:
    """Return the preset `us`, with the `style-default` note after the findings of *found*.

    The note points at *file*, the file that names no preset, or else at
    the drawing file.
    """
    hint = (
        f'add `style = "{DEFAULT}"` or `style = "iec"` to {file.name}'
        if file is not None and file.name == "ferrule.toml"
        else f'add `style = "{DEFAULT}"` or `style = "iec"` under `[tool.ferrule]` in'
        " pyproject.toml, or to a ferrule.toml beside the drawing file"
    )
    note = finding(
        "style-default",
        Where(str(file if file is not None else drawing), 0),
        problem=f"no style preset is set, so the pages draw in the {DEFAULT} preset",
        hint=hint,
        level="info",
    )
    texts = {str(file): text} if file is not None else {}
    return Preset(DEFAULT, STYLE, file, tuple(place([*(found or []), note], reader(texts))))


def _broken(file: Path, where: Where, problem: str, text: str) -> Preset:
    """Return the preset `us` with a `config-unreadable` error at *where*."""
    found = finding(
        "config-unreadable",
        where,
        problem=problem,
        hint=f"fix {file.name}. The pages draw in the {DEFAULT} preset until you do",
    )
    return Preset(DEFAULT, STYLE, file, tuple(place([found], reader({str(file): text}))))


def _line_of(text: str, table: str | None, key: str) -> int | None:
    """Return the number of the line of *text* that sets *key* in *table*, or None.

    *table* is the dotted name of a table, such as "tool.ferrule", or None
    for the keys before the first table header. A line that sets
    `table.key` before the first header counts too. When no line does, as
    when an inline table such as `tool = {ferrule = {style = "us"}}` sets
    the key, the first line that writes `key =` before any comment counts.
    """
    current: str | None = None
    dotted = f"{table}.{key}" if table else key
    lines = text.splitlines()
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if header := re.fullmatch(r"\[\s*([^\[\]]+?)\s*\]\s*(#.*)?", stripped):
            current = header[1].replace(" ", "")
            if current == dotted:
                return number
            continue
        if not (assigned := re.match(r"([\w.\-\" ]+?)\s*=", stripped)):
            continue
        name = assigned[1].replace(" ", "").replace('"', "")
        if (current == table and name == key) or (current is None and name == dotted):
            return number
    written = re.compile(rf"(^|[{{,\s]){re.escape(key)}\s*=")
    return next(
        (n for n, line in enumerate(lines, start=1) if written.search(line.split("#", 1)[0])),
        None,
    )
