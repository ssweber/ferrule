"""Read and write `ferrule.lock`, the TOML file next to the drawing file.

The lock holds the wire numbers and the terminals that a build picked or that
a person set by hand. Each number is keyed by one pin on its point. The
terminal of a wire on a bank is keyed by the bank and the other end of the
wire:

    [numbers]
    "TS2:12" = "27"

    [terminals]
    "TB2:P LS1:13" = "3"

The lock also holds each chain that the build made from a full screw.
The key is the full screw, and the value lists the
screws that the chain runs through after it, in order:

    [chains]
    "SS1:2" = ["R1:A1", "R2:A1", "R3:A1"]

A person can also set the gauge of the wires on a point. Each gauge is keyed
by one pin on its point, as a number is. The build writes no gauge:

    [gauges]
    "FU1:2" = "16 AWG"

`ferrule unlock` deletes the entry of a number, a terminal or a chain
(`ferrule.unlock`). A wire number is never used again, because a marker with
it may still be in the panel. So the command also records the highest number
that it ever deleted, above the tables. The next new number is higher:

    highest_freed = "27"

The lock holds no setting of the project and no place on a page. So when you
delete the lock, the build derives the numbers and the terminals again, and
nothing else changes.

The build reads the file with `tomllib`. `write_lock()` writes it by hand,
because the standard library has no TOML writer. When it adds entries to a
lock that exists, it inserts the new lines at the end of their
table and keeps every other line of the file as it was. It parses the result
before writing it. If the result would not read back as the old entries plus
the new ones, it writes nothing. When the file is not the one that the build
read, it raises `LockChanged`.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ferrule.built import BuiltProject
from ferrule.data import listed_size
from ferrule.findings import Finding, Level, Where, finding, shown, site
from ferrule.ids import PinId, keyable, pin_key

LOCK_NAME = "ferrule.lock"

_HEADER = """\
# ferrule.lock: the wire numbers that the build derived, the terminals that it
# picked, the chains that it made, and any you set by hand. The build adds
# entries and never changes one. To change a number, a terminal or a chain,
# edit its entry. To let the build choose again, run `ferrule unlock`. That
# command writes highest_freed, so that the build never uses a freed number again.
"""
_FREED = "highest_freed"
_DIGITS = "0123456789"
_LINE = re.compile(r"[^\r\n]*(?:\r*\n|\r)|[^\r\n]+")
_VALUE = re.compile(r"""\s*(?:"[^"]*"|'[^']*'|[^\s#]+)""")
_KEY = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*=""")
_TABLE = re.compile(r"\s*\[")
_TABLE_NAME = re.compile(r"""\s*\[\[?\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))""")
TABLES = ("numbers", "terminals", "chains", "gauges")
_TABLE_LINE = {
    name: re.compile(rf"""\s*\[\s*(?:"{name}"|'{name}'|{name})\s*\]\s*(?:#.*)?$""")
    for name in TABLES
}
_TABLE_KEY = {name: re.compile(rf"""\s*(?:"{name}"|'{name}'|{name})\s*[.=]""") for name in TABLES}
_AT_LINE = re.compile(r"\s*\(at line (\d+)(?:, column (\d+))?\)")


