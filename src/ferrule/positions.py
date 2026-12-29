"""The positions of a selector switch and the contacts that they close: `positions="HAND OFF AUTO"`.

`read_words()` parses one option of the switch into `Words`, when the switch
is declared or its class line runs. A text lists words with spaces between
them. A list has one text for each word, so that a position can have two
words, as in `["LOW SPEED", "OFF", "HIGH SPEED"]`. The contacts can also be
a dict from the two printed numbers of each contact to the position that
closes it: `{"13..14": "HAND"}`.

`contacts_of()` makes a part of each side of each contact. The part has the
name that a row writes, which lists the positions that close the side:
`hand` for HAND, and `off_auto` for a side that closes in OFF and in AUTO
(`row_name`). A contact that a text or a list gives has two sides, with the
numbers of a pushbutton's contact. For the k-th contact, k3-k4 closes in the
positions that the list gives, and k1-k2 closes in every other one. A contact
of a dict has the one side whose numbers the dict gives.

Each part holds a `Turn`: the positions of the switch and the ones that close
the side. The page reads the symbol of the contact from its `Turn`, and the
words that it prints beside it.
"""

from __future__ import annotations

import json
import keyword
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import permutations

from ferrule.contacts import ends_of
from ferrule.context import where
from ferrule.findings import RecordError
from ferrule.parts import Contact, Decl
from ferrule.quantities import Wrong, shown

# What a file that writes its own type of switch imports from this module.
__all__ = ["WordsText", "contacts_of"]

WordsText = str | list[str] | Mapping[str, str]
"""What a drawing writes for a list of positions: "HAND OFF", ["LOW SPEED", "OFF"] or {"13..14": "HAND"}."""


_BETWEEN = re.compile(r"[\s,;/|]+")


@dataclass(frozen=True)
class Words:
    """The words that an option lists, in order.

    `ends` holds the two printed numbers of the contact that each word
    closes, when a dict gives them. It is empty otherwise.
    """

    words: tuple[str, ...]
    ends: tuple[tuple[str, str], ...] = ()

    def __str__(self) -> str:
        return " ".join(self.words)

    def __repr__(self) -> str:
        return repr(self.written())

    def written(self) -> WordsText:
        """Return the list as a drawing writes it."""
        if self.ends:
            return {"..".join(e): word for e, word in zip(self.ends, self.words, strict=True)}
        # A text can't hold a word with a space or one of the marks that `read_words()` refuses.
        return list(self.words) if any(map(_BETWEEN.search, self.words)) else str(self)


@dataclass(frozen=True)
class Turn:
    """How the lever of a selector switch works one side of a contact.

    `positions` holds the word of each position, from left to right. `closes`
    holds the index of each position that closes the side. `springs` holds
    the index of each position that the lever springs back from. `listed` is
    False for the other side of a contact that `contacts=` lists.
    """

    positions: tuple[str, ...]
    closes: tuple[int, ...]
    springs: tuple[int, ...] = ()
    listed: bool = True

    @property
    def drawn(self) -> int:
        """The index of the position that the page draws: the middle one of three, or the first of two that holds."""
        if len(self.positions) == 3:
            return 1
        return next(i for i in range(len(self.positions)) if i not in self.springs)

    @property
    def symbol(self) -> str:
        """The symbol of the contact: the way that the lever points, and whether the side is drawn closed."""
        way = "" if len(self.positions) == 3 else ("_left", "_right")[self.drawn]
        return f"selector{way}{'_closed' if self.drawn in self.closes else ''}"

    @property
    def marks(self) -> tuple[str, ...]:
        """What the page prints by the lever for each position.

        Three positions print their first letters, such as H, O and A, when
        no two are the same. Any others print their words.
        """
        letters = tuple(word[0] for word in self.positions)
        if len(letters) == 3 and len({letter.casefold() for letter in letters}) == 3:
            return letters
        return self.positions

    @property
    def closing(self) -> tuple[str, ...]:
        """The word of each position that closes the side."""
        return tuple(self.positions[i] for i in self.closes)

    @property
    def opens(self) -> tuple[int, ...]:
        """The index of each position that opens the side."""
        return tuple(i for i in range(len(self.positions)) if i not in self.closes)

    def spring_words(self) -> str:
        """Return the words that say which positions spring back."""
        return f"spring return from {' and '.join(self.positions[i] for i in self.springs)}"


