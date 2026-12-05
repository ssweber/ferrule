"""The check for a sheet whose derived number another sheet has too."""

from __future__ import annotations

from ferrule.findings import Finding, finding, site
from ferrule.resolve import Model
from ferrule.sheets import sheet_numbers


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
                site(sheet.where, f"without number=, this sheet is {number}", "Sheet"),
                site(
                    other.where,
                    f"this sheet is {number} too"
                    if other.title is None
                    else f"{other.title!r} is {number} too",
                ),
                hint="give one of these sheets a number= that no other sheet has",
            )
        )
    return found
