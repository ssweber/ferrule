"""The recorded project: what a drawing file declares and what each block says.

Everything here is plain data in source order. Records refer to each other
directly (an Element holds its DeviceRec), so the build can follow them
without looking anything up. Nothing here resolves circuit points or numbers
wires: that is the build's job.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import TYPE_CHECKING, Any, Literal

from ferrule.colors import Color, NoColor, color_of_marking, read_colors
from ferrule.details import (
    EXAMPLES,
    NONE_STATED,
    Detail,
    Details,
    Gauge,
    LineValues,
    gauge_hint,
    read_gauge,
    read_kind,
)
from ferrule.findings import (
    Finding,
    Frame,
    Level,
    PartError,
    RecordError,
    StandIn,
    Where,
    finding,
    site,
)
from ferrule.hints import (
    Code,
    Hint,
    Named,
    Names,
    New,
    Unrecorded,
    Words,
    code_list,
    py_name,
    spread,
)
from ferrule.ids import PinId
from ferrule.parts import Attach, Contact, Group, Jumper, Part, Pin, Terminal, Through
from ferrule.quantities import shown
from ferrule.truth import NoTruth

if TYPE_CHECKING:
    from ferrule.declare import Cable, Location, Project, Rail
    from ferrule.device import Device, Ref
    from ferrule.grammar import And, Or
    from ferrule.layouts import Layout
    from ferrule.mount import Pair, Request
    from ferrule.names import Asked, RowName
    from ferrule.pictures import Picture
    from ferrule.positions import Turn
    from ferrule.quantities import Delay, Kind, Unusable, Value
    from ferrule.strips import Strip

Verb = Literal["wire", "load", "sense", "feed", "power"]
SideWord = Literal["no", "nc"]
"""The side of a contact that a row writes after its name, as `.no` or `.nc`."""
Side = Literal["north", "south", "east", "west"]
"""A face of a device that is drawn as a block, as its figure shows it."""


@dataclass(frozen=True)
class TitleBlock:
    """The title-block data that `Project(...)` states.

    Each field holds the text as the drawing file writes it, or None when
    the file does not state it. Empty text is stated, and the title band
    prints its cell with nothing in it. Only the cover prints the
    description and the company.
    """

    description: str | None = None
    company: str | None = None
    customer: str | None = None
    job: str | None = None
    drawing: str | None = None
    drawn_by: str | None = None
    date: str | None = None
    checked_by: str | None = None

    def stated(self) -> dict[str, str]:
        """Return the text of each stated field, by the name of its keyword, in the order of the fields."""
        return {f.name: text for f in fields(self) if (text := getattr(self, f.name)) is not None}


def file_key(file: str) -> str:
    """Return *file* as the key of `RecordedProject._names`, the same for each way to write a path."""
    return os.path.normcase(os.path.abspath(file))


def part_name(tag: str, part: str) -> str:
    """Return how a row names *part* of the device *tag*: `M1.aux`, or `TB4[9]` for a terminal."""
    return py_name(tag) + dotted(part)


def dotted(part: str) -> str:
    """Return what a row writes after the name of a device to name *part*: `.aux`, or `[9]`."""
    return part if part.startswith("[") else f".{part}"


def quoted_index(part: str) -> str:
    """Return how a row writes the name of *part* after the device's name.

    A whole-number index stays as it is: `coil[2]`. Any other index is in
    quotes, as in `o["1, 1"]`, because only then does the row name that part.
    """
    family, bracket, index = part.partition("[")
    if not family or not bracket or index[:-1].isdecimal():
        return part
    return f"{family}[{json.dumps(index[:-1], ensure_ascii=False)}]"


def family_of(part: str) -> str:
    """Return the name of *part* without its index: `coil` for `coil[2]`."""
    return part.split("[")[0]


def index_of(part: str) -> int:
    """Return the index of *part*, such as 2 for `coil[2]`, or 0 when it has no whole number."""
    inside = part[len(family_of(part)) + 1 : -1]
    return int(inside) if inside.isdigit() else 0


def name_order(text: str) -> tuple[list[int | str], str]:
    """Return a sort key for a name, with the numbers in it in order: TB:9, TB:10.

    Messages sort names with it, so that they do not follow the declarations.
    The build sorts devices, rails, strips and cables by it too,
    and the lists of the package sort their rows by it.
    """
    parts = re.split(r"(\d+)", text)
    # Two names can have equal parts, such as TB:1 and TB:01.
    return [int(t) if t.isdecimal() else t for t in parts], text


def lines_text(names: Sequence[str]) -> str:
    """Return how a row writes the places *names*, one for each line.

    Numbers of one strip or cable are `TB1[1, 2]`. Others are `(TB1[1], CBL3.BN)`.
    """
    numbered = [re.fullmatch(r"(\w+)\[(\d+)\]", name) for name in names]
    owners = {m[1] if m else None for m in numbered}
    if len(names) > 1 and len(owners) == 1 and None not in owners:
        return f"{names[0].split('[')[0]}[{', '.join(m[2] for m in numbered if m)}]"
    return names[0] if len(names) == 1 else f"({', '.join(names)})"


def lines_code(places: Sequence[tuple[DeviceRec, str, Code]], words: Sequence[str | None]) -> Code:
    """Return *places* in the code of a hint, one for each line, as `lines_text()` writes them.

    A place is a part of a strip or a cable, with its record and the code that
    names it. *words* are what the row writes for each place. The hint repeats
    them when the row writes them all.
    """
    if words and all(words):
        return Code(lines_text([text for text in words if text]))
    numbered = [re.fullmatch(r"\[(\d+)\]", part) for _, part, _ in places]
    if len(places) > 1 and all(numbered) and len({id(rec) for rec, _, _ in places}) == 1:
        return Code(places[0][0].code, f"[{', '.join(m[1] for m in numbered if m)}]")
    codes = [code for _, _, code in places]
    return codes[0] if len(codes) == 1 else Code("(", code_list(codes), ")")


def labels_code(labels: Sequence[str], details: Details = NONE_STATED) -> str:
    """Return the call that writes *labels* and *details*, as a drawing file writes it: `("9,10")`."""
    words = [json.dumps(",".join(labels), ensure_ascii=False)] if labels else []
    words += details.words
    return f"({', '.join(words)})" if words else ""


def labeled_code(
    rec: DeviceRec,
    part: str | None,
    plain: Code,
    labels: tuple[str, ...],
    details: Details = NONE_STATED,
    mark: str = "",
) -> Code:
    """Return *plain*, the code of *part* on *rec*, with the call that writes *labels* and *details*.

    *mark* is the `.no` or the `.nc` before the call, or "". A name that the
    file binds to the part with the same labels and details, as in
    `DC_24V = PWS1.pos("24vdc")`, stands for the whole. No name stands for
    a side (`record._things`).
    """
    call = labels_code(labels, details)
    code = Code(plain, mark, call)
    if not call or mark or part is None:
        return code
    return Code(Named((*rec.named_part(part), call), code))


def declare_inside(project: RecordedProject, declared: object, tag: str, call: str | None) -> Hint:
    """Return the hint that declares *declared*, with the tag *tag*, inside a Location block.

    *call* is its declaration as the file writes it, or None when the source
    can't be read. The example is the location with the most devices. A
    drawing with no location gets one.
    """
    call = call or f"{type(declared).__name__}({json.dumps(tag, ensure_ascii=False)}, ...)"
    code = Code(Named(Unrecorded(declared), tag), f" = {call}")
    if project.locations:
        held = Counter(rec.location_name for rec in project.devices)
        location = min(
            project.locations, key=lambda each: (-held[each.name], name_order(each.name))
        )
        return Hint("declare it inside one, such as ", Code("with ", location.code, ": ", code))
    place = New("MAIN")
    return Hint(
        "declare a location, ",
        Code(place, ' = Location("Main")'),
        ", and declare it inside: ",
        Code("with ", place, ": ", code),
    )


def earth_rails(project: RecordedProject) -> list[Rail]:
    """Return the earth rails of the drawing, in the order of their names."""
    return sorted((r for r in project.rails if r.is_earth), key=lambda r: name_order(r.name))


EARTH = New("PE")
"""The name that a hint gives to an earth rail that it declares."""

DECLARE_EARTH = Code(EARTH, " = Rail.earth(", New("PE", quoted=True), ")")
"""The declaration of an earth rail, in the code of a hint."""


def connect_earth(project: RecordedProject, device: Code) -> Hint:
    """Return the `.pin()` that connects the earth pin of *device* to each earth rail.

    A drawing with no earth rail gets the declaration of one too.
    """
    rails = earth_rails(project)
    if rails:
        return spread([Code(device, ".pin(Earth, ", r.code, ")") for r in rails], last=" or ")
    return Hint(DECLARE_EARTH, " and ", Code(device, ".pin(Earth, ", EARTH, ")"))


def is_supply(rec: DeviceRec) -> bool:
    """Say whether *rec* is a supply: a device with a Transform part, whose labeled outputs name rails."""
    return any(part.role == "Transform" for part in rec.parts.values())


def colon_finding(
    name: str, at: Where, token: str, example: str | Code, *, label: str = "", hint: str = ""
) -> Finding | None:
    """Return a `name-colon` warning when *name* has a colon, or None when it has none.

    *name* is the name of a rail or of a supply's output, a tag, a pin name
    or a terminal's marking. The wire list, the lock and the pages print a
    pin as its tag, a colon and its name, such as R1:A1. So a name with a
    colon reads like a pin there. The build keeps the name as the file
    writes it. The caret underlines *token* at *at*.
    *example* is the same call with a name that has no colon. A pin name and
    a marking pass their own *label* and *hint*.
    """
    if ":" not in name:
        return None
    return finding(
        "name-colon",
        site(at, label or f"a colon makes {shown(name)} read like a pin", token),
        hint=hint
        or Hint(
            "write the name without a colon, such as ",
            Code(example),
            ". The wire list and the pages print a pin as tag:pin, such as R1:A1",
        ),
        level="warning",
    )


@dataclass(frozen=True, eq=False)
class BusPower:
    """The power that one draw of a device takes through another device's bus.

    `host` is the device that the declaration names as the host. It is an
    `Unusable` with the reason when the declaration names no host, or names
    one that can't give the power. The recorder reports each of those.
    `part` is the Load part of the host that carries the power, as the
    device type names it.
    """

    host: DeviceRec | Unusable
    part: str


@dataclass(frozen=True)
class Half:
    """One side of a contact with two: the part that has it, whether it is its NC side, and its pins."""

    part: str
    nc: bool
    pins: frozenset[str]


def _pins_of(poles: Iterable[tuple[Pin, Pin]]) -> frozenset[str]:
    """Return the name of each pin of *poles*."""
    return frozenset(pin.name for pole in poles for pin in pole)


@dataclass(frozen=True, eq=False)
class ContactSide:
    """One side of a contact of a device, NO or NC, as a row can name it.

    `name` is the part on the device that a row names, such as "aux[2]".
    `position` is the index of the contact in its family. A contact that is
    alone in its family has the plain name "aux" and a position too. Two
    contacts can have one position, and their names then have their numbers,
    as in "aux[53..54]". `nc` is True for the NC side. `owner` is the device
    that has the part, a block included, and `part` is the part's name
    there. `poles` holds the two pins of each pole of the side.
    """

    name: str
    position: int | None
    nc: bool
    owner: DeviceRec
    part: str
    poles: tuple[tuple[Pin, Pin], ...]

    @property
    def two_sided(self) -> bool:
        """Whether a row that names the contact has to say which side it uses."""
        return self._contact.two_sided

    @property
    def mark(self) -> str:
        """What a row writes after the name of the contact for this side: `.nc`, `.no` or nothing."""
        return self._contact.mark(self.nc)

    @property
    def _contact(self) -> Contact:
        part = self.owner.parts[self.part]
        assert isinstance(part, Contact)
        return part

    @property
    def code(self) -> Code:
        """The side in the code of a hint: `C1.aux[2]`, `C1.aux[2].nc`, or `R1.contact.no`.

        A later `.mount()` call can change it, so a hint reads it once the file has run.
        """
        if ".." in self.owner.named_part(self.part)[1]:
            return self.by_number
        return Code(self.owner.part_code(self.part), self.mark)

    @property
    def by_number(self) -> Code:
        """The side by its printed numbers in the code of a hint: `C1.aux["21..22"].nc`.

        The contact of a relay that the file binds to a name is `K2.ch["31..32"].nc`.
        """
        rec, name = self.owner.named_part(self.part)
        spot = f'.{name.split("[")[0]}["{self.spans}"]'
        code = Code(rec.code, spot)
        if (relay := rec.relay_at(name)) is not None:
            code = Code(Named(relay, code, spot))
        return Code(code, self.mark)

    @property
    def turn(self) -> Turn | None:
        """What the lever of a selector switch does to the side, or None for any other contact."""
        return self._contact.turn

    @property
    def delay(self) -> Delay | None:
        """The delay of a contact that a timer moves, or None for an instant contact."""
        return self._contact.delay

    @property
    def ends(self) -> tuple[tuple[str, str], ...]:
        """The two printed numbers of each pole of the side."""
        return tuple((self.owner.number(a), self.owner.number(b)) for a, b in self.poles)

    @property
    def spans(self) -> str:
        """The printed numbers as a row writes them in brackets: `23..24`."""
        return ", ".join("..".join(pole) for pole in self.ends)


@dataclass(frozen=True, eq=False)
class Doubt:
    """The contacts that a row names, when its words do not fit exactly one of them.

    `family` is the family of parts, such as "aux". It is None when the row
    names a device and the contacts of several families count. `sides` holds
    each side that the row could mean. It is empty when no contact fits.
    `index` is what the row writes in brackets, such as "5" when two
    contacts have position 5. It is None when the row names the whole
    family. `named` is the side whose printed numbers the row writes, when
    the row's `.nc` does not agree with them.
    """

    family: str | None
    sides: tuple[ContactSide, ...] = ()
    index: str | None = None
    named: ContactSide | None = None

    def contacts(self, nc: bool) -> list[ContactSide]:
        """Return one side of each contact in `sides`: the NC side when *nc*, if it has one."""
        found: dict[str, ContactSide] = {}
        for side in self.sides:
            if side.name not in found or side.nc == nc:
                found[side.name] = side
        return list(found.values())


def _sides_of(
    name: str, position: int | None, owner: DeviceRec, key: str, part: Contact
) -> list[ContactSide]:
    """Return the NO side and the NC side of *part*, part *key* of *owner*, that have a pole."""
    return [
        ContactSide(name, position, nc, owner, key, poles)
        for nc, poles in ((False, part.poles), (True, part.nc))
        if poles
    ]


@dataclass(eq=False)
class Relay:
    """One relay of a module whose `relays=` names its relays, such as R5 on R5-8.

    `rec` is the module, and `place` counts the relays of the module from 0.
    The relay is the coil at that place (`DeviceRec.coils`) with the
    contacts that the coil moves. The module has the parts, so each part
    here has the name that rows use on the module: `coil[1]`.

    `refs` has a reference to the coil and to each contact, from the first
    line that reads `module.relays`. A reference keeps its part when a later
    `.mount()` takes the relay off the module, and the place of each relay
    after it then changes.
    """

    rec: DeviceRec
    name: str
    place: int
    refs: tuple[Ref, ...] = ()

    @property
    def coil(self) -> str | None:
        """The coil, or None when the module has fewer relays than `relays=` names."""
        return self.refs[0].part if self.refs else next(iter(self.parts), None)

    @property
    def parts(self) -> tuple[str, ...]:
        """The coil, and then the contacts that it moves.

        A relay off the module has none, and neither has one that is on
        another module too.
        """
        if self.refs:
            rec = self.rec
            on = {*(rec.names.values() or ((rec, name) for name in rec.parts))}
            on = {spot for spot in on if not rec.shares(spot[0])}
            return tuple(ref.part for ref in self.refs if ref.part and ref.spot in on)
        coils = self.rec.coils
        if self.place >= len(coils):
            return ()
        moving = self.rec.moving
        coil = coils[self.place]
        moved = self.rec.moves[moving[coil]]
        return (coil, *(name for name, listed in moving.items() if listed in moved))

    def contacts(self, family: str | None = None) -> list[ContactSide]:
        """Return each side of each contact of the relay in *family*, or in every family with None.

        The position of a contact counts the contacts of this relay alone. A
        relay off the module still has its contacts, by the names that they
        had there.
        """
        if self.refs:
            own: list[ContactSide] = []
            for name, (owner, key) in ((ref.part, ref.spot) for ref in self.refs if ref.spot):
                part = owner.parts.get(key)
                if name and isinstance(part, Contact) and family in (None, name.split("[")[0]):
                    own += _sides_of(name, None, owner, key, part)
            return self._placed(own)
        parts = self.parts
        return self._placed([s for s in self.rec.contacts_in(family) if s.name in parts])

    @staticmethod
    def _placed(found: list[ContactSide]) -> list[ContactSide]:
        """Return *found*, the sides of the relay's contacts, with positions that count from 1."""
        places: dict[str, list[str]] = {}
        for side in found:
            names = places.setdefault(side.name.split("[")[0], [])
            if side.name not in names:
                names.append(side.name)
        return [
            replace(side, position=places[side.name.split("[")[0]].index(side.name) + 1)
            for side in found
        ]

    def spot(self, name: str) -> str:
        """Return what a row writes after the relay to name its part *name*: `.coil`, or `.ch[2]`.

        A part has an index only when the relay has several of its family.
        """
        family = name.split("[")[0]
        same = [part for part in self.parts if part.split("[")[0] == family]
        return f".{family}" if len(same) == 1 else f".{family}[{same.index(name) + 1}]"

    @property
    def text(self) -> str:
        """The relay as a message names it: `R5`."""
        return py_name(self.name)

    @property
    def code(self) -> Code:
        """The relay in the code of a hint: the name that the file binds, or `module.relays[0]`."""
        return Code(Named(self, Code(self.rec.code, f".relays[{self.place}]")))


