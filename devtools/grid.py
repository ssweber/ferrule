"""Compose, check and dump the grid of each ladder sheet of a drawing file.

    uv run python devtools/grid.py FILE OUT

Writes `NAME-n.grid.txt` into the folder OUT for each ladder sheet n of FILE: the
grid as text. Prints what `ferrule.grid.nets.check` finds on each sheet.
"""

from __future__ import annotations

import sys
from pathlib import Path

import ferrule
from ferrule.grid.compose import grid
from ferrule.grid.nets import check
from ferrule.grid.text import dump


def main(file: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    built = ferrule.build(ferrule.record(file))
    errors = sorted({f.code for f in built.findings if f.level == "error"})
    print(f"{file.name}: build errors {errors or 'none'}")
    bad = 0
    for sheet in built.sheets:
        if not sheet.blocks:
            continue
        found = grid(built, sheet)
        name = f"{file.stem}-{found.label}.grid.txt"
        (out / name).write_text(dump(found), encoding="utf-8", newline="\n")
        findings = check(found, built, sheet)
        bad += len(findings)
        print(
            f"  sheet {found.label}: {len(found.tracks)} tracks, {len(found.cells)} cells, "
            f"{len(findings)} findings"
        )
        for each in findings:
            print(f"    {each.kind} {each.where or ''} {each.text}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
