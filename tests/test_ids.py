"""Check the typed ids of points, wires and their ends (`ferrule.ids`, decisions #208)."""

from __future__ import annotations

import copy
import pickle
from collections.abc import Callable
from dataclasses import replace

import pytest

from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    PinId,
    RailId,
    StripId,
    SupplyId,
    TerminalId,
    WireId,
    pin_key,
)

PRINTED: list[tuple[NodeId | WireId, str]] = [
    (PinId("R1", "A1"), "R1:A1"),
    (PinId("M1", "53"), "M1:53"),
    (TerminalId("TB4", "9"), "TB4:9"),
    (BankId("TB2", "P"), "TB2:P"),
    (CoreId("CBL3", "BN"), "CBL3:BN"),
    (StripId("TB4"), "TB4"),
    (RailId("L1"), "L1"),
    (SupplyId("24vdc"), "24vdc"),
    (WireId(PinId("R1", "A1"), RailId("L1")), "R1:A1>L1"),
    (WireId(PinId("R1", "A1"), RailId("L1"), nth=2), "R1:A1>L1#2"),
    (WireId(TerminalId("TB2", "1"), TerminalId("TB2", "2"), bar=True), "TB2:1>TB2:2#bar"),
]


@pytest.mark.parametrize(("made", "text"), PRINTED, ids=[text for _, text in PRINTED])
def test_an_id_prints_the_text_of_the_wire_list(made: NodeId | WireId, text: str) -> None:
    assert str(made) == text
    assert f"{made}" == text


# Each pair prints the same text, and names two different things.
ALIKE: list[tuple[NodeId, NodeId]] = [
    (PinId("R1", "A1"), RailId("R1:A1")),
    (PinId("R1", "A1"), TerminalId("R1", "A1")),
    (TerminalId("TB2", "P"), BankId("TB2", "P")),
    (CoreId("CBL1", "1"), TerminalId("CBL1", "1")),
    (StripId("TB4"), RailId("TB4")),
    (RailId("24vdc"), SupplyId("24vdc")),
    (PinId("A:B", "C"), PinId("A", "B:C")),
]


@pytest.mark.parametrize(("a", "b"), ALIKE, ids=[repr(pair) for pair in ALIKE])
def test_two_ids_that_print_alike_are_two_keys(a: NodeId, b: NodeId) -> None:
    assert str(a) == str(b)
    assert a != b
    assert len({a: 1, b: 2}) == 2
    # They sort in one order, whichever comes first.
    assert sorted([a, b]) == sorted([b, a])


def test_equal_fields_of_one_class_are_one_id() -> None:
    assert PinId("R1", "A1") == PinId("R1", "A1")
    assert hash(PinId("R1", "A1")) == hash(PinId("R1", "A1"))
    assert len({RailId("L1"), RailId("L1")}) == 1


@pytest.mark.parametrize(
    "remade",
    [
        lambda wire: replace(wire, bar=False),
        copy.copy,
        copy.deepcopy,
        lambda wire: pickle.loads(pickle.dumps(wire)),
    ],
    ids=["replace", "copy", "deepcopy", "pickle"],
)
def test_an_id_made_again_stores_the_hash_and_the_text_of_its_fields(
    remade: Callable[[WireId], WireId],
) -> None:
    # Each id stores its hash and its text when it is made. An id that a copy or a pickle makes
    # without `__post_init__` would hold none, and raise AttributeError when it is hashed.
    wire = WireId(PinId("R1", "A1"), BankId("TB2", "P"), bar=True)
    found = remade(wire)
    fresh = WireId(PinId("R1", "A1"), BankId("TB2", "P"), bar=found.bar)
    assert found == fresh
    assert hash(found) == hash(fresh)
    assert str(found) == str(fresh)
    assert hash(found.start) == hash(PinId("R1", "A1"))


def test_ids_sort_as_their_texts() -> None:
    made: list[NodeId] = [
        RailId("L1"),
        PinId("R10", "A1"),
        SupplyId("24vdc"),
        TerminalId("TB4", "9"),
        PinId("R1", "A2"),
        StripId("TB4"),
        CoreId("CBL3", "BN"),
        BankId("TB2", "P"),
        PinId("R1", "A1"),
    ]
    assert [str(i) for i in sorted(made)] == sorted(str(i) for i in made)
    assert max(made) == TerminalId("TB4", "9")
    assert min(made) == SupplyId("24vdc")


def test_ids_with_one_text_sort_by_their_class() -> None:
    made: list[NodeId] = [
        SupplyId("R1:A1"),
        RailId("R1:A1"),
        CoreId("R1", "A1"),
        BankId("R1", "A1"),
        TerminalId("R1", "A1"),
        PinId("R1", "A1"),
    ]
    assert sorted(made) == made[::-1]


def test_wire_ids_with_one_text_sort_by_their_ends() -> None:
    pin = WireId(PinId("R1", "A1"), RailId("L1"))
    rail = WireId(RailId("R1:A1"), RailId("L1"))
    assert str(pin) == str(rail)
    assert pin != rail
    assert sorted([rail, pin]) == [pin, rail]


def test_an_id_does_not_equal_its_text() -> None:
    assert PinId("R1", "A1") != "R1:A1"
    with pytest.raises(TypeError):
        _ = PinId("R1", "A1") < "R1:A2"  # ty: ignore[unsupported-operator]


@pytest.mark.parametrize(
    ("key", "parsed"),
    [
        ("LS1:2", PinId("LS1", "2")),
        ("M1:53", PinId("M1", "53")),
        ("A:B:C", PinId("A:B", "C")),
        ("TB4", None),
        ("", None),
    ],
)
def test_a_lock_key_names_a_tag_and_the_pin_after_its_last_colon(
    key: str, parsed: PinId | None
) -> None:
    assert pin_key(key) == parsed
    assert parsed is None or str(parsed) == key
