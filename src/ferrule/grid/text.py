"""Write a grid as text, one line for each track, for a person to read.

Nothing reads this text back. A wire prints as the box-drawing character
of its open sides, and a crossing prints as `┼`, because no wire joins on all
four sides. A glyph's cell prints its text, and the names of its pins in
brackets, unless the text names its one pin already, as "TB:P" does. A `-`
before or after the text says that the W or the E side is open, and a `|`
after it says that the S side is open. A wire number stands before its
cell, with a colon. Each stub has a line under the table.
"""

from __future__ import annotations

from ferrule.grid.cells import Cell, Grid

_WIRES = {
    "EW": "─",
    "NS": "│",
    "ES": "┌",
    "SW": "┐",
    "NE": "└",
    "NW": "┘",
    "NES": "├",
    "NSW": "┤",
    "ESW": "┬",
    "NEW": "┴",
    "N": "╵",
    "E": "╶",
    "S": "╷",
    "W": "╴",
}


def dump(grid: Grid) -> str:
    """Return *grid* as a table of text, with a line of column numbers first."""
    rows = [[_cell(grid, t, c) for c in range(grid.columns)] for t in range(len(grid.tracks))]
    widths = [
        max([len(str(c)), *(len(row[c]) for row in rows)], default=1) for c in range(grid.columns)
    ]
    head = f"sheet {grid.label}: {grid.title}. Rows end in column {grid.end}."
    lines = [head, _line("", [str(c) for c in range(grid.columns)], widths)]
    for t, row in enumerate(rows):
        lines.append(_line(f"{t:>3} {grid.tracks[t].kind:<5}", row, widths))
    for stub in grid.stubs:
        glyph = grid.glyphs[stub.glyph]
        pins = ", ".join(p.pin or "?" for p in stub.pins)
        to = ", ".join(stub.to.names) or stub.to.point
        lines.append(f"{stub.name} stub under {glyph.text} at track {glyph.track}: {pins} to {to}")
    lines += [f"{p.kind} at ({p.track}, {p.column}): {p.text}" for p in grid.problems]
    return "\n".join(line.rstrip() for line in lines) + "\n"


def _line(first: str, texts: list[str], widths: list[int]) -> str:
    return f"{first:<10}" + " ".join(text.ljust(w) for text, w in zip(texts, widths, strict=True))


def _cell(grid: Grid, track: int, column: int) -> str:
    cell = grid.cells.get((track, column))
    if cell is None:
        return ""
    number = f"{cell.number}:" if cell.number else ""
    return number + _token(grid, cell)


def _token(grid: Grid, cell: Cell) -> str:
    if cell.token == "crossing":
        return "┼"
    if cell.token == "wire":
        return _WIRES.get(cell.sides, "?")
    assert cell.glyph is not None
    glyph = grid.glyphs[cell.glyph]
    text = glyph.text
    if glyph.pins and cell.line is not None and cell.line < len(glyph.pins):
        w, e = glyph.pins[cell.line]
        # A text that names its one pin already, as a full bank's "TB:P" does, prints alone.
        if e or not text.endswith(f":{w}"):
            text = f"{text}[{w or ''}{'|' + e if e else ''}]"
    if cell.token in ("name", "arrow"):
        text = f"<{text}>" if cell.token == "name" else f">{text}>"
    if glyph.nc:
        text = "~" + text
    left = "-" if "W" in cell.sides else ""
    right = "-" if "E" in cell.sides else ""
    down = "|" if "S" in cell.sides else ""
    return f"{left}{text}{right}{down}"
