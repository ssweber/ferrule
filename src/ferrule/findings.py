"""Findings, source positions, and the one error the recorder raises."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Level = Literal["error", "warning", "hint"]


@dataclass(frozen=True)
class Where:
    """A line in a drawing file."""

    file: str
    line: int

    def __str__(self) -> str:
        return f"{Path(self.file).name}:{self.line}"


@dataclass(frozen=True)
class Finding:
    """One mistake in a drawing file: what is wrong, where, and how to fix it.

    `code` is a stable name for the kind of mistake, for tests and filters.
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
