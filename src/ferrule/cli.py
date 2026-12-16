"""The `ferrule` command: `ferrule check FILE` and `ferrule build FILE`.

Both commands record the drawing file, run the full build and draw every
page of the package in the `us` preset (`ferrule.grid.page`). Drawing the
pages adds their findings, such as a text with no room of its own. Both
read the shop's parts file, which `--parts` names. Without it, they read
the nearest `parts/parts.csv` in the drawing file's folder or above it, up
to the folder that holds `.git`. They report each part number that has no
row there, or one info when they find no parts file. A parts file that
can't be read is a warning. Neither command writes a page. `check`
writes nothing. `build` writes five lists: the wire list, the terminal
list, the field connection list, the I/O list and the BOM. When the build finds no error, `build`
also adds new wire numbers to `ferrule.lock`. When the build finds an
error, `build` leaves the lock alone, and each list starts with a line
that says it is not clean and counts the errors (#174). An error that
drawing a page finds, such as `row-not-drawn`, does not change the lock
and does not mark the lists not clean. The wire list reads the pages only
for the page that prints each wire's number.

Each command prints every finding as a diagnostic with its source line and
caret, then a count. `--concise` prints one line per finding instead,
`file:line:col: level[code]: message`, and `--json` prints the findings'
structure. The exit code is 1 when there are errors, page errors included,
or warnings with `--strict`. It is 2 when the file does not exist, and 0
otherwise. An info never changes it.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

from ferrule.bom import Catalog, bom_csv, bom_findings, find_parts, read_parts
from ferrule.build import build
from ferrule.built import BuiltProject, finding_dict
from ferrule.fieldlist import field_list_csv
from ferrule.findings import Finding, RecordError, count
from ferrule.grid.page import Package, package
from ferrule.iolist import io_list_csv
from ferrule.lock import lock_path, new_chains, new_numbers, new_terminals, write_lock
from ferrule.record import record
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
    except RecordError as err:
        _print_findings([err.finding], args.form)
        return 1
    finally:
        sys.dont_write_bytecode = writes_bytecode
    built = build(project)
    pages = package(built)
    catalog = read_parts(args.parts if args.parts is not None else find_parts(file))
    findings = [*built.findings, *pages.findings, *bom_findings(built, catalog)]
    _print_findings(findings, args.form)
    if args.command == "build":
        _write_outputs(built, pages, catalog, file, args.out, quiet=args.form == "json")
    errors = any(f.level == "error" for f in findings)
    warnings = any(f.level == "warning" for f in findings)
    return 1 if errors or (args.strict and warnings) else 0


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
            "Run the build and write the wire, terminal, field connection and I/O lists and "
            "the BOM. If the build finds no error, also add new wire numbers and terminals "
            "to ferrule.lock. With an error, the lists are marked not clean.",
        ),
    ):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("file", type=Path, help="the drawing file, such as tumbler.py")
        command.add_argument(
            "--strict", action="store_true", help="exit with 1 on warnings as well as errors"
        )
        command.add_argument(
            "--parts",
            type=Path,
            default=None,
            help=(
                "the shop's parts file (default: the nearest parts/parts.csv in the drawing "
                "file's folder or above it, up to the folder that holds .git)"
            ),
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
                help="folder for the lists (default: the drawing file's folder)",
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
    built: BuiltProject,
    pages: Package,
    catalog: Catalog,
    file: Path,
    out: Path | None,
    *,
    quiet: bool,
) -> None:
    stream = sys.stderr if quiet else sys.stdout
    lock = lock_path(file)
    if built.errors:
        # A build with an error could lock numbers on points that the error left wrong (#72).
        print(
            f"Did not write {_shown(str(lock))}. "
            "Fix the errors, and the next build adds the new numbers.",
            file=stream,
        )
    elif write_lock(built, lock):
        added = count(len(new_numbers(built)), "new number")
        if picked := new_terminals(built):
            added += f", {count(len(picked), 'new terminal')}"
        if chains := new_chains(built):
            added += f", {count(len(chains), 'new chain')}"
        print(f"Wrote {_shown(str(lock))}: {added}.", file=stream)
    folder = out if out is not None else file.resolve().parent
    folder.mkdir(parents=True, exist_ok=True)
    lists = {
        "wires": wire_list_csv(built, pages),
        "terminals": terminal_list_csv(built),
        "field": field_list_csv(built),
        "io": io_list_csv(built),
        "bom": bom_csv(built, catalog),
    }
    for name, text in lists.items():
        target = folder / f"{file.stem}.{name}.csv"
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            target.write_text(text, encoding="utf-8", newline="\n")
            marked = ", marked not clean" if built.not_clean_note else ""
            print(f"Wrote {_shown(str(target))}{marked}.", file=stream)


def _shown(path: str) -> str:
    """Return *path* relative to the working folder when it is inside it."""
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return path if relative.startswith("..") else relative
