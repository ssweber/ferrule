"""Say where a label stands beside its line, on a level page and on an upright one.

A text reads from left to right on both pages. So the labels of an upright
page are no turned copy of the labels of a level one, and each `Flow` has
rules of its own. `LABELS` is the one table of them. The placement looks up
the rules of its page once, and it asks no other question about labels.

The rules for the texts of a symbol, such as its tag and its pin names, are
in `ferrule.symbols` (`_level_slots` and `_upright_slots`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ferrule import fonts
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.scene import Text
from ferrule.style import Style

# The angle of a text that reads from the bottom up.
_UP = -90.0


@dataclass(frozen=True)
class Labels:
    """The rules of the labels of one flow.

    `number(middle, across, text, style)` returns wire number *text* of a
    line. *middle* is the middle of the line's run, counted along the
    lines, and *across* is where the line runs.

    `room(style)` returns the least room that a symbol needs before its
    first line, across the lines, for the labels that stand there.

    `end(x, y, style)` returns where the first text past the end of a line
    starts, for a line that ends at (*x*, *y*).
    """

    number: Callable[[float, float, str, Style], Text]
    room: Callable[[Style], float]
    end: Callable[[float, float, Style], tuple[float, float]]


# ── Level ──────────────────────────────────────────────────────────────


def _number_over(middle: float, across: float, text: str, style: Style) -> Text:
    """Return a wire number over its line."""
    return Text(middle, across - style.label_gap, text, "number", "middle")


def _no_room(style: Style) -> float:
    """Return no room. The labels stand over a symbol, and each track grows for the texts that it has."""
    return 0.0


def _end_beside(x: float, y: float, style: Style) -> tuple[float, float]:
    """Return the start of a text whose middle is level with the line.

    The middle of a text is about a third of its size above its baseline.
    """
    return x + style.label_gap, y + style.types["note"].size / 3


# ── Upright ────────────────────────────────────────────────────────────


def _number_beside(middle: float, across: float, text: str, style: Style) -> Text:
    """Return a wire number beside its line, on the side that the pin names are not on.

    It reads up the line, or from left to right when
    `Style.texts.upright_numbers` is "level".
    """
    right = style.texts.upright_pins == "left"
    if style.texts.upright_numbers == "level":
        # The middle of a text is about a third of its size above its baseline.
        y = middle + style.types["number"].size / 3
        if right:
            return Text(across + style.label_gap, y, text, "number", "start")
        return Text(across - style.label_gap, y, text, "number", "end")
    # A turned text reaches from its ascent left of its baseline to its descent right of it.
    tall = fonts.text_box(0, 0, "", "number", "middle", style, _UP)
    if right:
        return Text(across + style.label_gap - tall.x, middle, text, "number", "middle", _UP)
    x = across - style.label_gap - (tall.x + tall.w)
    return Text(x, middle, text, "number", "middle", _UP)


def _room_beside(style: Style) -> float:
    """Return the room for the labels that stand left of a symbol."""
    return style.label_room


def _end_under(x: float, y: float, style: Style) -> tuple[float, float]:
    """Return the start of a text whose top is at the end of the line."""
    return x + style.label_gap, y + style.types["note"].size


LABELS: Mapping[Flow, Labels] = MappingProxyType(
    {
        LEVEL: Labels(_number_over, _no_room, _end_beside),
        UPRIGHT: Labels(_number_beside, _room_beside, _end_under),
    }
)
"""The rules of each flow."""