def row_name(word: str) -> str:
    """Return the name that a row writes for *word*: `high_speed` for "HIGH SPEED"."""
    return re.sub(r"[\W_]+", "_", word.lower()).strip("_")


def closes_of(word: str, positions: Sequence[str]) -> tuple[int, ...] | None:
    """Return the index of each of *positions* that *word* joins, in any order, or None when it joins none."""
    names = [row_name(one) for one in positions]
    for count in range(1, len(names) + 1):
        for picked in permutations(range(len(names)), count):
            if "_".join(names[i] for i in picked) == row_name(word):
                return tuple(sorted(picked))
    return None


def read_words(name: str, given: object, example: str, *, numbered: bool) -> Words | Wrong:
    """Return the words that the option *name* lists, or say why they can't be read.

    *example* is a value for the hint. *numbered* says that the option also
    takes a dict from the two numbers of each contact to its word. A tuple is
    wrong, because on a class line it holds the lists that a declaration can
    pick from.
    """
    if isinstance(given, Words):
        return given
    token = f"{name}="
    such = f'such as {name}="{example}"'
    if isinstance(given, Mapping) and numbered:
        return _from_dict(name, given)
    if isinstance(given, str):
        words = given.split()
        if re.search(r"[,;/|]", given):
            # A list can still hold such a mark inside a word, as in ["1/2", "FULL"].
            words = _BETWEEN.split(given.strip(" ,;/|"))
            hint = f'write only spaces between the words: {name}="{" ".join(words)}"'
            return Wrong(f"{name}={shown(given)} has other marks between its words", hint, token)
    elif isinstance(given, list) and all(isinstance(one, str) for one in given):
        words = [" ".join(one.split()) for one in given]
    else:
        hint = f"write the words in one text, {such}"
        return Wrong(f"{name}={shown(given)} is not a list of words", hint, token)
    if not words:
        return Wrong(f"{name}={shown(given)} lists no word", f"write the words, {such}", token)
    blank = next((word for word in words if not row_name(word)), None)
    if blank is not None:
        hint = f"write each word with letters or digits, {such}"
        return Wrong(f"{name}= has {shown(blank)}, which is no word", hint, token)
    return Words(tuple(words))


def _from_dict(name: str, given: Mapping[object, object]) -> Words | Wrong:
    """Return the words of a dict from the two printed numbers of a contact to its position."""
    token = f"{name}="
    example = f'{name}={{"13..14": "HAND"}}'
    if not given:
        return Wrong(
            f"{name}={{}} lists no contact", f"write each contact, such as {example}", token
        )
    words: list[str] = []
    found: list[tuple[str, str]] = []
    for key, value in given.items():
        ends = ends_of(key) if isinstance(key, str) else None
        if ends is None:
            return Wrong(
                f"{name}= has the key {shown(key)}, which is not the two numbers of a contact",
                f"write both numbers with two dots between them, such as {example}",
                token,
            )
        if not isinstance(value, str) or not row_name(value):
            return Wrong(
                f"{name}= gives {'..'.join(ends)} the value {shown(value)}",
                f"write the position that closes the contact, such as {example}",
                token,
            )
        if any(set(ends) == set(other) for other in found):
            return Wrong(
                f"{name}= lists the contact {'..'.join(ends)} twice",
                "give each contact two numbers of its own, or remove one of the entries",
                token,
            )
        words.append(" ".join(value.split()))
        found.append(ends)
    return Words(tuple(words), tuple(found))


