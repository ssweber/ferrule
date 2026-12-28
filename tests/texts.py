"""Print the ids in a value, so that a test compares the value with literals as written.

The built project holds point and wire ids (`ferrule.ids`), and an id never
equals its text. `printed(value)` returns *value* with each id as its text.
It goes through tuples, lists, sets, frozensets and dicts, the keys of a
dict included, and returns any other value as it is.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.ids import NodeId, WireId


def printed(value: Any) -> Any:
    """Return *value* with each id in it as its text."""
    if isinstance(value, NodeId | WireId):
        return str(value)
    if isinstance(value, list | tuple | set | frozenset):
        return type(value)(printed(each) for each in value)
    if isinstance(value, dict):
        return {printed(key): printed(each) for key, each in value.items()}
    return value


def wire_id_of(built: BuiltProject, text: str) -> WireId:
    """Return the id of the wire of *built* whose id prints as *text*."""
    return next(wire.id for wire in built.wires if str(wire.id) == text)


def without_ratings(findings: Iterable[Finding]) -> list[Finding]:
    """Return *findings* without the `rating-missing` and `coil-inrush` notes.

    A test about something else draws its parts with no rating, and the build
    notes what each one needs. `tests/test_unrated.py` tests those notes, and
    `tests/test_inrush.py` the note on the coils of a transformer.
    """
    return [each for each in findings if each.code not in ("rating-missing", "coil-inrush")]


def without_apart(findings: Iterable[Finding]) -> list[Finding]:
    """Return *findings* without the `supplies-apart` warnings.

    Some drawings put a load between rails of two supplies, so that a test
    can tell the rails apart. In `panel()` of `tests/test_ret.py`, N2 is the
    0 V of another supply than P. `tests/test_two_sides.py` tests the warning
    about that mistake.
    """
    return [each for each in findings if each.code != "supplies-apart"]
