"""The forms of a wire number that names a place on the pages.

`Style.wire_numbers` has the name of a form. `_FORMS` has the form of each name, and only
this module knows what a form writes. The name "sequential" has no form, because such a
number names no place.

A new form is one entry in `_FORMS`, and its name in `ferrule.style.WireNumbers`. It writes
a number from the `Place` where the wire starts, and from a count: 1 for the first wire
there, 2 for the next. Two places or two counts must never make one text.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from ferrule.style import Style


class Place(NamedTuple):
    """The place where the pages first print the number of a wire.

    `page` is the number of the page as it prints, such as "2" or "2.1". `line` is the number
    of the line with its page, such as "209" (`ferrule.xref.line_number`). `zone` is the row
    and the column of the border, such as ("B", 7).
    """

    page: str
    line: str
    zone: tuple[str, int]


class Form(NamedTuple):
    """A form of a wire number.

    `write` returns the number from the place and the count there. `printed` says whether the
    pages of a style print what the number names. When they don't, the wires are numbered in
    sequence. `lacking` and `hint` then say why, and what to change.
    """

    write: Callable[[Place, int], str]
    printed: Callable[[Style], bool]
    lacking: str
    hint: str


def _by_line(place: Place, count: int) -> str:
    """Return "2091" for the first wire on line 209, and "209-10" for the tenth."""
    return f"{place.line}{count}" if count < 10 else f"{place.line}-{count}"


_FORMS: dict[str, Form] = {
    "line": Form(
        _by_line,
        lambda style: style.has_lines,
        "the pages have no line numbers",
        'write `border = "hundreds"`. Pages with vertical circuits can\'t have line numbers, so '
        'they need `circuits = "horizontal"` too',
    ),
}


def form_of(style: Style) -> Form | None:
    """Return the form that *style* names, or None for numbers in sequence."""
    return _FORMS.get(style.wire_numbers)