@dataclass
class Lock:
    """What a lock file holds, with the line of each entry for findings.

    The reader turns each key and screw of `[numbers]`, `[gauges]` and
    `[chains]` into the `PinId` that it names (`ids.pin_key`). No code after
    the reader parses their text.

    `numbers` maps a pin to the wire number of its point. `terminals` maps
    the text of a `[terminals]` key to the terminal, as the strip marks it.
    Its key stays text, because only the drawing can tell where the strip's
    tag ends and what kind of end each name is. `terminals.pick` reads the
    key against the drawing.
    `gauges` maps a pin to the size of the wires on its point in AWG, such
    as "16" for an entry "16 AWG". `chains` maps a full screw to the screws
    of its chain, in order. `highest_freed` is the highest number that
    `ferrule unlock` deleted, or 0.
    `lines` holds the line of each number and terminal, `chain_lines` the
    line of each chain, and `gauge_lines` the line of each gauge. `tables`
    holds the line of each table.
    `ok` is False when the file exists and the build could not read all of
    it, apart from `[gauges]`. Then the build adds no entry to it.
    `text` is the file's text, or "" when there is no file. Each byte that
    is not UTF-8 is escaped in it, such as `\\xe9`.
    """

    path: Path | None
    text: str = ""
    numbers: dict[PinId, str] = field(default_factory=dict)
    terminals: dict[str, str] = field(default_factory=dict)
    gauges: dict[PinId, str] = field(default_factory=dict)
    chains: dict[PinId, tuple[PinId, ...]] = field(default_factory=dict)
    highest_freed: int = 0
    lines: dict[PinId | str, int] = field(default_factory=dict)
    gauge_lines: dict[PinId, int] = field(default_factory=dict)
    chain_lines: dict[PinId, int] = field(default_factory=dict)
    tables: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, key: PinId | str) -> Where:
        """Return the file and line of the number for the pin *key*, or of the terminal for the text *key*."""
        table = "numbers" if isinstance(key, PinId) else "terminals"
        return Where(_file(self), self.line(key, table))

    def gauge_where(self, key: PinId) -> Where:
        """Return the file and line of the gauge for *key*."""
        return Where(_file(self), self.line(key, "gauges"))

    def chain_where(self, key: PinId) -> Where:
        """Return the file and line of the chain for *key*."""
        return Where(_file(self), self.line(key, "chains"))

    def line(self, key: PinId | str, table: str) -> int:
        """Return the line of the entry for *key*, or of its *table* when the entry has no line."""
        lines: Mapping[Any, int] = {"gauges": self.gauge_lines, "chains": self.chain_lines}.get(
            table, self.lines
        )
        return lines.get(key, self.tables.get(table, 0))


def counted(number: str) -> int:
    """Return the wire number *number* as the build counts it, or 0 for one such as "27A".

    The build derives only numbers of plain digits.
    """
    return int(number) if number and all(c in _DIGITS for c in number) else 0


def unlock_command(drawing: str, table: str, key: str) -> str | None:
    """Return the command that deletes the entry *key* of *table* from the lock beside *drawing*.

    Return None when a shell would read the path or the key as other text.
    The command could then free another entry.
    """
    path = shown(drawing)
    if any(c in path + key for c in '"$`'):
        return None
    # Behind `--`, a tag such as -K1 is not read as an option.
    end = "-- " if key.startswith("-") else ""
    return f'ferrule unlock "{path}" --table {table} {end}"{key}"'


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
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as err:
        lock.ok = False
        # The text tells this file from a missing one, so that `reread()` sees a change.
        lock.text = path.read_text(encoding="utf-8-sig", errors="backslashreplace")
        line = len((err.object[: err.start] + b"?").splitlines())
        lock.findings.append(
            finding(
                "lock-syntax",
                site(Where(_file(lock), line), "not UTF-8 text"),
                hint="save the file as UTF-8; the build writes no lock until it can read this one",
            )
        )
        return lock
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
    lines, top, lock.tables = _entry_lines(text)

    def not_a(table: str, key: str, label: str, hint: str) -> None:
        line = lines[table].get(key, lock.tables.get(table, 0))
        _report(lock, "lock-value", line, label, hint, token=key)

    for key, value in _table(lock, data, "numbers", _NUMBERS_FIX).items():
        pin = pin_key(key)
        if pin is None:
            hint = 'key each number by a pin on its point, such as "LS1:14" = "1"'
            not_a("numbers", key, "not a pin", hint)
        elif isinstance(value, bool) or not isinstance(value, str | int) or str(value) == "":
            label = f"{value!r} is not a wire number"
            hint = f'write the number as text, such as "{key}" = "27"'
            not_a("numbers", key, label, hint)
        else:
            lock.numbers[pin] = str(value)
            _keep_line(lock.lines, pin, lines["numbers"], key)
    for key, value in _table(lock, data, "terminals", _TERMINALS_FIX).items():
        if " " not in key:
            hint = 'key each terminal by its bank and a wire end, such as "TB2:P LS1:13" = "1"'
            not_a("terminals", key, "no wire end", hint)
        elif isinstance(value, bool) or not isinstance(value, str | int) or not str(value).strip():
            label = f"{value!r} is not a terminal number"
            hint = f'write the number as text, such as "{key}" = "3"'
            not_a("terminals", key, label, hint)
        else:
            lock.terminals[key] = str(value)
            _keep_line(lock.lines, key, lines["terminals"], key)
    for key, value in _table(lock, data, "chains", _CHAINS_FIX).items():
        pin, screws = pin_key(key), _screws(value)
        if pin is None:
            hint = 'key each chain by its full screw, such as "SS1:2" = ["R1:A1", "R2:A1"]'
            not_a("chains", key, "not a pin", hint)
        elif screws is None:
            hint = f'write the screws of the chain as a list, such as "{key}" = ["R1:A1", "R2:A1"]'
            not_a("chains", key, f"{value!r} is not a list of screws", hint)
        elif twice := next((s for s in screws if screws.count(s) > 1), None):
            not_a("chains", key, f"lists {twice} twice", "name each screw once")
        else:
            lock.chains[pin] = screws
            _keep_line(lock.chain_lines, pin, lines["chains"], key)
    if _FREED in data:
        value = data.pop(_FREED)
        plain = isinstance(value, str | int) and not isinstance(value, bool)
        lock.highest_freed = counted(str(value)) if plain else 0
        if not lock.highest_freed:
            label = f"{value!r} is not a wire number"
            hint = f'write the highest number that you freed, such as {_FREED} = "27"'
            _report(lock, "lock-value", top.get(_FREED, 0), label, hint, token=_FREED)
    if any(f.code == "lock-value" for f in lock.findings):
        # Adding to the file could repeat a key that the build skipped. The build
        # writes no gauge, so a mistake in [gauges] can't cause that.
        lock.ok = False
    for key, value in _table(lock, data, "gauges", _GAUGES_FIX).items():
        pin, size = pin_key(key), _gauge(value)
        if pin is None:
            hint = 'key each gauge by a pin on its point, such as "LS1:14" = "16 AWG"'
            not_a("gauges", key, "not a pin", hint)
        elif size is None:
            label = f"{value!r} is not a wire size"
            hint = f'write the size as text in AWG, such as "{key}" = "16 AWG"'
            not_a("gauges", key, label, hint)
        else:
            lock.gauges[pin] = size
            _keep_line(lock.gauge_lines, pin, lines["gauges"], key)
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


