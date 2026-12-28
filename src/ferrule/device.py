"""Device instances, and the references that rows and declarations are written with.

A device type is a dataclass whose fields are its declaration options, with
its parts as unannotated class attributes:

    @dataclass(kw_only=True)
    class Contactor(Device):
        aux: Literal["NO", "NC"] | None = None
        coil = Load("A1", Return("A2"), default=True)

        def define(self):
            parts = super().define()
            if self.aux == "NO":
                parts["aux"] = Contact(no=("13", "14"))
            return parts

Declaring a device records it. A Device knows its definition well enough to
refuse an unknown part or pin name, and nothing more. Which pins a row joins
is decided by the build.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import functools
import inspect
import itertools
import json
import linecache
import re
import sys
import types
import typing
from collections import ChainMap, Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import KW_ONLY, MISSING, Field, dataclass, fields, replace
from difflib import get_close_matches
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Generic,
    Literal,
    Protocol,
    Self,
    TypeVar,
    overload,
)

from ferrule.carets import (
    assigned_value,
    class_keyword,
    is_dataclass_statement,
    keys_of,
    line_of,
    lines_of,
)
from ferrule.class_facts import (
    CABLE_FACTS,
    CHANNELS,
    DEVICE_FACTS,
    LABELS,
    LEADS,
    TERMINAL_FACTS,
    fact_example,
    field_names,
    named_dict,
    wrong_fact,
    wrong_value,
)
from ferrule.colors import color_of_marking, near_marking
from ferrule.contacts import ContactList, Contacts, ContactsText, ends_of, parts_of, read
from ferrule.context import current, receiver, recording, user_frame, where
from ferrule.details import NONE_STATED, Details, Gauge, class_gauge
from ferrule.findings import (
    STAND_IN,
    Finding,
    Frame,
    PartError,
    RecordError,
    StandIn,
    UnknownName,
    Where,
    finding,
    site,
)
from ferrule.hints import Code, Hint, Words, py_name, spread
from ferrule.mount import CallKey, Mounting, Pair, Request, pair
from ferrule.names import Written, call_node, declared_text, node_where, written_at
from ferrule.parts import (
    DEFINING,
    HOST_OPTION,
    MAIN_OPTION,
    Attach,
    Bus,
    Connector,
    Contact,
    Decl,
    Declared,
    Faces,
    Group,
    Joins,
    Jumper,
    Load,
    Part,
    Pin,
    PinFunction,
    PinLike,
    Through,
    Window,
    counted,
    is_output_pair,
    pins_named,
    renamed,
    replaces,
    split_face,
)
from ferrule.positions import Words as WordList
from ferrule.positions import closes_of, read_words
from ferrule.project import (
    BusPower,
    ContactSide,
    DeviceRec,
    Doubt,
    Element,
    PinDecl,
    RecordedProject,
    Relay,
    Side,
    SpareDecl,
    Verb,
    connect_earth,
    declare_inside,
    labeled_code,
    labels_code,
    misused_point,
    part_name,
    quoted_index,
)
from ferrule.quantities import (
    KEYWORDS,
    NUMBERS,
    Ambiguous,
    Delay,
    Kind,
    Quantity,
    TableTolerance,
    UnreadSignal,
    UnreadTolerance,
    Unusable,
    Value,
    Voltage,
    Wrong,
    accepted,
    one_line,
    parse,
    shown,
)
from ferrule.quantities import delay as read_time
from ferrule.quantities import tolerance as read_tolerance

if TYPE_CHECKING:
    from ferrule.markings import Places
    from ferrule.view import DeviceView

# What a file that writes its own device type imports from this module.
__all__ = [
    "REQUIRED",
    "ContactList",
    "ContactOption",
    "ContactsText",
    "Device",
    "Each",
    "PartOption",
]

ROLES: dict[Verb, tuple[str, ...]] = {
    "wire": ("Through", "Terminal", "Window"),
    "load": ("Load", "Transform"),
    "sense": ("Input",),
    "feed": ("Through", "Terminal"),
    "power": ("Source", "Through", "Terminal"),
}
# The roles whose `default=True` mark a bare name reads, one group at a time. The mark
# on a contactor's poles is for wire(), so a row in feed() names the poles.
_MARKS: dict[Verb, tuple[tuple[str, ...], ...]] = {
    "wire": (("Through",),),
    "load": (("Load", "Transform"),),
    "sense": (("Input",),),
    "feed": (),
    "power": (("Source",), ("Through",)),
}
_BASE_FIELDS = ("tag", "description", "leads", *KEYWORDS, "tolerance")
_RANGE = re.compile(r"^(\D*)(\d+)\.\.(\D*)(\d+)$")


def run_of(text: str) -> tuple[str, int, int] | None:
    """Return the prefix and the two ends of a run such as "1..4" or "A1..A4", or None.

    The dots read "from here to there". The second end may repeat the
    prefix or leave it out: "A1..4" is the run "A1..A4". Return None when
    *text* is no run. A run that counts down, such as "4..1", is still a
    run, and the caller says what to do with it.
    """
    m = _RANGE.match(text)
    if m is None or m[3] not in ("", m[1]):
        return None
    return m[1], int(m[2]), int(m[4])


# A range of indexed parts, such as "ch[1..4]".
_PART_RANGE = re.compile(r"^(\w+)\[(\d+)\.\.(\d+)\]$")


class OptionError(RecordError, TypeError):
    """Raised when a declaration gives an option a value its type does not allow."""


_Lookup = TypeVar("_Lookup", bound=Callable[..., Any])


def stands_in(lookup: _Lookup) -> _Lookup:
    """Wrap *lookup*, a method that reads a name written after a dot or in brackets.

    *lookup* is a method of a device, a strip, a cable or a reference. A
    name that it does not know raises RecordError. The wrapper turns the
    error into a finding and gives the drawing a `StandIn` for the device.
    The build can't tell which pin the drawing meant, so it hides every pin
    of the device from the checks (`leave_out`). A device or place that a
    finding left out gives `STAND_IN` with no finding of its own. A part that
    is missing because its block or its relay had a mistake
    (`DeviceRec.missing`) gives a `StandIn` with no finding too. The device
    then counts as used, but its pins keep their findings.

    The name can stand in a row or in a `.pin()`, and the lookup can't tell.
    Only a row puts the device on a sheet. `leave_out` then marks the owner
    of each `StandIn` in the row.
    """

    @functools.wraps(lookup)
    def wrapper(self: Any, *args: Any) -> Any:
        owner = self.device if isinstance(self, Ref | RefList) else self
        if spoiled(owner):
            return STAND_IN
        try:
            return lookup(self, *args)
        except RecordError as err:
            project = current()
            name = args[0]
            if isinstance(self, Ref):
                name = self.family if isinstance(self, ContactRef) else _family(self.part or "")
            if isinstance(owner, Device) and name in owner._rec.missing:
                # The drawing means a part that is not on the device, so each pin of the device
                # keeps its findings.
                project.cover(entries=[owner._rec])
                return StandIn(owner)
            project.refuse(err)
            leave_out(project, [owner], in_row=False)
            return StandIn(owner)

    return wrapper  # ty: ignore[invalid-explicit-return]


def leave_out(
    project: RecordedProject,
    items: Iterable[Any],
    verb: Verb | None = None,
    *,
    entry_of: Device | None = None,
    in_row: bool = True,
) -> None:
    """Hide what *items* name from the checks, because a finding left out the statement.

    This is the one way that a left-out statement hides what it holds.
    *items* are what the statement held, as the drawing
    wrote them or as the recorder read them: devices, parts, screws,
    terminals, cores, named points, and the `And`, `Or` and parentheses
    around them. *verb* is the verb of the row, which says which part a
    bare device names. With no verb, as for a `.mount()` list or a name
    that a finding reports, a device or a place hides all of its pins.
    *entry_of* is the device whose `.pin()` or `.spare()` held the items, and
    it hides all of its pins too. *in_row* is False for such a statement,
    because it puts no block on a sheet. The block then keeps its
    `block-sheet` finding.
    `RecordedProject.left_out` says what the build then hides.
    """
    from ferrule.grammar import And, Or
    from ferrule.markings import Places
    from ferrule.project import Lines, Point, Windows

    pins: list[tuple[DeviceRec, str]] = []
    named: list[tuple[DeviceRec, str]] = []
    devices: list[DeviceRec] = []
    points: list[Point] = []

    def walk(item: Any) -> None:
        if isinstance(item, tuple | list):
            for one in item:
                walk(one)
        elif isinstance(item, And):
            walk([*item.items, item.end, *(stray for stray, _ in item.strays), *item.unread])
        elif isinstance(item, Or):
            walk([*item.branches, *item.unread])
        elif isinstance(item, Lines):
            walk(item.places)
        elif isinstance(item, Windows):
            walk(item.sensors)
        elif isinstance(item, Point):
            points.append(item)
        elif isinstance(item, Element):
            rec = item.device
            devices.append(rec)
            if item.screw is not None:
                named.append((rec, item.screw))
            elif item.doubt is not None:
                named.extend(side_pins(meant_sides(item)))
            elif item.part is not None and item.part in rec.parts:
                named.extend((rec, name) for name in rec.parts[item.part].pin_names)
            else:
                pins.extend((rec, name) for name in rec.pins)
        elif isinstance(item, StandIn):
            # It names a device, but no pin that the build can tell.
            if isinstance(owner := item._owner, Device | Places):
                devices.extend(dict.fromkeys([owner._rec, *(on for on, _ in named_pins(owner))]))
        elif spoiled(item):
            # A declaration that a finding left out names no pin.
            return
        elif isinstance(item, Device | Places) and verb is None:
            whole(item)
        elif isinstance(item, Ref | Device):
            try:
                walk(_element_of(item, verb or "wire", None, None))
            except RecordError:
                whole(item.device if isinstance(item, Ref) else item)
        elif isinstance(item, RefList | GroupRef):
            whole(item.device)

    def named_pins(owner: Device | Places) -> list[tuple[DeviceRec, str]]:
        # A block's pins are in the `_pins` of the device that names its parts.
        found = [owner._owner(n) for n in owner._pins] if isinstance(owner, Device) else []
        return found or [(owner._rec, name) for name in owner._rec.pins]

    def whole(owner: Device | Places) -> None:
        found = named_pins(owner)
        pins.extend(found)
        devices.extend(dict.fromkeys([owner._rec, *(on for on, _ in found)]))

    walk(list(items))
    if entry_of is not None:
        whole(entry_of)
    if in_row and entry_of is None:
        project.cover(pins, devices, points, named=named)
    else:
        project.cover(pins, points=points, entries=devices, named=named)


def spoiled(item: object) -> bool:
    """Say whether *item* is, or holds, something that a finding reports.

    That is a `StandIn`, a device, rail, strip or cable that a finding left
    out, an `And` or `Or` that holds one, or a list, tuple or dict that
    holds one. A row, a `power()` or a declaration that names it records
    nothing, and reports nothing more.
    """
    if isinstance(item, StandIn):
        return True
    if isinstance(item, tuple | list):
        return any(spoiled(one) for one in item)
    if isinstance(item, dict):
        return any(spoiled(one) for one in [*item.keys(), *item.values()])
    return bool(getattr(item, "__dict__", {}).get("_dead"))


def has_property(item: object, name: str) -> bool:
    """Say whether *name* is a property of the class of *item*.

    Python calls `__getattr__` when a property raises an AttributeError, and
    drops the error. `__getattr__` then reads the property again, so that the
    error stops the run with its own text and line.
    """
    made = inspect.getattr_static(type(item), name, None)
    return isinstance(made, property | functools.cached_property)


def _labels(value: object) -> tuple[str, ...]:
    return tuple(s.strip() for s in one_line(value).split(","))


def _called(args: tuple[object, ...]) -> tuple[str, ...]:
    """Return the wire numbers that a call such as `C1("L4,L5,L6")` writes, split at commas.

    A call with nothing in the brackets writes one empty number, the same as
    `C1("")`. A call with several arguments is reported, and its numbers are
    read as if the call joined them in one string. An argument that is
    neither text nor a whole number is reported and left out. A call with
    only such arguments writes no wire number.
    """
    texts = tuple(arg for arg in args if _label_text(arg))
    if len(args) > 1:
        joined = json.dumps(_joined(texts), ensure_ascii=False)
        current().report(
            "label-args",
            site(where(), f"wire numbers in {len(args)} arguments"),
            hint=Hint("write ", Code(joined))
            if texts
            else 'write the wire numbers in one string, such as "90,91"',
        )
    if args and not texts:
        return ()
    return _read(texts)


def _marks(
    ref: Ref, args: tuple[object, ...], color: object, gauge: object, kind: object
) -> tuple[tuple[str, ...], Details]:
    """Return the wire numbers and the details of *ref* after a call with *args* and the keywords.

    A call keeps the numbers and each detail that it doesn't state.
    """
    stated = (color, gauge, kind) != (None, None, None)
    labels = _called(args) if args or not stated else ref.labels
    return labels, current().details(color, gauge, kind, where()).over(ref.details)


def _label_text(arg: object) -> bool:
    """Return whether *arg* is text or a whole number, and report it with `text-value` if not.

    A wire number written as a whole number, such as `C1(13)`, is read as
    its digits.
    """
    if isinstance(arg, str) or type(arg) is int:
        return True
    current().report(
        "text-value",
        site(where(), f"{shown(arg)} is not a wire number"),
        hint='write the wire number in quotes, such as C1("17")',
    )
    return False


def _read(args: tuple[object, ...]) -> tuple[str, ...]:
    """Return the wire numbers in the arguments of a call, split at commas. Report nothing.

    A call with nothing in the brackets writes one empty number, the same as `C1("")`.
    """
    if len(args) == 1:
        return _labels(args[0])
    return _labels(_joined(args)) if args else ("",)


def _joined(args: tuple[object, ...]) -> str:
    """Return *args* as one string of wire numbers, and leave out the blank ones: `"90,91"`."""
    return ",".join(text for text in (one_line(arg).strip() for arg in args) if text)


_R = TypeVar("_R", bound="Ref")


class NoParts:
    """What a row can name and that has no parts of its own, so a dot after it is `unknown-part`.

    A subclass can have a `_dot_hint()` of its own.
    """

    __slots__ = ()

    @property
    def text(self) -> str:
        """What a message calls it."""
        raise NotImplementedError

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_") or hasattr(type(self), name):
            # The error of a property, or of an attribute that is not set yet.
            return object.__getattribute__(self, name)
        return self._dotted(name)

    @stands_in
    def _dotted(self, name: str) -> StandIn:
        """Report `unknown-part`: `R1.contact.no`, `Or(LS1, LS2).no`."""
        raise UnknownName(
            "unknown-part",
            where(),
            f"{self.text} has no part {name!r}",
            self._dot_hint(name),
            token=name,
        )

    def _dot_hint(self, name: str) -> Hint:
        """Return the hint for *name* after the dot."""
        return Hint("leave out ", Code(f".{name}"))


class Several(NoParts, tuple):
    """Several terminals or cores that a row names at once: `TB1[1, 2]`, `TB1["1..3"]`."""

    __slots__ = ()

    @property
    def text(self) -> str:
        return "a list of terminals or cores"


class Ref(NoParts):
    """A device, or one of its parts, as written in a row: `C1`, `~OL1.trip("17")`.

    `part` is None for the bare device name. `labels` are the wire numbers or
    supply names written in the call, split at commas. `details` is what its
    `color=`, `gauge=` and `kind=` state.

    A reference in a variable, such as `coil = m1.coil`, keeps its part when
    a later `.mount()` changes the names. `spot` is the device that owns the
    part, and the name of the part there. It is None for a bare name.
    """

    __slots__ = ("_name", "_nc", "details", "device", "labels", "spot", "where")

    # The relay that a `RelayRef` names, or whose contacts a `ContactRef` names.
    relay: Relay | None = None
    # The marking of the terminal where a `StartRef` starts to count in its bank.
    start: str | None = None
    spot: tuple[DeviceRec, str] | None

    def __init__(
        self,
        device: Device | Places,
        part: str | None,
        labels: tuple[str, ...] = (),
        nc: bool = False,
        at: Where | None = None,
        details: Details = NONE_STATED,
    ) -> None:
        self.device = device
        self._name = part
        rec = device._rec
        self.spot = None if part is None else rec.names.get(part, (rec, part))
        self.details = details
        self.labels = labels
        self._nc = nc
        self.where = at or where()

    @property
    def part(self) -> str | None:
        """The name of the part on the device, or None for the bare device name.

        When a second relay on a module changes `coil` to `coil[1]`, this is
        `coil[1]`. When a mistake takes the part off the device, it is the
        name that the file wrote.
        """
        if self.spot is None:
            return self._name
        names = self.device._rec.names
        return next((name for name, spot in names.items() if spot == self.spot), self._name)

    @property
    def has_part(self) -> bool:
        """Whether the device that owned the part still has it. A mounted block can replace it."""
        return self.spot is not None and self.spot[1] in self.spot[0].parts

    def _of(self, ref: _R) -> _R:
        """Return *ref*, a copy of this reference with other marks, with the same part."""
        ref.spot = self.spot
        return ref

    def __call__(
        self,
        *labels: str | int,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> Ref:
        """Label the wire that leaves this part, or name a supply output: `C1("L4,L5,L6")`.

        `color=`, `gauge=` and `kind=` state the color, the size and the kind
        of every wire with that number, such as `LS2("14", color="VIO")` and
        `TS1("22", gauge="14 AWG", kind="high temp")`. With no number,
        `LS2(color="VIO")`, the build picks the number. On a wire that a
        supply names, such as "0vdc", they cover only the wires at this
        contact's own screw. On a supply output, they cover the circuit that
        starts there.
        """
        marks = _marks(self, labels, color, gauge, kind)
        return self._of(Ref(self.device, self.part, marks[0], self._nc, where(), marks[1]))

    def __invert__(self) -> Ref:
        """Use the normally closed side of this contact."""
        return self._of(
            Ref(self.device, self.part, self.labels, not self._nc, where(), self.details)
        )

    def _dot_hint(self, name: str) -> Hint:
        if name in ("pin", "spare", "mount"):
            return Hint("call it on the device: ", Code(self.device._rec.code, f".{name}(...)"))
        return Hint("write ", receiver(self.code))

    @stands_in
    def __getitem__(self, index: object) -> Ref | StandIn:
        """Report `unknown-part`, because a part has no index: `C1.poles[1]`."""
        raise UnknownName(
            "unknown-part",
            where(),
            f"{self.text} takes no index",
            Hint("write ", receiver(self.code)),
        )

    # Without this, Python would iterate a part through `__getitem__`.
    __iter__ = None

    @property
    def text(self) -> str:
        tag = self.device._rec.tag
        if self.part is None:
            name = py_name(tag)
        elif self.device._rec.relay_at(self.part) is not None:
            name = self.device._rec.part_text(self.part)
        elif "[" in self.part and not self.part.startswith("["):
            # A part of a family, such as `aux[2]` or `o["1, 1"]`.
            name = f"{py_name(tag)}.{quoted_index(self.part)}"
        else:
            name = part_name(tag, self.part)
        return ("~" if self._nc else "") + name

    @property
    def plain_code(self) -> Code:
        """The reference in the code of a hint, with no `~` and no wire numbers."""
        rec = self.device._rec
        return rec.code if self.part is None else rec.part_code(self.part)

    @property
    def code(self) -> Code:
        """The reference in the code of a hint, with its `~` and wire numbers: `~LS3("24")`."""
        rec = self.device._rec
        code = labeled_code(rec, self.part, self.plain_code, self.labels, self.details)
        return Code("~" if self._nc else "", code)

    def __repr__(self) -> str:
        return f"<{self.text}{labels_code(self.labels, self.details)}>"


class ContactRef(Ref):
    """The contacts of one family of a device, or one of them: `C1.aux`, `C1.aux[2]`.

    `C1.aux` means the only NO contact of the family, and `~C1.aux` the only
    NC one. The row decides which one that is, because the `~` comes after
    the dot. `part` is None until then, unless the family has one contact.
    An index names one contact by its position, `C1.aux[2]`, or by its two
    printed numbers, `C1.aux["23..24"]`. `index` is then its text, and
    `named` is the side of the contact that has the numbers. When several
    contacts have the position or the numbers, `doubt` holds them and `part`
    is None.

    `relay` is the relay that the row names before the dot, as in `R5.ch`.
    Only the contacts of that relay count then. It is None in `module.ch`.
    """

    __slots__ = ("doubt", "family", "index", "named", "relay")

    def __init__(
        self,
        device: Device | Places,
        family: str,
        part: str | None = None,
        labels: tuple[str, ...] = (),
        nc: bool = False,
        *,
        index: str | None = None,
        named: ContactSide | None = None,
        doubt: Doubt | None = None,
        details: Details = NONE_STATED,
        relay: Relay | None = None,
    ) -> None:
        super().__init__(device, part, labels, nc, details=details)
        self.relay = relay
        self.family = family
        self.index = index
        self.named = named
        self.doubt = doubt

    def _marked(self, labels: tuple[str, ...], nc: bool, details: Details) -> ContactRef:
        copy = ContactRef(
            self.device,
            self.family,
            self.part,
            labels,
            nc,
            index=self.index,
            named=self.named,
            doubt=self.doubt,
            details=details,
            relay=self.relay,
        )
        return self._of(copy)

    @property
    def sides(self) -> list[ContactSide]:
        """Each side of each contact that the name before the index can mean."""
        return contact_sides(self.device._rec, self.family, self.relay)

    def _dot_hint(self, name: str) -> Hint:
        if name not in ("no", "nc"):
            return super()._dot_hint(name)
        sides: Sequence[ContactSide] = self.sides
        if self.index is not None:
            # Several contacts can have the index, and `doubt` then holds them.
            one = [side for side in sides if side.name == self.part]
            sides = one if self.doubt is None else self.doubt.sides
        return side_hint(sides, name, self.text.removeprefix("~"))

    @property
    def _owner_text(self) -> str:
        """What the row writes before the dot, in a message."""
        return py_name(self.device._rec.tag) if self.relay is None else self.relay.text

    def __call__(
        self,
        *labels: str | int,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> ContactRef:
        """Label the wire that leaves the contact: `C1.aux("5")`, or `C1.aux("5", color="VIO")`."""
        labels, stated = _marks(self, labels, color, gauge, kind)
        return self._marked(labels, self._nc, stated)

    def __invert__(self) -> ContactRef:
        """Use the normally closed side of the contact, or the only NC contact of the family."""
        return self._marked(self.labels, not self._nc, self.details)

    @stands_in
    def __getitem__(self, index: object) -> ContactRef:
        """Name one contact by its position, or by its two printed numbers.

        An index that several contacts have leaves the row in doubt (`Doubt`).
        """
        if self.index is not None:
            raise UnknownName(
                "unknown-part",
                where(),
                f"{self.text} takes no index",
                Hint("write ", receiver(self.code)),
            )
        sides = self.sides
        if isinstance(index, tuple | list | range | slice):
            whole = f"{self._owner_text}.{self.family}"
            raise UnknownName(
                "unknown-part", where(), f"{whole} takes one index", contacts_hint(sides)
            )
        numbered = _with_numbers(sides, index)
        # A relay counts its own contacts, so the name on the module, such as `ch[3]`, is no index.
        family = self.family if self.relay is None else None
        found = numbered or _with_position(sides, family, index)
        if not found:
            raise self._unknown_contact(index, sides)
        one = found[0] if len({side.name for side in found}) == 1 else None
        part = ContactRef(
            self.device,
            self.family,
            None if one is None else one.name,
            self.labels,
            self._nc,
            index=str(index),
            named=one if numbered else None,
            doubt=Doubt(self.family, tuple(found), str(index)) if one is None else None,
            details=self.details,
            relay=self.relay,
        )
        if one is not None:
            part.spot = (one.owner, one.part)
        _check_marks(self, part)
        return part

    def _unknown_contact(self, index: object, sides: Sequence[ContactSide]) -> UnknownName:
        """Return the finding for *index*, which names none of *sides*."""
        tag = self.device._rec.tag if self.relay is None else self.relay.name
        if not isinstance(index, str) or index.isdecimal():
            problem = f"{tag} has no part {self.family}[{one_line(index)}]"
            return UnknownName("unknown-part", where(), problem, contacts_hint(sides))
        ends = ends_of(index)
        problem = f"{index} is not one contact of {tag}. "
        turned = [side for side in sides if ends is not None and side.ends == (ends[::-1],)]
        if len(turned) == 1:
            (side,) = turned
            return UnknownName(
                "unknown-part",
                where(),
                problem + f"Its contact runs from {side.ends[0][0]} to {side.ends[0][1]}",
                Hint("write ", side.by_number),
            )
        spans = _and(list(dict.fromkeys(side.spans for side in sides)))
        is_are = "Its contact is" if len(sides) == 1 else "Its contacts are"
        return UnknownName(
            "unknown-part", where(), f"{problem}{is_are} {spans}", contacts_hint(sides)
        )

    @property
    def text(self) -> str:
        whole = f"{'~' if self._nc else ''}{self._owner_text}.{self.family}"
        if self.named is not None:
            return f'{whole}["{self.named.spans}"]'
        if self.doubt is not None:
            return quoted_index(f"{whole}[{self.index}]")
        return whole if self.part is None else super().text

    @property
    def plain_code(self) -> Code:
        owner = self.device._rec if self.relay is None else self.relay
        whole = Code(owner.code, f".{self.family}")
        if self.named is not None:
            return Code(whole, f'["{self.named.spans}"]')
        if self.doubt is not None:
            index = quoted_index(f"{self.family}[{self.index}]")
            return Code(whole, index.removeprefix(self.family))
        return whole if self.part is None else super().plain_code


class ScrewRef(Ref):
    """One screw of a device, named by its label: `L1["X1"]` or `LS1[13]`.

    `rec` is the device that owns the pin, and `pin` is the pin's name there.
    """

    __slots__ = ("key", "pin", "rec")

    def __init__(self, device: Device, key: str | int, rec: DeviceRec, pin: str) -> None:
        super().__init__(device, None)
        self.key = key
        self.rec = rec
        self.pin = pin

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Ref:
        details = {"color": color, "gauge": gauge, "kind": kind}
        misused_point(self.text, "device screw", labels, self.code, **details)
        return self

    def __invert__(self) -> Ref:
        misused_point(self.text, "device screw", None, self.code)
        return self

    @property
    def text(self) -> str:
        return f"{py_name(self.device._rec.tag)}[{self._key}]"

    @property
    def plain_code(self) -> Code:
        return Code(self.device._rec.row_code, f"[{self._key}]")

    @property
    def _key(self) -> str:
        return json.dumps(self.key, ensure_ascii=False)


class EarthRef(ScrewRef):
    """An earth pin of a device by its name in the class: `M1.earth`.

    It is the screw that `M1["PE"]` names. On a device with several earth
    pins, the messages name it by its label.
    """

    __slots__ = ()

    @property
    def name(self) -> str:
        """The label of the pin, as `Pin.name` gives it on the class."""
        return self.pin

    @property
    def text(self) -> str:
        return f"{py_name(self.device._rec.tag)}{self.rec.earth_name(self.pin)}"

    @property
    def plain_code(self) -> Code:
        return Code(self.device._rec.row_code, self.rec.earth_name(self.pin))


class RefList(NoParts):
    """A family of indexed parts before the index: `PLC1.x` in `PLC1.x[1]`.

    `labels` and `_nc` hold the wire numbers and the `~` that a row wrote on
    the family itself, such as `PLC1.x("9")`. They belong on one part, so an
    index after them is `unknown-part`.
    """

    def __init__(
        self, device: Device, name: str, labels: tuple[str, ...] = (), nc: bool = False
    ) -> None:
        self.device = device
        self.name = name
        self.labels = labels
        self._nc = nc

    # Without this, Python would iterate a family through `__getitem__`, which has no end.
    __iter__ = None

    def _dot_hint(self, name: str) -> Hint:
        return Hint("name one of its parts: ", family_hint(self.device, self.name))

    @stands_in
    def __getitem__(self, index: int | str) -> Ref:
        if isinstance(index, tuple | list | range | slice):
            raise UnknownName(
                "unknown-part",
                where(),
                f"{py_name(self.device._rec.tag)}.{self.name} takes one index",
                Hint("name one of its parts: ", family_hint(self.device, self.name)),
            )
        key = f"{self.name}[{one_line(index)}]"
        if key not in self.device._parts:
            raise UnknownName(
                "unknown-part",
                where(),
                f"{self.device.tag} has no part {key}",
                f"use {_family_range(self.device, self.name)}",
            )
        part = Ref(self.device, key, self.labels, self._nc)
        _check_marks(self, part)
        return part

    def __call__(
        self,
        *labels: str | int,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> RefList:
        """Return the family with *labels*. A row must name one of its parts, and a finding says so."""
        current().misplaced("a family of parts", where(), color=color, gauge=gauge, kind=kind)
        return RefList(self.device, self.name, _read(labels) if labels else self.labels, self._nc)

    def __invert__(self) -> RefList:
        """Return the family with `~`. A row must name one of its parts, and a finding says so."""
        return RefList(self.device, self.name, self.labels, not self._nc)

    @property
    def text(self) -> str:
        """The family as a row names it: `PLC1.x`."""
        return f"{py_name(self.device._rec.tag)}.{self.name}"

    def __repr__(self) -> str:
        return f"<{'~' if self._nc else ''}{self.text}{labels_code(self.labels)}>"


def _check_marks(family: RefList | ContactRef, part: Ref) -> None:
    """Raise UnknownName when the row wrote `~` or a wire number on *family*, before the index.

    They belong on *part*, the one part that the index names.
    """
    if not family.labels and not family._nc:
        return
    marks = (["~"] if family._nc else []) + (["wire number"] if family.labels else [])
    whole = part.text.removeprefix("~").split("[")[0]
    raise UnknownName(
        "unknown-part",
        where(),
        f"{' and '.join(marks)} on {whole}, which is a family and not one part",
        Hint("write ", part.code),
    )


def contacts_hint(
    sides: Sequence[ContactSide], start: str = "name one by its position or its numbers: "
) -> Hint:
    """Return the hint that names each contact in *sides* by its position and by its numbers.

    With several contacts, the hint starts with *start*.
    """
    if len(sides) == 1:
        return Hint("write ", sides[0].code)
    codes = [side.code for side in sides]
    texts = [
        code if ".." in str(code) else Hint(code, f" is {side.spans}")
        for code, side in zip(codes, sides, strict=True)
    ]
    return Hint(start, spread(texts, last=" and "))


def side_hint(sides: Sequence[ContactSide], name: str, text: str) -> Hint:
    """Return the hint for `.no` or `.nc` after *text*, whose contacts have *sides*.

    The plain name of a contact is its NO side, and `~` picks its NC side.
    """
    nc = name == "nc"
    if meant := [side for side in sides if side.nc == nc]:
        return contacts_hint(meant)
    state, word = ("closed", "NC") if nc else ("open", "NO")
    return Hint(f"{text} has no normally {state} side; use a contact with an {word} side")


def contact_names(rec: DeviceRec, nc: bool, lines: int | None = None) -> Hint | None:
    """Return the name of each NO contact of *rec*, or NC with *nc*, or None when there is none.

    The only such contact of its family has the family's name, such as
    `M1.timed`. With *lines*, only a contact with that many poles counts.
    """
    sides = [side for side in rec.contacts_in(None) if side.nc == nc]
    count = Counter(_family(side.name) for side in sides)
    codes = [
        Code("~" if nc else "", rec.code, f".{family}")
        if count[family := _family(side.name)] == 1 and side.owner.named_part(side.part)[0] is rec
        else side.code
        for side in sides
        if lines in (None, len(side.ends))
    ]
    return spread(codes, last=" or ") if codes else None


def _with_numbers(sides: Sequence[ContactSide], index: object) -> list[ContactSide]:
    """Return those of *sides* whose two printed numbers *index* gives, as "23..24" does."""
    ends = ends_of(index) if isinstance(index, str) else None
    return [] if ends is None else [side for side in sides if side.ends == (ends,)]


def _with_position(
    sides: Sequence[ContactSide], family: str | None, index: object
) -> list[ContactSide]:
    """Return those of *sides* that *index* names by position, or by a name such as "ch[1, 1]".

    With no *family*, only the position counts.
    """
    key = None if family is None else f"{family}[{index}]"
    return [
        side
        for side in sides
        if side.name == key or (side.position is not None and str(side.position) == str(index))
    ]


def several_at(
    rec: DeviceRec, doubt: Doubt, nc: bool, *, as_key: bool = False
) -> tuple[str, Words]:
    """Return the problem and the hint for an index on *rec* that several contacts have.

    With *nc*, the row has a `~`. With *as_key*, `.pin()` or `.spare()`
    writes the index, so the hint names the pins of each contact.
    """
    sides = doubt.contacts(nc)
    spans = list(dict.fromkeys(side.spans for side in sides))
    if len(spans) < len(sides):
        problem = f"{len(sides)} contacts of {rec.tag} print {_and(spans)}"
        return problem, "give each contact numbers of its own"
    whole = f"{doubt.family}[{doubt.index}]"
    problem = f"{part_name(rec.tag, whole)} names {len(sides)} contacts, {_and(spans)}"
    if as_key:
        each = [[side.owner.number(p) for p in side.owner.parts[side.part].pins] for side in sides]
        keys = [Code(json.dumps(pins)[1:-1]) for pins in each]
        return problem, Hint("name the pins of one: ", spread(keys, last=" or "))
    return problem, Hint(
        "name one by its numbers: ", spread([side.code for side in sides], last=" or ")
    )


def contact_sides(
    rec: DeviceRec, family: str | None, relay: Relay | None = None
) -> list[ContactSide]:
    """Return each side of each contact in *family* on *rec*, or of its *relay* alone.

    With None, the contacts of every family count.
    """
    return rec.contacts_in(family) if relay is None else relay.contacts(family)


def meant_sides(element: Element) -> list[ContactSide]:
    """Return each side of each contact that *element*, a row in doubt, can mean by its family."""
    assert element.doubt is not None
    return contact_sides(element.device, element.doubt.family, element.relay)


def side_pins(sides: Iterable[ContactSide]) -> list[tuple[DeviceRec, str]]:
    """Return each pin of the contacts of *sides*, with the device that owns it."""
    return [(side.owner, pin) for side in sides for pin in side.owner.parts[side.part].pin_names]


def one_contact(sides: Sequence[ContactSide], family: str | None, nc: bool) -> str | Doubt:
    """Return the one contact of *sides* that a row means when it names no index.

    *family* is the family of the contacts, or None when they are in
    several. The row means the only NO contact, or with *nc* the only NC
    one. When there is one contact, it is that one, and a finding then says
    that it has no such side. Return a Doubt with the contacts that fit when
    there are several of them, or none.
    """
    fitting = tuple(side for side in sides if side.nc == nc)
    if len(fitting) == 1:
        return fitting[0].name
    names = {side.name for side in sides}
    return names.pop() if len(names) == 1 else Doubt(family, fitting)


class GroupRef:
    """A `Group` of a device's type, as a sheet's `show=` names it: `PLC1.outputs`.

    A row cannot name a group. It names the group's parts, such as
    `PLC1.y[1]`.
    """

    def __init__(self, device: Device, name: str) -> None:
        self.device = device
        self.name = name

    @property
    def text(self) -> str:
        """The group as the file names it: `PLC1.outputs`."""
        return f"{py_name(self.device._rec.tag)}.{self.name}"

    @property
    def code(self) -> Code:
        """The group in the code of a hint."""
        return Code(self.device._rec.code, f".{self.name}")

    def __repr__(self) -> str:
        return f"<{self.text}>"


class Each(Declared):
    """Declares a family of indexed parts that `define()` builds as `"x[1]"`, `"x[2]"`, ...

    Write it as a class attribute, `x = Each()`, so that an editor knows
    `PLC1.x[1]` is a reference.

    `symbol=` names the symbol that each part of the family draws on a
    device of the type, such as `contact = Each(symbol="mushroom")` on an
    e-stop. It covers the parts that `define()` builds and the parts of
    the blocks that join the family. So one `ContactBlock` draws a
    pushbutton on a pushbutton and a mushroom on an e-stop.

    A family that a type declares with `Each` is always indexed on a device
    of the type, even when one block brings its only part: `PB1.contact[1]`.
    With `indexed=False`, a part that is alone in its family has the plain
    name, such as `CR1.contact`.
    """

    def __init__(self, symbol: str | None = None, *, indexed: bool = True) -> None:
        self.symbol = None if symbol is None else self._symbol(symbol)
        self.indexed = indexed
        self.owner: type | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name
        # A later class that reuses the family does not take it over.
        if self.owner is None:
            self.owner = owner

    @typing.overload
    def __get__(self, obj: None, owner: type | None = None) -> Self: ...
    @typing.overload
    def __get__(self, obj: object, owner: type | None = None) -> RefList: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        if obj is None:
            return self
        return obj._lookup(self.attr)  # ty: ignore[missing-attribute]


V = TypeVar("V")
# The default of an option that each declaration must give: `connector: Connector = REQUIRED`.
# It is typed Any, so a type checker accepts it as the default of any option. A declaration
# that leaves the option out gets `option-value`.
REQUIRED: Any = object()


class PartOption(Generic[V]):
    """An option that builds a part of the same name: Contactor's `aux`, Breaker's `poles`.

    Write it as a dataclass field, `aux: PartOption[Literal["NO", "NC"] | None] =
    PartOption(None)`, or `PartOption()` for an option the declaration must
    give. The device's `__init__` accepts the option value, and `__set__`
    stores it. On a device,
    `C1.aux` is the part, so an editor types it as a reference. `define()`
    reads the value with `self.option("aux")`, and the record keeps it in
    `options`.

    Type checkers show an option with no default as optional. A declaration
    that leaves it out gets `option-value`.

    A part class fixes the option to one value on its class line,
    `class QO120(Breaker, poles=1)`, and that value is then the option's
    default. A tuple, `poles=(1, 2)`, narrows it to those values, and the
    declaration picks one of them.
    """

    # Whether the option builds a part. The option of a module that names its relays builds none.
    builds: ClassVar[bool] = True
    # Holds a mistake when the class body gives the option a wrong name.
    mistakes: tuple[PartError, ...] = ()

    def __init__(self, default: V = REQUIRED) -> None:
        self.default = default
        self.name = ""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> V: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> Ref: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        if obj is None:
            # `dataclass` reads the default through the class. A required option has the
            # marker as its default, so the generated `__init__` never demands it, and
            # `Device.__post_init__` reports a declaration that leaves it out.
            fixed = getattr(owner, "_narrowed", {}).get(self.name, ())
            return fixed[0] if len(fixed) == 1 else self.default
        return obj._ref(self.name)  # ty: ignore[missing-attribute]

    def __set__(self, obj: object, value: V) -> None:
        obj.__dict__.setdefault("_options", {})[self.name] = value


class ContactOption(PartOption[ContactsText | None]):
    """The option that lists the contacts of a type, when the family has its name: `aux`.

    `C1.aux` is then the contacts, and `C1.aux[2]` one of them.
    """

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> ContactsText | None: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> ContactRef: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        return super().__get__(obj, owner)


@dataclass(eq=False, repr=False)
class Device:
    """Base for device types. Declaring an instance records it in the current project.

    `tag` is the name on the drawing. A device declared with no tag, such
    as `RB105_DE()`, takes the tag of the one device that it is mounted
    with, and rows name its parts on that device.
    `description` is the text printed under it. `leads` maps pins to
    factory lead colors. `.mount()` mounts accessories and other devices
    on this one. A part class may call `self.mount(...)` in its own
    `__post_init__`, after `super().__post_init__()`, to mount the
    accessories that come with the part. The BOM lists them as included
    with it.
    A lead key is a pin name, `"in"` or `"out"` for the one pole of the
    device's only Through part, or `"part.in"` and `"part.out"`. A class
    states the leads of its part in its body: `leads = {"1": "WHT/BRN"}`. A
    declaration that names one of these leads gives it another color.

    A part class is a subclass that names one part that you can buy. It sets
    `part` to the part number, `maker` to the name of the company that makes
    it, and `catalog` to the part's short description, worded from the
    maker's sheet: `class C0_04THM(PlcModule): part = "C0-04THM"`. A
    declaration of the class is a device of that part:
    `C0_04THM("AI2", cpu=PLC1)`. A subclass writes the three as plain class
    attributes, each text or None. The class statement refuses any other
    value, blank text, and an annotation of one of them, such as
    `part: str = "X"`. An annotation under `@dataclass` would make it a
    keyword of the declaration again.

    While a file records, a class statement that is refused is one
    `part-class` finding at the line of the mistake. The build then leaves out
    each device of the class. A mistake that only a declaration shows, such as
    a `takes` that names no part, is reported in the same way. Each recording
    that uses the class, or a subclass of it, has the finding. Outside a
    recording, each of them raises PartError, which is a TypeError.

    A subclass of a part class that sets its own `part` names another part.
    It inherits `maker`, and it states its own `catalog` or has none. The
    same holds for each fact that describes one part number.

    A subclass sets `labels` when its part prints other labels than its type,
    such as `labels = {"13": "1", "14": "2"}` on a limit switch whose type
    marks 13-14. The dict maps each pin that the part prints another label
    for, by its name in the type, to that label. Pins that it leaves out keep
    their names. The type's parts, roles, symbols and moves stay as they
    are. A pin that gets a new label is confirmed, because the class states
    it. A key that no device of the class has is `labels-pin`. A label that
    two keys give, or that is the name or the printed label of a pin that
    keeps its name, is `labels-twice`.

    A subclass sets `terminals` when the drawing order of its pins differs
    from the order its parts list them, `links` for the pin rows that its
    supplied jumpers can join, and `drawn_as = "block"` for a device drawn as
    one block with every terminal. A type sets `parts_on_host = True` when a
    device of the type, once mounted, adds its parts and pins to its host, as
    an auxiliary contact block does. Rows then name those parts on the host.
    A block type sets `positioned = True` when its pins carry only the
    function digit of EN 50005, such as 3-4 on a NO contact block. The host
    then prints the block's position in the family that its contact joins
    as the first digit: the second contact of a pushbutton prints 23-24.
    A type sets `contact_list` when an option lists its contacts, such as
    `contacts="NO NC"` on a pushbutton (`ferrule.contacts`). Its `define()`
    gets the parts from `contact_parts()`. A subclass whose maker prints
    other numbers writes them on its class line, such as `class
    OddContactor(Contactor, aux={"25..26": "NO"})`. `labels` renames none of
    these numbers. A key that is one is `labels-contact`. A type with two
    lists sets a tuple, such as a timer relay with timed contacts and
    instant ones. A type whose list is `delayed` has the options `on_delay`
    and `off_delay`, both `str | None`. The declaration or the class line
    states one of them, and every contact in the family of the list gets it.
    A type sets `word_lists` when options list words, such as the positions
    of a selector switch. It maps each such option to an example for its
    findings. The declaration and the class line parse the option into
    `ferrule.positions.Words`. Annotate the option `WordsText`, or
    `WordsText | None` when a declaration can leave it out.
    A type sets `contactor = True` when it is a contactor. Its main poles
    are its Through parts that are not Contacts.
    A type sets `soft_starter = True` when its main poles start and stop a
    motor themselves, as a soft starter's do. A contactor on the same lines
    may then bypass them (`ferrule.feeders`). A subclass of `SoftStarter`
    inherits it.
    A type sets `resistive = True` when each of its loads is resistive, such
    as a heater. The build then reads its `watts=` as volt-amps on AC. Leave
    it out of a type that also has a motor, such as a heater with a fan.
    A type sets `mech_interlock = True` when it is a mechanical interlock,
    which keeps the two devices that it is mounted on from closing together.
    A subclass of `MechInterlock` inherits it.
    A type sets `groundable = True` when a panel may connect one of its
    outputs, its Source parts, to earth, as with the secondary of a
    transformer. On any other type, such as a drive, that wire is a short.
    A type sets `estop = True` when it is an emergency stop. The build then
    warns when the device breaks only one channel of a safety relay, even if
    another one breaks the other channel (`ferrule.checks.channels`).
    A type of switch that can be the main one of a panel has the option
    `main: bool = Main()`. The build opens each device whose declaration says
    `main=True`, to find the circuits that stay live (`ferrule.outside`).
    A type sets `premade = True` when it is a pre-made cable, whose
    connector fixes which core carries which pin. Its pieces may be in two
    Locations. A type sets `boxed = True` too when the cable is molded onto a
    box, which can have screws beside the cores of the cable.
    A type sets `pigtail = True` when its pins are the leads of a cable
    that comes out of it, such as a sensor's. A spare lead can then take
    a `note=`. A device with a connector has no pigtail.
    A type sets `moves` to say which part moves which others, such as
    `moves = {"coil": ("poles", "aux")}` on a contactor. Each key is the
    part that moves, such as a coil, and its value lists the parts that it
    moves. A part that the value lists and that a device of the type does
    not have, such as `aux` on a contactor with none, is left out. The
    default coil also moves each timed contact that `moves` leaves out. A part
    listed under two parts, or a part that the type cannot build, is a
    mistake. A type that builds parts in its own `define()` can leave any
    of them out. There a missing name gets a warning, and only when it is
    nearly the name of a part that nothing moves. The
    sheet lists the moved parts under the part that moves them and names
    that part at each of them. A type that cannot state which coil moves
    which contact sets nothing, and its parts print no references until
    the state table says.
    A type sets `channels` when it is a safety relay with two channels. The
    tuple has a dict for each channel, which maps each input that the channel
    needs to the test output that feeds it:
    `channels = ({"s12": "s11"}, {"s52": "s11", "s22": "s21"})`. Each name is
    a part of the type, an Input and a Source. A relay that detects no short
    between its channels can feed both from one output:
    `channels = ({"s12": "s11"}, {"s22": "s11"})`. `channels` holds the
    channels of one safety circuit. A relay with two circuits can't state
    them. The build warns when a device breaks one channel and has no contact
    in the other (`one-channel`), and when an output feeds an input that has
    another output of its own (`wrong-test-output`). An input is left out
    when an option leaves out its part or the part of its output. Any other
    value of `channels` is a mistake.
    A rule that no flag on a part covers is a `check(view)` static method.

    `watts`, `va`, `ma`, `hp`, `fla`, `amps` and `volts` state a draw, a
    rating, a size or a voltage in the declaration. `takes` maps each
    keyword that fits the type to the kind of value it gives and the parts
    it describes: `takes = {"fla": ("draw", "windings")}` on a motor. The
    kind is "draw", "rating" or "size" for a number, and "volts" for
    `volts=`. A "draw" or a "size" describes one part. A motor's `hp=` is
    a "size", and no total counts it. The build treats each part that
    `hp=` describes as a motor. `amps=` may also be a "setting" of one
    part: the currents that an overload relay can be set to, as one
    number or a tuple of two, such as `amps=(2.5, 4)`. On a sensor with a
    `Window`, it may be the "range" that the sensor measures there, such as
    `amps=(0, 50)`. `inrush_va=` is the
    "inrush" of a supply's two outputs: the volt-amps that they can give for
    a moment, while a coil closes. Any other keyword is a
    `rating-keyword` finding. `takes` may also map an option that the type
    annotates as `str`, such as `"volts_out": ("volts", "pos", "neg")`. The
    recorder reads that option as a voltage. Two parts, such as "pos" and
    "neg", are a supply's output pair. One Source part with three pins, such
    as a drive's `"volts_out": ("volts", "output")`, is a three-phase output,
    and the voltage is between any two of its lines. A winding with a center
    tap is three Source parts, with a voltage for each pair:
    `"volts": ("volts", "x1", "x2")`, `"left": ("volts", "x1", "x0")` and
    `"right": ("volts", "x0", "x2")`. A text option may also give the
    analog signal of its parts, such as `"signal": ("signal", "out")` on a
    transmitter. The recorder reads it as a `Signal`, from text such as
    "4..20ma" or "0..10vdc". A text option of a current transformer may give
    the "ratio" of its `Window`, such as "100:5".

    `tolerance=` describes the parts that `volts=` describes. It replaces
    the tolerance that the type gives those parts. On a type that takes no
    `volts=`, it is a `rating-keyword` finding.

    An option that the type declares with `Host()`, such as `cpu` on a
    CLICK, names the device that this one plugs into. A `Bus` in the type
    reads it. The record keeps the host in `bus`, and leaves the
    option out of `options`.

    A subclass fixes or narrows an option of its type with a keyword on its
    class line, such as `class E3Z(Sensor, switching="NPN", contacts=("NO",
    "NC"))`:

    - `switching="NPN"` fixes the option. A declaration of the class
      writes nothing, and a declaration that writes another value gets
      `option-value`.
    - `contacts=("NO", "NC")` narrows the option to those values. Each
      declaration of the class picks one, and a declaration that leaves it
      out, or writes another value, gets `option-value`.

    Every value must be one that the type's annotation allows. Otherwise
    the class statement is refused. So is one with a plain attribute or an
    annotation in the class body that restates an inherited option. A class
    keyword that a mixin's `__init_subclass__` names goes on to the mixin.
    A required option that no
    declaration and no class gives is `option-value` too. An option that
    `takes` maps is not narrowed this way. A part class states its value as
    a keyword value in its body, the same as `volts`. A signal option is
    the exception, because it is a mode of the part: `class X(Transmitter,
    signal=("4..20ma", "0..10vdc"))` narrows it, and the declaration's text
    must be one of those texts as written. Each value must read as a
    signal. Otherwise the class statement is refused.
    """

    tag: str | None = None
    description: str | None = None
    _: KW_ONLY
    leads: Mapping[str, str] | None = None
    watts: float | None = None
    va: float | None = None
    inrush_va: float | None = None
    ma: float | None = None
    hp: float | None = None
    fla: float | None = None
    amps: float | tuple[float, float] | None = None
    volts: str | None = None
    tolerance: float | tuple[float, float] | TableTolerance | None = None

    part: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    takes: ClassVar[Mapping[str, tuple[Kind, *tuple[str, ...]]]] = {}
    terminals: ClassVar[tuple[PinLike, ...]] = ()
    labels: ClassVar[Mapping[str, str] | None] = None
    links: ClassVar[tuple[tuple[str, ...], ...]] = ()
    drawn_as: ClassVar[Literal["block"] | None] = None
    north: ClassVar[str] = ""
    south: ClassVar[str] = ""
    east: ClassVar[str] = ""
    west: ClassVar[str] = ""
    parts_on_host: ClassVar[bool] = False
    positioned: ClassVar[bool] = False
    contact_list: ClassVar[ContactList | tuple[ContactList, ...] | None] = None
    word_lists: ClassVar[Mapping[str, str]] = {}
    contactor: ClassVar[bool] = False
    soft_starter: ClassVar[bool] = False
    resistive: ClassVar[bool] = False
    mech_interlock: ClassVar[bool] = False
    groundable: ClassVar[bool] = False
    estop: ClassVar[bool] = False
    premade: ClassVar[bool] = False
    boxed: ClassVar[bool] = False
    pigtail: ClassVar[bool] = False
    # The size that `gauge` of a pre-made cable states, read at the class statement.
    _gauge: ClassVar[Gauge | None] = None
    moves: ClassVar[Mapping[str, tuple[str, ...]]] = {}
    channels: ClassVar[tuple[Mapping[str, str], ...]] = ()
    _class_defs: ClassVar[dict[str, Decl]] = {}
    # Each family that the class declares with `Each`. The map is an attribute of the class. A
    # cache keyed by class would keep the classes of every drawing file in memory.
    _families: ClassVar[dict[str, Each]] = {}
    _stated: ClassVar[Mapping[str, _Stated]] = {}
    # The values that the class and the classes above it narrow each option to.
    _narrowed: ClassVar[Mapping[str, tuple[Any, ...]]] = {}
    # The keywords of the class's own class line, and the line of its class statement.
    _lined: ClassVar[Mapping[str, object]] = {}
    _class_at: ClassVar[Where | None] = None
    # The mistake of the class statement, also of a class above. The build leaves out each device.
    _mistake: ClassVar[PartError | None] = None

    def __new__(cls, *args: Any, **kwargs: Any) -> Self:
        # A type declared with a plain @dataclass takes its options positionally too. The
        # build tells a value of `takes` that the declaration writes by its keyword, so a
        # positional one would pass for the type's default.
        positional = [f.name for f in fields(cls) if f.init and not f.kw_only][: len(args)]
        device = super().__new__(cls)
        for name, value in zip(positional, args, strict=False):
            if cls._mistake is None and name in cls.takes:
                err = PartError(
                    f"{cls.__name__}(...)",
                    f"{shown(value)} gives {name} by its place",
                    f"write {name}={shown(value)} as a keyword, and declare the type with "
                    f"@dataclass(kw_only=True), so that no declaration gives {name} by its place",
                    where=where(_assemblers(cls)),
                    code="option-value",
                )
                _report_mistake(cls, err)
                device.__dict__["_dead"] = True
        # The keywords that the declaration writes. The generated `__init__` writes a
        # default for each option that it leaves out, so only this call tells them apart.
        device.__dict__["_given"] = frozenset(kwargs)
        return device

    def __init_subclass__(cls, **options: object) -> None:
        # The keywords of the class line fix or narrow options, such as
        # `class QO120(Breaker, poles=1)`. `_narrow` reads them.
        # A keyword that a mixin after Device in the MRO names in its own __init_subclass__
        # goes on to it. `_narrow` reports any other keyword that is no option.
        cls._lined = options
        # An option of the device type is never one of them, so that the device type reads it.
        taken = mixin_keywords(cls, Device) - set(_narrowable(cls))
        super().__init_subclass__(**{k: v for k, v in options.items() if k in taken})
        options = {k: v for k, v in options.items() if k not in taken}
        assemble = vars(cls).get("__post_init__")
        if isinstance(assemble, types.FunctionType):
            # A `.mount()` that the class's own __post_init__ makes mounts what ships with the
            # part. A class with a mistake needs this too, so that the build leaves out what
            # the __post_init__ makes.
            cls.__post_init__ = _assembling(assemble)  # ty: ignore[invalid-assignment]
        read_statement(cls, _class_statement(), lambda: cls._read_class(options))

    @classmethod
    def _read_class(cls, options: Mapping[str, object]) -> None:
        """Check the class statement and keep what it states. Raise PartError for a mistake.

        *options* holds the keywords of the class line that fix or narrow options.
        """
        if "__slots__" in vars(cls):
            # A slotted copy of the class would hide its keyword values and leave its parts
            # owned by the first class.
            raise _in_body(
                cls,
                "__slots__",
                "a device type has no __slots__",
                "remove slots=True from its @dataclass, or the __slots__ from its body",
            )
        defs = dict(cls._class_defs)
        for name, value in list(vars(cls).items()):
            if isinstance(value, Part | Pin | Each | Attach | Jumper | Joins | Group | Bus):
                _check_part_name(cls, name)
            if isinstance(value, Part | Pin | Attach | Jumper | Joins | Group | Bus):
                defs[name] = value
        cls._class_defs = defs
        part_options = [v for v in vars(cls).values() if isinstance(v, PartOption)]
        _check_calls(cls, [*_class_calls(cls), *part_options])
        _check_annotations(cls)
        check_facts(cls, DEVICE_FACTS, _FLAGS)
        # Check the inherited entries too: a subclass may change an option's annotation.
        _check_takes(cls, cls.takes)
        for listing in _lists(cls):
            if listing.option in cls.word_lists:
                raise _in_body(
                    cls,
                    "word_lists",
                    f"word_lists and contact_list both read {listing.option}=",
                    "give one of the two lists an option of its own",
                )
        _check_moves(cls)
        _check_part_facts(cls)
        cls._gauge = read_class_gauge(cls) if cls.premade else None
        if "__repr__" not in vars(cls):
            # @dataclass writes a `__repr__` for a class that has none of its own. That one
            # reads each field, and reading `lamp` on a button with no lamp is a finding.
            cls.__repr__ = cls.__repr__
        cls._narrowed = _narrow(cls, options)
        _check_fixed_parts(cls, defs)
        cls._stated = _class_values(cls, cls._class_at or _class_statement())
        if not any("define" in vars(k) for k in cls.__mro__ if k is not Device):
            # A type that builds parts in define() may build its faces there too, so
            # _assemble() checks its face names once the device is declared.
            _check_faces(cls, defs, {k: v for k, v in defs.items() if isinstance(v, Attach)})
        cls._families = _each_families(cls)
        own = vars(cls).get("define")
        if isinstance(own, types.FunctionType):
            # Each Part, Group and Bus that the class's own define() makes keeps the class
            # as its owner, so the build knows which class stated its rating.
            # A wrapper is not the method type that ty reads from the annotation of define().
            cls.define = _owned_define(cls, own)  # ty: ignore[invalid-assignment]

    def __post_init__(self) -> None:
        if spoiled(self):
            # The finding about a value that the declaration gives by its place says why.
            return
        if self._mistake is not None:
            report_class(type(self))
            self._dead = True
            return
        if any(spoiled(device) for device in _ASSEMBLING.get()):
            # A device that the part class of a left-out device makes is left out with it,
            # and the finding about that device says why.
            self._dead = True
            return
        # `option()` reads a part option's value, where a dot would read the part.
        if spoiled([self.option(f.name) for f in fields(self)]):
            # A value that a finding reports, such as `leads=R1.nope`, can't be read. The
            # device is left out, and that finding is its only one.
            self._dead = True
            return
        try:
            self._declare()
        except RecordError as err:
            # The build leaves the device out, and every statement that names it.
            current().refuse(err)
            self._dead = True
        except PartError as err:
            _report_mistake(type(self), err)
            self._dead = True

    def _declare(self) -> None:
        """Record the declaration of the device.

        Raise RecordError when it can't be recorded, and PartError when its type contradicts itself.
        """
        project = current()
        cls = type(self)
        # A part class's own __post_init__ calls this one, and the device is declared where
        # the drawing calls the class, not inside the class.
        at = where(_assemblers(cls))
        tagged = self.tag is not None
        if isinstance(self.tag, str):
            example = f'{cls.__name__}("{self.tag.replace(":", "")}")'
            project.report_colon(self.tag, at, f'"{self.tag}"', example)
        # A device with no tag shows its type until it takes the tag of the device it is mounted with.
        tag = (
            project.stated_name(self.tag, at, example=f'{cls.__name__}("R1")')
            if tagged
            else _untagged(cls)
        )
        self.tag = tag
        _use_identity(cls)
        call = declared_text(project, user_frame(_assemblers(cls)), cls.__name__)
        if not project._locations:
            # A device with no location is left out, because guessing one would be wrong.
            raise RecordError(
                "outside-location",
                at,
                "declared outside a Location block, so nothing says where it is mounted",
                declare_inside(project, self, tag, call),
            )
        # A keyword value that the part class states stands in for a keyword that the
        # declaration leaves out, as if the declaration wrote it. The class parsed it once.
        self._from_class = {
            name: stated for name, stated in cls._stated.items() if self.option(name) is None
        }
        for name, stated in self._from_class.items():
            setattr(self, name, stated.raw)
        # A value that the class does not allow leaves the device out before the value is parsed.
        # The list of contacts is parsed first, because the class states its values parsed too.
        _check_list_options(self)
        _read_contacts(self, at)
        _read_word_lists(self, at)
        _pick_options(self, at)
        names_relays = _names_relays(cls)
        self._delay = _read_delay(self, at)
        # Each keyword and option in `takes` is parsed here, once, before define() reads one.
        # The record keeps the parsed values only, so it leaves these options out.
        self._read = {
            name: self._from_class[name].read
            if name in self._from_class
            else parse(name, given, cls.takes[name][0])
            for name in cls.takes
            if (given := self.option(name)) is not None
        }
        # An option that names a host device is read into `bus`, so the record leaves it out too.
        hosts = _marked_options(cls, HOST_OPTION)
        options = {
            f.name: self.option(f.name)
            for f in fields(self)
            if f.name not in _BASE_FIELDS
            and f.name not in cls.takes
            and f.name not in hosts
            and not (names_relays and f.name == "relays")
        }
        _check_literals(self, options, at)
        # The record has an attribute of its own for the option that `Main()` declares.
        main = next((options.pop(name) for name in _marked_options(cls, MAIN_OPTION)), None)
        _check_connectors(self, options, at)
        _check_texts(self, options, at)
        defs = _defined(self)
        _check_used_options(self, defs, at)
        defs = _with_delay(self, defs, at)
        defs |= self._own_faces(defs)
        _check_contact_numbers(self, defs, at)
        parts, pins, attach, jumpers, joins, groups, buses, lost, missed = _assemble(
            cls, defs, tuple(self.terminals)
        )
        sides = _sides(cls, self.sides(), pins)
        links = cls.links
        typed = tuple(pins)
        names, twice, missing = _relabels(
            cls, {n: p.label for n, p in pins.items()}, _listed_contacts(self), at
        )
        # The labels that the type prints on the pins that `labels` renames, which no pin prints now.
        unprinted = tuple(p.label for n, p in pins.items() if names.get(n, n) != n and p.label)
        if names:
            parts, pins, attach, jumpers, joins, groups, sides, links = _relabel(
                names, parts, pins, attach, jumpers, joins, groups, sides, links
            )
        # A limit that a part class states for another part number does not hold here.
        groups = {
            name: _unrated(group) if _other_part(cls, group.owner) else group
            for name, group in groups.items()
        }
        _check_moved_parts(cls, parts)
        report_faces(project, attach.values())
        channels = _channels(cls, parts)
        self._parts = parts
        self._pins = pins
        # Each naming pass starts again from these, because a mounted block can replace a
        # part that `until_mounted` marks (`_replace_until_mounted`).
        self._defined = (dict(parts), dict(pins))
        # The device that owns each pin in `_pins`, and its name there. A
        # block's pins are in `_pins` of the device that names its parts.
        self._owners: dict[str, tuple[DeviceRec, str]] = {}
        description = project.text(self.description, at, example=f'{cls.__name__}("{tag}", "Door")')
        families = {k: e for k, e in cls._families.items() if e.symbol is not None}
        picked = self._part_symbols()
        values, ratings = _values(self, tag, parts, at, buses, groups)
        stater = _part_class(cls)
        # The part class's module is loaded while the drawing runs, so its file can be read.
        facts_at: dict[str, Where] = {}
        for name in ("part", *cls._stated):
            if stater is not None and (line := line_of(stater, name)) is not None:
                facts_at[name] = line
        rec = DeviceRec(
            tag=tag,
            tagged=tagged,
            type=cls.__name__,
            description=description,
            part=cls.part,
            maker=cls.maker,
            catalog=cls.catalog,
            generic=_generic(cls),
            part_class=None if stater is None else class_key(stater),
            location=project._locations[-1],
            options=options,
            pins=pins,
            parts=parts,
            leads={},
            links=links,
            drawn_as=cls.drawn_as,
            sides=sides,
            where=at,
            attach=attach,
            lost=lost,
            jumpers=jumpers,
            joins=joins,
            groups=groups,
            missing=tuple(missed),
            check=cls.check,
            parts_on_host=cls.parts_on_host,
            positioned=cls.positioned,
            contacts=tuple(listing.family for listing in _lists(cls)),
            part_symbols={k: e.symbol for k, e in families.items() if e.symbol is not None}
            | picked,
            symbols_by={k: (e.owner or cls).__name__ for k, e in families.items()}
            | dict.fromkeys(picked, cls.__name__),
            contactor=cls.contactor,
            soft_starter=cls.soft_starter,
            resistive=cls.resistive,
            mech_interlock=cls.mech_interlock,
            groundable=cls.groundable,
            estop=cls.estop,
            main=main,
            premade=cls.premade,
            module=bool(hosts),
            boxed=cls.boxed,
            gauge=cls._gauge,
            pigtail=cls.pigtail
            and "connector" not in {*lost.values(), *(a.kind for a in attach.values())},
            moves=_moved_parts(cls.moves, parts),
            channels=channels,
            shipped=cls.__module__.startswith("ferrule.hardware"),
            values=values,
            ratings=ratings,
            facts_at=facts_at,
            bus=_bus_power(self, buses, hosts, at),
            motors=tuple(
                part
                for name, (kind, *on) in cls.takes.items()
                if name == "hp" and kind == "size"
                for part in on
            ),
            takes={name: (kind, tuple(on)) for name, (kind, *on) in cls.takes.items()},
            relabeled={old: new for old, new in names.items() if old != new},
            unprinted=unprinted,
            settings=_settings(cls, options, self),
            stated_by={
                name: "class" if len(cls._narrowed.get(name, ())) == 1 else "declaration"
                for name in options
                if name in self.__dict__["_given"] or len(cls._narrowed.get(name, ())) == 1
            },
            call=call,
        )
        if cls.labels:
            owner = _labels_owner(cls)
            rec.labels_by = owner.__name__
            rec.labels_findings = tuple(twice)
            rec.labels_missing = tuple(
                (cls.labels[key], _no_pin(owner, key, [tag], typed, at)) for key in missing
            )
            project._labels.append((owner, rec, typed, missing))
        self._rec = rec
        if names_relays:
            from ferrule.relays import read_relays

            rec.relays = read_relays(project, rec, self.option("relays"))
        # The device has no blocks yet. `.mount()` names the parts again.
        _name_parts(self, {}, set())
        _colon_pins(project, cls, defs, rec, at)
        leads = {} if self.leads is None else self.leads
        if not isinstance(leads, Mapping):
            project.report(
                "option-value",
                site(at, f"{shown(leads)} is not a dict", "leads="),
                hint='write the color of each lead in a dict, such as leads={"1": "WHT/BRN"}',
            )
            leads = {}
        rec.conductors.update((pin, color_of_marking(pin)) for pin in rec.loose)
        for key, color in leads.items():
            if not isinstance(key, str):
                # A key that is not text names no pin, so the color is left out.
                project.stated_name(key, at, example='leads={"1": "WHT/BRN"}')
                continue
            try:
                pin = self._lead_pin(key, at)
            except RecordError as err:
                # A key that names no pin is left out with its color.
                project.refuse(err)
                continue
            given = project.text(color, at, example=f'leads={{"{key}": "WHT/BRN"}}', token="leads=")
            if given is None:
                rec.leads.setdefault(pin, None)
                rec.conductors.setdefault(pin, None)
                continue
            before = rec.leads.get(pin)
            if before not in (None, given):
                project.report(
                    "key-twice",
                    site(self._lead_at(key, at), f"a second color for the pin {pin}"),
                    problem=f"Two keys of leads= name the pin {pin}, so its color {before} is lost.",
                    hint=f"write the color of {pin} once",
                )
            rec.leads[pin] = given
            rec.conductors[pin] = color_of_marking(given)
            if near := near_marking(given):
                project.report(
                    "color-unknown",
                    # The caret marks the one color, because the dict can hold other leads.
                    site(at, f"{given!r} is not a color", f'"{given}"'),
                    hint="write " + " or ".join(f'"{each}"' for each in near),
                    level="warning",
                )
        self._class_leads(rec, at)
        for other in project.devices if tagged else ():
            if other.tagged and other.tag == tag:
                token = f'"{tag}"'
                project.report(
                    "duplicate-tag",
                    site(at, token=token),
                    site(other.where, token=token),
                    problem=f"The tag {tag} is declared twice.",
                    hint="give each device its own tag",
                )
                break
        project.devices.append(rec)

    def define(self) -> dict[str, Decl]:
        """Return the parts, lone pins, attachment points, jumpers and joins of this device.

        Parts and pins come in drawing order. The default returns the class
        attributes. Override it when the parts depend on the declaration's
        options, and start from `super().define()`. The build may call it
        more than once for one device, with other values of an option.
        """
        return dict(self._class_defs)

    def contact_parts(
        self, usual: str | None = None, *, until_mounted: bool = False
    ) -> dict[str, Decl]:
        """Return the parts of the contacts that the device lists, for its `define()`.

        *usual* lists the contacts that the device has when neither its
        declaration nor its class line lists any. With *until_mounted*, these
        stand only until a block that brings a contact is mounted. Each
        contact of a `delayed` list has the delay of the device, so a
        `define()` can give it another name.
        """
        out: dict[str, Decl] = {}
        listed = _listed_contacts(self)
        for listing in _lists(type(self)):
            contacts = listed.get(listing)
            unlisted = contacts is None
            if unlisted and usual is not None:
                contacts = read(listing.option, usual, listing.first, delayed=listing.delayed)
            if not isinstance(contacts, Contacts):
                continue
            each = type(self)._families.get(listing.family)
            parts = parts_of(
                contacts,
                listing.family,
                indexed=each is not None and each.indexed,
                until_mounted=until_mounted and unlisted,
                hosted=self.positioned,
            )
            delay = self._delay if listing.delayed else None
            for name, contact in parts.items():
                out[name] = contact if delay is None else contact._timed(delay)
        return out

    def sides(self) -> Faces:
        """Return the terminals on each face of the device, for the figure of a block.

        The default returns the class attributes `north`, `south`, `east`
        and `west`. Each is one string that names the face's terminals in
        the order printed on the device, with a space between the names:
        `west = "1 2 3 4"`. Override it when the faces depend on the
        declaration's options, such as the part number.
        """
        cls = type(self)
        return Faces(north=cls.north, south=cls.south, east=cls.east, west=cls.west)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Return the findings of the rules that belong to this type of device.

        The build calls it for each device once the model is resolved. *view*
        is read-only. It holds the device's pins and the points they are on,
        the rows that use its parts, and the devices mounted with it. Override
        it with a static method. The default has no rules.
        """
        return []

    def _part_symbols(self) -> dict[str, str]:
        """Return the symbol of each part whose symbol an option picks, by the name of the part.

        A lamp is one, because the color of the device picks its letter. The
        part draws this symbol whatever `symbol=` it states. The default
        returns none.
        """
        return {}

    def _own_faces(self, defs: Mapping[str, Decl]) -> dict[str, Attach]:
        """Return each face whose pins depend on the parts that the whole `define()` returned.

        The plug of a relay is one, because it has a pin for each pin of the
        relay, and a part class can replace a contact in its own `define()`.
        *defs* is what `define()` returned. The default returns none.
        """
        return {}

    def option(self, name: str) -> Any:
        """Return the value the declaration gave option *name*.

        `define()` reads a PartOption through this, because `self.aux` means
        the part of that name.
        """
        options = self.__dict__.get("_options", {})
        return options[name] if name in options else getattr(self, name)

    def option_tap(self, name: str, taps: Mapping[float, V]) -> V:
        """Return the tap that option *name* picks, such as a transformer's primary.

        *taps* maps each AC voltage that has a tap to that tap. The option is
        read as a voltage first, so "480 VAC" picks the 480 tap. If the
        option is not a voltage, or no tap fits it, it raises OptionError.
        The build then leaves the device out, with an `option-value` finding
        whose hint lists the taps.
        """
        read = self._option_volts(name)
        if isinstance(read, Voltage) and _one_ac(read) and read.low in taps:
            return taps[read.low]
        if isinstance(read, Voltage):
            read = f"{name}={shown(self.option(name))} fits no tap of {type(self).__name__}"
        allowed = " or ".join(f'"{volts:g}vac"' for volts in taps)
        raise OptionError("option-value", where(), read, f"give {name} {allowed}", token=f"{name}=")

    def _option_ac(self, name: str) -> float:
        """Return option *name* read as one AC voltage, such as the primary of a transformer.

        A value that is not a voltage, or that is a DC voltage, a range or an
        AC/DC voltage, raises OptionError, as `option_tap()` does.
        """
        read = self._option_volts(name)
        if isinstance(read, Voltage) and _one_ac(read):
            return read.low
        if isinstance(read, Voltage):
            read = f"{name}={shown(self.option(name))} is not one AC voltage"
        raise OptionError(
            "option-value",
            where(),
            read,
            f'give {name} one AC voltage, such as "480vac"',
            token=f"{name}=",
        )

    def _option_volts(self, name: str) -> Voltage | str:
        """Return option *name* read as a voltage, or the message that says why it is not one."""
        given = self.option(name)
        read = self._read[name] if name in self._read else parse(name, given)
        if isinstance(read, Wrong):
            # The reader's own message, such as for a long form like "480y/277vac".
            return read.message
        if not isinstance(read, Voltage):
            return f"{name}={shown(given)} is not a voltage"
        return read

    # ── rows ────────────────────────────────────────────────────────────

    def __getattr__(self, name: str) -> Any:
        if has_property(self, name):
            return object.__getattribute__(self, name)
        if name.startswith("_") or ("_parts" not in self.__dict__ and not spoiled(self)):
            raise AttributeError(name)
        return self._lookup(name)

    @stands_in
    def _lookup(self, name: str) -> Ref | RefList | GroupRef:
        rec = self._rec
        if name in self._parts:
            if isinstance(self._parts[name], Contact):
                return ContactRef(self, name, name)
            return Ref(self, name)
        if members := family_members(self, name):
            if all(isinstance(self._parts[key], Contact) for key in members):
                return ContactRef(self, name)
            return RefList(self, name)
        if name in rec.groups:
            return GroupRef(self, name)
        if name == "earth":
            return self._earth()
        raise UnknownName(
            "unknown-part",
            where(),
            f"{type(self).__name__} has no part {name!r}",
            self._no_part_hint(name),
            token=name,
        )

    def _ground(self, pin: Pin) -> Any:
        """Return what a name such as `M1.second` means when the class body gives it earth pin *pin*.

        That is *pin* on the device. The name `earth` means the only earth
        pin (`_earth`). Before the device has its parts, both are *pin* itself.
        """
        if "_parts" not in self.__dict__ and not spoiled(self):
            return pin
        if getattr(type(self), "earth", None) is pin:
            return self._lookup("earth")
        return self._earth_pin(pin.name)

    @stands_in
    def _earth_pin(self, name: str) -> ScrewRef:
        """Return earth pin *name*, or raise UnknownName when `define()` left it out."""
        if name not in self._pins:
            return self._screw(name)
        return EarthRef(self, name, *self._owner(name))

    def _earth(self) -> EarthRef:
        """Return the only earth pin of the device. Raise UnknownName when it has none, or several."""
        found = [name for name, pin in self._pins.items() if pin.function == "Earth"]
        if len(found) == 1:
            return EarthRef(self, found[0], *self._owner(found[0]))
        rec = self._rec
        if not found:
            raise UnknownName(
                "unknown-pin",
                where(),
                f"{type(self).__name__} has no earth pin",
                Hint(
                    f"if {rec.tag} has one, add it to its type, such as ",
                    Code('earth = Earth("PE")'),
                    ". If not, remove the row",
                ),
                token="earth",
            )
        raise UnknownName(
            "unknown-pin",
            where(),
            f"{rec.tag} has {len(found)} earth pins, {_and(found)}",
            Hint(
                "name each by its label: ",
                spread([rec.screw_code(name) for name in found], last=" and "),
            ),
            token="earth",
        )

    def _no_part_hint(self, name: str) -> Words:
        """Return the hint for *name* after a dot, which names no part of the device.

        A screw, such as a lead of a cordset that takes this device's tag,
        is no part: the hint names its owner and the ways to name a screw. A
        device with no parts lists its screws.
        """
        if name in ("no", "nc") and (sides := self._rec.contacts_in(None)):
            return side_hint(sides, name, py_name(self._rec.tag))
        listing = next((one for one in _lists(type(self)) if one.family == name), None)
        if listing is not None and not self._rec.contacts_in(name):
            add = f'add {listing.option}="NO" to the declaration of {self._rec.tag}'
            # A row can mean the timed contact without knowing its name.
            timed = [side.code for side in self._rec.contacts_in(None) if side.delay is not None]
            if timed:
                names = spread(timed, last=" or ")
                return Hint("name a contact that it has: ", names, f", or {add}")
            return add
        parts = _part_list(self, as_key=False)
        device = self._rec.row_code
        screws = [name] if name in self._pins else []
        screws = screws or [key for key, pin in self._pins.items() if pin.label == name]
        if len(screws) == 1:
            owner = self._owner(screws[0])[0]
            return Hint(
                f"{name} is a screw of {owner.called}, not a part: write ",
                Code(device, f'["{name}"]'),
                " in power() or ret=, or declare ",
                Code(device, f'.pin("{name}", point)'),
                "" if parts == "none" else f", or name one of its parts in a row: {parts}",
            )
        if meant := _turned_hint(self._rec, name):
            return meant
        if parts == "none" and self._pins:
            return f"it has no parts; name one of its screws in brackets: {self._pin_list()}"
        return f"use one of its parts: {parts}"

    def _ref(self, name: str | None) -> Ref | RefList | GroupRef:
        if name is None or ("_parts" not in self.__dict__ and not spoiled(self)):
            raise AttributeError(name)
        # A mounted block can add a second part to a family, so the name of a
        # part can mean the family: `M1.aux` once a block adds `M1.aux[2]`.
        return self._lookup(name)

    def __call__(
        self,
        *labels: str | int,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> Ref:
        """Label the wire that leaves the device's default part: `CB1("L10,L11,L12")`.

        `color=`, `gauge=` and `kind=` state its details, as on a part (`Ref`).
        """
        if spoiled(self):
            return STAND_IN  # ty: ignore[invalid-explicit-return]
        return Ref(self, None)(*labels, color=color, gauge=gauge, kind=kind)

    def __invert__(self) -> Ref:
        """Use the normally closed side of the device's contact."""
        if spoiled(self):
            return STAND_IN  # ty: ignore[invalid-explicit-return]
        return Ref(self, None, nc=True)

    @overload
    def __getitem__(self, label: str | int) -> ScrewRef: ...
    @overload
    def __getitem__(self, label: tuple[str | int, ...]) -> tuple[ScrewRef, ...]: ...
    def __getitem__(self, label: Any) -> Any:
        """Name a screw by its label: `L1["X1"]`. Several labels name one screw for each line."""
        if isinstance(label, tuple) and label:
            return tuple(self._screw(item) for item in label)
        return self._screw(label)

    # Without this, Python would iterate a device through `__getitem__`.
    __iter__ = None

    @stands_in
    def _screw(self, label: object) -> ScrewRef:
        """Return the screw with *label*, which the file wrote in brackets.

        Raise UnknownName when *label* is not the name or the printed label of
        one pin.
        """
        at = where()
        pins = self._pin_list() or "none"
        hint = f"name one of its pins by its label: {pins}"
        if not isinstance(label, str | int) or isinstance(label, bool):
            raise UnknownName("unknown-pin", at, "brackets accept only the label of a pin", hint)
        key = str(label)
        found = [key] if key in self._pins else []
        found = found or [name for name, pin in self._pins.items() if pin.label == key]
        if len(found) == 1:
            return ScrewRef(self, label, *self._owner(found[0]))
        token = json.dumps(label, ensure_ascii=False)
        problem = f"{type(self).__name__} has no pin {key!r}"
        if found:
            problem = f"{self._rec.tag} has {len(found)} pins labeled {key}"
            hint = f"name one of them by its own name: {', '.join(found)}"
        else:
            self._check_renamed([key], at, token)
        raise self._unknown(at, problem, hint, token, [key])

    def __repr__(self) -> str:
        """The device as a declaration writes it, with its tag alone: `Contactor("C1")`."""
        rec = self.__dict__.get("_rec")
        stated = isinstance(self.tag, str) and self.tag != _untagged(type(self))
        if not stated or (rec is not None and not rec.tagged):
            return f"{type(self).__name__}()"
        return f"{type(self).__name__}({json.dumps(self.tag, ensure_ascii=False)})"

    def __str__(self) -> str:
        """The parts and the pins of the device, as `print()` shows them (`ferrule.printed`)."""
        from ferrule.printed import device_text

        return device_text(self)

    def __format__(self, spec: str) -> str:
        """The short form, so that `f"See {C1}"` in a description or a note stays on one line."""
        return format(repr(self), spec)

    # ── declarations ────────────────────────────────────────────────────

    def pin(
        self,
        what: Any,
        point: Any = None,
        /,
        *,
        jumpered: bool = False,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> Self:
        """Connect pins that no row reaches: `.pin(Return, DC_0V)` or `.pin({Earth: PE, ...})`.

        *what* is a pin function, a pin label, a range such as `"1..4"`, a part
        name, a range of parts such as `"ch[1..4]"`, or a tuple of these.
        `jumpered=True` says the pins are linked by the jumpers supplied with
        the device. `color=`, `gauge=` and `kind=` state the color, the size and
        the kind of the wires that this `.pin()` makes, and of no other wire
        with the same number.
        """
        if spoiled(self):
            return self
        project = current()
        at = where()
        project.use(self._rec, at, "pin")
        stated = project.details(color, gauge, kind, at)
        items = list(what.items()) if isinstance(what, dict) else [(what, point)]
        places, extra = _pin_places(project, len(items), isinstance(what, dict))
        if isinstance(what, dict) and point is not None:
            from ferrule.grammar import written_code

            project.report(
                "pin-extra",
                site(extra.at or at, "not used, because the dict gives each pin its point"),
                hint=Hint("remove ", written_code(point, extra), ", or put it in the dict"),
            )
        for (key, target), (what_at, arg) in zip(items, places, strict=True):
            # A key or a target that a finding reports leaves the pair out.
            if spoiled(key):
                leave_out(project, [target], entry_of=self)
                continue
            try:
                resolved = self._resolve(key, what_at or at)
            except RecordError as err:
                project.refuse(err)
                leave_out(project, [target], entry_of=self)
                continue
            if resolved is None:
                _report_bad_key(project, key, what_at or at)
                continue
            if spoiled(target):
                project.cover(named=[self._owner(name) for name, _ in resolved])
                leave_out(project, [target], in_row=False)
                continue
            point_of = _pin_target(project, target, arg.at or at, arg)
            via = {self._owner(n) for n, by_function in resolved if by_function}
            for on, found in self._by_owner(name for name, _ in resolved).items():
                project.use(on, at, "pin")
                project.pin_decls.append(
                    PinDecl(
                        device=on,
                        what=_key_text(key),
                        pins=found,
                        function_pins=tuple(n for n in found if (on, n) in via),
                        target=point_of,
                        jumpered=jumpered,
                        where=at,
                        what_at=what_at,
                        target_at=arg.at,
                        details=stated,
                    )
                )
        return self

    def mount(self, *devices: Any, **faces: Any) -> Self:
        """Mount devices on this one: `C1.mount(OL1, AuxBlock("AUX1"))`.

        Each device puts a face into a face of this device, or of a device
        that the call mounted before it: a plug into a socket of the same
        kind. A list is a stack: `PB1.mount([B1, B2])` mounts B2 on B1. A
        keyword names a face, `MI1.mount(left=C1, right=C2)`. It names this
        device's face of that name, or else the face of the device that it
        mounts. The call works both ways, so `OL1.mount(C1)` is the same as
        `C1.mount(OL1)`. Several calls add up. `ferrule.mount` says how the
        faces pair, and the build reports a device that fits no face or
        fits more than one. Add to a device before you use it: a call that
        puts a plug into a socket of a device that a row, `.pin()` or
        `.spare()` has used is `mount-late`. A call that a
        part class makes on the device in its own `__post_init__` mounts
        what ships with the part, and the BOM lists those devices as
        included with it.
        """
        mount_on(self, devices, faces)
        return self

    def spare(self, *what: Any, note: object = None) -> Self:
        """Declare pins left unconnected on purpose: labels, part names, ranges, or nothing for all.

        A row passes its lines through the poles that stay in use. So
        `Disconnect("DS2").spare("3..6")` takes a row with one line.

        An earth pin can't be a spare. With no arguments, earth pins stay
        to be connected. *note* says what to do with a flying lead of a
        cordset or of a pigtail, such as `note="cut"`. The pages print it,
        and nothing reads a meaning into it. A note on a pin that is no
        lead is a `spare-note` finding.
        """
        if spoiled(self):
            return self
        project = current()
        at = where()
        text = project.note(note, at)
        places: dict[str, tuple[Where, str]] = {}
        if not what:
            pins = [name for name, pin in self._pins.items() if pin.function != "Earth"]
        else:
            pins = []
            for key, key_at in zip(what, _arg_places(project, "spare", len(what)), strict=True):
                key_at = key_at or at
                if spoiled(key):
                    leave_out(project, [], entry_of=self)
                    continue
                try:
                    resolved = self._resolve(key, key_at)
                except RecordError as err:
                    project.refuse(err)
                    leave_out(project, [], entry_of=self)
                    continue
                if resolved is None:
                    _report_bad_key(project, key, key_at)
                    continue
                for name, _ in resolved:
                    if self._pins[name].function == "Earth":
                        project.report_named(
                            "spare-earth",
                            site(key_at, f"{name} is an earth pin", _written(key)),
                            hint=lambda: Hint(
                                "connect it instead: ", connect_earth(project, self._rec.code)
                            ),
                        )
                    else:
                        pins.append(name)
                        # The caret goes under the pin's own label when the key writes it.
                        token = f'"{name}"' if name in _key_labels(key) else ""
                        places.setdefault(name, (key_at, token))
        # The device itself is declared even when every pin named is a block's.
        for on, found in {self._rec: (), **self._by_owner(pins)}.items():
            project.use(on, at, "spare")
            project.spare_decls.append(
                SpareDecl(
                    device=on,
                    what=tuple(_key_text(k) for k in what),
                    pins=found,
                    where=at,
                    places={
                        self._owner(n)[1]: place
                        for n, place in places.items()
                        if self._owner(n)[0] is on
                    },
                    note=text,
                )
            )
        return self

    def _owner(self, name: str) -> tuple[DeviceRec, str]:
        """Return the device that owns pin *name* of `_pins`, and the pin's name there."""
        return self._owners.get(name, (self._rec, name))

    def _by_owner(self, names: Iterable[str]) -> dict[DeviceRec, tuple[str, ...]]:
        """Return the pins *names* grouped by the device that owns them, each in its own names.

        A declaration on a device whose stack has blocks can name a block's
        pins. It is recorded on the block. The device itself comes first.
        """
        out: dict[DeviceRec, list[str]] = {self._rec: []}
        for name in names:
            owner, pin = self._owner(name)
            found = out.setdefault(owner, [])
            if pin not in found:
                found.append(pin)
        return {owner: tuple(found) for owner, found in out.items() if found}

    def _resolve(self, key: Any, at: Where) -> list[tuple[str, bool]] | None:
        """Return the pins *key* names, each with whether a pin function chose it.

        Return None when *key* is not something that can name a pin.
        """
        if isinstance(key, PinFunction):
            found = [(n, True) for n, p in self._pins.items() if p.function == key.name]
            if not found:
                raise UnknownName(
                    "unknown-pin",
                    at,
                    f"{type(self).__name__} has no {key.name} pin",
                    f"name the pin instead: {', '.join(self._pins)}",
                    token=key.name,
                )
            return found
        if isinstance(key, tuple):
            out: list[tuple[str, bool]] = []
            for item in key:
                one = self._resolve(item, at)
                if one is None:
                    return None
                out += one
            return out
        if isinstance(key, Pin):
            # A lone pin written as a class attribute: `LS4.pin(LS4.ret, DC_0V)`.
            key = key.name
        if isinstance(key, EarthRef) and key.device is self:
            key = str(key.key)
        if isinstance(key, int) and not isinstance(key, bool):
            key = str(key)
        if not isinstance(key, str):
            return None
        return [(n, False) for n in self._names(key, at)]

    def _names(self, key: str, at: Where) -> list[str]:
        named = pins_named(self._parts, self._pins, key)
        if named:
            return named
        family = _family(key)
        sides = self._rec.contacts_in(family)
        index = key[len(family) + 1 : -1]
        # A contact alone in its family answers to both names, as it does in a row.
        alone = key == family and len({side.name for side in sides}) == 1
        found = sides if alone else _with_position(sides, family, index)
        if len({side.name for side in found}) == 1:
            return pins_named(self._parts, self._pins, found[0].name)
        if found:
            raise self._several(key, family, index, found, at)
        if family in self._rec.missing:
            # The finding about the block explains why the contact is missing.
            leave_out(current(), [], entry_of=self)
            return []
        parts = self._part_range(key, at)
        if parts is not None:
            return [name for part in parts for name in pins_named(self._parts, self._pins, part)]
        run = run_of(key)
        members = (
            [f"{run[0]}{i}" for i in range(run[1], run[2] + 1)]
            if run is not None and run[1] <= run[2]
            else None
        )
        self._check_renamed(members or [key], at, f'"{key}"')
        if members is not None:
            return [name for member in members for name in self._names(member, at)]
        hint: Words = f"use a pin ({self._pin_list()}) or a part ({_part_list(self, as_key=True)})"
        # The wire list prints a pin with its tag, as CR1:A1, and `.pin()` takes no tag.
        bare = key.removeprefix(f"{self._rec.tag}:")
        if bare != key and pins_named(self._parts, self._pins, bare):
            hint = Hint("leave the tag out, and write ", Code(json.dumps(bare, ensure_ascii=False)))
        raise self._unknown(
            at,
            f"{type(self).__name__} has no pin or part {key!r}",
            hint,
            f'"{key}"',
            [key],
        )

    def _several(
        self, key: str, family: str, index: str, sides: Sequence[ContactSide], at: Where
    ) -> UnknownName:
        """Return the stop on *key*, which names the position *index* that several contacts have."""
        doubt = Doubt(family, tuple(sides), index)
        problem, hint = several_at(self._rec, doubt, nc=False, as_key=True)
        return self._unknown(at, problem, hint, f'"{key}"', [key])

    def _part_range(self, key: str, at: Where) -> list[str] | None:
        """Return the parts that a range of parts such as "ch[1..4]" names, lowest first.

        Return None when *key* is not a range of a family of the device's
        parts. Raise `unknown-pin` when a part in the range is not one of the
        device's parts, when several contacts have a position in the range, or
        when the range counts down.
        """
        m = _PART_RANGE.match(key)
        if m is None or not family_members(self, m[1]):
            return None
        family, low, high = m[1], int(m[2]), int(m[3])
        parts = f"use a part ({_part_list(self, as_key=True)})"
        hint: Words = parts
        members = [f"{family}[{i}]" for i in range(min(low, high), max(low, high) + 1)]
        missing = [part for part in members if part not in self._parts]
        sides = self._rec.contacts_in(family)
        for index in range(low, high + 1):
            found = _with_position(sides, family, index)
            if len({side.name for side in found}) > 1:
                raise self._several(key, family, str(index), found, at)
        if low > high:
            problem = f'"{key}" counts down'
            # Suggest the range the other way round only when the device has all its parts.
            if not missing:
                turned = Code(f'"{family}[{high}..{low}]"')
                hint = Hint("write the low end first, ", turned, f", or {parts}")
        elif missing:
            problem = f"{type(self).__name__} has no part {missing[0]}"
        else:
            return members
        raise self._unknown(at, problem, hint, f'"{key}"', [key])

    def _pin_list(self) -> str:
        """Return the labels of the device's pins as a hint lists them, each once.

        A relay in a socket and the socket's screws under it have the same
        labels, and the hint lists such a label once.
        """
        return ", ".join(dict.fromkeys(p.text for p in self._pins.values()))

    def _labeled(self) -> list[DeviceRec]:
        """Return the record of this device and of each block whose pins it names."""
        return list(dict.fromkeys([self._rec, *(rec for rec, _ in self._owners.values())]))

    def _unknown(
        self, at: Where, problem: str, hint: Words, token: str, names: Sequence[str]
    ) -> UnknownName:
        """Return the `unknown-pin` stop on *names*, with the findings that can explain it.

        A key that the build dropped from `labels` can be why a name is
        unknown, so the stop carries each `labels-twice` finding of the
        device (`RecordError.related`). A key that names no pin of the device
        explains the stop only when one of *names* is its label, so the stop
        carries its `labels-pin` finding only then. Another declaration of
        the class may have that pin.
        """
        err = UnknownName("unknown-pin", at, problem, hint, token=token)
        recs = self._labeled()
        err.related = (
            *(found for rec in recs for found in rec.labels_findings),
            *(found for rec in recs for label, found in rec.labels_missing if label in names),
        )
        return err

    def _check_renamed(self, members: list[str], at: Where, token: str) -> None:
        """Raise `unknown-pin` when a name names a pin by a label that a class's `labels` renamed.

        *members* are the names that the name stands for: the names of a
        range such as "1..4", or the name itself. *token* is the name as the
        file writes it, for the caret. The error names the class that writes
        `labels` and the new labels, so that the fix is plain.
        """
        renamed = {
            old: (rec.labels_by, new)
            for rec in self._labeled()
            for old, new in rec.relabeled.items()
        }
        old = [n for n in members if n in renamed and not pins_named(self._parts, self._pins, n)]
        if not old:
            return
        owner = renamed[old[0]][0]
        new = [renamed[n][1] if n in renamed else n for n in members]
        if len(new) == 1:
            written = f'"{new[0]}"'
        elif (run := _run_of(new)) is not None:
            written = f'"{run}"'
        else:
            written = "(" + ", ".join(f'"{n}"' for n in new) + ")"
        raise self._unknown(
            at,
            f"{owner}.labels renames {_and(old)} to {_and([renamed[n][1] for n in old])}",
            Hint(
                "write ",
                Code(written),
                f", the label{'s' if len(new) > 1 else ''} that {self._rec.tag} prints",
            ),
            token,
            members,
        )

    def _class_leads(self, rec: DeviceRec, at: Where) -> None:
        """Add to *rec* each lead that the class states and that the declaration leaves out."""
        cls, project = type(self), current()
        for key, color in (cls.leads or {}).items():
            try:
                pin = self._lead_pin(key, at)
            except RecordError as err:
                label, hint = err.finding.message, err.finding.hint
                project.report_part(_in_body(cls, "leads", label, hint, f'"{key}"'))
                continue
            if pin not in rec.leads:
                rec.leads[pin] = color
                rec.conductors[pin] = color_of_marking(color)
            if near := near_marking(color):
                hint = "write " + " or ".join(f'"{each}"' for each in near)
                label, token = f"{color!r} is not a color", f'"{color}"'
                wrong = _in_body(cls, "leads", label, hint, token, code="color-unknown")
                wrong.level = "warning"
                project.report_part(wrong)

    def _lead_at(self, key: str, at: Where) -> Where:
        """Return where the declaration at *at* writes *key* in `leads=`.

        Return the place of `leads=` when its value is no dict that writes the
        key, such as a variable, and *at* when the call does not write `leads=`.
        """
        name = type(self).__name__
        frame = user_frame(_assemblers(type(self)))
        found = None if frame is None else call_node(current(), frame, name)
        word = next((k for k in found[1].keywords if k.arg == "leads"), None) if found else None
        if frame is None or found is None or word is None:
            return at
        keys = word.value.keys if isinstance(word.value, ast.Dict) else []
        keys = [k for k in keys if isinstance(k, ast.Constant) and k.value == key]
        return node_where(found[0], frame.f_code.co_filename, keys[-1] if keys else word)

    def _lead_pin(self, key: str, at: Where) -> str:
        """Return the pin a `leads=` key names."""
        part_name, _, side = key.rpartition(".")
        if side in ("in", "out"):
            if part_name:
                part = self._parts.get(part_name)
            else:
                throughs = [p for p in self._parts.values() if isinstance(p, Through)]
                part = throughs[0] if len(throughs) == 1 else None
            if isinstance(part, Through):
                poles = part.poles or part.nc
                if len(poles) == 1 and not (part.poles and part.nc):
                    return poles[0][0 if side == "in" else 1].name
        if key in self._pins:
            return key
        self._check_renamed([key], at, f'"{key}"')
        raise self._unknown(
            at,
            f"{key!r} is not one of {self._rec.tag}'s pins",
            f"use a pin ({', '.join(self._pins)}), or 'in' and 'out' for a one-pole part",
            f'"{key}"',
            [key],
        )


def _turned_hint(rec: DeviceRec, name: str) -> Hint | None:
    """Return the hint for *name*, which names no contact of the selector switch *rec*.

    It says which positions close each side of a contact, because the row can
    have a `~` before *name*. If *name* differs from the name of a contact
    only in case or in the order of its words, the hint lists that contact.
    Otherwise it lists every contact, and the other parts after them. It is
    None on any other device.
    """
    found: list[tuple[bool, Hint]] = []
    others: list[Code] = []
    for key, part in rec.parts.items():
        if isinstance(part, Contact) and (turn := part.turn) is not None:
            code = rec.part_code(key)
            sides = [Hint(code, f" closes in {' or '.join(turn.closing(False))}")]
            if part.nc:
                sides.append(Hint(Code("~", code), f" in {' or '.join(turn.closing(True))}"))
            named = closes_of(name, turn.positions) == turn.closes
            found.append((named, spread(sides, last=", and ")))
        else:
            others.append(rec.part_code(key))
    if not found:
        return None
    if meant := [hint for named, hint in found if named]:
        return spread(meant, "; ")
    rest = [Hint("it also has ", spread(others, last=" and "))] if others else []
    return spread([*(hint for _, hint in found), *rest], "; ")


def _part_list(device: Device, as_key: bool) -> str:
    """Return the parts of *device* as a hint lists them, separated by commas.

    With *as_key*, write each family as `.pin()` and `.spare()` read it:
    `coil[1..4]` when its indexes count up by one. Leave out a part with no
    pins. Otherwise write each family as a row writes it after the device's
    name, such as `coil[1], coil[2]` or `coil[1] to coil[4]` (`_run_or_list()`).
    """
    names: dict[str, None] = {}
    for key in device._parts:
        family = key.split("[")[0]
        if as_key and not device._parts[key].pins:
            continue
        if "[" not in key:
            names[family] = None
        elif as_key:
            names[_key_range(device, family)] = None
        else:
            names[_run_or_list(*_written_members(device, family), ", ".join)] = None
    return ", ".join(names) or "none"


def _key_range(device: Device, family: str) -> str:
    """Return one key of `.pin()`, such as `coil[1..4]`, that names every part of *family*.

    If no one key names them, return each part's name, separated by commas.
    A name whose index is not a number is in quotes, as in `"o[1, 1]"`,
    because the index can hold a comma.
    """
    keys = family_members(device, family)
    first = keys[0][len(family) + 1 : -1]
    if len(keys) > 1 and first.isdecimal():
        low, high = int(first), int(first) + len(keys) - 1
        if keys == [f"{family}[{n}]" for n in range(low, high + 1)]:
            return f"{family}[{low}..{high}]"
    return ", ".join(key if key[len(family) + 1 : -1].isdecimal() else f'"{key}"' for key in keys)


def _family_range(device: Device, family: str) -> str:
    """Return the parts of *family* without the device's name: `coil[1] to coil[4]`.

    `_run_or_list()` decides when to write the first and the last part only.
    Otherwise the parts are joined with "or".
    """
    return _run_or_list(*_written_members(device, family), _or)


def _run_or_list(
    written: Sequence[str], counted_up: bool, join: Callable[[Sequence[str]], str]
) -> str:
    """Return *written* as `coil[1] to coil[4]`, or joined with *join*.

    Three or more parts whose indexes count up by one show only the first
    and the last. Two parts are listed. `family_hint()` and the hints of
    `unknown-part` share this rule.
    """
    if counted_up and len(written) >= 3:
        return f"{written[0]} to {written[-1]}"
    return join(written)


def _key_text(key: Any) -> str:
    if isinstance(key, PinFunction):
        return key.name
    if isinstance(key, tuple):
        return "(" + ", ".join(_key_text(k) for k in key) + ")"
    # Written with double quotes, as the drawing file writes them.
    if isinstance(key, Pin):
        return f'"{key.name}"'
    if isinstance(key, EarthRef):
        return f'"{key.key}"'
    if isinstance(key, str):
        return f'"{key}"'
    return repr(key)


def _report_bad_key(project: RecordedProject, key: Any, at: Where) -> None:
    project.report(
        "pin-what",
        site(at, "can't name a pin", _written(key)),
        hint="name pins with a pin function (Return, Supply, Earth, Shield), a label such "
        'as "A2", a range such as "1..4", a part name such as "ch[2]", a range of parts such '
        'as "ch[1..4]", or a tuple of these',
    )


def _pin_places(
    project: RecordedProject, count: int, is_dict: bool
) -> tuple[list[tuple[Where | None, Written]], Written]:
    """Return where the running `.pin()` writes each pin key, and how it writes each point.

    The last item is how it writes its extra argument, a point given after a
    dict. A key that can't be read from the source is at None.
    """
    blank: list[tuple[Where | None, Written]] = [(None, Written())] * count
    frame = user_frame()
    found = call_node(project, frame, "pin") if frame is not None else None
    if frame is None or found is None or not found[1].args:
        return blank, Written()
    source, call = found
    file = frame.f_code.co_filename

    def at(node: ast.expr | None) -> Where | None:
        return None if node is None else node_where(source, file, node)

    def written(node: ast.expr | None) -> Written:
        return Written() if node is None else written_at(source, file, node)

    first = call.args[0]
    second = call.args[1] if len(call.args) > 1 else None
    if not is_dict:
        return [(at(first), written(second))], Written()
    if not isinstance(first, ast.Dict) or len(first.keys) != count:
        return blank, written(second)
    pairs = zip(first.keys, first.values, strict=True)
    return [(at(k), written(v)) for k, v in pairs], written(second)


def _arg_places(project: RecordedProject, name: str, count: int) -> list[Where | None]:
    """Return where the running call to *name* writes each of its *count* arguments.

    Places that can't be read from the source are None.
    """
    frame = user_frame()
    found = call_node(project, frame, name) if frame is not None else None
    if frame is None or found is None or len(found[1].args) != count:
        return [None] * count
    source, call = found
    return [node_where(source, frame.f_code.co_filename, arg) for arg in call.args]


class Receiver(Protocol):
    """What `.mount()` mounts devices on: a device, or a strip such as a ZIPLink module."""

    _rec: DeviceRec


def mount_on(receiver: Receiver, devices: Sequence[Any], faces: Mapping[str, Any]) -> None:
    """Record the `.mount()` call that mounts *devices* and *faces* on *receiver*.

    `Device.mount` says how the call reads. A `Strip` with a face calls it
    too. A call that holds something a finding reports,
    or that a left-out device makes, records nothing.
    """
    project = current()
    items = [receiver, *devices, *faces.values()]
    if spoiled(items):
        leave_out(project, items[1:])
        for item in items:
            if isinstance(item, Device) and not spoiled(item):
                _miss(item._rec, items)
                item._rec.mount_lost = True
        return
    at = where()
    assembling = _ASSEMBLING.get()
    ships = bool(assembling) and assembling[-1] is receiver
    call = project._mount_calls
    project._mount_calls += 1
    places, keyed = _mount_places(project, len(devices), list(faces))
    own = receiver._rec
    project._mounted[id(own)] = receiver
    seen: list[DeviceRec] = [own]
    given = [(item, place, None) for item, place in zip(devices, places, strict=True)]
    given += [(item, keyed[face], face) for face, item in faces.items()]
    for item, place, face in given:
        stack = list(item) if isinstance(item, list | tuple) else [item]
        # A list's items have places of their own when the call writes the list there.
        item_places = place.items if len(place.items) == len(stack) else (place,) * len(stack)
        on = own
        for index, (device, item_place) in enumerate(zip(stack, item_places, strict=True)):
            spot = item_place.at or at
            token = "" if item_place.at else _written(device)
            if not isinstance(device, Device):
                project.report_named(
                    "mount-item",
                    site(spot, "not a device", token),
                    hint=functools.partial(_mount_example, project, own, device),
                )
                break
            rec = device._rec
            if rec is own:
                project.report(
                    "mount-item",
                    site(spot, "the device itself", token),
                    hint=f"mount another device on {own.tag}",
                )
                break
            if any(rec is other for other in seen):
                project.report(
                    "mount-twice",
                    site(spot, f"{rec.tag} is listed twice", token),
                    hint=f"list {rec.tag} once",
                )
                break
            seen.append(rec)
            if ships:
                rec.included_with = own
                _declared_at(project, rec, own.where)
            project._mounted[id(rec)] = device
            project.mounts.append(
                Request(
                    receiver=own,
                    on=on,
                    device=rec,
                    face=face if index == 0 else None,
                    alone=face is not None or index > 0,
                    call=call,
                    at=spot,
                    call_at=at,
                    token=token and py_name(rec.tag),
                )
            )
            on = rec
        else:
            continue
        # Each `break` follows a finding about the device that the call doesn't mount.
        own.mount_lost = True
    mounting = _name_mounted(project)
    _report_late(project, _sockets(mounting, call), at)
    # A row can't name the parts of a device that a mistake keeps off the module or the host. The
    # finding about the mistake covers such a row. Either device of the mount can be the block.
    # A pair in `called` still gives its parts their names, so a wrong name there is a mistake.
    called = {id(found.request) for found in mounting.called}
    for lost in (request for request in mounting.lost if id(request) not in called):
        for rec in (lost.receiver, lost.on):
            _miss(rec, [project._mounted[id(lost.device)]])
            _miss(lost.device, [project._mounted[id(rec)]])
    # The call may complete the chain from a strip part to a card, such as a ZIPLink module's
    # cable mounted on its CPU after the module, so each strip takes its card's labels here.
    for strip in project.strips:
        strip._take_card_labels(project)


def _miss(rec: DeviceRec, items: Iterable[Any]) -> None:
    """Add to `rec.missing` the families of each device in *items* that a mistake keeps off *rec*.

    They are the contacts of a block, and every part of a relay that would
    take the tag of *rec*.
    """
    for item in items:
        if isinstance(item, list | tuple):
            _miss(rec, item)
        elif isinstance(item, Device):
            own = vars(item).get("_rec")
            found = [listing.family for listing in _lists(type(item))] if item.parts_on_host else []
            if own is not None and own is not rec and not own.tagged and own.lender is not rec:
                found += [_family(key) for key in own.parts]
            rec.missing = tuple(dict.fromkeys([*rec.missing, *found]))


def _mount_example(project: RecordedProject, own: DeviceRec, item: object) -> Hint:
    """Return the hint for *item* in a `.mount()` call on *own*, which is not a device.

    When *item* is the tag of a device in text, the hint mounts that device.
    """
    meant = next((rec for rec in project.devices if rec.tagged and rec.tag == item), None)
    mounted = "..." if meant is None or meant is own else meant.code
    return Hint("mount declared devices only, such as ", Code(own.code, ".mount(", mounted, ")"))


def _mount_places(
    project: RecordedProject, count: int, keywords: Sequence[str]
) -> tuple[list[Written], dict[str, Written]]:
    """Return how the running `.mount()` writes each of its *count* devices, and each keyword's.

    A list's `items` hold the place of each device in it. A place that
    can't be read from the source is a blank Written.
    """
    blank = [Written()] * count, {name: Written() for name in keywords}
    frame = user_frame()
    found = call_node(project, frame, "mount") if frame is not None else None
    if frame is None or found is None:
        return blank
    source, call = found
    file = frame.f_code.co_filename
    by_name = {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}
    keyed = {
        name: written_at(source, file, by_name[name]) if name in by_name else Written()
        for name in keywords
    }
    if len(call.args) != count or any(isinstance(a, ast.Starred) for a in call.args):
        return blank[0], keyed
    return [written_at(source, file, arg) for arg in call.args], keyed


def _key_labels(key: Any) -> set[str]:
    """Return the pin labels that *key* writes as strings, such as {"1", "2"} for ("1", "2")."""
    if isinstance(key, str):
        return {key}
    if isinstance(key, tuple):
        return {item for item in key if isinstance(item, str)}
    return set()


def _written(item: Any) -> str:
    """Return how a drawing file most likely writes *item*, for finding it on the line."""
    if isinstance(item, Device):
        return py_name(item._rec.tag)
    if isinstance(item, ScrewRef):
        return item.text
    if isinstance(item, str):
        return f'"{item}"'
    return _key_text(item)


def _pin_target(project: RecordedProject, target: Any, at: Where, arg: Written) -> Any:
    from ferrule.declare import Cable, Rail
    from ferrule.grammar import And, dots, point_codes, switched, window_point
    from ferrule.project import Point
    from ferrule.strips import strip_method

    if isinstance(target, Rail | Point):
        return target
    if dots(project, target, at, arg):
        return None
    if isinstance(target, And):
        return switched(project, target, at)
    if isinstance(target, Ref | Device):
        el = _element_of(target, "power", None, None)
        _use(project, target, el, at, "pin")
        role = el.device.parts[el.part].role if el.part is not None else None
        if role == "Source":
            return el
        if role == "Terminal" or el.screw is not None:
            # A finding about the terminal points here, not at `DC_0V = TB2.N`.
            return replace(el, where=at)
        if role == "Window":
            window_point(project, replace(el, where=at), ".pin()")
            return None
    hint: Words = (
        "give a Rail, a supply output such as PWS1.neg, a terminal or a bank such as TB2.N, "
        'a cable core, a screw of a device such as L1["X2"], or a point named with `as NAME`'
    )
    label = "not a point"
    if isinstance(target, Cable):
        hint = target._bare("pin", hint)
    elif isinstance(target, tuple | list) and target:
        label = "parentheses or brackets, and .pin() accepts one point"
        if points := point_codes(target, arg):
            hint = Hint("write ", spread(points, " or "))
    elif method := strip_method(target):
        label, hint = method
    project.report("pin-target", site(at, label), hint=hint)
    return None


def is_point(item: object) -> bool:
    """Say whether `ret=` and `.pin()` accept *item* as a point."""
    from ferrule.declare import Rail
    from ferrule.project import Point

    if isinstance(item, ScrewRef):
        return True
    if isinstance(item, Ref | Device):
        el = _element_of(item, "power", None, None)
        return el.part is not None and el.device.parts[el.part].role in ("Source", "Terminal")
    return isinstance(item, Rail | Point)


def _in_body(
    cls: type,
    name: str,
    label: str,
    hint: str,
    token: str = "",
    where: Where | None = None,
    code: str = "part-class",
) -> PartError:
    """Return the error for a mistake in what the body of *cls* gives the attribute *name*.

    `{kind}` in *label* and *hint* stands for the name of the class with the
    mistake (`_at_fault`). *where* is the place of the mistake, when what the
    body assigns knows it.
    """
    owner, shipped = _at_fault(cls, name)
    if shipped:
        # The user can't correct a class of ferrule.
        hint, where = f"declare {name} again in {{kind}}, and {hint}", None
    label, hint = (text.replace("{kind}", owner.__name__) for text in (label, hint))
    what = f"{owner.__name__}.{name}"
    # A subclass can have other pins, but the mistake is still the one of the class above it.
    key = (cls if shipped else _declarer(cls, name)[0], name, token)
    err = PartError(what, label, hint, name=name, token=token, where=where, code=code, key=key)
    return _placed(cls, err)


def _at_fault(cls: type, name: str) -> tuple[type, bool]:
    """Return the class to name for a mistake in the attribute *name* of *cls*.

    It is the highest class with that attribute and with the same parts and
    pins as *cls*, so each class below it has the same finding. When a
    class of ferrule declares the attribute, it is *cls*, and the second
    value is True.
    """
    owner, shipped = _declarer(cls, name)
    if shipped:
        return cls, True
    mro = cls.__mro__
    makes = ("_class_defs", "terminals", "define")
    same = [
        c
        for c in mro[: mro.index(owner) + 1]
        if c is cls or all(getattr(c, a, None) == getattr(cls, a, None) for a in makes)
    ]
    return same[-1], False


def _on_line(cls: type, name: str, label: str, hint: str) -> PartError:
    """Return the error for a mistake in the keyword *name* of the class line of *cls*."""
    return _placed(cls, PartError(f"{cls.__name__}({name}=...)", label, hint, token=f"{name}="))


def _placed(cls: type, err: PartError) -> PartError:
    """Return *err*, a mistake of the type *cls*, with its place while a file records."""
    if recording() is not None:
        err.where = _mistake_at(cls, err)
    return err


# The mistake of a class with a fact that a finding reports already, such as `cores = R1.nope`.
_COVERED = PartError("", "a finding reports the value of a fact", "correct that value")


def read_statement(cls: type[Any], at: Where, read: Callable[[], object]) -> None:
    """Read the class statement of *cls* at *at* with *read*, and report the PartError that it raises.

    *cls* is a class of a `Device`, a `Strip`, a `Cable` or `Terminals`. The
    error stays in its `_mistake`, and the classes below it inherit it. The
    build leaves out each device, strip and cable that uses such a class. It
    leaves them out with no finding when a finding reports a fact of the body
    already.
    """
    if "_class_at" not in vars(cls):
        # `@dataclass(slots=True)` makes a copy of the class, and the copy keeps the line.
        cls._class_at = at
    if cls._mistake is None and any(spoiled(vars(cls).get(name)) for name in _BODY_FACTS):
        cls._mistake = _COVERED
    if cls._mistake is None:
        try:
            read()
        except PartError as err:
            cls._mistake = err
    if cls._mistake is None:
        return
    report_class(cls)
    for name in inspect.get_annotations(cls):
        # `@dataclass` runs after this, and it stops the run at a default that is a list or a dict.
        if type(vars(cls).get(name)).__hash__ is None:
            setattr(cls, name, None)


def mixin_keywords(cls: type, base: type, options: Iterable[str] = ()) -> set[str]:
    """Return the class keywords that the classes after *base* in the MRO of *cls* read.

    Such a class is a mixin, and its `__init_subclass__` reads the keywords
    that its parameters name. When it has a `**` parameter, it gets every one
    of *options*, the keywords of the class line, because only its code knows
    which ones it reads.
    `Device` passes none, so that a misspelled option stays a finding.
    """
    mro = cls.__mro__
    names: set[str] = set()
    for k in mro[mro.index(base) + 1 :]:
        hook = vars(k).get("__init_subclass__")
        # The hook of Generic has a ** parameter in some versions of Python, and reads no keyword.
        if hook is None or k.__module__ == "typing":
            continue
        hook = getattr(hook, "__func__", hook)
        try:
            params = list(inspect.signature(hook).parameters.values())[1:]
        except (ValueError, TypeError):
            # A hook written in C can have no signature to read.
            continue
        names.update(p.name for p in params if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY))
        if any(p.kind is p.VAR_KEYWORD for p in params):
            names.update(options)
    return names


def check_class_line(cls: type, options: Iterable[str], taken: str = "") -> None:
    """Raise PartError for the first of *options*, keywords of the class line that nothing reads.

    *taken* is the keyword that the class line of such a class can have, or "".
    """
    for name in options:
        hint = f"write {name} = ... in the body of the class, or remove {name}="
        if get_close_matches(name, [taken], 1):
            hint = f"write it as {taken}="
        raise _on_line(cls, name, f"{name} is no keyword of the class line", hint)


def _report_mistake(cls: type, err: PartError) -> None:
    """Report *err*, a mistake of the type *cls*, once. Raise it outside a recording."""
    project = recording()
    if project is None:
        raise err
    project.report_part(err if err.where is not None else _placed(cls, err))


def report_class(cls: type[Any]) -> None:
    """Report the mistakes of the class statement of *cls*, or of a class above it.

    Python runs a file of parts only once. A later recording reports the
    mistake when the drawing declares something of the class or writes a
    subclass of it.
    """
    if cls._mistake is _COVERED:
        return
    if issubclass(cls, Device):
        with contextlib.suppress(PartError):
            _check_calls(cls, _class_calls(cls))
    assert cls._mistake is not None
    _report_mistake(cls, cls._mistake)


def _class_calls(cls: type[Device]) -> list[Declared]:
    """Return what the bodies of *cls* and of the classes above it declare with a call."""
    families = _each_families(cls).values()
    return [*cls._class_defs.values(), *_pins_in(_class_terminals(cls)), *families]


def _check_calls(cls: type, made: Iterable[Declared | PartOption[Any]]) -> None:
    """Report each mistake in the calls that made *made*. Raise the first one that is fatal."""
    found = [err for item in made for err in item.mistakes]
    for err in found:
        _report_mistake(cls, err)
    for err in found:
        if err.fatal:
            raise err


def _mistake_at(cls: type, err: PartError) -> Where:
    """Return the place of *err*, a mistake of the type *cls*.

    It is where the user's file declares the attribute with the mistake. It
    is the class line of *cls* when the mistake is there, or when the class
    inherits the attribute from a class of ferrule.
    """
    line = _word_at(getattr(cls, "_class_at", None) or Where("?", 0), cls.__name__)
    if err.name:
        owner, shipped = _declarer(cls, err.name)
        if shipped:
            return line
        value: Any = vars(owner).get(err.name)
        value = inspect.unwrap(value)
        if isinstance(value, types.FunctionType):
            code = value.__code__
            return _word_at(Where(code.co_filename, code.co_firstlineno), err.name)
        # The caret can go on a word of the value only when the place covers the value.
        found = assigned_value(owner, err.name) if err.token else None
        spot = line_of(owner, err.name) if found is None else found[1](found[0])
        if spot is not None and err.where in (None, Where(spot.file, spot.line)):
            return spot
    return err.where or class_keyword(cls, err.token.removesuffix("=")) or line


def _word_at(line: Where, word: str) -> Where:
    """Return the place of *word* on *line*, or *line* itself when the word doesn't stand there."""
    source = current()._sources.get(line.file)
    if source is None:
        # A sheet file may have changed since an earlier record read it.
        linecache.checkcache(line.file)
        source = "".join(linecache.getlines(line.file))
    text = lines_of(source)[line.line - 1 : line.line]
    found = re.search(rf"\b{re.escape(word)}\b", "".join(text))
    return line if found is None else replace(line, col=found.start() + 1, length=len(word))


def _declarer(cls: type, name: str) -> tuple[type, bool]:
    """Return the class that declares *name* for *cls*, and whether that is a class of ferrule above it.

    A name that no class body assigns comes from `define()`, so the class
    that writes `define()` declares it.
    """
    # A body can also hold a bare annotation, such as `poles: int`.
    owners = (c for c in cls.__mro__ if name in vars(c) or name in inspect.get_annotations(c))
    owner = next(owners, None) or next((c for c in cls.__mro__ if "define" in vars(c)), cls)
    shipped = owner is not cls and owner.__module__.startswith("ferrule.hardware")
    if owner.__module__.startswith("ferrule.") and not shipped:
        # `Device`, `Cable`, `Strip` and `Terminals` declare each name for the classes below them.
        return cls, False
    return owner, shipped


def _check_part_name(cls: type[Device], name: str) -> None:
    """Report a part, a pin or a face of *cls* with the name of a method or a field of Device.

    It is a `part-name` finding while a project records, and a TypeError
    otherwise. After the finding, the device keeps the part, and the name
    after a dot still means the method or the field.
    """
    base = name.split("[")[0]
    if base not in _reserved():
        return
    label = f"a part can't be called {base!r}, because Device already uses that name"
    project = recording()
    if project is None:
        raise TypeError(f"{cls.__name__}.{base}: {label}. Rename the part.")
    if name in vars(cls):
        found = assigned_value(cls, name)
        line = (cls._class_at or _class_statement()) if found is None else found[1](found[0])
        at = Where(line.file, line.line)
        delattr(cls, name)
    elif any((owner, base) in project._part_names for owner in cls.__mro__):
        # The class body that declares the part has the finding.
        return
    else:
        at = where()
    project._part_names.add((cls, base))
    project.report(
        "part-name",
        site(at, label, base),
        hint=f"rename the part, such as {base}_pin",
    )


def _reserved() -> set[str]:
    return {n for n in dir(Device) if not n.startswith("_")} | set(_BASE_FIELDS)


def _use_identity(cls: type) -> None:
    # `@dataclass` gives a subclass field-by-field equality and no hash. A device
    # is one physical thing, so two declarations with equal options are still
    # two devices. Restore identity once per type.
    if cls.__dict__.get("__hash__", 0) is None:
        cls.__eq__ = object.__eq__
        cls.__hash__ = object.__hash__


def _kept(cls: type[Device], name: str, make: Callable[[type[Device]], V]) -> V:
    """Return the attribute *name* of *cls* itself. The first call sets it to `make(cls)`.

    A separate table keyed by class can keep the class in memory, even if its
    keys are weak. A value in it can be an enum member from the drawing file.
    The methods of that enum refer to the globals of the file, and the class
    is one of them.
    """
    if name not in vars(cls):
        setattr(cls, name, make(cls))
    return vars(cls)[name]


def _option_literals(cls: type[Device]) -> dict[str, tuple[Any, ...]]:
    """Return the values that the annotation of each option of *cls* allows, for a `Literal` one."""
    allowed: dict[str, tuple[Any, ...]] = {}
    try:
        hints = typing.get_type_hints(cls)
    except Exception:  # a hint that doesn't evaluate is not ours to check
        hints = {}
    for f in fields(cls):
        hint = hints.get(f.name)
        if typing.get_origin(hint) is PartOption:
            hint = typing.get_args(hint)[0]
        values = _literal_values(hint)
        if values is not None:
            allowed[f.name] = values
    return allowed


def _among(value: object, values: Iterable[object]) -> bool:
    """Say whether *value* is one of *values*, of the same type: 1 is not True."""
    return any(value == v and type(value) is type(v) for v in values)


def _listed(values: Sequence[object]) -> str:
    """Return *values* as a declaration writes them, joined by commas and a last "or"."""
    shown_values = [repr(v) for v in values]
    if len(shown_values) == 1:
        return shown_values[0]
    return f"{', '.join(shown_values[:-1])} or {shown_values[-1]}"


# The types of a value that a class attribute narrows an option to.
# A connector, such as M8_3, is a value too, so that `connector=M8_3` fixes a sensor's.
# So is a list of contacts or of words, which `_class_contacts` parses.
_PLAIN = (str, int, float, bool, type(None), Connector, Contacts, WordList)


def _restated(cls: type[Device], name: str) -> tuple[str, str]:
    """Return the value that the body of *cls* gives the option *name*, and what to say before it.

    The body assigns a plain value, a PartOption or a dataclass field. When
    it gives none, the value is the first one that the option allows, or
    `...` when any value may be right.
    """
    value = vars(cls).get(name, MISSING)
    if isinstance(value, PartOption | Field):
        value = value.default
    if value is not MISSING and value is not REQUIRED:
        # The class line narrows an option with a tuple.
        return shown(tuple(value) if isinstance(value, list) else value), "write "
    # The annotation in the body of *cls* hides the one that says which values are right.
    above = next(c for c in cls.__mro__[1:] if issubclass(c, Device))
    allowed = _option_literals(above).get(name)
    if allowed is None:
        return "...", "write "
    return shown(allowed[0]), f"write {name}={_listed(allowed)} on the class line, such as "


def _narrowable(cls: type[Device]) -> list[str]:
    """Return the options of *cls* that a part class may fix or narrow with a class keyword.

    They are the fields that a declaration writes, less the tag and the
    description, the options that `Host()` and `Main()` declare, and the
    options that `takes` maps, which a part class states as class values. An option that
    `takes` maps to a signal is a mode of the part, such as 4-20 mA or
    0-10 V, so a part class narrows it on the class line too.
    """
    # `fields()` leaves out the ClassVars, such as `terminals`.
    known = fields(cls) if hasattr(cls, "__dataclass_fields__") else ()
    return [
        f.name
        for f in known
        if f.init
        and f.name not in _BASE_FIELDS
        and (f.name not in cls.takes or cls.takes[f.name][0] == "signal")
        and not (f.metadata.get(HOST_OPTION) or f.metadata.get(MAIN_OPTION))
    ]


def _narrow(cls: type[Device], given: Mapping[str, object]) -> dict[str, tuple[Any, ...]]:
    """Return the values that *cls* and the classes above it narrow each option to.

    *given* holds the keywords of the class statement, such as
    `class QO120(Breaker, poles=1)`: one value fixes the option, and a tuple
    narrows it. Raise PartError, with the fix, for a
    keyword that is no option, an empty tuple, a value written twice, a list
    or a set, and a value that the option's annotation does not allow. Raise
    it for a list of contacts on a class that states its own contacts as
    parts, and for a contact in the body under the name of that list. Raise
    it too for a plain attribute or an annotation in the body that restates
    an inherited option, because the class line is where a part class
    narrows it. For a part that the body writes under the name of an
    inherited option, the error says to return it from `define()`, or to
    give it another name when the option builds no part of its name.
    Raise it for `main` on the class line or in the body, because each
    declaration says for itself whether it is the main switch.
    """
    name_of = cls.__name__

    def line(option: str, text: str) -> str:
        """Return the class line with `option=text` added to what it has."""
        words = {k: shown(v) for k, v in cls._lined.items()} | {option: text}
        bases = [base.__name__ for base in cls.__bases__]
        return f"class {name_of}({', '.join([*bases, *(f'{k}={v}' for k, v in words.items())])})"

    for name in _marked_options(cls, MAIN_OPTION):
        if isinstance(vars(cls).get(name), Decl):
            raise _in_body(
                cls,
                name,
                f"{name}= is an option that {name_of} inherits, so a row can't name a part by it",
                "give the part another name",
            )
        if name in given or name in vars(cls) or name in inspect.get_annotations(cls):
            label = "the drawing says which switch is the main one, and a class can't"
            hint = (
                f'remove {name} from {name_of}, and write {name_of}("DISC1", {name}=True) where '
                "you declare the switch"
            )
            raise (_on_line if name in given else _in_body)(cls, name, label, hint)
    options = _narrowable(cls)
    narrowed = dict(cls._narrowed)
    for listing in _lists(cls):
        option = listing.option
        parts = {name for name, value in vars(cls).items() if isinstance(value, Part)}
        if any(_family(name) == listing.family for name in parts - {option}):
            # The contacts of the body take the place of those that a class above lists.
            narrowed.pop(option, None)
        if option in given and any(
            _family(name) == listing.family for name in {*parts, *cls._class_defs} - {option}
        ):
            raise _on_line(
                cls,
                option,
                f"{name_of} states its own contacts, so it takes no {option}=",
                f"leave {option}= out, or remove the {listing.family} parts from the body",
            )
        body = vars(cls).get(option)
        if isinstance(body, Contact):
            sides = [("NO", body.poles), ("NC", body.nc)]
            listed = {f"{a.name}..{b.name}": kind for kind, poles in sides for a, b in poles}
            raise _in_body(
                cls,
                option,
                f"{option}= lists the contacts of {name_of}, so the class line writes them",
                f"write {line(option, json.dumps(listed, ensure_ascii=False))}, and remove "
                f"{option} = ... from the body",
            )
    for name, value in vars(cls).items():
        # The class line refuses a part, so the error for a part gives another way.
        if name in options and isinstance(value, Decl):
            # An option with no default leaves nothing under its name on the class.
            above = (vars(base)[name] for base in cls.__mro__[1:] if name in vars(base))
            builds_part = isinstance(next(above, None), PartOption)
            label = f"{name} is an option that {name_of} inherits, "
            if builds_part:
                label += f"and the device builds the part {name} from it"
                hint = (
                    f"to give {name_of} a part of its own, return it from define(): "
                    f'return {{**super().define(), "{name}": ...}}, and remove {name} = '
                    f"{shown(value)} from the body"
                )
            else:
                label += "so a row can't name a part by it"
                hint = f"give {shown(value)} another name"
            raise _in_body(cls, name, label, hint)
    annotated = inspect.get_annotations(cls)
    for name in annotated:
        # `fields()` still holds the inherited fields here, because @dataclass runs on the
        # class after this. So a name among them is an option that the class restates.
        if name in options:
            text, write = _restated(cls, name)
            raise _in_body(
                cls,
                name,
                f"{name} is an option that {name_of} inherits, and only its class line changes it",
                f"{write}{line(name, text)}, and remove {name}: ... from the body",
            )
    for name, value in vars(cls).items():
        if name in options and not isinstance(value, PartOption):
            raise _in_body(
                cls,
                name,
                f"{name} is an option that {name_of} inherits, and only its class line changes it",
                f"write {line(name, _restated(cls, name)[0])}, and remove {name} = "
                f"{shown(value)} from the body",
            )
    allowed: dict[str, tuple[Any, ...]] | None = None
    for name, value in given.items():
        if name not in options:
            if name in cls.takes or name in (*KEYWORDS, "tolerance"):
                label = f"{name} is a value that the part states"
                hint = f"write {name} = {shown(value)} in the body of the class"
            else:
                label = f"{name} is not an option of {name_of}"
                hint = (
                    f"use an option of {name_of}: {', '.join(options)}"
                    if options
                    else f"remove {name}=, because {name_of} has no options"
                )
            raise _on_line(cls, name, label, hint)
        value = _class_contacts(cls, name, value)
        if isinstance(value, (list, set, frozenset)) or (
            isinstance(value, tuple) and not all(isinstance(v, _PLAIN) for v in value)
        ):
            raise _on_line(
                cls,
                name,
                f"{name}= is a {type(value).__name__} that can't be read as values",
                f"write the values that the part allows as a tuple of text, numbers or None, "
                f"such as {name}=(...), or write one value",
            )
        values = value if isinstance(value, tuple) else (value,)
        if not all(isinstance(v, _PLAIN) for v in values):
            raise _on_line(
                cls,
                name,
                f"{shown(value)} is not a value",
                "write text, a number, None or a connector, or a tuple of them",
            )
        if not values:
            raise _on_line(
                cls,
                name,
                f"{name}=() is empty",
                f"give the values that the part allows, such as {name}=(...), or one value",
            )
        for v in values:
            if isinstance(v, Connector):
                _check_calls(cls, [v])
        twice = [v for v in values if list(map(repr, values)).count(repr(v)) > 1]
        if twice:
            raise _on_line(
                cls, name, f"{shown(twice[0])} is written twice", f"write {shown(twice[0])} once"
            )
        if allowed is None:
            allowed = _option_literals(cls)
        if name in allowed:
            wrong = [v for v in values if not _among(v, allowed[name])]
            if wrong:
                raise _on_line(
                    cls,
                    name,
                    f"{shown(wrong[0])} is not a value of {name}",
                    f"write one of {_listed(allowed[name])}, or a tuple of them",
                )
        if name in cls.takes:
            # A signal option holds text, and each value that the part allows must read.
            for v in values:
                read = parse(name, v, cls.takes[name][0])
                if isinstance(read, Wrong):
                    raise _on_line(cls, name, read.message, read.hint)
        narrowed[name] = values
    return narrowed


def _class_contacts(cls: type[Device], name: str, value: Any) -> Any:
    """Return *value*, the class line's keyword *name*, with each list of contacts or of words in it parsed.

    Any other keyword comes back as it is. A tuple holds the lists that the
    declaration can pick from. Raise PartError for a list that can't be read.
    """
    # A Python list can hold words. It never lists contacts.
    listing = None if isinstance(value, list) else _listing(cls, name)
    if (listing is None and name not in cls.word_lists) or isinstance(value, set | frozenset):
        return value

    def one(given: object) -> object:
        if listing is None:
            found = _words(cls, name, given)
        elif given is None:
            return None
        else:
            found = read(name, given, listing.first, hosted=cls.positioned, delayed=listing.delayed)
        if isinstance(found, Wrong):
            raise _on_line(cls, name, found.message, found.hint)
        return found

    return tuple(one(v) for v in value) if isinstance(value, tuple) else one(value)


def _lists(cls: type[Device]) -> tuple[ContactList, ...]:
    """Return each list of contacts that *cls* has (`Device.contact_list`)."""
    found = cls.contact_list
    return () if found is None else found if isinstance(found, tuple) else (found,)


def _check_list_options(device: Device) -> None:
    """Raise PartError when `contact_list` or `word_lists` names an option that *device* lacks.

    The class statement can't check it, because a base class may state the
    list and leave the option to its subclasses.
    """
    cls = type(device)
    listed = [("contact_list", one.option, "ContactsText") for one in _lists(cls)]
    listed += [("word_lists", option, "WordsText") for option in cls.word_lists]
    known = {f.name for f in fields(cls)}.union(device.__dict__, *map(vars, cls.__mro__))
    for name, option, kind in listed:
        if option not in known:
            raise _in_body(
                cls,
                name,
                f"the type has no option {option}",
                f"declare it in {{kind}}: {option}: {kind} | None = None",
                f'"{option}"',
            )


def _listing(cls: type[Device], option: str) -> ContactList | None:
    """Return the list of contacts of *cls* that *option* writes, or None."""
    return next((listing for listing in _lists(cls) if listing.option == option), None)


def _words(cls: type[Device], name: str, given: object) -> WordList | Wrong | None:
    """Parse *given*, the option *name* of *cls* that lists words (`Device.word_lists`).

    None stays None on an option that may be left out.
    """
    if given is None and getattr(cls, name, REQUIRED) is None:
        return None
    # An option with the name of the contacts can give the printed numbers of each one.
    return read_words(name, given, cls.word_lists[name], numbered=name == "contacts")


def _read_word_lists(device: Device, at: Where) -> None:
    """Parse each option of *device* that lists words, and keep the parsed list in its place.

    Raise `option-value` for a list that can't be read.
    """
    for name in type(device).word_lists:
        given = device.option(name)
        if given is REQUIRED:
            continue
        found = _words(type(device), name, given)
        if isinstance(found, Wrong):
            raise OptionError("option-value", at, found.message, found.hint, token=found.token)
        setattr(device, name, found)


def _read_contacts(device: Device, at: Where) -> None:
    """Parse each option of *device* that lists contacts, and keep the `Contacts` in its place."""
    for listing in _lists(type(device)):
        _read_list(device, listing, at)


def _read_list(device: Device, listing: ContactList, at: Where) -> None:
    """Parse the option of *listing* on *device*, and keep the `Contacts` in its place.

    Raise `option-value` for a list that can't be read. A class whose body
    states the parts of the family itself takes no list, so a declaration
    that writes one is `option-value` too.
    """
    cls = type(device)
    name, family = listing.option, listing.family
    written = name in device.__dict__.get("_given", frozenset())
    value = device.option(name)
    token = f"{name}="
    if any(_family(key) == family for key in cls._class_defs):
        if written and value is not None:
            problem = f"{cls.__name__} states its own contacts, so it takes no {name}="
            raise OptionError("option-value", at, problem, f"leave {name}= out", token=token)
        setattr(device, name, None)
        return
    if value is REQUIRED:
        return
    if value is None:
        default = next(f.default for f in fields(cls) if f.name == name)
        if written and default is not None:
            hint = f'write the contacts in physical order, such as {name}="NO NC"'
            raise OptionError(
                "option-value", at, f"{name}=None lists no contact", hint, token=token
            )
        return
    found = read(name, value, listing.first, hosted=cls.positioned, delayed=listing.delayed)
    if isinstance(found, Wrong):
        raise OptionError("option-value", at, found.message, found.hint, token=found.token)
    setattr(device, name, found)


def _read_delay(device: Device, at: Where) -> Delay | None:
    """Parse the delay of the timed contacts of *device*, or return None for a type that has none.

    Raise `option-value` when the declaration and the class line state no
    delay, or both, or a text that is no time. The page can't draw a timed
    contact without the kind of its delay.
    """
    if not any(listing.delayed for listing in _lists(type(device))):
        return None
    on, off = device.option("on_delay"), device.option("off_delay")
    if on is not None and off is not None:
        given = {"on_delay", "off_delay"} & device.__dict__.get("_given", frozenset())
        if len(given) == 1:
            # The class fixes the other one, so the declaration can only leave its own out.
            (own,) = given
            fixed = "off_delay" if own == "on_delay" else "on_delay"
            stated = f"{fixed}={shown(device.option(fixed))}"
            raise OptionError(
                "option-value",
                at,
                f"{type(device).__name__} has {stated}, and a timer has one delay",
                f"leave {own}= out, or use a class that does not fix {fixed}=",
                token=f"{own}=",
            )
        raise OptionError(
            "option-value",
            at,
            "a timer has on_delay= or off_delay=, not both",
            "keep on_delay= when the contact waits after the coil turns on, "
            "or off_delay= when it waits after the coil turns off",
            token="off_delay=",
        )
    if on is None and off is None:
        raise OptionError(
            "option-value",
            at,
            f"{type(device).__name__} has no delay, so the page can't draw its timed contacts",
            'write on_delay="5 s" when the contact waits after the coil turns on, '
            'or off_delay="5 s" when it waits after the coil turns off',
        )
    way: Literal["on", "off"] = "off" if on is None else "on"
    found = read_time(f"{way}_delay", off if on is None else on, way)
    if isinstance(found, Wrong):
        raise OptionError("option-value", at, found.message, found.hint, token=found.token)
    return found


def _with_delay(device: Device, defs: Mapping[str, Decl], at: Where) -> dict[str, Decl]:
    """Return *defs* with the delay of *device* on each contact in the family of a `delayed` list.

    The contacts from `contact_parts()` have it already, under any name. A
    contact that a `define()` writes itself in such a family gets it here.
    Raise `option-value` when no contact has the delay, because the coil
    would then print a delay that no contact shows.
    """
    delay = device._delay
    if delay is None:
        return dict(defs)
    lists = [listing for listing in _lists(type(device)) if listing.delayed]
    timed = {listing.family for listing in lists}
    found = {
        name: part._timed(delay) if isinstance(part, Contact) and _family(name) in timed else part
        for name, part in defs.items()
    }
    if not any(isinstance(part, Part) and part.delay is not None for part in found.values()):
        name, option = type(device).__name__, lists[0].option
        raise OptionError(
            "option-value",
            at,
            f"{name} has the {delay}, and none of its contacts is timed",
            f'list a timed contact, such as {option}="NO". If {name} has a define(), '
            "return the timed contacts of super().define() from it",
            token=f"{delay.way}_delay=",
        )
    return found


def _listed_contacts(device: Device) -> dict[ContactList, Contacts]:
    """Return the contacts of each list that *device* writes. A list with no contact is left out."""
    values = {listing: device.option(listing.option) for listing in _lists(type(device))}
    return {listing: value for listing, value in values.items() if isinstance(value, Contacts)}


def _check_used_options(device: Device, defs: Mapping[str, Decl], at: Where) -> None:
    """Warn about each option of the declaration that builds a part, but not on this class.

    A class can return a part of its own from `define()`, under the name of
    the part that an option builds. When `define()` returns *defs* for every
    other value of the option too, the value in the declaration changes
    nothing.
    """
    cls = type(device)
    listed = {listing.option for listing in _lists(cls)}
    for option in sorted(_part_options(cls) | listed):
        given = device.option(option)
        # `lamp=True` is right on a class that has a lamp of its own.
        agrees = isinstance(given, bool) and given == (option in defs)
        if option not in device.__dict__["_given"] or agrees:
            continue
        if _option_matters(device, option, defs):
            continue
        keyword = f"{option}={shown(given)}"
        fixed = cls._narrowed.get(option, ())
        needed = len(fixed) > 1 or not fixed and getattr(cls, option, REQUIRED) is REQUIRED
        reads = f"read it in define() with self.option({option!r})"
        current().report(
            "option-value",
            site(
                at,
                f"{keyword} changes nothing, because {cls.__name__} has the same parts with any {option}=",
                f"{option}=",
            ),
            hint=f"{reads}, or fix {option} on the line of class {cls.__name__} and remove it here"
            if needed
            else f"remove {option}=, or {reads}",
            level="warning",
        )


def _part_options(cls: type) -> set[str]:
    """Return the name of each `PartOption` of *cls* that builds a part."""
    return {
        name
        for klass in cls.__mro__
        for name, value in vars(klass).items()
        if isinstance(value, PartOption) and value.builds
    }


def _names_relays(cls: type) -> bool:
    """Say whether *cls* has the option `relays=`, a `ferrule.relays.RelayOption`."""
    option = inspect.getattr_static(cls, "relays", None)
    return isinstance(option, PartOption) and not option.builds


def _option_matters(device: Device, option: str, defs: Mapping[str, Decl]) -> bool:
    """Say whether another value of *option* gives *device* other parts than *defs*, or other faces."""
    cls = type(device)
    states = next(k for k in cls.__mro__ if option in inspect.get_annotations(k))
    defines = next(k for k in cls.__mro__ if "define" in vars(k))
    if issubclass(states, defines):
        # The type that states the option builds the part itself.
        return True
    listing, given = _listing(cls, option), device.option(option)
    if listing is not None:
        # A list of two contacts can add one beside the class's own, which this check leaves alone.
        single = [
            read(option, x, listing.first, hosted=cls.positioned, delayed=listing.delayed)
            for x in ("NO", "NC")
        ]
        others = [None, *single]
    else:
        others = _option_literals(cls).get(option, (True, False) if isinstance(given, bool) else ())
    project = current()
    known, mistakes = len(project.findings), dict(project._part_mistakes)
    # define() may keep what it reads on the device, so each value is tried on a copy.
    trial = object.__new__(cls)
    try:
        for value in others:
            trial.__dict__.clear()
            trial.__dict__.update(
                device.__dict__, _options=dict(device.__dict__.get("_options", {}))
            )
            setattr(trial, option, value)
            if (_drawn(trial.define()), trial.sides()) != (_drawn(defs), device.sides()):
                return True
    except Exception:  # define() reads the option when only another value makes it fail
        return True
    finally:
        del project.findings[known:]
        project._part_mistakes = mistakes
    # With no other value to try, nothing says that the option is ignored.
    return not others


def _drawn(defs: Mapping[str, Decl]) -> dict[str, tuple[type, dict[str, object]]]:
    """Return what each of *defs* holds, without the line and the class that made it."""
    made = ("declared", "at", "owner")
    return {
        name: (type(part), {k: v for k, v in vars(part).items() if k not in made})
        for name, part in defs.items()
    }


def _check_contact_numbers(device: Device, defs: Mapping[str, Decl], at: Where) -> None:
    """Raise `option-value` when a contact that *device* lists has the number of another part's pin.

    The two would be one screw. A number such as A1 on a contact is a
    mistake, because the coil has it.
    """
    parts = {name: part for name, part in defs.items() if isinstance(part, Part)}
    for listing in _listed_contacts(device):
        listed = [part for name, part in parts.items() if _family(name) == listing.family]
        for name, part in parts.items():
            shared = [n for one in listed for n in one.pin_names if n in part.pin_names]
            if part not in listed and shared:
                raise OptionError(
                    "option-value",
                    at,
                    f"{_and(shared)} in {listing.option}= "
                    f"{'is a pin' if len(shared) == 1 else 'are pins'} of {name} on {device.tag}",
                    "write the numbers that the maker prints on the contact",
                    token=f"{listing.option}=",
                )


def _moved_parts(
    moves: Mapping[str, tuple[str, ...]], parts: Mapping[str, Part]
) -> dict[str, tuple[str, ...]]:
    """Return *moves* with the parts in *parts* that each moved name means.

    A moved name is a part, or a family such as `aux`, which means each part
    of it that *moves* does not list by its own name. A name that the device
    does not have is left out.
    """
    listed = {name for moved in moves.values() for name in moved}
    return {
        mover: tuple(
            part
            for name in moved
            for part in parts
            if part == name or (_family(part) == name and part not in listed)
        )
        for mover, moved in moves.items()
    }


def _pick_options(device: Device, at: Where) -> None:
    """Give each option that the declaration of *device* leaves out the value that its class fixes.

    Raise `option-value` for a value that the class does not allow, for an
    option that the class narrows to several values and the declaration
    leaves out, and for a required option that nothing gives.
    """
    cls = type(device)
    given = device.__dict__.get("_given", frozenset())
    name_of = cls.__name__
    for name, values in cls._narrowed.items():
        if name in given:
            value = device.option(name)
            if not _among(value, values):
                hint = (
                    f"leave {name}= out, because {name_of} is always {values[0]!r}"
                    if len(values) == 1
                    else f"give {name} one of {_listed(values)}"
                )
                raise OptionError(
                    "option-value",
                    at,
                    f"{name}={shown(value)} is not allowed: {name_of} allows {_listed(values)}",
                    hint,
                    token=f"{name}=",
                )
        elif len(values) == 1:
            setattr(device, name, values[0])
        else:
            raise OptionError(
                "option-value",
                at,
                f"{name_of} lets you choose {name}, and the declaration leaves it out",
                f"give {name} one of {_listed(values)}",
                token=f"{name_of}(",
            )
    for f in fields(cls):
        if f.name not in _BASE_FIELDS and device.option(f.name) is REQUIRED:
            allowed = _option_literals(cls).get(f.name)
            hint = f"give {f.name}="
            if allowed is not None:
                hint = f"give {f.name} one of {_listed(allowed)}"
            elif _listing(cls, f.name) is not None:
                hint = f'write its contacts in physical order, such as {f.name}="NO NC"'
            elif f.name in cls.word_lists:
                hint = f'write its {f.name}, such as {f.name}="{cls.word_lists[f.name]}"'
            raise OptionError(
                "option-value",
                at,
                f"{name_of} needs {f.name}=, and the declaration leaves it out",
                hint,
                token=f"{name_of}(",
            )


def _settings(cls: type[Device], options: Mapping[str, Any], device: Device) -> dict[str, str]:
    """Return each option of *device* that has a choice of values on *cls*, with its value as text.

    The options are those in *options*, and each option that `takes` maps
    to a signal. The choice is the values that *cls* narrows the option to,
    else the values of its `Literal` annotation. A signal option that *cls*
    does not narrow allows any signal, so it is a choice too. So is the
    option that lists the contacts, whose text is the words, and each option
    that lists other words. An option with one value, or with the value
    None, is left out.
    """
    allowed = _kept(cls, "_literals", _option_literals)
    signals = [name for name, (kind, *_) in cls.takes.items() if kind == "signal"]
    lists = {*cls.word_lists, *(listing.option for listing in _lists(cls))}
    found: dict[str, str] = {}
    for name in [*options, *signals]:
        value = options[name] if name in options else device.option(name)
        if name in cls._narrowed:
            choice = len(cls._narrowed[name]) > 1
        else:
            choice = name in {*signals, *lists} or len(allowed.get(name, ())) > 1
        if choice and value is not None:
            found[name] = str(value)
    return found


def _check_literals(device: Device, options: dict[str, Any], at: Where) -> None:
    cls = type(device)
    # A type in a file that postpones its annotations has them as text.
    flags = {f.name: (True, False) for f in fields(cls) if f.type in (bool, "bool")}
    allowed = _kept(cls, "_literals", _option_literals)
    defaults = {f.name: f.default for f in fields(cls)}
    for name, values in (flags | allowed).items():
        value = options[name] if name in options else getattr(device, name)
        if name in flags and value is defaults[name]:
            # The class chose this value, such as None, so the drawing can't correct it.
            continue
        if not any(value == v and type(value) is type(v) for v in values):
            listed = ", ".join(repr(v) for v in values)
            raise OptionError(
                "option-value",
                at,
                f"{name}={shown(value)} is not allowed",
                f"give {name} one of {listed}",
                token=f"{name}=",
            )


def _check_connectors(device: Device, options: dict[str, Any], at: Where) -> None:
    """Raise OptionError when an option annotated `Connector` has a wrong value.

    An annotation of `Connector | None` lets None stand for no connector,
    and `Connector` alone does not. A required one has the default
    `REQUIRED`, which `_pick_options` reports when the declaration leaves
    it out. So `define()` reads a connector, or None
    where the annotation allows it, and checks nothing. A connector whose
    own table has a mistake raises that mistake again.
    """
    cls = type(device)
    for name, takes_none in _kept(cls, "_connectors", _connector_options).items():
        value = options.get(name)
        if isinstance(value, Connector):
            _check_calls(cls, [value])
        if isinstance(value, Connector) or (value is None and takes_none):
            continue
        raise OptionError(
            "option-value",
            at,
            f"{name}={shown(value)} is not a connector",
            f"give {name}= a connector, such as M12_4",
            token=f"{name}=",
        )


def _connector_options(cls: type[Device]) -> dict[str, bool]:
    """Return each option of *cls* that is annotated `Connector`, and whether it allows None.

    A type whose annotations do not evaluate, such as one that names a
    class that its module never imports, is read from the text of each
    annotation, so its connector options are still checked.
    """
    try:
        hints: dict[str, Any] = typing.get_type_hints(cls)
    except Exception:  # the annotation's text says enough
        hints = {f.name: f.type for f in fields(cls)}
    found: dict[str, bool] = {}
    for name, hint in hints.items():
        if isinstance(hint, str):
            if re.search(r"\bConnector\b", hint):
                found[name] = re.search(r"\bNone\b|\bOptional\b", hint) is not None
        elif Connector in (hint, *typing.get_args(hint)):
            found[name] = type(None) in typing.get_args(hint)
    return found


def _check_texts(device: Device, options: dict[str, Any], at: Where) -> None:
    """Report each option annotated `str` or `str | None` whose value is not text, as `text-value`.

    The finding is where the value is written: in the declaration at *at*,
    or on the class line that fixes the option. The device stays on the
    drawing. The option becomes None in *options* and on the device, or a
    stand-in such as `<5>` when its annotation allows no None. *options*
    leaves out the options in `takes`, which are parsed already. The default
    of the type, such as `mode: str = None`, is the choice of its author, so
    it is no finding.
    """
    cls = type(device)
    defaults = {f.name: f.default for f in fields(cls)}
    for name, takes_none in _kept(cls, "_texts", _text_options).items():
        value = options.get(name)
        if name not in options or isinstance(value, str) or (value is None and takes_none):
            continue
        fixed = name in cls._narrowed and name not in device.__dict__["_given"]
        if not fixed and value is defaults[name]:
            continue
        written = _option_owner(cls, name)._class_at if fixed else at
        current().report(
            "text-value",
            site(written or at, f"{shown(value)} is not text", f"{name}="),
            hint=f'write the text in quotes, such as {name}="..."',
        )
        options[name] = None if takes_none else f"<{shown(value)}>"
        setattr(device, name, options[name])


def _text_options(cls: type[Device]) -> dict[str, bool]:
    """Return each option of *cls* that is annotated `str` or `str | None`, and whether it allows None.

    A type whose annotations do not evaluate is read from the text of each
    annotation.
    """
    try:
        hints: dict[str, Any] = typing.get_type_hints(cls)
    except Exception:  # the annotation's text says enough
        hints = {f.name: f.type for f in fields(cls)}
    found: dict[str, bool] = {}
    for f in fields(cls):
        hint = hints[f.name]
        if typing.get_origin(hint) is PartOption:
            hint = typing.get_args(hint)[0]
        if hint in _TEXT:
            found[f.name] = hint not in (str, "str")
    return found


def _marked_options(cls: type[Device], mark: str) -> tuple[str, ...]:
    """Return the options of *cls* whose field has *mark* in its metadata, in field order.

    `HOST_OPTION` marks an option that `Host()` declares. It names the device
    that this one plugs into, and a `Bus` reads it. `MAIN_OPTION` marks the
    option that `Main()` declares.
    """
    return tuple(f.name for f in fields(cls) if f.name not in _BASE_FIELDS and f.metadata.get(mark))


def _bus_power(
    device: Device, buses: Mapping[str, Bus], hosts: Sequence[str], at: Where
) -> dict[str, BusPower]:
    """Return the power that *device* takes through its host's bus, for each Bus in *buses*.

    Read the option that each Bus names into the host's record. Report a
    missing host, a host that is not a declared device, and a host with no
    Load part of the name that the Bus gives. The power's host is then an
    `Unusable` with the reason. Report an option in *hosts* that the
    declaration gives and that no Bus reads.
    """
    project = current()
    tag = device.tag
    found: dict[str, BusPower] = {}
    for name, bus in buses.items():
        given = device.option(bus.option)
        keyword = f"{bus.option}="
        hint = f"name the device that {tag} plugs into in {keyword}"
        rec = vars(given).get("_rec") if isinstance(given, Device) else None
        host: DeviceRec | Unusable
        if given is None:
            label = f"{tag} takes its {name} power through another device's bus, "
            label += f"and no {keyword} names that device"
            project.report(
                "bus-host",
                site(at, label, f'"{tag}"'),
                hint=f"write {keyword} with the device that {tag} plugs into",
            )
            host = Unusable(f"no {keyword} names the device whose bus powers it")
        elif not isinstance(rec, DeviceRec):
            label = f"{keyword} names no declared device"
            project.report("bus-host", site(at, label, keyword), hint=hint)
            host = Unusable(label)
        elif not isinstance(rec.parts.get(bus.part), Load):
            label = f"{rec.tag} has no {bus.part} load to power {tag}"
            project.report("bus-host", site(at, label, keyword), hint=hint)
            host = Unusable(f"{rec.tag} has no {bus.part} load")
        else:
            host = rec
        found[name] = BusPower(host, bus.part)
    read = {bus.option for bus in buses.values()}
    for option in hosts:
        if option not in read and device.option(option) is not None:
            keyword = f"{option}="
            label = f"{tag} takes no power through another device's bus"
            project.report("bus-host", site(at, label, keyword), hint=f"remove {keyword}")
    return found


# How a type annotates a text option. `takes` can read such an option as a voltage or a signal.
_TEXT = (str, str | None, "str", "str | None")


_PART_FACTS = ("part", "maker", "catalog")
# The facts that describe one part number. A class that states its own `part` does not
# inherit them. Each keyword value that a part class states, such as `volts = "24vdc"`,
# describes one part number too, and `_check_part_facts` drops it in the same way.
_PER_PART = ("catalog",)


def _check_part_facts(cls: type[Device]) -> None:
    """Check the part facts that *cls* states, and drop the ones that describe another part.

    Raise PartError when *cls* annotates `part`, `maker` or `catalog`, or sets
    one to a value that is not text or to blank text. Under `@dataclass`, an
    annotation would make the name a field. The generated `__init__` would
    then write the field's default on each device and hide the class's value.

    A class that sets `part` in its own body names another part than its
    parent does. So each fact in `_PER_PART`, and each keyword value of the
    parent's part class, that the class doesn't state itself is set to
    None. The class never shows its parent's text or ratings for another
    part number. `maker` is inherited, because a variant of a part usually
    has the same maker.
    """
    own = vars(cls)
    if "part" in own:
        # `_stated` is still the parent's here: __init_subclass__ sets the class's own later.
        for name in (*_PER_PART, *cls._stated):
            if name not in own:
                setattr(cls, name, None)
    check_fact_texts(cls)


def check_fact_texts(cls: type, facts: Sequence[str] = _PART_FACTS) -> None:
    """Raise PartError when *cls* annotates `part`, `maker` or `catalog`, or sets one to blank or non-text.

    The part class of a device, a cable, a strip and a terminal state these
    facts. *facts* names the ones to check. A strip class leaves out `part`
    when it states a part class of terminals there.
    """
    for name in facts:
        check_plain(cls, name, f'{name} = "..."')
        value = getattr(cls, name)
        if value is not None and not isinstance(value, str):
            hint = f'write it in quotes, such as {name} = "{shown(value)}"'
            raise _in_body(cls, name, f"{shown(value)} is not text", hint)
        if value is not None and not value.strip():
            hint = f"write the {name}, or leave {name} out of the class"
            raise _in_body(cls, name, "the text is blank", hint)


def check_plain(cls: type, name: str, example: str) -> None:
    """Raise PartError when *cls* annotates *name*, a fact that a class states as a plain attribute.

    An annotation with `ClassVar` is right, because `@dataclass` makes no
    keyword of it.
    """
    if name in field_names(cls):
        raise _annotated(cls, name, example)


def _annotated(cls: type, name: str, example: str) -> PartError:
    """Return the error for the annotation of *name*, a fact that a class states as a plain attribute."""
    return _in_body(
        cls,
        name,
        f"the annotation makes {name} a keyword of the declaration",
        f"write it as a plain class attribute, such as {example}, with no annotation",
    )


def read_class_gauge(cls: type) -> Gauge | None:
    """Return the size that the cable class *cls* states, or raise PartError for a mistake in it."""
    check_plain(cls, "gauge", 'gauge = "18 AWG"')
    return class_gauge(cls)


# The facts of a class body that are True or False, such as `contactor`.
_FLAGS = [n for n, kind in inspect.get_annotations(Device).items() if kind == "ClassVar[bool]"]
# Every fact that a class of any kind can state in its body.
_BODY_FACTS = (*_PART_FACTS, "gauge", *DEVICE_FACTS, *_FLAGS, *TERMINAL_FACTS, *CABLE_FACTS)


def _check_annotations(cls: type[Device]) -> None:
    """Raise PartError when *cls* annotates `labels` or `leads`, or a fact that `@dataclass` would refuse.

    `@dataclass` stops the run at an annotated fact whose value is a dict or
    a list, such as `takes: dict = {...}`. Without `@dataclass` it is right.
    """
    check_plain(cls, "labels", LABELS)
    check_plain(cls, "leads", LEADS)
    own = vars(cls)
    refused = [name for name in DEVICE_FACTS if type(own.get(name)).__hash__ is None]
    if refused and is_dataclass_statement(cls):
        for name in refused:
            check_plain(cls, name, fact_example(name))


def check_facts(cls: type, names: Iterable[str], flags: Iterable[str] = ()) -> None:
    """Raise PartError for the first of the facts *names* and *flags* of *cls* with a wrong type."""
    if found := wrong_fact(cls, names, flags):
        name, wrong = found
        raise _in_body(cls, name, wrong.message, wrong.hint, wrong.token)


def _check_own(device: Device, name: str) -> None:
    """Raise PartError when *device* has a wrong value for the fact *name*, such as one from a property."""
    if wrong := wrong_value(name, getattr(device, name)):
        cls = type(device)
        # A cached property leaves its value on the device too.
        assigned = name in vars(device) and not has_property(device, name)
        if assigned and any("define" in vars(k) for k in _user_classes(cls)):
            # The `define()` of the class gives the device this value.
            name = "define"
        raise _in_body(cls, name, wrong.message, wrong.hint, wrong.token)


def _user_classes(cls: type) -> list[type]:
    """Return *cls* and the classes above it that ferrule doesn't ship."""
    own = [k for k in cls.__mro__ if not k.__module__.startswith("ferrule.")]
    return [k for k in own if k is not object]


def _runs_code(cls: type) -> bool:
    """Say whether the body of *cls* has code that can read what the class declares.

    That is a method, a property or another descriptor. The methods that
    `@dataclass` writes don't count, and neither do those of `Generic` or
    those such as `__repr__` that the build never reads a part through.
    """
    if cls.__module__ == "typing":
        return False
    hooks = ("__init__", "__new__", "__post_init__", "__init_subclass__", "__getattribute__")
    for name, value in vars(cls).items():
        declared = isinstance(value, Declared | PartOption)
        if declared or name.startswith("__") and name not in hooks:
            continue
        code = getattr(value, "__code__", None)
        if hasattr(type(value), "__get__") and getattr(code, "co_filename", "") != "<string>":
            return True
    return False


def _check_mixins(cls: type[Device], made: Mapping[str, Decl]) -> None:
    """Raise PartError for a part in a mixin that is no Device, because no device gets the part.

    *made* is what `define()` returned. This checks a part such as a `Load`, and
    a `Jumper` and the like. It never checks a lone `Pin`, which a class body
    can use like any constant.
    It reports nothing in doubt: when a class of the user has a method or a
    property that can read the part, and when the device has one of the
    part's pins.
    """
    owners = [k for k in _user_classes(cls) if not issubclass(k, Device)]
    found = [
        (owner, name, item)
        for owner in owners
        for name, item in vars(owner).items()
        # A class before the mixin can declare the name again, and that part counts.
        if isinstance(item, Decl)
        and not isinstance(item, Pin)
        and inspect.getattr_static(cls, name) is item
    ]
    if not found or any(map(_runs_code, _user_classes(cls))):
        return
    parts = [item for item in made.values() if isinstance(item, Part)]
    pins = {pin.name for item in parts for pin in item.pins}
    pins |= {item.name for item in made.values() if isinstance(item, Pin)}
    for owner, name, item in found:
        used = isinstance(item, Part) and pins & {pin.name for pin in item.pins}
        if used or any(item is one for one in made.values()):
            continue
        raise _in_body(
            cls,
            name,
            f"{owner.__name__} is no subclass of Device, so {{kind}} has no part {name}",
            f"write {name} in the body of {{kind}}",
        )


def _defined(device: Device) -> dict[str, Decl]:
    """Return what `define()` of *device* declares, or raise PartError when it is no dict of parts.

    `define()` can set `terminals` and `sides` on the device too, so this
    checks both after the call.
    """
    _check_own(device, "define")
    cls, made = type(device), device.define()
    if not named_dict(made):
        raise _in_body(
            cls,
            "define",
            f"define() returns {shown(made)}, which is not a dict from names to parts",
            "return the parts at its end, such as return "
            '{**super().define(), "lamp": Load("X1", "X2")}',
        )
    for name, item in made.items():
        if not isinstance(item, Decl):
            raise _in_body(
                cls,
                "define",
                f"define() returns {shown(item)} for {name}, which declares nothing",
                "return a Part, a Pin, an Attach, a Jumper, a Joins, a Group or a Bus",
            )
    _check_own(device, "sides")
    _check_own(device, "terminals")
    _check_calls(cls, [*made.values(), *_pins_in(device.terminals), *cls._families.values()])
    _check_mixins(cls, made)
    pins = _pins_in(device.terminals)
    for name, item in made.items():
        if name != "earth":
            pins += item.pins if isinstance(item, Part) else [item] if isinstance(item, Pin) else []
    # An optional `earth`, with spare=True, gives way to an earth pin that the class adds, and to
    # any pin of the class with its name.
    usual = made.get("earth")
    given = (
        isinstance(usual, Pin)
        and usual.spare
        and any(p.function == "Earth" or p.name == usual.name for p in pins)
    )
    return {name: item for name, item in made.items() if not (given and name == "earth")}


def _class_terminals(cls: type[Device]) -> Sequence[PinLike]:
    """Return the `terminals` that the class body of *cls* lists, or none when a property gives them."""
    listed = cls.terminals
    return listed if isinstance(listed, tuple | list) else ()


def _pins_in(terminals: Sequence[PinLike]) -> list[Pin]:
    return [t for t in terminals if isinstance(t, Pin)]


def _generic(cls: type[Device]) -> str:
    """Return the name of the first class up the MRO of *cls* whose `part` is None.

    For a part class such as `C0_04THM(PlcModule)` it is "PlcModule", and so
    it is for a subclass of `C0_04THM`. For a type with no part, such as
    `ControlRelay`, it is the type's own name.
    """
    return next(c for c in cls.__mro__ if getattr(c, "part", None) is None).__name__


def _part_class(cls: type) -> type | None:
    """Return the class that states the part number of *cls*, or None when it has none.

    It is the first class in the MRO that sets `part` in its own body:
    `RS4N_DE` for `RS4N_DE`, and for a subclass of it that keeps its part.
    """
    if getattr(cls, "part", None) is None:
        return None
    return next(c for c in cls.__mro__ if "part" in vars(c))


def class_key(cls: type) -> str:
    """Return the name that the build keeps for part class *cls*: its module and qualified name.

    Two classes in two modules may share a name, such as a shop's own
    `RS4N_DE` beside the shipped one, so the build never keys on `__name__`.
    """
    return f"{cls.__module__}.{cls.__qualname__}"


@dataclass(frozen=True)
class _Stated:
    """A keyword value that a part class states in its body, such as `volts = "24vdc"`.

    `raw` is the value as the class writes it, and `read` the quantity that
    it parses to. `kind` and `parts` are the keyword's entry in `takes`. A
    `tolerance` describes the parts that `volts=` describes. `part_class` is
    the class's `class_key()`, and `at` the line of its class statement.
    """

    raw: Any
    read: Quantity
    kind: Kind
    parts: tuple[str, ...]
    part_class: str
    at: Where


def _class_statement() -> Where:
    """Return the line of the class statement that runs `Device.__init_subclass__`."""
    frame = sys._getframe(1)
    while frame.f_back is not None and frame.f_code.co_name == "__init_subclass__":
        frame = frame.f_back
    return Where(frame.f_code.co_filename, frame.f_lineno or 0)


def _owned_define(cls: type, define: types.FunctionType) -> Callable[..., Any]:
    """Return *define* wrapped so that `DEFINING` names *cls* while it runs.

    Each Part, Group and Bus that is made meanwhile keeps *cls* as its
    `owner`, so the build knows which class stated its rating, even when a
    helper function makes it.
    """

    @functools.wraps(define)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        token = DEFINING.set(cls)
        try:
            return define(self, *args, **kwargs)
        finally:
            DEFINING.reset(token)

    return wrapper


# The devices whose own `__post_init__` is running, innermost last.
_ASSEMBLING: ContextVar[tuple[Device, ...]] = ContextVar("ferrule.assembling", default=())


def _assembling(post_init: types.FunctionType) -> Callable[..., Any]:
    """Return *post_init* wrapped so that `_ASSEMBLING` ends with the device while it runs.

    A `.mount()` that the device's class makes on the device in its own
    `__post_init__` mounts what ships with the part.
    """

    @functools.wraps(post_init)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        token = _ASSEMBLING.set((*_ASSEMBLING.get(), self))
        try:
            return post_init(self, *args, **kwargs)
        finally:
            _ASSEMBLING.reset(token)

    return wrapper


def _assemblers(cls: type) -> frozenset[types.CodeType]:
    """Return the code of each `__post_init__` that *cls* and its bases write themselves."""
    codes = set()
    for kind in cls.__mro__:
        own = getattr(vars(kind).get("__post_init__"), "__wrapped__", None)
        if isinstance(own, types.FunctionType):
            codes.add(own.__code__)
    return frozenset(codes)


def _untagged(cls: type) -> str:
    """Return the tag that a device of *cls* declared with no tag shows until it takes one."""
    return f"<{cls.__name__}>"


def _class_values(cls: type[Device], at: Where) -> dict[str, _Stated]:
    """Return each keyword value that *cls* states in its body, or inherits from a part class above.

    A keyword value is a plain class attribute named for a keyword that the
    type takes, such as `volts = "24vdc"` on a relay module's part class.
    `tolerance` is one too, on a type that takes `volts=`. *at* is the line
    of the class statement of *cls*.

    Raise PartError when the class:

    - states a value for a keyword that the type does not take;
    - states no part number, or keeps the part number of a class above it;
    - states a value that does not parse;
    - states two values for the draw or the rating of the same parts;
    - annotates a rating keyword, such as `volts: str = "24vdc"`;
    - states a value for an option that each declaration must write;
    - inherits a value from a class that is not a device type;
    - inherits a value, keeps its part number, and maps the keyword in
      `takes` to other parts.

    An annotated option of `takes` is a dataclass field, and its default is
    not a keyword value.
    """
    found: dict[str, _Stated] = {}
    for name in dict.fromkeys((*KEYWORDS, "tolerance", *cls.takes)):
        owner = next((k for k in cls.__mro__ if name in vars(k)), None)
        if owner is None or vars(owner)[name] is None:
            continue
        entry = cls.takes.get("volts" if name == "tolerance" else name)
        if owner is not cls:
            if name in inspect.get_annotations(owner):
                continue
            if not issubclass(owner, Device):
                raise _in_body(
                    cls,
                    name,
                    f"{owner.__name__} states {name} = {shown(vars(owner)[name])}, and only a "
                    "part class states a keyword value",
                    f"move it to the part class {cls.__name__}",
                )
            inherited = vars(owner).get("_stated", {}).get(name)
            if inherited is None:
                continue
            if entry is None or tuple(entry[1:]) != inherited.parts:
                does = f"leaves out {name}=" if entry is None else f"maps {name}= to other parts"
                raise _in_body(
                    cls,
                    "takes",
                    f"takes {does}, but {owner.__name__} states "
                    f"{name} = {shown(inherited.raw)} for {_and(list(inherited.parts))}, and "
                    f"{cls.__name__} keeps its part number {cls.part}",
                    f"keep the takes entry of {owner.__name__}, or set part to name another part",
                )
            found[name] = inherited
            continue
        if name in inspect.get_annotations(cls):
            if name in (*KEYWORDS, "tolerance"):
                raise _annotated(cls, name, f"{name} = {shown(vars(cls)[name])}")
            continue
        if entry is None:
            raise _in_body(
                cls,
                name,
                f"{cls.__name__} takes no {name}=, so the value describes no part",
                f"remove it, or map {name!r} to its parts in takes",
            )
        stater = _part_class(cls)
        if stater is None:
            raise _in_body(
                cls,
                name,
                f"only a part class states a keyword value, and {cls.__name__} states no part "
                "number",
                f'set part = "...", or write {name}= in each declaration',
            )
        if stater is not cls:
            raise _in_body(
                cls,
                name,
                f"{cls.__name__} keeps the part number {cls.part} of {stater.__name__}, so its "
                f"ratings are {stater.__name__}'s",
                f"set part to name another part, or remove {name}",
            )
        field = getattr(cls, "__dataclass_fields__", {}).get(name)
        unset = field is not None and any(field.default is d for d in (MISSING, REQUIRED))
        if field is not None and unset and field.default_factory is MISSING:
            raise _in_body(
                cls,
                name,
                f"each declaration must write {name}=, so a class value never stands in for it",
                f"remove {name}, and write {name}={shown(vars(cls)[name])} in each declaration",
            )
        raw = vars(cls)[name]
        kind, *parts = entry
        if name == "tolerance":
            kind, read = "tolerance", read_tolerance(name, raw)
        else:
            read = parse(name, raw, kind)
        if isinstance(read, Voltage) and len(parts) == 2 and read.ac and read.dc:
            # A supply output pair gives AC or DC, as a Rail.supply() does.
            read = Wrong(f"{name}={shown(raw)} gives AC and DC", "state one of them", f"{name}=")
        if isinstance(read, Wrong):
            raise _in_body(cls, name, read.message, read.hint)
        found[name] = _Stated(raw, read, kind, tuple(parts), class_key(cls), at)
    slots: dict[tuple[str, frozenset[str]], list[str]] = {}
    for name, stated in found.items():
        if stated.kind in ("draw", "rating"):
            slots.setdefault((stated.kind, frozenset(stated.parts)), []).append(name)
    for (kind, _), names in slots.items():
        if len(names) > 1:
            raise _in_body(
                cls,
                names[-1],
                f"{_and(names)} each state the {kind} of the same parts",
                f"keep {_or(names)}",
            )
    return found


def _check_fixed_parts(cls: type[Device], defs: Mapping[str, Decl]) -> None:
    """Raise PartError when *cls* fixes an option of `takes` to another value than its part writes.

    `class Contra(LoopTransmitter, signal="4..20ma")` with `loop =
    Through(..., signal="0..10vdc")` in its body states two signals for one
    part. The build would read the part's and drop the class line's, so the
    error names both values. Only the parts
    in the class body are checked, because define() runs when a device is
    declared.
    """
    for name, values in cls._narrowed.items():
        if name not in cls.takes or len(values) != 1:
            continue
        kind, *on = cls.takes[name]
        fixed = parse(name, values[0], kind)
        for key in on:
            part = defs.get(key)
            if not isinstance(part, Part) or kind not in part.stated:
                continue
            written = part.stated[kind]
            if written != fixed:
                # A class above *cls* may fix the value. The message names that class, and names
                # *cls* as the class whose part writes the other value.
                owner = _option_owner(cls, name)
                its = "its" if owner is cls else f"{cls.__name__}'s"
                raise _in_body(
                    cls,
                    key,
                    f"{owner.__name__}(..., {name}={shown(values[0])}) fixes {name} to {fixed}, "
                    f"and {its} part {key} writes {name}={written}",
                    f"write the {name} in one place",
                    token=f"{name}=",
                )


def _each_families(cls: type[Device]) -> dict[str, Each]:
    """Return each family that *cls* declares with `Each`.

    A class that declares the name again with no symbol drops the symbol of
    a class above it. A class that declares the name again as a part drops
    the family.
    """
    found: dict[str, Each] = {}
    for k in reversed(cls.__mro__):
        for name, value in vars(k).items():
            if isinstance(value, Each):
                found[name] = value
            else:
                found.pop(name, None)
    return found


def _option_owner(cls: type[Device], name: str) -> type[Device]:
    """Return the class that gives option *name* of *cls* its value when a declaration leaves it out.

    It is the nearest class that fixes the option on its class line, such
    as `class Fixed(Transmitter, signal="0..10vdc")`, or that annotates it
    with a default, such as `LoopTransmitter`.
    """
    return next(
        (
            k
            for k in cls.__mro__
            if issubclass(k, Device)
            and (name in vars(k).get("_lined", ()) or name in inspect.get_annotations(k))
        ),
        cls,
    )


def _stated_by(owner: type | None) -> str | None:
    """Return the `class_key()` of *owner* when it is a part class, else None."""
    return class_key(owner) if owner is not None and getattr(owner, "part", None) else None


def _other_part(cls: type[Device], owner: type | None) -> bool:
    """Say whether *owner* is a part class of another part than *cls*.

    A class that sets its own `part` names another part than the classes
    above it. A rating that a part class above it writes on a part describes
    that class's part, so it does not hold for *cls*. The rule is the one
    that `_check_part_facts` applies to keyword values.
    """
    if owner is None or getattr(owner, "part", None) is None:
        return False
    return _part_class(owner) is not _part_class(cls)


def _unrated(group: Group) -> Group:
    """Return a copy of *group* with no `per_point` and no `per_common`."""
    out = copy.copy(group)
    out.per_point = out.per_common = None
    out.at = None
    return out


def _check_moves(cls: type[Device]) -> None:
    """Raise PartError when the type's `moves` lists one part under two parts that move it."""
    mover_of: dict[str, str] = {}
    for mover, moved in cls.moves.items():
        for part in moved:
            other = mover_of.setdefault(part, mover)
            if other != mover:
                raise _in_body(
                    cls,
                    "moves",
                    f"{other!r} and {mover!r} both move {part!r}",
                    f"list {part!r} only under the part that moves it",
                    token=f'"{part}"',
                )


def _colon_pins(
    project: RecordedProject,
    cls: type[Device],
    defs: Mapping[str, Decl],
    rec: DeviceRec,
    at: Where,
) -> None:
    """Note each pin name of *rec* that has a colon, with the place that declares it.

    The place is the class body that declares the pin. For a label that the
    class's `labels` gives, it is the key that gives it. When no class body
    declares it, such as a pin that `define()` makes in place of a class
    part, the place is *at*, the device's declaration. The project reports
    the warnings once the file has run (`RecordedProject.report_colon_pins`).
    """
    renamed = {new: old for old, new in rec.relabeled.items()}
    for name in rec.pins:
        if ":" in name:
            if name in renamed:
                owner = _labels_owner(cls)
                key = dict(keys_of(owner, "labels")).get(renamed[name])
                declared = key or line_of(owner, "labels")
            else:
                declared = _pin_declared_at(cls, defs, name)
            project._colon_pins.append((declared or at, name, None if declared else rec))


def _pin_declared_at(cls: type[Device], defs: Mapping[str, Decl], pin: str) -> Where | None:
    """Return where a class body of *cls* declares *pin*, or None when no class body does.

    The pin is declared in the first part or pin of *defs* that names it, or
    else in the class's `terminals`. A class body declares a part or a pin
    when it assigns that very object. A part that `define()` makes in place
    of a class part has the class part's name, but no class body declares it.
    """
    items: list[tuple[str, object]] = [
        (name, item)
        for name, item in defs.items()
        if (isinstance(item, Part) and any(p.name == pin for p in item.pins))
        or (isinstance(item, Pin) and item.name == pin)
    ]
    for name, item in items:
        owner = next((k for k in cls.__mro__ if vars(k).get(name) is item), None)
        if owner is not None and (found := line_of(owner, name)) is not None:
            return found
    listed = (t.name if isinstance(t, Pin) else str(t) for t in _class_terminals(cls))
    if pin in listed:
        owner = next((k for k in cls.__mro__ if "terminals" in vars(k)), None)
        if owner is not None:
            return line_of(owner, "terminals")
    return None


def _check_moved_parts(cls: type[Device], parts: Mapping[str, object]) -> None:
    """Raise PartError when the type's `moves` names a part that the device cannot have.

    Each part that moves others must be a part of the device. A moved part
    that the device does not have is left out of the record. That is right
    only for a part that an option builds. So the part must be a
    `PartOption` of the type, or the type must build parts in its own
    `define()`, as `Motor` builds its speed switch. In such a type, a name
    that is nearly the name of a part that nothing moves gets a warning.
    """
    options = _part_options(cls)
    builds = cls.define is not Device.define
    families = {_family(name) for name in parts}
    still = families - {name for moved in cls.moves.values() for name in moved} - cls.moves.keys()
    for mover, moved in cls.moves.items():
        if mover not in parts:
            raise _in_body(
                cls,
                "moves",
                f"the type has no part {mover!r} to move others",
                f"name one of its parts: {', '.join(parts)}",
                token=f'"{mover}"',
            )
        for part in moved:
            if part in parts or part in options:
                continue
            # The names of numbered parts, such as "contact2", are always near each other.
            near = [name for name in still if name.strip("0123456789") != part.strip("0123456789")]
            wrong = _in_body(
                cls,
                "moves",
                f"the type has no part {part!r} for {mover!r} to move",
                f"name one of its parts: {', '.join(parts)}",
                token=f'"{part}"',
            )
            if not builds:
                raise wrong
            if _family(part) not in families and get_close_matches(part, near, 1, 0.8):
                wrong.level = "warning"
                current().report_part(wrong)


def _channels(cls: type[Device], parts: Mapping[str, Part]) -> tuple[dict[str, str], ...]:
    """Return the type's `channels`, without the inputs that an option leaves out.

    Raise PartError when an input stands in two of them, or when a name is not
    an Input part or a Source part that the type can have.
    """
    options, builds = _part_options(cls), cls.define is not Device.define
    names = Counter(name for each in cls.channels for name in each)
    for name, role in [
        *((name, "Input") for name in names),
        *((name, "Source") for each in cls.channels for name in each.values()),
    ]:
        left_out = name not in parts and (name in options or builds)
        if not left_out and (name not in parts or parts[name].role != role):
            raise _in_body(
                cls,
                "channels",
                f"{name!r} is not {'an' if role == 'Input' else 'a'} {role} part of the type",
                f"write each input with the test output that feeds it, such as {CHANNELS}",
                token=f'"{name}"',
            )
        if names[name] > 1:
            raise _in_body(
                cls,
                "channels",
                f"{name!r} stands in two channels",
                f"write {name!r} in the one channel that needs it",
                token=f'"{name}"',
            )
    return tuple(
        {name: output for name, output in each.items() if name in parts and output in parts}
        for each in cls.channels
    )


def _check_takes(cls: type, takes: Mapping[str, object]) -> None:
    """Raise PartError unless *takes* maps each keyword or text option to `(kind, part, ...)`.

    @dataclass makes the fields after this runs, so the check reads the
    annotations. define() can add parts, so _assemble() checks the part names.
    """
    hints = ChainMap(*(inspect.get_annotations(c) for c in cls.__mro__))
    for name, entry in takes.items():
        if name not in KEYWORDS and (name in _BASE_FIELDS or hints.get(name) not in _TEXT):
            raise _in_body(
                cls,
                "takes",
                f"{name!r} is not a keyword or an option annotated as str or str | None",
                f"name such an option of {cls.__name__}, or a keyword: {', '.join(KEYWORDS)}",
                token=f'"{name}"',
            )
        kinds = ("draw", "rating", "size") if name in NUMBERS else ("volts",)
        if name not in KEYWORDS:
            # A text option may give the analog signal of the parts, such as a transmitter's, or
            # the ratio of a current transformer.
            kinds += ("signal", "ratio")
        if name == "amps":
            # An overload relay's amps= is the range of currents that it can be set to, and a
            # current switch's is the range that it measures.
            kinds += ("setting", "range")
        if name == "inrush_va":
            kinds = ("inrush",)
        shaped = isinstance(entry, tuple) and len(entry) > 1 and entry[0] in kinds
        if not shaped or not all(isinstance(part, str) for part in entry[1:]):
            raise _in_body(
                cls,
                "takes",
                f"{shown(entry)} doesn't say what {name}= describes",
                f'write {name!r} as ({_or([repr(k) for k in kinds])}, "part", ...)',
                token=f'"{name}"',
            )
        if entry[0] in ("draw", "size", "setting", "range", "ratio") and len(entry) != 2:
            # A draw summed over several parts can't be split among them.
            raise _in_body(
                cls,
                "takes",
                f"a {entry[0]} describes one part, and {name}= names {_and(entry[1:])}",
                f'write {name!r} as ({entry[0]!r}, "part")',
                token=f'"{name}"',
            )
        if entry[0] == "inrush" and len(entry) != 3:
            raise _in_body(
                cls,
                "takes",
                "an inrush describes the two outputs of a supply, and "
                f"{name}= names {_and(entry[1:])}",
                f'write {name!r} as ("inrush", "x1", "x2")',
                token=f'"{name}"',
            )


def _number(volts: Voltage) -> str:
    """Return the number of *volts* as a voltage's text writes it: "24" or "24..28"."""
    return f"{volts.low:g}" if volts.low == volts.high else f"{volts.low:g}..{volts.high:g}"


def _values(
    device: Device,
    tag: str,
    parts: Mapping[str, Part],
    at: Where,
    buses: Mapping[str, Bus],
    groups: Mapping[str, Group],
) -> tuple[list[Value], list[Value]]:
    """Return each draw, rating and voltage that *device* and its type state, and the part's ratings.

    *tag* is the tag that the findings name the device by. The device is
    not recorded yet.

    A value of a keyword or an option that didn't parse is a finding, and
    the list leaves it out. A keyword that the type does not take is a
    finding too.

    A keyword value of the part class stands in for a keyword that the
    declaration leaves out. A keyword of the declaration that states a
    value of the same kind for one of its parts replaces it, whether or not
    that keyword parses. For example, a declaration's `va=` replaces the
    class's `watts` on the coil. It also replaces a class's
    `draw=VA(sealed=7, inrush=70)` whole, because a coil with another sealed
    VA has another inrush. A voltage or a rating of two supply outputs
    describes the pair, so only a value for the same two outputs, or for one
    of them alone, replaces it (`replaces()`). A value that a part class
    of another part number writes on a part is left out (`_other_part`). The
    `owner` of each part, `Group` and `Bus` is the class that writes it.

    An option of `takes` that the declaration leaves out may still have a
    value: the type's default, such as `LoopTransmitter`'s signal, or the
    value that a class line fixes. That value has no keyword and cites the
    class that gave it (`_option_owner`). A stated value replaces it by the
    same rule, so a part class that writes `signal=` on its part does.

    The second list holds what the part class states: each keyword value
    of the class, whether or not the declaration replaces it, each value
    that it writes on a part or a `Bus`, and each limit of its groups,
    with the keyword "per_point" or "per_common".
    """
    cls = type(device)
    found: list[Value] = []
    ratings = [
        Value(s.parts, s.kind, s.read, s.at.file, s.at.line, name, s.part_class)
        for name, s in cls._stated.items()
    ]
    for name in KEYWORDS:
        if getattr(device, name) is not None and name not in cls.takes:
            fits = [f"{k}=" for k in cls.takes if k in KEYWORDS]
            taking = _takes_of_load(device, name, parts)
            if taking is not None:
                hint = f"write {taking} in the class {cls.__name__}, or remove {name}="
            else:
                hint = f"write {_or(fits)}" if fits else f"remove {name}="
            current().report(
                "rating-keyword",
                site(at, f"{cls.__name__} takes no {name}=", f"{name}="),
                hint=hint,
            )

    def left(values: list[Value], stated: Collection[tuple[str, Collection[str]]]) -> list[Value]:
        """Return each of *values* that no value in *stated*, a kind and its parts, replaces."""
        return [
            v
            for v in values
            if not any(k == v.kind and replaces(parts, k, on, v.parts) for k, on in stated)
        ]

    declared: list[tuple[str, list[str]]] = []
    from_class: list[Value] = []
    unwritten: list[Value] = []
    given_names = device.__dict__.get("_given", frozenset())
    for name, (kind, *on) in cls.takes.items():
        stated = device._from_class.get(name)
        if stated is None and name in device._read and name in given_names:
            declared.append((kind, on))
        given = device._read.get(name)
        read = accepted(given, at) if given is not None else None
        if kind == "signal" and isinstance(given, Wrong):
            # The part still states a signal, so the check reads it as unusable, not as unstated.
            read = UnreadSignal(given.message)
        if isinstance(read, Voltage) and len(on) == 2 and read.ac and read.dc:
            # A supply output pair gives AC or DC, as a Rail.supply() does.
            current().report(
                "rating-value",
                site(
                    at,
                    f"{name}={shown(getattr(device, name))} gives AC and DC, "
                    "and a supply output gives one of them",
                    f"{name}=",
                ),
                hint=Hint(
                    "write ",
                    Code(f'"{_number(read)}vac"'),
                    " or ",
                    Code(f'"{_number(read)}vdc"'),
                ),
            )
            continue
        if read is None:
            continue
        if stated is None and name not in given_names:
            # The type's default or the class line gave the option, not the declaration.
            owner = _option_owner(cls, name)
            line = owner._class_at or at
            unwritten.append(
                Value(tuple(on), kind, read, line.file, line.line, None, _stated_by(owner))
            )
        elif stated is None:
            found.append(Value(tuple(on), kind, read, at.file, at.line, name))
        else:
            line = stated.at
            from_class.append(
                Value(tuple(on), kind, read, line.file, line.line, name, stated.part_class)
            )
    found = _one_per_slot(tag, found, at)
    found += left(from_class, declared)
    for name, (kind, *on) in cls.takes.items():
        # Only a rating of two Source parts is a supply output pair's rating. A rating
        # that didn't parse has its own finding already.
        if (
            kind not in ("rating", "inrush")
            or not is_output_pair(parts, on)
            or not any(v.keyword == name for v in found)
        ):
            continue
        given = [k for k, (w, *o) in cls.takes.items() if w == "volts" and set(o) == set(on)]
        if not any(getattr(device, k, None) is not None for k in given):
            # A supply's total needs the voltage between its two outputs.
            current().report(
                "rating-value",
                site(
                    at,
                    f"the build can't check {py_name(tag)}'s {name}= without a voltage",
                    f"{name}=",
                ),
                hint=f"write {_or([f'{k}=' for k in given])}"
                if given
                else f'map a voltage keyword to ("volts", "{on[0]}", "{on[1]}") '
                f"in {cls.__name__}.takes",
            )
    # The tolerance= of the drawing or of the part class replaces the type's on the parts
    # that volts= describes.
    replaced: tuple[str, ...] = ()
    stated = device._from_class.get("tolerance")
    if stated is not None:
        replaced, where = stated.parts, stated.at
        found.append(
            Value(
                replaced,
                "tolerance",
                stated.read,
                where.file,
                where.line,
                "tolerance",
                stated.part_class,
            )
        )
    elif device.tolerance is not None:
        if "volts" not in cls.takes:
            current().report(
                "rating-keyword",
                site(at, f"{cls.__name__} takes no tolerance=", "tolerance="),
                hint="remove tolerance=",
            )
        else:
            # A tolerance that does not read still replaces the type's, as unknown.
            read = accepted(read_tolerance("tolerance", device.tolerance), at)
            replaced = tuple(cls.takes["volts"][1:])
            quantity = UnreadTolerance() if read is None else read
            found.append(Value(replaced, "tolerance", quantity, at.file, at.line, "tolerance"))
    for key, item in [*parts.items(), *buses.items()]:
        if _other_part(cls, item.owner):
            continue
        line = item.at or at
        for kind, quantity in item.stated.items():
            value = Value(
                (key,), kind, quantity, line.file, line.line, None, _stated_by(item.owner)
            )
            if value.part_class is not None:
                ratings.append(value)
            if not (kind == "tolerance" and key in replaced):
                found.append(value)
    for group in groups.values():
        owner = _stated_by(group.owner)
        if owner is None or group.at is None:
            continue
        for keyword, limit in (("per_point", group.per_point), ("per_common", group.per_common)):
            if limit is not None:
                where = group.at
                ratings.append(
                    Value(group.parts, "rating", limit, where.file, where.line, keyword, owner)
                )
    # A value that the declaration leaves out gives way to one that a part states itself, such
    # as the loop of a part class that writes its signal on the part.
    found += left(unwritten, [(v.kind, v.parts) for v in found])
    return found, ratings


def _one_per_slot(tag: str, found: list[Value], at: Where) -> list[Value]:
    """Return *found*, the values of the keywords of device *tag*, with one value for each draw and rating.

    Two keywords that state a draw for one part, or a rating for the same
    parts, are a `rating-value` finding, because the build can't tell which
    one the drawing means. One `Ambiguous` value takes their place. It is
    still a stated value, so no reader falls back to the draw of the type or
    the part class, and `normalize()` gives it no number.
    """
    slots: dict[tuple[str, frozenset[str]], list[Value]] = {}
    for value in found:
        if value.kind in ("draw", "rating"):
            slots.setdefault((value.kind, frozenset(value.parts)), []).append(value)
    merged: dict[int, Value | None] = {}
    for (kind, _), values in slots.items():
        if len(values) < 2:
            continue
        names = [f"{v.keyword}=" for v in values]
        count = {2: "two", 3: "three"}.get(len(values), str(len(values)))
        reason = f"states {count} {kind}s, {_and(names)}"
        keywords = tuple(v.keyword or "" for v in values)
        merged[id(values[0])] = replace(values[0], quantity=Ambiguous(keywords, reason))
        merged |= {id(v): None for v in values[1:]}
        parts = _and(list(values[0].parts))
        current().report(
            "rating-value",
            site(
                at,
                f"{py_name(tag)} states the {kind} of {parts} more than once, "
                f"with {_and(names)}, and the build can't tell which one you mean",
                names[0],
            ),
            hint=f"keep one of {_and(names)}",
        )
    kept = (merged.get(id(v), v) for v in found)
    return [v for v in kept if v is not None]


def _literal_values(hint: Any) -> tuple[Any, ...] | None:
    if hint is None:
        return None
    if typing.get_origin(hint) is Literal:
        return typing.get_args(hint)
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        values: list[Any] = []
        for arg in typing.get_args(hint):
            if arg is type(None):
                values.append(None)
            elif typing.get_origin(arg) is Literal:
                values += typing.get_args(arg)
            else:
                return None
        return tuple(values)
    return None


def _sides(cls: type[Device], given: Faces, pins: Mapping[str, Pin]) -> dict[Side, tuple[str, ...]]:
    """Return the side lists *given* that hold a terminal, in the order north, south, east, west.

    Each face of *given* is one string of terminal names with a space
    between them. Raise PartError when *given* is not a `Faces`, when a
    face is not a string, when the type is not drawn as a block, when a
    list names a terminal that the device does not have, or when the lists
    do not hold every terminal exactly once.
    """
    # A type whose faces come from sides() ignores the class attributes.
    built = cls.sides is not Device.sides
    if not isinstance(given, Faces):
        raise _in_body(
            cls,
            "sides",
            f"sides() returns {type(given).__name__}",
            'return a Faces, such as Faces(west="1 2 3", east="4 5 6")',
        )
    sides: dict[Side, tuple[str, ...]] = {}
    for side in typing.get_args(Side):
        face = getattr(given, side)
        if not isinstance(face, str):
            raise _in_body(
                cls,
                "sides" if built else side,
                f"{side} is {type(face).__name__}",
                "write the terminals of a face as one string, with a space between the names, "
                f'such as {side} = "1 2 3"',
            )
        if face.split():
            sides[side] = tuple(face.split())
    if not sides:
        return {}
    if cls.drawn_as != "block":
        raise _in_body(
            cls,
            "sides" if built else next(iter(sides)),
            "only a device drawn as a block has side lists",
            'write drawn_as = "block", or remove the lists',
        )
    listed = Counter(name for names in sides.values() for name in names)
    unknown = [name for name in listed if name not in pins]
    if unknown:
        # The side lists are read before `labels` renames the pins, so they use the type's names.
        given_by = {new: old for old, new in (cls.labels or {}).items() if old in pins}
        labeled = [name for name in unknown if name in given_by]
        olds = [given_by[name] for name in labeled]
        why = (
            f". Write the type's name{'s' if len(olds) > 1 else ''} {_and(olds)}, which "
            f"{_labels_owner(cls).__name__}.labels renames to {_and(labeled)}"
            if labeled
            else ""
        )
        raise _in_body(
            cls,
            "sides" if built else next(side for side in sides if unknown[0] in sides[side]),
            f"the side lists name {', '.join(unknown)}, and the type has no such terminal",
            f"use its terminals: {', '.join(pins)}{why}",
        )
    twice = [name for name, n in listed.items() if n > 1]
    missing = [name for name in pins if name not in listed]
    if twice or missing:
        said = [f"{', '.join(twice)} is listed twice"] if twice else []
        said += [f"{', '.join(missing)} is in no list"] if missing else []
        fix = (
            "put each terminal on one face of the Faces that sides() returns, "
            'such as Faces(west="1 2 3")'
            if built
            else "put each terminal in one of the class attributes north, south, east and west"
        )
        at = next((side for side in sides if twice and twice[0] in sides[side]), next(iter(sides)))
        raise _in_body(cls, "sides" if built else at, " and ".join(said), fix)
    return sides


def _labels_owner(cls: type[Device]) -> type:
    """Return the first class in the MRO of *cls* that writes `labels`."""
    return next(c for c in cls.__mro__ if "labels" in vars(c))


def _labels_key(owner: type, key: str, label: str, at: Where) -> Frame:
    """Return a frame at *key* in the `labels` of *owner*, or at its line, or else at *at*."""
    spot = dict(keys_of(owner, "labels")).get(key) or line_of(owner, "labels")
    return site(spot, label) if spot is not None else site(at, label, owner.__name__)


def _relabels(
    cls: type[Device],
    pins: Mapping[str, str | None],
    contacts: Mapping[ContactList, Contacts],
    at: Where,
) -> tuple[dict[str, str], list[Finding], tuple[str, ...]]:
    """Return the label that `labels` gives each pin of a device of *cls*.

    The dict is keyed by each pin's name in the type. *pins* maps the
    device's pins by those names to the labels that they print, or None.
    *at* is the declaration. Also return the `labels-twice` findings, and
    the keys that name none of *pins*. A key is `labels-twice` when an
    earlier key gives its label, or when its label is the name or the
    printed label of a pin that keeps its name. Its pin then keeps its name.
    *contacts* are the contacts of each list of the device. A key that is one
    of their numbers is `labels-contact`, and its pin keeps its name. Each
    finding points at the key in the class that writes `labels`.
    """
    given = cls.labels
    if not given:
        return {}, [], ()
    owner = _labels_owner(cls)
    by = owner.__name__
    names: dict[str, str] = {}
    found: list[Finding] = []
    first: dict[str, str] = {}
    # The option that gives each number of a contact.
    held = {
        end: listing.option
        for listing, numbered in contacts.items()
        for one in numbered.listed
        for end in one.ends
    }
    renamed_contacts = [key for key in given if key in held and key in pins]
    for listing, numbered in contacts.items():
        option = listing.option
        renames = [key for key in renamed_contacts if held[key] == option]
        if not renames:
            continue
        printed = {
            "..".join(str(given.get(end, end)) for end in one.ends): one.closed
            for one in numbered.listed
        }
        found.append(
            finding(
                "labels-contact",
                _labels_key(owner, renames[0], "the number of a contact", at),
                problem=f"{by}.labels renames {_and(renames)}. Write the numbers of a "
                f"contact in {option}=, not in labels.",
                hint=f"write class {by}(..., {option}={json.dumps(printed, ensure_ascii=False)}), "
                f"and remove {_and(renames)} from labels",
            )
        )
    for key, new in given.items():
        if key not in pins or key in renamed_contacts:
            continue
        if new in first:
            found.append(
                finding(
                    "labels-twice",
                    _labels_key(owner, key, f"{new} again", at),
                    problem=f"{by}.labels gives {first[new]} and {key} the label {new}, and each "
                    "pin needs a label of its own.",
                    hint=f"give {key} another label",
                )
            )
            continue
        first[new] = key
        names[key] = new

    def kept(label: str) -> str | None:
        # The pin that keeps its name and is known by *label*, by its name or its printed label.
        return next(
            (n for n, printed in pins.items() if n not in names and label in (n, printed)), None
        )

    # Dropping one key can make another key clash in turn, so look again until none does.
    while clash := next(((k, other) for k, new in names.items() if (other := kept(new))), None):
        key, other = clash
        new = names.pop(key)
        keeps = "keeps that name" if other == new else "prints that label"
        hint = f"rename {other} too, or give {key} another label"
        if other in held:
            # `labels` renames no number of a contact, so the list has to give the other one.
            hint = (
                f"give {key} another label, or give the contact with {other} other numbers in "
                f'{held[other]}=, such as {{"25..26": "NO"}}'
            )
        found.append(
            finding(
                "labels-twice",
                _labels_key(owner, key, f"{new} is another pin", at),
                problem=f"{by}.labels gives {key} the label {new}, and the pin {other} {keeps}.",
                hint=hint,
            )
        )
    return names, found, tuple(key for key in given if key not in pins)


def _no_pin(owner: type, key: str, tags: Sequence[str], pins: Sequence[str], at: Where) -> Finding:
    """Return the `labels-pin` error for a key of *owner*'s `labels` that no device of *tags* has."""
    have = "has" if len(tags) == 1 else "have"
    # The keys name the pins before any `labels`, so the type is the first class above *owner*
    # that writes none.
    typed = next(c for c in owner.__mro__[1:] if "labels" not in vars(c))
    return finding(
        "labels-pin",
        _labels_key(owner, key, f"no pin {key}", at),
        problem=f"{owner.__name__}.labels renames {key}, and {_and(list(tags))} {have} no pin "
        f"{key}.",
        hint=f"name a pin by its name in {typed.__name__}: {' '.join(pins)}",
    )


def report_labels(project: RecordedProject) -> None:
    """Add the findings about `labels`, once the file has run.

    A `labels-twice` or a `labels-contact` finding is added once, however
    many devices have it. A key that no device of the class has is
    `labels-pin`. A key that only some devices have is no mistake, such as a
    breaker's 5 on a breaker of one pole, because the class may have devices
    of more poles.
    """
    seen: set[tuple[str, str, tuple[Frame, ...]]] = set()
    for _, rec, _, _ in project._labels:
        for found in rec.labels_findings:
            key = (found.code, found.problem, found.frames)
            if key not in seen:
                seen.add(key)
                project.findings.append(found)
    owners: dict[type, list[tuple[DeviceRec, tuple[str, ...], tuple[str, ...]]]] = {}
    for owner, rec, pins, missing in project._labels:
        owners.setdefault(owner, []).append((rec, pins, missing))
    for owner, uses in owners.items():
        uses.sort(key=lambda use: use[0].tag)
        for key in uses[0][2]:
            if all(key in missing for _, _, missing in uses[1:]):
                tags = list(dict.fromkeys(rec.tag for rec, _, _ in uses))
                pins = list(dict.fromkeys(pin for _, names, _ in uses for pin in names))
                project.findings.append(_no_pin(owner, key, tags, pins, uses[0][0].where))


def _relabel(
    names: Mapping[str, str],
    parts: dict[str, Part],
    pins: dict[str, Pin],
    attach: dict[str, Attach],
    jumpers: dict[str, Jumper],
    joins: tuple[tuple[str, ...], ...],
    groups: dict[str, Group],
    sides: dict[Side, tuple[str, ...]],
    links: tuple[tuple[str, ...], ...],
) -> tuple[
    dict[str, Part],
    dict[str, Pin],
    dict[str, Attach],
    dict[str, Jumper],
    tuple[tuple[str, ...], ...],
    dict[str, Group],
    dict[Side, tuple[str, ...]],
    tuple[tuple[str, ...], ...],
]:
    """Return the assembled device with each pin renamed as *names* says.

    *names* is keyed by each pin's name in the type. A pin that gets a new
    label prints it, and is confirmed. Everything that named the pin by its
    old name names it by the new label. A jumper end or a guard that names
    a part, or a pin of the device on a face, stays as it is.
    """

    def name(old: str) -> str:
        return names.get(old, old)

    def end(old: str) -> str:
        # A jumper end or a guard is read the way `.pin()` reads a name, so it may write a pin's
        # printed label in place of its name. It then names the pin by its new label.
        if split_face(old, attach)[0] is not None or old in parts:
            return old
        named = pins_named(parts, pins, old)
        return name(named[0]) if len(named) == 1 else old

    def pin(old: Pin) -> Pin:
        new = name(old.name)
        return old if new == old.name else old._copy(name=new, label=None, confirmed=True)

    def part(old: Part) -> Part:
        out = old.with_pins(pin)
        if old.guards is not None:
            out.guards = end(old.guards)
        return out

    def jumper(old: Jumper) -> Jumper:
        out = copy.copy(old)
        out.ends = (end(old.ends[0]), end(old.ends[1]))
        return out

    def names_of(old: Iterable[str]) -> tuple[str, ...]:
        return tuple(name(n) for n in old)

    return (
        {key: part(p) for key, p in parts.items()},
        {name(key): pin(p) for key, p in pins.items()},
        {key: point.resolved([(name(n),) for n in point.pins]) for key, point in attach.items()},
        {key: jumper(j) for key, j in jumpers.items()},
        tuple(names_of(group) for group in joins),
        {
            key: group.resolved(group.parts, names_of(group.common), group.output)
            for key, group in groups.items()
        },
        {side: names_of(face) for side, face in sides.items()},
        tuple(names_of(row) for row in links),
    )


def _unknown(
    cls: type[Device],
    what: str,
    name: str,
    at: Where | None,
    unknown: Sequence[str],
    known: Iterable[str],
    code: Literal["unknown-pin", "unknown-part"] = "unknown-pin",
) -> PartError:
    """Return the error for the declaration *name* of *cls*, whose entries *unknown* name nothing.

    *what* names the declaration in the message, such as "x face". *known* are
    the names that it could write.
    """
    noun, texts = code.removeprefix("unknown-"), ", ".join(dict.fromkeys(known))
    label = f"the {what} of {{kind}} names {_and(unknown)}, which {{kind}} doesn't have"
    hint = f"use a {noun} of {{kind}}: {texts}" if texts else f"declare the {noun} in {{kind}}"
    err = _in_body(cls, name, label, hint, f'"{unknown[0]}"', at, code)
    # The first unknown name can differ between two devices, and the message lists them all.
    err.key = err.key[:2]
    return err


def _assemble(
    cls: type[Device], defs: dict[str, Decl], terminals: tuple[PinLike, ...]
) -> tuple[
    dict[str, Part],
    dict[str, Pin],
    dict[str, Attach],
    dict[str, Jumper],
    tuple[tuple[str, ...], ...],
    dict[str, Group],
    dict[str, Bus],
    dict[str, str],
    list[str],
]:
    """Return what the type *cls* has, from *defs*, its declarations.

    They are the parts, the pins in drawing order, the faces, the jumpers,
    the joins, the groups, and the power that the device takes through a
    host's bus. Then come the kind of each face, and the name of each group,
    that is left out for a mistake.

    A face, a `Joins`, a jumper, a group or a `guards=` only names pins and
    parts. A mistake in one is reported here, and the device goes without
    it. A `Joins` with an unknown name still joins the pins that its other
    entries name. Raise PartError when the type contradicts itself in any
    other way, such as a pin with two functions.
    """
    pins: dict[str, Pin] = {}
    parts: dict[str, Part] = {}
    attach: dict[str, Attach] = {}
    jumpers: dict[str, Jumper] = {}
    joins: dict[str, Joins] = {}
    shared: dict[str, Group] = {}
    buses: dict[str, Bus] = {}

    def add(name: str, pin: Pin) -> None:
        old = pins.get(pin.name)
        if old is None:
            pins[pin.name] = pin
            return
        if old.function and pin.function and old.function != pin.function:
            both = _and(sorted([old.function, pin.function]))
            raise _in_body(
                cls,
                name,
                f"pin {pin.name} has two functions: {both}",
                f"give pin {pin.name} one function",
                token=f'"{pin.name}"',
            )
        numbers = {p.wires for p in (old, pin) if counted(p.wires)}
        if len(numbers) > 1:
            both = _and([str(n) for n in sorted(n for n in numbers if n is not None)])
            raise _in_body(
                cls,
                name,
                f"pin {pin.name} has two numbers of wires: {both}",
                f"write the same wires= in each place that names pin {pin.name}",
                token=f'"{pin.name}"',
            )
        # A right number wins over a wrong one. If every number is wrong, the pin
        # keeps one: it already has a finding, and the screw then has no limit,
        # so the screw gets no second finding.
        right = [p.wires for p in (old, pin) if counted(p.wires)]
        written = [p.wires for p in (old, pin) if p.wires is not None]
        pins[pin.name] = old._copy(
            function=old.function or pin.function,
            label=old.label or pin.label,
            confirmed=old.confirmed and pin.confirmed,
            spare=old.spare or pin.spare,
            wires=(right or written or [None])[0],
        )

    for name, item in defs.items():
        if isinstance(item, Part):
            _check_part_name(cls, name)
            parts[name] = item
            for pin in item.pins:
                add(name, pin)
        elif isinstance(item, Pin):
            add(name, item)
        elif isinstance(item, Attach):
            attach[name] = item
        elif isinstance(item, Jumper):
            jumpers[name] = item
        elif isinstance(item, Joins):
            joins[name] = item
        elif isinstance(item, Group):
            shared[name] = item
        elif isinstance(item, Bus):
            _check_part_name(cls, name)
            if item.option not in _marked_options(cls, HOST_OPTION):
                raise _in_body(
                    cls,
                    name,
                    f"Bus reads the option {item.option!r}, and {{kind}} has no option "
                    f"{item.option} declared with Host()",
                    f"declare it in {{kind}}: {item.option}: Device | None = Host()",
                    token=f'"{item.option}"',
                )
            buses[name] = item
    if terminals:
        order = [t if isinstance(t, Pin) else Pin(t) for t in terminals]
        # `terminals` need not list the optional earth pin of the type. That pin comes last.
        order += [p for p in pins.values() if p.function == "Earth" and p.spare]
        names = list(dict.fromkeys(t.name for t in order))
        extra = [n for n in pins if n not in names]
        if extra:
            raise _in_body(
                cls,
                "terminals",
                f"terminals does not list {', '.join(extra)}",
                "list every pin of {kind} in its terminals, also "
                + _and([json.dumps(n, ensure_ascii=False) for n in extra]),
            )
        for pin in order:
            add("terminals", pin)
        pins = {n: pins[n] for n in names}
    for verb, groups in _MARKS.items():
        for roles in groups:
            marked = [n for n, p in parts.items() if p.default and p.role in roles]
            if len(marked) > 1:
                raise _in_body(
                    cls,
                    marked[-1],
                    f"{_and(marked)} are all marked default for {verb}()",
                    "write default=True on at most one of them",
                    token="default=",
                )
    texts = [pin.text for pin in pins.values()]
    faces: dict[str, Attach] = {}
    lost: dict[str, str] = {}
    for name, point in attach.items():
        named, lacking = _named(point.pins, parts, pins)
        if lacking:
            lost[name] = point.kind
            err = _unknown(cls, f"{name} face", name, point.at, lacking, texts)
            _report_mistake(cls, err)
        else:
            faces[name] = point.resolved(named)
    groups: list[tuple[str, ...]] = []
    for name, group in joins.items():
        if not group.pins:
            # A `Joins()` that names nothing has its finding.
            continue
        named, lacking = _named(group.pins, parts, pins)
        joined = tuple(dict.fromkeys(pin for one in named for pin in one))
        if lacking:
            err = _unknown(cls, f"Joins {name}", name, group.at, lacking, texts)
            _report_mistake(cls, err)
        elif len(joined) < 2:
            label = (
                f"the Joins {name} of {{kind}} names one pin, {joined[0]}, and joins it to nothing"
            )
            others = [p.text for p in pins.values() if p.name != joined[0]]
            hint = f"remove {name}, because {{kind}} has no other pin"
            if others:
                written = json.dumps(pins[joined[0]].text, ensure_ascii=False)
                hint = f"name {written} with another pin of {{kind}}: {', '.join(others)}"
            _report_mistake(cls, _in_body(cls, name, label, hint, "", group.at))
        if len(joined) > 1:
            groups.append(joined)
    misread = _check_faces(cls, {**pins, **parts, **jumpers}, attach)
    for name, part in parts.items():
        guards = part.guards
        if guards is None:
            continue
        if split_face(guards, attach)[0] is None and not pins_named(parts, pins, guards):
            if name not in misread:
                label = f"the {type(part).__name__} {name} of {{kind}} guards {guards}, "
                label += "which {kind} doesn't have"
                own_names = {name, *(pin.text for pin in part.pins)}
                known = ", ".join(t for t in dict.fromkeys([*texts, *parts]) if t not in own_names)
                hint = f"use a pin or a part of {{kind}}: {known}"
                token, at = f'"{guards}"', part.declared
                _report_mistake(cls, _in_body(cls, name, label, hint, token, at, "unknown-pin"))
            misread.add(name)
        if name in misread:
            parts[name] = copy.copy(part)
            parts[name].guards = None
    own = {f.name for f in fields(cls)}
    for keyword, (kind, *on) in cls.takes.items():
        for name in on:
            if name not in parts:
                raise _in_body(
                    cls,
                    "takes",
                    f"{keyword!r} names {name!r}, which is not a part of {{kind}}",
                    f"use a part of {{kind}}: {', '.join(parts)}",
                    token=f'"{name}"',
                )
            if kind == "setting" and not isinstance(parts[name], Through):
                # The motor checks walk from the load side of a setting's poles (motors.py).
                raise _in_body(
                    cls,
                    "takes",
                    f"{keyword!r} is a setting of {name!r}, and a setting describes a Through part",
                    "name a Through part, such as an overload's poles",
                    token=f'"{name}"',
                )
            if kind in ("range", "ratio") and not isinstance(parts[name], Window):
                raise _in_body(
                    cls,
                    "takes",
                    f"{keyword!r} is a {kind} of {name!r}, and a {kind} describes a Window",
                    "name the Window of a sensor",
                    token=f'"{name}"',
                )
    linked: dict[str, Jumper] = {}
    for name, jumper in jumpers.items():
        if name in misread:
            continue
        ends = [end for end in jumper.ends if split_face(end, attach)[0] is None]
        named, lacking = _named(ends, parts, pins)
        found_wrong: list[PartError] = []
        single = {found[0] for found in named if len(found) == 1}
        for end, found in zip(ends, named, strict=True):
            if len(found) > 1:
                label = f"the Jumper {name} of {{kind}} names {end}, which is {len(found)} pins, "
                label += f"{_and(found)}. A jumper end is one pin"
                free = [f'"{pin}"' for pin in found if pin not in single]
                hint = f"write {_or(free)} in place of {json.dumps(end, ensure_ascii=False)}"
                found_wrong.append(_in_body(cls, name, label, hint, f'"{end}"', jumper.at))
        if jumper.when in own:
            label = f"when={jumper.when!r} of the Jumper {name} names an option of {{kind}} itself"
            hint = "name an option of the device that {kind} is mounted on, or leave out when="
            found_wrong.append(_in_body(cls, name, label, hint, "when=", jumper.at))
        if lacking:
            found_wrong.append(_unknown(cls, f"Jumper {name}", name, jumper.at, lacking, texts))
        for err in found_wrong:
            _report_mistake(cls, err)
        if not found_wrong:
            linked[name] = jumper
    named_groups, missed = _groups(cls, shared, parts, pins)
    return parts, pins, faces, linked, tuple(groups), named_groups, buses, lost, missed


def _check_faces(
    cls: type[Device], defs: Mapping[str, object], faces: Mapping[str, Attach]
) -> set[str]:
    """Return the names of *defs* with a guard or a jumper end that is not read one way only.

    Report each such mistake of *cls*.

    A name such as `top:coil` names the pin, label or part coil of the
    device mounted on the face top, when the type declares that face
    (`parts.split_face`). Otherwise it names a pin, label or part of the
    type, such as a label that holds a colon. A name that is both, or
    neither, is an error, so ferrule never guesses which one it means.
    """
    own = _own_names(defs)
    misread: set[str] = set()
    for name, item in defs.items():
        if isinstance(item, Part):
            ends: tuple[str, ...] = () if item.guards is None else (item.guards,)
            at = item.declared
        elif isinstance(item, Jumper):
            ends, at = item.ends, item.at
        else:
            continue
        for end in ends:
            prefix, colon, _ = end.partition(":")
            if not colon:
                continue
            face = split_face(end, faces)[0]
            if (face is None) == (end in own):
                continue
            misread.add(name)
            what, token = f"the {type(item).__name__} {name} of {{kind}}", f'"{end}"'
            if face is not None:
                label = f"{what} names {end}, a part or pin of the device on the face {face}, "
                label += "and {kind} has a part or pin of that name too"
                hint = f"rename the face {face}"
                _report_mistake(cls, _in_body(cls, name, label, hint, token, at))
                continue
            label = f"{what} names the face {prefix}, which {{kind}} doesn't have"
            hint = f"use a face of {{kind}}: {', '.join(faces)}"
            if not faces:
                hint = f"declare the face in {{kind}}: {prefix} = Attach(...)"
            _report_mistake(cls, _in_body(cls, name, label, hint, token, at, "unknown-face"))
    return misread


def _own_names(defs: Mapping[str, object]) -> set[str]:
    """Return every name, label and part name that a `.pin()` could read on a type with *defs*."""
    out: set[str] = set()
    for key, item in defs.items():
        if isinstance(item, Part):
            out.add(key)
            out |= {pin.name for pin in item.pins} | {pin.text for pin in item.pins}
        elif isinstance(item, Pin):
            out |= {key, item.name, item.text}
    return out


def _groups(
    cls: type[Device],
    groups: Mapping[str, Group],
    parts: Mapping[str, Part],
    pins: Mapping[str, Pin],
) -> tuple[dict[str, Group], list[str]]:
    """Return each group with the parts and the common pins that its entries name.

    Report each mistake in a group, and return the names of the groups that
    have one apart. An entry can name no part, family or pin of the type. The
    parts have to be all Through or all Input parts, and each of them in one
    group. A pole of an output has exactly one pin among the common pins.
    """
    found: dict[str, Group] = {}
    missed: list[str] = []
    for name, group in groups.items():
        if not group.parts or not group.common:
            # The call has a mistake (`Group.__init__`).
            missed.append(name)
            continue
        errs: list[PartError] = []
        what, at = f"Group {name}", group.named_at
        members: list[str] = []
        strays: list[str] = []
        for entry in group.parts:
            named = [entry] if entry in parts else [k for k in parts if k.startswith(entry + "[")]
            members += named
            strays += [] if named else [entry]
        members = list(dict.fromkeys(members))
        commons, lacking = _named(group.common, parts, pins)
        common = tuple(dict.fromkeys(pin for one in commons for pin in one))
        roles = {m: "Through" if isinstance(parts[m], Through) else parts[m].role for m in members}
        output = set(roles.values()) == {"Through"}
        if strays:
            families = [_family(key) for key in parts]
            errs.append(_unknown(cls, what, name, at, strays, families, "unknown-part"))
        if lacking:
            errs.append(_unknown(cls, what, name, at, lacking, [p.text for p in pins.values()]))
        if not errs and not output and set(roles.values()) != {"Input"}:
            listed = ", ".join(f"{member} ({role})" for member, role in roles.items())
            label = f"the {what} of {{kind}} lists {listed}"
            hint = "list only Through parts, or only Input parts"
            errs.append(_in_body(cls, name, label, hint, "", at))
        elif not errs and output:
            poles = [
                (member, a.name, b.name)
                for member in members
                if isinstance(part := parts[member], Through)
                for a, b in (*part.poles, *part.nc)
            ]
            for member, a, b in poles:
                if (a in common) == (b in common):
                    has = "both pins" if a in common else "no pin"
                    label = f"the pole {a}-{b} of {member} has {has} in common= of the {what} of "
                    label += "{kind}"
                    hint = "name one pin of each pole in common="
                    errs.append(_in_body(cls, name, label, hint, "common=", at))
                    break
        for err in errs:
            _report_mistake(cls, err)
        if errs:
            missed.append(name)
            continue
        found[name] = group.resolved(members, common, output)
        for keyword in ("per_point", "per_common") if not output else ():
            if getattr(group, keyword) is not None:
                label, token = f"an input group takes no {keyword}=", f"{keyword}="
                hint, code = f"remove {token}", "rating-value"
                err = PartError(what, label, hint, token=token, where=group.at, code=code)
                _report_mistake(cls, err)
                setattr(found[name], keyword, None)
    listed_in: dict[str, list[str]] = {}
    for name, group in found.items():
        for member in group.parts:
            listed_in.setdefault(member, []).append(name)
    # The build keeps none of the groups that share a part, so their order decides nothing.
    for member, names in listed_in.items():
        if len(names) > 1:
            names = sorted(names)
            count = "two" if len(names) == 2 else len(names)
            label = f"{member} is in {count} Groups of {{kind}}, {_and(names)}"
            hint = f"keep {member} in one of them"
            name = names[-1]
            at = groups[name].named_at
            _report_mistake(cls, _in_body(cls, name, label, hint, f'"{member}"', at))
            missed += [each for each in names if found.pop(each, None) is not None]
    return found, missed


def report_faces(project: RecordedProject, faces: Iterable[Attach]) -> None:
    """Report the mistake in the `numbers=` of each of *faces*, once for all devices with the face."""
    for face in faces:
        if (wrong := face.wrong) is not None and face.at is not None:
            message, hint, token = wrong.message, wrong.hint, wrong.token
            err = PartError("Attach", message, hint, token=token, code="attach-numbers")
            err.where = face.at
            project.report_part(err)


def _named(
    names: Sequence[str], parts: Mapping[str, Part], pins: Mapping[str, Pin]
) -> tuple[list[list[str]], list[str]]:
    """Return the pins of each of *names*, read the way `.pin()` reads it, and the names of none."""
    named = [pins_named(parts, pins, name) for name in names]
    return named, [name for name, found in zip(names, named, strict=True) if not found]


def default_part(rec: DeviceRec, verb: Verb, nc: bool = False) -> str | Doubt | None:
    """Return the part a bare device name means for *verb*, or None if there is none.

    The name is the one that rows use on *rec*. A bare name means the
    device's own part marked `default=True` for the verb, or its only part
    of its own. No mark counts in feed(). In power(), a mark on a Source
    counts before one on a Through part. A mounted block's mark never counts.
    In wire() and power(), the name of a device that lists its contacts means
    its only NO contact, or with *nc* its only NC one (`one_contact`). The
    contacts of its blocks count. When no one contact fits, return the Doubt.
    A device with several lists counts the contacts of all of them together.
    When a contact is timed, every contact of the device counts. If some of
    them are instant, the row is always in doubt, because it has to say which
    kind it means.
    A host with no part of its own means a block's part only when it is the one
    part that rows can name on the host, as on a pushbutton operator with one
    block.
    A Window goes only in wire(). The name of a device means it there when no
    other part of the device goes in wire().
    """
    names = rec.names or {key: (rec, key) for key in rec.parts}
    # A bare strip names none of its terminals.
    names = {n: at for n, at in names.items() if at[0].parts[at[1]].role != "Terminal"}
    own = {name: key for name, (owner, key) in names.items() if owner is rec}
    for roles in _MARKS[verb]:
        for name, key in own.items():
            part = rec.parts[key]
            if part.default and part.role in roles:
                return name
    windows = {name for name, key in own.items() if isinstance(rec.parts[key], Window)}
    if windows and verb == "wire":
        fitting = [name for name, key in own.items() if rec.parts[key].role in ROLES[verb]]
        return fitting[0] if len(fitting) == 1 else None
    own = {name: key for name, key in own.items() if name not in windows}
    if verb in ("wire", "power") and rec.contacts:
        sides, family = rec.contacts_in(None), None
        if all(side.delay is None for side in sides):
            sides = [side for side in sides if _family(side.name) in rec.contacts]
            family = rec.contacts[0] if len(rec.contacts) == 1 else None
        elif any(side.delay is None for side in sides):
            return Doubt(None, tuple(s for s in sides if s.nc == nc) or tuple(sides))
        if sides:
            return one_contact(sides, family, nc)
    if len(own) == 1:
        return next(iter(own))
    if not own and len(names) == 1:
        return next(iter(names))
    return None


def meant_load(rec: DeviceRec, relay: Relay | None) -> tuple[DeviceRec, str, Load] | None:
    """Return the Load that the bare name of *rec*, or of its *relay*, means in load(), or None.

    The device that owns the load comes before it, with the name of the load there.
    """
    name = default_part(rec, "load") if relay is None else relay.coil
    if not isinstance(name, str):
        return None
    owner, key = rec.names.get(name, (rec, name))
    part = owner.parts.get(key)
    return (owner, key, part) if isinstance(part, Load) else None


def to_element(
    item: Ref | Device, verb: Verb, *, at: Where | None = None, written: str | None = None
) -> Element:
    """Return the Element for a device or part reference, resolving a bare name for *verb*.

    *at* is where the row names it, and *written* the text it wrote there. A
    reference kept in a variable (`DC_24V = PWS1.pos("24vdc")`) was made on
    another line, so without *at* the Element has the line of the reference.
    The row uses the device that it names and the device that owns the part
    (`RecordedProject.use`).
    """
    element = _element_of(item, verb, at, written)
    _use(current(), item, element, element.where, verb)
    return element


def _use(
    project: RecordedProject, item: Ref | Device, element: Element, at: Where, how: str
) -> None:
    """Record a use at *at* of the device that *item* names, and of the device that *element* is on."""
    project.use(item.device._rec if isinstance(item, Ref) else item._rec, at, how)
    project.use(element.device, at, how)


def _element_of(item: Ref | Device, verb: Verb, at: Where | None, written: str | None) -> Element:
    """Return the Element of `to_element`, and record no use."""
    ref = item if isinstance(item, Ref) else Ref(item, None)
    rec = ref.device._rec
    if isinstance(ref, ScrewRef):
        return Element(
            device=ref.rec,
            part=None,
            bare=False,
            nc=False,
            labels=(),
            where=at or ref.where,
            written=written,
            via=ref.text,
            via_device=rec if ref.rec is not rec else None,
            screw=ref.pin,
        )
    part: str | Doubt | None = ref.part
    # The row names a relay of a module alone, such as the R5 of `load(R5)`.
    relay = None if isinstance(ref, ContactRef) else ref.relay
    if isinstance(ref, ContactRef):
        part = _contact_of(ref)
    elif relay is not None:
        part = relay_part(relay, verb, ref._nc)
    elif part is None:
        part = default_part(rec, verb, ref._nc)
    if isinstance(part, Doubt):
        return Element(
            device=rec,
            part=None,
            bare=False,
            nc=ref._nc,
            labels=ref.labels,
            where=at or ref.where,
            written=written,
            via=ref.text.removeprefix("~"),
            labels_at=ref.where if ref.labels else None,
            doubt=part,
            details=ref.details,
            relay=ref.relay,
        )
    owner, key = rec.names.get(part, (rec, part)) if part is not None else (rec, None)
    # A mistake can take the part off *rec*, and then no name of *rec* leads to it.
    for kept in (ref, *(ref.relay.refs if ref.relay is not None else ())):
        if kept.spot is not None and part == kept.part and kept.has_part:
            owner, key = kept.spot
            break
    via = None
    on_host = (owner, key) != (rec, part)
    if relay is not None:
        via = relay.text
    elif ref.start is not None:
        via = ref.text
    elif isinstance(ref, ContactRef) and (ref.part is None or on_host):
        # The row can name the only contact of its kind, such as `~C1.aux` for `aux[3]`.
        via = ref.text.removeprefix("~")
    elif on_host:
        # A row on a device whose stack has blocks names the part by its name there.
        via = py_name(rec.tag) if ref.part is None else f"{py_name(rec.tag)}.{part}"
    # The build reports the row if a later declaration fits *rec* as a block.
    via_device = rec if on_host else None
    return Element(
        device=owner,
        part=key,
        bare=ref.part is None and not isinstance(ref, ContactRef),
        nc=ref._nc,
        labels=ref.labels,
        where=at or ref.where,
        written=written,
        via=via,
        via_device=via_device,
        labels_at=ref.where if ref.labels else None,
        details=ref.details,
        relay=relay,
        start=ref.start,
    )


def relay_part(relay: Relay, verb: Verb, nc: bool) -> str | Doubt | None:
    """Return the part that a row means when it names *relay* alone, by its name on the module.

    It is the coil in load(). In a verb that takes a contact, it is the only
    NO contact, or with *nc* the only NC one (`one_contact`). A row in feed()
    names the contact, so there the relay means no part. A relay with
    timed contacts and instant ones leaves the row in doubt, as a relay with
    a tag of its own does (`default_part`). A relay with no contact means
    its coil in every verb, and a finding then says that the verb takes none.
    """
    sides = relay.contacts()
    if not sides or "Through" not in ROLES[verb]:
        return relay.coil
    if verb == "feed":
        return None
    if len({side.delay is None for side in sides}) > 1:
        return Doubt(None, tuple(s for s in sides if s.nc == nc) or tuple(sides))
    return one_contact(sides, None, nc)


def _contact_of(ref: ContactRef) -> str | Doubt:
    """Return the part that *ref* names, or the reason why no one contact fits.

    A row that names a changeover contact by the numbers of its NC side
    writes `~` too. Without it, the row would mean the NO side, which has
    other numbers.
    """
    if ref.doubt is not None:
        return ref.doubt
    if ref.named is not None and ref.named.nc != ref._nc:
        sides = tuple(side for side in ref.sides if side.name == ref.part)
        if len(sides) > 1:
            return Doubt(ref.family, sides, named=ref.named)
    # A block can replace the contact that the file read, with one or more of its own.
    if ref.part is not None and (ref.has_part or ref.part in ref.device._rec.names):
        return ref.part
    return one_contact(ref.sides, ref.family, ref._nc)


# ── names that blocks add to the device at the bottom of their stack ────


# The blocks on each device, by the id of the device: each pair that mounts a block on
# one of its faces, in the order of the faces.
_Stacks = dict[int, list[Pair]]


def _name_mounted(project: RecordedProject) -> Mounting:
    """Pair the faces of every `.mount()` call so far, and name the parts of each stack again.

    Each device that a call names gets its `faces`, `hosts` and `mounted`
    from the pairs (`ferrule.mount.pair`), and its own parts and names
    back. Then each device names the parts of the blocks in its stack
    (`_name_parts`). A block that a mistake across calls drops, such as
    one block on two hosts, still names its parts on each host. So does a
    relay with no tag on two modules. Only the build drops such a block or
    relay, so a row that names its parts reads the same before and after the
    mistake. A device higher in a stack comes
    first, so the device at the bottom names the parts last. The
    `label-clash` and `pin-clash` findings of this naming replace those of
    the last one.
    A device with no tag that is mounted with one tagged device takes that
    device's tag (`_lend`), and that device names its parts the same way.
    Return the pairs and mistakes of every call so far.
    """
    every = list(project._mounted.values())
    for device in every:
        rec = device._rec
        rec.faces, rec.hosts, rec.mounted = {}, [], []
        rec.names, rec.named_on, rec.named_as, rec.shown_on = {}, None, {}, None
        rec.positions = {}
        rec.seats, rec.mates, rec.lender, rec.printed = {}, [], None, {}
    # A strip, such as a ZIPLink module, takes a plug, and it has no parts to name.
    devices: list[Device] = [d for d in every if isinstance(d, Device)]
    for device in devices:
        rec = device._rec
        if not rec.tagged:
            rec.tag = device.tag = _untagged(type(device))
        defined_parts, defined_pins = device._defined
        if any(part.until_mounted for part in defined_parts.values()):
            rec.parts, rec.pins = dict(defined_parts), dict(defined_pins)
        rec.moves = _moved_parts(type(device).moves, rec.parts)
        device._parts, device._pins, device._owners = rec.parts, rec.pins, {}
    mounting = pair(project.mounts)
    for found in mounting.pairs:
        found.socket.faces[found.socket_face] = found
        found.plug.faces[found.plug_face] = found
        for socket_pin, plug_pin in found.pins():
            found.plug.seats[plug_pin] = (found.socket, socket_pin)
    for device in every:
        rec = device._rec
        for face, point in rec.attach.items():
            partner = rec.partner(face)
            if partner is not None:
                (rec.hosts if point.plug else rec.mounted).append(partner)
    _lend(devices, mounting.called)
    stacks: _Stacks = {}
    lost = {id(request) for request in mounting.lost}
    for found in sorted(mounting.called, key=_face_index):
        plug = found.plug
        # A relay on two modules has no lender, because each module could lend it a tag.
        shared = id(found.request) in lost and not plug.tagged and plug.lender is None
        if plug.parts_on_host or plug.lender is found.socket or shared:
            stacks.setdefault(id(found.socket), []).append(found)
        elif found.socket.lender is found.plug:
            stacks.setdefault(id(found.plug), []).append(found)
    for device in devices:
        _replace_until_mounted(device, stacks)
    project._clashes = []
    # A device that a mistake drops from mounting has a finding already, so it gets no clash.
    clashed = {id(rec) for rec in mounting.dropped}
    # With wrong numbers=, a pin with no mate can print the label of a pin that has another mate.
    for found in mounting.pairs:
        if (
            found.socket.attach[found.socket_face].misnumbered
            or found.plug.attach[found.plug_face].misnumbered
        ):
            clashed |= {id(found.socket), id(found.plug)}
    heights = {id(d): _height(d._rec, mounting.called, set()) for d in devices}
    order = sorted(devices, key=lambda d: -heights[id(d)])
    for device in order:
        project._clashes += _name_parts(device, stacks, clashed)
    named = [found.plug for on in stacks.values() for found in on]
    for block in (rec for rec in named if rec.parts_on_host or rec.lender is None):
        if sum(found.plug is block for found in mounting.called) > 1:
            # No single device shows the block's parts, so findings use the block's own tag.
            block.named_on, block.named_as, block.shown_on, block.printed = None, {}, None, {}
    bottoms = [d._rec for d in order if not heights[id(d)]]
    project._clashes += _pin_clashes(project, bottoms, stacks, clashed)
    return mounting


def _pin_clashes(
    project: RecordedProject, bottoms: Sequence[DeviceRec], stacks: _Stacks, clashed: set[int]
) -> list[Finding]:
    """Return a `pin-clash` finding for each block whose pins print the ids of other screws.

    *bottoms* are the devices at the bottom of their stacks. The wire list
    and the lock name a pin by the tag that it prints under and its name,
    such as M1:13. A block with no tag of its own prints under the tag that
    it borrows. If the host or another block already shows a pin of that
    name there, two screws would share one id. Each
    finding points at the mount of the block that borrows the tag. The
    blocks in *clashed* already have a `label-clash` finding with the same
    fix, so they get no second one. A block that clashes with them still
    gets its own. A strip at the bottom of a stack, such as a ZIPLink
    module, is not a device, so the pins of a cable that borrows its tag
    are not compared with its terminals.
    """
    found: list[Finding] = []
    for rec in bottoms:
        blocks = _blocks(rec, stacks)
        mounts = {id(block): pair for pair, block in blocks}
        # The first pin that prints each id, and the screw under it.
        seen: dict[str, tuple[DeviceRec, tuple[DeviceRec, str]]] = {}
        hits: dict[int, tuple[DeviceRec, dict[str, DeviceRec]]] = {}
        for owner in [rec, *(block for _, block in blocks)]:
            for name in owner.pins:
                key, screw = owner.pin_text(name), owner.screw(name)
                first, under = seen.setdefault(key, (owner, screw))
                same_screw = under[0] is screw[0] and under[1] == screw[1]
                # A block with a tag of its own stands apart under that tag when the host or
                # another block has one of its names (`_name_parts`). So a
                # device with a tag of its own never prints the id of another screw.
                if same_screw or (owner.lender is None and first.lender is None):
                    continue
                # The block that borrows its tag is the one that a tag of its own would fix.
                block, other = (first, owner) if owner.lender is None else (owner, first)
                if id(block) in clashed:
                    continue
                hits.setdefault(id(block), (block, {}))[1].setdefault(key, other)
        for block, ids in hits.values():
            others = list(dict.fromkeys(other.called for other in ids.values()))
            each = "both" if len(others) == 1 else "all"
            label = f"{_and([*others, block.called])} {each} print the ids {_and(list(ids))}"
            hint = Hint(
                f"give the {block.type} a tag of its own, such as ", _tagged(project, block)
            )
            found.append(finding("pin-clash", mounts[id(block)].request.site(label), hint=hint))
    return found


def _tagged(project: RecordedProject, rec: DeviceRec) -> Code:
    """Return the declaration of *rec*, which has no tag, with a tag that the drawing does not use."""
    used = {each.tag for each in [*project.devices, *project.strips, *project.cables]}
    tag = next(tag for n in itertools.count(1) if (tag := f"K{n}") not in used)
    if rec.call is None:
        return Code(f'{rec.type}("{tag}", ...)')
    call = ast.parse(rec.call, mode="eval").body
    assert isinstance(call, ast.Call)
    # The tag is the first argument. The device has none, so a tag that the call writes is None.
    given = [*call.args[1:], *(kw for kw in call.keywords if kw.arg != "tag")]
    parts = [ast.get_source_segment(rec.call, part) or "" for part in given]
    name = ast.get_source_segment(rec.call, call.func)
    return Code(f"{name}({', '.join([json.dumps(tag), *parts])})")


def _replace_until_mounted(device: Device, stacks: _Stacks) -> None:
    """Drop each part of *device* that `until_mounted` marks, when a block joins its family.

    A block joins the family when it sets `parts_on_host` and has a part of
    that family. The pins of a dropped part go too, unless another part has
    them. So `EStop("ES1").mount(ECX1030())` has only the block's contact,
    and the block takes position 1.
    """
    rec = device._rec
    families = {
        _family(key)
        for _, block in _blocks(rec, stacks)
        if block.parts_on_host
        for key in block.parts
    }
    dropped = {
        key for key, part in rec.parts.items() if part.until_mounted and _family(key) in families
    }
    if not dropped:
        return
    kept = {
        name for key, part in rec.parts.items() if key not in dropped for name in part.pin_names
    }
    gone = {name for key in dropped for name in rec.parts[key].pin_names} - kept
    rec.parts = {key: part for key, part in rec.parts.items() if key not in dropped}
    rec.pins = {name: pin for name, pin in rec.pins.items() if name not in gone}
    rec.moves = {
        mover: tuple(part for part in moved if part in rec.parts)
        for mover, moved in rec.moves.items()
        if mover in rec.parts
    }
    device._parts, device._pins = rec.parts, rec.pins


def _declared_at(project: RecordedProject, rec: DeviceRec, at: Where) -> None:
    """Point *rec*, and each device that ships with it, at the declaration *at* of their host.

    A part class makes the devices that ship with it in its own
    `__post_init__`, so their own lines are in the class. A finding about
    one of them points at the line that declares the part instead, the line
    that the user can change.
    """
    for other in project.devices:
        shipped = other
        while shipped is not None and shipped is not rec:
            shipped = shipped.included_with
        if shipped is rec:
            other.where = at


def _lend(devices: Sequence[Device], pairs: Sequence[Pair]) -> None:
    """Give each device with no tag the tag of the one device that can lend it one.

    The devices that can lend a tag to a device with no tag are the devices
    that *pairs* mount it with and that have a tag of their own (`_givers`).
    When none of them has one, the devices that took a tag can lend it. So
    a suppressor in the socket of CR1 takes CR1 from the socket, which
    takes it from the relay. The device that lends the tag becomes the
    `lender`. A device that no device, or more than one, can lend a tag to
    keeps its placeholder tag and no lender. `report_untagged` reports it
    once the file has run.

    Each round decides from the lenders of the round before, so the order
    of the declarations changes no lender.
    """
    waiting = []
    for device in devices:
        rec = device._rec
        if rec.tagged:
            continue
        waiting.append(device)
        for found in pairs:
            mate = (
                found.socket if found.plug is rec else found.plug if found.socket is rec else None
            )
            if mate is not None and not any(mate is other for other in rec.mates):
                rec.mates.append(mate)
    while lent := [
        (device, givers[0])
        for device in waiting
        if len(givers := _givers(device._rec)) == 1 and device._rec.lender is None
    ]:
        for device, lender in lent:
            device._rec.lender = lender
            device._rec.tag = device.tag = lender.tag


def _givers(rec: DeviceRec) -> list[DeviceRec]:
    """Return the devices that can lend *rec* a tag: its mates with a tag of their own.

    When no mate has a tag of its own, return the mates that took one. A
    pre-made cable between two tagged mates takes the tag of the one that
    its plug goes into, as a ZIPLink cable takes its module's.
    """
    tagged = [mate for mate in rec.mates if mate.tagged]
    if rec.premade and len(tagged) > 1:
        hosts = [mate for mate in tagged if any(mate is host for host in rec.hosts)]
        tagged = hosts if len(hosts) == 1 else tagged
    return tagged or [mate for mate in rec.mates if mate.lender is not None]


def leave_out_lost(project: RecordedProject) -> None:
    """Hide the pins of each two faces that a file mounts on each other and that a mistake keeps apart.

    When a file mounts one relay on two modules, the build joins it to
    neither. The screws of both sockets then get no wire from its coil and
    its contacts, and the `mount-twice` error is the only finding about
    them. Every other pin of the devices keeps its findings. A row that names
    the relay would use either module, so neither one counts as unused. The
    project calls this function once the file has run.

    A face whose `numbers=` has a mistake can leave a pin with no mate. So
    the pins of that face and of the face that it is mounted on are hidden
    too.
    """
    from ferrule.grammar import elements

    mounting = pair(project.mounts)
    lost = {id(request) for request in mounting.lost}
    blocks = [block for sheet in project.sheets for block in sheet.body]
    rows = {id(el.device) for block in blocks for el in elements(block)}
    # A row that names the relay below its second mount gets a stand-in, and the module it
    # reads is then in `left_out`.
    read = {id(rec) for rec in project.left_out.devices}
    rows |= {id(p.plug) for p in mounting.called if id(p.request) in lost and id(p.socket) in read}
    for found in mounting.called:
        on = [(found.socket, found.socket_face), (found.plug, found.plug_face)]
        faces = [(rec, rec.attach[face]) for rec, face in on]
        apart = id(found.request) in lost
        if apart and id(found.plug) in rows:
            project.cover(devices=[found.socket])
        if apart or any(face.misnumbered for _, face in faces):
            project.left_out.apart += [(rec, name) for rec, face in faces for name in face.pins]


def report_untagged(project: RecordedProject) -> None:
    """Report `untagged` for each device with no tag that takes no tag from a device mounted with it.

    The project calls it once the file has run, when every `.mount()` call
    is known. When a mistake drops a device from mounting, such as a
    `mount-misfit` or a `mount-twice` error, that error is its only finding.
    The other device of a misfit gets no `untagged` either, because no mount
    could give it a tag.
    """
    called = {id(request.device) for request in project.mounts}
    # A device that a left-out statement names, such as a `.mount()`, may be mounted there.
    called |= {id(rec) for rec in [*project.left_out.devices, *project.left_out.entries]}
    mounting = pair(project.mounts)
    dropped = {id(rec) for rec in mounting.dropped} | mounting.misfits
    for rec in project.devices:
        if rec.tagged or rec.lender is not None or id(rec) in dropped:
            continue
        if not rec.mates and id(rec) in called:
            continue
        example = _tagged(project, rec)
        givers = _givers(rec)
        if not rec.mates:
            problem = "it is mounted with no device, so nothing gives it a tag"
            hint = Hint(
                "give it a tag, such as ", example, ", or mount it on the device that holds it"
            )
        elif len(givers) > 1:
            tags = _and([giver.tag for giver in givers])
            problem = f"it is mounted with {tags}, so it could take the tag of any of them"
            hint = Hint("give it a tag of its own, such as ", example)
        else:
            problem = "no device that it is mounted with has a tag"
            hint = Hint("give one of them a tag, such as ", example)
        project.report(
            "untagged",
            site(rec.where, f"{rec.type}() has no tag", rec.type),
            problem=problem,
            hint=hint,
        )


def _sockets(mounting: Mounting, call: int) -> list[DeviceRec]:
    """Return each device whose socket takes a plug in the `.mount()` call *call*, once."""
    out: list[DeviceRec] = []
    for found in mounting.called:
        if found.request.call == call and not any(found.socket is rec for rec in out):
            out.append(found.socket)
    return out


def _report_late(project: RecordedProject, recs: Sequence[DeviceRec], at: Where) -> None:
    """Report `mount-late` at the `.mount()` call at *at* for each of *recs* already in use.

    *recs* are the devices whose sockets the call fills. A device's first
    use settles what it holds, so add to a device before you use it.
    A device that plugs in may be used first. The finding
    points at the call and at that use. When the use is a `.pin()` or an
    `.spare()` on the line of the call, the call follows it in a chain.
    """
    for rec in recs:
        use = project._used.get(id(rec))
        if use is None:
            continue
        kind = type(project._mounted[id(rec)]).__name__
        place = f"line {use.at.line}" if use.at.file == at.file else str(use.at)
        if use.how in ("pin", "spare") and (use.at.file, use.at.line) == (at.file, at.line):
            hint = (
                f"add to {rec.tag} before you use it, with .mount() first in the chain: "
                f"{kind}(...).mount(...).{use.how}(...)"
            )
        else:
            hint = (
                f"add to {rec.tag} before you use it, such as on the line that declares it: "
                f"{kind}(...).mount(...)"
            )
        project.report(
            "mount-late",
            site(at, f"{rec.tag} is already in use ({place}); its assembly is settled"),
            site(use.at, f"{rec.tag} is first used here"),
            hint=hint,
        )


def _face_index(found: Pair) -> tuple[int, tuple[CallKey, int]]:
    """Return where the socket of *found* is among the faces of its device, then `Pair.order`."""
    return list(found.socket.attach).index(found.socket_face), found.order


def _height(rec: DeviceRec, pairs: Sequence[Pair], seen: set[int]) -> int:
    """Return the number of blocks below *rec* in its stack: 0 for a device that is no block.

    A device that takes the tag of its lender counts as a block on the lender.
    """
    if id(rec) in seen:
        return 0
    if rec.lender is not None:
        below = [rec.lender]
    elif rec.parts_on_host:
        below = [found.socket for found in pairs if found.plug is rec]
    else:
        return 0
    if not below:
        return 0
    return 1 + max(_height(other, pairs, seen | {id(rec)}) for other in below)


def _block(found: Pair, host: DeviceRec) -> DeviceRec:
    """Return the device of *found* that is a block on *host*: the one that is not *host*."""
    return found.socket if found.plug is host else found.plug


def _blocks(
    rec: DeviceRec, stacks: _Stacks, seen: frozenset[int] = frozenset()
) -> list[tuple[Pair, DeviceRec]]:
    """Return the pairs of the blocks on *rec* and on its blocks, depth first, in face order.

    Each pair comes with its block. A block is a device whose type sets
    `parts_on_host`, or a device that takes the tag of the device that it
    is mounted with. A block of a block may be its plug, such as a
    suppressor module, or its socket, such as the cordset at the end of an
    extension.
    """
    out: list[tuple[Pair, DeviceRec]] = []
    for found in stacks.get(id(rec), []):
        block = _block(found, rec)
        if id(block) not in seen and not any(block is other for _, other in out):
            out += [(found, block), *_blocks(block, stacks, seen | {id(rec)})]
    return out


def _name_parts(host: Device, stacks: _Stacks, clashed: set[int]) -> list[Finding]:
    """Give *host* a name for each part of the blocks in its stack, and return the clashes.

    A device with no blocks keeps the names of its type, unless one of its
    contacts has the bare name of a family with other contacts (`_grown`).

    The blocks keep their parts and pins. *host* only gains names for them.
    A block keeps the names of its own stack too. So a row that names a part
    on the block means the same part whether it comes before or after the
    `.mount()` call, and the build reports it in both cases.

    A part joins the host's family of the same name. A family with one
    member keeps the plain name, unless the host's type declares the family
    with `Each`: such a family is always indexed, as its own parts are, so
    `ES1.contact[1]` names the first contact whether a block brings it or
    not. A family with more is indexed: the host's
    own parts come first, then each block's parts, in the order of
    `_blocks`. `_places` decides the position of each part, `_family_keys`
    names the part by it, and `_positioned` prints it in front of the
    numbers of a positioned block, such as 23. A pin is shown under the
    host's tag with the name that the block's type gives it, or with the
    name that it prints there. If a pin of the block
    prints the same label as a pin already shown there, a `label-clash`
    finding reports it, and the block's pins are shown under its own tag.
    The block is added to *clashed*, and `_pin_clashes` then gives it no
    second finding.
    A block with a tag of its own prints its pins under that tag when a
    block in the stack that borrows a tag, before or after it, has one of
    its names. A block that borrows the tag of the block being named does
    not count. If such a block prints one of its labels, the `label-clash`
    finding names the block with the tag of its own. So the face order
    does not change which block prints under its own tag.
    A pin that sits in a socket prints as the socket pin under it
    (`DeviceRec.pin_id`), so the host shows only the block's other pins.
    The parts that a block's own `moves` lists move each other under their
    names on the host too.
    """
    rec = host._rec
    blocks = _blocks(rec, stacks)
    found: list[Finding] = []
    entries: list[tuple[str, Part, DeviceRec]] = [
        (key, part, rec) for key, part in rec.parts.items()
    ]
    if not blocks and not _grown(entries, rec):
        _move_timed(rec)
        return found
    pins = dict(rec.pins)
    owners: dict[str, tuple[DeviceRec, str]] = {name: (rec, name) for name in rec.pins}
    # A pin of the host that sits in a block's socket prints as the block's pin under it.
    printed = {pin.text: rec.called for name, pin in rec.pins.items() if name not in rec.seats}
    # Renaming a part keeps its key and its place, so the loop below keeps these places.
    listed = entries + [(key, part, brec) for _, brec in blocks for key, part in brec.parts.items()]
    places = _places(listed, rec)
    # The pins that each block shows on the host, and the name and label that each prints.
    shows: dict[int, tuple[dict[str, Pin], dict[str, str]]] = {}
    for _, brec in blocks:
        shown = {name: pin for name, pin in brec.pins.items() if name not in brec.seats}
        placed = zip(listed, places, strict=True)
        brec.printed = _positioned(brec, {k: at for (k, _, owner), at in placed if owner is brec})
        shows[id(brec)] = shown, {n: brec.printed.get(n, pin.text) for n, pin in shown.items()}
    borrowed = dict(printed)
    named: list[DeviceRec] = []
    for mounted, brec in blocks:
        named.append(brec)
        shown, texts = shows[id(brec)]
        own = brec.tagged and brec.lender is None
        seen = borrowed
        lent_names: set[str] = set()
        if own:
            # A block with a tag of its own is the one set apart, whatever the face order.
            # So it is compared with the names and labels of every block
            # that borrows a tag, before or after it, except a block that borrows its tag.
            # A block that borrows a tag is not compared with the labels of a block with a
            # tag of its own.
            lent = [b for _, b in blocks if b.lender is not None and not _borrows(b, brec)]
            lent_names = {b.printed.get(name, name) for b in lent for name in shows[id(b)][0]}
            seen = {text: b.called for b in reversed(lent) for text in shows[id(b)][1].values()}
            seen |= printed
        clashes = {text: seen[text] for text in texts.values() if text in seen}
        if clashes and id(brec) not in clashed:
            others = list(dict.fromkeys(clashes.values()))
            each = "both" if len(others) == 1 else "all"
            own_numbers = [
                block
                for block in [rec, *named]
                if _states_numbers(block)
                and clashes.keys() & {pin.text for pin in block.pins.values()}
            ]
            clashed.add(id(brec))
            found.append(
                finding(
                    "label-clash",
                    mounted.request.site(
                        f"{_and([*others, brec.called])} {each} print {_and(list(clashes))}"
                    ),
                    hint=_clash_hint(brec, others, own_numbers),
                )
            )
        taken = pins.keys() | lent_names
        apart = bool(clashes) or any(brec.printed.get(name, name) in taken for name in shown)
        names: dict[str, str] = {}
        for name, pin in shown.items():
            as_printed = brec.printed.get(name, name)
            key = f"{brec.tag}:{as_printed}" if apart else as_printed
            pins[key] = pin._copy(name=key, label=texts[name]) if key != name else pin
            owners[key] = (brec, name)
            printed.setdefault(texts[name], brec.called)
            if not own:
                borrowed.setdefault(texts[name], brec.called)
            names[name] = key
        # A pin in a socket of the host is the screw under it. So a `.pin()` on the host that
        # names the block's part lands on the screws, and the screw takes the pin's function:
        # `R5_8.pin(Return, N)` reaches the coil returns of its relays.
        screws: dict[str, Pin] = {}
        for name, (socket, screw) in brec.seats.items():
            if socket is rec:
                function = brec.pins[name].function
                if pins[screw].function is None and function is not None:
                    pins[screw] = pins[screw]._copy(function=function)
                screws[name] = pins[screw]
        for key, part in brec.parts.items():
            part = renamed(part, names, texts) if apart or brec.printed else part
            entries.append((key, _on_screws(part, screws) if screws else part, brec))
        brec.named_on = rec
        brec.named_as = {}
        brec.shown_on = None if apart else rec
    parts: dict[str, Part] = {}
    rec.names = {}
    indexed = {name for name, each in type(host)._families.items() if each.indexed}
    keys = _family_keys(entries, places, rec, indexed)
    rec.positions = dict(zip(keys, places, strict=True))
    for (key, part, owner), new in zip(entries, keys, strict=True):
        parts[new] = part
        rec.names[new] = (owner, key)
        if owner is not rec:
            owner.named_as[key] = new
    # A block's part that joins a family of the host is moved by the part that
    # moves that family: a contactor's coil moves the aux contact of its aux block.
    own_moves = _moved_parts(type(host).moves, rec.parts)
    rec.moves = {
        mover: (
            *(rec.built_name(part) for part in own_moves[mover]),
            *(
                new
                for new, (owner, _) in rec.names.items()
                if owner is not rec and owner.named_on is rec and _family(new) in moved
            ),
        )
        for mover, moved in type(host).moves.items()
    }
    # A relay in a socket of a base moves its own contact: coil[2] moves ch[2] on R5-8.
    for brec in named:
        for mover, moved in brec.moves.items():
            if mover in brec.named_as and brec.named_on is rec:
                rec.moves[brec.named_as[mover]] = tuple(
                    brec.named_as[part] for part in moved if part in brec.named_as
                )
    _move_timed(rec)
    host._parts = parts
    host._pins = pins
    host._owners = owners
    return found


def _move_timed(rec: DeviceRec) -> None:
    """Add to `rec.moves` each timed contact that the `moves` of its type leaves out.

    The coil of the device moves it, so the coil of any contactor moves the
    contacts of a timer block. On a type with no `moves`, the coil moves
    every contact, because the checks count them all as moved.
    """
    named = rec.names or {name: (rec, name) for name in rec.parts}
    contacts = {
        rec.built_name(key) if owner is rec else name: owner.parts[key]
        for name, (owner, key) in named.items()
        if isinstance(owner.parts[key], Through)
    }
    moved = {name for names in rec.moves.values() for name in names}
    late = [name for name, part in contacts.items() if part.delay and name not in moved]
    coils = [name for name, part in rec.parts.items() if isinstance(part, Load) and part.default]
    if late and coils:
        more = late if rec.moves else contacts
        rec.moves[coils[0]] = (*rec.moves.get(coils[0], ()), *more)


def _states_numbers(block: DeviceRec) -> bool:
    """Return whether *block* is a contact block whose dict gives the numbers that it prints."""
    contacts = [part for part in block.parts.values() if isinstance(part, Contact)]
    return block.positioned and any(part.digits == {} for part in contacts)


def _clash_hint(brec: DeviceRec, others: Sequence[str], own_numbers: Sequence[DeviceRec]) -> str:
    """Return the hint for a block *brec* that prints a label of each of *others*.

    *own_numbers* lists the contact blocks of the clash whose dict gives the
    numbers that the block itself prints. A text leaves the first digit to
    the host, and then no two of them print one number. The hint names no
    tag, because the devices print the same labels under any tag.
    """
    block = own_numbers[-1] if own_numbers else brec
    option, contacts = next(
        ((name, value) for name, value in block.options.items() if isinstance(value, Contacts)),
        ("", None),
    )
    if own_numbers:
        return (
            f'write {option}="{contacts}" for the {block.type}, so that its place on the host '
            "gives the first digit of each number"
        )
    labels = _and([other + "'s" for other in others])
    ways = [f"choose a part for {brec.called} whose labels differ from {labels}"]
    ways.append("mount it on another host")
    if contacts is not None:
        example = '{"83..84": "NO"}'
        ways.append(f"write the numbers that its maker prints in {option}=, such as {example}")
    return f"{', '.join(ways[:-1])}, or {ways[-1]}"


def _borrows(rec: DeviceRec, lender: DeviceRec) -> bool:
    """Return whether *rec* takes its tag from *lender*, directly or through other borrowers."""
    seen: set[int] = set()
    at = rec.lender
    while at is not None and id(at) not in seen:
        if at is lender:
            return True
        seen.add(id(at))
        at = at.lender
    return False


def _positioned(brec: DeviceRec, places: Mapping[str, int]) -> dict[str, str]:
    """Return the name that each contact pin of a positioned block prints on its host.

    *places* maps each part of the block to its position there. Each pin
    prints the position of its contact, then its function digit: pin 3 of
    the second contact prints 23, as EN 50005 marks it. A pin whose contact
    states no digit for it prints its own label, so the map leaves it out.
    The map is empty for a block that is not positioned.
    """
    if not brec.positioned:
        return {}
    out: dict[str, str] = {}
    for key, part in brec.parts.items():
        if isinstance(part, Contact):
            digits = part.digits if part.digits is not None else {n: n for n in part.pin_names}
            out |= {n: f"{places[key]}{d}" for n, d in digits.items() if n not in brec.seats}
    return out


def _on_screws(part: Part, screws: Mapping[str, Pin]) -> Part:
    """Return a copy of *part* whose pins that *screws* holds are the screws under them."""
    return part.with_pins(lambda pin: screws.get(pin.name, pin))


def _family(key: str) -> str:
    return key.split("[")[0]


def _index(key: str) -> int:
    inside = key[len(_family(key)) + 1 : -1]
    return int(inside) if inside.isdigit() else 0


def _places(entries: Sequence[tuple[str, Part, DeviceRec]], host: DeviceRec) -> list[int]:
    """Return the position of each part in *entries* in its family on *host*, in the same order.

    A contact that states its position has it on the host too
    (`Contact.position`). So a contact that you add to a contactor never
    moves the contacts of its front block, and the two can have one
    position. An indexed part of the host has its index. A part of the host
    with the bare name, such as `contact` beside `contact[2]`, has the first
    position that no other part of the host has. Every other part, such as
    the contact of a contact block, has the next position after the host's
    own parts and the parts before it.
    """
    last: dict[str, int] = {}
    taken: dict[str, set[int]] = {}
    for key, part, owner in entries:
        if owner is host:
            family = _family(key)
            last[family] = max(last.get(family, 0), _index(key))
            stated = part.position if isinstance(part, Contact) else None
            taken.setdefault(family, set()).add(_index(key) if stated is None else stated)
    out: list[int] = []
    for key, part, owner in entries:
        family = _family(key)
        place = part.position if isinstance(part, Contact) else None
        if place is None and owner is host:
            free = next(i for i in itertools.count(1) if i not in taken[family])
            place = _index(key) if "[" in key else free
        elif place is None:
            place = last.get(family, 0) + 1
        last[family] = max(last.get(family, 0), place)
        out.append(place)
    return out


def _grown(entries: Sequence[tuple[str, Part, DeviceRec]], host: DeviceRec) -> set[str]:
    """Return the families of *host* whose parts are named by their positions.

    One kind is a family that a block adds to. The other is a family where
    a contact of *host* has the bare name `aux` beside other contacts, such
    as the contacts `aux` and `aux[2]`. `C1.aux` means the only contact that
    fits, so it can't be the name of one of them.
    """
    contacts = Counter(_family(key) for key, part, _ in entries if isinstance(part, Contact))
    return {
        _family(key)
        for key, part, owner in entries
        if owner is not host or (isinstance(part, Contact) and contacts[key] > 1)
    }


def _family_keys(
    entries: Sequence[tuple[str, Part, DeviceRec]],
    places: Sequence[int],
    host: DeviceRec,
    indexed: Collection[str],
) -> list[str]:
    """Return the name that each part in *entries* has on *host*, in the same order.

    *places* are the positions of the parts (`_places`). A family that is
    not in `_grown` keeps its names. In a family that is, a lone part has
    the plain name, unless the family is in *indexed*. Otherwise the index
    of a part is its position. When several contacts have the same
    position, the index of each is its printed numbers, such as
    `aux[53..54]`. When they print the same numbers too, which is a
    `label-clash`, the index of each is the position and a count, such as
    `aux[5, 2]`.
    """
    families = [_family(key) for key, _, _ in entries]
    grown = _grown(entries, host)
    count = Counter(families)
    sharing = Counter(zip(families, places, strict=True))
    spans = [_span(part) for _, part, _ in entries]
    printing = Counter(zip(families, spans, strict=True))
    nth: Counter[tuple[str, int]] = Counter()
    out: list[str] = []
    for (key, _, owner), family, place, span in zip(entries, families, places, spans, strict=True):
        if family not in grown or (owner is host and "[" in key and not place):
            out.append(key)
        elif count[family] == 1 and family not in indexed:
            out.append(family)
        elif sharing[family, place] == 1:
            out.append(f"{family}[{place}]")
        elif span and printing[family, span] == 1:
            out.append(f"{family}[{span}]")
        else:
            nth[family, place] += 1
            out.append(f"{family}[{place}, {nth[family, place]}]")
    return out


def _span(part: Part) -> str:
    """Return the printed numbers of a contact, such as "53..54", or "" for any other part.

    They are the numbers of its NO side, or of its NC side when it has no other.
    """
    if not isinstance(part, Contact):
        return ""
    return ", ".join(f"{a.text}..{b.text}" for a, b in part.poles or part.nc)


def family_members(device: Device, family: str) -> list[str]:
    """Return the names of the parts of *device* in *family*, by index: `["aux[1]", "aux[2]"]`."""
    keys = [key for key in device._parts if key.startswith(family + "[")]
    return sorted(keys, key=_index)


def _written_members(device: Device, family: str) -> tuple[list[str], bool]:
    """Return how a row writes each part of *family* after the device's name, by index.

    A part with a whole-number index is `coil[2]`. Any other index is written
    in quotes, as in `o["1, 1"]`, because only then does the row name that
    part. The flag says whether the indexes are whole numbers that count up
    by one.
    """
    keys = family_members(device, family)
    inside = [key[len(family) + 1 : -1] for key in keys]
    if all(index.isdecimal() for index in inside):
        numbers = [int(index) for index in inside]
        return keys, numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    return [quoted_index(key) for key in keys], False


def family_hint(device: Device, family: str) -> Hint:
    """Return the parts of *family* as rows name them once the file has run: `M1.aux[1] or M1.aux[2]`.

    A device that is mounted as a block lends its parts to the device at the
    bottom of its stack, so the hint names them there: `PB1.block[1] or
    PB1.block[2]`. Three or more parts whose numbers count up by one show
    only the first and the last: `R5.coil[1] to R5.coil[4]`, as
    `_run_or_list()` does.
    """
    rec = device._rec
    owners = [rec.names.get(key, (rec, key)) for key in family_members(device, family)]
    found = [re.fullmatch(r"(.+)\[(\d+)\]", owner.part_text(key)) for owner, key in owners]
    numbers = [int(m[2]) for m in found if m]
    codes = [owner.part_code(key) for owner, key in owners]
    counted_up = (
        len(numbers) == len(owners)
        and len({m[1] for m in found if m}) == 1
        and numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    )
    if counted_up and len(codes) >= 3:
        return Hint(codes[0], " to ", codes[-1])
    return spread(codes, last=" or ")


def _one_ac(volts: Voltage) -> bool:
    """Return True if *volts* is one AC voltage: not DC, not AC/DC and not a range."""
    return volts.ac and not volts.dc and volts.low == volts.high


def _takes_of_load(device: Device, name: str, parts: Mapping[str, Part]) -> str | None:
    """Return the `takes` that lets the type of *device* accept the keyword *name*, as code.

    It has what `takes` has, and each keyword of a plain load that the
    declaration writes. The value is None unless *name* fits a load and
    exactly one of *parts* is a load. With several loads, only the user
    knows which one it describes. It is also None for a type of
    `ferrule.hardware`, which the user can't change, and when such a type
    under the class has a `takes`. That one leaves *name* out for a reason:
    the watts of a motor are what its shaft gives.
    """
    cls = type(device)
    loads = [key for key, part in parts.items() if part.role == "Load"]
    chosen = any(
        base.__module__.startswith("ferrule.hardware") and (base is cls or "takes" in vars(base))
        for base in cls.__mro__
    )
    if name not in _OF_LOADS or len(loads) != 1 or chosen:
        return None
    given = {k: (kind, *loads) for k, kind in _OF_LOADS.items() if getattr(device, k) is not None}
    entries = []
    for keyword, entry in (given | dict(cls.takes)).items():
        words = ", ".join(f'"{word}"' for word in entry)
        entries.append(f'"{keyword}": ({words})')
    return f"takes = {{{', '.join(entries)}}}"


# The keywords of a plain load, each with the kind of value that it states.
_OF_LOADS: dict[str, Kind] = {"volts": "volts", "watts": "draw", "va": "draw", "ma": "draw"}


def _or(items: Sequence[str]) -> str:
    """Return *items* joined as a choice in a sentence: "A", "A or B", "A, B or C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} or {items[-1]}"


def _run_of(labels: Sequence[str]) -> str | None:
    """Return *labels* as a range such as "C1..C4", or None unless `.pin()` reads that range back.

    `.pin()` reads a range as one prefix followed by consecutive numbers,
    which it writes with no leading zero. So "X01" and "X02" make no range.
    """
    found = [re.fullmatch(r"(\D*)(\d+)", label) for label in labels]
    if not all(found):
        return None
    prefixes = {m[1] for m in found if m}
    numbers = [int(m[2]) for m in found if m]
    if len(prefixes) != 1 or numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        return None
    prefix = prefixes.pop()
    if any(f"{prefix}{n}" != label for n, label in zip(numbers, labels, strict=True)):
        return None
    return f"{labels[0]}..{labels[-1]}"


def _and(items: Sequence[str]) -> str:
    """Return *items* joined as a list in a sentence: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"
