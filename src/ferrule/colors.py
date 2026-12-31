"""Read the color of a wire from text, such as "ORG", "Orange" or "WHT/BLU".

`read_color()` reads one color. It accepts the full name, the usual short
forms and the codes of IEC 60757, such as "OG" for orange, in any case. A
wire with a stripe has two colors, the insulation first and then the stripe:
"WHT/BLU", "White-Blue", or the two IEC codes together, "GNYE". Every form of
one color is one `Color`, and it prints as three letters.

`read_colors()` reads the text of a `color=`, which can have one color for
each line, separated by commas as wire numbers are: "BRN,ORG,YEL".

This module imports nothing from ferrule and reports nothing. The recorder
reports text that is no color (`RecordedProject.details`), and
`ferrule.settings` reports it in the shop table of ferrule.toml.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    from ferrule.findings import Where

CircuitKind = Literal[
    "earth",
    "neutral",
    "grounded_dc",
    "power",
    "ac_control",
    "dc_control",
    "outside_ac",
    "outside_dc",
    "outside_neutral",
]
"""A kind of circuit that the build finds itself, as `ShopColors` lists them."""

CIRCUITS: tuple[str, ...] = get_args(CircuitKind)
"""The name of each `CircuitKind`."""

NAMED_HERE = ("drive_signal", "safety_signal")
"""The names for `circuit=` that ferrule documents.

A table that several drawings share can have a line for each, so a line gets no
warning in a drawing that has no such part. `SafetyRelay` names `safety_signal`. A
part class of a drive names `drive_signal` itself.
"""

# Each color as it prints, with its other names. The two-letter codes are those of IEC 60757.
_FORMS: dict[str, tuple[str, ...]] = {
    "BLK": ("BLACK", "BK"),
    "BRN": ("BROWN", "BN"),
    "RED": ("RD",),
    "ORG": ("ORANGE", "ORN", "OG"),
    "YEL": ("YELLOW", "YE"),
    "GRN": ("GREEN", "GN"),
    "BLU": ("BLUE", "BU"),
    "VIO": ("VIOLET", "VLT", "VT", "PURPLE", "PUR", "PPL"),
    "GRY": ("GRAY", "GREY", "GRA", "GY"),
    "WHT": ("WHITE", "WH"),
    "PNK": ("PINK", "PK"),
    "TRQ": ("TURQUOISE", "TUR", "TQ"),
    "TAN": ("TN",),
}
_CODES = {form: code for code, forms in _FORMS.items() for form in (code, *forms)}


@dataclass(frozen=True)
class Color:
    """The color of a wire: its insulation, and its stripe or None.

    Each is one of the codes of three letters, such as "WHT". `str()` writes
    the color as the wire list and the pages print it, such as "WHT/BLU".
    """

    base: str
    stripe: str | None = None

    def __str__(self) -> str:
        return self.base if self.stripe is None else f"{self.base}/{self.stripe}"

    @property
    def ground(self) -> bool:
        """Whether the color is one of a ground wire: green, or green and yellow."""
        return {self.base, self.stripe} in ({"GRN", None}, {"GRN", "YEL"})


@dataclass(frozen=True)
class ShopColors:
    """The color of the wires of each kind of circuit, or None for a kind that has no color.

    `earth` is for the ground wires. `neutral` is for a grounded AC
    conductor, and `grounded_dc` for a grounded DC one. `power` is for an
    ungrounded conductor of a power circuit, AC or DC. `ac_control` and
    `dc_control` are for an ungrounded conductor of a control circuit.

    The next three are for a circuit that stays live when the main
    disconnect is off, except the main feed itself (outside.py).
    `outside_neutral` is for its grounded conductor, AC or DC. `outside_ac`
    and `outside_dc` are for its ungrounded conductors.

    `named` has the color of each kind that a part class names, as in
    `Source("DCM", circuit="drive_signal")`. A kind that the shop states no
    color for is not in it. `places` says where the file writes each of its
    lines, for a finding about one.
    """

    earth: Color | None = None
    neutral: Color | None = None
    grounded_dc: Color | None = None
    power: Color | None = None
    ac_control: Color | None = None
    dc_control: Color | None = None
    outside_ac: Color | None = None
    outside_dc: Color | None = None
    outside_neutral: Color | None = None
    named: Mapping[str, Color | None] = field(default_factory=dict)
    places: Mapping[str, Where] = field(default_factory=dict)

    def has(self, circuit: str) -> bool:
        """Say whether the table has a line for *circuit*, a name that a part class can write."""
        return circuit in CIRCUITS or circuit in self.named

    def of(self, circuit: str) -> Color | None:
        """Return the color of the wires of *circuit*, or None when it has none."""
        return getattr(self, circuit) if circuit in CIRCUITS else self.named.get(circuit)

    @property
    def ordinary(self) -> frozenset[Color | None]:
        """The colors of the circuits that the main switch cuts off, without those in `named`."""
        return frozenset(self.of(name) for name in CIRCUITS if not name.startswith("outside_"))


@dataclass(frozen=True)
class NoColor:
    """Text that is no color. `near` lists what the writer may mean, the nearest color first."""

    text: str
    near: tuple[str, ...]

    @property
    def problem(self) -> str:
        """What a finding says of the text."""
        return f"{self.text!r} is not a color"

    def hint(self, key: str = "", texts: Sequence[str] = ()) -> str:
        """Return what a finding says to write: *key*, such as `color=`, and then one of *texts*.

        Without *texts*, it is one of the colors in `near`.
        """
        if each := texts or self.near:
            return f"write {key}" + " or ".join(f'"{text}"' for text in each)
        return f"write one of {', '.join(_FORMS)}, or two of them for a stripe, such as WHT/BLU"


def read_color(text: str) -> Color | NoColor:
    """Return the color that *text* writes, or a `NoColor` with the nearest ones."""
    words = [word.strip() for word in re.split(r"[/-]", text.upper())]
    if len(words) == 1 and len(words[0]) == 4 and words[0] not in _CODES:
        # Two IEC codes together, such as GNYE.
        pair = [words[0][:2], words[0][2:]]
        words = pair if all(word in _CODES for word in pair) else words
    found = [_CODES.get(word) for word in words]
    match found:
        case [str() as base]:
            return Color(base)
        case [str() as base, str() as stripe] if base != stripe:
            return Color(base, stripe)
    return NoColor(text.strip(), _within(text) or _near(words))


def read_colors(text: str) -> tuple[Color | NoColor, ...]:
    """Return each color of *text*, split at commas as wire numbers are."""
    return tuple(read_color(part) for part in text.split(","))


def color_of_marking(marking: str) -> Color | None:
    """Return the color that a maker's *marking* of a lead or a core names, or None, as for core 18."""
    read = read_color(marking)
    return read if isinstance(read, Color) else None


