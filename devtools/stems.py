"""Write src/ferrule/data/stems.toml from the two Liberation Sans font files.

Liberation Sans has the advance widths of Helvetica, so it stands in for
Helvetica, whose outlines Adobe does not publish. The stem of a letter is
the width of the capital I, which in this font is one upright bar. The
script reads the fonts with fontTools, which ferrule does not depend on.
Download liberation-fonts-ttf-2.1.5 from the release page of that
version, unpack it into a folder of its own, then run:

    uv run --with fonttools python devtools/stems.py <folder> src/ferrule/data/stems.toml

The script writes the version that it reads from the fonts into the title
and the URL of the source, and the day of the run as the day the fonts
were retrieved.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from fontTools.ttLib import TTFont

RELEASES = "https://github.com/liberationfonts/liberation-fonts/releases/tag"
FILES = {"regular": "LiberationSans-Regular.ttf", "bold": "LiberationSans-Bold.ttf"}

HEADER = [
    "# The stem of a letter of the drawing's font, as a share of the font size: the width of",
    "# the capital I. ferrule measures text in Helvetica (helvetica.toml). Liberation Sans",
    "# has Helvetica's advance widths, and its outlines are published, so its stems stand in",
    "# for Helvetica's. devtools/stems.py wrote the rows from the two font files of the",
    "# source below. Nobody typed them. The font files are not in this repo.",
    "#",
    "# Liberation Sans is licensed under the SIL Open Font License, Version 1.1. This file",
    "# holds only measurements of its glyphs.",
]


def main(folder: Path, out: Path) -> None:
    """Measure the capital I of each font in *folder* and write the table to *out*."""
    rows = []
    versions = set()
    for weight, name in FILES.items():
        font = TTFont(folder / name)
        versions.add((font["name"].getDebugName(5) or "").removeprefix("Version ").split(";")[0])
        glyph = font["glyf"][font.getBestCmap()[ord("I")]]
        em = font["head"].unitsPerEm
        rows.append(f'    ["{weight}", {glyph.xMax - glyph.xMin}, {em}, "liberation-sans"],')
    (version,) = versions
    lines = [
        *HEADER,
        "",
        "[sources.liberation-sans]",
        'publisher = "Liberation Fonts project"',
        f'title = "Liberation Sans {version}: LiberationSans-Regular.ttf'
        ' and LiberationSans-Bold.ttf"',
        'page = "glyph I, glyf table; unitsPerEm, head table"',
        f"retrieved = {date.today().isoformat()}",
        f'url = "{RELEASES}/{version}"',
        "",
        "[stems]",
        'columns = ["font", "stem", "em", "source"]',
        "rows = [",
        *rows,
        "]",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
