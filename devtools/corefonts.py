"""Write src/ferrule/data/corefonts.toml from Adobe's metrics files of the standard PDF fonts.

The matplotlib wheel holds these files. Unpack the matplotlib 3.11.2 wheel from PyPI
into a folder of its own, then run:

    uv run python devtools/corefonts.py <folder>/matplotlib/mpl-data/fonts/pdfcorefonts src/ferrule/data/corefonts.toml

pypdf has Adobe's list of the character that each glyph name stands for.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

from pypdf._codecs.adobe_glyphs import adobe_glyphs

HEADER = """\
# What a PDF file states about the standard fonts that `ferrule build` sets its text in, the
# characters that it takes from the font Symbol, and the letters of Helvetica that Windows-1252
# lacks. The numbers are Adobe's, in thousandths of the font size, from the Core14 font metrics
# that matplotlib ships.
# devtools/corefonts.py wrote the rows from the three files of the source below.
# Nobody typed them.
#
# The Core14 AFM files that the numbers come from carry this notice:
#
#   Copyright (c) 1985, 1987, 1989, 1990, 1997 Adobe Systems Incorporated.  All Rights
#   Reserved.
#
# Adobe's terms for those files, from the readme.txt that comes with them:
#
#   This file and the 14 PostScript(R) AFM files it accompanies may be used,
#   copied, and distributed for any purpose and without charge, with or without
#   modification, provided that all copyright notices are retained; that the
#   AFM files are not distributed without this file; that all modifications
#   to this file or any of the AFM files are prominently noted in the modified
#   file(s); and that this paragraph is not modified. Adobe Systems has no
#   responsibility or obligation to support the use of the AFM files.
#
# This file is not an AFM file. It holds only the numbers that ferrule reads.

[sources.matplotlib-afm]
publisher = "Adobe Systems Incorporated"
title = "Core14 font metrics, in matplotlib 3.11.2: Helvetica.afm, Helvetica-Bold.afm and Symbol.afm"
page = "FontBBox, CapHeight and StdVW; the C, WX and N of each character"
retrieved = 2026-12-23
url = "https://pypi.org/project/matplotlib/3.11.2/"

# The box around every glyph of a font, the height of a capital, and the width of a stem.
[descriptors]
columns = ["font", "left", "bottom", "right", "top", "cap_height", "stem", "source"]
rows = ["""

SYMBOL = """\
]

# Each character that the font Symbol has and Windows-1252 lacks, with its code in
# the font's own encoding, its glyph name and its width.
[symbol]
columns = ["char", "code", "glyph", "width", "source"]
rows = ["""

LETTERS = """\
]

# Each character that Helvetica has and that Windows-1252 and the table above lack, with its
# glyph name and its width in Helvetica and in Helvetica-Bold. Adobe's own encoding of the
# fonts gives most of them no code.
[letters]
columns = ["char", "glyph", "regular", "bold", "source"]
rows = ["""

# Adobe's list of glyph names gives one character to each glyph. These glyphs stand for a
# second character too: the Greek letters Δ and μ beside the increment and the micro sign, and
# the Romanian Ț and ț, with a comma, beside Ţ and ţ, with a cedilla.
SECOND = {"Delta": "\u0394", "mu": "\u03bc", "Tcommaaccent": "\u021a", "tcommaaccent": "\u021b"}


def main() -> int:
    base, out = Path(sys.argv[1]), Path(sys.argv[2])
    lines = [HEADER]
    # The width of each glyph of Helvetica and of Helvetica-Bold, by the name of the glyph.
    widths: list[dict[str, str]] = []
    for font in ("Helvetica", "Helvetica-Bold"):
        text = (base / f"{font}.afm").read_text(encoding="latin-1")
        found = re.findall(r"^C -?\d+ ; WX (\d+) ; N (\w+) ;", text, re.M)
        widths.append({glyph: width for width, glyph in found})
        head = dict(re.findall(r"^(FontBBox|CapHeight|StdVW) (.+?)\s*$", text, re.M))
        numbers = [*head["FontBBox"].split(), head["CapHeight"], head["StdVW"]]
        lines.append(f'    ["{font}", {", ".join(numbers)}, "matplotlib-afm"],')
    lines.append(SYMBOL)
    symbol: set[str] = set()
    text = (base / "Symbol.afm").read_text(encoding="latin-1")
    for code, width, glyph in re.findall(r"^C (\d+) ; WX (\d+) ; N (\w+) ;", text, re.M):
        # The PDF writer looks a character up in its composed form, NFC.
        char = unicodedata.normalize("NFC", adobe_glyphs[f"/{glyph}"])
        for each in (char, SECOND.get(glyph, char)):
            # A character of the private use area is a piece of a tall bracket, or a sign
            # that Windows-1252 has too.
            if unicodedata.category(each) == "Co" or each.encode("cp1252", "ignore"):
                continue
            row = f'    [{json.dumps(each, ensure_ascii=False)}, {code}, "{glyph}", {width}, "matplotlib-afm"],'
            if row not in lines:
                lines.append(row)
                symbol.add(each)
    lines.append(LETTERS)
    regular, bold = widths
    chars = {unicodedata.normalize("NFC", adobe_glyphs[f"/{glyph}"]): glyph for glyph in regular}
    chars |= {SECOND[glyph]: glyph for glyph in regular if glyph in SECOND}
    for char, glyph in sorted(chars.items()):
        if char in symbol or unicodedata.category(char) == "Co" or char.encode("cp1252", "ignore"):
            continue
        text = json.dumps(char, ensure_ascii=False)
        lines.append(f'    [{text}, "{glyph}", {regular[glyph]}, {bold[glyph]}, "matplotlib-afm"],')
    lines.append("]")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
