"""Lay out the contact list of a coil: a line of text and a picture for each contact that the coil moves.

A line has the pin on one side of the contact, the contact's symbol drawn
small, the pin on the other side, and the references to the places where
the rows draw the contact:

```text
  1L1 --/ -- 2T1  (2-08)
   53 --/ -- 54   (4-41)
   61 --|/-- 62
```

A list of references that is wider than `Style.comment_width` takes more
lines, one under the other. The lines read from left to right on every page.
The columns of the lists of one page are equally wide, so the lists of a level page stand in line
under each other.

`lay_list()` returns each line with its place, from the end of the line that
the coil stands on. `ferrule.labels.LABELS` says where the first contact
stands from there. `ferrule.grid.place` leaves the room and moves each list
to its coil.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ferrule import fonts, symbols
from ferrule.coils import Moved
from ferrule.grid.symbol import picture
from ferrule.labels import labels_of
from ferrule.scene import Box, Shape, Text
from ferrule.style import Style

Listed = tuple[Moved, str]
"""A contact, and the text of its references, or "" for a contact that has none."""


@dataclass(frozen=True)
class Widths:
    """The width of each column of the lists of a page: the first pin, the picture and the second pin."""

    first: float = 0.0
    picture: float = 0.0
    last: float = 0.0


@dataclass(frozen=True)
class Row:
    """One line of a list: its texts, the shapes of its picture and the box of them all.

    The references are the last of `texts`, in the role "xref", with one
    text for each line of them. A contact with no reference has no such text.

    The text of a `comment()` is a `Row` too (`ferrule.grid.comments`). It
    has a `Text` for each of its lines and no shapes.
    """

    texts: tuple[Text, ...]
    shapes: tuple[Shape, ...]
    box: Box

    def moved(self, x: float, y: float) -> Row:
        """Return the line moved by *x* and *y*."""
        return Row(
            tuple(replace(text, x=text.x + x, y=text.y + y) for text in self.texts),
            tuple(symbols.move(shape, x, y) for shape in self.shapes),
            replace(self.box, x=self.box.x + x, y=self.box.y + y),
        )


def column_widths(contacts: Iterable[Moved], style: Style) -> Widths:
    """Return the columns that the lists of *contacts* need on one page."""
    found = Widths()
    for each in contacts:
        first, last = (fonts.text_width(pin, "pin", style) for pin in each.pins)
        found = Widths(
            max(found.first, first),
            max(found.picture, picture(each.symbol, each.nc, style).width),
            max(found.last, last),
        )
    return found


def lay_list(listed: Sequence[Listed], wide: Widths, style: Style) -> list[Row]:
    """Return the lines of one list, from the place where the line of its coil ends.

    The distance between two lines is the size of a reference plus two times
    `text_gap`. It is larger where a picture needs more, such as the mark
    of a timed contact.
    """
    gap = style.text_gap
    step = style.types["xref"].size + 2 * gap
    flat = [_line(contact, text, wide, style) for contact, text in listed]
    if not flat:
        return []
    to_end = wide.first + gap + wide.picture
    x, y = labels_of(style).listed(to_end, -flat[0].box.y, style)
    found: list[Row] = []
    for k, row in enumerate(flat):
        if k:
            before = flat[k - 1].box
            y += max(step, before.y + before.h + gap - row.box.y)
        found.append(row.moved(x, y))
    return found


def _line(contact: Moved, text: str, wide: Widths, style: Style) -> Row:
    """Return the line of *contact* with its left edge at x = 0 and the line of its picture at y = 0."""
    gap = style.text_gap
    # The middle of a text is about a third of its size above its baseline.
    pin, ref = (style.types[role].size / 3 for role in ("pin", "xref"))
    drawn = picture(contact.symbol, contact.nc, style)
    start = wide.first + gap
    end = start + wide.picture + gap
    first, last = contact.pins
    texts = [
        Text(wide.first, pin, first, "pin", "end"),
        Text(end, pin, last, "pin"),
    ]
    if text:
        at, step = end + wide.last + style.label_gap, style.types["xref"].size + gap
        lines = fonts.wrapped(text, "xref", style.comment_width, style)
        texts += [Text(at, ref + k * step, line, "xref") for k, line in enumerate(lines)]
    shapes = tuple(symbols.move(shape, start, 0) for shape in drawn.shapes)
    boxes = [fonts.box(each, style) for each in texts]
    boxes.append(symbols.ink(list(shapes), style))
    left, top = min(box.x for box in boxes), min(box.y for box in boxes)
    right, bottom = max(box.x + box.w for box in boxes), max(box.y + box.h for box in boxes)
    return Row(tuple(texts), shapes, Box(left, top, right - left, bottom - top))
