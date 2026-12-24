"""Say in a finding where the pages of a sheet do not match the wiring.

`mismatches(built, sheet, pages)` runs the check of `ferrule.grid.nets` on
the final pages of one sheet. It returns one `page-mismatch` warning when
the check finds a fault, and the warning lists the faults. ferrule drew the
sheet wrong, and no change to the drawing file is known to fix it. So the
warning says that the wire list is right. It asks the user to check the
sheet by hand and to report the drawing. When a wire is on the wrong side
of a loop, the warning says where else to name the sensor.

The warning names the sheet and lists its pages. One missing line can leave
faults on several pages, and the faults do not say which page misses the
line. So the warning never says that one page is wrong. For the same reason
it leaves out no fault because of another one, except the pins of a part
that it names as not drawn.

Some wires are known to be on no page yet: the jumpers that a device type
fits, and some of the wires that only a `.pin()` asks for.
They go in a `wire-not-drawn` info. It is no warning, because `--strict`
would then fail a drawing that the user can't change (issue #229).

The page draws no ground wire that a `.pin()` puts on a pin of a supply,
as `.pin("X2", PE)` on a transformer does. The user can write the wire as a
row, which the page draws. So the wire gets an `earth-not-drawn` warning
that gives the row.

Some kinds of fault are left out (`_told`). Only the tests read them until
issue #304 is done.

A build with an error gets none of them. Its wire list is not final until the
error is fixed, so a finding could not say that it is right.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from ferrule.built import (
    BuiltPartRef,
    BuiltProject,
    BuiltSheet,
    BuiltWire,
    odd_returns,
    row_refs,
    source_pins,
    windows_of,
)
from ferrule.findings import Finding, Where, finding
from ferrule.grid.cells import Grid
from ferrule.grid.nets import Fault, check_pages
from ferrule.ids import NodeId, PinId, RailId, WireId

# How many faults a warning lists before it counts the others. One missing name can leave every
# wire of its rail undrawn.
_LISTED = 4
# How many pins a clause names before it counts the others. A line can join every row of a page.
_NAMED = 3


def mismatches(built: BuiltProject, sheet: BuiltSheet, pages: Sequence[Grid]) -> list[Finding]:
    """Return the findings of *sheet* when its *pages* do not match the wires of *built*.

    The list has at most one `page-mismatch` warning, one `earth-not-drawn`
    warning for each ground wire of a supply that the pages leave out
    (`_ground_wires`), and one info for the wires that ferrule does not draw
    yet (`_not_drawn_yet`). *pages* holds the final pages of the sheet, in
    order. The list is empty when *built* has an error.
    """
    if any(f.level == "error" for f in built.findings):
        return []
    faults = [fault for fault in check_pages(pages, built, sheet) if _told(fault)]
    if not faults:
        return []
    known = _not_drawn_yet(built, pages)
    grounds = _ground_wires(built)
    left = {fault.wire for fault in faults if fault.wire in known}
    grounded = {fault.wire for fault in faults if fault.wire in grounds}
    wrong = [fault for fault in faults if fault.wire not in left | grounded]
    found = [_warning(wrong, built, sheet, pages)] if wrong else []
    found += [
        finding(
            "earth-not-drawn",
            Where(wire.file, wire.line),
            problem=f"{_sheet(pages)} does not draw {_wire(wire)}",
            hint=row_hint(*grounds[wire.id]),
            level="warning",
        )
        for wire in built.wires
        if wire.id in grounded
    ]
    if left:
        found.append(_info([wire for wire in built.wires if wire.id in left], pages))
    return found


def _told(fault: Fault) -> bool:
    """Say whether the user is told of *fault*.

    An "unlisted" fault is mostly on a page that is right, because several
    ports share a lead and only one lists its wire. On some pages it marks a
    symbol of a bank in place of a terminal (issues #245 and #298).

    Two rows can bring different wires to one terminal and each draw it. How
    such a page should look is an open question of issue #304.

    A "strayed" fault is a line at the wrong terminal of the right jumper bar,
    and a "barless" fault is a line along a bar that passes terminals that the
    sheet does not draw. ferrule still draws some pages with them (issue #298),
    and the user can't change that. The last step of issue #304 ends this
    exception.
    """
    if fault.kind in ("unlisted", "strayed", "barless"):
        return False
    return fault.kind != "twice" or fault.wire is not None


def _warning(
    faults: list[Fault], built: BuiltProject, sheet: BuiltSheet, pages: Sequence[Grid]
) -> Finding:
    """Return the warning for *sheet*, whose *pages* have *faults*."""
    words = _Words(built)
    parts = {end for fault in faults if fault.part is not None for end in fault.ends}
    # A part that is not drawn takes its pins with it, and the clause of the part says so.
    told = [f for f in faults if not (_is_pin(f) and f.ends[0] in parts)]
    told.sort(key=_rank)
    said = list(dict.fromkeys(words.say(fault) for fault in told))
    if len(said) > _LISTED:
        said[_LISTED:] = [f"{len(said) - _LISTED} more"]
    hint = (
        "ferrule drew the sheet wrong. The wire list and the Jumper column of the terminal"
        " list are right. Check the sheet against them by hand. Please report the fault with"
        " the drawing file at https://github.com/ssweber/ferrule/issues"
    )
    windows = {(window.device, window.part) for _, window in windows_of(sheet)}
    if all(fault.kind == "misplaced" or fault.part in windows for fault in told):
        hint = (
            "the wire list is right. Name the sensor in each row, and in each branch of an Or, whose"
            " wire passes through it, and not once before them"
        )
    return finding(
        "page-mismatch",
        _where(told[0], sheet, pages, words.wires),
        problem=f"{_sheet(pages)} does not match the wiring: {'; '.join(said)}",
        hint=hint,
        level="warning",
    )


def _info(wires: Sequence[BuiltWire], pages: Sequence[Grid]) -> Finding:
    """Return the info for the sheet of *pages*, which leave out *wires*."""
    return finding(
        "wire-not-drawn",
        Where(wires[0].file, wires[0].line),
        problem=f"{_sheet(pages)} does not draw {'; '.join(_wire(wire) for wire in wires)}",
        hint=(
            "the wire list has every wire. ferrule does not yet draw the jumpers that a device"
            " type fits, or some of the wires that only a .pin() asks for"
        ),
        level="info",
    )


def _sheet(pages: Sequence[Grid]) -> str:
    """Return the number and the title of the sheet of *pages*, and its pages when it has several."""
    first, last = pages[0], pages[-1]
    many = f" (pages {first.label} to {last.label})" if len(pages) > 1 else ""
    return f'sheet {first.label} "{first.title}"{many}'


def _where(
    fault: Fault, sheet: BuiltSheet, pages: Sequence[Grid], wires: dict[WireId, BuiltWire]
) -> Where:
    """Return the line of the row of *fault*, or the line of *sheet* when the row is not known.

    The row comes from the wire of the fault, and else from the `Range` of its
    track. A wire outside the loop of a sensor gives the row that names the
    sensor.
    """
    if fault.kind == "misplaced":
        for row, window in windows_of(sheet):
            if fault.wire in window.wires:
                return Where(row.file, row.line)
    wire = wires.get(fault.wire) if fault.wire is not None else None
    if wire is not None and wire.sheet == sheet.number:
        return Where(wire.file, wire.line)
    for page in pages:
        if fault.where is not None and fault.page == page.label:
            rows = [r for r in page.ranges if r.track <= fault.where[0] < r.stop]
            if rows:
                row = max(rows, key=lambda r: r.depth)
                return Where(row.file, row.line)
    return Where(sheet.file, sheet.line)


def _is_pin(fault: Fault) -> bool:
    """Say whether *fault* is a pin that no page draws."""
    return fault.kind == "undrawn" and len(fault.ends) == 1 and fault.text == str(fault.ends[0])


def _rank(fault: Fault) -> int:
    """Return the place of *fault* in the warning. The faults that help the reader most come first.

    1. A symbol, a pin or a name that is not drawn.
    2. A wire or another line that is not drawn.
    3. A line that joins what the build does not, a terminal that no wire of the sheet ends at,
       or a wire on the wrong side of the loop of a sensor.
    4. The other faults, except the next ones.
    5. A line that ends in the air. It mostly stands beside a missing line.
    """
    if fault.kind == "undrawn":
        line = fault.wire is not None or (fault.part is None and len(fault.ends) == 2)
        return 2 if line else 1
    third = ("short", "false", "misjoined", "misplaced", "unplaced")
    return 3 if fault.kind in third else 5 if fault.kind == "loose" else 4


class _Words:
    """Writes a fault with the names that the drawing file gives to pins and points."""

    def __init__(self, built: BuiltProject) -> None:
        self.wires = {wire.id: wire for wire in built.wires}
        self.points = {point.id: point for point in built.points}
        self.lone = {device.tag for device in built.devices if len(device.parts) == 1}

    def name(self, end: NodeId) -> str:
        """Return the rail or the `as` name of the point *end*, or the text of any other id."""
        point = self.points.get(end)
        if point is None:
            return str(end)
        if point.origin == "rail" and point.name:
            return point.name
        return point.as_names[0] if point.as_names else str(end)

    def say(self, fault: Fault) -> str:
        """Return *fault* as a clause, such as "R1:A1 is not drawn"."""
        ends = fault.ends
        at = f" at {self.name(ends[0])}" if ends else ""
        match fault.kind:
            case "undrawn" if fault.wire is not None:
                return f"{_wire(self.wires[fault.wire])} is not drawn from end to end"
            case "undrawn" if fault.part is not None and ", drawn " in fault.text:
                return f"{self._undrawn(fault)} is not drawn in every place where a row names it"
            case "undrawn" if ends and fault.text.startswith(f"{ends[0]}, the end of "):
                return f"{ends[0]} is not drawn"
            case "undrawn":
                return f"{self._undrawn(fault)} is not drawn"
            case "short":
                return f"one line joins {_some(map(self.name, ends))}, which are not connected"
            case "false" if len(ends) > 1:
                return f"the line that joins {_some(map(self.name, ends))} runs to no other pin"
            case "false" if ends:
                return f"the line{at} runs to no other pin"
            case "false":
                return "a line runs to no pin"
            case "misnamed":
                return f"the line{at} is drawn for the wrong wire, or for none"
            case "unplaced":
                return f"{ends[0]} is drawn as a terminal, but no wire of this sheet ends at it"
            case "twice" if fault.wire is not None:
                return f"{ends[0]} is drawn more than once for {_wire(self.wires[fault.wire])}"
            case "misjoined":
                return f"the line to {ends[0]} does not run to that pin alone"
            case "misplaced" if fault.wire is not None:
                return f"{_wire(self.wires[fault.wire])} is drawn {fault.text}"
            case "join":
                return "four lines meet in one place"
            case "continued":
                of = f" of {self.name(ends[0])}" if ends else ""
                return f"the line{of} does not go on at the page break"
            case "collision":
                return "two lines or symbols stand in one place"
            case "loose" if fault.text.endswith(", which ends in the air"):
                return f"no line leads on from {ends[0]}"
            case "loose" if fault.text.startswith("the line to the name "):
                return (
                    f"no line leads to the name {fault.text.removeprefix('the line to the name ')}"
                )
            case _:
                return f"a line{at} ends in the air"

    def _undrawn(self, fault: Fault) -> str:
        """Return the pin, the name, the symbol or the line of *fault*, which is no wire."""
        ends = fault.ends
        if fault.part is not None and fault.part[0] in self.lone:
            return fault.part[0]
        if fault.part is not None:
            return fault.text.partition(", drawn ")[0]
        if fault.text.startswith("the name that ") and len(ends) == 2:
            return f"the line from {ends[0]} to {self.name(ends[1])}"
        if ends and fault.text == f"the arrow of {ends[0]}":
            point = self.points.get(ends[0])
            names = point.as_names if point is not None else ()
            # The arrow is of an `as` name, and the point can be on a rail too.
            return f"the arrow of {names[0] if len(names) == 1 else self.name(ends[0])}"
        return fault.text


def _some(names: Iterable[str]) -> str:
    """Return the first `_NAMED` of *names*, joined by "and", and the count of the others."""
    said = list(dict.fromkeys(names))
    if len(said) > _NAMED + 1:
        said[_NAMED:] = [f"{len(said) - _NAMED} others"]
    return " and ".join(said) if len(said) < 3 else f"{', '.join(said[:-1])} and {said[-1]}"


def _wire(wire: BuiltWire) -> str:
    """Return what *wire* is and its two ends, such as "the jumper from CB1:1 to CB1:3".

    The ends are those that the wire list gives. The line of a chained wire
    can start at another pin (`BuiltWire.drawn`).
    """
    return f"the {wire.kind} from {wire.start} to {wire.end}"


def row_hint(pin: PinId, rail: str) -> str:
    """Return the hint to write the ground wire from *pin* of a supply to *rail* as a row.

    The hint gives no code, because the names that the file binds are not
    known here. The tag and the name of the rail can differ from them.
    """
    return (
        f"in place of the .pin(), write a row from pin {pin.pin} of {pin.tag} that ends with"
        f" feed() on the rail {rail}. The wire list has the wire either way"
    )


def _ground_wires(built: BuiltProject) -> dict[WireId, tuple[PinId, str]]:
    """Return the pin and the rail of each wire of *built* from a pin of a supply to an earth rail, by the wire.

    Only the wires that a `.pin()` asks for count. A row draws its own.
    """
    earths = {rail.name for rail in built.rails if rail.earth}
    sources = source_pins(built)
    return {
        wire.id: (pin, rail.name)
        for wire in built.wires
        if wire.sheet is None
        for pin, rail in ((wire.start, wire.end), (wire.end, wire.start))
        if isinstance(pin, PinId) and pin in sources
        if isinstance(rail, RailId) and rail.name in earths
    }


def _not_drawn_yet(built: BuiltProject, pages: Sequence[Grid]) -> set[WireId]:
    """Return the wires of *built* that ferrule is known not to draw yet.

    The wire's own record says that it is one:

    - It is a jumper that a device type fits (`BuiltWire.kind`).
    - Only a `.pin()` asks for it, and no end of it is a pin whose `.pin()`
      wires a page draws. Those are the pins of a block, a Return pin, a
      contact of an odd return, a pin on an earth rail, and a free pin of a
      ZIPLink cable.

    A wire that a pin or a name of *pages* carries is not one of them. The
    page began to draw it, so a fault of the wire is a fault of the page.
    """
    ports = [p for page in pages for cell in page.cells.values() for p in cell.ports]
    ports += [p for page in pages for stub in page.stubs for p in (*stub.pins, stub.to)]
    carried = {p.wire for p in ports} | {wire for p in ports for wire in p.wires}
    blocks = {device.tag for device in built.devices if device.drawn_as == "block"}
    earths = {RailId(rail.name) for rail in built.rails if rail.earth}
    loads = {(d.tag, part.name) for d in built.devices for part in d.parts if part.role == "Load"}
    drawn: set[NodeId] = {
        PinId(d.tag, d.seated.get(pin, pin)) for d in built.devices for pin in d.returns
    }
    free = {wire for cable in built.free_pins for pin in cable.pins for wire in pin.alone}
    switched = odd_returns(built)
    contacts = [ref for each in switched.values() for ref in each.contacts]
    drawn |= {at.pin for ref in contacts for line in ref.pins for at in line}
    for sheet in built.sheets:
        for ref, _ in row_refs(sheet, switched):
            if isinstance(ref, BuiltPartRef) and (ref.device, ref.part) in loads:
                drawn |= {line[-1].pin for line in ref.pins if len(line) > 1}

    def pinned(wire: BuiltWire) -> bool:
        # The id of a wire to a card's pin holds that pin, and the wire ends at the cable's terminal.
        ends = {wire.start, wire.end, wire.id.start, wire.id.end}
        return (
            wire.sheet is None
            and wire.id not in free
            and any(place.kind == "pin" for places in wire.places for place in places)
            and not any(isinstance(end, PinId) and end.tag in blocks for end in ends)
            and (drawn | earths).isdisjoint(ends)
        )

    return {
        wire.id
        for wire in built.wires
        if wire.id not in carried
        and (wire.kind == "jumper" or (wire.kind == "wire" and pinned(wire)))
    }