_NUMBERS_FIX = 'write the wire numbers as a table: [numbers], then "LS1:14" = "1"'
_TERMINALS_FIX = 'write the terminals as a table: [terminals], then "TB2:P LS1:13" = "1"'
_GAUGES_FIX = 'write the gauges as a table: [gauges], then "LS1:14" = "16 AWG"'
_CHAINS_FIX = 'write the chains as a table: [chains], then "SS1:2" = ["R1:A1", "R2:A1"]'
_AWG = re.compile(r"(\d+|\d/0) AWG")


def _screws(value: object) -> tuple[PinId, ...] | None:
    """Return the screws that a chain entry lists, or None when the entry is not a list of pins."""
    if not isinstance(value, list) or not value:
        return None
    screws = tuple(pin for s in value if isinstance(s, str) and (pin := pin_key(s)) is not None)
    return screws if len(screws) == len(value) else None


def _gauge(value: object) -> str | None:
    """Return the size that a gauge entry such as "16 AWG" gives, or None when it gives none.

    The size must be one that an ampacity table in the data files lists
    (`listed_size()`).
    """
    found = _AWG.fullmatch(value) if isinstance(value, str) else None
    return found[1] if found and listed_size(found[1]) else None


def _table(lock: Lock, data: dict[str, Any], name: str, fix: str) -> dict[str, Any]:
    """Take the table *name* out of *data* and return it, or report a value that is not a table."""
    table = data.pop(name, {})
    if isinstance(table, dict):
        return table
    _report(lock, "lock-value", lock.tables.get(name, 0), "not a table", fix, token=name)
    return {}


def _keep_line(lines: dict[Any, int], key: PinId | str, read: dict[str, int], text: str) -> None:
    """Store the line of the entry *text*, from the lines *read* of its table, under its *key*."""
    if text in read:
        lines[key] = read[text]


Key = PinId | str
"""The key of a lock entry: the pin of a number or a chain, or the text of a terminal's key."""

Entry = str | tuple[PinId, ...]
"""The value of a lock entry: a number, a terminal, or the screws of a chain."""


def render_lock(new: dict[str, dict[Key, Entry]]) -> str:
    """Return the text of a new lock file with the entries of each table in *new*."""
    return _insert(_HEADER + "\n[numbers]\n", new)


