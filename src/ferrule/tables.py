"""Write a list of the package, such as the wire list, as CSV text."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence

from ferrule.built import BuiltProject


def csv_text(
    built: BuiltProject,
    columns: Sequence[str],
    rows: Iterable[Sequence[str]],
    *,
    picks: bool = True,
) -> str:
    """Return *rows* of *built* as CSV text, after a header row of *columns*.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors. When a clean build is
    a draft, that row says what is not locked (`BuiltProject.draft_note`). A list with
    no rows has nothing that can still change, so it has no such row. *picks* is False for a
    list that never prints a number, a terminal or a chain.
    """
    rows = [*rows]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    if note := built.not_clean_note or (built.draft_note if picks and rows else ""):
        writer.writerow([note])
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue()
