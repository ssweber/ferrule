"""The styles that the tests draw pages in, each with the direction of its pages.

The direction of a page is a setting of its style (decisions #243). So a
test that draws a page both ways asks `directed()` for a style of each
direction. `STYLES` holds each preset, and the `iec` preset with level
pages. A project can draw the IEC symbols on a ladder too, so the tests
draw that combination. `WAYS` adds the `us` preset with upright pages.
"""

from __future__ import annotations

from dataclasses import replace

from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.style import IEC, PRESETS, Style


def directed(style: Style, flow: Flow) -> Style:
    """Return *style* for pages whose lines run the way of *flow*.

    An upright page has no line numbers, so an upright style gets the
    border of the iec preset in place of a border that counts lines. Its
    references then name zones. A style that turns loses its foot rail
    (`Style.foot`), because the depth of that band belongs to its pages.
    """
    border = IEC if flow != LEVEL and style.border.numbered else style.border
    foot = style.foot if flow == style.direction else None
    return replace(style, direction=flow, border=border, foot=foot)


STYLES: dict[str, Style] = {**PRESETS, "iec-level": directed(PRESETS["iec"], LEVEL)}
"""Each preset, and the IEC symbols on level pages."""

WAYS: dict[str, Style] = {**STYLES, "us-upright": directed(PRESETS["us"], UPRIGHT)}
"""Each symbol set in each direction, with the rest of its preset."""