def _numbers(built: BuiltProject) -> dict[PinId, str]:
    """Return the numbers that *built* derived, keyed by each point's anchor pin."""
    return {p.anchor: p.name for p in built.points if p.origin == "derived" and p.anchor and p.name}


def _chains(built: BuiltProject) -> dict[PinId, tuple[PinId, ...]]:
    """Return the chains that *built* made and its lock did not have, keyed by each full screw.

    A chain that names a pin whose name has a colon is left out, because the
    lock can't key an entry by that pin (`ids.keyable`).
    """
    return {
        c.screw: c.path
        for c in built.chains
        if c.origin == "derived" and all(map(keyable, (c.screw, *c.path)))
    }


def new_numbers(built: BuiltProject) -> dict[str, str]:
    """Return the numbers that *built* derived, keyed by the text of each point's anchor pin.

    These are the entries that `write_lock()` adds to the lock, as it writes them.
    """
    return {str(pin): number for pin, number in _numbers(built).items()}


def new_terminals(built: BuiltProject) -> dict[str, str]:
    """Return the terminals that *built* picked and its lock did not have, by their lock keys.

    A pick whose key names several ends is left out.
    """
    return {t.key: str(t.number) for t in built.terminals if t.origin == "derived"}


def new_chains(built: BuiltProject) -> dict[str, tuple[str, ...]]:
    """Return the chains that *built* made and its lock did not have, as the lock writes them.

    The key is the text of each full screw, and the value lists the text of
    each screw of the chain.
    """
    return {str(hub): tuple(map(str, path)) for hub, path in _chains(built).items()}


class LockChanged(Exception):
    """Raised when the lock is not the one that the build read.

    Another wire may already have one of the new numbers, so build again.
    """


def reread(built: BuiltProject, path: Path) -> Lock:
    """Read the lock at *path* again before the build writes a file.

    Raise `LockChanged` when it is not the lock that *built* read. An
    earlier `write_lock()` with the same *built* may have added its entries.
    """
    lock = read_lock(path)
    ours: dict[str, dict[Key, Entry]] = {
        "numbers": {**_numbers(built)},
        "terminals": {**new_terminals(built)},
        "chains": {**_chains(built)},
    }
    # The earlier call added its entries to the old text, or wrote a new file.
    if lock.text not in (
        built.lock_text,
        add_entries(built.lock_text, ours),
        render_lock(ours),
    ):
        raise LockChanged(
            f"{path} is not the lock that the build read, or it changed since; "
            "build again with this lock"
        )
    return lock


def write_lock(built: BuiltProject, path: str | Path | None = None) -> bool:
    """Add the new numbers, terminals and chains of *built* to its lock file.

    Return True if the file changed.

    *path* defaults to `ferrule.lock` next to the drawing file. Pass the lock
    that the build read, if it read another one. A missing lock is created.
    The file is left alone when it can't be read, when the build has nothing
    to add, when it has an entry for a key that several wires share, and
    when the entries can't be added without changing the file's meaning.

    Raise `LockChanged` when a person or another build changed the file after
    *built* read it. The build chose its new numbers and terminals from the
    older text, so the changed file may already use them. A second call with
    the same *built* finds its own entries in the file, and returns False.
    """
    if path is None and built.file is None:
        return False
    target = Path(path) if path is not None else lock_path(built.file or "")
    # A missing file reads as an empty lock.
    lock = reread(built, target)
    if any(t.origin == "unkeyed" and t.key in lock.terminals for t in built.terminals):
        return False
    new: dict[str, dict[Key, Entry]] = {
        "numbers": {k: v for k, v in _numbers(built).items() if k not in lock.numbers},
        "terminals": {k: v for k, v in new_terminals(built).items() if k not in lock.terminals},
        "chains": {k: v for k, v in _chains(built).items() if k not in lock.chains},
    }
    if not target.exists():
        target.write_text(render_lock(new), encoding="utf-8", newline="\n")
        return True
    if not lock.ok or not any(new.values()):
        return False
    text = add_entries(lock.text, new)
    if text is None:
        return False
    target.write_text(text, encoding="utf-8", newline="\n")
    return True


def add_entries(text: str, new: dict[str, dict[Key, Entry]]) -> str | None:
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
            # tomllib reads each key as text, and a TOML array as a list of text.
            read = {
                str(k): list(map(str, v)) if isinstance(v, tuple) else v for k, v in added.items()
            }
            if not isinstance(table, dict) or set(table) & set(read):
                return None
            expected[name] = {**table, **read}
    return result if after == expected else None


