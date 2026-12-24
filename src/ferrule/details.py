"""What a call states of its wires with `color=`, `gauge=` and `kind=`.

A call can state three details of a wire: its color, its size and the kind of
wire that it is, as in `TS1("22", color="ORG", gauge="14 AWG", kind="high temp")`.
Each is one keyword, and each has a type of its own here:

- `Color` is in `ferrule.colors`.
- `Gauge` is a size in AWG. `read_gauge()` reads it from text, and accepts
  only a size that an ampacity table in the data files lists.
- `WireKind` is any text. ferrule compares two kinds and prints them, and
  reads nothing else from them.

`Details` holds what one call states, with the text and the place of each
keyword. The recorder makes it (`RecordedProject.details`) and reports text
that it can't read. `ferrule.wire_details` decides which wires a detail
covers.

The class of a cable states the size of its cores in its body, as in
`gauge = "18 AWG"`. `class_gauge()` reads that one.
"""

from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

from ferrule.colors import Color
from ferrule.data import listed_size, listed_sizes
from ferrule.findings import PartError

if TYPE_CHECKING:
    from ferrule.findings import Where

Detail = Literal["color", "gauge", "kind"]
"""A detail of a wire that a call can state. It is the keyword without its `=`."""

DETAILS: tuple[Detail, ...] = get_args(Detail)
"""Each `Detail`, in the order that a page prints them."""

EXAMPLES: dict[Detail, str] = {
    "color": 'color="VIO"',
    "gauge": 'gauge="14 AWG"',
    "kind": 'kind="high temp"',
}
"""How a hint writes each detail in an example."""

_AWG = re.compile(r"\s*(\d+(?:/0)?)\s*AWG\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Gauge:
    """The size of a wire. `awg` is the size in AWG, such as "14" or "1/0"."""

    awg: str

    def __str__(self) -> str:
        return f"{self.awg} AWG"


@dataclass(frozen=True)
class WireKind:
    """The kind of a wire, such as "HIGH TEMP". `text` is in capitals, as the pages print it."""

    text: str

    def __str__(self) -> str:
        return self.text


Value = Color | Gauge | WireKind
"""The value of a detail."""


def read_gauge(text: str) -> Gauge | None:
    """Return the size that *text* writes, such as "14 AWG", or None when it writes no size."""
    found = _AWG.fullmatch(text)
    return Gauge(found[1]) if found and listed_size(found[1]) else None


def gauge_hint() -> str:
    """Return what a finding says to write for a `gauge=` that is no size.

    It lists the sizes that exist. When the data files can't tell them, it
    gives only an example.
    """
    sizes = listed_sizes()
    if not sizes:
        return f"write the size in AWG, such as {EXAMPLES['gauge']}"
    return (
        f"write one size in AWG, such as {EXAMPLES['gauge']}. The sizes are "
        f"{', '.join(sizes[:-1])} and {sizes[-1]}"
    )


def class_gauge(cls: type) -> Gauge | None:
    """Return the size that the cable class *cls* states for its cores, or None when it states none.

    A class that names another part number than the class above it doesn't
    inherit the size, because that size describes the other part. It
    inherits the size of a class that names no part, such as one for a whole
    series.

    Raise PartError for a value that is no wire size, and for an annotation,
    which would make the size a keyword of the declaration.
    """
    if "gauge" in inspect.get_annotations(cls):
        raise PartError(
            f"{cls.__name__}.gauge",
            "the annotation makes gauge a keyword of the declaration",
            'write it as a plain class attribute, such as gauge = "18 AWG", with no annotation',
            name="gauge",
        )
    part = next((vars(each)["part"] for each in cls.__mro__ if "part" in vars(each)), None)
    value: object = None
    for each in cls.__mro__:
        own = vars(each)
        if own.get("part") not in (None, part):
            break
        if "gauge" in own:
            value = own["gauge"]
            break
    if value is None and getattr(cls, "gauge", None) is not None:
        # The class would show the size of another part.
        type.__setattr__(cls, "gauge", None)
    read = read_gauge(value) if isinstance(value, str) else None
    if value is not None and read is None:
        raise PartError(
            f"{cls.__name__}.gauge", f"{value!r} is not a wire size", gauge_hint(), name="gauge"
        )
    return read


def read_kind(text: str) -> WireKind | None:
    """Return the kind of wire that *text* names, or None when the text is blank."""
    words = " ".join(text.split())
    return WireKind(words.upper()) if words else None


@dataclass(frozen=True)
class LineValues:
    """The values that one keyword states: one for every line, or one for each line in order.

    Only `color=` can state several. A value is None where the text can't be
    read, and a finding says so. `text` is the value as the file writes it,
    and `where` is the call.
    """

    values: tuple[Value | None, ...]
    text: str
    where: Where

    def of(self, count: int) -> tuple[Value | None, ...] | None:
        """Return the value of each of *count* lines, or None when the number of values is wrong."""
        if len(self.values) == 1:
            return self.values * count
        return self.values if len(self.values) == count else None

    def code(self, detail: Detail) -> str:
        """Return the keyword *detail* as the file writes it, such as `gauge="14 AWG"`."""
        return f"{detail}={json.dumps(self.text, ensure_ascii=False)}"


@dataclass(frozen=True)
class Details:
    """What a call states of its wires. A detail is None when the call doesn't state it."""

    color: LineValues | None = None
    gauge: LineValues | None = None
    kind: LineValues | None = None

    def __bool__(self) -> bool:
        return bool(self.stated)

    @property
    def stated(self) -> tuple[tuple[Detail, LineValues], ...]:
        """Each detail that the call states, with its values."""
        each = ((name, getattr(self, name)) for name in DETAILS)
        return tuple((name, values) for name, values in each if values is not None)

    def over(self, other: Details) -> Details:
        """Return these details, with those of *other* where these state none."""
        return Details(
            self.color or other.color, self.gauge or other.gauge, self.kind or other.kind
        )

    @property
    def words(self) -> list[str]:
        """Each keyword as a drawing file writes it, such as `gauge="14 AWG"`."""
        return [values.code(name) for name, values in self.stated]


NONE_STATED = Details()
"""The details of a call that states none."""
