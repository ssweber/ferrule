"""Findings, source positions, and the one error the recorder raises."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

# An info states a fact worth knowing, and a hint suggests a change, as in
# LSP's Information and Hint. Neither changes the exit code.
Level = Literal["error", "warning", "info", "hint"]


def count(n: int, noun: str) -> str:
    """Return *n* and *noun*, plural unless *n* is 1: `count(2, "error")` is "2 errors". "info" has no plural."""
    return f"{n} {noun}" + ("" if n == 1 or noun == "info" else "s")


@dataclass(frozen=True)
class Where:
    """A line in a drawing file."""

    file: str
    line: int

    def __str__(self) -> str:
        return f"{Path(self.file).name}:{self.line}"


@dataclass(frozen=True)
class Finding:
    """One finding about a drawing file or its lock: what it says, where, and what to do.

    `code` is a stable name for the kind of finding, for tests and filters.
    """

    code: str
    level: Level
    where: Where
    message: str
    fix: str

    def __str__(self) -> str:
        return f"{self.where}: {self.level}: {self.message} {self.fix}"


class RecordError(Exception):
    """Raised when the recorder cannot record a statement at all.

    That happens for an unknown pin or part name, a device or strip declared
    outside a Location block, and a `wire` with no enclosing `power`. Every
    other mistake becomes a Finding, so that one run reports them all.
    """

    def __init__(self, where: Where, message: str) -> None:
        super().__init__(f"{where}: {message}")
        self.where = where
        self.message = message


class UnknownName(RecordError, AttributeError):
    """Raised when a row or declaration names a part or pin the device does not have."""
