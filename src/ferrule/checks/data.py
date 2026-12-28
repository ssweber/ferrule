"""The check of the standards data files that ferrule reads, such as `nec.toml`."""

from __future__ import annotations

from pathlib import Path
from typing import assert_never

from ferrule.data import Problem, data_problems, unsure_sizes
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.model import Model

ANY_SIZE = 'gauge= accepts any size, even one that no ampacity table lists, such as "17 AWG".'
NO_READER = "No check reads an ampacity table."
NO_SIZE = "The build sizes no wire for a fuse or a breaker."
NO_RATING = "The build gives no standard rating for a fuse or a breaker."
NO_EITHER = "The build gives no standard rating or wire size for a fuse or a breaker."
NO_CURRENT = "The build gives no full-load current from the NEC tables for a motor."

# What the build does without each table that ferrule reads, by the table's name, one
# sentence each. A finding about a whole file states each sentence once. No check reads the
# ampacity tables. The recorder reads the sizes that their awg cells write for `gauge=`, even
# in a table that the build ignores. It accepts any size only when it can't tell which sizes
# those are (`effects()`).
EFFECTS = {
    "ampacity": (ANY_SIZE,),
    "ampacity_mi_mtw": (ANY_SIZE,),
    "conductor_protection": (
        "The wire-gauge check compares no gauge with its protection.",
        NO_SIZE,
    ),
    "standard_ratings": (NO_RATING,),
    "motor_current": (NO_CURRENT,),
    "motor_columns": (
        NO_CURRENT,
        "The contactor-hp check skips each rating that states a voltage.",
    ),
    "overload_max": ("The overload-range check skips the limit of NEC 430.32(A)(1).",),
    "minimum_size": ("The build skips the thin-gauge check.", NO_SIZE),
    "conductor_colors": (
        "The wire list has no color for a circuit that ferrule.toml states no color for.",
    ),
    "tolerances": ("The build skips the volts-mismatch check.",),
    "nameplate_volts": ("The build skips the volts-mismatch check.",),
    "widths": ("Each page measures every character of Windows-1252 as 0.65 em wide.",),
    "extents": ("Each page measures a font as 0.75 em above the baseline and 0.25 em below.",),
    "descriptors": ("The PDF states no width for a letter, so each reader uses its own.",),
    "symbol": (
        'The PDF prints "?" for each character that only the font Symbol has, such as θ.',
        "Each page measures such a character as 1 em wide.",
    ),
    "letters": (
        'The PDF prints "?" for each letter that Windows-1252 lacks, such as ł.',
        "Each page measures such a letter as 1 em wide.",
    ),
    "stems": ("The style skips its check of a letter's stroke against the pen.",),
}


def effects(file: str, hides: tuple[str, ...]) -> list[str]:
    """Return what the build does without the tables *hides* of data file *file*, one sentence each.

    *file* is the name of the file, such as "nec". The sentence about
    `gauge=` comes only when ferrule can't tell which sizes a hidden ampacity
    table writes (`unsure_sizes()`). Without it, a finding that hides only
    ampacity tables says that no check reads them. No rating and no wire
    size for a fuse or a breaker are one sentence.
    """
    found = list(dict.fromkeys(sentence for table in hides for sentence in EFFECTS[table]))
    if ANY_SIZE in found and not any(unsure_sizes(file, table) for table in hides):
        found.remove(ANY_SIZE)
        found = found or [NO_READER]
    if NO_SIZE in found and NO_RATING in found:
        found[found.index(NO_SIZE)] = NO_EITHER
        found.remove(NO_RATING)
    return found


RESTORE = "install ferrule again to restore the file that it ships with"


def data_file(model: Model) -> list[Finding]:
    """Report each table of a data file that has a problem as a `data-file` error.

    The finding points at the header of the table. It states the first
    problem of the table, and how many more it has, so that a mistake in
    the columns of a long table is one finding. It ends with what the build
    does without the table (`effects()`). The readers treat the table as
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
    without = effects(Path(first.path).stem, first.hides)
    token = f"[{first.table}]" if first.table and first.kind != "missing" else ""
    return finding(
        "data-file",
        site(Where(first.path, first.line), token=token),
        problem=" ".join(part for part in (text, then, *without) if part),
        hint=fix,
    )
