"""Read and write `ferrule.lock`, the TOML file next to the drawing file.

The lock holds the wire numbers and the terminals that a build picked or that
a person set by hand. Only `ferrule lock` writes what a build picked. Until
then, each build picks again, so the numbers follow the drawing. A page says
DRAFT while the lock does not have all that the build picked (`draft_note()`).

The entry of a wire number lists every end of the wire
that the build knows: the pins, terminals, banks and cores on its point. So
the wire keeps its number while any of its ends are left
(`ferrule.numbering`):

    [numbers]
    "27" = ["TS2:12", "TB4:9", "R5:A1"]

The terminal of a wire on a bank is keyed by the bank and the other end of
the wire:

    [terminals]
    "TB2:P LS1:13" = "3"

The lock also holds each chain that the build made from a screw
(`ferrule.chain`). The key is that screw, and the value lists the screws
that the chain runs through after it, in order:

    [chains]
    "SS1:2" = ["R1:A1", "R2:A1", "R3:A1"]

When an edit adds a device to a chain or takes one out, the build can't follow the
entry any more. It chains the wires by the rows, and the next `ferrule lock` writes that
chain in place of the entry. When the screw has no chain any more, `ferrule lock` deletes
the entry.

`[numbers]` follows the drawing. Each `ferrule lock` rewrites the entries whose
wires have other ends than before. To set a number, a person writes it with one end
of the wire, as in `"50" = ["R5:A1"]`, and the next `ferrule lock` adds the
other ends. An entry whose wire is gone moves to a table of its own, with the ends
that the wire had last:

    [removed]
    "31" = ["LS4:14", "R6:A1"]

When the same wire comes back, it has that number again. This helps a person
who takes a device out of the drawing for a day. The entries stand apart from
`[numbers]`, because a pin that comes back on another wire must not bring the
old number there.

`ferrule unlock` deletes the entry of a number, a terminal or a chain
(`ferrule.unlock`). A wire number is never used again on another wire, because
a marker with it may still be in the panel. So the lock also records, above
the tables, the highest number that has been in the lock, or that a row had at a
`ferrule lock`:

    highest_used = "27"

The next new number is higher. So a number stays unused after its row drops
it, after a person edits it in the lock, and after a person deletes its entry.
A number that a build picked and nobody locked is not counted, so it is free.
A number that a row writes counts from the next `ferrule lock` on. So a drawing whose
rows write every number is a draft too, until `ferrule lock` has run once.
After a mistake such as 5000 for 50, a person corrects the row, deletes the
entries above 5000, and changes the line to the highest number that was
right. `write_lock()` writes nothing for a build with an error, so such a
build records no number.

The lock holds no setting of the project and no place on a page. So when you
delete the lock, the build derives the numbers and the terminals again, and
nothing else changes.

The build reads the file with `tomllib`. `write_lock()` writes it by hand,
because the standard library has no TOML writer. An entry is one line, however
many ends it lists, so an edit of one wire changes one line. Every line that
the build has no reason to change stays as it was, and so does the comment of
an entry that it rewrites. When an entry moves to another table, the comment
lines right above it move with it. When an entry leaves the lock, its comments
stay in place. If a person wrote an entry over several lines, the build puts it
on one line when it rewrites it. The build adds new entries at the end of their
table. It parses the result before writing it. If the result would not read
back as the entries that the build wants, it writes nothing. When the file is
not the one that the build read, it raises `LockChanged`.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ferrule.built import BuiltProject
from ferrule.findings import Finding, Level, Where, count, finding, shown, site
from ferrule.ids import BankId, PinId, lock_key, pin_key

if TYPE_CHECKING:
    from ferrule.model import Model

LOCK_NAME = "ferrule.lock"

_HEADER = """\
# [numbers] has each wire number, with the pins, terminals and cores of its
# wire. `ferrule lock` keeps them up to date. To set a number, write it with one
# pin of the wire, such as "50" = ["R5:A1"]. [removed] has the numbers of the
# wires that are not in the drawing any more. [terminals] and [chains] have what
# the build chose. To change a choice, edit its entry. To let the build choose
# again, run `ferrule unlock`. The next new number is above highest_used, so
# that no wire gets a number that is on an old marker.
"""
_HIGHEST = "highest_used"
_DIGITS = "0123456789"
_LINE = re.compile(r"[^\r\n]*(?:\r*\n|\r)|[^\r\n]+")
_VALUE = re.compile(r"""\s*(?:"[^"]*"|'[^']*'|[^\s#]+)""")
_KEY = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*=""")
_TOKEN = re.compile(r"""\"(?:[^"\\]|\\.)*"|'[^']*'|#[^\r\n]*|[][]""")
_TABLE = re.compile(r"\s*\[")
_TABLE_NAME = re.compile(r"""\s*\[\[?\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))""")
TABLES = ("numbers", "removed", "terminals", "chains")
PICKED = ("numbers", "terminals", "chains")
"""The tables of the lock whose entries a build picks. `[removed]` only keeps old numbers."""
_TABLE_LINE = {
    name: re.compile(rf"""\s*\[\s*(?:"{name}"|'{name}'|{name})\s*\]\s*(?:#.*)?$""")
    for name in TABLES
}
_TABLE_KEY = {name: re.compile(rf"""\s*(?:"{name}"|'{name}'|{name})\s*[.=]""") for name in TABLES}
_PLAIN = re.compile(r"[A-Za-z0-9_./][A-Za-z0-9_./-]*")
"""A path that no shell changes, also without quotes."""
_AT_LINE = re.compile(r"\s*\(at line (\d+)(?:, column (\d+))?\)")

