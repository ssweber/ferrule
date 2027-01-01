"""Read and write the TOML lock file next to the drawing, such as pump.ferrule.lock.

The lock lists the wires that are in the panel. Each line is one wire: its two
ends, and the number on its markers:

    version = 2
    highest_used = "27"

    [wires]
    "P > TB2:3" = "P"
    "TB2:3 > LS1:13" = "P"
    "LS1:14 > R1:A1" = "27"
    "R1:A1 > R2:A1" = "27"

An end has the text that the wire list prints. An end on a bank is the terminal
that the build picked. So one line holds the number of a wire, its terminals and
its place in a `chain()`. `A > B` and `B > A` are the same wire. A jumper bar and a
comb are parts, so they have no line.

Only `ferrule lock` writes the file. Each build does this with the lines that it
read:

- `ferrule.numbering` names the points from them.
- `ferrule.terminals` puts each wire on a bank back on its terminal.
- `settle()` lists the wires of the drawing in the same form.

`changes()` compares the two sets of lines. Everything that a person sees about
the lock comes from that difference: the findings, the line about a draft, and
the counts that `ferrule lock` prints. A page says DRAFT while `ferrule lock`
would still change the lock (`draft_note()`).

A wire number is never used again on another wire, because a marker with it may
still be in the panel. So `highest_used` is the highest number that has been in
the lock, or that a row had at a `ferrule lock`. The next new number is higher. A
number that a build picked and nobody locked is not counted, so it is free. After
a mistake such as 5000 for 50, a person corrects the row and runs `ferrule lock`.
Then they change `highest_used` to the highest number that was right.

A number that names a place on the pages, such as 2091, doesn't count up (`ferrule.numberforms`).
So a lock that had such numbers also lists each number that it had and that no wire has any more:

    retired = ["2091", "2112"]

The first `ferrule lock` with such numbers adds this line, also when the list is empty. From then
on, every change of the lock updates the list, whatever `wire_numbers` says by then.

The lock holds no setting of the project and no place on a page. So when you
delete the lock, the build derives the numbers and the terminals again, and nothing else changes.

Only the file name says which drawing a lock belongs to. The lock of `pump.py` is
`pump.ferrule.lock`. When it is missing, `ferrule lock` makes a new one. A renamed
drawing would then get new numbers, so an info names each lock without a drawing
(`other_locks()`). ferrule never renames, copies or deletes a lock.

The build reads the file with `tomllib`. `updated()` writes it by hand, because
the standard library has no TOML writer:

- A line that doesn't change stays as it was, with the comment behind it.
- The lines of one number stand together. A new line goes after the last line with
  its number, or at the end of the table.
- The result must read back as the lines that it should have. If it doesn't,
  ferrule writes nothing and reports `lock-layout`.

`version` is the version of this format. A lock without it is one that ferrule
0.1.0 wrote (`ferrule.oldlock`). `ferrule lock` replaces it with a new file.
ferrule doesn't read or write a lock whose version is higher than its own.
"""

from __future__ import annotations

import os
import re
import shutil
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ferrule.built import BuiltProject
from ferrule.findings import Finding, Level, Where, count, finding, shown, site
from ferrule.ids import BankId, NodeId, RailId, SupplyId
from ferrule.oldlock import OldLock, old_entries, old_number, old_wires, read_chains, read_old

if TYPE_CHECKING:
    from ferrule.model import Model, ModelWire

LOCK_NAME = "ferrule.lock"
LOCK_SUFFIX = ".ferrule.lock"
VERSION = 2

