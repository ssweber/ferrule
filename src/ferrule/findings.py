"""Findings, source positions, and the one error the recorder raises.

A finding prints like a compiler diagnostic, in the shape that pyrung uses:

    [earth-on-supply] error
     --> tumbler.py:44:48
      |
      |  Earth:                       DC_0V})  # GRD is unconnected on the PDF
      |                               ^^^^^ earth pin on 0vdc
      |
      = hint: pin it to PE

A finding is structured data: a code, a level, one frame per site, an
optional problem line and a hint. The text is derived from that structure.
A hint that names something of the drawing in code is a `Hint` or a `Code`
(`ferrule.hints`). Its text has the Python names of the drawing file.
A frame holds the site's location, the source line as written, the caret's
span and a short caret label. When no single token is wrong, or the finding
has several sites, the problem line leads and the carets carry no label.

The recorder and the checks build each frame from a Where and, when one
token on the line is wrong, the text of that token. `carets.place()` then
reads the source and fills in the line, the caret and the column, and writes
the names in the hint.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from ferrule.hints import Hint, Words

# What a file that writes its own device type imports from this module.
__all__ = ["Finding", "finding", "site"]

# An info states a fact worth knowing. It does not change the exit code.
Level = Literal["error", "warning", "info"]


def count(n: int, noun: str) -> str:
    """Return *n* and *noun*, plural unless *n* is 1: `count(2, "error")` is "2 errors". "info" has no plural."""
    return f"{n} {noun}" + ("" if n == 1 or noun == "info" else "s")


@dataclass(frozen=True)
class Where:
    """A place in a drawing file or the lock.

    `col` is the 1-based column of the place's first character, counted in
    characters. `length` is the number of characters that the place spans on
    its line. Both are 0 when the column is not known.
    """

    file: str
    line: int
    col: int = 0
    length: int = 0

    @property
    def end(self) -> tuple[str, int, int]:
        """The file, the line and the column after the place."""
        return self.file, self.line, self.col + self.length

    def holds(self, other: Where) -> bool:
        """Say whether *other* starts inside this place, on the same line."""
        same = (self.file, self.line) == (other.file, other.line)
        return same and self.col <= other.col < self.col + self.length

    def __str__(self) -> str:
        return location(self, _name)


def location(where: Where, shown: Callable[[str], str]) -> str:
    """Return *where* as `file:line:col`, with the file as *shown* returns it.

    The column is left out when it is not known, and the line when it is 0.
    """
    text = shown(where.file)
    if where.line:
        text += f":{where.line}"
        if where.col:
            text += f":{where.col}"
    return text


def shown(path: str) -> str:
    """Return *path* relative to the working folder when it is inside it."""
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return path if relative.startswith("..") else relative


def _name(file: str) -> str:
    return Path(file).name


@dataclass(frozen=True)
class Frame:
    """One site of a finding: where it is, the source written there, and the caret.

    `label` is the short problem on the caret, or "" for an unlabeled caret.
    `token` is the text that the caret underlines, as the file writes it. The
    recorder or a check sets it when one token on the line is wrong. Without
    it, the caret underlines the span of the Where. `lines` are the source
    lines as written, without their indentation. `caret` is `(index into
    lines, 0-based column, length)`, or None when there is no caret.
    """

    where: Where
    label: str = ""
    token: str = ""
    lines: tuple[str, ...] = ()
    caret: tuple[int, int, int] | None = None


@dataclass(frozen=True)
class Finding:
    """One finding about a drawing file or its lock: what is wrong, where, and what to do.

    `code` is a stable name for the kind of finding, for tests and filters.
    `frames` lists the sites. The first is where the finding points. `problem`
    leads when no caret label says what is wrong. `hint` is the fix. `fix` is
    the hint before the names of the drawing file are written in it. It is
    None for a hint of plain text. Until the build writes those names,
    `hint` names each device by its tag.
    """

    code: str
    level: Level
    frames: tuple[Frame, ...]
    problem: str = ""
    hint: str = ""
    # `carets.place()` writes the names of the drawing file in the hint.
    fix: Hint | None = field(default=None, compare=False, repr=False)

    def hinted(self, hint: Words) -> Finding:
        """Return the finding with *hint* in place of its own."""
        fix = None if isinstance(hint, str) else Hint(hint)
        return replace(self, hint=str(hint), fix=fix)

    @property
    def where(self) -> Where:
        """The place that the finding points at: its first frame's."""
        return self.frames[0].where

    @property
    def message(self) -> str:
        """The problem in a few words: the problem line, or else the first caret label."""
        return self.problem or next((f.label for f in self.frames if f.label), "")

    def concise(self, shown: Callable[[str], str] = _name) -> str:
        """Return the finding as one line: `file:line:col: level[code]: message`."""
        return f"{location(self.where, shown)}: {self.level}[{self.code}]: {self.message}"

    def render(self, shown: Callable[[str], str] = _name) -> str:
        """Return the finding as a diagnostic, with each file name as *shown* returns it."""
        out = [f"[{self.code}] {self.level}"]
        if self.problem:
            out.append(f"  {self.problem}")
        for frame in self.frames:
            out.append(f" --> {location(frame.where, shown)}")
            if not frame.lines:
                continue
            out.append("  |")
            for i, line in enumerate(frame.lines):
                out.append(f"  |  {line}")
                if frame.caret is not None and frame.caret[0] == i:
                    _, col, length = frame.caret
                    label = f" {frame.label}" if frame.label else ""
                    out.append(f"  |  {' ' * col}{'^' * length}{label}")
            out.append("  |")
        if self.hint:
            out.append(f"  = hint: {self.hint}")
        return "\n".join(out)

    def __str__(self) -> str:
        return self.render()


