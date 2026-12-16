"""The bill of materials: one line for each part number, with its devices and tags.

The Maker and Description columns hold the maker and the short description
that the part's class states (decisions #209).
"""

from __future__ import annotations

from collections.abc import Iterator

from ferrule.built import BuiltDevice, BuiltProject
from ferrule.project import name_order
from ferrule.tables import csv_text

COLUMNS = ("Part", "Type", "Maker", "Description", "Quantity", "Tags", "From the part number")

Row = tuple[str, str, str, str, str, str, str]


def bom(built: BuiltProject) -> list[Row]:
    """Return a line for each part number of *built*, and for each item that has none.

    A line holds the part number, and the generic type of each device that
    uses it, such as PlcModule for a `C0_04THM`. It holds the maker and the
    short description that the class of its first device states, or empty
    cells where the class states none. Then come the number of devices that
    use it, their tags, and the ratings that the build read from the data
    files under the part number, each with its unit. A device with no part
    number has a line of its own with an empty part, so that the list shows
    what still needs one.

    A strip, the jumper bars of each bank and a cable have no part number
    in the drawing. Each has a line with an empty part, so that none of
    them drops off the list. A strip's line counts the terminals that its
    declaration lists, and is empty in that column when it lists none. A
    bank's line is for one set of bars across the whole bank, such as
    TB2:P. The lines come in the order of their first tag.
    """
    rows: list[tuple[str, Row]] = []
    for strip in built.strips:
        count = str(len(strip.terminals)) if strip.terminals else ""
        rows.append((strip.tag, ("", "Strip", "", "", count, strip.tag, "")))
        banks = [t.bank for t in strip.terminals if t.bank is not None]
        for bank in dict.fromkeys(b for b in banks if banks.count(b) > 1):
            tag = f"{strip.tag}:{bank}"
            rows.append((tag, ("", "Jumper bars", "", "", "1", tag, "")))
    for cable in built.cables:
        rows.append((cable.tag, ("", "Cable", "", "", "1", cable.tag, "")))
    for part, devices in _by_part(built):
        tags = [d.tag for d in devices]
        rows.append(
            (
                tags[0],
                (
                    part,
                    ", ".join(dict.fromkeys(d.generic for d in devices)),
                    devices[0].maker or "",
                    devices[0].catalog or "",
                    str(len(devices)),
                    ", ".join(tags),
                    "; ".join(f"{r.name} {r.value:g} {r.unit}" for r in devices[0].ratings),
                ),
            )
        )
    return [row for _, row in sorted(rows, key=lambda r: name_order(r[0]))]


def _by_part(built: BuiltProject) -> Iterator[tuple[str, list[BuiltDevice]]]:
    """Yield each part number with its devices in the order of their tags, then each device with none.

    A device with no part number comes with "" as its part.
    """
    devices = sorted(built.devices, key=lambda d: name_order(d.tag))
    parts: dict[str, list[BuiltDevice]] = {}
    for device in devices:
        if device.part is not None:
            parts.setdefault(device.part, []).append(device)
    yield from parts.items()
    yield from (("", [d]) for d in devices if d.part is None)


def bom_csv(built: BuiltProject) -> str:
    """Return the BOM of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, bom(built))