def without_entry(text: str, table: str, key: str) -> str | None:
    """Return the lock *text* without the entry *key* of *table*, or None if that is not safe.

    When the entry is a number that the build could derive, `highest_freed`
    in the result is at least that number. The rest of the file stays as it
    was, to the byte. The result must read back as the old lock
    without the entry. That fails when the file writes the table as an
    inline or dotted table.
    """
    mark, text = ("\ufeff", text[1:]) if text.startswith("\ufeff") else ("", text)
    expected = _loads(text)
    value = expected[table].pop(key)
    lines = _LINE.findall(text)
    cut = _cut(lines, key, expected)
    if cut is None:
        return None
    if table == "numbers":
        freed = counted(str(value))
        if freed > counted(str(expected.get(_FREED, ""))):
            cut = _freed(cut, freed)
            expected[_FREED] = str(freed)
    result = "".join(cut)
    try:
        return mark + result if _loads(result) == expected else None
    except tomllib.TOMLDecodeError:
        return None


def _cut(lines: list[str], key: str, expected: dict[str, Any]) -> list[str] | None:
    """Return *lines* without the entry *key* whose removal makes them read as *expected*, or None.

    Several tables can have the key, and the value of a chain can run over
    several lines. So this tries each line that starts with the key, and
    removes the lines whose removal leaves exactly *expected*.
    """
    for start, line in enumerate(lines):
        found = _KEY.match(line)
        if found is None or _key_text(found) != key:
            continue
        for end in range(start + 1, len(lines) + 1):
            left = lines[:start] + lines[end:]
            try:
                after = _loads("".join(left))
            except tomllib.TOMLDecodeError:
                continue  # The rest of the entry's value is still there.
            if after == expected:
                return left
            break  # This line is the entry of another table.
    return None


def _freed(lines: list[str], number: int) -> list[str]:
    """Return *lines* with `highest_freed` set to *number*, above the first table."""
    table = next((i for i, line in enumerate(lines) if _TABLE.match(line)), len(lines))
    for i, line in enumerate(lines[:table]):
        found = _KEY.match(line)
        if found is not None and _key_text(found) == _FREED:
            # The user may have a comment behind the value.
            rest = _VALUE.sub(f' "{number}"', line[found.end() :], count=1)
            return [*lines[:i], line[: found.end()] + rest, *lines[i + 1 :]]
    # A comment that stands on the table stays there.
    while table and lines[table - 1].lstrip().startswith("#"):
        table -= 1
    end = lines[0][len(lines[0].rstrip("\r\n")) :] if lines else "\n"
    return [*lines[:table], f'{_FREED} = "{number}"{end}', end, *lines[table:]]


def _loads(text: str) -> dict[str, Any]:
    """Parse the TOML *text* with any line ends, as `read_lock()` reads the file."""
    return tomllib.loads(text.replace("\r\n", "\n").replace("\r", "\n"))


def _insert(text: str, new: dict[str, dict[Key, Entry]]) -> str:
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
) -> tuple[dict[str, dict[str, int]], dict[str, int], dict[str, int]]:
    """Return the line of each key of the lock's tables, of each top-level key, and of each table.

    The first map holds the lines of each table's keys by the table's name.
    A number, a chain and a gauge are each keyed by a pin, so each table
    needs a map of its own.
    """
    keys: dict[str, dict[str, int]] = {name: {} for name in TABLES}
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
        if table in keys:
            keys[table].setdefault(key, n)
        elif table == "":
            top.setdefault(key, n)
    return keys, top, tables


def _key_text(found: re.Match[str]) -> str:
    """Return the key that a match of `_KEY` or `_TABLE_NAME` found, with escapes undone."""
    if found[1] is not None:
        return found[1].replace('\\"', '"').replace("\\\\", "\\")
    return found[2] or found[3]


def lock_entry(key: Key, value: str | tuple[PinId | str, ...]) -> str:
    """Return the line of the entry *key* in a lock file. A tuple is written as an array.

    A pin is written as its text, with `str()`.
    """
    if isinstance(value, tuple):
        return f"{_quote(str(key))} = [{', '.join(_quote(str(each)) for each in value)}]"
    return f"{_quote(str(key))} = {_quote(value)}"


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