@dataclass(frozen=True)
class RelaysRead:
    """A line that reads `module.relays` and gets a stand-in, or leaves a relay without a name.

    `had` counts the relays that the module had there. `asked` says what the
    line asks for, such as "3 names for 4 relays". It is empty when the
    module didn't have the relays that `relays=` names yet. `explained` says
    that a finding about an earlier `.mount()` says why.
    """

    at: Where
    had: int
    asked: str = ""
    explained: bool = False


@dataclass(eq=False)
class DeviceRec:
    """One declared device: its type's pins and parts, and what the declaration said.

    `pins` and `parts` keep the order the type lists them, which is the order
    the drawing shows the terminals. `options` holds the type's own declaration
    options (`aux`, `poles`, `single_phase` and so on). `settings` maps each
    option that the declaration chooses among several allowed values, such
    as a sensor's `switching`, to the chosen value as text.
    An option that the part class fixes to one value is not a setting.
    `stated_by` maps each of `options` that a class line or a keyword of the
    declaration writes to "class" or "declaration".
    `leads` maps pin names to the texts of `leads=`. `conductors` maps each
    pin that is a conductor of a maker to its color, or to None when its
    marking is no color. Such a pin is a lead of `leads=`, a core of a cable,
    or a loose end of a pre-made cable (`loose`). `gauge` is the size of each
    core that the class of a cable states, or None. `attach` and `jumpers`
    are the type's faces (attachment points) and jumpers. The pins of each
    face are the pins that its entries name. `lost` maps each face that a finding left out of
    `attach` to its kind. A `.mount()` that names one reports nothing more.
    When the only face left for a device is one of them, its finding covers
    that device too.
    `faces` maps each face that `.mount()` pairs to the pair (`ferrule.mount`).
    `hosts` lists the devices that this one's plugs go into, in the order of
    its faces. A device has one host for each plug, so a mechanical interlock
    has two. `mounted` lists the devices whose plugs go into this one's
    sockets, in the order of its faces. A pair with a mistake is in none of
    the three.
    `joins` lists the pin groups that are connected inside the device.
    `groups` maps the name of each `Group` in the type to the group, with
    the part names and common pins that its entries name.
    `check` is the type's `check(view)` rule. `contactor` is True when the
    type is a contactor, `soft_starter` when it is a soft starter, `drive` when it is a drive,
    `resistive` when its loads are resistive, such as a heater's,
    `mech_interlock` when it is a mechanical interlock, and
    `estop` when it is an emergency stop. `groundable` is True when a panel
    may connect an output of the type to earth. `main` is True when the
    declaration says `main=True`, and None when the type has no such option.
    `module` is True when the type declares an option with `Host()`, as each
    `PlcModule` does. `premade` is True when the type is a pre-made cable, such as a cordset, and
    `boxed` when that cable is molded onto a box, such as a `FieldBox`. `pigtail`
    is True when the pins are the leads of a cable that comes out of the
    device, such as a sensor with no connector. `moves` is the type's
    `moves`, with only the moved parts that the device has. Once a block
    fits, its parts that join a family that `moves` lists are moved parts of
    the device too, under their names on the device. `channels` has a dict
    for each channel of a safety relay, which maps the part of each input to
    the part of the test output that feeds it. `shipped` is True when the
    type comes from `ferrule.hardware`. The record of a strip or a cable is a
    DeviceRec too. Its parts are terminals or cores, and the `location` of
    a cable is None.

    `part`, `maker` and `catalog` are the part number, the maker and the
    part's short description that the device's class states. Each is None
    when the class states none. `generic` is the name of the first class in
    the MRO of the device's class whose `part` is None, such as "PlcModule"
    for a `C0_04THM`. It equals `type` when the device has no part number.
    It is empty for a strip or a cable.

    A block is a device whose type sets `parts_on_host`. It keeps its own
    parts and pins. Once it fits, rows name its parts on the device at the
    bottom of its stack, the first device down the stack that is not a block.
    `named_on` is that device, and `named_as` maps each part of the block
    to its name there. `names` maps each name of a part on the device, its
    own parts' included, to the device and part it names. It is empty when
    no block adds a part. The recorder names the parts again after each
    `.mount()` call, from every call so far. A row names the parts as they
    are named when the row runs. A row should use the names of the device
    at the bottom of a stack. The build reports a row that uses the names
    of a block. `shown_on` is the device whose tag shows the block's pins,
    such as `M1:53`. It is None when a pin of the block shares a name or a
    printed label with a pin already shown under that tag.

    `contacts` holds the family of parts that each of the device's lists of
    contacts becomes, such as "aux" on a contactor. It is empty for a type
    that lists none. Once a block fits, `positions` maps each name in `names` to
    the position of the part in its family. Two contacts can have one
    position, such as the fifth contact of a contactor and the first of its
    front aux block. `missing` holds the families of parts of each block or
    relay that a mistake keeps off the device, and the name of each `Group`
    of the type with a mistake. A statement that names one of them gets no
    finding, because the finding about the mistake explains it.

    `positioned` is True for a block whose host prints the position of each
    contact in front of its function digit of EN 50005. Once such a block
    fits, `printed` maps each pin to the name that it prints there, such as
    23 for pin 3 of the second contact. A pin that prints its own label is
    not in `printed`.

    `part_symbols` maps each family of the type that names a symbol with
    `Each(symbol=)` to that symbol. A block's part that joins the family
    draws it. It also maps each part whose symbol an option picks, such as
    the lamp of a colored pilot light. `symbols_by` maps the same names to
    the class that states the symbol. `part_colors` maps each part that an
    option gives a color to that color, as the drawing states it.

    `values` lists each draw, rating and voltage that the declaration
    or the device type states, with the line that states it. `ratings`
    lists what the part class states, each with `part_class` set: its
    keyword values, whether or not the declaration replaces them, the
    values that it writes on its parts, and the limits of its groups.
    `facts_at` maps `part` and each keyword value of the part class to the
    line of the class body that states it, with the span of the name. A
    name whose line can't be found is left out. `part_class` is the key of the class that states the part number, its
    module and its qualified name, such as
    "ferrule.hardware.automationdirect.RS4N_DE", or None when the device
    has none.

    `bus` maps the name of each `Bus` in the type to the power that the
    device takes through its host's bus, such as "logic" on an expansion
    module.

    `sides` maps each face of a block that has terminals, of "north",
    "south", "east" and "west", to its terminals in order. It is empty for
    a type that states no faces.

    `motors` lists the part that the type's `hp=` describes as a size, such
    as "windings" on a motor. The build treats that part as a motor.
    `takes` maps each keyword of the type to the kind of value that it
    states and the parts that the value describes, such as
    {"amps": ("rating", ("pos", "neg"))} on a supply.

    `relabeled` maps each pin that the class's `labels` renames, by its
    name in the type, to its new label, such as {"5L3": "L3"}. It is empty
    when the class sets no `labels`. `unprinted` lists the
    labels that the type prints on the pins that `labels` renames, such as
    "IN" on a pin x1 that the type labels IN. No pin of the device prints
    them. `labels_by` is the
    name of the class that writes `labels`. `labels_findings` holds the
    `labels-twice` findings of this device. `labels_missing` pairs the
    label of each key that names no pin of this device with its
    `labels-pin` finding. A run that stops on a name of one of its pins
    prints the `labels-twice` findings with the stop, because a key that
    the build drops can be the cause. It prints a `labels-pin` finding only
    when the name that stopped it is the label of that key.

    `tagged` is False for a device that its declaration gives no tag, such
    as `RB105_DE()`. Its `tag` is then the name of its type
    in angle brackets, such as `<RB105_DE>`, until it is mounted with exactly
    one tagged device. That device is its `lender`, and `tag` is the
    lender's tag. Rows name its parts on the lender, as they name a
    block's parts on its host. `mates` lists the devices that it is mounted
    with, so that a finding can name them.

    `seats` maps each pin of a plug of this device that `.mount()` pairs
    with a socket pin to that socket pin and its device. The pin carries no
    wire of its own. The build prints it as the socket pin under it
    (`pin_id`). `on_screws` holds the plug pins that print the number of
    the screw under them, under a tag of the socket's own too (`screw_id`).
    `included_with` is the device whose part class mounted this
    one in its own `__post_init__`, such as the RS4N-DE that ships with
    four relays. The BOM lists this device as included with that one.
    `call` is the declaration as the file writes it, such as
    `AuxBlock(aux="NO")`, or None when the source can't be read.
    `places` is the strip or the cable that this is the record of. It knows
    how a row writes each terminal or core. `device` is the object that the
    file declared, or None for a strip or a cable.
    `relays` holds the relays that a module names with `relays=`, in the
    order of the module. It is empty on a module that names none, and
    `unnamed` is then the finding about names that can't be read, or None.
    `reads` lists each `RelaysRead` of the module. `mount_lost` says that a
    finding reports a `.mount()` call with this device. The device can then
    hold less than the drawing says.
    """

    tag: str
    type: str
    description: str | None
    part: str | None
    location: Location | None
    options: dict[str, Any]
    pins: dict[str, Pin]
    parts: dict[str, Part]
    leads: dict[str, str | None]
    links: tuple[tuple[str, ...], ...]
    drawn_as: Literal["block"] | None
    where: Where
    mounted: list[DeviceRec] = field(default_factory=list)
    hosts: list[DeviceRec] = field(default_factory=list)
    faces: dict[str, Pair] = field(default_factory=dict)
    attach: dict[str, Attach] = field(default_factory=dict)
    lost: dict[str, str] = field(default_factory=dict)
    jumpers: dict[str, Jumper] = field(default_factory=dict)
    joins: tuple[tuple[str, ...], ...] = ()
    groups: dict[str, Group] = field(default_factory=dict)
    check: Callable[..., list[Finding]] | None = None
    parts_on_host: bool = False
    positioned: bool = False
    contacts: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    printed: dict[str, str] = field(default_factory=dict)
    part_symbols: dict[str, str] = field(default_factory=dict)
    part_colors: dict[str, str] = field(default_factory=dict)
    symbols_by: dict[str, str] = field(default_factory=dict)
    contactor: bool = False
    soft_starter: bool = False
    drive: bool = False
    resistive: bool = False
    mech_interlock: bool = False
    groundable: bool = False
    estop: bool = False
    main: bool | None = None
    module: bool = False
    premade: bool = False
    boxed: bool = False
    pigtail: bool = False
    moves: dict[str, tuple[str, ...]] = field(default_factory=dict)
    channels: tuple[dict[str, str], ...] = ()
    shipped: bool = False
    maker: str | None = None
    catalog: str | None = None
    generic: str = ""
    part_class: str | None = None
    names: dict[str, tuple[DeviceRec, str]] = field(default_factory=dict)
    positions: dict[str, int] = field(default_factory=dict)
    named_on: DeviceRec | None = None
    named_as: dict[str, str] = field(default_factory=dict)
    shown_on: DeviceRec | None = None
    values: list[Value] = field(default_factory=list)
    ratings: list[Value] = field(default_factory=list)
    facts_at: dict[str, Where] = field(default_factory=dict)
    bus: dict[str, BusPower] = field(default_factory=dict)
    motors: tuple[str, ...] = ()
    takes: dict[str, tuple[Kind, tuple[str, ...]]] = field(default_factory=dict)
    sides: dict[Side, tuple[str, ...]] = field(default_factory=dict)
    relabeled: dict[str, str] = field(default_factory=dict)
    unprinted: tuple[str, ...] = ()
    settings: dict[str, str] = field(default_factory=dict)
    stated_by: dict[str, Literal["class", "declaration"]] = field(default_factory=dict)
    tagged: bool = True
    lender: DeviceRec | None = None
    mates: list[DeviceRec] = field(default_factory=list)
    seats: dict[str, tuple[DeviceRec, str]] = field(default_factory=dict)
    on_screws: frozenset[str] = frozenset()
    included_with: DeviceRec | None = None
    labels_by: str = ""
    labels_findings: tuple[Finding, ...] = ()
    labels_missing: tuple[tuple[str, Finding], ...] = ()
    call: str | None = None
    places: Strip | Cable | None = None
    device: Device | None = None
    conductors: dict[str, Color | None] = field(default_factory=dict)
    gauge: Gauge | None = None
    relays: tuple[Relay, ...] = ()
    unnamed: Finding | None = None
    reads: list[RelaysRead] = field(default_factory=list)
    mount_lost: bool = False

    def __repr__(self) -> str:
        return f"DeviceRec({self.tag!r})"

    @property
    def loose(self) -> list[str]:
        """The pins that are factory leads with a loose end: each flying lead, or each core of a field box.

        Each pin of a pigtail is one, and so is each pin of a cordset or of a
        home run. A cable with a second face and a plug, such as an extension
        or a ZIPLink cable, has no loose end.

        A box has screws beside the cores of its cable. Its cores are the pins
        that a port lists, the pins whose name is a color, and the pins that
        `leads=` names. An `Earth` or a `Shield` pin that a port lists is a
        screw, unless its name is a color or `leads=` names it. Any other pin
        is a screw too, and it acts as the pin of any device.
        """
        faces = self.attach.values()
        both_ends = len(faces) > 1 and any(face.plug for face in faces)
        if not self.pigtail and (not self.premade or not faces or both_ends):
            return []
        if not self.boxed:
            return list(self.pins)
        listed = {pin for face in faces for pin in face.pins}
        grounds = {name for name, pin in self.pins.items() if pin.function in ("Earth", "Shield")}
        leads = (listed - grounds) | set(self.leads)
        return [pin for pin in self.pins if pin in leads or color_of_marking(pin) is not None]

    @property
    def cores(self) -> list[str]:
        """The cores of a pre-made cable.

        When both ends plug in, a core is a pin that a face lists, a pin
        whose name is a color, and a pin that `leads=` names. Any other pin,
        such as an `Earth("FE")` beside the cores of an extension, is a screw.
        """
        if not self.premade or self.loose or not self.attach:
            return (self.loose or list(self.pins)) if self.premade else []
        cores = {pin for face in self.attach.values() for pin in face.pins} | set(self.leads)
        return [pin for pin in self.pins if pin in cores or color_of_marking(pin) is not None]

    @property
    def moving(self) -> dict[str, str]:
        """The name that `moves` has for each part, by the name that rows use, in physical order.

        `moves` names a part of the device itself by its name in the built
        project, and a part of a mounted block by the name that rows use.
        """
        return {
            name: self.built_name(key) if owner is self else name
            for name, (owner, key) in (self.names or {n: (self, n) for n in self.parts}).items()
        }

    @property
    def coils(self) -> list[str]:
        """The coil of each relay in the device, by the name that rows use, in physical order.

        A relay is a Load part that moves other parts.
        """
        return [
            name
            for name, listed in self.moving.items()
            if listed in self.moves and self.part_at(name).role == "Load"
        ]

    def part_at(self, name: str) -> Part:
        """Return the part that rows name *name* on this device, a block's part included."""
        owner, key = self.names.get(name, (self, name))
        return owner.parts[key]

    def relay_at(self, name: str) -> Relay | None:
        """Return the relay of `relays` that has part *name*, a name that rows use on this device."""
        return next((relay for relay in self.relays if name in relay.parts), None)

    def relay_of(self, name: str) -> Relay | None:
        """Return the relay that has this device's own part *name*, or None when no `relays=` names it.

        A relay in a socket has its name on the module that holds it.
        """
        rec, called = self.named_part(name)
        return rec.relay_at(called)

    def symbol_of(self, name: str) -> str:
        """Return the name of the symbol that this device's own part *name* draws.

        A device type writes the name, so it can be one that no symbol set
        lists. A family whose `Each(symbol=)` names a symbol states it for
        each of its parts, the device's own and those of its blocks. So the
        part of a block draws the symbol of the family that it joins on the
        host. When that family names none, the block's own type can state it
        in the same ways. An option can pick the symbol of a part too, as the color of
        a pilot light does. A timed contact always has its own, because its
        symbol has the mark of its delay.
        """
        part = self.parts[name]
        rec, family = self._symbol_family(name)
        return part.symbol if family is None else rec.part_symbols[family]

    def color_of(self, name: str) -> str | None:
        """Return the color that an option states for this device's own part *name*, or None.

        The device whose option picks the symbol of the part states its color too.
        """
        rec, family = self._symbol_family(name)
        return None if family is None else rec.part_colors.get(family)

    def symbol_place(self, name: str) -> str:
        """Return where a type states the symbol of `symbol_of()`: "windings in the class Fan"."""
        rec, family = self._symbol_family(name)
        if family is not None:
            return f"{family} in the class {rec.symbols_by[family]}"
        owner = self.parts[name].owner
        return f"{name.split('[')[0]} in the class {self.type if owner is None else owner.__name__}"

    def _symbol_family(self, name: str) -> tuple[DeviceRec, str | None]:
        """Return the device whose `part_symbols` has the symbol of own part *name*, and its key there.

        The host of a block comes before the block itself. The key is None when
        the part draws the symbol that it states itself.
        """
        if self.parts[name].delay is None:
            for rec, called in (self.named_part(name), (self, name)):
                family = called.split("[")[0]
                if family in rec.part_symbols:
                    return rec, family
        return self, None

    @property
    def host(self) -> DeviceRec | None:
        """The device that this one's only plug goes into, or None without one host."""
        return self.hosts[0] if len(self.hosts) == 1 else None

    def partner(self, face: str) -> DeviceRec | None:
        """Return the device that `.mount()` pairs with *face* of this one, or None."""
        found = self.faces.get(face)
        if found is None:
            return None
        return found.plug if found.socket is self else found.socket

    @property
    def location_name(self) -> str:
        """The name of the location. It is empty for a cable."""
        return self.location.name if self.location is not None else ""

    @property
    def separate(self) -> list[str]:
        """The parts that are separate terminals of a strip, in order.

        A bank is not one, and neither is a terminal in a bank.
        """
        return [
            name
            for name, part in self.parts.items()
            if isinstance(part, Terminal) and not part.bank and part.in_bank is None
        ]

    def plugged(self, name: str) -> bool:
        """Say whether pin *name* is in a `Port`. A plug fills a port, so it holds no loose wire."""
        return any(part.role == "Port" and name in part.pin_names for part in self.parts.values())

    def written(self, name: str) -> str:
        """Return the name that `.pin()` and `.spare()` take for pin *name*, on the tag of this device.

        A block with no tag of its own is named on its host. There a pin
        has the name that the host prints for it, such as 23 for pin 3 of
        the second contact block. A block whose pins stand apart, under the
        `TAG:` prefix, keeps that prefix. Any other device takes the pin's
        own name. A hint that tells you to write a pin name calls this, so
        the code in the hint runs.
        """
        # A pin in a socket prints as the screw under it, and the hints name it by its own name.
        if self.tagged or self.named_on is None or name in self.seats:
            return name
        printed = self.printed.get(name, name)
        return printed if self.shown_on is not None else f"{self.tag}:{printed}"

    def pin_id(self, name: str) -> PinId:
        """Return the id of pin *name*, under the tag that the build prints: M1:53 for a block on M1.

        A pin of a plug that sits in a socket under the same tag has the id
        of the socket pin, so a relay's coil pin A1 in socket 1 of R5-8 is
        R5-8:5. A plug under a tag of its own keeps its pins, such as the
        line side of OL1 on C1, because its symbol prints them. A pin in a
        strip's socket, such as a ZIPLink cable's in its module, keeps its
        own name too. A pin of a positioned block prints
        with its position in front, such as PB1:23.
        """
        return self._printed_id(name, lambda rec, pin: False)

    def screw_id(self, name: str) -> PinId:
        """Return the id that the pages and the findings print for pin *name*.

        It is `pin_id`, except for a plug pin in a socket whose screws have
        other numbers (`Pair.on_screws`). Such a pin has the id of the screw,
        as in the wire list. So the coil pin A1 of a relay R1 in a module
        R1-4 is R1-4:5, because nobody can find a screw A1 on the module.
        """
        return self._printed_id(name, lambda rec, pin: pin in rec.on_screws)

    def _printed_id(self, name: str, crosses: Callable[[DeviceRec, str], bool]) -> PinId:
        """Return the id of the lowest pin under pin *name* that it prints as.

        The walk goes down into a socket under the same tag, and into any
        socket where *crosses* holds for the device and its plug pin.
        """
        rec, seen = self, {id(self)}
        while (seat := rec.seats.get(name)) is not None and id(seat[0]) not in seen:
            # A strip's terminal is a node of another kind, and the pin keeps its own name.
            same = seat[0].printed_tag == rec.printed_tag and seat[0].type != "Strip"
            if not same and not crosses(rec, name):
                break
            rec, name = seat
            seen.add(id(rec))
        return PinId(rec.printed_tag, rec.printed.get(name, name))

    @property
    def printed_tag(self) -> str:
        """The tag that the build prints the pins of this device under."""
        return (self.shown_on or self).tag

    def screw(self, name: str) -> tuple[DeviceRec, str]:
        """Return the device and the pin at the bottom of the sockets under pin *name*.

        A relay's pin A1 in socket 1 of R5-8 is on R5-8's screw 5. A pin in
        no socket is its own screw.
        """
        rec, seen = self, {id(self)}
        while (seat := rec.seats.get(name)) is not None and id(seat[0]) not in seen:
            rec, name = seat
            seen.add(id(rec))
        return rec, name

    def pin_text(self, name: str) -> str:
        """Return how findings show pin *name*: `M1:53` for a block on M1."""
        return str(self.screw_id(name))

    @property
    def called(self) -> str:
        """How a message names this device: its tag, or "CR1's RelaySocket" when it borrows the tag.

        A device that borrows its tag shares it with the device that lends
        it, so the tag alone would name the lender. A device with no tag that
        takes none is "the RelaySocket".
        """
        if self.lender is not None:
            return f"{self.tag}'s {self.type}"
        return self.tag if self.tagged else f"the {self.type}"

    @property
    def code(self) -> Code:
        """The device in the code of a hint: the name that the drawing file binds to it.

        With no such name it is the tag, such as `R5_8`. A device that borrows its
        tag, or has none, is then a call of its type, such as `RelaySocket()`,
        because its tag names another device or nothing.
        """
        own = self.lender is None and self.tagged
        return Code(Named(self, self.tag if own else Code(f"{self.type}()")))

    def tag_part(self, name: str) -> str:
        """Return the name of part *name* under the tag that the build prints.

        A device that borrows its tag has its parts named on the device that
        lends it, so the coil of the first relay of R5-8 is `coil[1]`.
        Any other part keeps its name.
        """
        if self.lender is not None and self.named_on is self.lender:
            return self.named_as.get(name, name)
        return name

    def order(self) -> tuple[object, ...]:
        """Return a sort key for this device that the order of the declarations does not change.

        Devices sort by tag. A device that borrows its tag
        sorts after the device that lends it, by the first pin of the lender
        where the two meet. So the four relays of R5-8 sort by socket.
        Devices that meet it at the same pin, or at none, as two blocks with
        no pins do, sort by type and then by the face of the lender that each
        is on.
        """
        lender = self.lender
        if lender is None:
            return (name_order(self.tag), 0, 0, "", "")
        pins = list(lender.pins)
        met = [pins.index(p) for owner, p in self.seats.values() if owner is lender]
        met += [pins.index(p) for p, (owner, _) in lender.seats.items() if owner is self]
        faces = [n for n, pair in lender.faces.items() if pair.plug is self or pair.socket is self]
        return (
            name_order(self.tag),
            1,
            min(met, default=len(pins)),
            self.type,
            min(faces, default=""),
        )

    def part_text(self, name: str) -> str:
        """Return how a row names part *name*: `M1.aux[2]` for the part of a block on M1.

        The part of a relay that has a name on its module is `R5.coil`.
        """
        rec, called = self.named_part(name)
        if (relay := rec.relay_at(called)) is not None:
            return relay.text + relay.spot(called)
        return py_name(rec.tag) + dotted(quoted_index(called))

    def listed_part(self, name: str) -> str:
        """Return part *name* in a list of the built project: `R5-8.coil[1]`, or `R5.coil`."""
        rec, called = self.named_part(name)
        if (relay := rec.relay_at(called)) is not None:
            return relay.name + relay.spot(called)
        return f"{self.tag}.{self.tag_part(name)}"

    def part_code(self, name: str) -> Code:
        """Return part *name* in the code of a hint: `starter.aux[2]`.

        When the drawing file binds a name to the part itself, as in
        `seal = M1.aux`, the code has that name.
        """
        rec, called = self.named_part(name)
        code = Code(rec.code, rec.spot(called))
        if (relay := rec.relay_at(called)) is not None:
            code = Code(Named(relay, code, relay.spot(called)))
        return Code(Named((rec, called), code))

    def spot(self, name: str) -> str:
        """Return what a row writes after the name of the device to name part *name*: `.aux[2]`."""
        if self.places is not None:
            return self.places._spot(name)
        return dotted(quoted_index(name))

    def shares(self, owner: DeviceRec) -> bool:
        """Say whether *owner*, whose parts rows name on this device, is on another device too.

        Each of the two devices names the parts, and the `mount-twice`
        finding reports the mistake.
        """
        return owner is not self and owner.named_on is None

    @property
    def row_rec(self) -> DeviceRec | None:
        """The device on which rows name the parts and pins of this one, or None.

        A device that borrows its tag is named on the device that lends it.
        But the name of a strip or a cable names its own terminals or cores,
        and not the pins of a cord that plugs into it.
        """
        rec = self
        while rec.lender is not None:
            if rec.lender.places is not None:
                return None
            rec = rec.lender
        return rec

    @property
    def row_code(self) -> Code:
        """`row_rec` in the code of a hint. A device that no row can name is a call of its type."""
        return (self.row_rec or self).code

    def screw_code(self, name: str) -> Code:
        """Return pin *name* in the code of a hint, as `power()` starts at a screw: `R1["A1"]`."""
        return Code(self.row_code, f"[{json.dumps(self.written(name), ensure_ascii=False)}]")

    @property
    def earths(self) -> list[str]:
        """The names of the earth pins."""
        return [name for name, pin in self.pins.items() if pin.function == "Earth"]

    def earth_name(self, pin: str) -> str:
        """Return what a row writes after the device for earth pin *pin*: `.earth`, or `["PE2"]` of several."""
        if self.earths == [pin]:
            return ".earth"
        return f"[{json.dumps(self.written(pin), ensure_ascii=False)}]"

    def earth_code(self, pin: str) -> Code:
        """Return earth pin *pin* in the code of a hint: `pump.earth`."""
        return Code(self.row_code, self.earth_name(pin))

    def named_part(self, name: str) -> tuple[DeviceRec, str]:
        """Return the device on which a row names part *name*, and the name of the part there.

        A row names the part of a block on the device at the bottom of its stack.
        """
        if self.named_on is not None and name in self.named_as:
            return self.named_on, self.named_as[name]
        return self, self.own_name(name)

    def own_name(self, name: str) -> str:
        """Return the name that rows use on this device for its own part *name*.

        A block can grow the family of the part: `aux` becomes `aux[1]`. It
        can also have a contact at the same position, and then `aux[5]`
        becomes `aux[83..84]`.
        """
        return next((new for new, at in self.names.items() if at == (self, name)), name)

    def built_name(self, name: str) -> str:
        """Return the name of this device's own part *name* in the built project.

        It is the name in the type. When a block has a contact at the same
        position, `aux[5]` would mean two contacts, so each has the name
        with its numbers that rows use, such as `aux[83..84]`.
        """
        own = self.own_name(name)
        return own if ".." in own else name

    def side_mark(self, part: str | None, nc: bool) -> str:
        """Return what a row writes after the name of *part* for a side: `.nc`, `.no` or nothing."""
        it = self.parts.get(part or "")
        return it.mark(nc) if isinstance(it, Through) else ".nc" if nc else ""

    def contacts_in(self, family: str | None) -> list[ContactSide]:
        """Return each side of each contact in *family* on this device, in physical order.

        With None, the contacts of every family count. The contacts of a
        block that is mounted on the device count too.
        """
        found: list[ContactSide] = []
        for name, (owner, key) in (self.names or {n: (self, n) for n in self.parts}).items():
            part = owner.parts[key]
            its = name.split("[")[0]
            if family not in (None, its) or not isinstance(part, Contact):
                continue
            # A contact that no list numbers and that is alone in its family is the first one.
            alone = 1 if name == its else None
            position = self.positions.get(name) or part.position or alone
            found += _sides_of(name, position, owner, key, part)
        return found

    def contact_pairs(self) -> list[tuple[Half, Half]]:
        """Return the two sides of each contact of this device that has two.

        Each side of a selector switch's contact is a part of its own.
        """
        found: list[tuple[Half, Half]] = []
        turned: dict[int | None, list[Half]] = {}
        for name, part in self.parts.items():
            if not isinstance(part, Contact):
                continue
            no, nc = (
                Half(name, nc, _pins_of(part.nc if nc else part.poles)) for nc in (False, True)
            )
            if part.two_sided:
                found.append((no, nc))
            elif part.turn is not None:
                turned.setdefault(part.position, []).append(no)
        return found + [(halves[0], halves[1]) for halves in turned.values() if len(halves) == 2]

    def number(self, pin: Pin) -> str:
        """Return the number by which a row names *pin*: its label, or the screw under it on its host.

        A relay with a tag of its own keeps its numbers here, in any socket.
        """
        shown = self.pin_id(pin.name).pin
        return pin.text if shown == pin.name else shown

    def screw_number(self, pin: Pin) -> str:
        """Return the number that the pages and the findings print for *pin* (`screw_id`)."""
        shown = self.screw_id(pin.name).pin
        return pin.text if shown == pin.name else shown