def near_marking(marking: str) -> tuple[str, ...]:
    """Return the colors that a *marking* that names no color can mean, the nearest first.

    It is empty for a marking that is like no color, and for one with a
    digit, such as "1" or "Blue 1". A maker numbers its leads that way, so
    the marking is right as it stands. So is a marking of up to three
    letters, such as "GND" or "RTD", which are like GRN and RED.
    """
    read = read_color(marking)
    if isinstance(read, Color) or len(marking) <= 3 or any(map(str.isdigit, marking)):
        return ()
    # Two colors with a space between them are the insulation and the stripe of one lead.
    each = [text.replace(",", "/") for text in read.near]
    return tuple(text for text in each if isinstance(read_color(text), Color))


def _within(text: str) -> tuple[str, ...]:
    """Return the colors that *text* names between spaces, such as RED in "RED 18AWG".

    When every word is a color, the text is a list for several lines with no
    commas, and the result is that list with commas.
    """
    words = text.split()
    found = [color for word in words if (color := _CODES.get(word.upper())) is not None]
    if len(found) > 1 and len(found) == len(words):
        return (",".join(found),)
    return tuple(dict.fromkeys(found))


def _near(words: list[str]) -> tuple[str, ...]:
    """Return up to two colors whose names are like *words*, or none when a word is like no color."""
    if len(words) > 2:
        return ()
    each = [
        list(dict.fromkeys(_CODES[m] for m in get_close_matches(word, _CODES, n=3, cutoff=0.6)))
        for word in words
    ]
    if not all(each):
        return ()
    if len(each) == 1:
        return tuple(each[0][:2])
    base, stripe = each[0][0], each[1][0]
    return (base,) if base == stripe else (f"{base}/{stripe}",)