_HEADER = """\
# Each line is a wire in the panel: its two ends, and the number on its markers.
# `ferrule lock` keeps the lines up to date. To give a wire another number,
# change it on each line that has it. To let the build choose again, run
# `ferrule unlock`. The next new number is above highest_used.

version = 2

[wires]
"""
_COUNTS_UP = "The next new number is above highest_used."
_NOT_AGAIN = "A number under retired is not used again."
"""The text that replaces `_COUNTS_UP` in the header of a lock with the line `retired`."""
_HIGHEST = "highest_used"
_RETIRED = "retired"
_BETWEEN = " > "
_COUNTED = re.compile("[0-9]{1,4000}")
"""A number that the build can count. Python makes no `int` of a much longer text."""
_PLAIN = re.compile(r"[A-Za-z0-9_./][A-Za-z0-9_./-]*")
"""A path that no shell changes, also without quotes."""
_AT_LINE = re.compile(r"\s*\(at line (\d+)(?:, column (\d+))?\)")
_EXAMPLE = '"LS1:14 > R1:A1" = "27"'
_CONFLICT = ("<<<<<<<", "|||||||", "=======", ">>>>>>>")
"""The starts of the lines that git writes around the two sides of a conflict."""


@dataclass
class Lock:
    """What a lock file holds, with the line of each key for findings.

    `wires` maps the two ends of each wire, such as "LS1:14 > R1:A1", to its number, in the
    order of the file. The ends stay text, because only the drawing can tell a pin from a
    terminal or a rail. `old` is set in place of it for a lock that ferrule 0.1.0 wrote.
    `highest_used` is the highest number that the file records as used, or 0.
    `retired` has the numbers that were in the file and that no new wire may have. It is None
    when the file has no such line.
    `at` holds the line of each key, by its table. The keys above the tables, and the
    tables, are under "".
    `ok` is False when the file exists and the build could not read all of
    it. Then the build changes nothing in it.
    `text` is the file's text, or "" when there is no file. Each byte that
    is not UTF-8 is escaped in it, such as `\\xe9`.
    """

    path: Path | None
    text: str = ""
    wires: dict[str, str] = field(default_factory=dict)
    old: OldLock | None = None
    highest_used: int = 0
    retired: tuple[str, ...] | None = None
    at: dict[tuple[str, str], int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    ok: bool = True

    def where(self, table: str, key: str) -> Where:
        """Return the file and the line of *key* in *table*, or the line of the table."""
        return Where(_file(self), self.at.get((table, key), self.at.get(("", table), 0)))


@dataclass(frozen=True)
class Changes:
    """The difference between the lines that a build read and those that `ferrule lock` would write.

    Each key is the two ends of a wire. `put_in` has the number of each wire that the lock
    lacks, and `taken_out` that of each wire that the drawing lacks. `renumbered` has the
    number in the lock and the one in the drawing, for each wire that is in both.
    """

    put_in: dict[str, str]
    taken_out: dict[str, str]
    renumbered: dict[str, tuple[str, str]]


def changes(read: Mapping[str, str], fits: Mapping[str, str]) -> Changes:
    """Return what differs between the lines *read* from a lock and the lines *fits* of a drawing."""
    return Changes(
        {wire: number for wire, number in fits.items() if wire not in read},
        {wire: number for wire, number in read.items() if wire not in fits},
        {w: (read[w], n) for w, n in fits.items() if w in read and read[w] != n},
    )


def lock_changes(built: BuiltProject) -> Changes:
    """Return what `write_lock()` would change in the wires of the lock that *built* read."""
    return changes(built.lock_read, built.lock_wires)


def counted(number: str) -> int:
    """Return the wire number *number* as the build counts it, or 0 for one such as "27A".

    The build derives only numbers of plain digits.
    """
    return int(number) if _COUNTED.fullmatch(number) else 0


def number_of(value: object) -> str:
    """Return the wire number that *value* states, or "" when a line can't have it as its number.

    A number is text on one line, with no blank at its start or its end.
    """
    text = str(value) if isinstance(value, str | int) and not isinstance(value, bool) else ""
    return text if text.strip().splitlines() == [text] else ""


def ends_of(wire: str) -> tuple[str, str]:
    """Return the two ends of the line *wire* of a lock."""
    start, end = wire.split(_BETWEEN)
    return start, end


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
    return Path(drawing).resolve().with_suffix(LOCK_SUFFIX)


def other_locks(drawing: str | Path) -> list[Finding]:
    """Return an info for each lock beside *drawing* that has no drawing.

    Return none when *drawing* has its own lock, because then it needs no other.

    Such a lock is a `ferrule.lock`, as 0.1.0 named it, or a `pump.ferrule.lock` without a `pump.py`.
    """
    own = lock_path(drawing)
    if own.exists():
        return []
    found = []
    for path in sorted([own.with_name(LOCK_NAME), *own.parent.glob(f"*{LOCK_SUFFIX}")]):
        if path.is_file() and not Path(str(path).removesuffix(LOCK_SUFFIX) + ".py").is_file():
            hint = f"if it is the lock of {Path(drawing).name}, rename it to {own.name}"
            where = Where(str(path), 0)
            said = f"{path.name} has no drawing."
            found.append(finding("lock-orphan", where, problem=said, hint=hint, level="info"))
    return found


def read_lock(path: str | Path | None) -> Lock:
    """Read the lock at *path*. A missing file is an empty lock.

    A mistake in the file becomes a finding in `Lock.findings`.
    """
    lock = Lock(None if path is None else Path(path))
    if lock.path is None or not lock.path.exists():
        return lock

    def broken(label: str, hint: str, line: int = 0, col: int = 0, token: str = "") -> Lock:
        lock.ok = False
        at = site(Where(_file(lock), line, col), label, token)
        hint += "; ferrule doesn't write this file until it can read it"
        lock.findings.append(finding("lock-syntax", at, hint=hint))
        return lock

    try:
        lock.text = text = lock.path.read_text(encoding="utf-8-sig")
    except OSError as err:
        return broken(f"can't open the lock: {err.strerror}", "make it a file that you can open")
    except UnicodeDecodeError as err:
        # The text tells this file from a missing one, so that `reread()` sees a change.
        lock.text = lock.path.read_text(encoding="utf-8-sig", errors="backslashreplace")
        line = len((err.object[: err.start] + b"?").splitlines())
        return broken("not UTF-8 text", "save the file as UTF-8", line)
    rows = text.split("\n")
    try:
        data = tomllib.loads(text)
        # Python can read a huge hex number, and then can't print it.
        str(data)
    # Python refuses a number with too many digits with a plain ValueError.
    except (ValueError, RecursionError) as err:
        found = _AT_LINE.search(str(err))
        line, col = (int(found[1]), int(found[2] or 0)) if found else (0, 0)
        message = _AT_LINE.sub("", str(err))
        row = rows[line - 1] if line else ""
        if message == "Cannot overwrite a value" and (key := next(iter(_parsed(row)), "")):
            keep = "keep the higher one" if key == _HIGHEST else "keep one of the entries"
            hint = "join the two lists into one" if key == _RETIRED else keep
            return broken("the table has this entry twice", hint, line, token=key)
        hint = "correct the line"
        if row.startswith(_CONFLICT):
            keep = ["the lines that fit the panel", f"the higher {_HIGHEST}"]
            keep += [f"every number of both {_RETIRED} lists"] if _RETIRED in text else []
            hint = f"git left the marks of a conflict here: keep {and_list(keep)}, and delete the marks"
        return broken(f"not valid TOML: {message[:1].lower()}{message[1:]}", hint, line, col)
    lock.at = {key: at + 1 for key, at in _layout(rows).items()}
    version = data.pop("version", None)
    if isinstance(version, int) and version > VERSION:
        label = f"a newer ferrule wrote this lock, with version {version}"
        _report(lock, "lock-version", "", "version", label, "update ferrule")
        return lock
    if version not in (None, VERSION):
        label = f"{version!r} is not a version of the lock"
        _report(lock, "lock-value", "", "version", label, f"write version = {VERSION}")
        return lock
    if version is None and data and "wires" not in data:
        lock.old, mistakes = read_old(data)
    else:
        mistakes = _read_wires(lock, data)
    if _HIGHEST in data:
        value = data.pop(_HIGHEST)
        lock.highest_used = counted(number_of(value))
        if not lock.highest_used:
            hint = f'write the highest number that is on a marker, such as {_HIGHEST} = "27"'
            mistakes.append(("", _HIGHEST, f"{value!r} is not a wire number", hint))
    if _RETIRED in data:
        value = data.pop(_RETIRED)
        lock.retired = tuple(map(number_of, value)) if isinstance(value, list) else ("",)
        if "" in lock.retired:
            hint = f'write each number in quotes, such as {_RETIRED} = ["2091", "2112"]'
            mistakes.append(("", _RETIRED, "not a list of wire numbers", hint))
    for table, key, label, hint in mistakes:
        _report(lock, "lock-value", table, key, label, hint)
    for key in data:
        label = f"this version of ferrule does not read {key!r}"
        _report(lock, "lock-unknown", "", key, label, "remove it, or update ferrule", "warning")
    return lock


def _read_wires(lock: Lock, data: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Take the table of wires out of *data* into *lock*, and return each mistake in it.

    A mistake is the table, the key, what is wrong and how to fix it.
    """
    table = data.pop("wires", {})
    if not isinstance(table, dict):
        return [("", "wires", "not a table", f"write [wires], then {_EXAMPLE}")]
    found = []
    for key, value in table.items():
        ends = key.split(_BETWEEN)
        back = _BETWEEN.join(reversed(ends))
        if len(ends) != 2 or not all(end.strip() for end in ends):
            hint = f"name the two ends of the wire, such as {_EXAMPLE}"
            found.append(("wires", key, "not the two ends of a wire", hint))
        elif not number_of(value):
            hint = 'write the number as text on one line, with no blank at its ends, such as "27"'
            found.append(("wires", key, f"{value!r} is not a wire number", hint))
        elif back in lock.wires:
            hint = "keep one of the two lines"
            found.append(("wires", key, f'the same wire as "{back}"', hint))
        else:
            lock.wires[key] = number_of(value)
    return found


def locked_wires(model: Model) -> tuple[list[tuple[str, tuple[str, ...]]], list[tuple[str, str]]]:
    """Return what the lock of *model* says about the numbers, and about the ends of the wires.

    The first list has each number with ends of its wires, for `numbering.name_points()`. The
    second has the two ends of each wire, for `terminals.pick()`.
    """
    lock = model.lock
    if lock.old is not None:
        return old_entries(model, lock.old), old_wires(model, lock.old)
    wires = [ends_of(wire) for wire in lock.wires]
    return [*zip(lock.wires.values(), wires, strict=True)], wires


def line_of(lines: Mapping[str, str], start: str, end: str) -> str | None:
    """Return the line of *lines* for the wire between *start* and *end*, or None."""
    both = (f"{start}{_BETWEEN}{end}", f"{end}{_BETWEEN}{start}")
    return next((line for line in both if line in lines), None)


def unlockable(model: Model) -> dict[str, list[ModelWire]]:
    """Return each name that a line of the lock can't hold, with the wires that need it.

    The name is an end of the wire as the wire list prints it, or its number. These names
    don't read back:

    - An end that has the " > " that stands between two ends.
    - An end that prints like another one, such as the pin 1 of R2:A and the pin A:1 of R2.
    - A number that `number_of()` refuses.
    """
    ends: list[tuple[str, ModelWire, NodeId | int | None]] = []
    for wire in model.wires:
        for node in (wire.connection.a, wire.connection.b):
            end = model.end_id(wire, node)
            # A rail and a supply output of one name can be on one point, and are one place there.
            named = isinstance(end, RailId | SupplyId)
            ends.append((str(end), wire, model.point_of.get(node) if named else end))
    places: dict[str, set[NodeId | int | None]] = {}
    for name, _, place in ends:
        places.setdefault(name, set()).add(place)
    found: dict[str, list[ModelWire]] = {}
    for name, wire, _ in ends:
        if len(places[name]) > 1 or splits(name):
            found.setdefault(name, []).append(wire)
    for wire in model.wires:
        number = model.points[wire.point].name
        if number is not None and not number_of(number):
            found.setdefault(number, []).append(wire)
    return found


def splits(name: str) -> bool:
    """Say whether *name* as an end has the " > " in it that stands between two ends.

    A name that ends with " >" has it too, once the next end stands behind it.
    """
    return _BETWEEN in f"{name} "


def retired(lock: Lock, wires: Mapping[str, str], begin: bool = False) -> list[str] | None:
    """Return the retired numbers of *lock*, with each number of its lines that *wires* lacks.

    Return None when *lock* has no line `retired`, unless *begin* says to add one.

    The name of a rail is no number, also when it looks like one. A number that is on a wire
    again is not retired.
    """
    if lock.retired is None and not begin:
        return None

    def numbers(lines: Mapping[str, str]) -> list[str]:
        return [number for wire, number in lines.items() if number not in ends_of(wire)]

    had = numbers(lock.wires)
    if lock.old is not None:
        had += filter(number_of, [*lock.old.numbers, *lock.old.removed])
    used = set(numbers(wires))
    return [n for n in dict.fromkeys([*(lock.retired or ()), *had]) if n not in used]


def settle(model: Model, by_place: bool) -> None:
    """List the wires of *model* as the lock has them, and work out the lock that fits them.

    It fills `lock_read`, `lock_wires`, `lock_after` and `highest_used` of *model*. When the
    new numbers name places, *by_place* is True, and the lock gets its line `retired`.
    """
    lock = model.lock
    left_out = {id(wire) for wires in unlockable(model).values() for wire in wires}
    drawn = set()
    for wire in model.wires:
        start, end = model.ends(wire)
        if id(wire) in left_out:
            drawn.add(line_of(lock.wires, start, end))
            continue
        point = model.points[wire.point]
        assert point.name is not None, point.id
        # The lock keeps the direction that a line has.
        line = line_of(lock.wires, start, end) or line_of(model.lock_wires, start, end)
        line = line or f"{start}{_BETWEEN}{end}"
        model.lock_wires[line] = point.name
        if lock.old is not None:
            model.lock_read[line] = old_number(model, lock.old, wire) or point.name
        if point.origin != "rail":
            model.highest_used = max(model.highest_used, counted(point.name))
    if lock.old is not None:
        read_chains(model, lock.old)
    else:
        # A wire that is still drawn stays in the panel, also when the lock can't hold it.
        read = {line: number for line, number in lock.wires.items() if line not in drawn}
        # When the build could not read all of the lock, it can't tell what changed.
        model.lock_read = read if lock.ok else model.lock_wires
    if lock.ok:
        text = lock.text if lock.old is None else ""
        left = retired(lock, model.lock_wires, by_place)
        model.lock_after = updated(text, model.lock_wires, model.highest_used, left)


def draft_note(built: BuiltProject, command: str | None = None) -> str:
    """Return why *built* is a draft and what to do about it, or "" when it is none.

    It is a draft while `ferrule lock` would still change the lock, and while the
    lock can't hold something that the build picked. An edit can then still change a
    number or a terminal. *command* is the command that locks the
    drawing (`lock_command`). Without it, the command names only the drawing file.

    `ferrule build` prints this line with the whole command. The first line of each list
    has the short one, so that a list doesn't show the user's folders and stays the same
    when the user builds from another folder.
    """
    if command is None:
        command = lock_command(Path(built.file or "").name)
    if built.lock_after is None:
        return "DRAFT: ferrule can't tell what is locked. Fix the errors of the build first."
    found, why = lock_changes(built), []
    if n := len(found.put_in):
        why.append(f"{count(n, 'wire')} {'is' if n == 1 else 'are'} not locked")
    if n := len(found.taken_out):
        why.append(f"{count(n, 'wire')} in the lock {_is(n)} not in the drawing any more")
    if n := len(found.renumbered):
        why.append(f"{count(n, 'wire')} {_has(n)} another number in the lock")
    if not why and built.lock_after != built.lock_text:
        read = tomllib.loads(built.lock_text)
        if "version" not in read:
            lacks = f"the lock has no line `version = {VERSION}`"
            old = read and "wires" not in read
            why.append("the lock has the format of ferrule 0.1" if old else lacks)
        elif built.highest_used > counted(str(read.get(_HIGHEST, ""))):
            why.append(f"the lock does not say yet that number {built.highest_used} is used")
        elif _RETIRED in read:
            why.append(f"the line `{_RETIRED}` of the lock is out of date")
        else:
            why.append("the lock has no list of retired numbers yet")
    said = [f"{and_list(why)}. Run `{command}` before you print markers."] if why else []
    wires = [wire for wire in built.wires if wire.kind != "bar"]
    if n := sum(line_of(built.lock_wires, str(w.start), str(w.end)) is None for w in wires):
        said.append(
            f"the lock can't hold {count(n, 'wire')}. The warning lock-name says what to change."
        )
    if n := sum(isinstance(end, BankId) for w in wires for end in (w.start, w.end)):
        said.append(
            f"{count(n, 'wire')} {_has(n)} no terminal. The warning strip-too-small says what to "
            "change."
        )
    if not said:
        return ""
    first, *rest = said
    return " ".join([f"DRAFT: {first}", *(each[0].upper() + each[1:] for each in rest)])


def _has(n: int) -> str:
    return "has" if n == 1 else "have"


def _is(n: int) -> str:
    return "is" if n == 1 else "are"


def and_list(items: Sequence[str]) -> str:
    """Return *items* as a list in a sentence: "A", "A and B", "A, B and C"."""
    *most, last = items
    return f"{', '.join(most)} and {last}" if most else last


def as_locked(built: BuiltProject) -> BuiltProject:
    """Return *built* as it is when the lock is the one that `write_lock()` writes for it.

    What the lock can't hold keeps *built* a draft.
    """
    if built.lock_after is None:
        return built
    locked = replace(built, lock_text=built.lock_after, lock_read=built.lock_wires)
    locked.draft_note = draft_note(locked)
    return locked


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

    It adds a line for each new wire, deletes the line of each wire that the drawing
    does not have, and corrects each number that changed (`lock_changes`).
    It also raises `highest_used` in the file to that of *built*.

    *path* defaults to the lock named after the drawing file, such as
    `pump.ferrule.lock`. Pass the lock that the build read, if it read another
    one. A missing lock is created.
    The file is left alone when the build found an error, because the error can
    leave a wire on the wrong point or out of the drawing. It is also left
    alone when it can't be read, when the build has nothing to change, and when the
    lines can't be written without changing the rest of the file.

    Raise `LockChanged` when a person or another build changed the file after
    *built* read it. The build chose its new numbers and terminals from the
    older text, so the changed file may already use them. A second call with
    the same *built* finds its own lines in the file, and returns False.

    It writes the numbers that *built* has. `ferrule.build()` numbers new wires in sequence,
    whatever `wire_numbers` in the project's ferrule.toml says. To lock numbers by line,
    run `ferrule lock`.
    """
    if built.errors or path is None and built.file is None:
        return False
    target = Path(path) if path is not None else lock_path(built.file or "")
    lock = reread(built, target)
    if built.lock_after is None or built.lock_after == lock.text:
        return False
    replace_lock(target, built.lock_after)
    return True


def replace_lock(path: Path, text: str) -> None:
    """Write *text* to the lock at *path*. A write that fails leaves the old lock whole."""
    path = path.resolve()
    beside = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        beside.write_bytes(text.encode())
        if path.exists():
            # Opening a read-only lock raises PermissionError. Without this line,
            # `os.replace()` on Linux would replace it.
            path.open("r+b").close()
            shutil.copymode(path, beside)
        os.replace(beside, path)
    finally:
        beside.unlink(missing_ok=True)


def updated(
    text: str, wires: Mapping[str, str], highest: int, left: Sequence[str] | None = None
) -> str | None:
    """Return the lock *text* with the lines *wires*, or None if that is not safe.

    `highest_used` in the result is at least *highest*, and `retired` has the numbers *left*.
    When *left* is None, `retired` stays as it is. An empty *text* is a new lock,
    which gets a comment at its top. The module's docstring says where the lines go.
    """
    if not text.strip() and not wires and not highest:
        return text
    rows = (text if text.strip() else _HEADER).removesuffix("\n").split("\n")
    data = tomllib.loads("\n".join(rows))
    had = data.get("wires", {})
    same = {wire for wire, number in had.items() if str(number) == wires.get(wire)}
    fits = {wire: had[wire] if wire in same else number for wire, number in wires.items()}
    expected = {**data, "version": VERSION, "wires": fits}
    stated = {}
    if left is not None and _RETIRED not in data:
        rows = [r.replace(_COUNTS_UP, _NOT_AGAIN) if r.startswith("#") else r for r in rows]
    if left is not None and left != data.get(_RETIRED):
        expected[_RETIRED] = list(left)
        stated[_RETIRED] = f"[{', '.join(map(toml_text, left))}]"
    if highest > counted(str(data.get(_HIGHEST, ""))):
        expected[_HIGHEST] = str(highest)
        stated[_HIGHEST] = f'"{highest}"'
    if expected == data:
        return text
    at = _layout(rows)
    if ("", "wires") not in at:
        rows += ["", "[wires]"]
        at["", "wires"] = len(rows) - 1
    start = at["", "wires"]
    end = next((i for i in range(start + 1, len(rows)) if _is_header(rows[i])), len(rows))
    while end > start + 1 and not rows[end - 1].strip():
        end -= 1
    new: dict[str, list[str]] = {}
    for wire, number in wires.items():
        if wire not in same:
            behind = _comment(rows[at["wires", wire]]) if ("wires", wire) in at else ""
            new.setdefault(number, []).append(f"{toml_text(wire)} = {toml_text(number)}{behind}")
    # The lines of a number go after its last line, also when that line goes.
    last = {str(number): at.get(("wires", wire), start) for wire, number in had.items()}
    gone = {at.get(("wires", wire), start) for wire in had.keys() - same}
    after = {row: number for number, row in last.items()}
    body = []
    for i in range(start + 1, end):
        body += [] if i in gone else [rows[i]]
        body += new.pop(after.get(i, ""), [])
    rows[start + 1 : end] = [*body, *(row for each in new.values() for row in each)]
    top = max(
        (at[key] for key in (("", "version"), ("", _HIGHEST)) if key in at), default=start - 1
    )
    for key, value in stated.items():
        if (row := at.get(("", key))) is not None:
            rows[row] = f"{key} = {value}{_comment(rows[row])}"
        else:
            rows.insert(top + 1, f"{key} = {value}")
    if "version" not in data:
        rows.insert(start, f"version = {VERSION}")
    result = "\n".join(rows) + "\n"
    try:
        return result if tomllib.loads(result) == expected else None
    except tomllib.TOMLDecodeError:
        return None


def _layout(rows: Sequence[str]) -> dict[tuple[str, str], int]:
    """Return the place in *rows* of each key, by its table. The keys above the tables, and the tables, are under ""."""
    found: dict[tuple[str, str], int] = {}
    table = ""
    for at, row in enumerate(rows):
        # A row has one key at most.
        for key in _parsed(row):
            found.setdefault(("" if _is_header(row) else table, key), at)
            table = key if _is_header(row) else table
    return found


def _is_header(row: str) -> bool:
    return row.lstrip().startswith("[")


def _parsed(row: str) -> dict[str, Any]:
    """Return the key and the value of *row*, or {} for a comment and for a part of a longer value."""
    try:
        return tomllib.loads(row)
    except (ValueError, RecursionError):
        return {}


def _comment(row: str) -> str:
    """Return the comment behind the value in *row*, with the blanks before it, or ""."""
    said = _parsed(row)
    starts = (at for at, char in enumerate(row) if char == "#" and _parsed(row[:at]) == said)
    value = row[: next(starts, len(row))].rstrip()
    return row[len(value) :]


def toml_text(text: str) -> str:
    """Return *text* in quotes, as the lock writes it."""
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
    lock: Lock, code: str, table: str, key: str, label: str, hint: str, level: Level = "error"
) -> None:
    # A line that the build skipped could be lost, or stand twice, if ferrule wrote the file.
    lock.ok = lock.ok and level != "error"
    where = lock.where(table, key)
    lock.findings.append(finding(code, site(where, label, key), hint=hint, level=level))


def _file(lock: Lock) -> str:
    return str(lock.path) if lock.path else LOCK_NAME
