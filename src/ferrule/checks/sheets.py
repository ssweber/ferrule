"""The checks on sheets: a derived number that clashes, and a block on no sheet."""

from __future__ import annotations

from ferrule.findings import Finding, finding, site
from ferrule.project import py_name
from ferrule.resolve import Model
from ferrule.sheets import Drawing, sheet_numbers


def block_sheet(model: Model) -> list[Finding]:
    """Report each block that is used, or partly spare, and that no sheet places.

    A block goes on the first sheet whose `show=` lists it, else on the first
    sheet whose rows name it (decisions #130, #134). A block reached only by
    `.pin()` entries has neither, so a renderer would leave it out. A device
    that nothing uses has `device-unused` instead, and so does one that a
    bare `.unused()` declares fitted and not wired. A block with only some
    pins in `.unused()`, such as a spare card, is fitted and drawn, so it is
    reported here.
    """
    drawing = Drawing(model)
    return [
        finding(
            "block-sheet",
            site(rec.where, f"no row names {rec.tag} and no show= lists it"),
            hint=f"list {py_name(rec.tag)} in the show= of the sheet where it should be drawn",
            level="warning",
        )
        for rec in model.project.devices
        if rec.drawn_as == "block"
        and (
            id(rec) in model.collected.used
            or any(d.device is rec and d.what for d in model.project.unused_decls)
        )
        and drawing.block_sheet(rec) is None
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
