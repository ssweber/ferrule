"""The block grammar: Sheet, power, wire, chain, load, sense, feed, comment, Or and And.

Each block pushes a record onto the project's stack while its body runs.
`load()`, `sense()` and `feed()` attach to the innermost block. A mistake in how a row
is written becomes a finding. A block whose header holds a stand-in, or a
`wire` with no enclosing `power`, records nothing (`_open()`).

Each element of a row is recorded at the line where the row names it, and
with the text the row wrote (`DC_24V`, not `PWS1.pos`), read from the source.
Each use of a part in a row is an Element of its own. A file can name one
`And` or `Or` in several rows, so each use gets copies of its Elements.
"""

from __future__ import annotations

import ast
import copy
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path, PurePath
from typing import Any, Literal, Self, assert_never

from ferrule.context import _active, current, receiver, respelled, user_frame, where
from ferrule.declare import Cable, Rail
from ferrule.device import (
    ROLES,
    ContactRef,
    Device,
    GroupRef,
    NoParts,
    Ref,
    RefList,
    ScrewRef,
    _element_of,
    by_position,
    contact_names,
    contact_sides,
    contacts_hint,
    default_part,
    family_hint,
    family_members,
    has_its_side,
    is_point,
    leave_out,
    leave_out_lost,
    meant_load,
    meant_sides,
    report_labels,
    several_at,
    side_pins,
    spoiled,
    to_element,
)
from ferrule.findings import (
    STAND_IN,
    Frame,
    PartError,
    RecordError,
    StandIn,
    Where,
    site,
)
from ferrule.findings import shown as path
from ferrule.hints import Code, Hint, New, Words, code_list, spread
from ferrule.layouts import HasPicture, Layout, has_picture, is_from, read_layout
from ferrule.markings import TerminalRef
from ferrule.mount import pair
from ferrule.names import (
    NOT_FOUND,
    Written,
    call_args,
    call_keyword,
    is_marked,
    row_name,
    with_target,
)
from ferrule.parts import Contact, Core, Part, Pin, Source, Through, Window
from ferrule.pictures import Picture, Refused, read_picture
from ferrule.project import (
    DECLARE_EARTH,
    EARTH,
    DeviceRec,
    Doubt,
    Element,
    Endpoint,
    Ground,
    Lines,
    PinDecl,
    Point,
    PowerBlock,
    RecordedProject,
    Relay,
    SheetBlock,
    Switched,
    Verb,
    Windows,
    WireBlock,
    _Comment,
    earth_rails,
    labels_code,
    lines_code,
    lines_text,
    misplaced_detail,
    py_name,
    quoted_index,
)
from ferrule.quantities import shown
from ferrule.relays import report_relays
from ferrule.stacks import report_untagged
from ferrule.strips import Strip, strip_method

_Item = Element | Lines | Rail | Point


_EACH_NC = "write .nc on each contact that is normally closed, such as Or(PB1.nc, PB2.nc)"


class _Group(NoParts):
    """What `And` and `Or` share: `.nc`, a wire number and wire details belong on a contact."""

    @property
    def text(self) -> str:
        return "a group of contacts"

    def __invert__(self) -> Self:
        current().report(
            "nc-point",
            site(where(), "~ on a group of contacts"),
            hint=_EACH_NC,
        )
        return self

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Self:
        if not labels and (color, gauge, kind) != (None, None, None):
            on = "a group of contacts"
            current().misplaced(on, where(), color=color, gauge=gauge, kind=kind)
            return self
        current().report(
            "label-point",
            site(where(), "wire number on a group of contacts"),
            hint='number the wire where it leaves a contact, such as Or(PB1("1"), PB2)',
        )
        return self

    def _dot_hint(self, name: str) -> Hint:
        if name == "nc":
            return Hint(_EACH_NC)
        return super()._dot_hint(name)


class And(_Group):
    """Contacts in series within one wire header, as in pyrung.

    A branch of an `Or` that has several contacts is an `And`:
    `Or(Sel.hand, And(FEED, Relay, Sel.auto))`. In a `.pin()`, it ends at the
    point that the pin returns to: `.pin("X2", And(K1.nc, DC_0V))`.
    """

    # A point after the last contact is kept as `end`, with how the call writes it as
    # `end_arg`. `.pin()` reads such an And as an odd return. A `wire()` header reports the
    # point, or keeps a terminal there as its last place.
    #
    # `strays` are the rails and named points between the contacts. The And does not report them
    # itself. The `wire()` header or the `.pin()` that reads the And reports them, each with its
    # own fix. `dropped` is True when an item was not a contact, after a finding that says so.
    # `unread` holds each item that a finding reports.

    def __init__(self, *items: Any) -> None:
        self.where = where()
        project = current()
        items, args = _taken(project, "And", items)
        self.items: list[_Item | Windows | Or | And] = []
        self.unread: list[object] = []
        self.end: object = None
        self.end_arg = Written()
        self.strays: list[tuple[Rail | Point, Written]] = []
        self.dropped = False
        for i, (item, arg) in enumerate(zip(items, args, strict=True)):
            if spoiled(item):
                # A finding reports the item, and a row that names the And records nothing.
                self._dead = True
                self.unread.append(item)
                continue
            if 0 < i == len(items) - 1 and is_point(item):
                self.end, self.end_arg = item, arg
                continue
            if i > 0 and isinstance(item, Rail | Point):
                self.strays.append((item, arg))
                continue
            converted = _header_item(
                project, item, "And", allow_point=i == 0, at=self.where, arg=arg
            )
            if converted is None:
                self.dropped = True
            else:
                self.items.append(converted)

    def __repr__(self) -> str:
        items = [*self.items, *([] if self.end is None else [self.end])]
        return f"And({', '.join(_text(i) for i in items)})"


class Or(_Group):
    """Parallel branches within one wire header, as in pyrung.

    A branch may start at a rail or a named point: `Or(Sel.hand, And(FEED, Relay, Sel.auto))`.
    """

    # `unread` holds each branch that a finding reports.

    def __init__(self, *branches: Any) -> None:
        self.where = where()
        project = current()
        branches, args = _taken(project, "Or", branches)
        self.branches: list[_Item | Or | And] = []
        self.unread: list[object] = []
        last: list[Windows] = []
        for branch, arg in zip(branches, args, strict=True):
            if spoiled(branch):
                # A finding reports the branch, and a row that names the Or records nothing.
                self._dead = True
                self.unread.append(branch)
                continue
            converted = _header_item(
                project, branch, "Or", allow_point=True, at=self.where, arg=arg
            )
            left: list[Any] = [] if converted is None else [converted]
            last += _last_windows(project, left)
            self.branches += left
        if last:
            project.report(
                "window-branch",
                *(site(w.where, "a window at the end of a branch of an Or") for w in last),
                hint=Hint(
                    "the branches meet on one screw, so no wire of this branch alone passes there. "
                    "Write the window before a part of the branch, such as ",
                    Code("And(", last[0].code, ", ", New("K1"), ")"),
                    ", or after the Or to measure the current of every branch",
                ),
            )

    def __repr__(self) -> str:
        return f"Or({', '.join(_text(b) for b in self.branches)})"


class _Block:
    """Registers each block when it is called, so that one never entered is reported."""

    kind = ""

    def __init__(self) -> None:
        self.where = where()
        self._entered = False
        current()._called.append(self)

    def _no_end(self, frame: Any) -> Any:
        """Report an `as` on a block that has no end to name, and return stand-ins for its names."""
        project = current()
        target = with_target(project, frame)
        if target is None or target is NOT_FOUND:
            # A later row that uses a name which ferrule can't read gets a finding of its own.
            return None
        name = ast.unparse(target)  # ty: ignore[invalid-argument-type]
        names = getattr(target, "elts", [target])
        # wire() takes no star and no names in names.
        plain = name if all(isinstance(n, ast.Name) for n in names) else "(A, B, C)"
        project.report(
            f"{self.kind}-as",
            site(self.where, f"{self.kind}() has no end to name", name),
            hint=Hint(
                f"remove `as {name}`, or name the end of a wire: ",
                Code(f"with wire(...) as {plain}: ..."),
            ),
        )
        return _stand_ins(target)


class Sheet(_Block):
    """`with Sheet("PLC"):` groups power blocks onto one drawing sheet.

    A sheet is layout only and never changes a connection. `show=` lists what
    the sheet draws besides its rows: a strip as a table of its terminals, a
    cable with a line for each of its cores, the box of a device, and a
    picture. Several sheets can list the same item, and each of them draws
    the whole of it. ferrule adds a sheet "Devices" with each box that no
    sheet lists.

    A picture is the path of a flat PNG or a JPEG, such as
    `show=["photos/box-1.jpg"]`. The path starts at the folder of the
    drawing file that you build. The pictures of a sheet stand in one row on
    a page, in the order of the list. ferrule never stretches or crops one,
    and never prints one at fewer than 100 pixels per inch.

    A panel or a door of dinrail is a picture too: `show=[panel, door]`.
    Each build draws the current layout and reports dinrail's findings with its
    own. The dinrail drawings of a sheet all have one scale, and
    never print larger than full size.

    `number=` overrides the number the build gives the sheet.
    """

    kind = "Sheet"

    def __init__(
        self,
        title: str,
        *,
        show: Sequence[Strip | Cable | Device | str | HasPicture] = (),
        number: int | None = None,
    ) -> None:
        super().__init__()
        self.title = title
        # One item with no brackets, such as show=TB1, is a finding, and the sheet still shows it.
        self._bare = isinstance(show, str | bytes | StandIn) or not isinstance(show, Iterable)
        self.show = [show] if self._bare else list(show)
        # A set is a finding too, because its order changes from run to run.
        self._unordered = isinstance(show, set | frozenset)
        if self._unordered:
            self.show.sort(key=_text)
        self._show_arg = Written()
        frame = user_frame()
        if self.show and frame is not None:
            self._show_arg = call_keyword(current(), frame, "Sheet", "show") or Written()
        self.number = number

    def __enter__(self) -> Sheet:
        self._entered = True
        project = current()
        _dangling(project, None)
        if project._locations:
            project.report(
                "row-in-location",
                site(self.where, f"inside the Location block for {project._locations[-1].name}"),
                hint="close the Location block before you open the Sheet",
            )
        if project._stack:
            project.report(
                "sheet-nested",
                site(self.where, "inside another block"),
                hint="close the enclosing block before you open the Sheet",
            )
        show: list[Strip | Cable | DeviceRec] = []
        items = self._show_arg.items
        if self._bare or len(items) != len(self.show):
            # The call writes no list of the items, such as in show=module.relays.
            items = (self._show_arg,) * len(self.show)
        named: list[DeviceRec] = []
        marks: dict[str, Frame] = {}
        # What the sheet draws of each picture file and each layout of the list, or None after a
        # finding. The key is the path of the file, or the id of the object that has the layout.
        files: dict[Path | int, Picture | Layout | None] = {}
        for item, arg in zip(self.show, items, strict=True):
            if spoiled(item):
                # A finding reports the item, and the sheet places nothing for it.
                leave_out(project, [item])
                continue
            if isinstance(item, str):
                _add_picture(project, files, item, arg, arg.at or self.where)
                continue
            relay = _relay_of(item) if isinstance(item, Ref) else None
            if isinstance(item, Strip | Cable | Device):
                each = item._rec if isinstance(item, Device) else item
                if any(other is each for other in show):
                    # The sheet draws it once.
                    label = f"{each.tag} is listed twice"
                    project.report(
                        "show-item",
                        site(arg.at or self.where, label, arg.text or each.tag),
                        hint=Hint("list ", code_of(item), " once"),
                    )
                    continue
                show.append(each)
                if isinstance(each, DeviceRec):
                    label = f"this sheet has no figure of {each.tag}"
                    marks[each.tag] = site(arg.at or self.where, label, arg.text or "")
            elif isinstance(item, Ref | GroupRef) and (
                relay is not None or item.device._rec.drawn_as == "block"
            ):
                # The box of a device is always whole, so show= takes no part of one.
                rec = item.device._rec if relay is None else relay.rec
                what = _text(item) if relay is None else relay.name
                kind = "group" if isinstance(item, GroupRef) else "part"
                # One finding is enough for show=module.relays.
                if rec not in named:
                    named.append(rec)
                    label = f"{what} is a {kind if relay is None else 'relay'} of {rec.tag}"
                    project.report(
                        "show-item",
                        site(arg.at or self.where, label, arg.text or _text(item)),
                        hint=Hint(
                            f"list the {'device' if relay is None else 'module'}, ", rec.code
                        ),
                    )
            elif has_picture(item):
                # A list that has a name, as in show=LAYOUTS, writes no name for each item.
                own = arg.text if self._bare or arg is not self._show_arg else None
                name = own or type(item).__name__
                _add_layout(
                    project, files, item, name, site(arg.at or self.where, "", arg.text or "")
                )
            else:
                label = "not a strip, a cable, a device or a picture file"
                hint = "list only strips, cables, devices and picture files in show="
                if is_from(item, "dinrail"):
                    label = "ferrule can't draw this object of dinrail"
                    hint = "list a panel or a door, and update dinrail to 0.3.0 or later"
                if isinstance(item, PurePath | bytes):
                    label = "this path is not text"
                    hint = 'write the path as text, such as "a.png"'
                written = arg.text or _text(item)
                project.report("show-item", site(arg.at or self.where, label, written), hint=hint)
        pictures = [picture for picture in files.values() if picture is not None]
        if (self._bare or self._unordered) and (show or pictures):
            written = self._show_arg.text or _text(self.show[0])
            fix = Hint("write ", Code("show=[", written_code(self.show[0], self._show_arg), "]"))
            if self._unordered:
                fix = "write the items in [ ], because a set has no order"
            project.report(
                "show-item",
                site(self._show_arg.at or self.where, "show= takes a list", written),
                hint=fix,
            )
        self._block = SheetBlock(
            project.text(self.title, self.where, example='Sheet("PLC")'),
            _sheet_number(project, self.number, self.where),
            show,
            self.where,
            project.next_seq(),
            marks,
            pictures,
        )
        project.sheets.append(self._block)
        project._stack.append(self._block)
        return self

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is None:
            _dangling(project, self._block)


