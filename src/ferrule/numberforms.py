"""The forms of a wire number that names a place on the pages.

`_FORMS` has a form for each name in `ferrule.style.WireNumbers` except "sequential", whose
numbers name no place. Only this module knows what a form writes. To add one, add its entry
here and its name there. It must write another text for each place and each count. Otherwise
`numbering.first_unused()` skips a number, and the count at that place has a gap.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from ferrule.style import Style


class Place(NamedTuple):
    """The place where the pages first print the number of a wire.

    `page` is the page as it prints, such as "2.1", and `line` the line with its page, such as
    "209" (`ferrule.xref.line_number`).
    """

    page: str
    line: str


class Form(NamedTuple):
    """A form of a wire number.

    `write` returns the number from the place and a count: 1 for the first wire there, 2 for
    the next. `printed` says whether the pages of a style print what the number names. When
    they don't, `lacking` says so, and `hint` says what to change.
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
    """Return the form of the new numbers in *style*, or None when they are in sequence."""
    form = _FORMS.get(style.wire_numbers)
    return form if form is not None and form.printed(style) else None


def not_printed(style: Style) -> Form | None:
    """Return the form that *style* names, when its pages don't print what the number names."""
    return None if form_of(style) is not None else _FORMS.get(style.wire_numbers)
