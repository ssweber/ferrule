"""The check of the standards data files that ferrule reads, such as `nec.toml`."""

from __future__ import annotations

from pathlib import Path

from ferrule.data import Problem, data_problems
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.resolve import Model


def data_file(model: Model) -> list[Finding]:
    """Report each table of a data file that has a problem as a `data-file` error.

    The finding points at the header of the table. It states the first
    problem of the table, and how many more it has, so that a mistake in
    the columns of a long table is one finding. The readers treat the
    table as missing, so the checks that need it have nothing to check
    against (ferrule.data). The problems are the same for every drawing, so
    *model* is not read.
    """
    tables: dict[tuple[str, str], list[Problem]] = {}
    for problem in data_problems():
        tables.setdefault((problem.path, problem.table), []).append(problem)
    return [_finding(found) for found in tables.values()]


def _finding(problems: list[Problem]) -> Finding:
    """Return the `data-file` error for the *problems* of one table, with a caret under its header."""
    first = problems[0]
    file = Path(first.path).name
    if not first.table:
        ignored = "the whole file"
    elif first.table.startswith("sources."):
        ignored = "each table that cites this source"
    else:
        ignored = "this table"
    text = first.text[:1].upper() + first.text[1:].rstrip(".") + "."
    if len(problems) > 1:
        text += f" It has {count(len(problems) - 1, 'more problem')}."
    token = f"[{first.table}]" if first.table else ""
    return finding(
        "data-file",
        site(Where(first.path, first.line), token=token),
        problem=f"{text} Until you correct {file}, the build ignores {ignored} "
        "and skips the checks that need it.",
        hint=f"correct {file}, or install ferrule again to restore the file that it ships with",
    )
