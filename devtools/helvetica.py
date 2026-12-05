"""Write src/ferrule/data/helvetica.toml from ReportLab's width and encoding files.

The files are read as data with ast, never imported or run. Unpack the
reportlab 5.1.3 wheel from PyPI into a folder of its own, then run:

    uv run python devtools/helvetica.py <folder>/reportlab/pdfbase src/ferrule/data/helvetica.toml
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

HEADER = [
    "# The advance width of each character of Helvetica and Helvetica-Bold, in thousandths",
    "# of the font size. The widths are Adobe's, from the Core14 font metrics that ReportLab",
    "# ships. Each row maps one character of the Windows-1252 encoding, by its glyph name in",
    "# ReportLab's WinAnsiEncoding table, to the width of that glyph in each font. The rows",
    "# were written by devtools/helvetica.py from the four source files below, not typed by",
    "# hand.",
    "#",
    "# The Core14 AFM files that the widths come from carry this notice:",
    "#",
    "#   Copyright (c) 1985, 1987, 1989, 1990, 1997 Adobe Systems Incorporated.  All Rights",
    "#   Reserved.",
    "#",
    "# Adobe's terms for those files, from the MustRead.html that comes with them:",
    "#",
    "#   This file and the 14 PostScript(R) AFM files it accompanies may be used,",
    "#   copied, and distributed for any purpose and without charge, with or without",
    "#   modification, provided that all copyright notices are retained; that the",
    "#   AFM files are not distributed without this file; that all modifications",
    "#   to this file or any of the AFM files are prominently noted in the modified",
    "#   file(s); and that this paragraph is not modified. Adobe Systems has no",
    "#   responsibility or obligation to support the use of the AFM files.",
    "#",
    "# This file is not an AFM file. It holds only the widths, the ascent and the descent,",
    "# as ReportLab lists them.",
    "",
    "[sources.reportlab-helvetica]",
    'publisher = "ReportLab Inc."',
    'title = "reportlab 5.1.3: pdfbase/_fontdata_widths_helvetica.py, '
    '_fontdata_widths_helveticabold.py, _fontdata_enc_winansi.py and _fontdata.py"',
    'page = "widths, WinAnsiEncoding, ascent_descent"',
    "retrieved = 2026-12-05",
    'url = "https://pypi.org/project/reportlab/5.1.3/"',
    "",
]


def literal(base: Path, name: str, var: str) -> object:
    """Return the value assigned to *var* in the file *name*, read without running it."""
    tree = ast.parse((base / name).read_text(encoding="latin-1"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == var
        ):
            return ast.literal_eval(node.value)
    raise KeyError(var)


def main() -> int:
    base, out = Path(sys.argv[1]), Path(sys.argv[2])
    regular = literal(base, "_fontdata_widths_helvetica.py", "widths")
    bold = literal(base, "_fontdata_widths_helveticabold.py", "widths")
    encoding = literal(base, "_fontdata_enc_winansi.py", "WinAnsiEncoding")
    extents = literal(base, "_fontdata.py", "ascent_descent")
    assert isinstance(regular, dict) and isinstance(bold, dict)
    assert isinstance(encoding, (list, tuple)) and isinstance(extents, dict)
    lines = [*HEADER, "[widths]", 'columns = ["char", "glyph", "regular", "bold", "source"]']
    lines.append("rows = [")
    for code, glyph in enumerate(encoding):
        # Control characters, and DEL, which TOML does not allow in a string, print nothing.
        if code < 32 or code == 127 or glyph is None:
            continue
        try:
            char = bytes([code]).decode("cp1252")
        except UnicodeDecodeError:
            continue
        if glyph not in regular or glyph not in bold:
            continue
        text = json.dumps(char, ensure_ascii=not char.isprintable())
        lines.append(
            f'    [{text}, "{glyph}", {regular[glyph]}, {bold[glyph]}, "reportlab-helvetica"],'
        )
    lines += [
        "]",
        "",
        "# How far each font reaches above and below the baseline, in thousandths of the size.",
        "[extents]",
        'columns = ["font", "ascent", "descent", "source"]',
        "rows = [",
    ]
    for font in ("Helvetica", "Helvetica-Bold"):
        up, down = extents[font]
        lines.append(f'    ["{font}", {up}, {down}, "reportlab-helvetica"],')
    lines.append("]")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
