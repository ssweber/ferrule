"""The rating that a part prints under its symbol, above its description.

`Under` reads the rating of each part from the built project. The entry of
a symbol says whether the symbol prints one (`symbols.Entry.rated`). The
layers of `ferrule.grid` read the rating here.
"""

from __future__ import annotations

from ferrule import symbols
from ferrule.built import BuiltProject
from ferrule.quantities import AmpRange, Amps
from ferrule.style import Style


class Under:
    """The rating that each part of a built project prints under its symbol."""

    def __init__(self, built: BuiltProject, style: Style) -> None:
        self.style = style
        self.devices = {d.tag: d for d in built.devices}
        self.ratings = {(p.device, p.part): p.rating for p in built.protections}

    def rating_of(self, tag: str, part: str | None, symbol: str) -> str | None:
        """Return the rating that part *part* of device *tag* prints at *symbol*, such as "5 A", or None.

        Only a symbol whose entry is `rated` prints a rating, such as a
        fuse, a breaker or an overload. An overload prints the range that
        it can be set to, such as "2.5..4 A".
        """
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
                case AmpRange() as setting if value.kind == "setting":
                    return str(setting)
        return None