def _add_layout(
    project: RecordedProject,
    files: dict[Path | int, Picture | Layout | None],
    item: HasPicture,
    name: str,
    at: Frame,
) -> None:
    """Read the drawing that *item* of a `show=` returns, and add it to *files*.

    *name* is what the messages call the item. A mistake is a finding *at* the
    place of the item. The project gets the findings of the drawing too,
    each of them once, also when several sheets show it.
    """
    if id(item) in files:
        twice = replace(at, label=f"{name} is listed twice")
        project.report("show-item", twice, hint=Hint("list ", Code(name), " once"))
        return
    files[id(item)] = None
    found = read_layout(item, name)
    if isinstance(found, Refused):
        project.report("layout", replace(at, label=found.problem), hint=found.fix)
        return
    files[id(item)], reported = found
    for each in reported:
        if each not in project.findings:
            project.findings.append(each)


def _add_picture(
    project: RecordedProject,
    files: dict[Path | int, Picture | Layout | None],
    text: str,
    arg: Written,
    at: Where,
) -> None:
    """Read the picture file that *text* names in a `show=`, and add it to *files*. A mistake is a finding.

    The path starts at the folder of the drawing file, where the drawing's
    lock and `ferrule.toml` are too.
    """
    quoted = json.dumps(text, ensure_ascii=False)
    written = arg.text or quoted

    def refuse(label: str, hint: Words, code: str = "picture-file") -> None:
        project.report(code, site(at, label, written), hint=hint)

    if "\\" in text:
        # Only Windows reads it as the end of a folder.
        fix = Code(json.dumps(text.replace("\\", "/"), ensure_ascii=False))
        refuse(f"{shown(text)} has a backslash", Hint("write ", fix))
        return
    path = (Path() if project.file is None else Path(project.file).parent) / text
    found = None
    try:
        path = path.resolve()
        if path in files:
            refuse(
                f"{shown(text)} is listed twice", Hint("list ", Code(quoted), " once"), "show-item"
            )
            return
        if text and path.is_dir():
            refuse(f"{shown(text)} is a folder", "list each picture file that is in it")
        elif text and path.is_file():
            found = read_picture(path.read_bytes(), text)
        else:
            _no_picture(project, text, refuse)
    except PermissionError:
        refuse(
            f"ferrule may not read {shown(text)}",
            "close the program that has the file open, or allow your user to read it",
        )
    except (OSError, ValueError):
        # The text can't be a path, such as one with a line break on Windows.
        _no_picture(project, text, refuse)
    if isinstance(found, Refused):
        refuse(found.problem, found.fix)
        found = None
    files[path] = found


def _no_picture(project: RecordedProject, text: str, refuse: Callable[..., None]) -> None:
    """Report *text* of a `show=`, which names no file: it is the tag of a declared thing, or a wrong path."""
    declared = (
        *((rec, "device") for rec in project.devices),
        *((strip._rec, "strip") for strip in project.strips),
        *((cable._rec, "cable") for cable in project.cables),
    )
    for rec, kind in declared:
        if rec.tag == text:
            refuse(
                f"{shown(text)} is text, so ferrule looks for a picture file",
                Hint(f"list the {kind} itself, with no quotes: ", rec.code),
                "show-item",
            )
            return
    start = ""
    if not Path(text).is_absolute():
        drawing = "the drawing file" if project.file is None else Path(project.file).name
        start = f"The path starts at the folder of {drawing}. "
    # A \b in "photos\box.png" is one character that does not print.
    slash = "" if text.isprintable() else "Write / between two folders. "
    refuse(
        f"there is no file {shown(text)}",
        f"check the path. {start}{slash}"
        "To list a strip, a cable or a device, write its name with no quotes",
    )


def _relay_of(item: Ref) -> Relay | None:
    """Return the relay of a module that *item* names, alone or by one of its parts, or None."""
    if item.relay is not None or item.part is None:
        return item.relay
    return item.device._rec.relay_at(item.part)


def _sheet_number(project: RecordedProject, number: object, at: Where) -> int | None:
    """Return the sheet number that `number=` states, or None when it states none or a wrong one.

    A value that is not a whole number from 2 up is a `sheet-number` finding,
    because sheet 1 is the cover. So is a number that an
    earlier sheet states. The build then gives the later sheet a free number
    (`ferrule.sheets`).
    """
    if number is None:
        return None
    if type(number) is not int or number < 1:
        project.report(
            "sheet-number",
            site(at, f"{shown(number)} is not a sheet number", "number="),
            hint="write a whole number from 2 up, such as number=3, or leave number= out",
        )
        return None
    if number == 1:
        project.report(
            "sheet-number",
            site(at, "sheet 1 is the cover", "number="),
            hint="write a whole number from 2 up, such as number=3, or leave number= out",
        )
        return None
    for other in project.sheets:
        if other.number == number:
            project.report(
                "sheet-number",
                site(at, f"sheet {number} is stated twice", "number="),
                site(
                    other.where,
                    "this sheet states it first"
                    if other.title is None
                    else f"{other.title!r} states it first",
                ),
                hint="give each sheet its own number, or leave number= out. Until then, this sheet gets a free number",
            )
            break
    return number


class power(_Block):  # noqa: N801 (a word of the drawing language)
    """`with power(DC_24V):` where a circuit starts: rails, supply outputs or named points.

    A part that a row feeds can start a circuit too, from its load side. So
    can a terminal or a bank that a row lands on, and a screw of a device
    that something else connects, such as `L1["X1"]`.
    Three names start three lines. Inside a wire body it starts again from
    some of the lines or from a named point. `ret=DC_0V` names the return
    rail of the block. When a row in the block ends on a part, the build
    lands that part's Return pins on it. A nested `power(..., ret=...)` names
    its own.

    An `as` on `power()` gets the finding `power-as`. Python binds a stand-in
    to each name after it.
    """

    kind = "power"

    def __init__(self, *sources: Any, ret: Any = None) -> None:
        super().__init__()
        project = current()
        self._sources, self._args = _taken(project, "power", sources)
        self._ret = ret
        self._ret_arg = Written()
        frame = user_frame()
        if ret is not None and frame is not None:
            self._ret_arg = call_keyword(project, frame, "power", "ret") or Written()
            self._ret = _kept(project, ret, self._ret_arg)

    def __enter__(self) -> Any:
        self._entered = True
        project = current()
        stand_ins = self._no_end(sys._getframe(1))
        parent = project._stack[-1] if project._stack else None
        if project._locations:
            _in_location(project, "power()", self.where)
        elif parent is None:
            project.report(
                "row-outside-sheet",
                site(self.where, "not inside a Sheet"),
                hint=Hint("put it in a sheet: ", Code('with Sheet("Title"), power(...): ...')),
            )
        if not self._sources:
            project.report(
                "power-empty",
                site(self.where, "no starting point"),
                hint="give it a rail, a supply output or a named point, such as power(DC_24V)",
            )
        sources: list[_Item] = []
        # A `...` stands for a line that the call does not name, so the block records nothing.
        stray = dots(project, self._sources, self.where, Written(items=tuple(self._args)))
        for item, arg in zip(self._sources, self._args, strict=True):
            if stray or spoiled(item):
                # The live items that it holds, such as the other lines of a tuple, are hidden.
                leave_out(project, [item])
                continue
            if isinstance(item, tuple):
                sources += _source_lines(project, item, self.where, arg)
                continue
            source = _source(project, item, self.where, arg)
            if source is not None:
                sources.append(source)
        block = PowerBlock(
            sources, self.where, project.next_seq(), comment=_take_comment(project, parent)
        )
        if spoiled(self._ret):
            leave_out(project, [self._ret])
        elif self._ret is not None:
            block.ret_at = self._ret_arg.at or self.where
            block.ret = _ret(project, self._ret, self.where, self._ret_arg)
        spoils = stray or spoiled([*self._sources, self._ret]) or parent in project._spoiled
        for item, arg in zip(self._sources, self._args, strict=True):
            if isinstance(item, Rail) and item in block.earth_beside:
                project.report_named(
                    "earth-line",
                    site(arg.at or self.where, "earth beside the lines of a supply"),
                    hint=lambda rail=item: Hint("write ", _ground_row(rail, block)),
                )
        _open(project, parent, block, spoils)
        self._block = block
        return stand_ins

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is not None:
            return
        _dangling(project, self._block)
        if _close(project, self._block):
            return
        if not project._stack:
            # The row is on no sheet, and a finding says so. Its devices are not unused too.
            project.cover(devices=[el.device for el in elements(self._block)])
        if not self._block.body and self._block not in project._tried:
            project.report(
                "empty-power",
                site(self.where, "feeds nothing"),
                hint="add a wire, load, sense or feed to its body, or remove the block",
                level="warning",
            )


