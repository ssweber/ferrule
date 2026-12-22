"""Free an entry of `ferrule.lock`, so that the next build derives it again.

`ferrule unlock FILE POINT` deletes the entry of a number, a terminal or a
chain. The lock's `[gauges]` are left out, because a person sets them and no
build derives them.

POINT is a name that the drawing prints, and it can mean these entries:

- A wire number means each `[numbers]` entry with that number.
- The name of a point, a rail, a pin, a separate terminal, a bank or a cable
  core means each `[numbers]` entry that is keyed by a pin on its point.
- A pin also means each terminal that the build picked for a wire to that
  pin, and the chain that starts at that pin. A separate terminal, a bank and
  a core mean the picked terminals of their wires too. A rail does not.
- A terminal of a bank, such as TB1:3, means each wire that the build put
  there. It does not mean the number of the bank, because someone who names
  one terminal wants another terminal.

A number that a row states does not mean the entry on its point when the
entry holds another number.

POINT can also be the whole key of an entry, such as "TB1:P LS1:13". With
`--table`, POINT is the key of an entry in that table and nothing else, so it
always means one entry.

If POINT means several entries or none, the lock stays as it was. The answer
then lists the entries, or the nearest names.

The drawing can have any finding. If it stops with a Python error, ferrule
can't tell what is on a point. Then POINT must be a wire number, or a key
with `--table`.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches

from ferrule.connect import collect
from ferrule.findings import Where, count, location, shown
from ferrule.ids import pin_key
from ferrule.lock import Lock, counted, unlock_command, without_entry
from ferrule.project import RecordedProject
from ferrule.resolve import Model, ModelPoint, resolve

UNLOCKED = ("numbers", "terminals", "chains")
"""The tables of the lock whose entries a build derives, and `ferrule unlock` deletes."""

_NEAREST = 3


@dataclass(frozen=True)
class Entry:
    """One entry of the lock. `text` says what it holds, as a message prints it.

    `names` are the names that mean the entry, apart from those of its point.
    When the drawing doesn't run, only a number has one.
    """

    table: str
    key: str
    text: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class Answer:
    """What `unlock()` found. `lock` is the new text of the lock, or None to leave the file alone."""

    message: str
    lock: str | None = None


def unlock(
    drawing: str,
    project: RecordedProject | None,
    lock: Lock,
    text: str,
    point: str,
    table: str | None,
) -> Answer:
    """Return the lock *text* without the entry that *point* means, and what to tell the user.

    *project* is the record of *drawing*, or None when Python stopped it.
    *lock* is *text* as `read_lock()` read it. *table* is the `--table` of the
    command, or None.
    """
    model = None if project is None else resolve(project, collect(project), lock)
    entries = _entries(lock, model)
    if table is not None:
        entries = [e for e in entries if e.table == table]
        meant = {e.key: [e] for e in entries}
    else:
        meant = _meanings(entries, model)
    found = meant.get(point, [])
    if not found:
        why = None if model is None or table is not None else _stated(model, point)
        if table is not None:
            what = f"key in [{table}]"
        else:
            what = "wire number" if model is None else "number, terminal or chain"
            what += " in the lock"
        return Answer(
            _no_entry(point, what, UNLOCKED if table is None else (table,), entries, meant, why)
        )
    if len(found) > 1:
        choices = "\n".join(
            f"  {e.text}: "
            + (unlock_command(drawing, e.table, e.key) or "delete the entry in the lock")
            for e in found
        )
        return Answer(
            f"{point} can mean {len(found)} entries of the lock, so nothing changed. "
            f"Run the command of the one to free:\n{choices}"
        )
    (entry,) = found
    after = without_entry(text, entry.table, entry.key)
    if after is None:
        return Answer(
            f"ferrule can't delete {entry.text} without changing the rest of the lock, so "
            f"nothing changed. Write the {entry.table} as a [{entry.table}] header with one "
            "entry on each line under it."
        )
    then = "" if model is None else f" {_then(entry, model, lock)}"
    return Answer(f"Freed {entry.text}.{then}", after)


def _entries(lock: Lock, model: Model | None) -> list[Entry]:
    """Return each entry of *lock* that a build derives."""
    found = [
        Entry(
            "numbers",
            str(pin),
            f"the number {number} at {pin}",
            (number,) if model is None else (number, str(pin)),
        )
        for pin, number in lock.numbers.items()
    ]
    strips = [] if model is None else model.project.strips
    banks = {f"{s._rec.tag}:{bank.name}": s._rec.tag for s in strips for bank in s._banks}
    for key, number in lock.terminals.items():
        # A tag can have a space in it, so only the drawing says where the bank ends.
        fits = [bank for bank in banks if key.startswith(f"{bank} ")]
        if not fits:
            text = f'the terminal {number} of "{key}"'
            found.append(Entry("terminals", key, text, () if model is None else (key,)))
            continue
        bank = max(fits, key=len)
        far = key[len(bank) + 1 :]
        terminal = f"{banks[bank]}:{number}"
        text = f"the terminal {terminal} of the wire to {far}"
        # The id of every end but a rail has a colon in it.
        names = (key, terminal, far) if ":" in far else (key, terminal)
        found.append(Entry("terminals", key, text, names))
    found += [
        Entry("chains", str(pin), f"the chain from {pin}", () if model is None else (str(pin),))
        for pin in lock.chains
    ]
    return found


def _meanings(entries: list[Entry], model: Model | None) -> dict[str, list[Entry]]:
    """Return the entries that each name can mean, as the module's docstring says."""
    found: dict[str, list[Entry]] = {}
    for e in entries:
        names = set(e.names)
        if model is not None and e.table == "numbers" and (point := _point(e, model)) is not None:
            names |= _names(point, model)
        for name in names:
            found.setdefault(name, []).append(e)
    return found


