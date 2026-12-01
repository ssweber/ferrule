"""Which project is recording, and which line of the drawing file is running."""

from __future__ import annotations

import os
import sys
from contextvars import ContextVar
from types import FrameType
from typing import TYPE_CHECKING

from ferrule.findings import Where

if TYPE_CHECKING:
    from ferrule.project import RecordedProject

_PACKAGE_DIR = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
_active: ContextVar[RecordedProject | None] = ContextVar("ferrule_project", default=None)
_ambient: list[RecordedProject] = []


def current() -> RecordedProject:
    """Return the project being recorded.

    `record()` sets a fresh project for each run. A drawing file that runs any
    other way (a plain `import` or `python tumbler.py`) records into one
    project shared by the process.
    """
    project = _active.get()
    if project is not None:
        return project
    if not _ambient:
        from ferrule.project import RecordedProject

        _ambient.append(RecordedProject("ambient"))
    return _ambient[0]


def user_frame() -> FrameType | None:
    """Return the innermost frame whose code is outside the ferrule package.

    The `__init__` that `dataclass` writes for a device type is compiled from a
    string, so its frame is skipped too.
    """
    frame: FrameType | None = sys._getframe(1)
    while frame is not None and _skipped(frame):
        frame = frame.f_back
    return frame


def where() -> Where:
    """Return the file and line of the drawing-file statement that is running."""
    frame = user_frame()
    if frame is None:
        return Where("?", 0)
    return Where(frame.f_code.co_filename, frame.f_lineno or 0)


def _skipped(frame: FrameType) -> bool:
    code = frame.f_code
    if code.co_filename == "<string>" and code.co_name == "__init__":
        return True
    path = os.path.normcase(os.path.abspath(code.co_filename))
    return path.startswith(_PACKAGE_DIR + os.sep)
