"""Read and write `ferrule.lock`, the TOML file next to the drawing file.

The lock holds the wire numbers and the terminals that a build picked or that
a person set by hand. Each number is keyed by one pin on its point. A separate
terminal is keyed by its strip and what it is wired to. The terminal of a wire
on a bank is keyed by the bank and the other end of the wire:

    [numbers]
    "TS2:2" = "27"

    [terminals]
    "TB4 LS1:2 PLC1:X1" = "1"
    "TB2:P LS1:1" = "3"

A person can also set the gauge of the wires on a point. Each gauge is keyed
by one pin on its point, as a number is. The build writes no gauge:

    [gauges]
    "FU1:2T1" = "16 AWG"

The build reads the file with `tomllib`. `write_lock()` writes it by hand,
because the standard library has no TOML writer. When it adds entries to a
lock that exists, it inserts the new lines at the end of their
table and keeps every other line of the file as it was. It parses the result
before writing it. If the result would not read back as the old entries plus
the new ones, it writes nothing.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ferrule.built import BuiltProject
from ferrule.data import awg_sizes
from ferrule.findings import Finding, Level, Where, finding, site

LOCK_NAME = "ferrule.lock"

_HEADER = """\
# ferrule.lock: the wire numbers that the build derived, the terminals that it
# picked, and any you set by hand. The build adds entries and never changes one.
# To change a number or a terminal, edit its entry. To let the build choose
# again, delete its entry.
"""
_KEY = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*=""")
_TABLE = re.compile(r"\s*\[")
_TABLE_NAME = re.compile(r"""\s*\[\[?\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))""")
TABLES = ("numbers", "terminals", "gauges")
_TABLE_LINE = {
    name: re.compile(rf"""\s*\[\s*(?:"{name}"|'{name}'|{name})\s*\]\s*(?:#.*)?$""")
    for name in TABLES
}
_TABLE_KEY = {name: re.compile(rf"""\s*(?:"{name}"|'{name}'|{name})\s*[.=]""") for name in TABLES}
_AT_LINE = re.compile(r"\s*\(at line (\d+)(?:, column (\d+))?\)")


@dataclass
class Lock:
    """What a lock file holds, with the line of each entry for findings.

    `numbers` are the wire numbers, and `terminals` the terminals, as
    the strips mark them. `gauges` maps a pin to the size of the wires on
    its point in AWG, such as "16" for an entry "16 AWG".
    `lines` holds the line of each number and terminal, and `gauge_lines`
    the line of each gauge. `tables` holds the line of each table.
    `ok` is False when the file exists and the build could not read all of
    it, apart from `[gauges]`. Then the build adds no entry to it.
    `text` is the file's text, or "" when there is no file.
    """

    path: Path | None
    text: str = ""
    numbers: dict[str, str] = field(default_factory=dict)
    terminals: dict[str, str] = field(default_factory=dict)
    gauges: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    gauge_lines: dict[str, int] = field(default_factory=dict)
    tables: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, key: str) -> Where:
        """Return the file and line of the number or the terminal for *key*."""
        table = "terminals" if key in self.terminals else "numbers"
        return Where(_file(self), self.line(key, table))

    def gauge_where(self, key: str) -> Where:
        """Return the file and line of the gauge for *key*."""
        return Where(_file(self), self.line(key, "gauges"))

    def line(self, key: str, table: str) -> int:
        """Return the line of the entry for *key*, or of its *table* when the entry has no line."""
        lines = self.gauge_lines if table == "gauges" else self.lines
        return lines.get(key, self.tables.get(table, 0))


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
    lock.lines, lock.gauge_lines, top, lock.tables = _entry_lines(text)
    for key, value in _table(lock, data, "numbers", _NUMBERS_FIX).items():
        if ":" not in key:
            hint = 'key each number by a pin on its point, such as "LS1:2" = "1"'
            _not_a(lock, "numbers", key, "not a pin", hint)
        elif isinstance(value, bool) or not isinstance(value, str | int) or str(value) == "":
            label = f"{value!r} is not a wire number"
            hint = f'write the number as text, such as "{key}" = "27"'
            _not_a(lock, "numbers", key, label, hint)
        else:
            lock.numbers[key] = str(value)
    for key, value in _table(lock, data, "terminals", _TERMINALS_FIX).items():
        if " " not in key:
            hint = 'key each terminal by its strip and a wire end, such as "TB4 LS1:2" = "1"'
            _not_a(lock, "terminals", key, "no wire end", hint)
        elif isinstance(value, bool) or not isinstance(value, str | int) or not str(value).strip():
            label = f"{value!r} is not a terminal number"
            hint = f'write the number as text, such as "{key}" = "3"'
            _not_a(lock, "terminals", key, label, hint)
        else:
            lock.terminals[key] = str(value)
    if any(f.code == "lock-value" for f in lock.findings):
        # Adding to the file could repeat a key that the build skipped. The build
        # writes no gauge, so a mistake in [gauges] can't cause that.
        lock.ok = False
    for key, value in _table(lock, data, "gauges", _GAUGES_FIX).items():
        size = _gauge(value)
        if ":" not in key:
            hint = 'key each gauge by a pin on its point, such as "LS1:2" = "16 AWG"'
            _not_a(lock, "gauges", key, "not a pin", hint)
        elif size is None:
            label = f"{value!r} is not a wire size"
            hint = f'write the size as text in AWG, such as "{key}" = "16 AWG"'
            _not_a(lock, "gauges", key, label, hint)
        else:
            lock.gauges[key] = size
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


