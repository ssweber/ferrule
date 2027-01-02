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
that it names as not drawn, and the faults that follow from a wire of the
next paragraph.

Some wires are known to be on no page yet: the jumpers that a device type
fits, and some of the wires that only a `.pin()` asks for (`ferrule.grid.boxed`). No page draws such
a wire at one of its device pins (`undrawn_ends()`).
They go in a `wire-not-drawn` info. It is no warning, because `--strict`
would then fail a drawing that the user can't change (issue #229). To find
the faults that follow from these wires, `mismatches()` runs the check again
on the build without them. The faults that are then gone are not reported.

A `.pin()` can put a ground wire on a pin of a supply, as `.pin("X2", PE)` on
a transformer does. The figure of a power supply prints the rail at that pin
(`ferrule.grid.boxed`). A transformer in a row has no figure, so no page draws
its wire. The user can write the wire as a row, and the page then draws it. So
the wire gets an `earth-not-drawn` warning that gives the row.

A `.pin()` can tie the minus outputs of two supplies. No line joins the two,
but the figure of each supply prints the number of their point. So the wire
gets no finding (`_numbered`).

A row and a `.pin()` can feed one pin from two places. The page can draw only
the wire of the row, and a `pin-fed-twice` warning names both. So the page
check leaves out a fault that goes away without the wire of the `.pin()`.

The build lists no sheet for a wire when only a `.pin()` asks for it and no
row names a device pin at its ends. `off_sheets()` names these wires in one
info for the package.

Some faults mark a page that is right. They are left out, and only the tests
read them (`_told`).

A build with an error gets none of them. Its wire list is not final until the
error is fixed, so a finding could not say that it is right.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence, Set
from dataclasses import replace

from ferrule.built import (
    BuiltProject,
    BuiltSheet,
    BuiltWire,
    drawing_sheets,
    odd_returns,
    source_pins,
    windows_of,
)
from ferrule.findings import Finding, Where, finding
from ferrule.grid.cells import Grid
from ferrule.grid.joined import as_drawn
from ferrule.grid.nets import Fault, check_pages
from ferrule.ids import NodeId, PinId, RailId, TerminalId, WireId, tag_of

# How many faults a warning lists before it counts the others. One missing name can leave every
# wire of its rail undrawn.
_LISTED = 4
# How many pins a clause names before it counts the others. A line can join every row of a page.
_NAMED = 3


def undrawn_ends(
    built: BuiltProject,
    pages: Sequence[Grid],
    figured: Collection[str],
    printed: Mapping[WireId, bool] | None = None,
) -> dict[WireId, set[NodeId]]:
    """Return the device pins where *pages*, all pages of the package, do not draw a wire, by the wire.

    A page draws a wire at a device pin in one of three ways. The symbol of
    the pin has the wire, a stub at the pin has it, or a name on the line
    gives the device, such as "T1 / 24vac". The name of a rail lists the wire
    too, and it does not show that the page draws the pin. *figured* holds
    the tag of each device that has a figure on a page. The figure draws the
    wires at all its pins, except a wire between two pins that rows draw, such
    as that of `PLC1.pin("V2", PLC1["V1"])`. *printed* holds the wires of the
    devices that no row draws (`ferrule.grid.boxed`). The figures draw one
    that is True there, and any other needs an arrow that names the pin. A
    jumper bar is left out, because the terminal list shows it.
    """
    ports = [p for page in pages for cell in page.cells.values() for p in cell.ports]
    in_rows = {p.pin for p in ports if isinstance(p.pin, PinId)}
    ports += [p for page in pages for stub in page.stubs for p in (*stub.pins, stub.to)]
    lines = {p.wire for p in ports} | _numbered(built)
    # A line can also run from a pin to the name of the other end, such as "T1 / X2".
    lines |= {wire for p in ports for wire in p.wires if {wire.start, wire.end} & {*p.names}}
    drawn = {(end, wire) for p in ports for end in (p.pin, *p.names) for wire in (*p.wires, p.wire)}
    # A name that lists both ends of a wire draws it by itself.
    alone = {glyph.wire for page in pages for glyph in page.glyphs}
    found: dict[WireId, set[NodeId]] = {}
    for wire in as_drawn(built, pages).wires:
        by_figure = (printed or {}).get(wire.id)
        if wire.kind == "bar" or wire.id in alone or by_figure:
            continue
        ends = wire.drawn or (wire.start, wire.end)
        own = wire.kind == "wire" and wire.sheet is None and wire.id not in lines
        if own and in_rows.issuperset(ends):
            # The symbols of both pins can list a jumper of a .pin() that no line draws.
            found[wire.id] = set(ends)
            continue
        for end in ends:
            if not isinstance(end, PinId) or (end, wire.id) in drawn:
                continue
            if end.tag not in figured or by_figure is False:
                found.setdefault(wire.id, set()).add(end)
    return found


