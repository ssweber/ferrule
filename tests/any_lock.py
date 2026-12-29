"""Write the lock of a drawing for a test, also when the drawing has an error.

`write_lock()` writes nothing for a build with an error. The build works out
the lock for such a drawing too, in `BuiltProject.lock_after`. A test of the
rules for the numbers, terminals and chains can so use a drawing with a mistake
in it, such as a device that an edit left unused.
"""

from __future__ import annotations

from pathlib import Path

from ferrule.built import BuiltProject
from ferrule.lock import lock_path


def write_any_lock(built: BuiltProject, path: Path | None = None) -> None:
    """Write the lock that fits *built* to *path*, or next to its drawing file."""
    assert built.file is not None and built.lock_after is not None
    (path or lock_path(built.file)).write_text(built.lock_after, encoding="utf-8")
