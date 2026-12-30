"""Checks on the lock file that the build read."""

from __future__ import annotations

from ferrule.chain import NO_MATCH
from ferrule.checks._common import connection_at, delete_entry
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.hints import Code, Hint, Words
from ferrule.ids import PinId, lock_key
from ferrule.lock import contents, differing, text_after, updated
from ferrule.model import Model
from ferrule.project import DeviceRec, RecordedProject


def lock_layout(model: Model) -> list[Finding]:
    """Report a lock that exists and whose tables the build can't change safely."""
    lock = model.lock
    path = lock.path
    if not lock.ok or path is None or not path.exists():
        return []
    found = []
    for table, entries in contents(model).items():
        if updated(lock.text, {table: entries}) is not None:
            continue
        noun = "removed number" if table == "removed" else table[:-1]
        changes = len(differing(lock.text, table, entries))
        found.append(
            finding(
                "lock-layout",
                site(
                    Where(str(path), lock.tables.get(table, 0)),
                    f"can't write {count(changes, noun)} here",
                    table,
                ),
                hint=f"write the {noun}s as a [{table}] header with one entry on each line under it, "
                f"such as {_EXAMPLE[table]}",
            )
        )
    # An entry for a key that several wires share has a finding of its own (`lock_terminals`).
    shared = any(key in lock.terminals for key in model.picks.ambiguous)
    if not found and not shared and text_after(model) is None:
        highest = model.highest_used
        found.append(
            finding(
                "lock-layout",
                site(
                    lock.where("", "highest_used"),
                    f"can't write the number {highest} here",
                    "highest_used",
                ),
                hint=f'write the line as highest_used = "{highest}", above the tables',
            )
        )
    return found


_EXAMPLE = {
    "numbers": '"27" = ["LS1:14"]',
    "removed": '"27" = ["LS1:14"]',
    "terminals": '"TB2:P LS1:13" = "1"',
    "chains": '"SS1:2" = ["R1:A1", "R2:A1"]',
}


def lock_chains(model: Model) -> list[Finding]:
    """Report each chain in the lock that the build could not follow.

    The build then chains the wires by the rows, as if the lock had no
    entry. When a row has a mistake, its wires are missing, so every chain
    could seem to have changed. The check then reports nothing.
    """
    mistakes = [*model.project.findings, *model.collected.findings]
    if any(f.level == "error" for f in mistakes):
        return []
    lock = model.lock
    made = {lock_key(model.pin_id(chain.hub)): chain for chain in model.chains}
    found = []
    for key, stale in sorted(model.stale_chains.items(), key=lambda kv: lock.line("chains", kv[0])):
        if key in made:
            path = " and to ".join(", ".join(map(model.text, run)) for run in made[key].runs)
            hint = (
                f"the wires go from {key} to {path} instead. `ferrule lock` writes that chain in "
                "place of this entry. Then change the wires in the panel to match. If you want "
                "another order, write these screws in your order in this entry"
            )
        elif stale.shares is not None:
            hint = (
                f"the chain of {model.text(stale.shares)} may pass a screw of this one. To chain "
                "these wires, put a terminal or a distribution block before the devices. "
                f"Otherwise each wire runs as the rows draw it, and {_DELETES}"
            )
        elif stale.label == NO_MATCH:
            printed = _printed(model.project, key)
            name = f'"{printed[1]}"' if printed else "that screw"
            hint = (
                f"if the chain starts at another screw, write {name} in place of {key} "
                "before you run `ferrule lock`. "
                f"Otherwise {_DELETES}"
            )
        else:
            hint = f"each wire of this screw runs as the rows draw it, and {_DELETES}"
        found.append(
            finding(
                "lock-chain",
                site(lock.where("chains", key), stale.label, str(key)),
                hint=hint,
                level="warning",
            )
        )
    return found


_DELETES = "`ferrule lock` deletes this entry"


