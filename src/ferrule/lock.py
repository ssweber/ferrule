"""Read and write `ferrule.lock`, the TOML file next to the drawing file.

The lock holds the project's numbering format and the wire numbers that a
build derived or that a person set by hand. Each number is keyed by one pin
on its point:

    numbering = "sequential"

    [numbers]
    "TS2:2" = "27"

The build reads the file with `tomllib`. `write_lock()` writes it by hand,
because the standard library has no TOML writer. When it adds numbers to a
lock that exists, it inserts the new lines at the end of the `[numbers]`
table and keeps every other line of the file as it was. It parses the result
before writing it. If the result would not read back as the old entries plus
the new ones, it writes nothing.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ferrule.built import NUMBERINGS, BuiltProject, Numbering
from ferrule.findings import Finding, Level, Where

LOCK_NAME = "ferrule.lock"

_HEADER = """\
# ferrule.lock: the wire numbers that the build derived, and any you set by hand.
# The build adds entries and never changes one. To renumber a point, edit its
# entry. To let the build number a point again, delete its entry.
"""
_KEY = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*=""")
_TABLE = re.compile(r"\s*\[")
_NUMBERS_TABLE = re.compile(r"""\s*\[\s*(?:"numbers"|'numbers'|numbers)\s*\]\s*(?:#.*)?$""")
_NUMBERS_KEY = re.compile(r"""\s*(?:"numbers"|'numbers'|numbers)\s*[.=]""")
_AT_LINE = re.compile(r"at line (\d+)")


@dataclass
class Lock:
    """What a lock file holds, with the line of each entry for findings.

    `ok` is False when the file exists and the build could not read all of it.
    `numbering` is None when the file does not set it. `text` is the file's
    text, or "" when there is no file.
    """

    path: Path | None
    text: str = ""
    numbering: Numbering | None = None
    numbers: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    numbering_line: int = 0
    numbers_line: int = 0
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, key: str | None = None) -> Where:
        """Return the file and line of the entry for *key*, or of the numbering setting."""
        line = self.numbering_line if key is None else self.lines.get(key, self.numbers_line)
        return Where(str(self.path) if self.path else LOCK_NAME, line)


def lock_path(drawing: str | Path) -> Path:
    """Return the path of the lock that belongs to the drawing file *drawing*."""
    return Path(drawing).resolve().parent / LOCK_NAME


def read_lock(path: str | Path | None) -> Lock:
    """Read the lock at *path*. A missing file is an empty lock.

    A mistake in the file becomes a finding in `Lock.findings`.
    """
    if path is None:
        return Lock(None)
    path = Path(path)
    lock = Lock(path)
    if not path.exists():
        return lock
    text = path.read_text(encoding="utf-8-sig")
    lock.text = text
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        found = _AT_LINE.search(str(err))
        lock.ok = False
        _report(
            lock,
            "lock-syntax",
            int(found[1]) if found else 0,
            f"{path.name} is not valid TOML: {err}.",
            "Correct the line. The build does not write the lock until it can read it.",
        )
        return lock
    lock.lines, lock.numbering_line, lock.numbers_line = _entry_lines(text)
    numbering = data.pop("numbering", None)
    if numbering is not None:
        if numbering in NUMBERINGS:
            lock.numbering = numbering
        else:
            _report(
                lock,
                "lock-value",
                lock.numbering_line,
                f"numbering = {numbering!r} is not a numbering format.",
                f"Write one of: {', '.join(repr(n) for n in NUMBERINGS)}.",
            )
    numbers = data.pop("numbers", {})
    if not isinstance(numbers, dict):
        _report(
            lock,
            "lock-value",
            lock.numbers_line,
            "numbers is not a table.",
            'Write the wire numbers as a table: [numbers] then "LS1:2" = "1".',
        )
        numbers = {}
    for key, value in numbers.items():
        line = lock.lines.get(key, lock.numbers_line)
        if ":" not in key:
            _report(
                lock,
                "lock-value",
                line,
                f"The key {key!r} does not name a pin.",
                'Key each number by a pin on its point: "LS1:2" = "1".',
            )
        elif isinstance(value, bool) or not isinstance(value, str | int) or str(value) == "":
            _report(
                lock,
                "lock-value",
                line,
                f"The number for {key} is {value!r}, which is not a wire number.",
                f'Write the number as text: "{key}" = "27".',
            )
        else:
            lock.numbers[key] = str(value)
    if any(f.code == "lock-value" for f in lock.findings):
        # Adding to the file could repeat a key that the build skipped.
        lock.ok = False
    for key in data:
        _report(
            lock,
            "lock-unknown",
            0,
            f"{path.name} has an entry {key!r}, which this version of ferrule does not read.",
            "Remove it, or update ferrule.",
            level="warning",
        )
    return lock