_NUMBERS_FIX = 'write the wire numbers as a table: [numbers], then "LS1:2" = "1"'
_TERMINALS_FIX = 'write the terminals as a table: [terminals], then "TB4 LS1:2" = "1"'
_GAUGES_FIX = 'write the gauges as a table: [gauges], then "LS1:2" = "16 AWG"'
_AWG = re.compile(r"(\d+|\d/0) AWG")


def _gauge(value: object) -> str | None:
    """Return the size that a gauge entry such as "16 AWG" gives, or None when it gives none.

    The size must be one that an ampacity table in the data files lists.
    """
    found = _AWG.fullmatch(value) if isinstance(value, str) else None
    return found[1] if found and found[1] in awg_sizes() else None


def _table(lock: Lock, data: dict[str, Any], name: str, fix: str) -> dict[str, Any]:
    """Take the table *name* out of *data* and return it, or report a value that is not a table."""
    table = data.pop(name, {})
    if isinstance(table, dict):
        return table
    _report(lock, "lock-value", lock.tables.get(name, 0), "not a table", fix, token=name)
    return {}


def _not_a(lock: Lock, table: str, key: str, label: str, hint: str) -> None:
    _report(lock, "lock-value", lock.line(key, table), label, hint, token=key)


def render_lock(new: dict[str, dict[str, str]]) -> str:
    """Return the text of a new lock file with the entries of each table in *new*."""
    return _insert(_HEADER + "\n[numbers]\n", new)


def new_numbers(built: BuiltProject) -> dict[str, str]:
    """Return the numbers that *built* derived, keyed by each point's anchor pin.

    These are the entries that `write_lock()` adds to the lock.
    """
    return {p.anchor: p.name for p in built.points if p.origin == "derived" and p.anchor and p.name}


def new_terminals(built: BuiltProject) -> dict[str, str]:
    """Return the terminals that *built* picked and its lock did not have, by their lock keys."""
    return {t.key: str(t.number) for t in built.terminals if t.origin == "derived"}


