"""The frame of a page: its border, its zone bands, its line numbers and its title band.

`Frame` names the places of a page that depend on the style alone:

- `inner`, the inner rectangle of the border. The zone bands lie around
  it.
- `title`, the band at the foot of the inner rectangle.
- `rows`, the room that the rows of a sheet may take. It starts right of
  the column that prints line numbers beside the left rail, and it ends
  `Style.row_clear` above the title band. The figures of a page stand
  at its right edge.
- `span`, the first and the last line of `rows` that the border numbers.

`border()` returns what the border prints as `Style.border` says
(decisions #180), with the title band (decisions #132). Both `ferrule.ladder`
and `ferrule.grid.page` draw the border of a page with it.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass
from string import ascii_uppercase
from typing import assert_never

from ferrule import xref
from ferrule.scene import Box, Line, Rect, Shape, Text
from ferrule.style import STYLE, Style


@dataclass(frozen=True)
class Frame:
    """The places of a page that depend on the style alone."""

    style: Style = STYLE

    @property
    def inner(self) -> Box:
        """The inner rectangle of the border, one zone band inside the margin."""
        st = self.style
        edge = st.margin + st.zone_band
        return Box(edge, edge, st.page_width - 2 * edge, st.page_height - 2 * edge)

    @property
    def title(self) -> Box:
        """The title band, at the foot of the inner rectangle."""
        inner = self.inner
        tall = self.style.title_height
        return Box(inner.x, inner.y + inner.h - tall, inner.w, tall)

    @property
    def rows(self) -> Box:
        """The room that the rows of a sheet may take.

        Its left side and its top are on the grid, one unit or more inside
        the room that the border leaves. The column of line numbers beside
        the left rail has that room whether the border prints it or not,
        so the setting moves no row.
        """
        st = self.style
        inner = self.inner
        x = _grid(inner.x + st.zone_band, st) + st.grid
        y = _grid(inner.y, st) + st.grid
        return Box(x, y, inner.x + inner.w - x, self.title.y - st.row_clear - y)

    @property
    def span(self) -> tuple[int, int]:
        """The numbers of the first and the last line of `rows` (`xref.line`)."""
        rows = self.rows
        unit = self.style.grid
        last = math.floor(round((rows.y + rows.h) / unit, 9)) * unit
        return xref.line(rows.y, self.style), xref.line(last, self.style)


def border(
    project: str,
    title: str | None,
    label: str,
    continued: bool,
    cited: Collection[int],
    span: tuple[int, int],
    style: Style = STYLE,
) -> list[Shape]:
    """Return the frame of a page, what its bands print as `Style.border` says, and its title band.

    *label* is the number of the page as it prints, such as "4.1".
    *continued* says that the page goes on from the page before it.
    *cited* holds the number of each line of the page that a reference
    names, and *span* the first and the last line that the page numbers.
    """
    st = style
    settings = st.border
    m, w, h = st.margin, st.page_width, st.page_height
    inner = m + st.zone_band
    shapes: list[Shape] = [
        Rect(m, m, w - 2 * m, h - 2 * m, "outline"),
        Rect(inner, inner, w - 2 * inner, h - 2 * inner, "grid"),
    ]
    size = st.types["zone"].size
    col_w = (w - 2 * m) / st.zone_columns
    for i in range(st.zone_columns if settings.columns is not None else 0):
        x = m + i * col_w
        if i:
            shapes += [Line(x, m, x, inner, "grid"), Line(x, h - inner, x, h - m, "grid")]
        text = str(i + 1) if settings.columns == "numbers" else _letters(i)
        cx = x + col_w / 2
        shapes += [
            Text(cx, m + st.zone_band / 2 + size / 3, text, "zone", "middle"),
            Text(cx, h - m - st.zone_band / 2 + size / 3, text, "zone", "middle"),
        ]
    match settings.rows:
        case "letters":
            row_h = (h - 2 * m) / len(st.zone_rows)
            for i, letter in enumerate(st.zone_rows):
                y = m + i * row_h
                if i:
                    shapes += [
                        Line(m, y, inner, y, "grid"),
                        Line(w - inner, y, w - m, y, "grid"),
                    ]
                cy = y + row_h / 2 + size / 3
                shapes += [
                    Text(m + st.zone_band / 2, cy, letter, "zone", "middle"),
                    Text(w - m - st.zone_band / 2, cy, letter, "zone", "middle"),
                ]
        case "lines":
            shapes += _lines(m + st.zone_band / 2, inner, -1, cited, span, st)
            shapes += _lines(w - m - st.zone_band / 2, w - inner, 1, cited, span, st)
        case None:
            pass
        case _:
            assert_never(settings.rows)
    if settings.rail_lines:
        # A column of line numbers inside the frame, left of the left rail.
        edge = inner + st.zone_band
        shapes.append(Line(edge, inner, edge, h - inner - st.title_height, "grid"))
        shapes += _lines(inner + st.zone_band / 2, edge, -1, cited, span, st)
    shapes += _title(project, title, label, continued, st)
    return shapes


def _lines(
    cx: float, edge: float, side: int, cited: Collection[int], span: tuple[int, int], style: Style
) -> list[Shape]:
    """Return the line numbers of a band or column centred on *cx*, with a tick at each line.

    Each tick runs from *edge* into the band: left of it when *side* is
    -1, and right of it when *side* is 1. A number prints at each line of
    *cited*. It also prints at every `line_every`th line, unless a line
    beside that one prints its number, so that two numbers stand a line
    apart only when references name both lines.
    """
    st = style
    every = max(1, st.border.line_every)
    size = st.types["zone"].size
    tick = st.text_gap
    first, last = span
    shapes: list[Shape] = []
    for n in range(first, last + 1):
        y = xref.line_y(n, st)
        shapes.append(Line(edge, y, edge + side * tick, y, "grid"))
        counted = n % every == 0 and n - 1 not in cited and n + 1 not in cited
        if n in cited or counted:
            shapes.append(Text(cx, y + size / 3, f"{n:02d}", "zone", "middle"))
    return shapes


def _title(
    project: str, title: str | None, label: str, continued: bool, style: Style
) -> list[Shape]:
    """Return the title band: the project, the sheet's title and "Sheet n" (decisions #132)."""
    st = style
    inner = st.margin + st.zone_band
    left, right, bottom = inner, st.page_width - inner, st.page_height - inner
    top = bottom - st.title_height
    split1 = left + (right - left) * st.title_split
    split2 = right - st.title_sheet_width
    base = top + st.title_height / 2 + st.types["title"].size / 3
    caption = top + st.types["caption"].size + st.caption_gap
    inset = st.title_inset
    title = title or ""
    if continued:
        # An extra page of a sheet goes on from the sheet before it (decisions #156).
        title = f"{title} (continued)".lstrip()
    return [
        Line(left, top, right, top, "outline"),
        Line(split1, top, split1, bottom, "grid"),
        Line(split2, top, split2, bottom, "grid"),
        Text(left + inset, caption, "PROJECT", "caption"),
        Text(left + inset, base, project, "title"),
        Text(split1 + inset, caption, "TITLE", "caption"),
        Text(split1 + inset, base, title, "title"),
        Text(split2 + inset, caption, "SHEET", "caption"),
        Text(split2 + inset, base, f"Sheet {label}", "title"),
    ]


def _letters(i: int) -> str:
    """Return the letters of zone column *i*, counted from 0: A to Z, then AA, AB and on."""
    head, tail = divmod(i, 26)
    return (_letters(head - 1) if head else "") + ascii_uppercase[tail]


def _grid(x: float, style: Style) -> float:
    """Return *x* moved onto the next line of the grid, or *x* when it is on one."""
    return math.ceil(round(x / style.grid, 9)) * style.grid
