"""Checks on the lock file that the build read."""

from __future__ import annotations

from ferrule.findings import Finding, Where, count, finding, site
from ferrule.lock import add_numbers
from ferrule.resolve import Model


def lock_layout(model: Model) -> list[Finding]:
    """Report a lock that exists and can't take the new numbers without changing its meaning."""
    lock = model.lock
    path = lock.path
    new = {p.anchor: p.name for p in model.points if p.origin == "derived" and p.anchor and p.name}
    if not new or not lock.ok or path is None or not path.exists():
        return []
    if add_numbers(lock.text, new) is not None:
        return []
    return [
        finding(
            "lock-layout",
            site(
                Where(str(path), lock.numbers_line),
                f"can't add {count(len(new), 'new number')} here",
                "numbers",
            ),
            hint='write the numbers as a [numbers] header with one "PIN" = "NUMBER" line under '
            "it for each entry",
        )
    ]
