"""The bill of materials: one line for each part number, with its maker, description and tags.

The maker and the description come from the shop's parts file,
`parts/parts.csv`, in the row keyed by the part number. The file's
`vendor` column is the maker. A catalog row only saves typing: the drawing
says which part each device is, and the file only describes it.
"""

from __future__ import annotations

import csv
import io
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from ferrule.built import BuiltDevice, BuiltProject
from ferrule.carets import place, reader
from ferrule.findings import Finding, Where, finding, site
from ferrule.project import name_order
from ferrule.tables import csv_text

PARTS = Path("parts") / "parts.csv"
_SEARCHED = (
    f"No {PARTS.as_posix()} is in the drawing file's folder or a folder above it, "
    "up to the folder that holds .git."
)

COLUMNS = ("Part", "Type", "Maker", "Description", "Quantity", "Tags", "From the part number")

Row = tuple[str, str, str, str, str, str, str]


@dataclass(frozen=True)
class PartRow:
    """One row of the parts file: a part number, its maker and its description."""

    part: str
    maker: str
    description: str
    line: int


@dataclass
class Catalog:
    """The rows of a parts file by part number, and the findings that reading it made.

    `path` is None when no parts file was found. `read` is False when the
    file could not be read as a parts file, so that it has no rows. A
    finding then says why.
    """

    path: Path | None
    rows: dict[str, PartRow] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    read: bool = False

    @property
    def name(self) -> str:
        """The path of the file, relative to the working folder when it is inside it."""
        if self.path is None:
            return PARTS.as_posix()
        try:
            relative = os.path.relpath(self.path)
        except ValueError:  # another drive on Windows
            return self.path.as_posix()
        return self.path.as_posix() if relative.startswith("..") else Path(relative).as_posix()


def find_parts(drawing: str | Path) -> Path | None:
    """Return the nearest `parts/parts.csv` in the drawing file's folder or a folder above it.

    The search stops at the folder that holds `.git`, the root of the
    repository, after it looks in that folder. So a parts file outside the
    repository never describes its parts.
    """
    for folder in Path(drawing).resolve().parents:
        if (folder / PARTS).is_file():
            return folder / PARTS
        if (folder / ".git").exists():
            return None
    return None


