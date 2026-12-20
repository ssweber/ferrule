"""Find where a TOML file writes each key.

`tomllib` returns the values of a file and not their places. `keys()` reads
the same text again for the places alone, so that a finding about a key can
put its caret under that key.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass

KeyPath = tuple[str, ...]
"""The names that lead to a key, such as `("text", "pin", "size")`."""


@dataclass(frozen=True)
class Key:
    """Where a key stands: its line and its column, both counted from 1, and its length in characters."""

    line: int
    col: int
    length: int


_PART = re.compile(r"""[A-Za-z0-9_-]+|"(?:[^"\\]|\\.)*"|'[^']*'""")
_DOT = re.compile(r"[ \t]*\.[ \t]*")
_SPACE = re.compile(r"(?:\s|#[^\n]*)*")
_EQUALS = re.compile(r"[ \t]*=\s*")
# A string, with the strings of three quotes first. A string of three quotes can end with one or
# two quotes of its own.
_STRING = re.compile(
    r'"""(?:\\.|[^\\])*?"""(?:"{0,2})'
    r"|'''.*?'''(?:'{0,2})"
    r'|"(?:[^"\\]|\\.)*"'
    r"|'[^']*'",
    re.DOTALL,
)
# A number, true, false, or a date. A date can hold a space.
_BARE = re.compile(r"[^,\]}\n#]+")


def keys(text: str) -> dict[KeyPath, Key]:
    """Return the first place where *text* writes each key and each table, by its path.

    *text* is TOML that `tomllib` accepts. The place of `size` in
    `[text.pin]`, `text.pin.size = 1` and `text = {pin = {size = 1}}` has
    the path `("text", "pin", "size")` in each form. A key in a table
    inside a list is left out.
    """
    reader = _Reader(text)
    reader.file()
    return reader.found


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.at = 0
        self.found: dict[KeyPath, Key] = {}

    def file(self) -> None:
        table: KeyPath | None = ()
        self.take(_SPACE)
        while self.at < len(self.text):
            if self.text[self.at] == "[":
                self.at += 2 if self.text.startswith("[[", self.at) else 1
                self.take(_SPACE)
                table = self.key(())
                self.take(_SPACE)
                while self.text.startswith("]", self.at):
                    self.at += 1
            else:
                self.pair(table)
            self.take(_SPACE)

    def take(self, form: re.Pattern[str]) -> str:
        """Return the text of *form* at the reader's place, and move past it."""
        found = form.match(self.text, self.at)
        if found is None:
            raise ValueError(f"no TOML that tomllib accepts has {self.text[self.at :][:20]!r} here")
        self.at = found.end()
        return found[0]

    def key(self, table: KeyPath | None) -> KeyPath | None:
        """Read a key with its dots, add the place of each part, and return its path. *table* None adds nothing."""
        while True:
            start = self.at
            part = self.take(_PART)
            if table is not None:
                name = tomllib.loads(f"x = {part}")["x"] if part[0] in "\"'" else part
                table = (*table, name)
                line = self.text.count("\n", 0, start) + 1
                col = start - self.text.rfind("\n", 0, start)
                self.found.setdefault(table, Key(line, col, len(part)))
            if not _DOT.match(self.text, self.at):
                return table
            self.take(_DOT)

    def pair(self, table: KeyPath | None) -> None:
        path = self.key(table)
        self.take(_EQUALS)
        self.value(path)

    def value(self, path: KeyPath | None) -> None:
        """Read the value of the key at *path*, with each key inside it."""
        opens = self.text[self.at]
        if opens not in "[{":
            self.take(_STRING if opens in "\"'" else _BARE)
            return
        closes = "]" if opens == "[" else "}"
        self.at += 1
        self.take(_SPACE)
        while self.text[self.at] != closes:
            if opens == "{":
                self.pair(path)
            else:
                self.value(None)
            self.take(_SPACE)
            if self.text[self.at] == ",":
                self.at += 1
                self.take(_SPACE)
        self.at += 1
