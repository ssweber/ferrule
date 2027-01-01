"""Checks on the lock file that the build read.

Each finding about a wire is part of the difference between the lines of the lock and the
lines that fit the drawing (`ferrule.lock.changes`).
"""

from __future__ import annotations

from ferrule.checks._common import connection_at
from ferrule.checks.renamed import renamed, renamed_finding
from ferrule.findings import Finding, Where, finding, site
from ferrule.lock import and_list, changes, ends_of, line_of, number_of, splits, unlockable
from ferrule.model import Model
from ferrule.project import name_order


def lock_layout(model: Model) -> list[Finding]:
    """Report a lock whose lines the build can't change safely."""
    if not model.lock.ok or model.lock_after is not None:
        return []
    return [
        finding(
            "lock-layout",
            site(model.lock.where("", "wires"), "can't write the wires here", "wires"),
            hint="write [wires] as a header with one wire on each line under it, and write "
            "version and highest_used on lines of their own above it",
        )
    ]


def lock_old(model: Model) -> list[Finding]:
    """Report a lock that ferrule 0.1.0 wrote, with the numbers that the next lock leaves out."""
    lock, old = model.lock, model.lock.old
    if old is None or not lock.ok:
        return []
    gone = {*old.numbers, *old.removed} - {model.points[w.point].name for w in model.wires}
    hint = "run `ferrule lock` to write it in the new format, where every number stays"
    if gone:
        left = "is on no wire and is" if len(gone) == 1 else "are on no wire and are"
        hint += (
            f". {and_list(sorted(gone, key=name_order))} {left} not carried over. If such a wire "
            "comes back, write its number in the row"
        )
    where = Where(lock.where("", "").file, 1)
    return [
        finding("lock-old", site(where, "ferrule 0.1 wrote this lock"), hint=hint, level="info")
    ]


def lock_name(model: Model) -> list[Finding]:
    """Report each end and each number of a wire that a line of the lock can't hold.

    It is an error when such a wire has its number in the lock, because `ferrule lock` would
    drop the number that is on the markers. An error keeps it from writing the lock.
    """
    lock, findings = model.lock, []
    for name, wires in sorted(unlockable(model).items()):
        why, hint = "two places have that name", "rename one of the two"
        numbers = {model.points[wire.point].name for wire in wires}
        if name in numbers and not number_of(name):
            why = "it has a line break in it, or a blank at its start or end"
            hint = "write it on one line, with no blank at its start or end"
        elif splits(name):
            why, hint = "the name has > in it", "rename it"
        known = any(line_of(lock.wires, *model.ends(wire)) for wire in wires)
        if lock.old is not None:
            known = not numbers.isdisjoint(lock.old.numbers)
        if known:
            hint += ". `ferrule lock` waits for that, because it would drop a number of the lock"
            if lock.old is not None:
                hint += ". Write the new name in the lock too"
        findings.append(
            finding(
                "lock-name",
                *dict.fromkeys(connection_at(wire.connection) for wire in wires),
                problem=f'The lock can\'t keep the wires at "{name}", because {why}.',
                hint=hint,
                level="error" if known else "warning",
            )
        )
    return findings


def lock_renumbered(model: Model) -> list[Finding]:
    """Report each wire of the lock that has another number in the drawing.

    The markers at its ends are then wrong. There is one finding for each old number with
    its new one.
    """
    point_at = {
        line_of(model.lock_wires, *model.ends(w)): model.points[w.point] for w in model.wires
    }
    named = {point.name for point in model.points}
    found: dict[tuple[str, str], list[str]] = {}
    for wire, numbers in changes(model.lock_read, model.lock_wires).renumbered.items():
        found.setdefault(numbers, []).append(wire)
    findings = []
    for (old, new), wires in found.items():
        ends = dict.fromkeys(end for wire in wires for end in ends_of(wire))
        # Other wires at a rail keep their markers, and the name of a rail is no place.
        at = and_list([end for end in ends if end not in (old, new)] or [*ends])
        point = point_at[wires[0]]
        assert point.first_wire is not None, point.id
        where = connection_at(model.wires[point.first_wire].connection)
        hint = f"change the markers at {at} from {old} to {new} once `ferrule lock` has run"
        if point.origin == "inline":
            where = point.numbers[0].where
            hint += f". Or, to keep {old}, remove {new} from the row"
        elif point.origin == "lock" and old not in named and model.lock.old is None:
            hint += (
                f". Or, to have {old} on the whole wire, write it in the lock on each line "
                f"that has {new}"
            )
        stays = f" Another wire keeps {old}." if old in named else ""
        findings.append(
            finding(
                "lock-renumbered",
                where,
                site(model.lock.where("wires", wires[0]), token=old),
                problem=f"The lock has {old} at {at}, and the number of that wire is {new}.{stays}",
                hint=hint,
                level="warning",
            )
        )
    return findings


def lock_changed(model: Model) -> list[Finding]:
    """Report each number of the lock that lost or gained wires, as the work in the panel.

    A tag that changed has one `lock-renamed` warning, and the numbers at it have no finding.
    A mistake in the drawing can leave out rows. Their wires would seem to be gone, so the
    check then reports nothing.
    """
    mistakes = [*model.project.findings, *model.collected.findings]
    if model.meets or any(f.level == "error" for f in mistakes):
        return []
    changed = changes(model.lock_read, model.lock_wires)
    first: dict[str, str] = {}
    for wire, number in model.lock_read.items():
        first.setdefault(number, wire)
    now = renamed(model)
    lines = model.lock_read.items()
    unsure = {n for wire, n in lines if any(e.split(":")[0] in now for e in ends_of(wire))}
    findings = [renamed_finding(model, old, now) for old in now]
    for number, line in first.items():
        said = ""
        for what, wires in (("Take out", changed.taken_out), ("Put in", changed.put_in)):
            if on := [wire for wire, n in wires.items() if n == number]:
                said += f" {what} {and_list(on)}."
        if said and number not in unsure:
            findings.append(
                finding(
                    "lock-changed",
                    site(model.lock.where("wires", line), token=line),
                    problem=f"The drawing changes wire {number}.{said}",
                    hint="`ferrule lock` writes this change in the lock",
                    level="info",
                )
            )
    return findings
