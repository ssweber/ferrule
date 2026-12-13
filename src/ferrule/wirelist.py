"""The from-to wire list: one row per wire of the built project."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ferrule.built import BuiltProject

COLUMNS = ("Wire", "From", "To", "Sheet", "Source")


def wire_list(built: BuiltProject) -> list[tuple[str, str, str, str, str]]:
    """Return a row for each wire of *built*, in the order of `built.wires`.

    The wires of the rows come first, in source order. The wires that a
    block's `ret=` adds come next, in the order of their rows. The wires
    from declarations come last. A row holds the wire number, its two ends,
    the number of the sheet of the row that asks for it, and that row's
    `file:line`. A wire that `ret=` adds has its row's sheet and the line
    that writes `ret=`. A wire from a declaration has no sheet. The jumper
    bars of the banks are parts, not wires, so the list leaves them out.
    """
    return [
        (
            wire.number or "",
            wire.start,
            wire.end,
            "" if wire.sheet is None else str(wire.sheet),
            f"{Path(wire.file).name}:{wire.line}",
        )
        for wire in built.wires
        if wire.kind != "bar"
    ]


def wire_list_csv(built: BuiltProject) -> str:
    """Return the wire list of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    if built.not_clean_note:
        writer.writerow([built.not_clean_note])
    writer.writerow(COLUMNS)
    writer.writerows(wire_list(built))
    return out.getvalue()