def _point(entry: Entry, model: Model) -> ModelPoint | None:
    """Return the point that the number *entry* is keyed on, or None when the drawing has none."""
    pin = pin_key(entry.key)
    node = None if pin is None else model.lock_nodes.get(pin)
    index = None if node is None else model.point_of.get(node)
    return None if index is None else model.points[index]


def _names(point: ModelPoint, model: Model) -> set[str]:
    """Return each name of *point* that is not a wire number.

    A bank is one of the names, and the terminals of the bank are not.
    """
    return {model.text(node) for node in point.nodes} | set(point.as_names)


def _then(entry: Entry, model: Model, lock: Lock) -> str:
    """Return what the next build does without *entry*, and the reason when the drawing decides it."""
    if entry.table == "terminals":
        if entry.key in model.picks.named:
            return _named_wire(entry.key, model)
        if entry.key in model.picks.stale:
            return "The drawing has no such wire."
        return "The next build picks a terminal again. It can pick the same one."
    if entry.table == "chains":
        if any(str(model.pin_id(chain.hub)) == entry.key for chain in model.chains):
            return "The next build chains the wires by the rows."
        return "The drawing has no chain there."
    point = _point(entry, model)
    if point is None or not point.wired:
        return f"The drawing has no wire at {entry.key}."
    if point.origin in ("rail", "inline"):
        return _drawn_name(point)
    others = [(pin, number) for pin, number in point.hits if str(pin) != entry.key]
    if others:
        pin, number = others[0]
        return f"The lock also has the number {number} at {pin}, on the same point. The next build uses that."
    if model.project.numbering != "sequential":
        return f'The build derives no numbers with numbering="{model.project.numbering}".'
    freed = next(number for pin, number in lock.numbers.items() if str(pin) == entry.key)
    again = f" It never uses {freed} again." if counted(freed) else ""
    return f"The next build gives the point a new number.{again}"


def _drawn_name(point: ModelPoint) -> str:
    """Return the reason why *point* has the name of a rail or the number that a row writes."""
    assert point.where is not None, point.id
    place = location(_line(point.where), shown)
    if point.origin == "rail":
        return f"{place} names this point {point.name}, so its wires get no number."
    return (
        f"{place} writes the number {point.name} on this point, so the next build uses it. "
        "To let the build number the point, remove the number there."
    )


def _named_wire(key: str, model: Model) -> str:
    """Return the reason why the build picks no terminal for the wire with the lock key *key*."""
    col = model.collected
    for wire in model.wires:
        c = wire.connection
        for at, far in ((c.a, c.b), (c.b, c.a)):
            bank = col.bars.get(at)
            ends = () if bank is None else (far, col.bar(far))
            if any(f"{model.text(col.bar(at))} {model.text(end)}" == key for end in ends):
                return _drawn_terminal(model.text(at), c.where)
    raise AssertionError(f"no wire names the terminal of {key}")


def _drawn_terminal(terminal: str, where: Where) -> str:
    """Return the reason why a wire stays on *terminal*, which the drawing names at *where*."""
    return (
        f"{location(_line(where), shown)} names the terminal {terminal}, so the next build uses it. "
        "To let the build pick a terminal, name the bank there."
    )


def _line(where: Where) -> Where:
    """Return *where* without its column, for a sentence."""
    return Where(where.file, where.line)


def _stated(model: Model, name: str) -> str | None:
    """Return why the lock has no entry for *name*, or None when the drawing has no such name."""
    bars = model.collected.bars
    for wire in model.wires:
        c = wire.connection
        for at in (c.a, c.b):
            if at in bars and model.text(at) == name:
                return _drawn_terminal(name, c.where)
    if any(pick.text == name for pick in model.picks.all):
        return f"The lock does not hold the terminal {name}, so the next build picks again."
    for point in model.points:
        if name != point.name and name not in _names(point, model):
            continue
        if point.origin in ("rail", "inline"):
            return _drawn_name(point)
        if point.origin == "derived":
            return f"The lock does not hold its number {point.name}, so the next build derives it again."
    return None


def _no_entry(
    point: str,
    what: str,
    tables: tuple[str, ...],
    entries: list[Entry],
    meant: dict[str, list[Entry]],
    why: str | None,
) -> str:
    """Return the message for a *point* that is no *what*: what the *tables* have, and near names."""
    counts = [count(sum(e.table == t for e in entries), t[:-1]) for t in tables]
    has = counts[0] if len(counts) == 1 else f"{', '.join(counts[:-1])} and {counts[-1]}"
    parts = [f"{point} names no {what}, so nothing changed.", why, f"The lock has {has}."]
    if near := _near(point, meant):
        parts.append(f"The nearest names are {', '.join(near)}.")
    return " ".join(part for part in parts if part)


def _near(point: str, meant: dict[str, list[Entry]]) -> list[str]:
    """Return the names of *meant* that are nearest to *point*. Wire numbers are near by their value."""
    if want := counted(point):
        numbers = [name for name in meant if counted(name)]
        return sorted(numbers, key=lambda n: (abs(counted(n) - want), counted(n)))[:_NEAREST]
    # A user may type the tag in lower case.
    folded: dict[str, str] = {}
    for name in meant:
        folded.setdefault(name.casefold(), name)
    return [folded[n] for n in get_close_matches(point.casefold(), folded, _NEAREST)]
