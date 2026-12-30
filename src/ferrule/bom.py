"""The bill of materials: one line for each part number, with its devices and tags.

The Maker and Description columns hold the maker and the short description
that the part's class states.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from ferrule.built import BuiltBar, BuiltDevice, BuiltProject, BuiltTerminalPart
from ferrule.project import name_order
from ferrule.tables import csv_text

COLUMNS = ("Part", "Type", "Maker", "Description", "Quantity", "Tags")

Row = tuple[str, str, str, str, str, str]


def bom(built: BuiltProject) -> list[Row]:
    """Return a line for each part number of *built*, and for each item that has none.

    A line holds the part number, and the generic type of each device that
    uses it, such as PlcModule for a `C0_04THM`. It holds the maker and the
    short description that the class of its first device states, or empty
    cells where the class states none. Then come the number of devices that
    use it and their tags. A device with no part number has a line of its
    own with an empty part, so that the list shows what still needs one.

    A terminal block of a part class, such as each of `KN_T12(10)`, is
    counted on the line of the order number of its color, with the tags of
    its strips. A block counts once, whatever its number of levels.
    The bars of a bank of such terminals are counted on the line of each
    bar's part number, with the tags of their banks, such as TB2:P. They
    cover the whole bank, in the sizes that the part lists.
    A strip with blocks that have no part has a line with an empty part,
    which counts those blocks. It is empty in that column when the strip
    lists no terminals. The bars of a bank whose terminals have no part, or
    whose part lists no bars, have a line with an empty part too, so that
    none of them drops off the list. Each cable has a line of its own too,
    with the part facts that its class states, or empty cells. When the class
    of a cable or of a cordset states the size of the cores and no
    description, the size stands in the Description cell. A
    strip whose class states a part, such as a ZIPLink module, is one part,
    with its facts and a quantity of 1. The lines come in the order of their
    first tag.

    A device that ships with another, because the other's part class mounts
    it, is not ordered on its own. Its line comes after the
    line of that device, with an empty quantity. The Tags column says what
    is included: "4 included with R5-8" for the four relays of an RS4N-DE.
    A device that has a tag of its own is named by it instead of counted.
    """
    rows: list[tuple[str, Row]] = []
    # The terminals and the bars of each part number, with the tag of each strip or bank.
    terminals: dict[str, list[tuple[str, BuiltTerminalPart]]] = {}
    bars: dict[str, list[tuple[str, BuiltTerminalPart, BuiltBar]]] = {}
    for strip in sorted(built.strips, key=lambda s: name_order(s.tag)):
        if strip.part is not None:
            # A module bought whole is one part, such as a ZIPLink module.
            facts = (strip.part, "Strip", strip.maker or "", strip.catalog or "", "1")
            rows.append((strip.tag, (*facts, strip.tag)))
            continue
        # The terminals at one position are levels of one block, which is one piece.
        blocks = {t.position: t for t in reversed(strip.terminals)}
        pieces = [t for t in strip.terminals if t is blocks[t.position]]
        bare = [t for t in pieces if t.terminal_part is None]
        if bare or not strip.terminals:
            count = str(len(bare)) if bare else ""
            rows.append((strip.tag, ("", "Strip", "", "", count, strip.tag)))
        for t in pieces:
            if t.terminal_part is not None and t.order is not None:
                terminals.setdefault(t.order, []).append((strip.tag, t.terminal_part))
        banks = [t.bank for t in strip.terminals if t.bank is not None]
        for bank in dict.fromkeys(b for b in banks if banks.count(b) > 1):
            tag = f"{strip.tag}:{bank}"
            own = [bar for bar in strip.bars if bar.bank == bank]
            rated = next(t.terminal_part for t in strip.terminals if t.bank == bank)
            if not own or rated is None:
                rows.append((tag, ("", "Jumper bars", "", "", "1", tag)))
                continue
            for bar in own:
                bars.setdefault(bar.part, []).append((tag, rated, bar))
    for part, uses in terminals.items():
        rated = uses[0][1]
        tags = list(dict.fromkeys(tag for tag, _ in uses))
        facts = (part, rated.generic, rated.maker or "", rated.catalog or "", str(len(uses)))
        rows.append((tags[0], (*facts, ", ".join(tags))))
    for part, uses in bars.items():
        rated, bar = uses[0][1], uses[0][2]
        tags = list(dict.fromkeys(tag for tag, _, _ in uses))
        # The part class gives only the number of poles, so the line says no more than that.
        what = f"{bar.poles}-pole jumper bar"
        facts = (part, "Jumper bar", rated.maker or "", what, str(len(uses)))
        rows.append((tags[0], (*facts, ", ".join(tags))))
    for cable in built.cables:
        part, maker = cable.part or "", cable.maker or ""
        catalog = cable.catalog or cable.gauge or ""
        rows.append((cable.tag, (part, "Cable", maker, catalog, "1", cable.tag)))
    every = _every(built.devices)
    for part, devices in _by_part([d for d in every if d.included_with is None]):
        # A device with no tag that takes none is counted, and its placeholder is not listed.
        tags = list(dict.fromkeys(d.tag for d in devices if d.tagged))
        first = tags[0] if tags else devices[0].tag
        rows.append((first, _line(part, devices, str(len(devices)), ", ".join(tags))))
    # A line for what ships with a device comes after the device's own line.
    included: dict[tuple[str, str], list[BuiltDevice]] = {}
    for device in every:
        if device.included_with is not None:
            included.setdefault((device.included_with, device.part or ""), []).append(device)
    for (host, part), devices in included.items():
        tags = [d.tag for d in devices if d.tag != host]
        what = ", ".join(dict.fromkeys(tags)) if tags else str(len(devices))
        rows.append((host, _line(part, devices, "", f"{what} included with {host}")))
    return [row for _, row in sorted(rows, key=lambda r: name_order(r[0]))]


def _line(part: str, devices: list[BuiltDevice], quantity: str, tags: str) -> Row:
    """Return the BOM line of *part* for *devices*, with *quantity* and *tags* as given."""
    return (
        part,
        ", ".join(dict.fromkeys(d.generic for d in devices)),
        devices[0].maker or "",
        devices[0].catalog or devices[0].gauge or "",
        quantity,
        tags,
    )


def _every(devices: Iterable[BuiltDevice]) -> list[BuiltDevice]:
    """Return *devices* and the devices fitted in each, such as the relays of a relay module."""
    return [each for d in devices for each in (d, *_every(d.fitted))]


def _by_part(devices: list[BuiltDevice]) -> Iterator[tuple[str, list[BuiltDevice]]]:
    """Yield each part number with its *devices* in the order of their tags, then each device with none.

    A device with no part number comes with "" as its part.
    """
    devices = sorted(devices, key=lambda d: name_order(d.tag))
    parts: dict[str, list[BuiltDevice]] = {}
    for device in devices:
        if device.part is not None:
            parts.setdefault(device.part, []).append(device)
    yield from parts.items()
    yield from (("", [d]) for d in devices if d.part is None)


def bom_csv(built: BuiltProject) -> str:
    """Return the BOM of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors. The list of a draft has
    no such row, because no part depends on what `ferrule lock` locks.
    """
    return csv_text(built, COLUMNS, bom(built), picks=False)