def write_lock(built: BuiltProject, path: str | Path | None = None) -> bool:
    """Add the new numbers and terminals of *built* to its lock file. Return True if the file changed.

    *path* defaults to `ferrule.lock` next to the drawing file. Pass the lock
    that the build read, if it read another one. A missing lock is created.
    The file is left alone when it can't be read, when the build has nothing
    to add, and when the entries can't be added without changing its meaning.
    """
    if path is None and built.file is None:
        return False
    target = Path(path) if path is not None else lock_path(built.file or "")
    new = {"numbers": new_numbers(built), "terminals": new_terminals(built)}
    if not target.exists():
        target.write_text(render_lock(new), encoding="utf-8", newline="\n")
        return True
    lock = read_lock(target)
    for name, old in (("numbers", lock.numbers), ("terminals", lock.terminals)):
        new[name] = {key: value for key, value in new[name].items() if key not in old}
    if not lock.ok or not any(new.values()):
        return False
    text = add_entries(lock.text, new)
    if text is None:
        return False
    target.write_text(text, encoding="utf-8", newline="\n")
    return True


def add_entries(text: str, new: dict[str, dict[str, str]]) -> str | None:
    """Return the lock *text* with the *new* entries of each table, or None if that is not safe.

    The result must read back as the old entries plus the new ones. That fails
    when the file writes a table as an inline or dotted table, or already
    has one of the new keys.
    """
    try:
        old = tomllib.loads(text)
        result = _insert(text, new)
        after = tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        return None
    expected = dict(old)
    for name, added in new.items():
        table = old.get(name, {})
        if added:
            if not isinstance(table, dict) or set(table) & set(added):
                return None
            expected[name] = {**table, **added}
    return result if after == expected else None


def _insert(text: str, new: dict[str, dict[str, str]]) -> str:
    """Return *text* with the *new* entries of each table added at the end of that table."""
    lines = text.splitlines()
    for name, entries in new.items():
        if not entries:
            continue
        added = [lock_entry(key, value) for key, value in entries.items()]
        header = _TABLE_LINE[name]
        start = next((i for i, line in enumerate(lines) if header.match(line)), None)
        if start is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", f"[{name}]", *added]
            continue
        end = next(
            (i for i in range(start + 1, len(lines)) if _TABLE.match(lines[i])),
            len(lines),
        )
        # Put the new entries after the table's last entry, before any blank lines.
        at = end
        while at > start + 1 and not lines[at - 1].strip():
            at -= 1
        lines[at:at] = added
    return "\n".join(lines) + "\n"


def _entry_lines(
    text: str,
) -> tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, int]]:
    """Return the line of each key of the lock's tables, of each top-level key, and of each table.

    The keys of numbers and terminals come first, then the keys of gauges.
    A gauge is keyed by a pin, as a number is, so its keys have a map of
    their own.
    """
    keys: dict[str, int] = {}
    gauges: dict[str, int] = {}
    top: dict[str, int] = {}
    tables: dict[str, int] = {}
    table = ""
    for n, line in enumerate(text.splitlines(), 1):
        name = next((t for t in TABLES if _TABLE_LINE[t].match(line)), None)
        if name is not None:
            table = name
            tables[name] = n
            continue
        if _TABLE.match(line):
            table = line.strip()
            # A table's first key is a top-level key of the file.
            named = _TABLE_NAME.match(line)
            if named:
                top.setdefault(_key_text(named), n)
            continue
        dotted = next((t for t in TABLES if _TABLE_KEY[t].match(line)), None)
        if table == "" and dotted is not None:
            tables.setdefault(dotted, n)
        found = _KEY.match(line)
        if not found:
            continue
        key = _key_text(found)
        if table == "gauges":
            gauges.setdefault(key, n)
        elif table in TABLES:
            keys.setdefault(key, n)
        elif table == "":
            top.setdefault(key, n)
    return keys, gauges, top, tables


def _key_text(found: re.Match[str]) -> str:
    """Return the key that a match of `_KEY` or `_TABLE_NAME` found, with escapes undone."""
    if found[1] is not None:
        return found[1].replace('\\"', '"').replace("\\\\", "\\")
    return found[2] or found[3]


def lock_entry(key: str, value: str) -> str:
    """Return the line of the entry *key* in a lock file."""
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