class wire(_Block):  # noqa: N801 (a word of the drawing language)
    """`with wire(PB1("1")):` the devices that current passes through, in order.

    The body is what the wire feeds. `as NAME` names the point at the end of
    the wire, and `as (A, B, C)` names each line of a three-line wire. Items
    in parentheses, such as `(TB1[1], TB1[2], TB1[3])`, are one core,
    terminal or bank for each line.
    """

    kind = "wire"

    def __init__(self, *items: Any) -> None:
        super().__init__()
        self._items, self._args = _taken(current(), "wire", items)

    def __enter__(self) -> Any:
        self._entered = True
        project = current()
        frame = sys._getframe(1)
        parent = project._stack[-1] if project._stack else None
        spoils = parent in project._spoiled or spoiled(self._items)
        if not isinstance(parent, PowerBlock | WireBlock):
            # The recorder can't say where the wire starts, so it records nothing.
            project.refuse(
                RecordError(
                    "wire-outside-power",
                    self.where,
                    "not inside a power block, so nothing says where the circuit starts",
                    Hint("put it in one: ", Code("with power(...), wire(...): ...")),
                )
            )
            spoils = True
        if project._locations:
            _in_location(project, "wire()", self.where)
        if not self._items:
            project.report(
                "wire-empty",
                site(self.where, "names no device"),
                hint="list the devices that the current passes through, such as wire(PB1)",
            )
        header: list[Element | Lines | Windows | Or | And] = []
        for item, arg in zip(self._items, self._args, strict=True):
            if spoiled(item):
                # The live branches of a dead Or, or the live contacts of a dead And, are hidden.
                leave_out(project, [item])
                continue
            converted = _header_item(
                project, item, "wire", allow_point=False, at=self.where, arg=arg
            )
            if isinstance(converted, Element | Lines | Windows | Or | And):
                header.append(converted)
        block = WireBlock(
            header, self.where, project.next_seq(), comment=_take_comment(project, parent)
        )
        _open(project, parent, block, spoils)
        self._block = block
        if spoils:
            # A name after `as` stands for a point that the build never makes.
            return _stand_ins(with_target(project, frame))
        return self._bind(project, frame)

    def _bind(self, project: RecordedProject, frame: Any) -> Any:
        """Return what `as` binds: a Point, or a tuple shaped like the target."""
        target = with_target(project, frame)
        block = self._block
        if target is None:
            return None
        points: list[Point] = []

        def point(name: str | None) -> Point:
            made = Point(name, block, len(points), self.where)
            points.append(made)
            return made

        if isinstance(target, ast.Name):
            bound: Any = point(target.id)
        elif isinstance(target, ast.Tuple | ast.List) and all(
            isinstance(e, ast.Name) for e in target.elts
        ):
            bound = tuple(point(e.id) for e in target.elts)  # ty: ignore[missing-attribute]
        elif target is NOT_FOUND:
            project.report(
                "no-source",
                self.where,
                problem="The recorder can't read this file, so this wire's end has no `as` name.",
                hint="record the drawing from a file on disk with ferrule.record(path)",
                level="warning",
            )
            bound = point(None)
        else:
            project.report(
                "as-target",
                site(
                    self.where,
                    "not a name or a tuple of names",
                    ast.unparse(target),  # ty: ignore[invalid-argument-type]
                ),
                hint="write `as NAME`, or `as (A, B, C)` to name each line of a three-line wire",
            )
            # Bind unnamed points in the target's shape, so that unpacking still works.
            bound = _unnamed(target, point)
        block.points = tuple(points)
        project.points.extend(points)
        return bound

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project = current()
        project._stack.pop()
        if exc_type is not None:
            return
        block = self._block
        _dangling(project, block)
        if _close(project, block) or block.body or block in project._tried:
            return
        if not any(p.name for p in block.points):
            project.report(
                "open-wire",
                site(self.where, "empty body and no name, so the circuit stops here"),
                hint="add what it feeds to the body, or name its end with `as NAME` and start "
                "from it with power(NAME)",
            )


class chain(_Block):  # noqa: N801 (a word of the drawing language)
    """`with wire(K1.contact), chain():` wires the rows of its body from screw to screw.

    The first row gets the wire from where the block starts. Each later row gets its wire
    from the first screw of the row before. Without `chain()`, each row has a wire
    of its own from the start.

    The rows go in the body of the `power()` or `wire()` around the block, which notes their
    places in `chains`. So everything that reads the rows finds them there.
    """

    kind = "chain"

    def __init__(self, *items: Any) -> None:
        super().__init__()
        self._items = items

    def __enter__(self) -> Any:
        self._entered = True
        project = current()
        parent = project._stack[-1] if project._stack else None
        if self._items:
            project.report(
                "chain-items",
                site(self.where, "chain() takes nothing in its parentheses"),
                hint=Hint("write the rows in its body: ", Code("with chain(): ...")),
            )
            leave_out(project, self._items)
        if isinstance(parent, PowerBlock | WireBlock):
            self._block = parent
        else:
            project.refuse(
                RecordError(
                    "chain-outside-power",
                    self.where,
                    "not inside a power block, so nothing says where the circuit starts",
                    Hint("put it in one: ", Code("with power(...), chain(): ...")),
                )
            )
            # Its rows record nothing.
            self._block = WireBlock([], self.where, project.next_seq())
            project._spoiled.add(self._block)
        self._start = len(self._block.body)
        # An empty body counts here, also when the block around it has other rows.
        self._tried = self._block in project._tried
        project._tried.discard(self._block)
        project._stack.append(self._block)
        return self._no_end(sys._getframe(1))

    def __exit__(self, exc_type: object, *exc: object) -> None:
        project, block = current(), self._block
        project._stack.pop()
        if exc_type is not None:
            return
        rows = range(self._start, len(block.body))
        if not project._stack or project._stack[-1] is not block:
            _close(project, block)
        elif not rows and block not in project._tried:
            project.report(
                "open-wire",
                site(self.where, "empty body, so the chain wires nothing"),
                hint="add the rows that it wires from screw to screw, or remove the block",
            )
            project._tried.add(block)
        if self._tried:
            project._tried.add(block)
        # The rows of a chain() inside this one are rows of this one, and it has checked them.
        inner = [each for each in block.chains if each.start >= self._start]
        for i in rows:
            row = block.body[i]
            if isinstance(row, PowerBlock) and not any(i in each for each in inner):
                project.report(
                    "chain-power",
                    site(row.where, "a power() in a chain() starts from a place of its own"),
                    hint="move it out of the chain(), or write the row with wire() or load()",
                )
        block.chains = [each for each in block.chains if each not in inner]
        if rows:
            block.chains.append(rows)


def _open(
    project: RecordedProject,
    parent: SheetBlock | PowerBlock | WireBlock | None,
    block: PowerBlock | WireBlock,
    spoils: bool,
) -> None:
    """Add *block* to *parent* and start its body, or keep it apart when *spoils* is True.

    A block that a finding spoils records nothing. Its body still runs into
    it, so that `_close()` can count the pins that the body names as
    connected. The parent loses what it feeds (`_left_out()`).
    """
    if spoils:
        project._spoiled.add(block)
        _left_out(project, parent)
    else:
        if isinstance(parent, SheetBlock):
            # A sheet holds power blocks only, because a wire outside one spoils itself.
            assert isinstance(block, PowerBlock)
            parent.body.append(block)
        elif parent is not None:
            parent.body.append(block)
        project._blocks.append(block)
    project._stack.append(block)


def _close(project: RecordedProject, block: PowerBlock | WireBlock) -> bool:
    """Say whether a finding spoils *block*, after hiding what it names from the checks.

    The build can't tell what the block meant (`leave_out`). A spoiled
    block inside it hides what it names itself.
    """
    if block not in project._spoiled:
        return False
    items: list[Any] = (
        [*block.header] if isinstance(block, WireBlock) else [*block.sources, block.ret]
    )
    leave_out(project, [*items, *(end.element for end in block.body if isinstance(end, Endpoint))])
    return True


def _left_out(project: RecordedProject, parent: object) -> None:
    """Note that a finding left out a block or a row end in the body of *parent*.

    A row of *parent* tried to feed it, so *parent* reports no empty body.
    The end of a wire's header, or the start of a power block, may then
    reach nothing, so the checks don't report it (`leave_out`).
    """
    if isinstance(parent, PowerBlock | WireBlock):
        project._tried.add(parent)
    if isinstance(parent, WireBlock) and parent not in project._spoiled:
        leave_out(project, parent.header)
    if isinstance(parent, PowerBlock) and parent not in project._spoiled:
        leave_out(project, [*parent.sources, parent.ret])


def _stand_ins(target: object) -> Any:
    """Return a stand-in for each name in *target*, the `as` target of a block, or None without one."""
    return None if target is None else _unnamed(target, lambda _: STAND_IN)


def _unnamed(target: object, point: Any) -> Any:
    """Return what *point* makes for each name in *target*, in a tuple shaped like the target."""
    if isinstance(target, ast.Tuple | ast.List):
        out: list[Any] = []
        for elt in target.elts:
            # A starred name takes the rest of the tuple. One point fills it.
            out.append(point(None) if isinstance(elt, ast.Starred) else _unnamed(elt, point))
        return tuple(out)
    return point(None)


def load(*items: Any) -> None:
    """End the row on something that consumes power: a coil, lamp, motor, or a Transform."""
    _endpoint("load", items)


def sense(*items: Any) -> None:
    """End the row on an input that something reads, digital or analog."""
    _endpoint("sense", items)


def feed(*items: Any) -> None:
    """End the row on a terminal, or on the line side of a part that passes the power on.

    `power()` on the part starts from its load side. A terminal or a bank is
    one point, so `power()` on it starts from the same point.

    A ground row ends on the earth pin of a device, as `feed(M1.earth)`, or
    on an earth rail, as `feed(PE)`.
    """
    _endpoint("feed", items)


def comment(text: str) -> None:
    """Describe the next row. The page prints *text* beside that row, as it is typed."""
    project = current()
    at = where()
    parent = project._stack[-1] if project._stack else None
    pending = project._comment
    if pending is not None and pending.parent is parent:
        project.report(
            "comment-twice",
            at,
            pending.where,
            problem="Two comment() calls describe one row.",
            hint="keep one",
            level="warning",
        )
        return
    if not isinstance(text, str):
        # A comment that is not text describes no row.
        project.report(
            "text-value",
            site(at, f"{shown(text)} is not text"),
            hint='write the text in quotes, such as comment("Door open")',
        )
        return
    project._comment = _Comment(text, at, parent)


def _report_elsewhere(project: RecordedProject) -> None:
    """Warn about a `Project(...)` in another file of the drawing that has devices or sheets too.

    `Panel(drawing)` in a test reads the file with the `Project(...)`, and such a file looks like a
    whole drawing there. `Panel` itself refuses a file with the title block alone.
    """
    at, file = project.declared_at, project.file
    if at is None or file is None or os.path.realpath(at.file) == os.path.realpath(file):
        return
    if any(at.file == x.where.file for x in (*project.devices, *project.sheets)):
        project.report(
            "project-elsewhere",
            at,
            problem=f"The project is declared in {path(at.file)}, and the drawing is {path(file)}.",
            hint=f"move the `Project(...)` to {path(file)}, and write `drawing = Project(...)` there. "
            "In a test, Panel(drawing) sees only the file with the `Project(...)` and what it imports",
            level="warning",
        )


def finish(project: RecordedProject) -> None:
    """Report what can only be decided once the whole file has run."""
    project.report_parts()
    _report_elsewhere(project)
    if project._comment is not None:
        _report_dangling(project, project._comment)
        project._comment = None
    for block in project._called:
        if not block._entered:
            project.report(
                "not-a-block",
                site(block.where, "called without `with`, so it records nothing"),
                hint=Hint(
                    "write it as a block: ",
                    Code(f"with {block.kind}({'' if isinstance(block, chain) else '...'}): ..."),
                ),
            )
    project.findings += project._clashes
    project._clashes = []
    project.report_colon_pins()
    report_labels(project)
    report_relays(project)
    # A finding that may explain a statement that `refuse()` left out is added once.
    seen = {(f.code, f.problem, f.frames) for f in project.findings}
    for found in project._related:
        if (found.code, found.problem, found.frames) not in seen:
            seen.add((found.code, found.problem, found.frames))
            project.findings.append(found)
    project._related = []
    leave_out_lost(project)
    report_untagged(project)
    _report_families(project)
    _name_again(project)
    used = _used_points(project)
    for wire_block in _wires(project):
        named = [p.name for p in wire_block.points if p.name]
        if named and (last := _last_windows(project, wire_block.header)):
            _report_named_windows(project, wire_block, last, lines_text(named))
        if wire_block.body or not named:
            continue
        if not any(p in used for p in wire_block.points):
            names = ", ".join(named)
            project.report(
                "unused-point",
                site(
                    wire_block.where,
                    f"nothing uses {names}",
                    named[0] if len(named) == 1 else "",
                ),
                hint=Hint(
                    "start a block from it with ",
                    Code(f"power({names})"),
                    ", pin a device to it, or give the wire a body",
                ),
            )


def _name_again(project: RecordedProject) -> None:
    """Write again each hint that names a part, now that every block has its host.

    A finding that another one explains by now goes away (`report_named`).
    """
    gone = {id(found) for found, _, explained in project._hints if explained()}
    hints = {id(found): hint for found, hint, _ in project._hints if id(found) not in gone}
    project.findings = [
        found.hinted(hints[id(found)]()) if id(found) in hints else found
        for found in project.findings
        if id(found) not in gone
    ]
    project._hints = []


# ── helpers ────────────────────────────────────────────────────────────


def _args(project: RecordedProject, name: str, count: int) -> list[Written]:
    """Return the text and position of each argument the running call was given."""
    frame = user_frame()
    found = call_args(project, frame, name) if frame is not None else None
    if frame is None or found is None or len(found) != count:
        return [Written()] * count
    return found


def _taken(
    project: RecordedProject, name: str, items: tuple[Any, ...]
) -> tuple[tuple[Any, ...], list[Written]]:
    """Return *items*, which the running call was given, and the text and position of each."""
    args = _args(project, name, len(items))
    return tuple(_kept(project, *each) for each in zip(items, args, strict=True)), args