def contacts_of(
    kind: type, positions: Words, contacts: Words, spring: Words | None
) -> dict[str, Decl]:
    """Return each side of the contacts of a selector switch by the name that a row writes, for `define()`.

    *kind* is the type of the switch. A row can't use the name of one of its
    attributes for a contact. *positions*, *contacts* and *spring* are its
    options, as `Device.option()` returns them. Sides that the same
    positions close share a name, so each has the place of its contact in
    the list as an index: `hand[1]`. Options that don't fit each other raise
    RecordError, and the build then leaves the switch out, with an
    `option-value` finding. The name of a side that no list gives is no
    mistake there. When a row can't write it, it starts with "pos", as
    `pos_0_ii` does with `positions="I 0 II"`.
    """
    closing = _closing(positions)
    springs = () if spring is None else _springs(positions, spring)
    names = [row_name(word) for word in contacts.words]
    for word, name in zip(contacts.words, names, strict=True):
        if name not in closing:
            raise _no_contact(word, positions, closing)
    if wrong := {name: why for name in names if (why := _unwritable(name, kind))}:
        renamed = {i for name in wrong for i in closing[name]}
        raise _no_name(wrong, renamed, positions, contacts, spring)
    sides: list[tuple[str, int, tuple[str, str], Turn]] = []
    for place, name in enumerate(names, 1):
        turn = Turn(positions.words, closing[name], springs)
        if contacts.ends:
            sides.append((name, place, contacts.ends[place - 1], turn))
            continue
        other = replace(turn, closes=turn.opens, listed=False)
        sides.append((name, place, (f"{place}3", f"{place}4"), turn))
        sides.append((_other_name(other, closing, kind), place, (f"{place}1", f"{place}2"), other))
    times = Counter(name for name, *_ in sides)
    return {
        f"{name}[{place}]" if times[name] > 1 else name: Contact(
            no=ends, symbol=turn.symbol, position=place, turn=turn
        )
        for name, place, ends, turn in sides
    }


def _other_name(turn: Turn, closing: Mapping[str, tuple[int, ...]], kind: type) -> str:
    """Return the name that a row writes for *turn*, a side that no list gives."""
    name = next(name for name, closes in closing.items() if closes == turn.closes)
    while _unwritable(name, kind) or closing.get(name, turn.closes) != turn.closes:
        name = f"pos_{name}"
    return name


def _wrong(message: str, hint: str, token: str) -> RecordError:
    """Return the error of an option that does not fit the others."""
    return RecordError("option-value", where(), message, hint, token=token)


def _closing(positions: Words) -> dict[str, tuple[int, ...]]:
    """Return the positions that close each contact that the switch can have, by the contact's name.

    Raise RecordError when two contacts would have one name, with their words
    in any order.
    """
    token = "positions="
    words = positions.words
    if len(words) not in (2, 3):
        count = f"{len(words)} position{'' if len(words) == 1 else 's'}"
        hint = (
            'write the positions from left to right, such as positions="HAND OFF AUTO"'
            if len(words) == 1
            else "declare a type of your own with a Contact for each contact of the switch"
        )
        raise _wrong(f"positions= has {count}, and ferrule draws a lever with 2 or 3", hint, token)
    names = [row_name(word) for word in words]
    for i, name in enumerate(names):
        if name in names[:i]:
            first = words[names.index(name)]
            again = (
                "twice" if first == words[i] else f"and {words[i]}, which have one name in a row"
            )
            raise _wrong(
                f"positions= has {first} {again}", "give each position its own word", token
            )
    closing: dict[str, tuple[int, ...]] = {}
    seen: dict[str, tuple[int, ...]] = {}
    for count in range(1, len(names)):
        for picked in permutations(range(len(names)), count):
            joined = "_".join(names[i] for i in picked)
            closes = tuple(sorted(picked))
            other = seen.setdefault(joined, closes)
            if other != closes:
                one, two = (" and ".join(words[i] for i in found) for found in (other, closes))
                raise _wrong(
                    f"a row can't tell a contact that closes in {one} from one that closes in "
                    f"{two}, because both are {joined}",
                    "give one of the positions another word",
                    token,
                )
            if picked == closes:
                closing[joined] = closes
    return closing