def lock_terminals(model: Model) -> list[Finding]:
    """Report the terminals in the lock that the build cannot use, and the entries that match nothing.

    When a row has a mistake, its wires are missing, so an entry can seem to
    match nothing. The check then reports only the first kind.
    """
    lock = model.lock
    hints = {
        key: "write a marking of the bank that still has room. Or, to let the build pick a "
        f"terminal, {delete_entry(model, 'terminals', key)}"
        for key in model.picks.wrong_banks
    }
    hints |= {
        key: f".spare() marks {terminal}. To let the build pick another terminal, "
        f"{delete_entry(model, 'terminals', key)}"
        for key, terminal in model.picks.marked.items()
    }
    found = [
        finding(
            "lock-terminal",
            site(
                lock.where("terminals", key),
                f"the build cannot use terminal {lock.terminals[key]}",
                key,
            ),
            hint=hint,
        )
        for key, hint in hints.items()
    ]
    for key, wires in sorted(model.picks.ambiguous.items()):
        locked = key in lock.terminals
        places = dict.fromkeys(connection_at(w.connection) for w in wires)
        frames = [site(place, "this wire uses the key") for place in places]
        if locked:
            where = lock.where("terminals", key)
            frames.insert(0, site(where, "this entry matches several wires", key))
        found.append(
            finding(
                "lock-terminal",
                *frames,
                problem=f'Several wires have the lock key "{key}", so the build '
                + (
                    "cannot tell which one the entry is for."
                    if locked
                    else "can't lock their terminals."
                ),
                hint="rename one end to give each wire a different key, or name the terminals in the rows"
                + (f", and {delete_entry(model, 'terminals', key)}" if locked else ""),
                level="error" if locked else "warning",
            )
        )
    mistakes = [*model.project.findings, *model.collected.findings]
    if model.meets or any(f.level == "error" for f in mistakes):
        return found
    for key in model.picks.stale:
        number = lock.terminals[key]
        where = lock.where("terminals", key)
        delete = delete_entry(model, "terminals", key)
        if key in model.picks.named:
            found.append(
                finding(
                    "lock-stale",
                    site(where, "a row names the terminal of this wire now", key),
                    hint=f"the build no longer picks this terminal, so {delete}",
                    level="warning",
                )
            )
            continue
        old, new = _moved_end(model, key)
        hint: Words = (
            f"if the row is gone, {delete}. If the row changed, replace {old} in this entry with "
            f"the new end of the wire{new}, to keep terminal {number}. If that wire has another "
            "entry, delete that one"
        )
        strip = _strip_key(model, key)
        if strip is not None:
            # An older build picked a terminal for a row that named the whole strip.
            place = f"[{number}]" if str(number).isdigit() else f'["{number}"]'
            hint = Hint(
                "write ",
                Code(strip.code, place),
                f" in the row, because a row names a terminal, and {delete}",
            )
        found.append(
            finding(
                "lock-stale",
                site(where, "nothing in the drawing matches this entry", key),
                hint=hint,
                level="warning",
            )
        )
    return found


def _moved_end(model: Model, key: str) -> tuple[str, str]:
    """Return the end that the stale entry *key* names, and an example of the end to write there.

    The example is the end of the wire on the same bank that has a new terminal, or none.
    It is "" when the bank has no such wire. With several, only the person knows which one
    belongs to the entry, so it is "" then too.
    """
    banks = [
        (model.collected.pin(s._rec, bank.name), f"{s._rec.tag}:{bank.name} ")
        for s in model.project.strips
        for bank in s._banks
    ]
    fits = [(node, name) for node, name in banks if key.startswith(name)]
    if not fits:
        return "the old end", ""
    bank, name = max(fits, key=lambda each: len(each[1]))
    new = [wire for (wire, _), pick in model.picks.banks.items() if pick.origin == "derived"]
    new += [wire for wires in model.picks.no_room.values() for wire in wires]
    ends = [(wire.connection.a, wire.connection.b) for wire in new]
    far = [b if a == bank else a for a, b in ends if bank in (a, b)]
    return key.removeprefix(name), f", such as {model.text(far[0])}" if len(far) == 1 else ""


def _strip_key(model: Model, key: str) -> DeviceRec | None:
    """Return the strip whose tag *key* starts with, as no bank's key does, or None.

    A key such as "TB4 LS1:14 X1:A1" names the whole strip TB4. A bank's
    key starts with the strip and the bank: "TB4:P LS1:13". A tag can start
    with another one and a space, so the longest tag decides: "TB 1:P LS1:13"
    names a bank of the strip TB 1, and not the strip TB.
    """
    strips = [s for s in model.project.strips if key.startswith((f"{s.tag} ", f"{s.tag}:"))]
    strip = max(strips, key=lambda s: len(s.tag), default=None)
    return strip._rec if strip is not None and key.startswith(f"{strip.tag} ") else None


def lock_miss(model: Model, end: PinId) -> tuple[str, str]:
    """Return why the drawing has no wire at the only end of a number's entry, and how to fix it.

    The reason reads "LS9 has no pin 2", for example, and the fix is to write
    an end of the wire that should have the number. For the end "B1:14" of a
    block that shows its pins under PB1's tag, the fix is to write "PB1:14".
    """
    project = model.project
    tag, name = end.tag, end.pin
    other = f"write an end of the wire in place of {end}"
    if end in model.lock_nodes:
        return f"{end} has no wire", other
    if printed := _printed(project, end):
        pin, text = printed
        return f"the wire list writes {pin} as {text}", f'write "{text}" in place of {end}'
    if all(rec.tag != tag for rec in project.devices):
        tags = {*(s.tag for s in project.strips), *(c.tag for c in project.cables)}
        if tag in tags:
            return f"{tag} has no {name}", other
        return f"no device {tag} is declared", other
    return f"{tag} has no pin {name}", other


def _printed(project: RecordedProject, end: PinId) -> tuple[str, str] | None:
    """Return the pin that a person wrote as *end*, and how the wire list prints it, or None.

    A block that shows its pins under its host's tag has a tag of its own, such as
    B1 on PB1. For the end "B1:14", the result is "B1's pin 14" and "PB1:14".
    """
    for rec in project.devices:
        # The name of a pin can have a colon, so compare the whole text.
        pin = next((pin for pin in rec.pins if f"{rec.tag}:{pin}" == str(end)), None)
        if pin is not None:
            return f"{rec.tag}'s pin {pin}", rec.pin_text(pin)
    return None
