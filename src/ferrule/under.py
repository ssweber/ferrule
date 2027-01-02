"""What a part prints with its symbol besides the tag of its device, its pins and its description.

`Under` reads six things from the built project: the rating of a part,
the delay that the coil of a timer prints, the positions of the contacts of
a selector switch, the name of a relay in a module, the PLC address of a
channel, and the color of a lamp. The entry of a symbol says whether the
symbol prints a rating (`symbols.Entry.rated`) or a color
(`symbols.Entry.colored`). The layers of `ferrule.grid` read all six here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

from ferrule import symbols
from ferrule.built import BuiltDevice, BuiltProject
from ferrule.positions import Turn
from ferrule.quantities import AmpRange, Amps, Ratio
from ferrule.style import Style

# Application note A00174 of IEC 60617 lists a code for red, yellow, green, blue and white. It
# lists none for amber, so amber prints as a word.
LAMP_TEXTS: Mapping[str, str] = MappingProxyType(
    {
        "lamp_R": "RD",
        "lamp_Y": "YE",
        "lamp_G": "GN",
        "lamp_B": "BU",
        "lamp_W": "WH",
        "lamp_A": "AMBER",
    }
)
"""What a page prints for the color of each lamp whose `symbol=` names a color."""


class Under:
    """The rating, the delay, the positions, the relay's name, the address or the color that each part of a built project prints."""

    def __init__(self, built: BuiltProject, style: Style) -> None:
        self.built = built
        self.style = style
        self.devices = {d.tag: d for d in built.devices}
        self.turns = {
            (d.tag, p.name): p.turn for d in built.devices for p in d.parts if p.turn is not None
        }
        self.relays = {
            (d.tag, p.name): p.relay for d in built.devices for p in d.parts if p.relay is not None
        }
        self.addresses = {
            (d.tag, p.name): p.address
            for d in built.devices
            for p in d.parts
            if p.address is not None
        }
        self.colors = {
            (d.tag, p.name): p.color for d in built.devices for p in d.parts if p.color is not None
        }
        self.ratings = {(p.device, p.part): p.rating for p in built.protections}
        self.delays = {
            (d.tag, mover): text
            for d in built.devices
            for mover, moved in d.moves.items()
            if (text := _delay_text(d, mover, moved))
        }

    def has_figure(self, tag: str | None) -> bool:
        """Say whether device *tag* has a figure of its own, which prints its description."""
        device = self.devices.get(tag) if tag is not None else None
        return device is not None and device.drawn_as == "block"

    def tag_of(self, tag: str | None, part: str | None, text: str) -> str:
        """Return the tag that part *part* of device *tag* prints: the name of its relay, or *text*."""
        return text if tag is None or part is None else self.relays.get((tag, part), text)

    def address_of(self, tag: str, part: str | None) -> str | None:
        """Return the PLC address of part *part* of device *tag*, such as "X001", or None when it states none."""
        return None if part is None else self.addresses.get((tag, part))

    def turn_of(self, tag: str, part: str | None) -> Turn | None:
        """Return the positions that work part *part* of device *tag*, or None when no selector does."""
        return None if part is None else self.turns.get((tag, part))

    def color_of(self, tag: str, part: str | None, symbol: str) -> str | None:
        """Return the color that part *part* of device *tag* prints at *symbol*, such as "GN", or None.

        Only a symbol whose entry is `colored` prints a color. A color with
        no code prints as the drawing states it, in capitals.
        """
        if not symbols.entry(symbol, self.style.symbol_set).colored:
            return None
        if (code := LAMP_TEXTS.get(symbol)) is not None:
            return code
        color = None if part is None else self.colors.get((tag, part))
        return None if color is None else color.upper()

    def rating_of(self, tag: str, part: str | None, symbol: str) -> str | None:
        """Return the rating that part *part* of device *tag* prints at *symbol*, such as "5 A", or None.

        Only a symbol whose entry is `rated` prints a rating, such as a
        fuse, a breaker or an overload. An overload prints the range that
        it can be set to, such as "2.5..4 A". A sensor prints its ratio, such
        as "100:5", or the range that it measures. A coil that moves timed
        contacts prints their delay, such as "OFF DELAY 30 S".
        """
        if part is not None and (delay := self.delays.get((tag, part))) is not None:
            return delay
        if not symbols.entry(symbol, self.style.symbol_set).rated or part is None:
            return None
        amps = self.ratings.get((tag, part))
        if amps is not None:
            return f"{amps:g} A"
        device = self.devices.get(tag)
        for value in device.values if device is not None else ():
            if part not in value.parts:
                continue
            match value.quantity:
                case Amps(amps=float() | int() as stated) if value.kind == "rating":
                    return f"{stated:g} A"
                case AmpRange() | Ratio() as stated:
                    return str(stated)
        return None


def _delay_text(device: BuiltDevice, mover: str, moved: Sequence[str]) -> str:
    """Return the delay of the timed parts of *device* in *moved*, or "" when none is timed.

    *mover* is the coil that moves them. The coil of a contactor with a
    timer block prints "TIMER" before the delay, because the contactor
    itself closes at once.
    """
    parts = {part.name: part for part in device.parts}
    delays = [parts[name].delay for name in moved if name in parts]
    texts = list(dict.fromkeys(str(delay).upper() for delay in delays if delay is not None))
    timer = mover in parts and parts[mover].symbol in ("on_delay_coil", "off_delay_coil")
    return ("" if timer or not texts else "TIMER ") + ", ".join(texts)
