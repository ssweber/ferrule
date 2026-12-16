"""The ids of the ends of wires, of the points and of the wires (decisions #208).

Each id is a small frozen record that says what kind of thing it names. A
pin, a terminal of a strip and a rail can print the same text, as "R1:A1",
and still be different ids. Two ids are equal only when they are of one class
and their fields are equal:

    >>> PinId("R1", "A1") == RailId("R1:A1")
    False
    >>> str(PinId("R1", "A1")) == str(RailId("R1:A1"))
    True

`str()` is the only way to print an id. It writes the text that the wire list,
the lock and the pages show. An f-string calls it too.

Ids sort by that text first. When two ids print the same text, the class
decides, in the order of this module, and then the fields do. So a sort of ids
gives the same order as a sort of their texts whenever every text is
different.

This module imports nothing from ferrule, so every layer may import it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, TypeAlias, assert_never


class _Id:
    """The equality, the hash and the order that every id shares.

    Two ids are equal when they are of one class and their fields are equal.
    The order is by the text, then by the class, then by the fields.
    """

    # The grid keeps ids in dicts and sets, and in cells that it hashes many times over, and it
    # sorts ids by their text. The id works out its hash and its text once, when it is made,
    # because a hash that the dataclass makes hashes every field on each call.
    __slots__ = ("_hash", "_text")
    _hash: int
    _text: str
    _rank: ClassVar[int]
    # The names of the fields, which `dataclass` sets on each subclass.
    __match_args__: ClassVar[tuple[str, ...]]

    def __post_init__(self) -> None:
        object.__setattr__(self, "_hash", hash((self._rank, *self._values())))
        object.__setattr__(self, "_text", self._printed())

    def _printed(self) -> str:
        """Return the text of the id, as the wire list writes it."""
        raise NotImplementedError

    def __str__(self) -> str:
        return self._text

    def _values(self) -> tuple[object, ...]:
        """Return the fields of the id, in order."""
        return tuple(getattr(self, name) for name in self.__match_args__)

    def __eq__(self, other: object) -> bool:
        if self is other:
            return True
        if not isinstance(other, _Id) or type(other) is not type(self):
            return NotImplemented
        return self._hash == other._hash and self._values() == other._values()

    def __hash__(self) -> int:
        return self._hash

    def __reduce__(self) -> tuple[type[_Id], tuple[object, ...]]:
        # A copy or a pickle makes the id again from its fields, so that it stores its hash too.
        return type(self), self._values()

    def _tie(self) -> tuple[tuple[int, ...], tuple[str, ...]]:
        """Return the key that orders two ids that print the same text.

        The key is the ranks of the classes, then the fields as text, each in
        order. A field that is an id adds its own ranks and fields, so that
        two ids are equal exactly when their texts and these keys are equal.
        """
        ranks, fields = [self._rank], []
        for name in self.__match_args__:
            value = getattr(self, name)
            if isinstance(value, _Id):
                inner = value._tie()
                ranks += inner[0]
                fields += inner[1]
            else:
                fields.append(str(value))
        return tuple(ranks), tuple(fields)

    def _cmp(self, other: _Id) -> int:
        """Return -1, 0 or 1 as *self* sorts before, with or after *other*."""
        mine, theirs = self._text, other._text
        if mine != theirs:
            return -1 if mine < theirs else 1
        # Only ids that print alike pay for the longer key.
        a, b = self._tie(), other._tie()
        return (a > b) - (a < b)

    def __lt__(self, other: _Id) -> bool:
        if not isinstance(other, _Id):
            return NotImplemented
        return self._cmp(other) < 0

    def __le__(self, other: _Id) -> bool:
        if not isinstance(other, _Id):
            return NotImplemented
        return self._cmp(other) <= 0

    def __gt__(self, other: _Id) -> bool:
        if not isinstance(other, _Id):
            return NotImplemented
        return self._cmp(other) > 0

    def __ge__(self, other: _Id) -> bool:
        if not isinstance(other, _Id):
            return NotImplemented
        return self._cmp(other) >= 0


@dataclass(frozen=True, slots=True, eq=False)
class PinId(_Id):
    """A pin of a device, such as R1:A1.

    `tag` is the tag that the build prints the pin under. A block shown on its
    host prints under the host's tag, so the pin 53 of a block on M1 is M1:53.
    """

    tag: str
    pin: str
    _rank: ClassVar[int] = 0

    def _printed(self) -> str:
        return f"{self.tag}:{self.pin}"


@dataclass(frozen=True, slots=True, eq=False)
class TerminalId(_Id):
    """One terminal of a strip, such as TB4:9: a separate terminal, or one terminal of a bank."""

    tag: str
    marking: str
    _rank: ClassVar[int] = 1

    def _printed(self) -> str:
        return f"{self.tag}:{self.marking}"


@dataclass(frozen=True, slots=True, eq=False)
class BankId(_Id):
    """A whole bank of a strip, such as TB2:P."""

    tag: str
    bank: str
    _rank: ClassVar[int] = 2

    def _printed(self) -> str:
        return f"{self.tag}:{self.bank}"


@dataclass(frozen=True, slots=True, eq=False)
class CoreId(_Id):
    """A core of a cable, such as CBL3:BN."""

    tag: str
    core: str
    _rank: ClassVar[int] = 3

    def _printed(self) -> str:
        return f"{self.tag}:{self.core}"


@dataclass(frozen=True, slots=True, eq=False)
class StripId(_Id):
    """A bare strip in a row, such as TB4, before the build picks one of its terminals."""

    tag: str
    _rank: ClassVar[int] = 4

    def _printed(self) -> str:
        return self.tag


@dataclass(frozen=True, slots=True, eq=False)
class RailId(_Id):
    """A rail, such as L1 or PE."""

    name: str
    _rank: ClassVar[int] = 5

    def _printed(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True, eq=False)
class SupplyId(_Id):
    """The name that a row writes on a supply's output, such as 24vdc on PWS1:+."""

    name: str
    _rank: ClassVar[int] = 6

    def _printed(self) -> str:
        return self.name


