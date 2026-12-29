"""The `ferrule` command: `ferrule init`, `check FILE`, `build FILE` and `unlock FILE POINT`.

`init` asks a few questions and writes `ferrule.toml` and a first drawing in
the current folder (`ferrule.init`). Its exit code is 0 when it wrote its
files, and 1 otherwise.

`unlock` deletes one entry of `ferrule.lock` (`ferrule.unlock`), and writes no
other file. Its exit code is 0 when it deleted the entry, 1 when it changed
nothing, and 2 when the file does not exist.

The other two commands record the drawing file, run the full build and draw every
page of the package (`ferrule.grid.page`). They draw in the style preset
that ferrule.toml or pyproject.toml names (`ferrule.config`), or in `us`
with an info that says so. Drawing the pages adds their findings, such as
a text with no room of its own. One of them is `pdf-character`, a warning
for a page with a character that the fonts of the PDF lack.

`check` writes nothing. `build` writes each page as an SVG file, such as
`tumbler.page-4.1.svg`, and all the pages as one PDF, `tumbler.package.pdf`.
The cover comes first, as `tumbler.page-1.svg` (`ferrule.cover`).
A click on a cross-reference, such as (3-09), opens its page in both.
It also writes five lists: the wire list, the terminal list, the field
connection list, the I/O list and the BOM. The wire list reads the pages
only for the page that prints each wire's number.

If an earlier build wrote a page that the drawing no longer has, `build`
removes that file. It removes the PDF when the drawing has no pages left.
If another program holds a file open, `build` can't write that file. On
Windows, Excel does this with a list that it shows, and Acrobat with a PDF.
`build` writes the other files and prints a line for each file that it
could not write or remove.

When the build finds no error, `build` also makes `ferrule.lock` fit the
drawing. When the build finds an error, `build` leaves the lock
alone, and each list starts with a line that says it is not clean and
counts the errors. Each page prints such a line above its border. An
error that drawing a page finds, such as `row-not-drawn`, marks every
page, because a row can be missing from them. It does not change the lock
and does not mark the lists.

If the lock changed after the build read it, `build` writes no file and
says to build again. The lists and pages would print numbers that the lock
no longer gives.

`--nicknames FILE` reads the nickname file of the CLICK program. The I/O
list then prints each channel's nickname, and the build warns about each
wired channel without one and each nickname on a channel that no row wires.

`check` and `build` print every finding as a diagnostic with its source line and
caret, then a count. `--concise` prints one line per finding instead,
`file:line:col: level[code]: message`, and `--json` prints the findings'
structure. The exit code is 1 when there are errors, page errors included,
or warnings with `--strict`, or when `build` could not write or remove a
file or the lock changed. It is 2 when the file does not exist, and 0
otherwise. An info never changes it.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from ferrule.bom import bom_csv
from ferrule.build import build
from ferrule.built import BuiltProject, finding_dict, not_clean
from ferrule.carets import place, reader
from ferrule.config import preset
from ferrule.cover import Cover, covers
from ferrule.fieldlist import field_list_csv
from ferrule.findings import Finding, Where, count, finding, shown
from ferrule.grid.page import Package, draw, package
from ferrule.init import start
from ferrule.iolist import io_list_csv
from ferrule.lock import (
    LockChanged,
    lock_path,
    new_chains,
    new_numbers,
    new_terminals,
    read_lock,
    removed_numbers,
    reread,
    write_lock,
)
from ferrule.pdf import missing, pdf
from ferrule.project import RecordedProject
from ferrule.record import record
from ferrule.scene import Scene
from ferrule.style import Style
from ferrule.svg import svg
from ferrule.terminallist import terminal_list_csv
from ferrule.unlock import UNLOCKED, unlock
from ferrule.wirelist import wire_list_csv


def main(argv: list[str] | None = None) -> int:
    """Run the `ferrule` command with *argv* and return its exit code."""
    args = _parser().parse_args(_dash_last(sys.argv[1:] if argv is None else argv))
    # A finding prints a line of the drawing file, which may hold any character,
    # such as an ohm sign in a comment. A pipe on Windows encodes as cp1252, so a
    # character it lacks is escaped rather than stopping the command.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    if args.command == "init":
        return start()
    file: Path = args.file
    if not file.is_file():
        print(f"ferrule: {file} is not a file.", file=sys.stderr)
        return 2
    if args.command == "unlock":
        return _unlock(file, args.point, args.table)
    style = preset(file)
    built = build(_record(file), nicknames=args.nicknames, colors=style.colors)
    pages = package(built, style.style)
    fronts = covers(built, pages, style.style)
    scenes = [draw(built, page) for page in pages.pages]
    findings = [
        *style.findings,
        *built.findings,
        *pages.findings,
        *_not_in_pdf(built, pages, scenes, fronts),
    ]
    _print_findings(findings, args.form)
    written = True
    if args.command == "build":
        written = _write_outputs(
            built, pages, scenes, fronts, style.style, file, args.out, quiet=args.form == "json"
        )
    errors = any(f.level == "error" for f in findings)
    warnings = any(f.level == "warning" for f in findings)
    return 1 if errors or (args.strict and warnings) or not written else 0


def _dash_last(argv: list[str]) -> list[str]:
    """Return *argv* with a POINT such as -K1:13 behind `--`, so that it is not read as an option."""
    if argv[:1] != ["unlock"] or "--" in argv:
        return argv
    points = [a for a in argv if a.startswith("-") and not a.startswith("--") and a != "-h"]
    return [a for a in argv if a not in points] + (["--", *points] if points else [])


def _record(file: Path) -> RecordedProject:
    """Record the drawing *file*, and write no `__pycache__` folder.

    Recording imports the drawing file's sheet modules. Python would write
    the folders next to them, but `check` must write nothing, and `unlock`
    only the lock.
    """
    writes_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        return record(file)
    finally:
        sys.dont_write_bytecode = writes_bytecode


def _unlock(file: Path, point: str, table: str | None) -> int:
    """Delete the entry of the lock beside *file* that *point* means, and return the exit code."""
    path = lock_path(file)
    name = shown(str(path))
    if not path.is_file():
        print(f"There is no {name}, so there is nothing to free.")
        return 1
    before = path.read_bytes()
    lock = read_lock(path)
    if not lock.ok:
        _print_findings(place(lock.findings, reader({str(path): lock.text})), "full")
        print(f"Did not change {name}. Correct it first.")
        return 1
    project = None
    # The user may need this command because the drawing doesn't run. The lock alone still
    # says which entry a wire number means. A call of sys.exit() in the drawing raises SystemExit.
    try:
        project = _record(file)
    except (Exception, SystemExit) as err:
        print(
            f"{shown(str(file))} stopped with a Python error ({type(err).__name__}: {err}). "
            "Until it runs, name an entry by its wire number, or with --table and its key."
        )
    answer = unlock(str(file), project, lock, before.decode(), point, table)
    print(answer.message)
    if answer.lock is None:
        return 1
    try:
        if path.read_bytes() != before:
            print(f"Did not write {name}, because it changed meanwhile. Run the command again.")
            return 1
        path.write_bytes(answer.lock.encode())
    except PermissionError:
        print(
            f"Could not write {name}, so nothing changed. "
            "If a program has it open, close it and run the command again."
        )
        return 1
    return 0


def _not_in_pdf(
    built: BuiltProject, pages: Package, scenes: Sequence[Scene], fronts: Sequence[Cover]
) -> list[Finding]:
    """Return a warning for each page with a character that the PDF prints as "?".

    It points at the page's sheet. The cover repeats texts of the other
    pages, so it gets a warning only for a character that none of them has,
    or that a text of its own has. That one points at the `Project(...)`.
    """
    sheets = {sheet.number: Where(sheet.file, sheet.line) for sheet in built.sheets}
    lacking = [
        (page.label, sheets[page.number], missing(scene))
        for page, scene in zip(pages.pages, scenes, strict=True)
    ]
    seen = {char for _, _, characters in lacking for char in characters}
    for front in fronts:
        assert built.declared_at is not None, "a cover comes from a Project(...)"
        only = "".join(built.title_block.get(key, "") for key in ("description", "company"))
        own = "".join(c for c in missing(front.scene) if c not in seen or c in only)
        lacking.append((front.label, built.declared_at, own))
    found: list[Finding] = []
    for label, where, characters in lacking:
        if not characters:
            continue
        found.append(
            finding(
                "pdf-character",
                where,
                problem=(
                    f"on page {label}, the fonts of the PDF lack {' '.join(map(_seen, characters))},"
                    ' so it prints "?" there'
                ),
                hint="take each of them out of the text, or print the SVG file of the page",
                level="warning",
            )
        )
    return found


def _seen(char: str) -> str:
    """Return *char*, or its code, such as U+200B, when nobody can see it."""
    return char if char.isprintable() else f"U+{ord(char):04X}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ferrule",
        description="Start a project, check or build a control panel described in a ferrule "
        "drawing file, or free an entry of its lock.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    text = (
        "Start a project in this folder. Asks a few questions, then writes ferrule.toml and a "
        "first drawing that builds. Never writes over a file."
    )
    commands.add_parser("init", help=text, description=text)
    for name, text in (
        ("check", "Run the build and report the findings. Writes no file."),
        (
            "build",
            "Run the build and write the pages as SVG files and as one PDF, the wire, terminal, field connection and "
            "I/O lists, and the BOM. If the build finds no error, also update the wire numbers and "
            "the terminals in ferrule.lock. With an error, the files are marked not clean.",
        ),
    ):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("file", type=Path, help="the drawing file, such as tumbler.py")
        command.add_argument(
            "--strict", action="store_true", help="exit with 1 on warnings as well as errors"
        )
        command.add_argument(
            "--nicknames",
            type=Path,
            default=None,
            metavar="CSV",
            help="the nickname file of the CLICK program, which names each I/O point",
        )
        form = command.add_mutually_exclusive_group()
        form.add_argument(
            "--concise",
            dest="form",
            action="store_const",
            const="concise",
            help="print one line per finding: file:line:col: level[code]: message",
        )
        form.add_argument(
            "--json",
            dest="form",
            action="store_const",
            const="json",
            help="print the findings as JSON",
        )
        command.set_defaults(form="full")
        if name == "build":
            command.add_argument(
                "--out",
                type=Path,
                default=None,
                help="folder for the pages, the PDF and the lists, where each drawing needs a file name of its own "
                "(default: the drawing file's folder)",
            )
    text = (
        "Delete the entry of a wire number, a terminal or a chain from ferrule.lock, so that the "
        "next build derives it again. A wire number that you free is never used again."
    )
    command = commands.add_parser("unlock", help=text, description=text)
    command.add_argument("file", type=Path, help="the drawing file, such as tumbler.py")
    command.add_argument(
        "point",
        metavar="POINT",
        help="what the drawing prints: a wire number, the name of a point, a pin such as CR1:A1, "
        "or a terminal such as TB1:3",
    )
    command.add_argument(
        "--table",
        choices=UNLOCKED,
        default=None,
        help="read POINT as the key of an entry in this table of the lock",
    )
    return parser


def _print_findings(findings: list[Finding], form: str) -> None:
    if form == "json":
        print(json.dumps([finding_dict(f) for f in findings], indent=2))
        return
    for each in findings:
        if form == "concise":
            print(each.concise(shown))
        else:
            # A blank line after each diagnostic keeps them apart.
            print(each.render(shown), end="\n\n")
    counts = [count(sum(f.level == "error" for f in findings), "error")]
    counts.append(count(sum(f.level == "warning" for f in findings), "warning"))
    infos = sum(f.level == "info" for f in findings)
    if infos:
        counts.append(count(infos, "info"))
    print(", ".join(counts) + ".")


def _write_outputs(
    built: BuiltProject,
    pages: Package,
    scenes: Sequence[Scene],
    fronts: Sequence[Cover],
    style: Style,
    file: Path,
    out: Path | None,
    *,
    quiet: bool,
) -> bool:
    """Write the lock, the pages, their PDF and the lists, and remove old pages.

    *scenes* are the drawings of the pages, in order, and *fronts* the
    pages of the cover, which come first. Return False if a
    file could not be written or removed. When the lock
    changed after the build read it, write nothing and return False.
    """
    stream = sys.stderr if quiet else sys.stdout
    written = True
    lock = lock_path(file)
    changed = False
    try:
        # A build with an error could lock numbers on points that the error left wrong.
        if built.errors:
            reread(built, lock)
        else:
            changed = write_lock(built, lock)
    except LockChanged:
        print(
            f"{shown(str(lock))} changed while the build ran, so the build wrote no file. "
            "Build again.",
            file=stream,
        )
        return False
    except PermissionError:
        _not_written(lock, stream)
        written = False
    if built.errors:
        print(
            f"Did not write {shown(str(lock))}. "
            "Fix the errors, and the next build adds the new numbers.",
            file=stream,
        )
    if changed:
        counts = {
            "new number": new_numbers(built),
            "removed number": removed_numbers(built),
            "new terminal": new_terminals(built),
            "new chain": new_chains(built),
        }
        # With none of these, only the ends of a wire or highest_used changed.
        added = ", ".join(count(len(each), noun) for noun, each in counts.items() if each)
        print(f"Wrote {shown(str(lock))}{added and f': {added}'}.", file=stream)
    folder = out if out is not None else file.resolve().parent
    folder.mkdir(parents=True, exist_ok=True)
    drawn = [(front.label, front.title, front.scene) for front in fronts]
    drawn += [(p.label, p.title, scene) for p, scene in zip(pages.pages, scenes, strict=True)]
    names = {label: f"{file.stem}.page-{label}.svg" for label, _, _ in drawn}
    files = {names[label]: svg(scene, style, names).encode() for label, _, scene in drawn}
    # The user may have a file pump.pdf, the drawing that they copy from. So this name is longer.
    whole = f"{file.stem}.package.pdf"
    if drawn:
        bookmarked = [(f"{label} {title}".rstrip(), scene) for label, title, scene in drawn]
        files[whole] = pdf(bookmarked, built.project, style)
    notes = dict.fromkeys(files, bool(not_clean([*built.findings, *pages.findings])))
    files |= {
        f"{file.stem}.wires.csv": wire_list_csv(built, pages).encode(),
        f"{file.stem}.terminals.csv": terminal_list_csv(built).encode(),
        f"{file.stem}.field.csv": field_list_csv(built).encode(),
        f"{file.stem}.io.csv": io_list_csv(built).encode(),
        f"{file.stem}.bom.csv": bom_csv(built).encode(),
    }
    for name, content in files.items():
        target = folder / name
        # A program that holds the file open, such as Excel on Windows, makes the
        # read or the write fail. The build still writes the other files.
        try:
            if target.exists() and target.read_bytes() == content:
                continue
            target.write_bytes(content)
        except PermissionError:
            _not_written(target, stream)
            written = False
            continue
        marked = ", marked not clean" if notes.get(name, built.not_clean_note) else ""
        print(f"Wrote {shown(str(target))}{marked}.", file=stream)
    # A reader would take a page that only an earlier build had for a page of this build.
    page_file = re.compile(re.escape(file.stem) + r"\.page-\d+(\.\d+)?\.svg")
    for old in sorted(folder.iterdir()):
        ours = old.name == whole or page_file.fullmatch(old.name)
        if not ours or old.name in files or not old.is_file():
            continue
        why = (
            "This drawing has no pages." if old.name == whole else "This drawing has no such page."
        )
        try:
            old.unlink()
        except OSError:
            print(
                f"Could not remove {shown(str(old))}. {why} "
                "If a program such as Excel or Acrobat has it open, close it and build again.",
                file=stream,
            )
            written = False
        else:
            print(f"Removed {shown(str(old))}. {why}", file=stream)
    return written


def _not_written(target: Path, stream: TextIO) -> None:
    # A read-only file raises the same PermissionError as a held one, so the
    # line can't say for sure that a program holds the file.
    print(
        f"Could not write {shown(str(target))}. "
        "If a program such as Excel or Acrobat has it open, close it and build again.",
        file=stream,
    )
