"""The check of the standards data files that ferrule reads, such as `nec.toml`."""

from __future__ import annotations

from pathlib import Path
from typing import assert_never

from ferrule.data import Problem, data_problems
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.resolve import Model

# What the build does without each table that ferrule reads, by the table's name.
EFFECTS = {
    "ampacity": "The wire-gauge check covers only the sizes that the other ampacity tables list.",
    "ampacity_mi_mtw": (
        "The wire-gauge check covers only the sizes that the other ampacity tables list."
    ),
    "conductor_protection": (
        "The wire-gauge check compares no gauge with its protection, and the build sizes no "
        "wire for a fuse or a breaker."
    ),
    "standard_ratings": "The build gives no standard rating for a fuse or a breaker.",
    "motor_current": "The build gives no full-load current from the NEC tables for a motor.",
    "motor_columns": (
        "The build gives no full-load current from the NEC tables for a motor, and the "
        "contactor-hp check skips each rating that states a voltage."
    ),
    "overload_max": "The overload-range check skips the limit of NEC 430.32(A)(1).",
    "minimum_size": (
        "The build skips the thin-gauge check, and it sizes no wire for a fuse or a breaker."
    ),
    "tolerances": "The build skips the volts-mismatch check.",
    "widths": "Each page measures every character as 0.65 em wide.",
    "extents": "Each page measures a font as 0.75 em above the baseline and 0.25 em below.",
    "stems": "The style's check of a letter's stroke against the pen is skipped.",
}

RESTORE = "install ferrule again to restore the file that it ships with"


def data_file(model: Model) -> list[Finding]:
    """Report each table of a data file that has a problem as a `data-file` error.

    The finding points at the header of the table. It states the first
    problem of the table, and how many more it has, so that a mistake in
    the columns of a long table is one finding. It ends with what the build
    does without the table (`EFFECTS`). The readers treat the table as
    missing (ferrule.data). The problems are the same for every drawing, so
    *model* is not read.
    """
    tables: dict[tuple[str, str, str], list[Problem]] = {}
    for problem in data_problems():
        tables.setdefault((problem.path, problem.table, problem.kind), []).append(problem)
    return [_finding(found) for found in tables.values()]


def _finding(problems: list[Problem]) -> Finding:
    """Return the `data-file` error for the *problems* of one table, with a caret under its header."""
    first = problems[0]
    file = Path(first.path).name
    text = first.text[:1].upper() + first.text[1:].rstrip(".") + "."
    if len(problems) > 1:
        owner = "source" if first.kind == "source" else "table"
        text += f" The {owner} has {count(len(problems) - 1, 'more problem')}."
    ignored = "every tolerances table" if "tolerances" in first.hides else "this table"
    fix = f"correct {file}, or {RESTORE}"
    match first.kind:
        case "missing":
            then = ""
            fix = (
                f"add the table {first.table} to {file}, or {RESTORE}"
                if first.table
                else f"install ferrule again to restore {file}"
            )
        case "twice":
            then = f"Until you keep one, the build ignores {ignored}."
            fix = f"keep the tolerance in one file: remove its row from {file}"
        case "file":
            then = f"Until you correct {file}, the build ignores the whole file."
        case "source":
            then = f"Until you correct {file}, the build ignores each table that cites this source."
        case "table":
            then = f"Until you correct {file}, the build ignores {ignored}."
        case _:
            assert_never(first.kind)
    effects = dict.fromkeys(EFFECTS[table] for table in first.hides)
    token = f"[{first.table}]" if first.table and first.kind != "missing" else ""
    return finding(
        "data-file",
        site(Where(first.path, first.line), token=token),
        problem=" ".join(part for part in (text, then, *effects) if part),
        hint=fix,
    )
