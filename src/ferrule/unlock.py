"""Delete lines of the drawing's lock, so that each build works those wires out again.

`ferrule unlock FILE NAME` deletes each line that has NAME as its number or as one of
its two ends. NAME is a name that the wire list prints: a wire number, a pin, a
terminal, a cable core or a rail.

The command reads only the lock. So it also works while the drawing has mistakes. It
never frees a number for another wire, because a marker with it may still be in the
panel (`highest_used` and `retired`).
"""

from __future__ import annotations

from difflib import get_close_matches

from ferrule.findings import count
from ferrule.lock import Lock, counted, ends_of, retired, updated

_NEAREST = 3


def unlock(lock: Lock, name: str, retire: bool = False) -> tuple[str, str | None]:
    """Return what to tell the user, and the text of *lock* without the lines that have *name*.

    The text is None when the file stays as it is. With *retire*, the file lists each number
    that no line has any more, as `lock.settle()` does.
    """
    if lock.old is not None:
        return "ferrule 0.1 wrote this lock. Run `ferrule lock` first, and then this command.", None
    gone = {w: number for w, number in lock.wires.items() if name in (number, *ends_of(w))}
    if not gone:
        near = _near(name, lock)
        nearest = f" The nearest names are {', '.join(near)}." if near else ""
        return f"No line of the lock has {name}, so nothing changed.{nearest}", None
    kept = {wire: number for wire, number in lock.wires.items() if wire not in gone}
    # The number of a rail is its name, and is no number that a wire could get.
    freed = [counted(number) for wire, number in gone.items() if number not in ends_of(wire)]
    left = retired(lock, kept) if retire else None
    after = updated(lock.text, kept, max([lock.highest_used, *freed]), left)
    if after is None:
        return (
            "ferrule can't delete the lines without changing the rest of the lock, so nothing "
            "changed. Write one wire on each line under [wires].",
            None,
        )
    lines = "\n".join(f"  {wire} ({number})" for wire, number in gone.items())
    return f"Freed {count(len(gone), 'wire')}. The next build works them out again:\n{lines}", after


def _near(name: str, lock: Lock) -> list[str]:
    """Return the names in *lock* that are nearest to *name*. Wire numbers are near by their value."""
    names = [each for wire, number in lock.wires.items() for each in (number, *ends_of(wire))]
    if want := counted(name):
        numbers = {each for each in names if counted(each)}
        return sorted(numbers, key=lambda n: (abs(counted(n) - want), counted(n)))[:_NEAREST]
    # A user may type the tag in lower case.
    folded = {each.casefold(): each for each in reversed(names)}
    return [folded[n] for n in get_close_matches(name.casefold(), folded, _NEAREST)]