def render_lock(numbering: Numbering, numbers: dict[str, str]) -> str:
    """Return the text of a new lock file."""
    lines = [_HEADER, f"numbering = {_quote(numbering)}", "", "[numbers]"]
    lines += [_entry(key, value) for key, value in numbers.items()]
    return "\n".join(lines) + "\n"


def write_lock(built: BuiltProject, path: str | Path | None = None) -> bool:
    """Add the new numbers of *built* to its lock file. Return True if the file changed.

    *path* defaults to the lock that the build read. The file is left alone
    when the build could not read it, and when there is nothing to add.
    """
    target = Path(path) if path is not None else built.lock_file
    if target is None or not built.lock_ok:
        return False
    target = Path(target)
    if not target.exists():
        text = render_lock(built.numbering, built.lock)
        target.write_text(text, encoding="utf-8", newline="\n")
        return True
    if not built.new_numbers:
        return False
    text = add_numbers(target.read_text(encoding="utf-8-sig"), built.new_numbers)
    if text is None:
        raise ValueError(
            f"{target} has a [numbers] table that the build can't add to. "
            "Run ferrule check to see why."
        )
    target.write_text(text, encoding="utf-8", newline="\n")
    return True


def add_numbers(text: str, new: dict[str, str]) -> str | None:
    """Return the lock *text* with the *new* numbers added, or None if that is not safe.

    The result must read back as the old entries plus the new ones. That fails
    when the file writes `numbers` as an inline or dotted table, or already
    has one of the new keys.
    """
    try:
        old = tomllib.loads(text)
        result = _insert(text, new)
        after = tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        return None
    numbers = old.get("numbers", {})
    if not isinstance(numbers, dict) or set(numbers) & set(new):
        return None
    expected = {**old, "numbers": {**numbers, **new}}
    return result if after == expected else None


def _insert(text: str, new: dict[str, str]) -> str:
    """Return *text* with *new* entries added at the end of its `[numbers]` table."""
    lines = text.splitlines()
    added = [_entry(key, value) for key, value in new.items()]
    start = next((i for i, line in enumerate(lines) if _NUMBERS_TABLE.match(line)), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        return "\n".join([*lines, "", "[numbers]", *added]) + "\n"
    end = next(
        (i for i in range(start + 1, len(lines)) if _TABLE.match(lines[i])),
        len(lines),
    )
    # Put the new entries after the table's last entry, before any blank lines.
    at = end
    while at > start + 1 and not lines[at - 1].strip():
        at -= 1
    return "\n".join(lines[:at] + added + lines[at:]) + "\n"


def _entry_lines(text: str) -> tuple[dict[str, int], int, int]:
    """Return the line of each `[numbers]` key, of `numbering`, and of the numbers table."""
    keys: dict[str, int] = {}
    numbering = numbers = 0
    table = ""
    for n, line in enumerate(text.splitlines(), 1):
        if _NUMBERS_TABLE.match(line):
            table, numbers = "[numbers]", n
            continue
        if _TABLE.match(line):
            table = line.strip()
            continue
        if table == "" and not numbers and _NUMBERS_KEY.match(line):
            numbers = n
        found = _KEY.match(line)
        if not found:
            continue
        key = found[1] if found[1] is not None else found[2] or found[3]
        if found[1] is not None:
            key = key.replace('\\"', '"').replace("\\\\", "\\")
        if table == "" and key == "numbering":
            numbering = n
        elif table == "[numbers]":
            keys.setdefault(key, n)
    return keys, numbering, numbers


def _entry(key: str, value: str) -> str:
    return f"{_quote(key)} = {_quote(value)}"


def _quote(text: str) -> str:
    out = []
    for char in text:
        if char in '"\\':
            out.append("\\" + char)
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _report(
    lock: Lock, code: str, line: int, message: str, fix: str, level: Level = "error"
) -> None:
    where = Where(str(lock.path) if lock.path else LOCK_NAME, line)
    lock.findings.append(Finding(code, level, where, message, fix))