@dataclass(eq=False)
class Element:
    """A device or one of its parts, as a row or declaration names it.

    `part` is the part the row means. For a bare device name it is the part
    the type marks as the default for the verb, or None when there is none
    (a finding says so). `nc` is True when the row wrote `.nc`, and `no` when it wrote
    `.no`. `labels` are the
    wire numbers or supply names written on it, in line order. `where` is the
    line where the row names it. `written` is the text the row wrote, such as
    `DC_24V` for `PWS1.pos("24vdc")`, or None when the source can't be read.
    `via` is the name the row gave the part when it differs from the part's
    own: `M1.aux[2]` for the part of a block mounted on M1, `M1.aux` for the
    only NO contact of several, or `PB1` for the one part that a block adds
    to PB1. `via_device` is the device whose name the row used, such as M1,
    when the part is a block's. `screw` is the pin that
    the file names in brackets, as in `L1["X1"]`, or as `M1.earth`. `part`
    is then None, and `via` is the name with its brackets. `labels_at` is
    where the call that wrote `labels` or `details` is, such as
    `PWS1.pos("24vdc")` on the line that keeps it in a variable. It is None
    when the element has none. `doubt` says which contacts the row names when its words fit no
    single one of them. `part` is then None.
    `details` is what `color=`, `gauge=` and `kind=` state in the same call as
    the labels.
    `relay` is the relay of a module that the row names alone, such as the
    R5 of `load(R5)`. `via` is then its name.
    `start` is the marking of the terminal where the count starts in the bank
    `part`, such as "6" for `TB1["6.."]`. `via` is then `TB1["6.."]`.
    """

    device: DeviceRec
    part: str | None
    bare: bool
    nc: bool
    labels: tuple[str, ...]
    where: Where
    written: str | None = None
    via: str | None = None
    via_device: DeviceRec | None = None
    screw: str | None = None
    labels_at: Where | None = None
    doubt: Doubt | None = None
    details: Details = NONE_STATED
    relay: Relay | None = None
    start: str | None = None
    no: bool = False

    @property
    def earth(self) -> str | None:
        """The earth pin that the row names, as `M1.earth` or `M1["PE"]`, or None."""
        return self.screw if self.screw in self.device.earths else None

    @property
    def bank_or_part(self) -> str | None:
        """The name of the bank that holds the terminal that the element names.

        For any other element, its part.
        """
        part = self.device.parts.get(self.part or "")
        return (part.in_bank if isinstance(part, Terminal) else None) or self.part

    @property
    def text(self) -> str:
        """The element as a row writes it, without labels: `OL1.trip.nc`."""
        name = py_name(self.device.tag)
        if self._in_relay:
            name = self.device.part_text(self.part or "")
        elif self.via is not None:
            name = self.via
        elif not self.bare:
            name = part_name(self.device.tag, self.part or "None")
        return name + self.device.side_mark(self.part, self.nc)

    @property
    def code(self) -> Code:
        """The element in the code of a hint: `starter_overload.trip.nc("17")`."""
        plain = self.plain_code
        mark = self.device.side_mark(self.part, self.nc)
        return labeled_code(self.device, self.part, plain, self.labels, self.details, mark)

    @property
    def words(self) -> Code:
        """What the row writes, for a hint that replaces it. It is `code` when that can't be read.

        It is `code` too when the row writes a side that the element doesn't have.
        """
        # The names module imports this one.
        from ferrule.names import is_marked

        if (row := self.in_row) is not None:
            return Code(row.with_side(".nc" if self.nc else ".no" if self.no else ""))
        return self.code if not self.written or is_marked(self.written) else Code(self.written)

    @property
    def in_row(self) -> RowName | None:
        """How the row names the element, for a hint that writes another side of it (`row_name()`)."""
        from ferrule.names import row_name

        labeled = bool(self.labels or self.details)
        sided = self.nc or self.no
        return row_name(
            self.written, self.where, sided=sided, labeled=labeled, called=self.labels_at
        )

    @property
    def _in_relay(self) -> bool:
        """Whether the row names a part of a relay that `relays=` names, as in `load(module.coil[1])`.

        The messages name such a part as they do for `load(R5.coil)`. A row
        that names the relay alone is not one.
        """
        named = self.part is not None and self.relay is None
        return named and self.device.relay_of(self.part or "") is not None

    @property
    def plain_code(self) -> Code:
        """`code` without its side and the wire numbers."""
        if self.relay is not None:
            return self.relay.code
        if self._in_relay:
            return self.device.part_code(self.part or "")
        rec = self.via_device or self.device
        if self.via is not None:
            spot = self.via.removeprefix(py_name(rec.tag))
            code = Code(rec.code, spot)
            if self.start is not None:
                return Code(Named((rec, self.part, spot), code))
        elif self.bare or self.part is None:
            return self.device.code
        else:
            # A marking in quotes names one terminal. A number can name the place on a strip part.
            text = self.part.startswith('["')
            code = Code(self.device.code, self.part if text else self.device.spot(self.part))
        # A name that the file binds to the part itself stands for the whole.
        if self.part is None or self.doubt is not None:
            return code
        return Code(Named(self.device.named_part(self.part), code))

    def __repr__(self) -> str:
        labels = f"({','.join(self.labels)})" if self.labels else ""
        return f"Element({self.text}{labels})"


