"""Checks on the lock file that the build read."""

from __future__ import annotations

from ferrule.checks._common import connection_at, delete_entry
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.hints import Code, Hint, Words
from ferrule.ids import PinId, keyable
from ferrule.lock import Entry, Key, add_entries, lock_entry
from ferrule.model import Model
from ferrule.project import DeviceRec, RecordedProject


def lock_layout(model: Model) -> list[Finding]:
    """Report a lock that exists and can't take the new entries without changing its meaning."""
    lock = model.lock
    path = lock.path
    new: dict[str, dict[Key, Entry]] = {
        "numbers": {
            p.anchor: p.name for p in model.points if p.origin == "derived" and p.anchor and p.name
        },
        "terminals": {
            pick.key: str(pick.number) for pick in model.picks.all if pick.origin == "derived"
        },
        "chains": {
            model.pin_id(c.hub): tuple(model.pin_id(n) for n in c.path)
            for c in model.chains
            if not c.locked
            and model.pin_id(c.hub) not in model.lock.chains
            and all(keyable(model.pin_id(n)) for n in (c.hub, *c.path))
        },
    }
    if not lock.ok or path is None or not path.exists():
        return []
    found = []
    for table, entries in new.items():
        if not entries or add_entries(lock.text, {table: entries}) is not None:
            continue
        what = table[:-1]
        found.append(
            finding(
                "lock-layout",
                site(
                    Where(str(path), lock.tables.get(table, 0)),
                    f"can't add {count(len(entries), f'new {what}')} here",
                    table,
                ),
                hint=f"write the {table} as a [{table}] header with one entry on each line under it, "
                f"such as {_EXAMPLE[table]}",
            )
        )
    return found


_EXAMPLE = {
    "numbers": '"LS1:14" = "27"',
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
    for key, stale in sorted(model.stale_chains.items(), key=lambda kv: lock.line(kv[0], "chains")):
        colon = colon_miss(model.project, key)
        if colon is not None:
            what, fix = colon
            found.append(
                finding(
                    "lock-stale",
                    site(
                        lock.chain_where(key),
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
                site(lock.chain_where(key), stale.label, str(key)),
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
            site(lock.where(key), f"the build cannot use terminal {lock.terminals[key]}", key),
            hint=hint,
        )
        for key, hint in hints.items()
    ]
    for key, wires in sorted(model.picks.ambiguous.items()):
        locked = key in lock.terminals
        places = dict.fromkeys(connection_at(w.connection) for w in wires)
        frames = [site(place, "this wire uses the key") for place in places]
        if locked:
            frames.insert(0, site(lock.where(key), "this entry matches several wires", key))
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
        delete = delete_entry(model, "terminals", key)
        if key in model.picks.named:
            found.append(
                finding(
                    "lock-stale",
                    site(lock.where(key), "a row names the terminal of this wire now", key),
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
                site(lock.where(key), "nothing in the drawing matches this entry", key),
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


def lock_miss(project: RecordedProject, key: PinId) -> tuple[str, str]:
    """Return why the drawing has no pin *key* of a lock entry, and how to fix the entry.

    The reason reads "LS9 has no pin 2", for example, and the fix is to key
    the entry by another pin of the same wire, which keeps the number. For
    the key "B1:14" of a block that shows its pins under PB1's tag, the fix
    is to rename the key to "PB1:14". That key can always be read back,
    because the pin of a key has no colon. For a key on a pin whose name has
    a colon, see `colon_miss`.
    """
    colon = colon_miss(project, key)
    if colon is not None:
        return colon
    tag, name = key.tag, key.pin
    rec = next((d for d in project.devices if d.tag == tag), None)
    other = (
        f"to keep the number, write another pin of its wire in place of {key} (and delete the "
        "entry that a later build saved for the wire)"
    )
    if rec is None:
        return f"no device {tag} is declared", other
    if name in rec.pins:
        printed = rec.pin_text(name)
        return f"the wire list writes {tag}'s pin {name} as {printed}", (
            f'rename the key to "{printed}"'
        )
    return f"{tag} has no pin {name}", other


def colon_miss(project: RecordedProject, key: PinId) -> tuple[str, str] | None:
    """Return why the lock key *key* misses a pin whose name has a colon, and how to fix it.

    The wire list prints the pin A:1 of R1 as R1:A:1, and the lock reads
    that text as the pin 1 of R1:A. The fix is to name the pin without a
    colon, and to key the entry by the new name. A key may name a block's
    pin under the block's own tag, such as B1:1:4 for the pin 1:4 of B1 on
    PB1, but the fix keys it by the host's tag, as the wire list prints it.
    Return None when no pin with a colon prints as the key.
    """
    text = str(key)
    for rec in project.devices:
        for pin in rec.pins:
            if ":" in pin and text in (rec.pin_text(pin), f"{rec.tag}:{pin}"):
                fixed = pin.replace(":", "")
                right = PinId(rec.pin_id(pin).tag, fixed)
                return (
                    f"the lock reads this key as the pin {key.pin} of {key.tag}, because "
                    f"{rec.tag}'s pin {pin} has a colon",
                    f'name the pin {pin} of {rec.type} without a colon, such as "{fixed}", and '
                    f'key the entry by "{right}"',
                )
    return None
