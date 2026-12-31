"""What a row can take is neither true nor false, and a file that asks gets a finding.

Python calls `bool()` on `start` in `start and estop.nc`, `start or aux`,
`not start` and `if start:`. The first two give the row one item and lose
the other, and `not start` gives it False. The object reports it itself, so
the finding stands wherever the file writes the expression.

A test has no findings, so `assert pump` there raises a TypeError.
"""

from __future__ import annotations

import ast
import linecache
import sys
from types import FrameType
from typing import TYPE_CHECKING

from ferrule.hints import spread

if TYPE_CHECKING:
    from ferrule.names import Asked


# pytest leaves the code of this module out of a traceback, so an error points at the test.
__tracebackhide__ = True


class NoTruth:
    """The base of what a row can take: a device, a part, a rail, a named point, a terminal, an `Or`."""

    __slots__ = ()

    def __bool__(self) -> bool:
        """Report the question as `no-truth`, and return True so that the run goes on."""
        _report(self, sys._getframe(1))
        return True


def _report(item: NoTruth, frame: FrameType) -> None:
    from ferrule.context import current, recording, user_frame, where
    from ferrule.device import leave_out, spoiled
    from ferrule.findings import site
    from ferrule.grammar import _text, closed_hint
    from ferrule.names import Asked, truth_test

    # Ferrule itself never asks. A spoiled item has its finding already.
    if frame is not user_frame() or spoiled(item):
        return
    project = current()
    asked = truth_test(project, frame) or Asked(where())
    if recording() is None and frame.f_code.co_name != "<module>":
        # A test asks, and nobody would see a finding. A plain import of a drawing asks at the top.
        at = asked.at
        text = linecache.getline(at.file, at.line)[at.col - 1 :][: at.length] if at.col else ""
        name = "..." if asked.ops - {ast.Not} else text.removeprefix("not ") or "..."
        raise TypeError(
            f"{_text(item)} is neither true nor false. "
            f"To ask whether it has power, write panel.on({name}). "
            "In a drawing, write `is not None` to ask whether there is one"
        )
    if asked.ops and not asked.test:
        # The row loses these, so no other finding says that nothing uses them.
        leave_out(project, [item, *asked.named])
    if asked.at in project._asked:
        return
    project._asked[asked.at] = asked
    what = f"{_text(item)} is neither true nor false, so Python can't choose by it"
    if asked.ops == {ast.Not} and not asked.test:
        project.report_named("no-truth", site(asked.at, what), hint=closed_hint(item))
        return
    project.report("no-truth", site(asked.at, what), hint=_hint(asked))


def _hint(asked: Asked) -> str:
    """Return what to write in place of *asked*, or each way when the expression can't be read."""
    ways = [way for op, way in _WAYS.items() if op in asked.ops or not asked.ops]
    if asked.test:
        ways = []
    elif asked.call in _IN_CALL and asked.ops:
        ways = [_IN_CALL[asked.call]]
    joined = str(spread(ways, last=", and "))
    return f"{joined}. To {_TEST}" if ways else f"to {_TEST}"


_TEST = "test whether there is one, write `is not None`"
_WAYS = {
    ast.And: "write contacts in series with commas, as in wire(PB1, PB2)",
    ast.Or: "write contacts in parallel as Or(PB1, PB2)",
    ast.Not: "pick a normally closed contact with .nc, as in PB1.nc",
}
_IN_CALL = {
    **{verb: f"write one {verb}() for each" for verb in ("load", "sense", "feed")},
    "power": "write the lines of one supply with commas, as in power(L1, L2), "
    "and one power() for each starting point",
    "ret=": "name one point, such as ret=DC_0V",
}