@dataclass(eq=False)
class Lines:
    """Several places that a row names in parentheses, one for each line: `(TB1[1], TB1[2])`.

    A place is a core, a separate terminal or a bank. In `power()` a screw of
    a device is a place too. `where` is where the row writes the parentheses.
    `reported` is True when a finding says that the row may not write them
    there, or that one of the items is not a place. `places` then also holds
    the devices among the items.
    """

    places: list[Element]
    where: Where
    reported: bool = False

    def __repr__(self) -> str:
        return f"Lines({', '.join(el.text for el in self.places)})"


@dataclass(eq=False)
class Windows:
    """The sensors that the lines of a row pass through at one place of its `wire()` header.

    `entries` has an entry for each line, as `(CT1, ..., ...)` writes them:
    the window that the line passes through, or None for `...`, where the
    line goes straight on. `bare` is True for a sensor without parentheses.
    It is then the only entry, and every line passes through it. `where` is
    where the row writes the group or the sensor.
    """

    entries: list[Element | None]
    where: Where
    bare: bool = False

    @property
    def sensors(self) -> list[Element]:
        """The windows among the entries."""
        return [el for el in self.entries if el is not None]

    @property
    def code(self) -> Code:
        """The group in the code of a hint, or the one sensor that every line passes through."""
        codes = [Code("...") if el is None else el.words for el in self.entries]
        return codes[0] if self.bare else Code("(", code_list(codes), ")")

    def at(self, line: int) -> Element | None:
        """Return the window that line number *line* of the row passes through, or None."""
        if self.bare:
            return self.entries[0]
        return self.entries[line] if line < len(self.entries) else None

    def __repr__(self) -> str:
        return lines_text(["..." if el is None else el.text for el in self.entries])


