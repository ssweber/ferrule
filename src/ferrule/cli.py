"""The `ferrule` command: `ferrule init`, `check FILE`, `build FILE`, `lock FILE` and `unlock FILE POINT`.

`init` asks a few questions and writes `ferrule.toml` and a first drawing in
the current folder (`ferrule.init`). Its exit code is 0 when it wrote its
files, and 1 otherwise.

`unlock` deletes one entry of `ferrule.lock` (`ferrule.unlock`), and writes no
other file. Its exit code is 0 when it deleted the entry, 1 when it changed
nothing, and 2 when the file does not exist.

The other three commands record the drawing file, run the full build and draw every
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

`build` never writes `ferrule.lock`. `lock` does what `build` does, and it also
makes `ferrule.lock` fit the drawing. Until then, the numbers, terminals and
chains that the build picked can change with each edit. Each page then says DRAFT
above its border and in its title band. `build` prints a line that says how many
wires, terminals and chains are not locked, and which command locks them
(`ferrule.lock.draft_note`). The same line starts each list that has rows, except
the BOM. There the command names only the drawing file, because a person can send a
list to somebody else. It is no finding, so `--strict` passes with it. The files that `lock` writes
fit the lock, so they don't say DRAFT. They do only when the lock can't hold something
that the build picked, such as the terminals of two wires with one key. Then `lock`
prints the line too, and it says what to change.

When the build finds an error, `lock` leaves the lock alone. With both commands,
each list then starts with a line that says it is not clean and
counts the errors, in place of the line about a draft. Each page prints such a line
above its border. An
error that drawing a page finds, such as `row-not-drawn`, marks every
page, because a row can be missing from them. It does not keep `lock` from
writing the lock, and it does not mark the lists.

If the lock changed after the build read it, `build` and `lock` write no file and
say to run the command again. The lists and pages would print numbers that the
lock no longer gives. `lock` writes no file either when it can't write the lock.

`--nicknames FILE` reads the nickname file of the CLICK program. The I/O
list then prints each channel's nickname, and the build warns about each
wired channel without one and each nickname on a channel that no row wires.

`check`, `build` and `lock` print every finding as a diagnostic with its source line and
caret, then a count. `--concise` prints one line per finding instead,
`file:line:col: level[code]: message`, and `--json` prints the findings'
structure. The exit code is 1 when there are errors, page errors included,
or warnings with `--strict`, or when `build` or `lock` could not write or remove a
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
from ferrule.findings import Finding, count, finding, shown
from ferrule.grid.page import Package, draw, package
from ferrule.init import start
from ferrule.iolist import io_list_csv
from ferrule.lock import (
    PICKED,
    LockChanged,
    as_locked,
    draft_note,
    lock_command,
    lock_path,
    new_chains,
    new_numbers,
    new_terminals,
    not_locked,
    read_lock,
    removed_numbers,
    reread,
    uv_run,
    write_lock,
)
from ferrule.pdf import missing, pdf
from ferrule.project import RecordedProject
from ferrule.record import record
from ferrule.scene import Scene
from ferrule.style import Style
from ferrule.svg import svg
from ferrule.terminallist import terminal_list_csv
from ferrule.unlock import unlock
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
    drawn, command = built, ""
    if args.command != "check":
        command = lock_command(str(file), args.out, args.nicknames, uv_run())
        # The files of `ferrule lock` are those of a build that reads the lock that it writes.
        if args.command == "lock" and not built.errors:
            drawn = as_locked(built)
    pages = package(drawn, style.style)
    fronts = covers(drawn, pages, style.style)
    scenes = [draw(drawn, page) for page in pages.pages]
    findings = [
        *style.findings,
        *built.findings,
        *pages.findings,
        *_not_in_pdf(built, pages, scenes, fronts),
    ]
    _print_findings(findings, args.form)
    written = True
    if args.command != "check":
        # The findings go to stdout as JSON, and nothing else may.
        stream = sys.stderr if args.form == "json" else sys.stdout
        written = False
        if _lock_is_ready(built, file, args.command, command, stream):
            written = _write_outputs(
                drawn, pages, scenes, fronts, style.style, file, args.out, stream
            )
            # `ferrule lock` would lock nothing while there is an error.
            if drawn.draft and not built.errors:
                print(draft_note(drawn, command), file=stream)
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
    lacking = [
        (page.label, page.where, missing(scene))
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
        "drawing file, lock its numbers, or free one of them.",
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
            "I/O lists, and the BOM. The pages and the lists say DRAFT until `ferrule lock` has locked the wire "
            "numbers and the terminals. With an error, the files are marked not clean.",
        ),
        (
            "lock",
            "Do what `ferrule build` does, and also write the wire numbers, the terminals and the "
            "chains to ferrule.lock, so that later edits don't change them. With an error, "
            "the lock stays as it was.",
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
        if name != "check":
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
        choices=PICKED,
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


def _lock_is_ready(
    built: BuiltProject, file: Path, command: str, again: str, stream: TextIO
) -> bool:
    """Say whether the lock beside *file* fits the pages and lists of *built*, so that they may be written.

    `ferrule lock` writes the lock here. `ferrule build` only reads it again,
    because the lock may have changed after the build read it. *again* is the
    command that locks the drawing.
    """
    lock = lock_path(file)
    name = shown(str(lock))
    try:
        # A build with an error could lock numbers on points that the error left wrong.
        if command == "build" or built.errors:
            reread(built, lock)
            changed = False
        else:
            changed = write_lock(built, lock)
    except LockChanged:
        print(
            f"{name} changed while ferrule read the drawing, so ferrule wrote no file. "
            "Run the command again.",
            file=stream,
        )
        return False
    except PermissionError:
        print(
            f"Could not open {name}, so ferrule wrote no file. "
            "If a program has it open, close it and run the command again.",
            file=stream,
        )
        return False
    if command == "build":
        return True
    if built.errors:
        print(
            f"Did not write {name}. Fix the errors, and run `{again}` again.",
            file=stream,
        )
    elif changed:
        counts = {
            "new number": new_numbers(built),
            "removed number": removed_numbers(built),
            "new terminal": new_terminals(built),
            "new chain": new_chains(built),
            "deleted chain": not_locked(built)["old chain"],
        }
        # With none of these, only the ends of a wire or highest_used changed.
        added = ", ".join(count(len(each), noun) for noun, each in counts.items() if each)
        print(f"Wrote {name}{added and f': {added}'}.", file=stream)
    else:
        print(f"{name} already fits the drawing.", file=stream)
    return True


def _write_outputs(
    built: BuiltProject,
    pages: Package,
    scenes: Sequence[Scene],
    fronts: Sequence[Cover],
    style: Style,
    file: Path,
    out: Path | None,
    stream: TextIO,
) -> bool:
    """Write the pages, their PDF and the lists, and remove old pages.

    *scenes* are the drawings of the pages, in order, and *fronts* the
    pages of the cover, which come first. Return False if a
    file could not be written or removed.
    """
    written = True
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