Entry = str | tuple[PinId, ...]
"""The value of a lock entry: a terminal, the ends of a wire, or the screws of a chain."""


@dataclass
class Lock:
    """What a lock file holds, with the line of each entry for findings.

    The reader turns each end and screw of `[numbers]`, `[removed]` and
    `[chains]` into a `PinId` (`ids.pin_key`). No code after the reader parses
    their text. An end can also be a terminal, a bank or a core, but only the
    drawing can tell (`numbering.lock_nodes`).

    `numbers` maps each wire number to the ends of its wire. `removed` does
    the same for the wires that an earlier `ferrule lock` no longer found. `terminals`
    maps the text of a `[terminals]` key to the terminal, as the strip marks it.
    Its key stays text, because only the drawing can tell where the strip's
    tag ends and what kind of end each name is. `terminals.pick` reads the
    key against the drawing.
    `chains` maps the screw of a chain to the screws that the chain passes, in order.
    `highest_used` is the highest number that the file records as used, or 0.
    `lines` holds the line of each entry, by its table and the text of its key.
    The keys above the tables are under "".
    `tables` holds the line of each table.
    `ok` is False when the file exists and the build could not read all of
    it. Then the build changes nothing in it.
    `text` is the file's text, or "" when there is no file. Each byte that
    is not UTF-8 is escaped in it, such as `\\xe9`.
    """

    path: Path | None
    text: str = ""
    numbers: dict[str, tuple[PinId, ...]] = field(default_factory=dict)
    removed: dict[str, tuple[PinId, ...]] = field(default_factory=dict)
    terminals: dict[str, str] = field(default_factory=dict)
    chains: dict[PinId, tuple[PinId, ...]] = field(default_factory=dict)
    highest_used: int = 0
    lines: dict[str, dict[str, int]] = field(default_factory=dict)
    tables: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, table: str, key: PinId | str) -> Where:
        """Return the file and the line of the entry *key* of *table*."""
        return Where(_file(self), self.line(table, key))

    def line(self, table: str, key: PinId | str) -> int:
        """Return the line of the entry *key*, or of its *table* when the entry has no line."""
        return self.lines.get(table, {}).get(str(key), self.tables.get(table, 0))


@dataclass(frozen=True)
class _Layout:
    """Where the parts of a lock are, counted in lines from 0.

    `entries` holds the first line of each entry and the line after its last
    one, by its table and its key. `top` holds the line of each top-level key,
    and `tables` the line of each table.
    """

    entries: dict[str, dict[str, tuple[int, int]]]
    top: dict[str, int]
    tables: dict[str, int]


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
    path, entry = _quoted(shown(drawing)), _quoted(key)
    if path is None or entry is None:
        return None
    # Behind `--`, a tag such as -K1 is not read as an option.
    end = "-- " if key.startswith("-") else ""
    return f"ferrule unlock {path} --table {table} {end}{entry}"