@dataclass(eq=False)
class Point(NoTruth):
    """The end of a wire, named by `with wire(...) as NAME`.

    `line` is the position of this name in the `as` target: 0 for `as NAME`,
    and 0, 1, 2 for `as (A, B, C)`. `name` is None when the target was not a
    plain name.
    """

    name: str | None
    wire: WireBlock
    line: int
    where: Where

    @property
    def code(self) -> Code:
        """The point in the code of a hint: the name after `as`."""
        return Code(Named(self, self.name or "NAME"))

    def __repr__(self) -> str:
        return f"Point({self.name})"

    def __invert__(self) -> Point:
        misused_point(self.name or "this point", "named point", "~", self.code)
        return self

    @property
    def nc(self) -> Point:
        """Report `.nc`, because a point is no contact."""
        misused_point(self.name or "this point", "named point", ".nc", self.code)
        return self

    @property
    def no(self) -> Point:
        """Report `.no`, because a point is no contact."""
        misused_point(self.name or "this point", "named point", ".no", self.code)
        return self

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Point:
        name = self.name or "this point"
        misused_point(name, "named point", labels, self.code, color=color, gauge=gauge, kind=kind)
        return self


def misused_point(
    name: str,
    what: str,
    used: tuple[object, ...] | Literal["~", ".nc", ".no"],
    write: Code | Hint,
    *,
    color: object = None,
    gauge: object = None,
    kind: object = None,
) -> None:
    """Report what the row *used* on a rail or a named point: `~`, `.nc`, `.no`, a wire number or a detail.

    *used* is a tuple for a call, with the wire numbers in it.
    *what* says what the thing with the name *name* is. *write* is what the
    hint says to write in its place: its code, when the file has no words
    that can be read, or a hint of its own.
    """
    from ferrule.context import current, receiver, where

    if isinstance(write, Code):
        write = Hint("write ", receiver(write))
    if isinstance(used, str):
        current().report(
            "nc-point",
            site(where(), f"{name} is a {what}, not a contact"),
            hint=Hint(f"remove {'the ~' if used == '~' else used} and ", write),
        )
    elif not used and (color, gauge, kind) != (None, None, None):
        current().misplaced(f"a {what}", where(), color=color, gauge=gauge, kind=kind)
    else:
        current().report(
            "label-point",
            site(where(), f"wire number on a {what}"),
            hint=Hint(write, ', and number the wire where it leaves a part, such as PB1("1")'),
        )


