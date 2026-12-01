"""The `ferrule` command: `ferrule check FILE` and `ferrule build FILE`.

Both commands record the drawing file and run the full build. `check` writes
nothing. When the build finds no error, `build` then adds new wire numbers to
`ferrule.lock` and writes the wire list. Each command prints one finding per
line as `file:line: level: message fix`, then a count. The exit code is 1
when there are errors, or warnings with `--strict`, 2 when the file does not
exist, and 0 otherwise. Info and hint findings never change it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ferrule.build import build
from ferrule.built import BuiltProject, finding_dict
from ferrule.findings import Finding, RecordError
from ferrule.lock import write_lock
from ferrule.record import record
from ferrule.wirelist import wire_list_csv


def main(argv: list[str] | None = None) -> int:
    """Run the `ferrule` command with *argv* and return its exit code."""
    args = _parser().parse_args(argv)
    file: Path = args.file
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
        stopped = Finding("record", "error", err.where, err.message, "")
        _print_findings([stopped], args.json)
        return 1
    finally:
        sys.dont_write_bytecode = writes_bytecode
    built = build(project)
    _print_findings(built.findings, args.json)
    if args.command == "build" and not built.errors:
        _write_outputs(built, file, args.out, quiet=args.json)
    failed = built.errors or (args.strict and built.warnings)
    return 1 if failed else 0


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
            "Run the build. If it finds no error, add new wire numbers to ferrule.lock and "
            "write the wire list.",
        ),
    ):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("file", type=Path, help="the drawing file, such as tumbler.py")
        command.add_argument(
            "--strict", action="store_true", help="exit with 1 on warnings as well as errors"
        )
        command.add_argument("--json", action="store_true", help="print the findings as JSON")
        if name == "build":
            command.add_argument(
                "--out",
                type=Path,
                default=None,
                help="folder for the wire list (default: the drawing file's folder)",
            )
    return parser


def _print_findings(findings: list[Finding], as_json: bool) -> None:
    if as_json:
        print(json.dumps([finding_dict(f) for f in findings], indent=2))
        return
    for finding in findings:
        text = f"{_shown(finding.where.file)}:{finding.where.line}: {finding.level}: "
        print((text + f"{finding.message} {finding.fix}").rstrip())
    counts = [_count(sum(f.level == "error" for f in findings), "error")]
    counts.append(_count(sum(f.level == "warning" for f in findings), "warning"))
    for level in ("info", "hint"):
        n = sum(f.level == level for f in findings)
        if n:
            counts.append(_count(n, level))
    print(", ".join(counts) + ".")


def _write_outputs(built: BuiltProject, file: Path, out: Path | None, *, quiet: bool) -> None:
    stream = sys.stderr if quiet else sys.stdout
    if write_lock(built):
        added = len(built.new_numbers)
        print(f"Wrote {_shown(built.lock_file or '')}: {_count(added, 'new number')}.", file=stream)
    folder = out if out is not None else file.resolve().parent
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{file.stem}.wires.csv"
    text = wire_list_csv(built)
    if not target.exists() or target.read_text(encoding="utf-8") != text:
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {_shown(str(target))}.", file=stream)


def _shown(path: str) -> str:
    """Return *path* relative to the working folder when it is inside it."""
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return path if relative.startswith("..") else relative


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 or noun == "info" else "s")