NodeId: TypeAlias = PinId | TerminalId | BankId | CoreId | StripId | RailId | SupplyId
"""A place where a wire can end. A point's id is the id of one of its nodes."""


@dataclass(frozen=True, slots=True, eq=False)
class WireId(_Id):
    """A wire, by its two ends, such as R1:A1>LS1:2.

    `nth` is 2, 3 and so on for the second and later wires whose ends print
    alike. `bar` is True for the jumper bar of a bank that runs beside a wire
    with the same ends.
    """

    start: NodeId
    end: NodeId
    nth: int = 1
    bar: bool = False
    _rank: ClassVar[int] = 7

    def _printed(self) -> str:
        text = f"{self.start}>{self.end}"
        if self.bar:
            text += "#bar"
        if self.nth > 1:
            text += f"#{self.nth}"
        return text


def tag_of(node: NodeId) -> str | None:
    """Return the tag of the device, the strip or the cable that *node* is on, or None for a rail or a supply."""
    match node:
        case PinId(tag) | TerminalId(tag) | BankId(tag) | CoreId(tag) | StripId(tag):
            return tag
        case RailId() | SupplyId():
            return None
        case _:
            assert_never(node)


def pin_key(text: str) -> PinId | None:
    """Return the pin that the lock key *text* names, such as `PinId("LS1", "2")` for "LS1:2".

    The pin is the text after the last colon, so a tag may hold a colon.
    `str()` of the pin is *text* again. Return None when *text* has no
    colon, because then it names no pin.
    """
    tag, colon, pin = text.rpartition(":")
    return PinId(tag, pin) if colon else None


def keyable(pin: PinId) -> bool:
    """Say whether a lock entry can be keyed by *pin*.

    The lock writes the pin as its text, and `pin_key` reads the text back.
    A pin name with a colon, such as A:1 on R1, is written as R1:A:1. That
    text reads back as the pin 1 of R1:A, so no entry can be keyed by it.
    """
    return pin_key(str(pin)) == pin