def misplaced_detail(detail: Detail, on: str, at: Where) -> Finding:
    """Return the finding for a *detail* that the call at *at* states on something that takes none.

    It is a warning, because the row connects the same without the detail.
    """
    return finding(
        f"{detail}-place",
        site(at, f"{detail} on {on}", f"{detail}="),
        hint=f"state the {detail} where the wire leaves a contact, such as "
        f'PB1("14", {EXAMPLES[detail]}), or on the supply for its whole circuit',
        level="warning",
    )


@dataclass(eq=False)
class Ground:
    """The earth rail that a row ends on, as in `feed(PE)`. `where` is where the row names it."""

    rail: Rail
    where: Where


@dataclass(eq=False)
class Endpoint:
    """`load(...)`, `sense(...)` or `feed(...)`: where a row ends."""

    verb: Literal["load", "sense", "feed"]
    element: Element | Lines | Ground
    where: Where
    seq: int
    comment: str | None = None


@dataclass(eq=False)
class WireBlock:
    """`with wire(...)`: the devices that current passes through, in order, and its body.

    `points` are the names that `as` gave to the end of the wire. A wire with
    no `as` has none. `chains` has the places in `body` of the rows of each `chain()`.
    """

    header: list[Element | Lines | Windows | Or | And]
    where: Where
    seq: int
    comment: str | None = None
    body: list[PowerBlock | WireBlock | Endpoint] = field(default_factory=list)
    points: tuple[Point, ...] = ()
    chains: list[range] = field(default_factory=list)


