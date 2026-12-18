"""The field connection list: each connection that leaves a location, such as a panel, for another."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ferrule.built import BuiltProject, BuiltWire
from ferrule.ends import Ends, end_order, other_end
from ferrule.ids import CoreId, NodeId
from ferrule.project import name_order
from ferrule.tables import csv_text

COLUMNS = (
    "Location",
    "End",
    "Wire",
    "Cable",
    "Far end",
    "Far location",
    "Device",
    "Description",
)

Row = tuple[str, str, str, str, str, str, str, str]


def field_list(built: BuiltProject) -> list[Row]:
    """Return a row for each end of each connection of *built* that can leave its location.

    A connection is a wire, or a run of wires through cable cores, such as
    TB9:1 to CBL3:BK and CBL3:BK to PRS1:BK. Its ends are the two ends of
    the run that are not cores. A pre-made cable that runs from one end to
    another with no wire is a connection too, such as a ZIPLink cable from
    PLC1:X1 to ZL1:12 (`_spans()`). `Ends.location()` says where an end is.

    A connection between two locations has two rows, one under the
    location of each end, so that the list of one location holds every
    connection that leaves it. A rail that a `Location` block declares is
    in that location, as a device is. A connection to a rail with no
    location, such as an incoming line declared outside every block, has
    one row, under the location of its other end, with the Far location
    empty. The list does not guess where such a rail is, so it lists every
    connection to it, even one that stays in its location.

    A row holds the location, the end there, the wire's number, the cores
    of the run from the near end on, the other end and its location. When
    an end is a pin of a pre-made cable, such as the lead of a cordset, the
    Cable column lists that pin too (decisions #227). The row's last two
    cells hold the devices in that other location that the other end
    reaches through terminals, cores and pre-made cables
    (`Ends.beyond()`), and their descriptions. A supply's name, such as 24vdc, reaches its supply. A
    device that the connection reaches only through a terminal and back
    out of that location is not listed. The rows come in the order of the
    locations' names, then of the ends, the far ends, the cores and the
    numbers.
    """
    ends = Ends(built)
    rows: list[Row] = []
    for run in _runs(ends):
        here, there = ends.location(run.near), ends.location(run.far)
        if here is None or here == there:
            continue
        reached = [p for p in ends.beyond(run.far, run.into) if ends.location(p) == there]
        device, description = ends.described(reached)
        number = run.leaves.number or run.into.number or ""
        # A lead of a pre-made cable at either end, such as a cordset's, is in the cable too.
        cable = [run.near] if run.near in ends.leads else []
        cable += [*run.cores, *([run.far] if run.far in ends.leads else [])]
        cores = ", ".join(str(core) for core in cable)
        rows.append(
            (here, str(run.near), number, cores, str(run.far), there or "", device, description)
        )
    rows += _spans(ends)
    return sorted(
        rows,
        key=lambda r: (name_order(r[0]), name_order(r[1]), name_order(r[4]), r[3], r[2]),
    )


def _spans(ends: Ends) -> list[Row]:
    """Return a row for each end of each pre-made cable span that leaves its location.

    A span runs from an end through the pins of a pre-made cable to
    another end, with no wire, such as PLC1:X1 through ZL1:P1-2 to ZL1:12
    (`Ends.spans()`). Its Cable column lists those pins. A span with no
    wire on either end carries nothing, so the list leaves it out.
    """
    rows: list[Row] = []
    for near in sorted(ends.ties, key=end_order):
        here = ends.location(near)
        if near in ends.leads or here is None:
            continue
        for via, far in ends.spans(near):
            there = ends.location(far)
            on = [w for end in (near, far) for w in ends.wires_at(end) if w.kind != "bar"]
            if here == there or not on:
                continue
            reached = [p for p in ends.beyond(far, None) if ends.location(p) == there]
            device, description = ends.described(reached)
            number = next((w.number for w in on if w.number), "")
            cable = ", ".join(str(pin) for pin in via)
            rows.append(
                (here, str(near), number, cable, str(far), there or "", device, description)
            )
    return rows


@dataclass(frozen=True)
class _Run:
    """A run of wires from one end through cable cores to another end.

    `leaves` is the wire that leaves the near end, and `into` the wire that
    reaches the far end. They are one wire when the run has no core.
    `cores` lists the cores on the way, from the near end on.
    """

    near: NodeId
    leaves: BuiltWire
    cores: tuple[NodeId, ...]
    far: NodeId
    into: BuiltWire


def _runs(ends: Ends) -> Iterator[_Run]:
    """Yield each run from each end that is not a core, so each run once from each of its ends."""
    for wire in ends.built.wires:
        if wire.kind == "bar":
            continue
        for near in dict.fromkeys((wire.start, wire.end)):
            if not isinstance(near, CoreId):
                yield from _walk(ends, near, wire)


def _walk(ends: Ends, near: NodeId, wire: BuiltWire) -> Iterator[_Run]:
    """Yield each run that starts at the end *near* of *wire*, through any number of cores."""
    todo: list[tuple[NodeId, BuiltWire, tuple[NodeId, ...]]] = [(other_end(wire, near), wire, ())]
    seen: set[NodeId] = set()
    while todo:
        here, came, cores = todo.pop()
        if not isinstance(here, CoreId):
            yield _Run(near, wire, cores, here, came)
            continue
        if here in seen:
            continue
        seen.add(here)
        todo += [
            (other_end(w, here), w, (*cores, here))
            for w in ends.wires_at(here)
            if w.id != came.id and w.kind != "bar"
        ]


def field_list_csv(built: BuiltProject) -> str:
    """Return the field connection list of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, field_list(built))