def _kept(project: RecordedProject, item: Any, arg: Written) -> Any:
    """Return *item*, or a stand-in when it is what an `and`, an `or` or a `not` left of a device.

    The device has a finding (`ferrule.truth`), so the row reports nothing
    more. A name can stand for the False that a `not` made on another line.
    """
    if not project._asked:
        return item
    named = item is False and not (arg.text or "").startswith("not")
    made = named and any(ast.Not in asked.ops for asked in project._asked.values())
    return STAND_IN if made or project.lost_in(arg.at) else item


_PLACES = "a core, a terminal or a bank"

_BARE = {
    "power": "names a strip, and a circuit starts from one terminal",
    "feed": "names a strip, and a row ends on one terminal",
}
"""What `bare-strip` says about the verb of a row that names a whole strip."""


def _report_strip(project: RecordedProject, strip: Strip, label: Frame, lines: int = 1) -> None:
    """Report a row that names the whole *strip*, with the banks and free terminals to write.

    *lines* is how many lines the row has. The hint is written again once
    the file has run, so that it leaves out each terminal that a later row
    names, and finds the row's own ends.
    """
    rec = strip._rec

    def hint() -> Words:
        tied = _tied_parts(project, rec)
        near = _near(project, rec, tied, label.where) if tied else None
        return strip._whole_hint(_named_parts(project, rec), tied, near, lines)

    project.report_named("bare-strip", label, hint=hint)


def _row_lines(project: RecordedProject) -> int:
    """Return how many lines the row being recorded has, as its blocks say.

    A power() has a line for each source, and one for each pole of a source
    that is a part, such as a breaker. A wire whose header names a place
    for each line has that many. Any other wire keeps the lines of its parent.
    """
    for block in reversed(project._stack):
        match block:
            case PowerBlock():
                return sum(map(_source_width, block.sources))
            case WireBlock():
                widths = [len(item.places) for item in block.header if isinstance(item, Lines)]
                if widths:
                    return widths[-1]
            case SheetBlock():
                break
            case other:
                assert_never(other)
    return 1


def _source_width(source: Rail | Point | Element | Lines) -> int:
    """Return how many lines one source of a `power()` has, as the drawing declares it."""
    if isinstance(source, Lines):
        return len(source.places)
    if not isinstance(source, Element):
        return 1
    part = source.device.parts.get(source.part or "")
    if isinstance(part, Through):
        return len(part.nc if source.nc else part.poles) or 1
    return len(part.pins) or 1 if part is not None and part.role == "Source" else 1


def _element(
    project: RecordedProject, item: Ref | Device | Strip, verb: Verb, at: Where, arg: Written
) -> Element:
    place = arg.at or at
    if isinstance(item, Strip):
        label = _BARE.get(verb, "names a strip, and a row names one terminal or a bank")
        _report_strip(project, item, site(place, label), _row_lines(project))
        return to_element(Ref(item, None), verb, at=place, written=arg.text)
    element = to_element(item, verb, at=place, written=arg.text)
    check_element(project, item, element, verb)
    return element


def _leaves(group: Sequence[Any], arg: Written) -> list[tuple[Any, Written]]:
    """Return the items of *group*, and those inside its items, with how the row writes each."""
    args = arg.items
    if len(args) != len(group):
        # The row writes a name for the whole tuple.
        args = (Written(at=arg.at),) * len(group)
    found: list[tuple[Any, Written]] = []
    for item, one in zip(group, args, strict=True):
        found += _leaves(item, one) if isinstance(item, tuple | list) else [(item, one)]
    return found


def point_codes(group: Sequence[Any], arg: Written) -> list[Code]:
    """Return each point in *group* as the file writes it, once."""
    points = [leaf for leaf in _leaves(group, arg) if is_point(leaf[0])]
    return list(dict.fromkeys(written_code(*leaf) for leaf in points))


def _places_code(leaves: Sequence[tuple[Any, Written]]) -> Code | None:
    """Return how a row writes *leaves* in parentheses.

    Return None if one of them is not a place, or if a place is there twice.
    """
    places = [
        (item.device._rec, item.device._rec.spot(item.part), item.code)
        for item, _ in leaves
        if isinstance(item, TerminalRef) and item.part is not None
    ]
    apart = {(id(rec), part) for rec, part, _ in places}
    if not places or len(apart) != len(leaves):
        return None
    return lines_code(places, [arg.text for _, arg in leaves])


_ONCE = "name each place once, in parentheses"


def _report_nested(
    project: RecordedProject, group: tuple[Any, ...], at: Where, arg: Written
) -> bool:
    """Report a tuple or a list inside the tuple *group*. Return True if there is one."""
    if not any(isinstance(item, tuple | list) for item in group):
        return False
    places = _places_code(_leaves(group, arg))
    project.report(
        "bad-item",
        site(arg.at or at, "parentheses or brackets inside parentheses"),
        hint=Hint("write ", places) if places else "remove the inner parentheses or brackets",
    )
    return True


def _lines(
    project: RecordedProject,
    verb: Literal["wire", "feed"],
    group: tuple[Any, ...],
    at: Where,
    arg: Written,
) -> Lines:
    """Return the places that a row writes in parentheses, after reporting what is not one."""
    made = Lines([], arg.at or at, reported=_report_nested(project, group, at, arg))
    leaves = _leaves(group, arg)
    points = [written_code(*leaf) for leaf in leaves if isinstance(leaf[0], Rail | Point)]
    for item, one in leaves:
        place = one.at or at
        if isinstance(item, Ref | Device):
            made.places.append(to_element(item, verb, at=place, written=one.text))
        if isinstance(item, TerminalRef):
            continue
        made.reported = True
        text = one.text or _text(item)
        if isinstance(item, ScrewRef):
            _screw_item(project, made.places[-1], verb)
        elif isinstance(item, Rail | Point):
            project.report(
                "point-in-header",
                site(place, f"not {_PLACES}", text),
                hint=Hint("start from it with ", Code("power(", code_list(points), ")")),
            )
        elif isinstance(item, Strip):
            label = "names a strip, and each line needs a place of its own"
            _report_strip(project, item, site(place, label))
        elif isinstance(item, Ref | Device):
            if is_window(made.places[-1]):
                project.named.append(made.places[-1].device)
            line, code = New("A"), written_code(item, one)
            row = (
                Code("with power(", line, "): feed(", code, ")")
                if verb == "feed"
                else Code("with power(", line, "), wire(", code, "): ...")
            )
            named = Hint(
                "name the lines with `as ",
                Code("(", line, ", ", New("B"), ", ", New("C"), ")"),
                f"`, and give {text} a row of its own: ",
                row,
            )
            if verb == "wire":
                lead = f"if all the lines go through {text}, remove the parentheses. If not, "
                named = Hint(lead, named)
            project.report("bad-item", site(place, f"not {_PLACES}"), hint=named)
        elif isinstance(item, RefList | Cable):
            _bad_item(project, verb, item, place)
        else:
            label, hint = strip_method(item) or (f"not {_PLACES}", f"name {_PLACES} for this line")
            project.report("bad-item", site(place, label), hint=hint)
    return made


def _source_lines(
    project: RecordedProject, group: tuple[Any, ...], at: Where, arg: Written
) -> list[_Item]:
    """Return what `power()` starts from when an argument is the tuple *group*."""
    place = arg.at or at
    leaves = _leaves(group, arg)
    if not leaves:
        project.report(
            "power-empty",
            site(place, "no starting point"),
            hint="remove it, or name a starting point, such as power(DC_24V)",
        )
    if all(isinstance(item, TerminalRef | ScrewRef) for item, _ in leaves):
        nested = _report_nested(project, group, at, arg)
        places = [_element(project, item, "power", at, one) for item, one in leaves]
        return [Lines(places, place, reported=nested)] if places else []
    good = [isinstance(item, Rail | Point | Ref | Device) for item, _ in leaves]
    if any(good):
        earths = [item for item, _ in leaves if isinstance(item, Rail) and item.is_earth]
        # An earth rail can't stand beside the other lines without the parentheses either.
        beside = earths if len(earths) < len(leaves) else []
        lines = [written_code(*leaf) for leaf in leaves if leaf[0] not in beside]
        flat = Hint("write ", Code("power(", code_list(lines), ")"))
        project.report(
            "bad-item",
            site(place, "parentheses accept only a core, a terminal, a bank or a screw"),
            hint="remove the parentheses"
            if not all(good)
            else Hint(flat, ", and ", _ground_row(beside[0]))
            if beside
            else flat,
        )
    sources = [_source(project, item, at, one) for item, one in leaves]
    return [source for source in sources if source is not None]


def _endpoint(verb: Literal["load", "sense", "feed"], items: tuple[Any, ...]) -> None:
    project = current()
    at = where()
    items, args = _taken(project, verb, items)
    parent = project._stack[-1] if project._stack else None
    if isinstance(parent, PowerBlock | WireBlock):
        # Whatever goes wrong below, the row tried to feed this block.
        project._tried.add(parent)
    if spoiled(items) or dots(project, items, at, Written(items=tuple(args))):
        # A finding reports the item, and the row ends on nothing that the build can tell.
        leave_out(project, items, verb)
        _left_out(project, parent)
        return
    if project._locations:
        _in_location(project, f"{verb}()", at)
        leave_out(project, items, verb)
        return
    if not isinstance(parent, PowerBlock | WireBlock):
        project.report(
            "endpoint-outside-row",
            site(at, "not inside a power or wire block"),
            hint=Hint(
                "put it in the body of the block that feeds it: ",
                Code(f"with power(...): {verb}(...)"),
            ),
        )
        leave_out(project, items, verb)
        return
    item = items[0] if len(items) == 1 else None
    element: Element | Lines | Ground
    if isinstance(item, Rail) and item.is_earth and verb == "feed":
        element = Ground(item, args[0].at or at)
    elif isinstance(item, tuple) and (verb == "feed" or _all_places(item)):
        element = _lines(project, "feed", item, at, args[0])
        if verb != "feed":
            element.reported = True
            places = _places_code(_leaves(item, args[0]))
            ends = Code("feed(", places, ")") if places else f"feed(); {_ONCE}"
            project.report(
                "wrong-verb",
                site(element.where, f"cores, terminals or banks, and {_VERB_TAKES[verb]}"),
                hint=Hint("end the row on them with ", ends),
            )
    elif len(items) > 1 and _all_places(items):
        leaves = _leaves(items, Written(at=at, items=tuple(args)))
        ends = [to_element(i, "feed", at=one.at or at, written=one.text) for i, one in leaves]
        element = Lines(ends, at, reported=True)
        places = _places_code(leaves)
        fix = Hint("write ", Code("feed(", places, ")")) if places else _ONCE
        project.report(
            "endpoint-count",
            site(at, f"{len(items)} items, and a row ends on one"),
            hint=Hint(
                "if each place has a line of its own, ",
                fix,
                ". If one line goes to all of them, write one feed() for each",
            ),
        )
    elif isinstance(item, tuple) and any(
        isinstance(leaf, ScrewRef) for leaf, _ in _leaves(item, args[0])
    ):
        for leaf, one in _leaves(item, args[0]):
            if isinstance(leaf, ScrewRef):
                _element(project, leaf, verb, at, one)
        return
    elif len(items) != 1 or isinstance(item, tuple):
        count = len(item) if isinstance(item, tuple) else len(items)
        project.report(
            "endpoint-count",
            site(at, f"{count} items, and a row ends on one"),
            hint=f"write one {verb}() for each, in the body of the block that feeds it",
        )
        leave_out(project, items, verb)
        return
    elif not isinstance(item, Ref | Device | Strip):
        _bad_item(project, verb, item, args[0].at or at, args[0].text)
        return
    else:
        element = _element(project, item, verb, at, args[0])
    parent.body.append(
        Endpoint(verb, element, at, project.next_seq(), comment=_take_comment(project, parent))
    )


def _ground_row(rail: Rail, block: PowerBlock | None = None) -> Hint:
    """Return the words of a hint that say to write the line of earth *rail* as a row of its own.

    They show the whole row when one device in *block*, where the line
    stands beside others, has one earth pin.
    """
    named = {id(el.device): el.device for el in elements(block)} if block is not None else {}
    grounded = [rec for rec in named.values() if len(rec.earths) == 1]
    if len(grounded) != 1:
        return Hint("the ground line as a row of its own, which starts from ", rail.code)
    (rec,) = grounded
    end = rec.earth_code(rec.earths[0])
    row = Code("with power(", rail.code, "): feed(", end, ")")
    return Hint("the ground line as a row of its own: ", row)


