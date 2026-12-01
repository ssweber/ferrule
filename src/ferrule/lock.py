"""Read and write `ferrule.lock`, the TOML file next to the drawing file.

The lock holds the wire numbers that a build derived or that a person set by
hand. Each number is keyed by one pin on its point:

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

from ferrule.built import BuiltProject
from ferrule.findings import Finding, Level, Where, finding, site

LOCK_NAME = "ferrule.lock"

_HEADER = """\
# ferrule.lock: the wire numbers that the build derived, and any you set by hand.
# The build adds entries and never changes one. To renumber a point, edit its
# entry. To let the build number a point again, delete its entry.
"""
_KEY = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*=""")
_TABLE = re.compile(r"\s*\[")
_TABLE_NAME = re.compile(r"""\s*\[\[?\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))""")
_NUMBERS_TABLE = re.compile(r"""\s*\[\s*(?:"numbers"|'numbers'|numbers)\s*\]\s*(?:#.*)?$""")
_NUMBERS_KEY = re.compile(r"""\s*(?:"numbers"|'numbers'|numbers)\s*[.=]""")
_AT_LINE = re.compile(r"\s*\(at line (\d+)(?:, column (\d+))?\)")


@dataclass
class Lock:
    """What a lock file holds, with the line of each entry for findings.

    `ok` is False when the file exists and the build could not read all of it.
    `text` is the file's text, or "" when there is no file.
    """

    path: Path | None
    text: str = ""
    numbers: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    numbers_line: int = 0
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, key: str) -> Where:
        """Return the file and line of the entry for *key*."""
        return Where(_file(self), self.lines.get(key, self.numbers_line))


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
        line = int(found[1]) if found else 0
        col = int(found[2]) if found and found[2] else 0
        message = _AT_LINE.sub("", str(err))
        lock.findings.append(
            finding(
                "lock-syntax",
                site(
                    Where(_file(lock), line, col),
                    f"not valid TOML: {message[:1].lower()}{message[1:]}",
                ),
                hint="correct the line; the build writes no lock until it can read this one",
            )
        )
        return lock
    lock.lines, top, lock.numbers_line = _entry_lines(text)
    numbers = data.pop("numbers", {})
    if not isinstance(numbers, dict):
        _report(
            lock,
            "lock-value",
            lock.numbers_line,
            "not a table",
            'write the wire numbers as a table: [numbers], then "LS1:2" = "1"',
            token="numbers",
        )
        numbers = {}
    for key, value in numbers.items():
        line = lock.lines.get(key, lock.numbers_line)
        if ":" not in key:
            _report(
                lock,
                "lock-value",
                line,
                "not a pin",
                'key each number by a pin on its point, such as "LS1:2" = "1"',
                token=key,
            )
        elif isinstance(value, bool) or not isinstance(value, str | int) or str(value) == "":
            _report(
                lock,
                "lock-value",
                line,
                f"{value!r} is not a wire number",
                f'write the number as text, such as "{key}" = "27"',
                token=key,
            )
        else:
            lock.numbers[key] = str(value)
    if any(f.code == "lock-value" for f in lock.findings):
        # Adding to the file could repeat a key that the build skipped.
        lock.ok = False
    for key, value in data.items():
        hint = "remove it, or update ferrule"
        if key == "numbering":
            hint = (
                "set the format in the drawing file instead: delete this line and write "
                f'Project("Name", numbering="{value}") under the import'
            )
        _report(
            lock,
            "lock-unknown",
            top.get(key, 0),
            f"this version of ferrule does not read {key!r}",
            hint,
            token=key,
            level="warning",
        )
    return lock


def render_lock(numbers: dict[str, str]) -> str:
    """Return the text of a new lock file."""
    lines = [_HEADER, "[numbers]"]
    lines += [_entry(key, value) for key, value in numbers.items()]
    return "\n".join(lines) + "\n"


def new_numbers(built: BuiltProject) -> dict[str, str]:
    """Return the numbers that *built* derived, keyed by each point's anchor pin.

    These are the entries that `write_lock()` adds to the lock.
    """
    return {p.anchor: p.name for p in built.points if p.origin == "derived" and p.anchor and p.name}


def write_lock(built: BuiltProject, path: str | Path | None = None) -> bool:
    """Add the new numbers of *built* to its lock file. Return True if the file changed.

    *path* defaults to `ferrule.lock` next to the drawing file. Pass the lock
    that the build read, if it read another one. A missing lock is created.
    The file is left alone when it can't be read, when the build has nothing
    to add, and when the numbers can't be added without changing its meaning.
    """
    if path is None and built.file is None:
        return False
    target = Path(path) if path is not None else lock_path(built.file or "")
    new = new_numbers(built)
    if not target.exists():
        target.write_text(render_lock(new), encoding="utf-8", newline="\n")
        return True
    lock = read_lock(target)
    new = {key: number for key, number in new.items() if key not in lock.numbers}
    if not lock.ok or not new:
        return False
    text = add_numbers(lock.text, new)
    if text is None:
        return False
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


def _entry_lines(text: str) -> tuple[dict[str, int], dict[str, int], int]:
    """Return the line of each `[numbers]` key, of each top-level key, and of the numbers table."""
    keys: dict[str, int] = {}
    top: dict[str, int] = {}
    numbers = 0
    table = ""
    for n, line in enumerate(text.splitlines(), 1):
        if _NUMBERS_TABLE.match(line):
            table, numbers = "[numbers]", n
            continue
        if _TABLE.match(line):
            table = line.strip()
            # A table's first key is a top-level key of the file.
            named = _TABLE_NAME.match(line)
            if named:
                top.setdefault(_key_text(named), n)
            continue
        if table == "" and not numbers and _NUMBERS_KEY.match(line):
            numbers = n
        found = _KEY.match(line)
        if not found:
            continue
        key = _key_text(found)
        if table == "[numbers]":
            keys.setdefault(key, n)
        elif table == "":
            top.setdefault(key, n)
    return keys, top, numbers


def _key_text(found: re.Match[str]) -> str:
    """Return the key that a match of `_KEY` or `_TABLE_NAME` found, with escapes undone."""
    if found[1] is not None:
        return found[1].replace('\\"', '"').replace("\\\\", "\\")
    return found[2] or found[3]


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
    lock: Lock, code: str, line: int, label: str, hint: str, *, token: str, level: Level = "error"
) -> None:
    where = Where(_file(lock), line)
    lock.findings.append(finding(code, site(where, label, token), hint=hint, level=level))


def _file(lock: Lock) -> str:
    return str(lock.path) if lock.path else LOCK_NAME
