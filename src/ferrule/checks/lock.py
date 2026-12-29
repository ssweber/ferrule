"""Checks on the lock file that the build read."""

from __future__ import annotations

from ferrule.checks._common import connection_at, delete_entry
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.hints import Code, Hint, Words
from ferrule.ids import PinId, keyable
from ferrule.lock import contents, differing, lock_entry, updated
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
    made = {model.pin_id(c.hub): tuple(model.pin_id(n) for n in c.path) for c in model.chains}
    found = []
    for key, stale in sorted(model.stale_chains.items(), key=lambda kv: lock.line("chains", kv[0])):
        colon = colon_miss(model.project, key)
        if colon is not None:
            what, fix = colon
            found.append(
                finding(
                    "lock-stale",
                    site(
                        lock.where("chains", key),
                        f"{what}, so the build does not follow the entry",
                        str(key),
                    ),
                    hint=f"{fix}, or {delete_entry(model, 'chains', key)}",
                    level="warning",
                )
            )
            continue
        if key in made and not all(map(keyable, made[key])):
            hint = (
                "the build chained the wires by the rows instead. That chain passes a pin whose "
                "name has a colon, so the lock can't hold it; name the pins without a colon, or "
                "change the rows so that the entry fits"
            )
        elif key in made:
            hint = (
                "the build chained the wires by the rows instead; to keep that chain, write the "
                f"entry as {lock_entry(key, made[key])}, or change the rows so that the entry fits"
            )
        elif stale.shares is not None:
            hint = (
                f"the chain of {model.text(stale.shares)} may pass a screw of this one; put a "
                "terminal or a distribution block before these devices, or "
                f"{delete_entry(model, 'chains', key)}"
            )
        else:
            hint = f"the build made no chain from this screw; {delete_entry(model, 'chains', key)}"
        found.append(
            finding(
                "lock-chain",
                site(lock.where("chains", key), stale.label, str(key)),
                hint=hint,
                level="warning",
            )
        )
    return found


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
                    else "does not save their terminals."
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
        hint: Words = (
            f"if the row is gone, {delete}. If the row changed, write {number} in its new entry, "
            "and then delete this one"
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
    That name can always be read back, because the pin of an end has no
    colon. For an end on a pin whose name has a colon, see `colon_miss`.
    """
    project = model.project
    tag, name = end.tag, end.pin
    other = f"write an end of the wire in place of {end}"
    if end in model.lock_nodes:
        return f"{end} has no wire", other
    colon = colon_miss(project, end)
    if colon is not None:
        return colon
    rec = next((d for d in project.devices if d.tag == tag), None)
    if rec is None:
        tags = {*(s.tag for s in project.strips), *(c.tag for c in project.cables)}
        if tag in tags:
            return f"{tag} has no {name}", other
        return f"no device {tag} is declared", other
    if name in rec.pins:
        printed = rec.pin_text(name)
        return f"the wire list writes {tag}'s pin {name} as {printed}", (
            f'write "{printed}" in place of {end}'
        )
    return f"{tag} has no pin {name}", other


def colon_miss(project: RecordedProject, key: PinId) -> tuple[str, str] | None:
    """Return why the name *key* in the lock misses a pin whose name has a colon, and how to fix it.

    The wire list prints the pin A:1 of R1 as R1:A:1, and the lock reads
    that text as the pin 1 of R1:A. The fix is to name the pin without a
    colon, and to write the new name in the entry. A key may name a block's
    pin under the block's own tag, such as B1:1:4 for the pin 1:4 of B1 on
    PB1, but the fix uses the host's tag, as the wire list prints it.
    Return None when no pin with a colon prints as the key.
    """
    text = str(key)
    for rec in project.devices:
        for pin in rec.pins:
            if ":" in pin and text in (rec.pin_text(pin), f"{rec.tag}:{pin}"):
                fixed = pin.replace(":", "")
                right = PinId(rec.pin_id(pin).tag, fixed)
                return (
                    f"the lock reads {text} as the pin {key.pin} of {key.tag}, because "
                    f"{rec.tag}'s pin {pin} has a colon",
                    f'name the pin {pin} of {rec.type} without a colon, such as "{fixed}", and '
                    f'write "{right}" in the entry',
                )
    return None
