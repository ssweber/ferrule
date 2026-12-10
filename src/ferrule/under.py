"""The texts that a part prints under its symbol: its rating and its description.

`PRINTED` says which slots a symbol prints, by where the symbol prints the
names of its pins. `Under` reads the rating and the description of each
part from the built project. The layout, the ladder sheet and the layers of
`ferrule.grid` print the same lines, so they read them here.
"""

from __future__ import annotations

from ferrule import symbols
from ferrule.built import BuiltPartRef, BuiltProject
from ferrule.quantities import AmpRange, Amps
from ferrule.style import Style

# The slots that a part prints its texts in on a level sheet, by where its symbol prints its
# pins' names. A terminal prints only its marking. A box prints no description.
PRINTED: dict[symbols.Names, frozenset[symbols.SlotName]] = {
    "outside": frozenset({"tag", "pin", "description", "rail"}),
    "inside": frozenset({"tag", "pin"}),
    "marking": frozenset({"screw"}),
}

# The symbols that print a rating above their description, such as "5 A".
RATED = frozenset({"fuse", "breaker", "overload"})


class Under:
    """The rating and the description that each part of a built project prints under its symbol."""

    def __init__(self, built: BuiltProject, style: Style) -> None:
        self.style = style
        self.devices = {d.tag: d for d in built.devices}
        self.ratings = {(p.device, p.part): p.rating for p in built.protections}

    def texts(self, ref: BuiltPartRef, symbol: str) -> tuple[str, ...]:
        """Return the lines that the part *ref* prints under *symbol*: its rating, then its description.

        A box and a terminal print neither.
        """
        if "description" not in PRINTED[symbols.symbol(symbol, style=self.style).names]:
            return ()
        device = self.devices.get(ref.device)
        under = (self.rating(ref, symbol), device.description if device else None)
        return tuple(text for text in under if text)

    def rating(self, ref: BuiltPartRef, symbol: str) -> str | None:
        """Return the rating to print at a fuse, a breaker or an overload, such as "5 A".

        An overload prints the range that it can be set to, such as "2.5..4 A".
        """
        return self.rating_of(ref.device, ref.part, symbol)

    def rating_of(self, tag: str, part: str | None, symbol: str) -> str | None:
        """Return the rating that part *part* of device *tag* prints at *symbol*, or None.

        `rating()` says which symbols print a rating and what it reads.
        """
        if symbol not in RATED or part is None:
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
