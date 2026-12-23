"""Lay out the texts of `comment()` that a page prints beside its rows.

`lay_comments()` returns the texts that start on one row, one under the
other. Each text is broken into lines for the room that it has. The places
count from where the texts of the page start along the lines, and from the
line of the row across them. `ferrule.labels` says how a text stands there.

`narrowest()` returns the least room that a text can take. A word never
breaks, unless it is wider than `Style.comment_width`. `ferrule.grid.place`
leaves the room and moves each text to its row.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from ferrule import fonts
from ferrule.grid.lists import Row
from ferrule.labels import labels_of
from ferrule.scene import Box, Text
from ferrule.style import Style


def narrowest(texts: Iterable[str], style: Style) -> float:
    """Return the width of the widest word of *texts*, which is at most `Style.comment_width`."""
    words = (piece for text in texts for word in text.split() for piece in _pieces(word, style))
    return max((fonts.text_width(word, "note", style) for word in words), default=0.0)


def lay_comments(texts: Sequence[str], width: float, style: Style) -> list[Row]:
    """Return each of *texts* in lines no wider than *width*, one text under the other.

    The first line of the first text stands at the row. A line break that
    the author typed stays. `Style.row_clear` stands between two texts, so
    that they read as two.
    """
    x, y, anchor = labels_of(style).comment(style)
    step = style.types["note"].size + style.text_gap
    found: list[Row] = []
    for text in texts:
        lines = tuple(
            Text(x, y + k * step, line, "note", anchor)
            for k, line in enumerate(_lines(text, width, style))
        )
        boxes = [fonts.box(line, style) for line in lines]
        left = min(box.x for box in boxes)
        top, bottom = boxes[0].y, boxes[-1].y + boxes[-1].h
        found.append(Row(lines, (), Box(left, top, max(box.w for box in boxes), bottom - top)))
        y += len(lines) * step + style.row_clear
    return found


def _lines(text: str, width: float, style: Style) -> list[str]:
    """Return *text* in lines no wider than *width*. A line that fits stays as the author typed it.

    A blank line prints nothing, so it is left out.
    """
    found: list[str] = []
    for line in filter(str.strip, text.splitlines()):
        if fonts.text_width(line, "note", style) <= width:
            found.append(line)
            continue
        words = " ".join(piece for word in line.split() for piece in _pieces(word, style))
        found += fonts.wrapped(words, "note", width, style)
    return found or [text]


def _pieces(word: str, style: Style) -> list[str]:
    """Return *word* alone, or the pieces of a word that is wider than `Style.comment_width`."""
    if fonts.text_width(word, "note", style) <= style.comment_width:
        return [word]
    pieces = [""]
    for char in word:
        if fonts.text_width(pieces[-1] + char, "note", style) > style.comment_width and pieces[-1]:
            pieces.append("")
        pieces[-1] += char
    return pieces