def ground_hint(project: RecordedProject, rec: DeviceRec, pin: str) -> Hint | None:
    """Return the hint that grounds earth or shield pin *pin* of *rec*.

    It is None for any other pin, and when the drawing has several earth
    rails, because the hint can't know which rail is meant. In a drawing with
    no earth rail, the hint declares one first.
    """
    rails = earth_rails(project)
    if len(rails) > 1 or rec.pins[pin].function not in ("Earth", "Shield"):
        return None
    rail = rails[0].code if rails else Code(EARTH)
    declare = Hint() if rails else Hint("declare an earth rail, such as ", DECLARE_EARTH, ". ")
    if pin in rec.earths:
        row = Code("with power(", rail, "): feed(", rec.earth_code(pin), ")")
        # After the declaration, the next sentence starts with a capital letter.
        start = "a" if rails else "A"
        words = Hint(declare, start, " ground line starts at the earth rail: ", row)
        return Hint(words, ". Name the terminals and cores that it passes in a wire() header")
    name = json.dumps(rec.written(pin), ensure_ascii=False)
    pinned = Code(rec.code, f".pin({name}, ", rail, ")")
    words = Hint(declare, "no" if rails else "No", " row ends on a shield pin: write ", pinned)
    return Hint(words, ", or name the terminal in place of ", rail)


def _all_places(group: Sequence[Any]) -> bool:
    items = [item for item, _ in _leaves(group, Written())]
    return bool(items) and all(isinstance(item, TerminalRef) for item in items)


def _source(
    project: RecordedProject, item: Any, at: Where, arg: Written
) -> Rail | Point | Element | None:
    if isinstance(item, Rail | Point):
        return item
    if isinstance(item, Ref | Device | Strip):
        return _element(project, item, "power", at, arg)
    _bad_item(project, "power", item, arg.at or at, arg.text)
    return None


_RET_FIX = (
    "give ret= one rail, supply output, terminal, bank, cable core, device screw or named point, "
    "such as ret=DC_0V"
)


def _ret(
    project: RecordedProject, item: Any, at: Where, arg: Written
) -> Rail | Point | Element | None:
    """Return the point that `ret=` names, or None after reporting a value that is not one."""
    place = arg.at or at
    if isinstance(item, Rail | Point):
        return item
    if dots(project, item, at, arg):
        return None
    if not isinstance(item, Ref | Device):
        if isinstance(item, Strip):
            _report_strip(project, item, site(place, "names a strip, and ret= names one point"))
        elif isinstance(item, RefList):
            _bare_family(project, item, place)
        elif isinstance(item, tuple | list) and _leaves(item, arg):
            fix = [Code("ret=", code) for code in point_codes(item, arg)]
            project.report(
                "bad-item",
                site(place, "parentheses or brackets, and ret= accepts one point"),
                hint=Hint("write ", spread(fix, " or ")) if fix else _RET_FIX,
            )
        else:
            hint = item._bare("ret", _RET_FIX) if isinstance(item, Cable) else _RET_FIX
            label, hint = strip_method(item) or ("not a point", hint)
            project.report("bad-item", site(place, label), hint=hint)
        return None
    element = to_element(item, "power", at=place, written=arg.text)
    role = element.device.parts[element.part].role if element.part is not None else None
    if is_window(element):
        window_point(project, element, "ret=")
        return None
    if role not in (None, "Source", "Terminal"):
        project.report(
            "not-source",
            site(
                place,
                f"a {role} part, and ret= accepts only a Source, a rail, a terminal or a named point",
            ),
            hint=_RET_FIX,
        )
        return None
    check_element(project, item, element, "power")
    return element


def is_window(element: Element) -> bool:
    """Say whether *element* names a Window part."""
    return isinstance(element.device.parts.get(element.part or ""), Window)


def window_point(project: RecordedProject, element: Element, call: str) -> None:
    """Report *element*, a window that *call*, such as `ret=`, names as the end of a wire."""
    project.named.append(element.device)
    project.report(
        "window-point",
        site(element.where, f"a window, and {call} names the point where a wire ends"),
        hint=_role_fix("Window", element.words),
    )


def _header_item(
    project: RecordedProject,
    item: Any,
    where_in: str,
    *,
    allow_point: bool,
    at: Where,
    arg: Written,
) -> _Item | Windows | Or | And | None:
    if isinstance(item, Ref | Device | Strip):
        return _header_place(project, item, at, arg)
    if isinstance(item, tuple) and any(_sensor(leaf) for leaf, _ in _leaves(item, arg)):
        return _header_group(project, item, at, arg)
    if dots(project, item, at, arg):
        leave_out(project, [item])
        return None
    if isinstance(item, tuple):
        return _lines(project, "wire", item, at, arg)
    if isinstance(item, Or | And) and where_in == "wire":
        # A group reports its points only when a header reads it, because a `.pin()`
        # reads an And with other fixes.
        _header_points(project, item, "wire", at)
    if isinstance(item, Or):
        return _fresh(item)
    if isinstance(item, And):
        made = _fresh(item)
        assert isinstance(made, And)
        if item.end is not None and not isinstance(item.end, Rail | Point):
            # A terminal or a supply output after the contacts is the header's last place.
            made.items.append(_header_place(project, item.end, at, item.end_arg))
            made.end = None
        return made
    if isinstance(item, Rail | Point) and allow_point:
        return item
    if isinstance(item, Rail | Point):
        _point_in_header(project, item, arg.at or at, arg)
        return None
    _bad_item(project, where_in, item, arg.at or at, arg.text)
    return None


def _header_place(
    project: RecordedProject, item: Any, at: Where, arg: Written
) -> Element | Windows:
    """Return the part that one item of a header names, or the sensor that every line passes through."""
    element = _element(project, item, "wire", at, arg)
    return Windows([element], element.where, bare=True) if is_window(element) else element


def _header_group(
    project: RecordedProject, group: tuple[Any, ...], at: Where, arg: Written
) -> Windows | None:
    """Return the sensors that a header writes in parentheses, with a sensor or `...` for each line."""
    entries: list[Element | None] = []
    for item, one in [] if _report_nested(project, group, at, arg) else _leaves(group, arg):
        if item is not ... and _sensor(item) != code_of(item):
            codes = [_sensor(leaf) or "..." for leaf in group]
            project.report(
                "bad-item",
                site(one.at or at, "not the window of a sensor, and this group has one"),
                hint=Hint(
                    "a group with a sensor has a sensor or ... for each line. Write ",
                    Code("(", code_list(codes), ")"),
                    ", and name everything else before or after that group",
                ),
            )
            break
        entries.append(None if item is ... else _element(project, item, "wire", at, one))
    if len(entries) == len(group) and all(el is None or is_window(el) for el in entries):
        return Windows(entries, arg.at or at)
    leave_out(project, [group])
    return None


def _sensor(item: object) -> Code | None:
    """Return how a row names the window of the device of *item*, or None when it has no window."""
    if not isinstance(item, Ref | Device):
        return None
    rec = item._rec if isinstance(item, Device) else item.device._rec
    windows = [name for name, part in rec.parts.items() if isinstance(part, Window)]
    part = item.part if isinstance(item, Ref) else None
    if windows and (isinstance(item, ScrewRef) or part not in (None, *windows)):
        return rec.part_code(windows[0])
    return code_of(item) if windows else None


def dots(project: RecordedProject, item: object, at: Where, arg: Written) -> bool:
    """Say whether *item* is or has a `...` where none can stand, and report it once for each line of the file."""
    leaves = _leaves((item,), Written(items=(arg,)))
    place = next((one.at or at for leaf, one in leaves if leaf is ...), None)
    if place is None:
        return False
    seen = {(f.where.file, f.where.line) for f in project.findings if f.code == "stray-dots"}
    if (place.file, place.line) not in seen:
        project.report(
            "stray-dots",
            site(place, "not in parentheses beside a sensor, in a wire() header", "..."),
            hint="... is for a line that goes straight past a sensor around another line of the "
            "row: with power(L1, L2, L3), wire((CT1, ..., ...)): load(M1)",
        )
    return True


def _last_windows(project: RecordedProject, items: list[Any]) -> list[Windows]:
    """Take the sensors at the end of *items*, a header or a branch, out of it, and return them."""
    found: list[Windows] = []
    while items and isinstance(last := items[-1], Windows | And):
        found = (
            [last] if isinstance(last, Windows) else _last_windows(project, last.items)
        ) + found
        if isinstance(last, And) and last.items:
            break
        items.pop()
    project.named += [el.device for group in found for el in group.sensors]
    return found


def _report_named_windows(
    project: RecordedProject, block: WireBlock, last: list[Windows], names: str
) -> None:
    """Report *last*, the sensors at the end of *block*, because its `as` names follow them.

    A name stands for the end of a wire, and no wire ends at a sensor.
    """
    codes = [*map(code_of, block.header)]
    fix = "name the sensor before the last part of this header"
    if not codes or _has_point(block.header[-1]):
        # A branch that starts from a point would not pass a sensor before the Or.
        codes.append(Code(New("CB1")))
        fix = (
            f"remove {names}. Start each row that used it where this row starts, and name the "
            "sensor in its header. Or name the sensor before a part"
        )
    fix += ". There it measures all the current in the wire to that part: "
    codes[-1:-1] = [group.code for group in last]
    project.report(
        "window-name",
        site(last[0].where, f"no part between this sensor and {names}"),
        hint=Hint(fix, Code("with wire(", code_list(codes), f") as {names}: ...")),
    )


def _has_point(item: Any) -> bool:
    """Say whether a branch in *item* starts from a rail or a named point."""
    inside = item.branches if isinstance(item, Or) else item.items if isinstance(item, And) else ()
    return isinstance(item, Rail | Point) or any(map(_has_point, inside))


def _header_points(project: RecordedProject, group: Or | And, where_in: str, at: Where) -> None:
    """Report each rail or named point that *group* puts where a `wire()` header takes none.

    An Or branch may start at a point. An And may not, and it takes no
    point between or after its contacts. *where_in* is "Or" for a group
    that is a branch of an Or.
    """
    if isinstance(group, Or):
        for branch in group.branches:
            if isinstance(branch, Or | And):
                _header_points(project, branch, "Or", group.where)
        return
    first = group.items[0] if group.items else None
    if isinstance(first, Rail | Point) and where_in != "Or":
        _point_in_header(project, first, at, Written())
    for stray, arg in group.strays:
        _point_in_header(project, stray, arg.at or group.where, arg)
    if (
        isinstance(first, Rail | Point)
        and where_in == "Or"
        and any(map(_from_points, group.items[1:2]))
    ):
        text = _text(first)
        label = f"{text} leads nowhere, because each branch of the next Or starts from a point"
        project.report(
            "point-in-header",
            site(group.where, label),
            hint=Hint(
                "remove ", written_code(first, Written()), ", or start a branch from a device"
            ),
        )
    for inner in group.items:
        if isinstance(inner, Or | And):
            _header_points(project, inner, "And", group.where)
    if isinstance(group.end, Rail | Point):
        # Only `.pin()` reads a point after the contacts, as a return.
        text = group.end_arg.text or _text(group.end)
        kind = "rail" if isinstance(group.end, Rail) else "named point"
        code = written_code(group.end, group.end_arg)
        project.report(
            "point-in-header",
            site(group.end_arg.at or at, f"a {kind} after the contacts", text),
            hint=Hint(
                "remove ",
                code,
                ', or write the And in .pin() to switch a return, such as .pin("X2", And(K1.nc, ',
                code,
                "))",
            ),
        )


def _from_points(item: object) -> bool:
    """Say whether every line into *item* starts from a rail or a named point in it."""
    match item:
        case Rail() | Point():
            return True
        case And(items=[first, *_]):
            return _from_points(first)
        case Or(branches=[_, *_]):
            return not item.unread and all(map(_from_points, item.branches))
    return False