def mismatches(
    built: BuiltProject,
    sheet: BuiltSheet,
    pages: Sequence[Grid],
    undrawn: Mapping[WireId, Set[NodeId]] | None = None,
    draw_spares: bool = True,
) -> list[Finding]:
    """Return the findings of *sheet* when its *pages* do not match the wires of *built*.

    The list has at most one `page-mismatch` warning, one `earth-not-drawn`
    warning for each ground wire of a supply that the pages leave out
    (`_ground_wires`), and one info for the wires that no page draws.
    *pages* holds the final pages of the sheet, in order. *undrawn* is
    `undrawn_ends()` of the package, or None when the pages draw every wire.
    *draw_spares* says whether the pages draw the spare cores of cables that
    have no note (`Style.draw_spares`).
    The list is empty when *built* has an error.
    """
    if any(f.level == "error" for f in built.findings):
        return []
    faults = [fault for fault in check_pages(pages, built, sheet, draw_spares) if _told(fault)]
    left = _left_out(built, sheet, faults, undrawn or {})
    if faults and (gone := left | _numbered(built) | {*built.fed_twice}):
        without = replace(built, wires=tuple(w for w in built.wires if w.id not in gone))
        still = {_key(fault) for fault in check_pages(pages, without, sheet, draw_spares)}
        faults = [fault for fault in faults if _key(fault) in still]
    grounds = _ground_wires(built)
    grounded = grounds.keys() & (left | {fault.wire for fault in faults})
    wrong = [fault for fault in faults if fault.wire not in grounded]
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
    if left := left - grounded:
        wires = [wire for wire in built.wires if wire.id in left]
        found.append(_info(built, wires, f"{_sheet(pages)} does not draw"))
    return found


def _numbered(built: BuiltProject) -> set[WireId]:
    """Return the wires of a `.pin()` that the figures of supplies draw by the number at an output.

    `PS2.pin("-", PS1["-"])` asks for such a wire. Both figures print the
    number of the point at their minus, so no line has to join the two. The
    other end may be a terminal, because the terminal list has the wire.
    """
    figured = {d.tag for d in built.devices if d.drawn_as == "block"}
    outputs = {pin for pin in source_pins(built) if pin.tag in figured}
    return {
        wire.id
        for wire in built.wires
        if wire.sheet is None and not outputs.isdisjoint((wire.start, wire.end))
        if all(end in outputs or isinstance(end, TerminalId) for end in (wire.start, wire.end))
    }


def _left_out(
    built: BuiltProject,
    sheet: BuiltSheet,
    faults: Sequence[Fault],
    undrawn: Mapping[WireId, Set[NodeId]],
) -> set[WireId]:
    """Return the wires that *sheet* has to draw and that ferrule is known not to draw yet.

    Each one is in *undrawn*. It is a jumper that a device type fits, or only
    a `.pin()` asks for it. A wire is not one of them when the *faults* of the
    sheet say that the page misses the pin itself, such as the Return pin of
    a load.
    """
    missed = {end for f in faults if f.kind == "undrawn" and f.wire is None for end in f.ends}
    drawing = drawing_sheets(built)
    return {
        wire.id
        for wire in built.wires
        if wire.id in undrawn and sheet.number in drawing[wire.id]
        if wire.kind == "jumper" or (wire.sheet is None and missed.isdisjoint(undrawn[wire.id]))
    }


def _key(fault: Fault) -> tuple[object, ...]:
    """Return what tells *fault* from the others. Its text can name another wire of the same pin."""
    return (fault.kind, fault.where, fault.page, fault.wire, fault.ends, fault.part)


def off_sheets(
    built: BuiltProject, undrawn: Mapping[WireId, Set[NodeId]], told: Set[tuple[str, Where]]
) -> list[Finding]:
    """Return an info with the wires of *undrawn* that *built* lists no sheet for.

    *told* holds the tag of the device and the place of the `.pin()` for
    each earth `.pin()` that has an `earth-not-drawn` warning. The info
    leaves out each wire of such a `.pin()` that is on the point of an earth
    rail. The place alone is not enough, because one line of the file can
    declare several devices.
    """
    if any(f.level == "error" for f in built.findings):
        return []
    earth = {rail.name for rail in built.rails if rail.earth}
    earths = {point.id for point in built.points if any(r.name in earth for r in point.rails)}
    drawing = drawing_sheets(built)
    left = [
        wire
        for wire in built.wires
        if wire.id in undrawn and not drawing[wire.id]
        if wire.point not in earths
        or told.isdisjoint((tag_of(end), Where(wire.file, wire.line)) for end in undrawn[wire.id])
    ]
    return [_info(built, left, "no sheet draws")] if left else []


def _told(fault: Fault) -> bool:
    """Say whether the user is told of *fault*.

    A "repeated" fault is mostly a wire that two rows name, such as two rows
    that end at one coil. The page draws the rows as written (issue #568).
    The same fault marks a wire between two terminals that two rows name in
    opposite directions.

    An "unlisted" fault is mostly a row that goes from the end of such a wire
    to its start. The page draws the line of the wire between the two.

    A "twice" fault with no wire is a row that draws a terminal again where it
    can share the symbol of another row. Its page still draws each wire right.
    A "twice" fault with no pin is a spare core or a free pin of a cable, which
    stands on the page twice, and the user is told of it.
    """
    if fault.kind in ("repeated", "unlisted"):
        return False
    return fault.kind != "twice" or fault.wire is not None or not fault.ends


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


