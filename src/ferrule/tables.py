"""Write a list of the package, such as the wire list, as CSV text."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence

from ferrule.built import BuiltProject


def csv_text(built: BuiltProject, columns: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """Return *rows* of *built* as CSV text, after a header row of *columns*.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    if built.not_clean_note:
        writer.writerow([built.not_clean_note])
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue()
