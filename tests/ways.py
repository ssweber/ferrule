"""The styles that the tests draw pages in, each with the direction of its pages.

The direction of a page is a setting of its style. So a
test that draws a page both ways asks `directed()` for a style of each
direction. `STYLES` holds each preset, and the `iec` preset with level
pages. A project can draw the IEC symbols on a ladder too, so the tests
draw that combination. `WAYS` adds the `us` preset with upright pages.
"""

from __future__ import annotations

from dataclasses import replace

from ferrule.flow import FOOT, LEVEL, UPRIGHT, Flow
from ferrule.style import PRESETS, Paper, Style


def directed(style: Style, flow: Flow) -> Style:
    """Return *style* for pages whose lines run the way of *flow*.

    An upright page has no line numbers, so an upright style gets the
    border with zones alone. Its references then name zones. The foot of
    the page (`Style.foot`) goes with the direction, as it does for a
    ferrule.toml that sets `circuits`.
    """
    border = style.border if flow == LEVEL else "zones"
    foot = style.foot if flow == style.circuits else FOOT[flow]
    return replace(style, circuits=flow, border=border, foot=foot)


def sized(style: Style, width: float | None = None, height: float | None = None) -> Style:
    """Return *style* on pages *width* points wide and *height* points high.

    A side that is None keeps its length.
    """
    paper = Paper(width or style.page_width, height or style.page_height)
    return replace(style, sheet_size=paper, sheet_layout="landscape")


def reading(style: Style, **along: bool) -> Style:
    """Return *style* with each kind of text of *along* turned to read along its line, or level."""
    text = {role: replace(getattr(style.text, role), along=turns) for role, turns in along.items()}
    types = {
        role: replace(getattr(style.types, role), along=turns) for role, turns in along.items()
    }
    return replace(style, text=replace(style.text, **text), types=replace(style.types, **types))


STYLES: dict[str, Style] = {**PRESETS, "iec-level": directed(PRESETS["iec"], LEVEL)}
"""Each preset, and the IEC symbols on level pages."""

WAYS: dict[str, Style] = {**STYLES, "us-upright": directed(PRESETS["us"], UPRIGHT)}
"""Each symbol set in each direction, with the rest of its preset."""
