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
    RowName,
    Running,
    read_call,
    receiver_text,
    row_name,
    running,
    span,
    with_part,
)
from ferrule.project import labels_code

if TYPE_CHECKING:
    from ferrule.device import Ref, RefList
    from ferrule.project import RecordedProject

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


def respelled(
    ref: Ref | RefList,
    code: Code,
    side: str = "",
    *,
    grow: bool = False,
    part: tuple[str | None, str] | None = None,
) -> Code:
    """Return the expression that is running, as a row writes the contact that it means.

    It is `relays[0].nc("7")` for `~relays[0]("7")`. The running part of the
    expression is a dot, an index, a `~` or a `not` on *ref*. *side* is the
    `.nc` or the `.no` that the row writes, or "". The wire number and the
    details of *ref* come after it, with those of a call that follows.

    With *grow*, the running dot or index names a part of *ref*, as the
    `.aux[2]` of `C1.nc.aux[2]`. *part* replaces the part that *ref* names:
    it is the name of that part, or None for a bare device, and the dot and
    the name to write.

    The hint uses the words of the file only where `row_name()` finds that
    they name *ref*. Otherwise it uses *code*, the name of the contact from
    its device, without a side and a wire number.
    """
    run, row = _running_on(ref)
    name = None if row is None else row.name
    if run is not None and grow:
        name = None if name is None else name + run.own + run.index
        code = Code(code, run.index)
    if run is not None and row is not None and part is not None:
        # A variable can have the name of the part, as in `panel.hand = mode.hand`.
        own = part[0] is None or ref.named_at.end == (run.at.file, run.at.line, row.ends)
        name = with_part(row.name, *part) if own else None
    return Code(name or code, side, call_of(ref))


def call_of(ref: Ref | RefList) -> str:
    """Return the call with the wire number and the details of *ref*, and of a call after the running part.

    It is `("5")` while the `.nc` of `mode.hand.nc("5")` runs.
    """
    run, row = _running_on(ref)
    own = read_call(labels_code(ref.labels, ref.details)) if row is None else row.call
    after = None if run is None else run.after
    if own is not None and after is not None:
        return str(own.then(after))
    return str(own or after or "")


def _running_on(ref: Ref | RefList) -> tuple[Running | None, RowName | None]:
    """Return what the file is running on *ref*, and the name that it writes for *ref*."""
    frame = user_frame()
    if frame is None or (run := running(current(), frame)) is None:
        return None, None
    labeled = bool(ref.labels or ref.details)
    row = row_name(run.text, run.at, sided=bool(ref._side), labeled=labeled, called=ref.called_at)
    return run, row


def _skipped(frame: FrameType) -> bool:
    code = frame.f_code
    if code.co_filename == "<string>" and code.co_name == "__init__":
        return True
    path = os.path.normcase(os.path.abspath(code.co_filename))
    return path.startswith(_PACKAGE_DIR + os.sep)