def lock_command(
    drawing: str, out: Path | None = None, nicknames: Path | None = None, run: str = ""
) -> str:
    """Return the command that locks *drawing* and writes the files that the user's `ferrule build` wrote.

    *out* and *nicknames* are the options of that `ferrule build`, because they
    decide where the files go and what they say. *run* stands before the
    command, such as "uv run ". A path that every shell reads as it is has no quotes,
    because the command stands in the first line of each list, and a CSV file doubles
    each quote. The command is `ferrule lock` alone when a shell would change one of
    the paths even in quotes, or when *drawing* is "". A path that starts with a dash
    gets "./" before it, or ferrule would read it as an option.
    """
    options = [("--out ", out), ("--nicknames ", nicknames)]
    stated = [("", drawing), *((name, str(path)) for name, path in options if path is not None)]
    paths = [(name, shown(path)) for name, path in stated if path]
    paths = [(name, f"./{path}" if path.startswith("-") else path) for name, path in paths]
    words = [(name, path if _PLAIN.fullmatch(path) else _quoted(path)) for name, path in paths]
    if not drawing or any(path is None for _, path in words):
        return f"{run}ferrule lock"
    return " ".join([f"{run}ferrule lock", *(f"{name}{path}" for name, path in words)])


def uv_run() -> str:
    """Return "uv run " when the user started ferrule with it, and else "".

    In a uv project the command `ferrule` is not on the path. `uv run` sets this
    variable. uv doesn't document it, so a test starts a real `uv run`.
    """
    return "uv run " if "UV_RUN_RECURSION_DEPTH" in os.environ else ""


def _quoted(text: str) -> str | None:
    """Return *text* in quotes for a shell, or None when a shell would still change it."""
    return None if any(c in text for c in '"$`') else f'"{text}"'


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
                hint="save the file as UTF-8; ferrule doesn't write this file until it can read it",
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
        key = _KEY.match(text.splitlines()[line - 1]) if line else None
        if message == "Cannot overwrite a value" and key is not None:
            hint = "keep one of the entries; ferrule doesn't write this file until it can read it"
            _report(
                lock,
                "lock-syntax",
                line,
                "the table has this entry twice",
                hint,
                token=_key_text(key),
            )
            return lock
        lock.findings.append(
            finding(
                "lock-syntax",
                site(
                    Where(_file(lock), line, col),
                    f"not valid TOML: {message[:1].lower()}{message[1:]}",
                ),
                hint="correct the line; ferrule doesn't write this file until it can read it",
            )
        )
        return lock
    layout = _layout(text.splitlines())
    lock.lines = {t: {k: at + 1 for k, (at, _) in e.items()} for t, e in layout.entries.items()}
    lock.tables = {name: at + 1 for name, at in layout.tables.items()}
    top = lock.lines[""] = {key: at + 1 for key, at in layout.top.items()}
    _read_tables(lock, data)
    if _HIGHEST in data:
        value = data.pop(_HIGHEST)
        plain = isinstance(value, str | int) and not isinstance(value, bool)
        lock.highest_used = counted(str(value)) if plain else 0
        if not lock.highest_used:
            label = f"{value!r} is not a wire number"
            hint = f'write the highest number that is on a marker, such as {_HIGHEST} = "27"'
            _report(lock, "lock-value", top.get(_HIGHEST, 0), label, hint, token=_HIGHEST)
    if any(f.code == "lock-value" for f in lock.findings):
        # Adding to the file could repeat a key that the build skipped.
        lock.ok = False
    for key in data:
        _report(
            lock,
            "lock-unknown",
            top.get(key, 0),
            f"this version of ferrule does not read {key!r}",
            "remove it, or update ferrule",
            token=key,
            level="warning",
        )
    return lock


