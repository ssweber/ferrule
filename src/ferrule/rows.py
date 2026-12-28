"""The text in a row of a table, which the cover and the table of a strip share.

A row with one line of text is `ROW` grid units high, and each further line
makes it higher.
"""

from __future__ import annotations

from collections.abc import Sequence

from ferrule.scene import Anchor, Font, Text
from ferrule.style import Style

# The height of a row with one line of text, in grid units.
ROW = 2
# The paper between two parts of a page, and between a part and the border, in grid units.
CLEAR = 4
# From one line of a text to the next, as a share of the size of the text.
LEADING = 1.2


def cell(
    x: float,
    y: float,
    lines: Sequence[str],
    role: Font,
    style: Style,
    anchor: Anchor = "start",
    tall: float = 0.0,
) -> list[Text]:
    """Return *lines* at *x*, in the middle of a row *tall* points high whose top is at *y*.

    A row that is lower than its text is as high as the text.
    """
    size = style.types[role].size
    own = height(len(lines), role, style)
    base = y + max(tall - own, 0) / 2 + ROW * style.grid / 2 + size / 3
    return [Text(x, base + n * LEADING * size, line, role, anchor) for n, line in enumerate(lines)]


def height(lines: int, role: Font, style: Style) -> float:
    """Return the height of a row whose text has *lines* lines."""
    return ROW * style.grid + (lines - 1) * LEADING * style.types[role].size
