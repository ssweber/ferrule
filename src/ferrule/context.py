"""Which project is recording, and which line of the drawing file is running."""

from __future__ import annotations

import os
import sys
from collections.abc import Collection
from contextvars import ContextVar
from types import CodeType, FrameType
from typing import TYPE_CHECKING

from ferrule.findings import Where
from ferrule.hints import Code
from ferrule.names import (
    marked_text,
    number_of,
    receiver_text,
    span,
    with_part,
    with_side,
    without_side,
)

if TYPE_CHECKING:
    from ferrule.project import RecordedProject, SideWord

_PACKAGE_DIR = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
_active: ContextVar[RecordedProject | None] = ContextVar("ferrule_project", default=None)
_ambient: list[RecordedProject] = []


def recording() -> RecordedProject | None:
    """Return the project that `record()` is recording, or None outside `record()`."""
    return _active.get()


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


def user_frame(skip: Collection[CodeType] = ()) -> FrameType | None:
    """Return the innermost frame whose code is outside the ferrule package and not in *skip*.

    The `__init__` that `dataclass` writes for a device type is compiled from a
    string, so its frame is skipped too.
    """
    frame: FrameType | None = sys._getframe(1)
    while frame is not None and (_skipped(frame) or frame.f_code in skip):
        frame = frame.f_back
    return frame


def where(skip: Collection[CodeType] = ()) -> Where:
    """Return the place of the drawing-file expression that is running.

    The place has the column and length of the expression, such as the call
    `wire(PB1)` or `~HORN`, when the source can be read. The frames of the
    code in *skip* are passed over, as ferrule's own frames are.
    """
    frame = user_frame(skip)
    if frame is None:
        return Where("?", 0)
    file, line = frame.f_code.co_filename, frame.f_lineno or 0
    found = span(current(), frame)
    if found is None or found[0] != line:
        return Where(file, line)
    return Where(file, line, found[1], found[2])


def receiver(code: Code) -> Code:
    """Return what the file writes the running `~`, dot, call or index on, or *code* if it can't be read.

    It is `relays[0]` for `~relays[0]` and for `relays[0]("7")`.
    """
    frame = user_frame()
    text = None if frame is None else receiver_text(current(), frame)
    return Code(text) if text else code


def written_side(code: Code, side: SideWord, *, plain: bool) -> Code:
    """Return how the file writes *side* of the contact that the running `~`, `.no` or `.nc` is on.

    It is `relays[0].nc("7")` for `~relays[0]("7")`. *code* names the side
    from its device, for when the source can't be read. *plain* is False
    when the contact has a wire number or a side already. If the file then
    writes a variable, only *code* shows what the variable has.
    """
    frame = user_frame()
    if frame is None or (text := receiver_text(current(), frame)) is None:
        return code
    if text.isidentifier() and not plain:
        return code
    # With what follows it: `LS1.nc("7")` for `LS1.nc.nc("7")`.
    text = marked_text(current(), frame) or text
    return Code(with_side(text, side) or code)


def moved_side(code: Code, side: SideWord) -> Code:
    """Return the running expression with its *side* in the right place.

    It is `C1.aux[2].nc` while the `.aux` of `C1.nc.aux[2]` runs. Return
    *code* when the source can't be read.
    """
    frame = user_frame()
    text = None if frame is None else marked_text(current(), frame)
    return Code((text and with_side(text, side)) or code)


def other_part(code: Code, family: str | None, spot: str, *, plain: bool) -> Code:
    """Return the expression that the running `~`, `.no` or `.nc` is in, with *spot* for its part.

    It is `modes[0].off_auto("7")` for `modes[0].hand.nc("7")`. *family* and
    *spot* are those of `with_part`, and *code* and *plain* those of `written_side`.
    """
    frame = user_frame()
    if frame is None or (text := receiver_text(current(), frame)) is None:
        return code
    if text.isidentifier() and not plain:
        return code
    text = marked_text(current(), frame) or text
    return Code(with_part(text, family, spot) or Code(code, number_of(text)))


def without_no(code: Code) -> Code:
    """Return the running expression without its `.no`, and with its wire number.

    It is `LS("77")` while the `.no` of `LS.no("77")` runs. Return *code*
    when the source can't be read.
    """
    frame = user_frame()
    text = None if frame is None else marked_text(current(), frame)
    return Code((text and without_side(text)) or code)


def _skipped(frame: FrameType) -> bool:
    code = frame.f_code
    if code.co_filename == "<string>" and code.co_name == "__init__":
        return True
    path = os.path.normcase(os.path.abspath(code.co_filename))
    return path.startswith(_PACKAGE_DIR + os.sep)