@dataclass(eq=False)
class PowerBlock:
    """`with power(...)`: where a circuit starts, and what it feeds.

    `ret` is the point that `ret=` names, the return rail of the rows in the
    block. `ret_at` is where the call writes that point. It is set whenever
    the call gives `ret=`. `ret` is then None if the value is not a point,
    and a finding says so. `chains` has the places in `body` of the rows of each `chain()`.
    """

    sources: list[Rail | Point | Element | Lines]
    where: Where
    seq: int
    comment: str | None = None
    body: list[PowerBlock | WireBlock | Endpoint] = field(default_factory=list)
    ret: Rail | Point | Element | None = None
    ret_at: Where | None = None
    chains: list[range] = field(default_factory=list)

    @property
    def earth_beside(self) -> list[Rail]:
        """The earth rails that stand beside other lines. That is a mistake, and a finding reports it."""
        rails = [s for s in self.sources if not isinstance(s, Point | Element | Lines)]
        earths = [rail for rail in rails if rail.is_earth]
        return earths if len(earths) < len(self.sources) else []


@dataclass(eq=False)
class SheetBlock:
    """`with Sheet(...)`: a drawing sheet and the power blocks on it.

    `title` is None when the title is not text. A `text-value` finding
    reports that. `number` is the number the file gave with `number=`. It
    is None without `number=`. It is None too when the value is not a whole
    number from 2 up, because sheet 1 is the cover. A `sheet-number`
    finding reports that. The build numbers the other sheets in the order
    they ran. `marks` holds the place of each device in `show`, by its tag.
    `pictures` holds the picture files and the layouts of `show=`, in its order.
    """

    title: str | None
    number: int | None
    show: list[Strip | Cable | DeviceRec]
    where: Where
    seq: int
    marks: dict[str, Frame]
    pictures: list[Picture | Layout] = field(default_factory=list)
    body: list[PowerBlock] = field(default_factory=list)


@dataclass(eq=False)
class Switched:
    """An odd return: contacts between a pin and its point, as in `.pin("X2", And(K1.nc, DC_0V))`.

    `items` are the contacts in series from the pin, as a `wire()` header
    holds them. `end` is the point after the last contact.
    """

    items: list[Element | Lines | Or | And]
    end: Rail | Point | Element
    where: Where


@dataclass(eq=False)
class PinDecl:
    """One `.pin(what, point)` entry.

    `what` is the first argument as written. `pins` are the pins it names.
    `function_pins` are the pins it reached through a pin function such as
    Return. A screw label pinned elsewhere overrides those. `target` is None
    when the point given was not a point (a finding says so). It is a
    `Switched` when the point is reached through contacts. `what_at` and
    `target_at` are where the call writes the pins and the point, or None
    when the source can't be read. `details` is what `color=`, `gauge=` and
    `kind=` state.
    """

    device: DeviceRec
    what: str
    pins: tuple[str, ...]
    function_pins: tuple[str, ...]
    target: Rail | Point | Element | Switched | None
    jumpered: bool
    where: Where
    what_at: Where | None = None
    target_at: Where | None = None
    details: Details = NONE_STATED


@dataclass(eq=False)
class SpareDecl:
    """One `.spare(...)` call. `what` is empty when the call named nothing (the whole device).

    `places` maps each pin that a key named to where the call writes that
    key, and to the pin's label as the key writes it, or "" when the key
    names the pin another way, such as by its function. `note` is the text
    of `note=`, or None.
    """

    device: DeviceRec
    what: tuple[str, ...]
    pins: tuple[str, ...]
    where: Where
    places: dict[str, tuple[Where, str]] = field(default_factory=dict)
    note: str | None = None


@dataclass(frozen=True)
class Use:
    """The first use of a device: where, and how (a row's verb, `pin` or `spare`)."""

    at: Where
    how: str


@dataclass
class _Comment:
    text: str
    where: Where
    parent: object


@dataclass
class LeftOut:
    """What the statements that a finding left out name.

    The build can't tell what such a statement meant, so it hides each of
    these from every check that would report it on its own:
    - `pins`, as (device, pin name): the build counts each one as connected
      and fed, so no `unconnected-pin`, `not-fed` or `not-started` names it;
    - `named`: those of `pins` that the statement names itself, by a part or
      a screw. A wire to such a pin lands on the pin that mounting joins to
      it, such as a screw of the socket, so the build hides that one too;
    - `apart`: the pins of two faces that are mounted on each other, when a
      mistake keeps the build from joining them. The build hides the same
      findings about them as about `pins`. But such a pin does not show that
      its device is wired. So the other contacts of a device that nothing
      wires keep their `unconnected-pin`;
    - `devices`: each counts as used and as mounted, so no `device-unused`,
      `contacts-unused` or `untagged` names it;
    - `points`: each counts as used, and the build counts its wire's end as
      connected, so no `unused-point` or `unconnected-pin` names it.
    """

    pins: list[tuple[DeviceRec, str]] = field(default_factory=list)
    named: list[tuple[DeviceRec, str]] = field(default_factory=list)
    apart: list[tuple[DeviceRec, str]] = field(default_factory=list)
    devices: list[DeviceRec] = field(default_factory=list)
    points: list[Point] = field(default_factory=list)