def site(where: Where, label: str = "", token: str = "") -> Frame:
    """Return the frame at *where*, with *label* on the caret under *token*."""
    return Frame(where, label, token)


def finding(
    code: str, *sites: Frame | Where, hint: Words, problem: str = "", level: Level = "error"
) -> Finding:
    """Return a finding with *code* at *sites*. A bare Where is a site with an unlabeled caret."""
    frames = tuple(s if isinstance(s, Frame) else Frame(s) for s in sites)
    return Finding(code, level, frames, problem).hinted(hint)


class RecordError(Exception):
    """Raised inside the recorder when it cannot record a statement as the drawing writes it.

    That happens for an unknown name, an option value that the type does not
    allow, a device or strip declared outside a Location block, and a `wire`
    with no enclosing `power`. The recorder never
    lets it reach the drawing. The method or block that the drawing called
    catches it, adds it to the findings with `RecordedProject.refuse()`, and
    leaves the statement out. Where the drawing expects a value back, it
    gets a `StandIn`.

    `finding` is the error as a finding. `related` holds findings that may
    be its cause, such as a `labels` key that the build dropped. `refuse()`
    adds each of them once.
    """

    def __init__(self, code: str, where: Where, label: str, hint: Words, token: str = "") -> None:
        super().__init__(f"{where}: {label} (hint: {hint})")
        self.finding = finding(code, Frame(where, label, token), hint=hint)
        self.related: tuple[Finding, ...] = ()

    @property
    def where(self) -> Where:
        """The place that the error points at."""
        return self.finding.where


class PartError(TypeError):
    """Raised when a device type contradicts itself, such as when its `moves` names no part of it.

    While a file records, ferrule reports the error with
    `RecordedProject.report_part()` and goes on. Outside a recording, the
    error reaches the caller.

    *what* is what the message starts with, such as "Card.moves". `name` is
    the attribute of the type that the mistake is in, or "". `where` is None
    until ferrule finds the place of that attribute. `fatal` is True when the
    mistake leaves the pins or the options of the type unknown. The build then
    leaves out each device of the type. `key` names the declaration that is
    wrong, or is () when the text of the error alone tells it from others.
    """

    def __init__(
        self,
        what: str,
        label: str,
        hint: Words,
        *,
        name: str = "",
        token: str = "",
        where: Where | None = None,
        code: str = "part-class",
        level: Level = "error",
        fatal: bool = True,
        key: tuple[object, ...] = (),
    ) -> None:
        super().__init__(f"{what}: {label}. Hint: {hint}.")
        self.label, self.hint, self.token = label, hint, token
        self.name, self.where, self.code = name, where, code
        self.level: Level = level
        self.fatal, self.key = fatal, key


class UnknownName(RecordError, AttributeError):
    """Raised when a row or declaration names a part or pin the device does not have."""


class StandIn:
    """What the drawing gets in place of a name that a finding reports, such as `R1.coyl`.

    A dot, an index, a call or a `~` on it returns it again, so a row such as
    `R1.coyl.nc("5")` adds no second finding. A row, `power()`, `ret=`,
    `.pin()`, `.spare()` or `.mount()` that holds one records nothing,
    because the recorder can't tell which pin the drawing means.

    `_owner` is the device, the strip or the cable that the drawing wrote the
    name on, or None. A row that holds the stand-in names that owner.
    `_finding` is the finding that reports the name, or None. `ferrule.panel`
    reads it, because nobody sees the findings of a file of tests.
    """

    def __init__(self, owner: object = None, found: Finding | None = None) -> None:
        self._owner = owner
        self._finding = found

    def __getattr__(self, name: str) -> StandIn:
        if name.startswith("_"):
            raise AttributeError(name)
        return self

    def __getitem__(self, key: object) -> StandIn:
        return self

    def __call__(self, *args: object, **kwargs: object) -> StandIn:
        return self

    def __invert__(self) -> StandIn:
        return self

    def __iter__(self) -> Iterator[StandIn]:
        """Return a stand-in for each name of a statement such as `K1, K2 = module.relay`.

        Raise TypeError anywhere else, such as in a `for`, because nothing says how many
        items the drawing meant.
        """
        # The names module imports this one.
        from ferrule.names import unpacking

        asked = unpacking(sys._getframe(1))
        if asked is None:
            raise TypeError("a StandIn has no items")
        return iter([self] * asked[0])

    def __repr__(self) -> str:
        return "StandIn()"


STAND_IN = StandIn()