def read_parts(path: Path | None) -> Catalog:
    """Read the parts file at *path*. None is a catalog with no rows.

    The file needs a `part` column. The `vendor` and `description` columns
    may be left out, and their cells may be empty. A column's name may be
    in any case, with spaces around it. A row with an empty part is
    skipped. A part number in two rows is a warning, and the first row
    counts. A file that can't be read, isn't UTF-8 text, isn't CSV that
    the `csv` module reads or has no `part` column is a warning, and the
    catalog has no rows. A quote that is never closed is such a warning
    too, at the line where the quote opens. Each warning names the file.
    """
    catalog = Catalog(path)
    if path is None:
        return catalog
    file = str(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return _unread(catalog, "is not UTF-8 text", "Save it as UTF-8 CSV.")
    except OSError as err:
        reason = err.strerror or type(err).__name__
        return _unread(catalog, f"can't be read: {reason}", "Check its path.")
    # strict= makes a quote that is never closed an error, instead of one cell that holds
    # every later row.
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    records: list[tuple[int, list[str]]] = []
    start = 1
    try:
        for cells in reader:
            records.append((start, cells))
            start = reader.line_num + 1
    except csv.Error as err:
        if "unexpected end of data" in str(err):
            why = f"has a quote on line {start} that is never closed"
            fix = 'Close the quote, or write a quote inside a cell as two: "".'
        else:
            why = f"is not CSV that ferrule can read, from line {start}: {err}"
            fix = "Save it again as CSV from a spreadsheet."
        return _unread(catalog, why, fix, line=start)
    if not records or "part" not in (header := [c.strip().lower() for c in records[0][1]]):
        return _unread(
            catalog,
            "has no part column in its header",
            "Start it with a header row such as part,vendor,description.",
        )
    catalog.read = True
    for line, cells in records[1:]:
        row = dict(zip(header, (cell.strip() for cell in cells), strict=False))
        part = row.get("part", "")
        if not part:
            continue
        if part in catalog.rows:
            catalog.findings.append(
                finding(
                    "part-twice",
                    site(Where(file, line), f"{part} is in {catalog.name} twice"),
                    site(Where(file, catalog.rows[part].line), "first here"),
                    hint=f"Delete one of the two rows of {part}. Until then the first row counts.",
                    level="warning",
                )
            )
            continue
        catalog.rows[part] = PartRow(part, row.get("vendor", ""), row.get("description", ""), line)
    return catalog


def _unread(catalog: Catalog, why: str, fix: str, *, line: int = 1) -> Catalog:
    """Return *catalog* with a warning, at *line* of the parts file, that says why it was not read."""
    assert catalog.path is not None
    catalog.findings.append(
        finding(
            "parts-file",
            site(Where(str(catalog.path), line), f"{catalog.name} {why}"),
            hint=f"{fix} Until then the BOM leaves every maker and description blank.",
            level="warning",
        )
    )
    return catalog


def bom(built: BuiltProject, catalog: Catalog) -> list[Row]:
    """Return a line for each part number of *built*, and for each item that has none.

    A line holds the part number, the device type of each device that uses
    it, such as Click, the part's maker and description from the parts
    file, the number of devices that use it, their tags, and the ratings
    that the build read from the data files under the part number, each
    with its unit. A part number with no row in the parts file has an empty
    maker and description. A device with no part number has a line of its
    own with an empty part, so that the list shows what still needs one.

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
        known = catalog.rows.get(part) if part else None
        rows.append(
            (
                tags[0],
                (
                    part,
                    ", ".join(dict.fromkeys(d.type for d in devices)),
                    known.maker if known else "",
                    known.description if known else "",
                    str(len(devices)),
                    ", ".join(tags),
                    "; ".join(f"{r.name} {r.value:g} {r.unit}" for r in devices[0].ratings),
                ),
            )
        )
    return [row for _, row in sorted(rows, key=lambda r: name_order(r[0]))]


def bom_findings(built: BuiltProject, catalog: Catalog) -> list[Finding]:
    """Return the findings of reading the parts file, and an info for the parts it leaves out.

    When a parts file was read, each part number with no row in it has an
    info. The info points at the `part=` of each device that uses the
    part, in the order of their tags. When no parts file was found, one
    info says so, at the `part=` of the first device by tag that names a part.
    When the file could not be read, its warning says so, and no info
    follows. Each frame shows its source line and caret.
    """
    found = list(catalog.findings)
    parts = [(part, devices) for part, devices in _by_part(built) if part]
    if catalog.path is None and parts:
        first = parts[0][1][0]
        others = len(parts) - 1
        label = "no parts file describes this part" + (
            f" or the {others} other part {'number' if others == 1 else 'numbers'}"
            if others
            else ""
        )
        found.append(
            finding(
                "no-parts-file",
                site(Where(first.file, first.line), label, "part="),
                hint=(
                    f"{_SEARCHED} Add one, or name one with --parts. Until then the BOM "
                    "leaves every maker and description blank."
                ),
                level="info",
            )
        )
    elif catalog.read:
        for part, devices in parts:
            if part in catalog.rows:
                continue
            label = f"{part} has no row in {catalog.name}"
            found.append(
                finding(
                    "part-not-listed",
                    *(
                        site(Where(d.file, d.line), label if i == 0 else "also here", "part=")
                        for i, d in enumerate(devices)
                    ),
                    hint=(
                        f"Add a row for {part} to {catalog.name} with its vendor and "
                        "description. Until then the BOM leaves its maker and description blank."
                    ),
                    level="info",
                )
            )
    return place(found, reader({}))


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


def bom_csv(built: BuiltProject, catalog: Catalog) -> str:
    """Return the BOM of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, bom(built, catalog))