def _read_tables(lock: Lock, data: dict[str, Any]) -> None:
    """Read each table of *data* into *lock*, and report the entries that ferrule can't read."""

    def not_a(table: str, key: str, label: str, hint: str) -> None:
        _report(lock, "lock-value", lock.line(table, key), label, hint, token=key)

    for table, wires in (("numbers", lock.numbers), ("removed", lock.removed)):
        for key, value in _table(lock, data, table, _NUMBERS_FIX.format(table)).items():
            ends = _pins(value)
            if not key.strip():
                hint = 'write the number of the wire first, such as "27" = ["LS1:14"]'
                not_a(table, key, "no wire number", hint)
            elif ends is None:
                sound = isinstance(value, str) and pin_key(value) is not None
                example = value if sound else "LS1:14"
                number = "27" if pin_key(key) else key
                hint = (
                    "write the number of the wire and then a list of its ends, such as "
                    f'"{number}" = ["{example}"]'
                )
                not_a(table, key, f"{value!r} is not a list of pins", hint)
            elif twice := next((e for e in ends if ends.count(e) > 1), None):
                not_a(table, key, f"lists {twice} twice", "name each end once")
            else:
                wires[key] = ends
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
    for key, value in _table(lock, data, "chains", _CHAINS_FIX).items():
        pin, screws = pin_key(key), _pins(value)
        if pin is None:
            hint = 'key each chain by the screw that it starts from, such as "SS1:2" = ["R1:A1", "R2:A1"]'
            not_a("chains", key, "not a pin", hint)
        elif screws is None:
            hint = f'write the screws of the chain as a list, such as "{key}" = ["R1:A1", "R2:A1"]'
            not_a("chains", key, f"{value!r} is not a list of screws", hint)
        elif twice := next((s for s in screws if screws.count(s) > 1), None):
            not_a("chains", key, f"lists {twice} twice", "name each screw once")
        else:
            lock.chains[pin] = screws


_NUMBERS_FIX = 'write the wire numbers as a table: [{}], then "1" = ["LS1:14"]'
_TERMINALS_FIX = 'write the terminals as a table: [terminals], then "TB2:P LS1:13" = "1"'
_CHAINS_FIX = 'write the chains as a table: [chains], then "SS1:2" = ["R1:A1", "R2:A1"]'


def _pins(value: object) -> tuple[PinId, ...] | None:
    """Return the pins that an entry lists, or None when its value is not a list of pins."""
    if not isinstance(value, list) or not value:
        return None
    pins = tuple(pin for s in value if isinstance(s, str) and (pin := pin_key(s)) is not None)
    return pins if len(pins) == len(value) else None


def _table(lock: Lock, data: dict[str, Any], name: str, fix: str) -> dict[str, Any]:
    """Take the table *name* out of *data* and return it, or report a value that is not a table."""
    table = data.pop(name, {})
    if isinstance(table, dict):
        return table
    _report(lock, "lock-value", lock.tables.get(name, 0), "not a table", fix, token=name)
    return {}


def new_numbers(built: BuiltProject) -> dict[str, tuple[str, ...]]:
    """Return the numbers that *built* derived, each with the ends that the lock lists for it.

    A number whose point has no end that the lock can list is left out.
    """
    return {
        p.name: tuple(map(str, p.locked))
        for p in built.points
        if p.origin == "derived" and p.locked and p.name
    }


def removed_numbers(built: BuiltProject) -> list[str]:
    """Return the numbers that `write_lock()` moves to `[removed]`, because their wires are gone."""
    if built.lock_after is None:
        return []
    before, after = (
        tomllib.loads(text).get("removed", {}) for text in (built.lock_text, built.lock_after)
    )
    return [number for number in after if number not in before]


def new_terminals(built: BuiltProject) -> dict[str, str]:
    """Return the terminals that *built* picked and its lock did not have, by their lock keys.

    A pick whose key names several ends is left out.
    """
    return {t.key: str(t.number) for t in built.terminals if t.origin == "derived"}


def new_chains(built: BuiltProject) -> dict[str, tuple[str, ...]]:
    """Return the chains that *built* made and its lock did not have, as the lock writes them.

    The key is the text of each chain's screw, and the value lists the text of
    each screw of the chain. A chain that the build made in place of an entry that it
    could not follow is one of them.
    """
    return {str(c.screw): tuple(map(str, c.path)) for c in built.chains if c.origin != "lock"}


def not_locked(built: BuiltProject) -> dict[str, list[str]]:
    """Return what `write_lock()` would change in the lock, as the keys of its entries by their kind.

    - "wire": each number that the lock lacks, or has with other ends.
    - "terminal": each one that the lock lacks.
    - "chain": each one that the lock lacks, or has with other screws.
    - "old number" and "old chain": each one in the lock that the drawing does
      not have any more.
    - "used number": the highest number so far, when `highest_used` in the lock is lower.

    When the build can't change the lock, every list is empty.
    """
    before, after = _tables(built)
    changed = {t: _changed(before.get(t, {}), after.get(t, {})) for t in PICKED}
    numbers, chains = after.get("numbers", {}), after.get("chains", {})
    highest = str(after.get(_HIGHEST, ""))
    return {
        "wire": [number for number in changed["numbers"] if number in numbers],
        "terminal": changed["terminals"],
        "chain": [screw for screw in changed["chains"] if screw in chains],
        "old number": [number for number in changed["numbers"] if number not in numbers],
        "old chain": [screw for screw in changed["chains"] if screw not in chains],
        "used number": [highest] if highest != str(before.get(_HIGHEST, "")) else [],
    }