def _info(built: BuiltProject, wires: Sequence[BuiltWire], says: str) -> Finding:
    """Return the info that names the first of *wires* after *says*, such as "no sheet draws".

    No row can stand in place of a `.pin()` with contacts after a Return pin,
    such as `LT1.pin("X2", And(R1.contact, N))`. The page draws these contacts
    when a row ends at the load, so the hint names the load. No row ends at
    a sensor, so the hint leaves out the contacts after its Return pin.
    """
    ends = {end for wire in wires for end in (wire.drawn or (wire.start, wire.end))}
    sensed = {PinId(device.tag, pin) for device in built.devices for pin in device.returns}
    loads = sorted({pin.tag for pin in odd_returns(built) if pin in ends - sensed})
    return finding(
        "wire-not-drawn",
        Where(wires[0].file, wires[0].line),
        problem=f"{says} {_some(map(_wire, wires))}",
        hint=(
            "the wire list has every wire. ferrule does not yet draw the jumpers that a device"
            " type fits, or some of the wires that only a .pin() asks for. To draw a wire of a"
            " .pin(), write it as a row in place of the .pin(). To draw the name of a supply's output,"
            " start a row at the name"
            + "".join(
                f". To draw the contacts that the .pin() of {tag} names, keep that .pin() and"
                f" end a row at {tag}"
                for tag in loads
            )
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
        self.screw = built.screw
        self.lone = {device.tag for device in built.devices if len(device.parts) == 1}

    def name(self, end: NodeId) -> str:
        """Return the rail or the `as` name of the point *end*, or the text of any other id."""
        point = self.points.get(end)
        if point is None:
            return str(self.screw(end))
        if point.origin == "rail" and point.name:
            return point.name
        return point.as_names[0] if point.as_names else str(self.screw(end))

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
                return f"{self.name(ends[0])} is not drawn"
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
            case "misnamed" if fault.text.startswith(("the name of ", "the arrow of ")):
                return f"the reference at {fault.text} is wrong or missing"
            case "misnamed":
                return f"the line{at} is drawn for the wrong wire, or for none"
            case "unplaced" if not ends:
                return f"{fault.text} is drawn on the wrong sheet"
            case "unplaced":
                return f"{ends[0]} is drawn as a terminal, but no wire of this sheet ends at it"
            case "strayed" if fault.wire is not None:
                return f"{_wire(self.wires[fault.wire])} is drawn at another terminal of the same jumper bar"
            case "twice" if fault.wire is not None:
                return f"{self.name(ends[0])} is drawn more than once for {_wire(self.wires[fault.wire])}"
            case "twice" if not ends:
                return f"{fault.text} is drawn more than once"
            case "misjoined":
                return f"the line to {self.name(ends[0])} does not run to that pin alone"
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
                return f"no line leads on from {self.name(ends[0])}"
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
            return f"the line from {self.name(ends[0])} to {self.name(ends[1])}"
        if ends and fault.text == f"the arrow of {ends[0]}":
            names = next((p.as_names for p in self.points.values() if ends[0] in p.pins), ())
            # The arrow is of an `as` name, and the point can be on a rail too.
            return f"the arrow of {names[0] if len(names) == 1 else self.name(ends[0])}"
        return self.name(ends[0]) if _is_pin(fault) else fault.text


def _some(names: Iterable[str]) -> str:
    """Return the first `_NAMED` of *names*, joined by "and", and the count of the others."""
    said = list(dict.fromkeys(names))
    if len(said) > _NAMED + 1:
        said[_NAMED:] = [f"{len(said) - _NAMED} others"]
    return " and ".join(said) if len(said) < 3 else f"{', '.join(said[:-1])} and {said[-1]}"


def _wire(wire: BuiltWire) -> str:
    """Return what *wire* is and its two ends, such as "the jumper from CB1:1 to CB1:3".

    The ends are those that the wire list gives. The line of the wire can start at another
    pin (`BuiltWire.drawn`).
    """
    return f"the {wire.kind} from {wire.start} to {wire.end}"


def row_hint(pin: PinId, rail: str, terminal: str | None = None) -> str:
    """Return the hint to write the ground wire from *pin* of a supply to *rail* as a row.

    *terminal* is the ground terminal that the `.pin()` names in place of
    the rail. No row lands the wire there, so the hint says when to keep the
    `.pin()`. The hint gives no code, because the names that the file binds are not
    known here. The tag and the name of the rail can differ from them.
    """
    row = (
        f"in place of the .pin(), write a row from pin {pin.pin} of {pin.tag} that ends with"
        f" feed() on the rail {rail}. "
    )
    if terminal is None:
        return row + "The wire list has the wire either way"
    return row + (
        f"The wire list then has it at {rail} and not at {terminal}. If the wire lands on"
        f" {terminal}, keep the .pin()"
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
