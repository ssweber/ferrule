"""The checks on sheets: a derived number that clashes, and an unknown symbol."""

from __future__ import annotations

from ferrule.findings import Finding, Where, finding, site
from ferrule.model import Model
from ferrule.sheets import sheet_numbers
from ferrule.symbols import NAMES


def symbol_unknown(model: Model) -> list[Finding]:
    """Report each `symbol=` that the symbol set does not have, once for each device type.

    The finding points at the line of the type that makes the part. The
    ladder sheet draws such a part as a box.
    """
    first: dict[tuple[str, str], Where] = {}
    for rec in model.project.devices:
        for part in rec.parts.values():
            if part.symbol not in NAMES:
                first.setdefault((rec.type, part.symbol), part.declared)
    return [
        finding(
            "symbol-unknown",
            site(
                where, f'the type {kind} has symbol="{symbol}", which the symbol set does not have'
            ),
            hint='use a symbol= that ferrule has, such as "contact" or "coil". '
            "https://pyrung.com/ferrule/devices/symbols/ shows them all. "
            "Until then, the sheet draws the part as a box",
            level="warning",
        )
        for (kind, symbol), where in sorted(first.items())
    ]


def sheet_clash(model: Model) -> list[Finding]:
    """Report each sheet without `number=` whose number another sheet has too.

    A sheet without `number=` takes one more than the sheet before it. Three
    such sheets before `number=4` would take 2, 3 and 4, and the third would
    clash with the stated 4. The finding is on the sheet without `number=`.
    It names the first sheet that states the number, if one does. Otherwise
    it names the first earlier sheet without `number=`, so a clash between
    two such sheets gives one finding, on the later one. Two sheets that
    both state a number are reported when the file is recorded, not here.
    """
    sheets = model.project.sheets
    numbered = sheet_numbers(sheets)
    found: list[Finding] = []
    for i, (sheet, (number, origin)) in enumerate(zip(sheets, numbered, strict=True)):
        if origin != "derived":
            continue
        same = [j for j, (n, _) in enumerate(numbered) if n == number and j != i]
        stated = [j for j in same if numbered[j][1] == "stated"]
        earlier = [j for j in same if j < i]
        if not stated and not earlier:
            continue
        other = sheets[(stated or earlier)[0]]
        found.append(
            finding(
                "sheet-number",
                site(sheet.where, f"without number=, this sheet would be {number}", "Sheet"),
                site(
                    other.where,
                    f"this sheet is {number}"
                    if other.title is None
                    else f"{other.title!r} is {number}",
                ),
                hint="give one of these sheets a number= that no other sheet has. Until then, this sheet gets a free number",
            )
        )
    return found