class RecordedProject:
    """Everything that recording a drawing file produced, in source order.

    `file` is the path of the drawing file that `record()` ran, or None.
    `name` comes from the drawing file's `Project(...)` declaration. Without
    one, it is the file's stem. `declared_at` is the line of that
    declaration, or None. `projects` lists each such declaration.
    `title_block` holds the title-block data that the declaration states.
    `findings` lists the mistakes found while recording. `covered` lists the
    pins, as (device, pin name), of a part that a row named in a way that a
    finding reports, so the build does not report them as unconnected too.
    `named` lists the devices whose parts a row names as a family with no
    index, such as `M1.aux`. The row connects none of them, and the build
    counts each one as used, so it reports no device as unused for it.
    `left_out` holds what a statement that a finding left out names
    (`cover()`). The build hides each of these pins, devices and points from
    every check that would report it alone, until the finding is fixed.
    `mounts` lists each device that a `.mount()` call mounts, in the order
    of the calls (`ferrule.mount.Request`).
    The attributes that start with an underscore hold recording state and
    mean nothing afterwards.
    """

    def __init__(self, name: str, file: str | None = None) -> None:
        self.name = name
        self.file = file
        self.declared_at: Where | None = None
        self.projects: list[Project] = []
        self.title_block = TitleBlock()
        self.locations: list[Location] = []
        self.rails: list[Rail] = []
        self.devices: list[DeviceRec] = []
        self.strips: list[Strip] = []
        self.cables: list[Cable] = []
        self.sheets: list[SheetBlock] = []
        self.pin_decls: list[PinDecl] = []
        self.spare_decls: list[SpareDecl] = []
        self.points: list[Point] = []
        self.findings: list[Finding] = []
        self.covered: list[tuple[DeviceRec, str]] = []
        # Each contact with two sides that a row names without a side, as (id(device), part).
        # The row can mean either one, so no check compares the rows on it.
        self.sideless: set[tuple[int, str | None]] = set()
        self.named: list[DeviceRec] = []
        self.left_out = LeftOut()
        self.mounts: list[Request] = []
        self._stack: list[SheetBlock | PowerBlock | WireBlock] = []
        self._blocks: list[PowerBlock | WireBlock] = []
        self._called: list[Any] = []
        self._families: list[tuple[Any, int, Where]] = []
        self._hints: list[tuple[Finding, Callable[[], Words], Callable[[], bool]]] = []
        # The names that each file of the drawing binds once it has run, by `file_key`.
        self._names: dict[str, Names] = {}
        self._tried: set[PowerBlock | WireBlock] = set()
        self._locations: list[Location] = []
        self._comment: _Comment | None = None
        self._seq = 0
        self._sources: dict[str, str] = {}
        self._with_items: dict[str, Any] = {}
        # Each pin name with a colon, the place that declares it, and the device when that
        # place is the device's declaration (`report_colon_pins`).
        self._colon_pins: list[tuple[Where, str, DeviceRec | None]] = []
        # Each class and the name of a part that its `part-name` finding covers.
        self._part_names: set[tuple[type, str]] = set()
        # Each device of a class with `labels`: the class that writes `labels`, the device,
        # its pins by their names in the type, and the keys that name none of them
        # (`device.report_labels`).
        self._labels: list[tuple[type, DeviceRec, tuple[str, ...], tuple[str, ...]]] = []
        # Each device that a `.mount()` call names, by the id of its record, and the number
        # of calls so far. `_clashes` holds the `label-clash` and `pin-clash` findings of the
        # latest naming of the blocks' parts, which `finish()` reports. `_used` holds the first
        # use of each device, by the id of its record (`use`).
        self._mounted: dict[int, Any] = {}
        self._mount_calls = 0
        self._clashes: list[Finding] = []
        self._used: dict[int, Use] = {}
        # The findings that may explain a statement that `refuse()` left out, which
        # `finish()` adds when no other finding is the same.
        self._related: list[Finding] = []
        # The mistakes in part classes, by declaration, which `finish()` reports (`report_part`).
        self._part_mistakes: dict[tuple[object, ...], PartError] = {}
        # The blocks that record nothing, because a finding reports a mistake in their
        # header, or in the header of a block around them (`grammar._Block`).
        self._spoiled: set[PowerBlock | WireBlock] = set()
        # Each place where the file asks whether something that a row takes is true.
        self._asked: dict[Where, Asked] = {}

    def names(self, file: str) -> Names:
        """Return the names that *file* binds, for the code in a hint.

        A file that is no part of the drawing, such as the lock, has the names of
        the drawing file. So does every file of a project that `record()` did not run.
        """
        found = self._names.get(file_key(file))
        if found is None and self.file is not None:
            found = self._names.get(file_key(self.file))
        return found or Names()

    def lost_in(self, at: Where | None) -> bool:
        """Say whether a finding covers an `and`, an `or` or a `not` at a place inside *at*."""
        return at is not None and any(
            one.ops and not one.test and at.holds(one.at) for one in self._asked.values()
        )

    def refuse(self, err: RecordError) -> None:
        """Report *err*, the mistake that stops the recorder from recording a statement.

        The caller leaves the statement out. This is the one way that a
        `RecordError` becomes a finding.
        """
        self.findings.append(err.finding)
        self._related += err.related

    def cover(
        self,
        pins: Sequence[tuple[DeviceRec, str]] = (),
        devices: Sequence[DeviceRec] = (),
        points: Sequence[Point] = (),
        named: Sequence[tuple[DeviceRec, str]] = (),
    ) -> None:
        """Add what a statement that a finding left out names to `left_out`.

        The build can't tell what the statement meant, so no check reports
        these pins, devices or points on their own (`LeftOut`).
        """
        self.left_out.pins += [*pins, *named]
        self.left_out.named += named
        self.left_out.devices += devices
        self.left_out.points += points

    def use(self, rec: DeviceRec, at: Where, how: str) -> None:
        """Record a use of *rec* at *at*, by a row of the verb *how*, `.pin()` or `.spare()`.

        The first use settles the device's assembly, so a later `.mount()`
        that puts a plug into a socket of the device is `mount-late`.
        """
        self._used.setdefault(id(rec), Use(at, how))

    def device(self, tag: str) -> DeviceRec:
        """Return the first device declared with *tag*."""
        for rec in self.devices:
            if rec.tag == tag:
                return rec
        raise KeyError(tag)

    def report(
        self,
        code: str,
        *sites: Frame | Where,
        hint: Words,
        problem: str = "",
        level: Level = "error",
    ) -> Finding:
        """Add a finding with *code* at *sites*, and return it.

        A bare Where is a site with an unlabeled caret.
        """
        found = finding(code, *sites, hint=hint, problem=problem, level=level)
        self.findings.append(found)
        return found

    def report_part(self, err: PartError) -> None:
        """Add *err* to the mistakes that `finish()` reports, one for each declaration and code.

        Two devices of one class can have different pins, and then the same
        mistake has two texts. The one that sorts first stays, so the order of
        the devices decides neither the text nor the number of findings.
        """
        assert err.where is not None
        key = (err.code, *(err.key or (err.where, err.label)))
        kept = self._part_mistakes.get(key)
        if kept is None or (str(err), str(err.where)) < (str(kept), str(kept.where)):
            self._part_mistakes[key] = err

    def report_parts(self) -> None:
        """Report each mistake that `report_part()` collected."""
        for err in self._part_mistakes.values():
            assert err.where is not None
            frame = Frame(err.where, err.label, err.token)
            self.report(err.code, frame, hint=err.hint, level=err.level)
        self._part_mistakes = {}

    def report_colon(
        self,
        name: str,
        at: Where,
        token: str,
        example: str | Code,
        *,
        label: str = "",
        hint: str = "",
    ) -> None:
        """Add a `name-colon` warning when *name* has a colon (`colon_finding()`)."""
        found = colon_finding(name, at, token, example, label=label, hint=hint)
        if found is not None:
            self.findings.append(found)

    def report_colon_pins(self) -> None:
        """Add a `name-colon` warning for each pin name with a colon, once for each place that declares it.

        The project calls it once the file has run, when each block has its
        host. A class body declares the pin for every device of the type, so
        its warning names no tag. A device's declaration names the tag that
        the wire list prints, such as the host's tag for a block on a host.
        """
        seen: set[tuple[Where, str]] = set()
        for place, name, rec in self._colon_pins:
            if (place, name) in seen:
                continue
            seen.add((place, name))
            tag = "<tag>" if rec is None else rec.pin_id(name).tag
            fixed = name.replace(":", "")
            first, _, last = name.rpartition(":")
            each = " on each device of the type" if rec is None else ""
            self.report_colon(
                name,
                place,
                json.dumps(name, ensure_ascii=False),
                json.dumps(fixed, ensure_ascii=False),
                label=f"the lock and the wire list print this pin as {tag}:{name}{each}",
                hint=f'name the pin without a colon, such as "{fixed}". {tag}:{name} reads like '
                f"the pin {last} of {tag}:{first}",
            )
        self._colon_pins = []

    def report_named(
        self,
        code: str,
        *sites: Frame | Where,
        hint: Callable[[], Words],
        problem: str = "",
        level: Level = "error",
        explained: Callable[[], bool] = lambda: False,
    ) -> None:
        """Add a finding whose hint names a part as rows name it once the file has run.

        A declaration after the row can fit the device to a host, and that
        changes the name. So `finish()` asks *hint* again. It also asks
        *explained*, and takes the finding away when another finding, such
        as one about a later `.mount()`, explains the mistake.
        """
        found = finding(code, *sites, hint=hint(), problem=problem, level=level)
        self.findings.append(found)
        self._hints.append((found, hint, explained))

    def text(self, value: object, at: Where, *, example: str, token: str = "") -> str | None:
        """Return *value* when it is text, or None when it is None or not text.

        A value that is not text is a `text-value` finding at *at*, with the
        caret under *token*. *example* is the hint's example of the value
        written as text, such as `Sheet("PLC")`. A `StandIn` gives None
        with no finding, because a finding reports it already.
        """
        if value is None or isinstance(value, str):
            return value
        if isinstance(value, StandIn):
            return None
        self.report(
            "text-value",
            site(at, f"{shown(value)} is not text", token),
            hint=f"write the text in quotes, such as {example}",
        )
        return None

    def details(self, color: object, gauge: object, kind: object, at: Where) -> Details:
        """Return what `color=`, `gauge=` and `kind=` of the call at *at* state of its wires."""
        return Details(self._colors(color, at), self._gauge(gauge, at), self._wire_kind(kind, at))

    def misplaced(self, on: str, at: Where, **stated: object) -> None:
        """Report each detail of *stated* that the call at *at* states *on* something that takes none."""
        self.findings += [
            misplaced_detail(detail, on, at)
            for detail in EXAMPLES
            if stated.get(detail) is not None
        ]

    def _gauge(self, value: object, at: Where) -> LineValues | None:
        """Return the size that the `gauge=` of the call at *at* states, or None when it states none.

        A value that is no wire size is a `gauge-unknown` error that lists
        the sizes. It is an error because ferrule can't check that a fuse or
        a breaker protects the wire.
        """
        if value is None or isinstance(value, StandIn):
            return None
        read = read_gauge(value) if isinstance(value, str) else None
        if read is None:
            self.report(
                "gauge-unknown",
                site(at, f"{shown(value)} is not a wire size", "gauge="),
                hint=gauge_hint(),
            )
        return LineValues((read,), value, at) if isinstance(value, str) else None

    def _wire_kind(self, value: object, at: Where) -> LineValues | None:
        """Return the kind that the `kind=` of the call at *at* states, or None when it states none.

        A kind that is not text, or that is blank, is a `text-value` warning.
        """
        if value is None or isinstance(value, StandIn):
            return None
        read = read_kind(value) if isinstance(value, str) else None
        if read is not None and isinstance(value, str):
            return LineValues((read,), value, at)
        self.report(
            "text-value",
            site(
                at,
                "the kind is blank" if isinstance(value, str) else f"{shown(value)} is not text",
                "kind=",
            ),
            hint=f"write the kind of wire in quotes, such as {EXAMPLES['kind']}, or remove kind=",
            level="warning",
        )
        return None

    def _colors(self, value: object, at: Where) -> LineValues | None:
        """Return the colors that the `color=` of the call at *at* states, or None when it states none.

        The text has one color, or one for each line, separated by commas.
        Text that is no color is a `color-unknown` warning with the nearest
        colors.
        """
        if value is None or isinstance(value, StandIn):
            return None
        if not isinstance(value, str):
            self.report(
                "text-value",
                site(at, f"{shown(value)} is not a color", "color="),
                hint='write the color in quotes, such as color="VIO"',
                level="warning",
            )
            return None
        read = read_colors(value)
        texts = value.split(",")
        for i, color in enumerate(read):
            if isinstance(color, NoColor):
                # The hint repeats the colors of the other lines, so that it can be pasted.
                each = [",".join([*texts[:i], near, *texts[i + 1 :]]) for near in color.near]
                hint = color.hint("color=", each)
                if color.text.lower() == "none":
                    hint = 'remove color=, because "none" works only in ferrule.toml'
                self.report(
                    "color-unknown",
                    site(at, color.problem, "color="),
                    hint=hint,
                    level="warning",
                )
        return LineValues(tuple(c if isinstance(c, Color) else None for c in read), value, at)

    def note(self, value: object, at: Where) -> str | None:
        """Return the `note=` of a `.spare()` call at *at* on one line, or None when it states none.

        A note that is not text, or that is empty, is a `text-value`
        finding, and the call then has no note.
        """
        text = self.text(value, at, example='note="cut"', token="note=")
        if text is None:
            return None
        line = " ".join(text.split())
        if line:
            return line
        self.report(
            "text-value",
            site(at, "the note is empty", "note="),
            hint='write what to do with the conductor, such as note="cut", or remove note=',
        )
        return None

    def stated_name(self, value: object, at: Where, *, example: str) -> str:
        """Return *value* when it is a name in text, or a stand-in in angle brackets.

        A name that is not text is a `text-value` finding at *at*. The
        stand-in is the value as a message shows it, such as `<5>`, as a rail
        with a wrong name gets (`rail-name`). The build goes on with it, so
        every name in the built project is text. *example* is the hint's
        example, such as `Location("Main")`. A `StandIn` gets `<?>` with no
        finding, because a finding reports it already.
        """
        if isinstance(value, str):
            return value
        if isinstance(value, StandIn):
            return "<?>"
        self.report(
            "text-value",
            site(at, f"{shown(value)} is not a name"),
            hint=f"write the name in quotes, such as {example}",
        )
        return f"<{shown(value)}>"

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def __repr__(self) -> str:
        return f"RecordedProject({self.name!r})"