def never_locked(built: BuiltProject) -> dict[str, list[str]]:
    """Return what the build picked and `write_lock()` can't write, by its kind.

    - "terminal": the key of each terminal whose key several wires share.
    - "place": each wire that has no terminal, because its bank is full. The order
      of the rows decides which wire that is.
    - "number" and "chain": each number, and the screw of each chain, that the lock
      can't name. That happens only when two pins print alike, such as the pin A:1
      of R1 and the pin 1 of R1:A.
    """
    _, after = _tables(built)
    numbers, chains = after.get("numbers", {}), after.get("chains", {})
    return {
        "terminal": [t.key for t in built.terminals if t.origin == "unkeyed"],
        "place": [
            str(w.id)
            for w in built.wires
            if w.kind != "bar" and any(isinstance(end, BankId) for end in (w.start, w.end))
        ],
        "number": [
            p.name
            for p in built.points
            if p.origin == "derived" and p.name and p.name not in numbers
        ],
        "chain": [
            screw for screw, path in new_chains(built).items() if chains.get(screw) != [*path]
        ],
    }


def _tables(built: BuiltProject) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the data of the lock that *built* read and of the lock that fits it.

    Both are empty when the build can't change the lock.
    """
    if built.lock_after is None:
        return {}, {}
    return tomllib.loads(built.lock_text), tomllib.loads(built.lock_after)


def draft_note(built: BuiltProject, command: str | None = None) -> str:
    """Return why *built* is a draft and what to do about it, or "" when it is none.

    It is a draft while `ferrule lock` would still change the lock, and while the
    lock can't hold something that the build picked. An edit can then still change a
    number, a terminal or a chain. *command* is the command that locks the
    drawing (`lock_command`). Without it, the command names only the drawing file.

    `ferrule build` prints this line with the whole command. The first line of each list
    has the short one, so that a list doesn't show the user's folders and stays the same
    when the user builds from another folder.
    """
    if command is None:
        command = lock_command(Path(built.file or "").name)
    if built.lock_after is None:
        return "DRAFT: ferrule can't tell what is locked. Fix the errors of the build first."
    keys = not_locked(built)
    missing = [count(len(keys[kind]), kind) for kind in ("wire", "terminal", "chain") if keys[kind]]
    why = []
    if missing:
        one = sum(len(keys[kind]) for kind in ("wire", "terminal", "chain")) == 1
        why.append(f"{_and(missing)} {'is' if one else 'are'} not locked")
    if old := len(keys["old number"]):
        why.append(f"{count(old, 'number')} in the lock {_has(old)} no wire any more")
    if old := len(keys["old chain"]):
        why.append(
            f"{count(old, 'chain')} in the lock {_has(old)} no place in the drawing any more"
        )
    before, after = _tables(built)
    if not why and keys["used number"]:
        # The row of a number can write it, and then the number is in no table.
        why.append(f"the lock does not say yet that number {keys['used number'][0]} is used")
    elif not why and _entries(before) != _entries(after):
        why.append("the lock does not fit the drawing")
    said = [f"{_and(why)}. Run `{command}` before you print markers."] if why else []
    keys = never_locked(built)
    if n := len(keys["terminal"]):
        said.append(
            f"the lock can't hold {count(n, 'terminal')}. The warning lock-terminal says what to "
            "change."
        )
    if n := len(keys["place"]):
        # An entry of a wire that is gone still takes its place on the bank.
        used = {t.key for t in built.terminals}
        stale = any(key not in used for key in after.get("terminals", {}))
        says = (
            "warnings lock-stale and strip-too-small say"
            if stale
            else "warning strip-too-small says"
        )
        said.append(f"{count(n, 'wire')} {_has(n)} no terminal. The {says} what to change.")
    alike = [f"the number {number}" for number in keys["number"]]
    alike += [f"the chain from {screw}" for screw in keys["chain"]]
    if alike:
        said.append(
            f"the lock can't hold {_and(alike)}, because two pins print alike. Give one of them "
            "another name."
        )
    if not said:
        return ""
    first, *rest = said
    return " ".join([f"DRAFT: {first}", *(each[0].upper() + each[1:] for each in rest)])


def _entries(data: dict[str, Any]) -> dict[str, Any]:
    """Return *data* without its empty tables, which a new lock has."""
    return {key: value for key, value in data.items() if value != {}}


def _has(n: int) -> str:
    return "has" if n == 1 else "have"


def _and(items: Sequence[str]) -> str:
    """Return *items* as a list in a sentence: "A", "A and B", "A, B and C"."""
    *most, last = items
    return f"{', '.join(most)} and {last}" if most else last


def as_locked(built: BuiltProject) -> BuiltProject:
    """Return *built* as it is when the lock is the one that `write_lock()` writes for it.

    What the lock can't hold keeps *built* a draft.
    """
    if built.lock_after is None:
        return built
    locked = replace(built, lock_text=built.lock_after)
    locked.draft_note = draft_note(locked)
    return locked


def contents(model: Model) -> dict[str, dict[str, Entry]]:
    """Return the entries of each table of the lock that fits *model*."""
    lock = model.lock
    chains: dict[str, Entry] = {}
    for chain in model.chains:
        screw = lock_key(model.pin_id(chain.hub))
        path = tuple(lock_key(model.pin_id(n)) for n in chain.path)
        if len({*path}) < len(path):
            # Two pins print alike, and `read_lock()` refuses an entry that lists a screw twice.
            continue
        # A person can list the same chain in another order, when it passes several sensors.
        chains[str(screw)] = lock.chains[screw] if chain.locked else path
    return {
        "numbers": {**model.numbers},
        "removed": {**model.removed},
        "terminals": {
            **lock.terminals,
            **{t.key: str(t.number) for t in model.picks.all if t.origin == "derived"},
        },
        "chains": chains,
    }


def text_after(model: Model) -> str | None:
    """Return the text of the lock that fits *model*, or None if the build can't change the lock.

    That is so when the build could not read the lock, when an entry is for a
    key that several wires share, and when `updated()` finds no safe change. Each
    of these has an error.
    """
    lock = model.lock
    if not lock.ok or any(
        t.origin == "unkeyed" and t.key in lock.terminals for t in model.picks.all
    ):
        return None
    return updated(lock.text, contents(model), model.highest_used)


class LockChanged(Exception):
    """Raised when the lock is not the one that the build read.

    Another wire may already have one of the new numbers, so build again.
    """


def reread(built: BuiltProject, path: Path) -> Lock:
    """Read the lock at *path* again before ferrule writes a file.

    Raise `LockChanged` when it is not the lock that *built* read. An
    earlier `write_lock()` with the same *built* may have changed it.
    """
    # A missing file reads as an empty lock.
    lock = read_lock(path)
    if lock.text not in (built.lock_text, built.lock_after):
        raise LockChanged(
            f"{path} is not the lock that the build read, or it changed since; "
            "build again with this lock"
        )
    return lock


def write_lock(built: BuiltProject, path: str | Path | None = None) -> bool:
    """Make the lock file fit *built*, and return True if the file changed.

    It adds the new numbers, terminals and chains, brings the ends of each
    wire up to date, and moves the numbers of removed wires to `[removed]`. It puts
    the chain that the build made in place of an entry that the build could not
    follow, and deletes the entry of a screw that has no chain.
    It also raises `highest_used` in the file to that of *built*.

    *path* defaults to `ferrule.lock` next to the drawing file. Pass the lock
    that the build read, if it read another one. A missing lock is created.
    The file is left alone when the build found an error, because the error can
    leave a wire on the wrong point or out of the drawing. It is also left
    alone when it can't be read, when the build has nothing to change, when it
    has an entry for a key that several wires share, and when the entries
    can't be written without changing the rest of the file.

    Raise `LockChanged` when a person or another build changed the file after
    *built* read it. The build chose its new numbers and terminals from the
    older text, so the changed file may already use them. A second call with
    the same *built* finds its own entries in the file, and returns False.
    """
    if built.errors or path is None and built.file is None:
        return False
    target = Path(path) if path is not None else lock_path(built.file or "")
    lock = reread(built, target)
    if built.lock_after is None or built.lock_after == lock.text:
        return False
    target.write_text(built.lock_after, encoding="utf-8", newline="\n")
    return True


def differing(text: str, table: str, entries: Mapping[str, Entry]) -> list[str]:
    """Return the keys of *table* in the lock *text* that *entries* adds, changes or leaves out."""
    return _changed(tomllib.loads(text).get(table, {}), entries)


def _changed(had: Mapping[str, Any], entries: Mapping[str, Entry]) -> list[str]:
    """Return the keys whose value differs between a table as TOML *had* it and *entries*."""
    both = {k for k in had.keys() & entries.keys() if _plain(had[k]) == _plain(entries[k])}
    return [k for k in {**had, **entries} if k not in both]


def _plain(value: object) -> str | list[str]:
    """Return the value of an entry as TOML has it. A number that a person wrote bare is text."""
    return [str(each) for each in value] if isinstance(value, list | tuple) else str(value)


def updated(text: str, tables: Mapping[str, Mapping[str, Entry]], highest: int = 0) -> str | None:
    """Return the lock *text* with each table of *tables* as given, or None if that is not safe.

    *tables* maps the name of a table to all its entries. A table that it does not
    name stays as it is. `highest_used` in the result is at least *highest*. An empty *text*
    is a new lock, which gets a comment at its top.

    The result must read back as the entries that it should have. That fails
    when the file writes a table as an inline or dotted table.
    """
    text = text if text.strip() else f"{_HEADER}\n[numbers]\n"
    try:
        old = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    expected = dict(old)
    lines = text.splitlines()
    layout = _layout(lines)
    edits: list[tuple[int, int, list[str]]] = []
    added: dict[str, dict[str, Entry]] = {}
    comments: dict[str, tuple[list[str], str]] = {}
    for name, entries in tables.items():
        had = old.get(name, {})
        if not isinstance(had, dict):
            return None
        changed = _changed(had, entries)
        if not changed:
            continue
        expected[name] = {k: _plain(v) if k in changed else had[k] for k, v in entries.items()}
        added[name] = {k: v for k, v in entries.items() if k not in had}
        for key in changed:
            if key not in had:
                continue
            if key not in layout.entries[name]:
                return None
            start, end = layout.entries[name][key]
            comment = _comment(lines[start:end])
            if key in entries:
                found = _KEY.match(lines[start])
                assert found is not None, key
                line = f"{lines[start][: found.end()]} {_value(entries[key])}{comment}"
                edits.append((start, end, [line]))
            else:
                moves = any(key in tables[t] and key not in old.get(t, {}) for t in tables)
                above = start
                while moves and lines[above - 1].lstrip().startswith("#"):
                    above -= 1
                edits.append((above, end, [] if moves or not comment else [comment.strip()]))
                comments[key] = lines[above:start], comment
    raised = highest > counted(str(old.get(_HIGHEST, "")))
    if raised:
        expected[_HIGHEST] = str(highest)
    if edits or any(added.values()):
        for start, end, new in sorted(edits, reverse=True):
            lines[start:end] = new
        text = _insert(lines, added, comments)
    if raised:
        text = "".join(_raised(_LINE.findall(text), highest))
    try:
        return text if tomllib.loads(text) == expected else None
    except tomllib.TOMLDecodeError:
        return None


def without_entry(text: str, table: str, key: str) -> str | None:
    """Return the lock *text* without the entry *key* of *table*, or None if that is not safe.

    When the entry is a number that the build could derive, `highest_used`
    in the result is at least that number. The rest of the file stays as it
    was, to the byte. The result must read back as the old lock
    without the entry. That fails when the file writes the table as an
    inline or dotted table.
    """
    mark, text = ("\ufeff", text[1:]) if text.startswith("\ufeff") else ("", text)
    expected = _loads(text)
    del expected[table][key]
    lines = _LINE.findall(text)
    place = _layout(lines).entries[table].get(key)
    if place is None:
        return None
    del lines[slice(*place)]
    freed = counted(key) if table == "numbers" else 0
    if freed > counted(str(expected.get(_HIGHEST, ""))):
        lines = _raised(lines, freed)
        expected[_HIGHEST] = str(freed)
    result = "".join(lines)
    try:
        return mark + result if _loads(result) == expected else None
    except tomllib.TOMLDecodeError:
        return None


def _raised(lines: list[str], number: int) -> list[str]:
    """Return *lines* with `highest_used` set to *number*, above the first table."""
    table = next((i for i, line in enumerate(lines) if _TABLE.match(line)), len(lines))
    for i, line in enumerate(lines[:table]):
        found = _KEY.match(line)
        if found is not None and _key_text(found) == _HIGHEST:
            # The user may have a comment behind the value.
            rest = _VALUE.sub(f' "{number}"', line[found.end() :], count=1)
            return [*lines[:i], line[: found.end()] + rest, *lines[i + 1 :]]
    # A comment that stands on the table stays there.
    while table and lines[table - 1].lstrip().startswith("#"):
        table -= 1
    end = lines[0][len(lines[0].rstrip("\r\n")) :] if lines else "\n"
    return [*lines[:table], f'{_HIGHEST} = "{number}"{end}', end, *lines[table:]]


def _loads(text: str) -> dict[str, Any]:
    """Parse the TOML *text* with any line ends, as `read_lock()` reads the file."""
    return tomllib.loads(text.replace("\r\n", "\n").replace("\r", "\n"))


def _insert(
    lines: list[str],
    added: Mapping[str, Mapping[str, Entry]],
    comments: Mapping[str, tuple[list[str], str]],
) -> str:
    """Return the text of *lines* with the entries of each table in *added* at the end of that table.

    *comments* holds the comment lines above an entry and the comment behind it, by its key.
    """
    for name, entries in added.items():
        if not entries:
            continue
        new: list[str] = []
        for key, value in entries.items():
            above, behind = comments.get(key, ([], ""))
            new += [*above, lock_entry(key, value) + behind]
        start = _layout(lines).tables.get(name)
        if start is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", f"[{name}]", *new]
            continue
        end = next(
            (i for i in range(start + 1, len(lines)) if _TABLE.match(lines[i])),
            len(lines),
        )
        # Put the new entries after the table's last entry, before any blank lines.
        at = end
        while at > start + 1 and not lines[at - 1].strip():
            at -= 1
        lines[at:at] = new
    return "\n".join(lines) + "\n"


def _layout(lines: Sequence[str]) -> _Layout:
    """Return where each entry, each top-level key and each table of a lock is.

    *lines* may have their line ends. An entry can run over several lines.
    """
    entries: dict[str, dict[str, tuple[int, int]]] = {name: {} for name in TABLES}
    top: dict[str, int] = {}
    tables: dict[str, int] = {}
    table = ""
    at = 0
    while at < len(lines):
        line, start = lines[at], at
        at += 1
        name = next((t for t in TABLES if _TABLE_LINE[t].match(line)), None)
        if name is not None:
            table = name
            tables[name] = start
            continue
        if _TABLE.match(line):
            table = line.strip()
            # A table's first key is a top-level key of the file.
            named = _TABLE_NAME.match(line)
            if named:
                top.setdefault(_key_text(named), start)
            continue
        dotted = next((t for t in TABLES if _TABLE_KEY[t].match(line)), None)
        if table == "" and dotted is not None:
            tables.setdefault(dotted, start)
        found = _KEY.match(line)
        if not found:
            continue
        depth = _depth(line)
        while depth > 0 and at < len(lines):
            depth += _depth(lines[at])
            at += 1
        if table in entries:
            entries[table].setdefault(_key_text(found), (start, at))
        elif table == "":
            top.setdefault(_key_text(found), start)
    return _Layout(entries, top, tables)


def _depth(line: str) -> int:
    """Return how many arrays *line* opens, less the ones that it closes."""
    tokens = _TOKEN.findall(line)
    return tokens.count("[") - tokens.count("]")


def _comment(lines: Sequence[str]) -> str:
    """Return the comments in the *lines* of an entry, as one that stands behind its new line."""
    found = [t.rstrip() for line in lines for t in _TOKEN.findall(line) if t.startswith("#")]
    return "".join(f"  {each}" for each in found)


def _key_text(found: re.Match[str]) -> str:
    """Return the key that a match of `_KEY` or `_TABLE_NAME` found, with escapes undone."""
    if found[1] is not None:
        return found[1].replace('\\"', '"').replace("\\\\", "\\")
    return found[2] or found[3]


def lock_entry(key: PinId | str, value: str | Sequence[PinId | str]) -> str:
    """Return the line of the entry *key* in a lock file. A tuple is written as an array.

    A pin is written as its text, with `str()`.
    """
    return f"{_quote(str(key))} = {_value(value)}"


def _value(value: str | Sequence[PinId | str]) -> str:
    """Return the value of an entry as the lock writes it."""
    if isinstance(value, str):
        return _quote(value)
    return f"[{', '.join(_quote(str(each)) for each in value)}]"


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
