"""The type of each fact that the body of a device type can state, such as `takes` or `moves`.

`Device` states what each fact means. `wrong_fact()` checks the types once,
when the class statement runs. The code after it reads each fact and checks
no type again. Only the facts that a device reads from itself are checked
again on each device. A property can give them, and `define()` can set
`terminals` there.
"""

from __future__ import annotations

import inspect
import types
from collections.abc import Callable, Iterable, Mapping
from typing import Any, NamedTuple

from ferrule.contacts import ContactList
from ferrule.parts import Pin
from ferrule.quantities import Wrong, shown


def named_dict(value: object, right: Callable[[Any], bool] = lambda each: True) -> bool:
    """Say whether *value* is a dict from names to values that each pass *right*."""
    return isinstance(value, Mapping) and all(
        _name(key) and right(each) for key, each in value.items()
    )


def _name(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _listed(value: object, right: Callable[[Any], bool] = _name) -> bool:
    """Say whether *value* is a tuple or a list of values that each pass *right*.

    A text is neither. Python would read each of its letters as a name.
    """
    return isinstance(value, tuple | list) and all(map(right, value))


def _contact_lists(value: object) -> bool:
    each = value if isinstance(value, tuple) else (value,)
    return value is None or all(
        isinstance(one, ContactList) and _name(one.option) and _name(one.family) for one in each
    )


def _channels(value: object) -> bool:
    if value == ():
        return True
    several = isinstance(value, tuple) and len(value) > 1
    return several and all(each and named_dict(each, _name) for each in value)


class _Fact(NamedTuple):
    """The test for a right value, what a right value is in words, and an example.

    `hint` is the whole hint, for a fact that needs other words.
    """

    right: Callable[[Any], bool]
    what: str
    example: str = ""
    hint: str = ""


CHANNELS = 'channels = ({"s12": "s11"}, {"s22": "s21"})'
"""The example in a hint about `channels`."""
LABELS = 'labels = {"13": "1", "14": "2"}'
"""The example in a hint about `labels`."""

_FACTS = {
    # `Device` reads each entry of `takes` itself, because the right ones depend on the keyword.
    "takes": _Fact(
        named_dict,
        "a dict from each keyword to the parts that it describes",
        'takes = {"va": ("draw", "coil")}',
    ),
    "moves": _Fact(
        lambda v: named_dict(v, _listed),
        "a dict from each part that moves others to a tuple of those parts",
        'moves = {"coil": ("poles", "aux")}',
    ),
    "terminals": _Fact(
        lambda v: _listed(v, lambda t: isinstance(t, Pin) or _name(t)),
        "a tuple of pin names",
        'terminals = ("A1", "A2")',
    ),
    "links": _Fact(
        lambda v: _listed(v, _listed),
        "a tuple with a tuple of pin names for each row of pins",
        'links = (("1", "2"), ("3", "4"))',
    ),
    "labels": _Fact(
        lambda v: v is None or named_dict(v, _name),
        "a dict from each pin, by its name in the type, to the label that the part prints",
        LABELS,
    ),
    "contact_list": _Fact(
        _contact_lists,
        "a ContactList or a tuple of them",
        'contact_list = ContactList("aux", family="aux")',
    ),
    "word_lists": _Fact(
        lambda v: named_dict(v, _name),
        "a dict from each option that lists words to an example of it",
        'word_lists = {"positions": "HAND OFF AUTO"}',
    ),
    "channels": _Fact(
        _channels,
        "a tuple with a dict for each of two or more channels, from each input to its test output",
        CHANNELS,
    ),
    "drawn_as": _Fact(
        lambda v: v in (None, "block"),
        "a way to draw a device",
        hint='write drawn_as = "block", or leave it out',
    ),
    "define": _Fact(
        callable,
        "a method that returns the parts",
        'def define(self): return {**super().define(), "lamp": Load("X1", "X2")}',
    ),
    "sides": _Fact(
        callable,
        "a method that returns a Faces",
        'def sides(self): return Faces(west="1 2 3")',
    ),
    "check": _Fact(
        lambda v: v is None or isinstance(v, staticmethod | classmethod),
        "a static method",
        hint="put @staticmethod on the line above def check(view)",
    ),
}
# The facts that a device reads from itself, so a descriptor such as a property can give them.
_ON_DEVICE = ("terminals", "define", "sides")


def _blamed(value: object, right: Callable[[Any], bool]) -> object:
    """Return the first entry of *value* that is wrong by itself, or else *value*."""
    if isinstance(value, Mapping) and right({}):
        return next(({k: v} for k, v in value.items() if not right({k: v})), value)
    if isinstance(value, tuple | list) and right(()):
        # Two copies of the entry, because `channels` has two entries or more.
        return next(((one,) for one in value if not right((one, one))), value)
    return value


def wrong_fact(cls: type, flags: Iterable[str]) -> tuple[str, Wrong] | None:
    """Return the first fact of *cls* whose value has a wrong type, and what is wrong with it.

    *flags* are the facts that are True or False. Return None when every
    fact is right.
    """
    for name in _FACTS:
        made = inspect.getattr_static(cls, name)
        if name in _ON_DEVICE and _is_descriptor(made):
            continue
        if wrong := wrong_value(name, made if name == "check" else getattr(cls, name)):
            return name, wrong
    for flag in flags:
        value = getattr(cls, flag)
        if not isinstance(value, bool):
            hint = f"write True or False, such as {flag} = True"
            return flag, Wrong(f"{shown(value)} is not True or False", hint)
    return None


def _is_descriptor(value: object) -> bool:
    """Say whether *value*, from a class body, gives a device something else than itself.

    A property and a class method do. A plain function doesn't count.
    """
    return hasattr(type(value), "__get__") and not isinstance(value, types.FunctionType)


def wrong_value(name: str, value: object) -> Wrong | None:
    """Return what is wrong with *value* as the fact *name*, or None when its type is right."""
    fact = _FACTS[name]
    if fact.right(value):
        return None
    stated = name if callable(value) else shown(_blamed(value, fact.right))
    hint = fact.hint or f"write {fact.what}, such as {fact.example}"
    return Wrong(f"{stated} is not {fact.what}", hint)
