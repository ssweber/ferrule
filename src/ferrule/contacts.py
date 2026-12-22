"""The contacts that a device lists: `aux="NO NO NC"` on a contactor, `contacts="DPDT"` on a relay.

A device type names the option that lists its contacts, and the family of
parts that they become, in its `contact_list` (`ContactList`). `read()`
parses the value of that option once, when the device is declared or its
class line runs. A text lists the contacts in physical order, and `read()`
numbers them. A dict maps the two printed numbers of each contact to when
the contact is closed: `{"25..26": "NO"}`. Both give one `Contacts`, and
`parts_of()` makes the parts from it. Each part states its position, so no
later code reads the option again.

The text and the dict differ on one kind of device, a block whose host
prints the position, such as a contact block on a pushbutton. A text gives
its contacts function digits, and the host prints the position in front of
them. A dict gives the numbers that the block itself prints, and nothing
comes in front.

A number is the position of the contact, then its function, as EN 50005
marks it: 3-4 for a NO contact and 1-2 for an NC one. A double throw has its
common on 1, its NC side on 2 and its NO side on 4. A contact that a timer
delays has the digits after these: 7-8 for NO, 5-6 for NC, and 5, 6 and 8
for a double throw.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ferrule.parts import Contact
from ferrule.quantities import Wrong, shown

__all__ = ["ContactList", "Contacts", "ContactsText", "Listed", "ends_of", "parts_of", "read"]

ContactsText = str | Mapping[str, str]
"""What a drawing writes for its contacts: "NO NO NC", or {"25..26": "NO"}."""

Closed = Literal["NO", "NC"]

# The function digits of each side of a contact, by the word that lists the contact.
_THROW: dict[Closed, tuple[str, str]] = {"NO": ("1", "4"), "NC": ("1", "2")}
_SINGLE: dict[str, dict[Closed, tuple[str, str]]] = {
    "NO": {"NO": ("3", "4")},
    "NC": {"NC": ("1", "2")},
}
# The function digits of a timed contact, by the digits of a contact that is not timed.
#
# ABB, "Time relays CT-C, CT-S, CT-D", page 37, "Connection diagrams": a timed changeover
# contact is 15-16/18, and the second one 25-26/28. The two timed NO contacts of the CT-SDS on
# the same page are 17-18 and 17-28. Schneider Electric, "IEC Type Industrial Control Relays",
# class 8501, 04/01, page 8, "Time Delay Auxiliary Contact Blocks": LADT is NC 55-56 and
# NO 67-68, and LADR is NO 57-58 and NC 65-66.
_DELAYED = {"1": "5", "2": "6", "3": "7", "4": "8"}
_THROWS = {"SPDT": 1, "DPDT": 2, "3PDT": 3, "4PDT": 4}
_WORDS = (*_SINGLE, *_THROWS)


@dataclass(frozen=True)
class ContactList:
    """How a device type lists its contacts.

    `option` is the keyword that lists them, such as "contacts". `family` is
    the family of parts that they become, such as "contact". `first` is the
    position of the first contact. It is 5 on a block for the front of a
    contactor, because the contactor's own contacts have the positions
    before it. `delayed` is True for the contacts that a timer moves, which
    have function digits of their own.
    """

    option: str
    family: str
    first: int = 1
    delayed: bool = False


@dataclass(frozen=True)
class Listed:
    """One contact of a list: its position, its two printed numbers, and when it is closed.

    A row names the contact by its position, as in `C1.aux[2]`. The two
    sides of a double throw have one position. `digits` holds the function
    digits of a contact that a text lists on a block whose host prints the
    position in front of them, such as ("3", "4") on a contact block. It is
    None for any other contact, which prints its numbers as they are.
    """

    position: int
    ends: tuple[str, str]
    closed: Closed
    digits: tuple[str, str] | None = None


@dataclass(frozen=True)
class Contacts:
    """The contacts of a device in physical order, with the NO side of a double throw first."""

    listed: tuple[Listed, ...]

    def sides(self) -> dict[int, dict[Closed, Listed]]:
        """Return the sides of the contact at each position."""
        out: dict[int, dict[Closed, Listed]] = {}
        for one in self.listed:
            out.setdefault(one.position, {})[one.closed] = one
        return out

    def __str__(self) -> str:
        """The list as words, such as "NO NO NC" or "DPDT", with no printed numbers."""
        names = {n: word for word, n in _THROWS.items()}
        words: list[str] = []
        throws = 0
        for sides in [*self.sides().values(), {}]:
            if len(sides) == 2:
                throws += 1
                continue
            while throws:
                words.append(names[min(throws, 4)])
                throws -= min(throws, 4)
            words += sides
        return " ".join(words)

    def __repr__(self) -> str:
        """The list as a drawing writes it: the words when they give these numbers, else the dict."""
        text = str(self)
        first = self.listed[0].position
        for hosted, delayed in ((False, False), (True, False), (False, True)):
            if _numbered(text.split(), first, hosted=hosted, delayed=delayed) == self:
                return repr(text)
        return repr({"..".join(one.ends): one.closed for one in self.listed})


def ends_of(text: str) -> tuple[str, str] | None:
    """Return the two ends that a span such as "23..24" names, or None when it is no span."""
    ends = [end.strip() for end in text.split("..")]
    if len(ends) != 2 or not all(ends) or ends[0] == ends[1]:
        return None
    return ends[0], ends[1]


def read(
    name: str, given: object, first: int = 1, *, hosted: bool = False, delayed: bool = False
) -> Contacts | Wrong:
    """Return the contacts that the option *name* lists, or say why they can't be read.

    *first* is the position of the first contact. *hosted* says that the host
    of the device prints the position of each contact that a text lists.
    *delayed* says that a timer moves the contacts.
    """
    if isinstance(given, Contacts):
        return given
    if isinstance(given, Mapping):
        return _from_dict(name, given, first)
    if not isinstance(given, str):
        words = _joined(given)
        fix = f'write {name}="{words}"' if words else _word_hint(name)
        return Wrong(f"{name}={shown(given)} is not a list of contacts", fix, f"{name}=")
    words = given.upper().split()
    wrong = next((word for word in words if word not in _WORDS), None)
    if wrong is not None:
        meant = _meant(given.upper())
        if re.search(r"(?<![A-Z])CO(?![A-Z])", given.upper()):
            hint = "write SPDT for a changeover contact"
            if meant and wrong != "CO":
                hint += f': {name}="{meant}"'
        elif meant:
            hint = f'write {name}="{meant}"'
        else:
            hint = _word_hint(name)
        return Wrong(f"{name}={shown(given)}: {wrong} is not a kind of contact", hint, f"{name}=")
    if not words:
        return _empty(name, given)
    return _numbered(words, first, hosted=hosted, delayed=delayed)


def parts_of(
    contacts: Contacts,
    family: str,
    *,
    indexed: bool,
    until_mounted: bool = False,
    hosted: bool = False,
) -> dict[str, Contact]:
    """Return the parts that *contacts* become, by name: `aux[1]`, `aux[2]`.

    One contact alone has the plain name, unless *indexed*. Each part states
    its position (`Contact.position`). A part of a *hosted* block states no
    position, because its place on the host decides it. It states the digits
    that follow the position instead (`Contact.digits`).
    """
    sides = contacts.sides()
    plain = len(sides) == 1 and not indexed
    return {
        family if plain else f"{family}[{position}]": Contact(
            no=both["NO"].ends if "NO" in both else (),
            nc=both["NC"].ends if "NC" in both else (),
            until_mounted=until_mounted,
            position=None if hosted else position,
            digits={
                end: digit
                for side in both.values()
                for end, digit in zip(side.ends, side.digits or (), strict=False)
            },
        )
        for position, both in sides.items()
    }


def _numbered(words: Sequence[str], first: int, *, hosted: bool, delayed: bool = False) -> Contacts:
    """Return the contacts that *words* list, numbered from the position *first*.

    A *delayed* contact has the function digits of a timed contact.

    The host of a *hosted* block prints the position. So a lone contact of
    the block has its function digits alone, such as 3-4.
    """
    kinds: list[dict[Closed, tuple[str, str]]] = []
    for word in words:
        kinds += [_THROW] * _THROWS[word] if word in _THROWS else [_SINGLE[word]]
    if delayed:
        kinds = [
            {closed: (_DELAYED[a], _DELAYED[b]) for closed, (a, b) in sides.items()}
            for sides in kinds
        ]
    bare = hosted and len(kinds) == 1
    return Contacts(
        tuple(
            Listed(
                position=place,
                ends=(a, b) if bare else (f"{place}{a}", f"{place}{b}"),
                closed=closed,
                digits=(a, b) if hosted else None,
            )
            for place, sides in enumerate(kinds, first)
            for closed, (a, b) in sides.items()
        )
    )


def _from_dict(name: str, given: Mapping[object, object], first: int) -> Contacts | Wrong:
    """Return the contacts of a dict from the two printed numbers of a contact to "NO" or "NC".

    The first contact has the position *first*. A NO and an NC that share
    one number are the two sides of a double throw.
    """
    token = f"{name}="
    if not given:
        return _empty(name, given)
    found: list[tuple[tuple[str, str], Closed]] = []
    for key, value in given.items():
        ends = ends_of(key) if isinstance(key, str) else None
        if ends is None:
            return Wrong(
                f"{name}= has the key {shown(key)}, which is not the two numbers of a contact",
                f'write both numbers with two dots between them, such as {name}={{"25..26": "NO"}}',
                token,
            )
        word = value.strip().upper() if isinstance(value, str) else value
        if word not in ("NO", "NC"):
            hint = 'write "NO" or "NC"'
            if word == "CO" or word in _THROWS:
                hint = (
                    "write each side of a changeover contact on its own, such as "
                    f'{name}={{"11..14": "NO", "11..12": "NC"}}'
                )
            return Wrong(f"{name}= gives {'..'.join(ends)} the value {shown(value)}", hint, token)
        found.append((ends, "NO" if word == "NO" else "NC"))
    places: list[int] = []
    for ends, closed in found:
        # The contacts before this one that share a number with it.
        near = [i for i in range(len(places)) if set(found[i][0]) & set(ends)]
        if not near:
            places.append(max(places, default=first - 1) + 1)
            continue
        other, other_closed = found[near[0]]
        shared = [end for end in ends if end in other]
        full = places.count(places[near[0]]) > 1
        if len(near) > 1 or len(shared) > 1 or closed == other_closed or full:
            texts = " and ".join("..".join(found[i][0]) for i in near)
            return Wrong(
                f"{name}= puts {' and '.join(shared)} in {texts} and in {'..'.join(ends)}",
                "give each contact two numbers of its own. Only one NO and one NC can share a "
                "number, and they are then one changeover contact",
                token,
            )
        places.append(places[near[0]])
    listed = [Listed(p, ends, closed) for p, (ends, closed) in zip(places, found, strict=True)]
    return Contacts(tuple(sorted(listed, key=lambda one: (one.position, one.closed == "NC"))))


def _empty(name: str, given: object) -> Wrong:
    return Wrong(f"{name}={shown(given)} lists no contact", _word_hint(name), f"{name}=")


def _word_hint(name: str) -> str:
    listed = f"{', '.join(_WORDS[:-1])} or {_WORDS[-1]}"
    return f'write each contact as {listed}, in physical order, such as {name}="NO NO NC"'


def _joined(given: object) -> str:
    """Return the words of a list or a tuple such as ("NO", "NC") as one text, or "" for any other value."""
    if not isinstance(given, list | tuple) or not all(isinstance(one, str) for one in given):
        return ""
    words = " ".join(given).upper().split()
    return " ".join(words) if all(word in _WORDS for word in words) else ""


# A word with the count that may stand in front of it, as catalogs write "2 NO + 1 NC".
_COUNTED = rf"([1-9]?)\s*({'|'.join((*_THROWS, *_SINGLE, 'CO'))})"


def _meant(text: str) -> str:
    """Return the words that *text* writes in another form, or "" when it can't be read.

    The other forms are commas, as in "NO,NC", and counts, as in "1NO1NC",
    "2 NO 1 NC" or "2CO".
    """
    if not re.fullmatch(rf"(?:[\s,;+/&]*{_COUNTED})+[\s,;+/&]*", text):
        return ""
    words = [
        "SPDT" if word == "CO" else word
        for count, word in re.findall(_COUNTED, text)
        for _ in range(int(count or 1))
    ]
    return str(_numbered(words, 1, hosted=False))
