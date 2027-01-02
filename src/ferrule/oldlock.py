"""Read a `ferrule.lock` that ferrule 0.1.0 wrote.

That format has no `version` and four tables. It does not list the wires:

    [numbers]
    "27" = ["TS2:12", "TB4:P", "R5:A1"]

    [removed]
    "31" = ["LS4:14", "R6:A1"]

    [terminals]
    "TB2:P LS1:13" = "3"

    [chains]
    "SS1:2" = ["R1:A1", "R2:A1", "R3:A1"]

`[numbers]` has the ends on the point of each number. `[removed]` has the same for
a wire that left the drawing. `[terminals]` has the terminal of a wire, by the bank
and the other end of the wire. `[chains]` has the screws that a chain passes after
its first one.

This module turns the tables into what a build reads from a newer lock
(`lock.locked_wires`), and each wire keeps its number and its terminals. ferrule 0.1.0
picked the chains by itself. Today the drawing says them with `chain()`, and `[chains]`
moves no wire. `lock.settle()` compares it with the drawing, and `lock-changed` lists
the difference. The next `ferrule lock` writes the lock in the newer format. It leaves
out the numbers that are on no wire, and `highest_used` keeps them from being used
again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ferrule.groups import UnionFind
from ferrule.ids import BankId

if TYPE_CHECKING:
    from ferrule.model import Model, ModelWire


@dataclass
class OldLock:
    """The four tables of a lock that ferrule 0.1.0 wrote, in the order of the file."""

    numbers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    removed: dict[str, tuple[str, ...]] = field(default_factory=dict)
    terminals: dict[str, str] = field(default_factory=dict)
    chains: dict[str, tuple[str, ...]] = field(default_factory=dict)


_EXAMPLES = {
    "numbers": '"27" = ["LS1:14"]',
    "removed": '"27" = ["LS1:14"]',
    "terminals": '"TB2:P LS1:13" = "1"',
    "chains": '"SS1:2" = ["R1:A1", "R2:A1"]',
}


def read_old(data: dict[str, Any]) -> tuple[OldLock, list[tuple[str, str, str, str]]]:
    """Take the four tables out of *data*, and return them with each mistake in them.

    A mistake is the table, the key, what is wrong and how to fix it.
    """
    lock = OldLock()
    mistakes = []
    for name, example in _EXAMPLES.items():
        table, into = data.pop(name, {}), getattr(lock, name)
        if not isinstance(table, dict):
            mistakes.append(("", name, "not a table", f"write [{name}], then {example}"))
            continue
        for key, value in table.items():
            if name == "terminals":
                sound = isinstance(value, str | int) and not isinstance(value, bool)
                sound, read = sound and bool(str(value).strip()), str(value)
            else:
                sound = isinstance(value, list) and all(isinstance(end, str) for end in value)
                sound, read = sound and bool(value), tuple(value) if sound else ()
            if sound and key.strip():
                into[key] = read
            else:
                hint = f"write it as in {example}, or delete it"
                mistakes.append((name, key, "ferrule can't read this entry", hint))
    return lock, mistakes


def old_entries(model: Model, old: OldLock) -> list[tuple[str, tuple[str, ...]]]:
    """Return each number of *old* with its ends, in the order that they name the points.

    A number with one end comes first. A person wrote it to set the number of a wire, because
    ferrule 0.1.0 listed every end. Pins that a device joins inside, pins of a part that is
    mounted on another one, and terminals on one bar have no wire between them. So only the
    first of them counts.
    """
    col = model.collected
    at = {str(node.id): node.index for node in reversed(col.nodes)}
    tied = UnionFind({}, [c for c in col.connections if c.kind in ("join", "mount", "bar")])
    found = []
    for number, listed in old.numbers.items():
        ends: dict[int | str, str] = {}
        for end in listed:
            ends.setdefault(tied.find(at[end]) if end in at else end, end)
        found.append((number, tuple(ends.values())))
    return sorted(found, key=lambda each: len(old.numbers[each[0]]) > 1)


def old_wires(model: Model, old: OldLock) -> list[tuple[str, str]]:
    """Return the two ends of each wire that *old* has on a bank.

    An end on a bank is the terminal in *old*, or the bank when *old* has no terminal for it.
    """
    found = []
    for wire in model.wires:
        a, b = wire.connection.a, wire.connection.b
        ends = []
        for node, far in ((a, b), (b, a)):
            bank = model.id(node)
            picked = old.terminals.get(f"{bank} {model.id(far)}")
            on = isinstance(bank, BankId) and picked is not None
            ends.append(f"{bank.tag}:{picked}" if on else str(bank))
        if ends != [str(model.id(a)), str(model.id(b))]:
            found.append((ends[0], ends[1]))
    return found


def read_chains(model: Model, old: OldLock) -> None:
    """Put the wires of each chain of *old* in `model.lock_read`, in place of those between its screws.

    A chain with a screw that is not on its point any more does not count. 0.1.0 did the same.
    """
    point = {str(model.id(node)): index for node, index in model.point_of.items()}
    for chain in [(hub, *path) for hub, path in old.chains.items()]:
        at = {point.get(end) for end in chain}
        if len(at) != 1 or (index := at.pop()) is None:
            continue
        links = [frozenset(pair) for pair in pairwise(chain)]
        lines = {frozenset(line.split(" > ")): line for line in model.lock_read}
        for ends, line in lines.items():
            if ends <= {*chain} and ends not in links:
                del model.lock_read[line]
        for (a, b), link in zip(pairwise(chain), links, strict=True):
            if link not in lines:
                model.lock_read[f"{a} > {b}"] = model.points[index].name or ""


def old_number(model: Model, old: OldLock, wire: ModelWire) -> str | None:
    """Return the number that *old* has for *wire*, or None when the drawing has the same one.

    *old* does not list the wires. So a wire whose ends are not both in one entry has None too.
    """
    nodes = (wire.connection.a, wire.connection.b)
    ends = {str(model.id(model.collected.bar(node))) for node in nodes}
    numbers = [number for number, listed in old.numbers.items() if ends <= {*listed}]
    return None if not numbers or model.points[wire.point].name in numbers else numbers[0]