def _springs(positions: Words, spring: Words) -> tuple[int, ...]:
    """Return the index of each position that *spring* names."""
    token = "spring="
    names = [row_name(word) for word in positions.words]
    for word in spring.words:
        if row_name(word) not in names:
            hint = f"write the position that the lever springs back from: {_or(positions.words)}"
            raise _wrong(f"spring= has {word}, which is not a position of the switch", hint, token)
    found = {names.index(row_name(word)) for word in spring.words}
    if len(found) == len(names):
        raise _wrong(
            "spring= names every position, so the lever stays in none",
            "leave out the position that the lever springs back to",
            token,
        )
    if len(names) == 3 and 1 in found:
        first, middle, last = positions.words
        raise _wrong(
            f"spring= has {middle}, the middle position, where the page draws the lever at rest",
            f"name only a position that the lever springs back to {middle} from: {first} or {last}",
            token,
        )
    return tuple(sorted(found))


def _no_contact(word: str, positions: Words, closing: Mapping[str, tuple[int, ...]]) -> RecordError:
    """Return the error of *word*, which names no contact of a switch with *positions*."""
    token = "contacts="
    names = [row_name(one) for one in positions.words]
    closes = closes_of(word, positions.words)
    if closes is not None and len(closes) == len(names):
        return _wrong(
            f"contacts= has {word}, a contact that is closed in every position",
            "leave it out, and wire past the switch",
            token,
        )
    if closes is not None:
        return _wrong(
            f"contacts= has {word}, and its positions are in another order in positions=",
            f"write {'_'.join(names[i] for i in closes).upper()}",
            token,
        )
    example = "_".join((names[0], names[-1])).upper()
    hint = f"name each contact by the position that closes it: {_or(positions.words)}"
    if example.lower() in closing:
        hint += f". Join two with an underscore, such as {example}"
    return _wrong(f"contacts= has {word}, which is not a position of the switch", hint, token)


def _unwritable(name: str, kind: type) -> str | None:
    """Say why a row can't write *name* after a switch of type *kind*, or return None when it can."""
    if name in dir(kind):
        return f"{kind.__name__} has another use for .{name}"
    if not name.isidentifier() or keyword.iskeyword(name):
        return f"Python can't read .{name} after a dot"
    return None


def _no_name(
    wrong: Mapping[str, str],
    renamed: set[int],
    positions: Words,
    contacts: Words,
    spring: Words | None,
) -> RecordError:
    """Return the error of the contacts that a row can't write, which *wrong* maps to the reason.

    The hint writes each option again, with "POS_" before the word of each
    position in *renamed*.
    """
    words = [f"POS_{w}" if i in renamed else w for i, w in enumerate(positions.words)]

    def again(word: str) -> str:
        closes = closes_of(word, positions.words) or ()
        return "_".join(words[i] for i in closes) if renamed & {*closes} else word

    options = {"positions": positions, "contacts": contacts, "spring": spring}
    code = ", ".join(
        f"{name}={json.dumps(Words((*map(again, given.words),), given.ends).written(), ensure_ascii=False)}"
        for name, given in options.items()
        if given is not None
    )
    name, why = next(iter(wrong.items()))
    word = next(word for word in contacts.words if row_name(word) == name)
    return _wrong(
        f"a row can't name the contact {word}, because {why}",
        f"give each such position another word, such as {code}",
        "contacts=",
    )


def _or(words: Sequence[str]) -> str:
    """Return *words* with commas and a last "or"."""
    return " or ".join(filter(None, (", ".join(words[:-1]), words[-1])))