def _pin_problem(group: Or | And, top: bool) -> tuple[str, str] | None:
    """Return the first reason that *group* can't be an odd return, with its fix, or None.

    Only contacts in series can switch a return. A rail or named point may
    stand only after the last contact of the outermost And.
    """
    example = '.pin("X2", And(K1.nc, DC_0V))'
    if isinstance(group, Or):
        return (
            "an Or in the contacts of a switched return",
            'list the contacts in series, such as .pin("X2", And(K1.nc, K2.nc, DC_0V)). '
            "Draw contacts in parallel in a row of their own",
        )
    if group.dropped:
        return "", ""
    first = group.items[0] if group.items else None
    if top and isinstance(first, Rail | Point):
        return (
            "an And that starts at a point",
            f"start the And at the contact next to the pin, such as {example}",
        )
    points = [p for p, _ in group.strays]
    if not top:
        points += [p for p in (first, group.end) if isinstance(p, Rail | Point)]
    if points:
        kind = "rail" if isinstance(points[0], Rail) else "named point"
        return (
            f"a {kind} between the contacts of a switched return",
            f"keep one point, after the last contact, such as {example}",
        )
    for inner in group.items:
        if isinstance(inner, Or | And) and (found := _pin_problem(inner, False)) is not None:
            return found
    return None


def switched(project: RecordedProject, group: And, at: Where) -> Switched | None:
    """Return the odd return that *group* writes in `.pin()`, or None after a finding.

    The And lists the contacts from the pin, then the point that they
    switch the pin to, as in `.pin("X2", And(K1.nc, DC_0V))`.
    The pin connects to nothing after a finding. Each mistake in the And is
    one finding, and the first one found is reported.
    """
    from ferrule.device import _pin_target

    if windows := [el for el in _named(group) if is_window(el)]:
        window_point(project, windows[0], ".pin()")
        return None
    problem = _pin_problem(group, True)
    if problem is None and group.end is None:
        problem = (
            "an And with no point after its contacts",
            "end the And at the point that its contacts switch the pin to, "
            'such as .pin("X2", And(K1.nc, DC_0V))',
        )
    if problem is not None:
        message, hint = problem
        if message:
            # An item that is not a contact was reported when the And was made.
            project.report("pin-target", site(at, message), hint=hint)
        return None
    fresh = _fresh(group)
    assert isinstance(fresh, And)
    items = [i for i in fresh.items if not isinstance(i, Rail | Point | Windows)]
    end = _pin_target(project, group.end, group.end_arg.at or at, group.end_arg)
    return None if end is None else Switched(items, end, group.where)


def _fresh(item: Or | And) -> Or | And:
    """Return a copy of *item* that shares no Element with it, at any depth."""

    def each(inner: Any) -> Any:
        if isinstance(inner, Element):
            return replace(inner)
        if isinstance(inner, Lines):
            return replace(inner, places=[replace(el) for el in inner.places])
        if isinstance(inner, Windows):
            return replace(inner, entries=[el and replace(el) for el in inner.entries])
        return _fresh(inner) if isinstance(inner, And | Or) else inner

    made = copy.copy(item)
    if isinstance(made, And):
        made.items = [each(i) for i in made.items]
    else:
        made.branches = [each(b) for b in made.branches]
    return made


def _point_in_header(project: RecordedProject, item: Rail | Point, at: Where, arg: Written) -> None:
    text = arg.text or _text(item)
    code = written_code(item, arg)
    start = Hint("start from it with ", Code("power(", code, ")"))
    fix = Hint(start, ", or make it the first element of an Or branch")
    if isinstance(item, Rail) and item.is_earth:
        fix = Hint(start, ", or end the row on it with ", Code("feed(", code, ")"))
    project.report(
        "point-in-header",
        site(at, f"a {'rail' if isinstance(item, Rail) else 'named point'}, not a device", text),
        hint=fix,
    )


_BAD_ITEM_FIX = {
    "power": "start from a rail, a supply output or a named point, such as power(DC_24V)",
    "load": "name one device or part, such as load(C1.coil)",
    "sense": "name one device part, such as sense(PLC1.x[1])",
    "feed": "name one part that passes the power on, such as feed(C1.poles)",
}


def _bad_item(
    project: RecordedProject, verb: str, item: Any, at: Where, text: str | None = None
) -> None:
    if isinstance(item, RefList):
        _bare_family(project, item, at)
        return
    hint: Words = _BAD_ITEM_FIX.get(verb, "name a device or one of its parts, such as wire(PB1)")
    if isinstance(item, Cable):
        hint = item._bare(verb, hint)
    label = "not a device or one of its parts"
    if isinstance(item, Rail) and item.is_earth:
        label = f"an earth rail, and only feed() ends on one, not {verb}()"
        hint = Hint("end the row on it with ", Code("feed(", item.code, ")"))
    elif isinstance(item, Rail) and verb == "feed":
        label = "a line of a supply, and feed() accepts only an earth rail"
        hint = "end the row on a terminal, or on a part that passes the power on, such as feed(C1.poles)"
        if item.neutral:
            hint = Hint(
                "for the return of a load, write ",
                Code("ret=", item.code),
                " in the power() of its row. To ground the neutral, start a row from it: ",
                Code("with power(", item.code, "): feed(", _earth_code(project), ")"),
            )
    if method := strip_method(item):
        label, hint = method
    if isinstance(item, list) and _all_places(item):
        label = "a list, and a row writes places in parentheses"
        places = _places_code(_leaves(item, Written()))
        if places is None:
            hint = _ONCE
        elif verb in ("load", "sense"):
            hint = Hint("end the row on them with ", Code("feed(", places, ")"))
        elif verb in ("feed", "power"):
            hint = Hint("write ", Code(f"{verb}(", places, ")"))
        else:
            hint = Hint("write ", places)
    project.report("bad-item", site(at, label), hint=hint)


def _earth_code(project: RecordedProject) -> Code:
    """Return the first earth rail of the drawing in the code of a hint, or `PE` with none."""
    return next((rail.code for rail in earth_rails(project)), Code(EARTH))


def _bare_family(project: RecordedProject, item: RefList, at: Where) -> None:
    """Note a family of parts written without an index, such as `M1.aux` for two aux contacts.

    `finish()` reports it. A later declaration can fit the device to a host,
    and the hint then names the parts as rows write them on that host.
    """
    rec = item.device._rec
    owners = [rec.names.get(key, (rec, key)) for key in family_members(item.device, item.name)]
    # The row names no part, so the family's pins are left to the finding.
    for owner, part in owners:
        project.covered += [(owner, pin) for pin in owner.parts[part].pin_names]
    project.named += [owner for owner, _ in owners]
    project._families.append((item, len(owners), at))


def _report_families(project: RecordedProject) -> None:
    """Report each family that a row wrote without an index, with the names that rows use."""
    for item, count, at in project._families:
        # A family that the type declares with `Each` stays indexed with one member.
        names = family_hint(item.device, item.name)
        hint = Hint("write " if count == 1 else "name one of them: ", names)
        parts = "part" if count == 1 else "parts"
        project.report(
            "bare-family",
            site(at, f"{py_name(item.device.tag)}.{item.name} names {count} {parts}"),
            hint=hint,
        )
    project._families = []


_ROLE_VERB = {
    "Load": "load",
    "Transform": "load",
    "Input": "sense",
    "Source": "power",
    "Through": "wire",
}


def _part_type_fix(role: str, item: Code, text: str) -> Hint:
    """Return the hint for *item* in a call of the part type with *role*, as a row names it."""
    if role in _ROLE_VERB:
        return Hint("in a row, write ", Code(f"{_ROLE_VERB[role]}(", item, ")"))
    match role:
        case "Port":
            cable = Code('Cable("eth1", ends=(', item, ", ...))")
            return Hint("join its port to another with a Cable: ", cable)
        case "Reference":
            return Hint(
                "connect the pins of a Reference part with .pin() in the device's declaration"
            )
        case _:
            ways = [Code(f"{verb}(", item, ")") for verb in ("wire", "load", "sense")]
            return Hint("in a row, write ", spread(ways, last=" or "), f", by what {text} does")


def part_type(
    kind: str, role: str, items: Sequence[Any], index: int, inner: object = None
) -> PartError:
    """Report a part type called on something that is not a pin name, such as Load(R1).

    Return the mistake too, for the part that keeps it.

    *kind* is the name of the part type that was called, and *role* is its role,
    or "Pin". *items* are the arguments of the call, and the one at *index* is
    not a pin. *inner* is the item inside that argument that is not a pin, when
    the argument is a pole written as a tuple, such as R1 in `("1L1", R1)`.
    While a file records, this adds a finding at the call and the run goes on.
    Outside a recording it raises TypeError.
    """
    bad = items[index] if inner is None else inner
    project = _active.get()
    if project is None:
        raise TypeError(f"{kind}() accepts pin names, not {_text(bad)}.")
    at = where()
    if inner is None:
        arg = _args(project, kind, len(items))[index]
        text, code = arg.text or _text(bad), written_code(bad, arg)
    else:
        text, code = _text(bad), code_of(bad)
    parent = project._stack[-1] if project._stack else None
    if isinstance(parent, PowerBlock | WireBlock):
        # The row tried to feed this block, so the block is not reported as empty.
        project._tried.add(parent)
        hint = _part_type_fix(role, code, text)
    else:
        poles = {"Contact": 'Contact(no=("13", "14"))', "Through": 'Through("1", "2")'}
        example = poles.get(kind, f'{kind}("A1")')
        hint = f"give pin names as strings, such as {example}"
    label = f"{kind} declares a part of a device type, and accepts only pin names"
    err = PartError(kind, label, hint, where=at, code="part-type")
    project.report_part(err)
    return err


def _role_fix(role: str, item: Code) -> Hint:
    """Return the hint for *item*, a part with *role* in a verb that doesn't take the role."""
    match role:
        case "Load" | "Transform" | "Input":
            return Hint("end the row on it with ", Code(f"{_ROLE_VERB[role]}(", item, ")"))
        case "Terminal":
            return Hint("end the row on it with ", Code("feed(", item, ")"))
        case "Source":
            return Hint("start from it with ", Code("power(", item, ")"))
        case "Window":
            return Hint(
                "pass the line through it in a wire() header, ", Code("with wire(", item, "): ...")
            )
        case "Through":
            return Hint(
                "put it in a wire() header, ",
                Code("with wire(", item, "): ..."),
                ", or end the row on it with ",
                Code("feed(", item, ")"),
            )
        case "Port":
            cable = Code('Cable("eth1", ends=(', item, ", ...))")
            return Hint("join it to another port with a Cable: ", cable)
        case _:
            return Hint("no row names it; connect its pins with .pin() in the device's declaration")


_VERB_TAKES = {
    "wire": "a wire() header takes only parts that current passes through",
    "power": "power() starts only from a Source, a rail, a named point, a terminal or a part that "
    "a row feeds",
    "load": "load() takes only a Load or a Transform",
    "sense": "sense() takes only an Input",
    "feed": "feed() takes only a part that passes the power on",
}
_ROLE_CODE = {
    "wire": "not-through",
    "power": "not-source",
    "load": "wrong-verb",
    "sense": "wrong-verb",
    "feed": "wrong-verb",
}


def _owner(rec: DeviceRec, name: str) -> tuple[DeviceRec, str]:
    """Return the device and part that *name* names on *rec*, a block's part included."""
    return rec.names.get(name, (rec, name))


def _named_part(rec: DeviceRec, name: str) -> Part:
    """Return the part that *name* names on *rec*, a block's part included."""
    owner, key = _owner(rec, name)
    return owner.parts[key]


