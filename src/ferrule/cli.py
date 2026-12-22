"""The `ferrule` command: `ferrule check FILE` and `ferrule build FILE`.

Both commands record the drawing file, run the full build and draw every
page of the package (`ferrule.grid.page`). They draw in the style preset
that ferrule.toml or pyproject.toml names (`ferrule.config`), or in `us`
with an info that says so. Drawing the pages adds their findings, such as
a text with no room of its own.

`check` writes nothing. `build` writes each page as an SVG file, such as
`tumbler.page-4.1.svg`, and five lists: the wire list, the terminal list,
the field connection list, the I/O list and the BOM. If an earlier build
wrote a page that the drawing no longer has, `build` removes that file.
The wire list reads the pages only for the page that prints each wire's
number. If another program holds a file open, `build` can't write that
file. Excel on Windows does this with a list that it shows. `build`
writes the other files and prints a line for each file that it could not
write or remove.

When the build finds no error, `build` also adds new wire numbers to
`ferrule.lock`. When the build finds an error, `build` leaves the lock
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

Each command prints every finding as a diagnostic with its source line and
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
import os
import re
import sys
from pathlib import Path
from typing import TextIO

from ferrule.bom import bom_csv
from ferrule.build import build
from ferrule.built import BuiltProject, finding_dict
from ferrule.config import preset
from ferrule.fieldlist import field_list_csv
from ferrule.findings import Finding, count
from ferrule.grid.page import Package, draw, package
from ferrule.iolist import io_list_csv
from ferrule.lock import (
    LockChanged,
    lock_path,
    new_chains,
    new_numbers,
    new_terminals,
    reread,
    write_lock,
)
from ferrule.record import record
from ferrule.style import Style
from ferrule.svg import svg
from ferrule.terminallist import terminal_list_csv
from ferrule.wirelist import wire_list_csv


def main(argv: list[str] | None = None) -> int:
    """Run the `ferrule` command with *argv* and return its exit code."""
    args = _parser().parse_args(argv)
    file: Path = args.file
    # A finding prints a line of the drawing file, which may hold any character,
    # such as an ohm sign in a comment. A pipe on Windows encodes as cp1252, so a
    # character it lacks is escaped rather than stopping the command.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    if not file.is_file():
        print(f"ferrule: {file} is not a file.", file=sys.stderr)
        return 2
    # Recording imports the drawing file's sheet modules. Without this, Python
    # would write __pycache__ folders next to them, and check must write nothing.
    writes_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        project = record(file)
    finally:
        sys.dont_write_bytecode = writes_bytecode
    built = build(project, nicknames=args.nicknames)
    style = preset(file)
    pages = package(built, style.style)
    findings = [*style.findings, *built.findings, *pages.findings]
    _print_findings(findings, args.form)
    written = True
    if args.command == "build":
        written = _write_outputs(
            built, pages, style.style, file, args.out, quiet=args.form == "json"
        )
    errors = any(f.level == "error" for f in findings)
    warnings = any(f.level == "warning" for f in findings)
    return 1 if errors or (args.strict and warnings) or not written else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ferrule",
        description="Check or build a control panel described in a ferrule drawing file.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("check", "Run the build and report the findings. Writes no file."),
        (
            "build",
            "Run the build and write the pages, the wire, terminal, field connection and "
            "I/O lists, and the BOM. If the build finds no error, also add new wire numbers and terminals "
            "to ferrule.lock. With an error, the files are marked not clean.",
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
                help="folder for the pages and the lists, where each drawing needs a file name of its own "
                "(default: the drawing file's folder)",
            )
    return parser


def _print_findings(findings: list[Finding], form: str) -> None:
    if form == "json":
        print(json.dumps([finding_dict(f) for f in findings], indent=2))
        return
    for finding in findings:
        if form == "concise":
            print(finding.concise(_shown))
        else:
            # A blank line after each diagnostic keeps them apart.
            print(finding.render(_shown), end="\n\n")
    counts = [count(sum(f.level == "error" for f in findings), "error")]
    counts.append(count(sum(f.level == "warning" for f in findings), "warning"))
    infos = sum(f.level == "info" for f in findings)
    if infos:
        counts.append(count(infos, "info"))
    print(", ".join(counts) + ".")


def _write_outputs(
    built: BuiltProject, pages: Package, style: Style, file: Path, out: Path | None, *, quiet: bool
) -> bool:
    """Write the lock, the pages and the lists, and remove old pages.

    Return False if a file could not be written or removed. When the lock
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
            f"{_shown(str(lock))} changed while the build ran, so the build wrote no file. "
            "Build again.",
            file=stream,
        )
        return False
    except PermissionError:
        _not_written(lock, stream)
        written = False
    if built.errors:
        print(
            f"Did not write {_shown(str(lock))}. "
            "Fix the errors, and the next build adds the new numbers.",
            file=stream,
        )
    if changed:
        added = count(len(new_numbers(built)), "new number")
        if picked := new_terminals(built):
            added += f", {count(len(picked), 'new terminal')}"
        if chains := new_chains(built):
            added += f", {count(len(chains), 'new chain')}"
        print(f"Wrote {_shown(str(lock))}: {added}.", file=stream)
    folder = out if out is not None else file.resolve().parent
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        f"{file.stem}.page-{page.label}.svg": svg(draw(built, page), style) for page in pages.pages
    }
    notes = dict.fromkeys(files, any(page.note for page in pages.pages))
    files |= {
        f"{file.stem}.wires.csv": wire_list_csv(built, pages),
        f"{file.stem}.terminals.csv": terminal_list_csv(built),
        f"{file.stem}.field.csv": field_list_csv(built),
        f"{file.stem}.io.csv": io_list_csv(built),
        f"{file.stem}.bom.csv": bom_csv(built),
    }
    for name, text in files.items():
        target = folder / name
        # A program that holds the file open, such as Excel on Windows, makes the
        # read or the write fail. The build still writes the other files.
        try:
            # Another program may have saved the old file in another encoding.
            if target.exists() and target.read_bytes() == text.encode():
                continue
            target.write_text(text, encoding="utf-8", newline="\n")
        except PermissionError:
            _not_written(target, stream)
            written = False
            continue
        marked = ", marked not clean" if notes.get(name, built.not_clean_note) else ""
        print(f"Wrote {_shown(str(target))}{marked}.", file=stream)
    # A reader would take a page that only an earlier build had for a page of this build.
    page_file = re.compile(re.escape(file.stem) + r"\.page-\d+(\.\d+)?\.svg")
    for old in sorted(folder.iterdir()):
        if not page_file.fullmatch(old.name) or old.name in files or not old.is_file():
            continue
        try:
            old.unlink()
        except OSError:
            print(
                f"Could not remove {_shown(str(old))}. This drawing has no such page. "
                "If a program such as Excel has it open, close it and build again.",
                file=stream,
            )
            written = False
        else:
            print(f"Removed {_shown(str(old))}. This drawing has no such page.", file=stream)
    return written


def _not_written(target: Path, stream: TextIO) -> None:
    # A read-only file raises the same PermissionError as a held one, so the
    # line can't say for sure that a program holds the file.
    print(
        f"Could not write {_shown(str(target))}. "
        "If a program such as Excel has it open, close it and build again.",
        file=stream,
    )


def _shown(path: str) -> str:
    """Return *path* relative to the working folder when it is inside it."""
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return path if relative.startswith("..") else relative