def check_element(
    project: RecordedProject, item: Ref | Device, element: Element, verb: Verb
) -> None:
    """Report a part that *verb* doesn't take, a side that is missing or misused, or an empty label.

    *element* is what *item* means in the row.
    """
    if element.screw is not None:
        if verb != "power" and not (verb == "feed" and element.earth is not None):
            _screw_item(project, element, verb)
        return
    rec = element.device
    if element.doubt is not None:
        _report_doubt(project, element, element.doubt)
        return
    if element.part is None:
        project.report_named(
            "no-default",
            site(
                element.where,
                f"{rec.type if element.relay is None else element.relay.name} has no default "
                f"part for {verb}()",
            ),
            hint=lambda: _no_default(rec, verb, element.relay),
            # The finding about a lost relay explains why its socket has no part of its own. The
            # relay is either not on the socket, or it is on another device too.
            explained=lambda: (
                not rec.parts
                and bool(rec.names or rec.missing)
                and all(rec.shares(owner) for owner, _ in rec.names.values())
            ),
        )
        return
    part = rec.parts[element.part]
    if part.role not in ROLES[verb]:
        kind = "core" if isinstance(part, Core) else f"{part.role} part"
        if isinstance(part, Window):
            kind = "window"
        lead: Words = ""
        if element.bare and verb in ("load", "feed") and _window_in_wire(rec):
            place = "name it in the wire() header of the row whose line it measures, with "
            lead = Hint(place, Code("wire(", rec.code, ")"), ", or ")
        if isinstance(part, Window) or lead:
            project.named.append(rec)
        row = [] if verb == "wire" else project._stack[-1:]
        project.report_named(
            _ROLE_CODE[verb],
            site(element.where, f"a {kind}, and {_VERB_TAKES[verb]}"),
            hint=lambda: Hint(
                lead,
                _tie(project, row, element)
                or _side_fix(item, element)
                or _role_fix(
                    part.role,
                    _plain(element)
                    if _on_block(element) or (element.nc and not isinstance(part, Through))
                    else element.words,
                ),
            ),
        )
    elif isinstance(part, Through):
        if element.part.split("[")[0] in rec.missing and not (
            part.nc if element.nc else part.poles
        ):
            # The finding about a block explains why the device has no such contact.
            pass
        elif (element.nc or element.no) and not part.contact:
            state = "closed" if element.nc else "open"
            project.report_named(
                "no-nc" if element.nc else "no-no",
                site(element.where, f"not a contact, so it has no normally {state} side"),
                hint=lambda: _no_side_fix(element),
            )
        elif element.nc and not part.nc:
            project.report_named(
                "no-nc",
                site(element.where, "no normally closed side"),
                hint=lambda: _open_only(element),
            )
        elif not element.nc and not part.poles:
            project.report_named(
                "no-no",
                site(element.where, "normally closed only"),
                hint=lambda: Hint("write ", _sided(element, ".nc")),
            )
        elif part.two_sided and not (element.nc or element.no):
            project.covered += [(rec, pin) for pin in part.pin_names]
            project.sideless.add((id(rec), element.part))
            project.report_named(
                "contact-side",
                site(
                    element.where, "a contact with an NO and an NC side, and the row names neither"
                ),
                hint=lambda: Hint("write ", spread(_side_codes(item, element), last=" or ")),
            )
    elif element.nc:
        # In a group, wire(CT1) would go around the other lines too.
        lead, end = ("", "") if isinstance(part, Window) else (f"{verb}(", ")")
        project.report_named(
            "no-nc",
            site(element.where, f"{_mark(element)} on a part that is not a contact"),
            hint=lambda: Hint(_removed(element), Code(lead, _plain(element), end)),
        )
    if isinstance(part, Window):
        if element.labels:
            project.report(
                "label-window",
                site(element.where, "wire number on a window, and the wire only passes through it"),
                hint='write the number on the part that the wire leaves, such as CB3("T1")',
            )
        else:
            stated = element.details.stated
            project.findings += [misplaced_detail(k, "a window", v.where) for k, v in stated]
    elif any(label == "" for label in element.labels):
        project.report(
            "label-empty",
            site(element.where, "empty wire number"),
            hint='write one number per line, separated by commas, such as C1("L4,L5,L6")',
        )


def _tie(project: RecordedProject, row: Sequence[object], end: Element) -> Hint | None:
    """Return the hint for a row straight from one minus output to another one, *end*, or None.

    *row* holds the block that the row ends in.
    """
    match row:
        case [PowerBlock(sources=[Element() as start])] if start.device is not end.device:
            rec, pin = start.device, _minus_pin(start)
        case _:
            return None
    if pin is None or _minus_pin(end) is None:
        return None
    bank = "end a row from each of the two minus outputs on one bank"
    if _pinned(project, rec, pin) is not None:
        return Hint(bank)
    name = json.dumps(rec.written(pin), ensure_ascii=False)
    # A wire number on *end* would be a second name for the point that the two outputs share.
    minus = end.plain_code if "(" in (end.written or "") else end.words
    return Hint("write ", Code(rec.code, f".pin({name}, ", minus, ")"), f", or {bank}")


def _side_fix(item: object, element: Element) -> Hint | None:
    """Return the hint for a two-sided contact that a load() or a sense() names with no side, or None."""
    part = element.device.parts.get(element.part or "")
    plain = not (element.nc or element.no) and isinstance(item, Ref | Device)
    if not (plain and isinstance(part, Contact) and part.two_sided):
        return None
    no, nc = _side_codes(item, element)
    return Hint(
        "put one of its sides in a wire() header, ",
        Code("with wire(", no, "): ..."),
        " or ",
        Code("with wire(", nc, "): ..."),
        ", or end the row on it with ",
        Code("feed(", no, ")"),
    )


def _minus_pin(element: Element) -> str | None:
    """Return the pin that *element* names when it is the minus output of a supply, else None."""
    part = element.device.parts.get(element.part or "")
    return part.pin_names[0] if isinstance(part, Source) and part.minus else None


def _window_in_wire(rec: DeviceRec) -> bool:
    """Say whether the bare name of *rec* means its window in a wire() header."""
    name = default_part(rec, "wire")
    return isinstance(name, str) and isinstance(rec.parts.get(name), Window)


def _no_side_fix(element: Element) -> Hint:
    """Return the hint for a side on *element*, a part that is no contact, such as a contactor's poles.

    It lists the contacts of the device that have the side, because the row can mean one of them.
    """
    hint = Hint(_removed(element), _plain(element))
    call = labels_code(element.labels, element.details)
    contacts = contact_names(element.device, nc=not element.no, call=call)
    kind = "NO" if element.no else "NC"
    return hint if contacts is None else Hint(hint, f", or name an {kind} contact: ", contacts)


def _side_codes(item: Ref | Device, element: Element) -> list[Code]:
    """Return the NO side and the NC side of the two-sided contact that *item* means, as a row writes them.

    The names are those of the row when each of them means this contact with
    its side. The name of a family, or of a device, can mean another contact
    with `.nc`.
    """
    ref = item if isinstance(item, Ref) else Ref(item, None)
    call = labels_code(ref.labels, ref.details)
    row = None if _on_block(element) else element.in_row
    codes: list[Code] = []
    for side in ("no", "nc"):
        meant = _element_of(ref._with(side), "wire", None, None)
        if (meant.device, meant.part) != (element.device, element.part):
            break
        codes.append(meant.code if row is None else Code(row.with_side(f".{side}")))
    else:
        return codes
    owner = element.device
    sides = [each for each in owner.contacts_in(None) if each.part == element.part]
    named = isinstance(ref, ContactRef) and ref.named is not None
    return [Code(each.by_number if named else each.code, call) for each in sides]


def _open_only(element: Element) -> Hint:
    """Return the hint for `.nc` on *element*, a contact with an NO side alone."""
    end = " for its normally open side, or use a contact with an NC side"
    return Hint("write ", _plain(element), end)


def closed_hint(item: object) -> Callable[[], Words]:
    """Return the hint for the running `not` on *item*: its `.nc`, or what a `.nc` on it says."""
    fix: Words = "remove the `not`"
    if isinstance(item, _Group):
        fix = _EACH_NC
    elif isinstance(item, Rail | Point | TerminalRef | ScrewRef):
        fix = Hint("remove the `not` and write ", receiver(item.code))
    elif isinstance(item, Ref | Device):
        ref = item if isinstance(item, Ref) else Ref(item, None)
        if (turned := by_position(ref, nc=True)) is not None:
            fix, _ = turned
            return lambda: fix
        side = ref._with("nc")
        if has_its_side(side) and _element_of(side, "wire", None, None).doubt is None:
            fix = Hint("write ", respelled(ref, ref.plain_code, ".nc"))
        else:
            element = _element_of(side, "wire", None, f"not {receiver(ref.code)}")
            return lambda: _no_closed(element)
    return lambda: fix


def _no_closed(element: Element) -> Words:
    """Return the hint for `.nc` on *element*, which names no one NC contact."""
    part = element.device.parts.get(element.part or "")
    if element.doubt is not None:
        return contacts_hint(meant_sides(element))
    if isinstance(part, Through) and part.contact:
        return _open_only(element)
    return "remove the `not`" if part is None else _no_side_fix(element)


def _report_doubt(project: RecordedProject, element: Element, doubt: Doubt) -> None:
    """Report a row whose words do not fit one contact of the device, and list the contacts.

    The hint names them as rows do once the file has run. The pins of the
    contacts are left to this finding.
    """
    rec, nc = element.device, element.nc
    sides = meant_sides(element)
    project.covered += side_pins(sides)
    project.named += [side.owner for side in sides]
    name = element.text.removesuffix(".nc")
    wrote = "has .no" if element.no else "has no .nc"
    if doubt.named is not None:
        named = doubt.named

        def other_way() -> Hint:
            call = labels_code(element.labels, element.details)
            codes = [
                Code(s.by_number, call) for s in sorted(doubt.sides, key=lambda s: s.nc != named.nc)
            ]
            state = "open" if named.nc else "closed"
            return Hint("write ", codes[0], ", or ", codes[-1], f" for its normally {state} side")

        closed = f"closed, and the row {wrote}" if named.nc else "open, and the row has .nc"
        project.report_named(
            "no-no" if named.nc else "no-nc",
            site(element.where, f"{named.spans} is normally {closed}"),
            hint=other_way,
        )
        return
    turned = any(side.turn is not None for side in sides)
    kind = "" if turned else "NC " if nc else "NO "
    kinds = {side.delay is None for side in contact_sides(rec, None, element.relay)}
    if doubt.family is None and len(kinds) > 1:
        tag = rec.tag if element.relay is None else element.relay.name
        project.report_named(
            "bare-family",
            site(element.where, f"{tag} has timed contacts and instant ones"),
            hint=lambda: contacts_hint(doubt.sides, "name the one that the row means: "),
        )
        return
    if doubt.index is not None:
        project.report_named(
            "bare-family",
            site(element.where, several_at(rec, doubt, nc)[0]),
            hint=lambda: several_at(rec, doubt, nc)[1],
        )
        return
    if doubt.sides:
        project.report_named(
            "bare-family",
            site(element.where, f"{name} names {len(doubt.sides)} {kind}contacts"),
            hint=lambda: contacts_hint(doubt.sides),
        )
        return
    if doubt.family in rec.missing:
        # The finding about a block explains why the device has no such contact.
        return
    project.report_named(
        "no-nc" if nc else "no-no",
        site(element.where, f"{name} has no {kind}contact"),
        hint=lambda: contacts_hint(meant_sides(element)),
    )


def _screw_item(project: RecordedProject, element: Element, verb: Verb) -> None:
    """Report a screw that a row names outside `power()`, with the part that has the screw."""
    rec = element.device
    pin = element.screw or ""
    project.covered.append((rec, pin))
    if element.earth is not None:

        def hint_of_earth() -> Hint:
            pin_code = rec.earth_code(pin)
            end = Hint("end the row on it with ", Code("feed(", pin_code, ")"))
            if verb != "wire":
                return end
            return Hint(end, ", and go on from there with ", Code("power(", pin_code, ")"))

        label = f"an earth pin, and only feed() ends a row on one, not {verb}()"
        if verb == "feed":
            label = "an earth pin, which takes a row of its own"
        project.report_named(
            "bad-item",
            site(element.where, label),
            hint=hint_of_earth,
        )
        return

    def hint() -> Hint:
        if verb == "feed" and (ground := ground_hint(project, rec, pin)) is not None:
            return ground
        ways: tuple[Verb, ...] = ("wire",) if verb == "wire" else ("load", "sense", "feed")
        fits = {
            (way, name): [
                Code(f"{way}(", rec.part_code(name), rec.side_mark(name, nc), ")") for nc in sides
            ]
            for way in ways
            for name, part in rec.parts.items()
            if part.role in ROLES[way] and (sides := _sides_at(part, pin, way))
        }
        fit = spread(next(iter(fits.values())), last=" or ") if len(fits) == 1 else None
        if verb == "wire":
            start: Words = Hint("write ", fit) if fit is not None else "name a part of the device"
            power_at = Code("power(", element.words, ")")
            return Hint(start, ", or start a row from the screw with ", power_at)
        if (decl := _pinned(project, rec, pin)) is not None:
            match decl.target:
                case Element(part=str(on)) as place if place.device.parts[on].role == "Terminal":
                    ends = Code("feed(", place.code, ")")
                    return Hint("end the row where .pin() connects the screw, with ", ends)
            return Hint(f"a .pin() connects this screw already, so remove the {verb}()")
        if fit is not None:
            return Hint("write ", fit)
        # Many parts can share a screw, such as the common of the outputs of a PLC.
        name = json.dumps(rec.written(pin), ensure_ascii=False)
        names = ". NAME is the terminal that the row ends on, or the `as` name of its wire"
        return Hint("connect the screw with ", Code(rec.code, f".pin({name}, NAME)"), names)

    project.report_named(
        "bad-item",
        site(element.where, "a screw, and only power(), ret= and .pin() accept a screw"),
        hint=hint,
    )


def _sides_at(part: Part, pin: str, verb: Verb) -> list[bool]:
    """Return the sides of *part* that *verb* can take *pin* on: True for NC, and False for any other."""
    if not isinstance(part, Through):
        return [False] if pin in part.pin_names else []
    # A row that ends on a contact lands on its line side, so its other side takes no row.
    ends = slice(1) if verb == "feed" else slice(2)
    return [
        nc
        for nc, poles in ((False, part.poles), (True, part.nc))
        if any(end.name == pin for pole in poles for end in pole[ends])
    ]


def _pinned(project: RecordedProject, rec: DeviceRec, pin: str) -> PinDecl | None:
    """Return the first `.pin()` that connects *pin* of *rec*, or None."""
    return next((d for d in project.pin_decls if d.device is rec and pin in d.pins), None)


def _on_block(element: Element) -> bool:
    """Say whether the row names *element* on a block, where rows name it on the host."""
    return (element.via_device or element.device).named_on is not None


def _sided(element: Element, side: str) -> Code:
    """Return the part that *element* means as the row writes it, with *side*: `.nc` or nothing.

    Rows name the part of a block on its host, whatever the row writes.
    """
    assert element.part is not None
    row = element.in_row
    if row is not None and not _on_block(element):
        return Code(row.with_side(side))
    on_host = element.device.part_code(element.part)
    code = on_host if _on_block(element) else element.plain_code
    return Code(code, side, labels_code(element.labels, element.details))


def _plain(element: Element) -> Code:
    """Return the part that *element* means as the row writes it, without a side."""
    if _on_block(element) or element.nc or element.no:
        return _sided(element, "")
    return element.words


def _mark(element: Element) -> str:
    """Return what the file writes on *element* for its side: `.nc`, `.no`, or `~` or `not` by mistake."""
    if element.no:
        return ".no"
    return next((mark for mark in ("~", "not") if (element.written or "").startswith(mark)), ".nc")


def _removed(element: Element) -> str:
    """Return the start of the hint that takes `_mark()` off *element*."""
    mark = _mark(element)
    return f"remove {({'~': 'the ~', 'not': 'the `not`'}).get(mark, mark)} and write "


def _no_default(rec: DeviceRec, verb: Verb, relay: Relay | None) -> Hint:
    """Return the hint for a row that names *rec*, or its *relay*, bare when no part is the default."""
    names = list(rec.names) or list(rec.parts)
    if relay is not None:
        names = list(relay.parts)
    if not names:
        need = "give it a contact in its declaration" if rec.contacts else "give its type a part"
        return Hint(f"{rec.called} has no part to name; {need}")
    fitting = [n for role in ROLES[verb] for n in names if _named_part(rec, n).role == role]
    parts: list[Words] = [quoted_index(n) for n in names]
    if relay is not None:
        parts = [relay.spot(n).removeprefix(".") for n in names]
    if rec.named_on is not None:
        # Rows name the parts of a block on its host.
        parts = [owner.part_code(key) for owner, key in (_owner(rec, n) for n in names)]
    listed = Hint("; its parts are ", spread(parts))
    load = meant_load(rec, relay) if verb in ("feed", "sense") else None
    lead: Words = ""
    if load is not None:
        owner, key, _ = load
        bare = rec.code if relay is None else relay.code
        name = bare if rec.named_on is None else owner.part_code(key)
        lead = Hint("end the row with ", Code("load(", name, ")"), f" for its {key.split('[')[0]}")
    if not fitting:
        return Hint(lead or f"no part of it goes in {verb}()", listed)
    owner, key = _owner(rec, fitting[0])
    lead = Hint(lead, ", or ") if lead else ""
    part = owner.parts[key]
    mark = part.mark(not part.poles) if isinstance(part, Through) else ""
    return Hint(lead, "name the part, such as ", Code(owner.part_code(key), mark), listed)


def _in_location(project: RecordedProject, what: str, at: Where) -> None:
    project.report(
        "row-in-location",
        site(at, f"{what} inside the Location block for {project._locations[-1].name}"),
        hint="close the Location block, and put the row in a Sheet",
    )


def _take_comment(project: RecordedProject, parent: object) -> str | None:
    pending = project._comment
    if pending is not None and pending.parent is parent:
        project._comment = None
        return pending.text
    return None


def _dangling(project: RecordedProject, parent: object) -> None:
    pending = project._comment
    if pending is not None and pending.parent is parent:
        _report_dangling(project, pending)
        project._comment = None


def _report_dangling(project: RecordedProject, pending: _Comment) -> None:
    project.report(
        "comment-dangling",
        site(pending.where, "no row after it"),
        hint="put it directly above the power, wire, load, sense or feed that it describes",
        level="warning",
    )


def _used_points(project: RecordedProject) -> set[Point]:
    # A statement that a finding left out may use a point too.
    used: set[Point] = set(project.left_out.points)

    def header(items: Sequence[Any]) -> None:
        for item in items:
            if isinstance(item, Point):
                used.add(item)
            elif isinstance(item, Or):
                header(item.branches)
            elif isinstance(item, And):
                header(item.items)

    # Every block, including one outside a sheet (a finding already says so).
    for block in project._blocks:
        if isinstance(block, PowerBlock):
            used.update(s for s in [*block.sources, block.ret] if isinstance(s, Point))
        else:
            header(block.header)
    # A power() written without `with` names its points too. A finding says so,
    # and calling those points unused as well would only confuse.
    for called in project._called:
        if isinstance(called, power) and not called._entered:
            used.update(s for s in [*called._sources, called._ret] if isinstance(s, Point))
    for decl in project.pin_decls:
        if isinstance(decl.target, Switched):
            header([*decl.target.items, decl.target.end])
        elif isinstance(decl.target, Point):
            used.add(decl.target)
    return used


def elements(item: PowerBlock | WireBlock | Endpoint) -> Iterator[Element]:
    """Yield every part that *item* and the blocks inside it name, in source order."""
    match item:
        case PowerBlock():
            for source in item.sources:
                yield from _named(source)
            if item.ret is not None:
                yield from _named(item.ret)
            for inner in item.body:
                yield from elements(inner)
        case WireBlock():
            for each in item.header:
                yield from _named(each)
            for inner in item.body:
                yield from elements(inner)
        case Endpoint():
            yield from _named(item.element)
        case other:
            assert_never(other)


def _named(
    item: Rail | Point | Element | Lines | Windows | Ground | Or | And,
) -> Iterator[Element]:
    """Yield the parts that one item of a header, a `power()` or an end names."""
    match item:
        case Element():
            yield item
        case Lines():
            yield from item.places
        case Windows():
            yield from item.sensors
        case Or():
            for branch in item.branches:
                yield from _named(branch)
        case And():
            for each in item.items:
                yield from _named(each)
        case Rail() | Point() | Ground():
            return
        case other:
            assert_never(other)


def _all_blocks(project: RecordedProject) -> list[PowerBlock | WireBlock]:
    """Return every block of the file, with those that a finding spoils."""
    # The order of the set does not matter: callers collect names or search for one row.
    return [*project._blocks, *project._spoiled]


def _named_parts(project: RecordedProject, rec: DeviceRec) -> set[str]:
    """Return the parts of *rec* that a row, a `power()`, a `ret=` or a `.pin()` names.

    A row that a finding spoils counts too. Once that row is fixed, it names
    the part again.
    """
    found = [el for block in _all_blocks(project) for el in elements(block)]
    for decl in project.pin_decls:
        if isinstance(decl.target, Element):
            found.append(decl.target)
        elif isinstance(decl.target, Switched):
            found += [el for item in [*decl.target.items, decl.target.end] for el in _named(item)]
    return {el.part for el in found if el.device is rec and el.part is not None}


def _tied_parts(project: RecordedProject, rec: DeviceRec) -> set[str]:
    """Return the parts of *rec* that `.mount()` ties to a pin of a device plugged into it."""
    return {
        socket
        for found in pair(project.mounts).pairs
        if found.socket is rec
        for socket, _ in found.pins()
    }


def _near(project: RecordedProject, rec: DeviceRec, tied: set[str], at: Where) -> str | None:
    """Return the terminal of *rec* that `.mount()` ties to an end of the row at *at*, or None.

    A row `with wire(PB2, ZL1): sense(PLC1.x[2])` means `ZL1.X2`, the
    terminal that the cable ties to that input. The ends of the row are the
    items of its header and the ends in its body. Return None when no
    terminal in *tied* reaches one of them through the mounts.
    """
    row = _row_at(project, rec, at)
    if row is None:
        return None
    mounted = pair(project.mounts).pairs
    find = _joined([((id(p.socket), s), (id(p.plug), q)) for p in mounted for s, q in p.pins()])
    ends = {
        find((id(el.device), pin.name))
        for el in row
        if el.device is not rec and el.part is not None and el.part in el.device.parts
        for pin in el.device.parts[el.part].pins
    }
    return next((key for key in rec.separate if key in tied and find((id(rec), key)) in ends), None)


def _row_at(project: RecordedProject, rec: DeviceRec, at: Where) -> list[Element] | None:
    """Return the items of the wire whose header or end names the whole *rec* at *at*, or None."""
    for block in _all_blocks(project):
        if not isinstance(block, WireBlock):
            continue
        ends = [end for end in block.body if isinstance(end, Endpoint)]
        items = [el for item in block.header for el in _named(item)]
        items += [el for end in ends for el in _named(end.element)]
        if any(el.device is rec and el.part is None and el.where == at for el in items):
            return items
    return None


_Pin = tuple[int, str]
"""A pin as `_near` joins pins: the id of its device and the pin's name."""


def _joined(pairs: list[tuple[_Pin, _Pin]]) -> Callable[[_Pin], _Pin]:
    """Return a function that gives each pin the first pin of the group that *pairs* join."""
    parent: dict[_Pin, _Pin] = {}

    def find(node: _Pin) -> _Pin:
        while parent.get(node, node) != node:
            node = parent[node]
        return node

    for a, b in pairs:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    return find


def _wires(project: RecordedProject) -> list[WireBlock]:
    return [b for b in project._blocks if isinstance(b, WireBlock)]


def code_of(item: Any) -> Code:
    """Return *item*, which a row or a `.pin()` names, in the code of a hint."""
    if isinstance(item, Ref | GroupRef | Rail | Point | Element | Windows):
        return item.code
    if isinstance(item, Device | Strip | Cable):
        return item._rec.code
    if isinstance(item, Lines):
        return Code("(", code_list([code_of(place) for place in item.places]), ")")
    return Code(_text(item))


def written_code(item: Any, arg: Written) -> Code:
    """Return *item* as the file writes it, for a hint that replaces it.

    When the file writes no words of its own for it, as in a tuple that has a
    name, it is `code_of()` the item.
    """
    if not arg.text:
        return code_of(item)
    if not isinstance(item, Rail | Point | TerminalRef | ScrewRef) or not is_marked(arg.text):
        return Code(arg.text)
    # Without the `.nc` or the `~` that a finding reports on what is no contact.
    at = arg.at or Where("", 0)
    row = row_name(arg.text, at, sided=True, labeled=False, called=None)
    return code_of(item) if row is None else Code(row.name)


def _text(item: Any) -> str:
    if isinstance(item, Element):
        return item.written or item.text
    if isinstance(item, Lines):
        return lines_text([_text(el) for el in item.places] or ["()"])
    if isinstance(item, Ref | GroupRef):
        return item.text
    if isinstance(item, Rail):
        return item.name
    if isinstance(item, Point):
        return item.name or "an unnamed point"
    if isinstance(item, Device):
        return py_name(item.tag)
    if isinstance(item, Strip | Cable):
        return item.tag
    if isinstance(item, Pin):
        return f"the pin {item.name}"
    return repr(item)
