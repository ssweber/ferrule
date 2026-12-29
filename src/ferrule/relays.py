"""The names of the relays in a relay module: `relays="R5..R8"`.

    module = RS4N_DE("R5-8", relays="R5..R8")
    R5, R6, R7, R8 = module.relays

    with wire(PLC1.y[1]): load(R5)
    with wire(R5, OL1.trip.nc): load(C1)

A module holds several relays and has one tag. `relays=` gives each relay a
name of its own, in the order of the module. A row then writes a relay as it
writes one with a tag of its own: `load(R5)` is the coil, `wire(R5)` the NO
contact and `R5.nc` the NC one. The page prints the name at both.

The module stays one part, and its screws keep its tag: the wire list prints
`R5-8:5`. Its pins are declared on it, `module.pin("1..4", DC_0V)`. The names
that rows use without `relays=`, such as `module.coil[1]`, mean the same parts.

A type gets the option with one field:

    @dataclass(kw_only=True)
    class TwoRelays(Device):
        relays: RelayOption = RelayOption(None)
        moves = {"coil[1]": ("ch[1]",), "coil[2]": ("ch[2]",)}

Each coil that moves other parts is a relay. `moves` says which contacts it
has. A module whose relays plug into sockets writes no `moves`, because each
relay moves its own contacts.
"""

from __future__ import annotations

import functools
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import Any, ClassVar, SupportsIndex, overload

from ferrule.context import current, where
from ferrule.details import NONE_STATED, Details
from ferrule.device import (
    ContactRef,
    Device,
    PartOption,
    Ref,
    _and,
    _marks,
    leave_out,
    no_hint,
    relay_part,
    spoiled,
    stands_in,
)
from ferrule.findings import STAND_IN, PartError, UnknownName, site
from ferrule.hints import Code, Hint, Named, Words, is_name, py_name, spread
from ferrule.markings import Places
from ferrule.mount import Mounting, pair
from ferrule.names import unpacking
from ferrule.project import (
    ContactSide,
    DeviceRec,
    RecordedProject,
    Relay,
    RelaysRead,
    SideWord,
    family_of,
)
from ferrule.quantities import Wrong, shown

# What a file that writes its own type of relay module imports from this module.
__all__ = ["RelayOption"]

# A run of names, such as "R5..R8", "R5..8" or "1CR5..1CR8".
_RUN = re.compile(r"(.*?)(\d+)\.\.(.*?)(\d+)")
_BETWEEN = re.compile(r"[\s,;]+")
# The most names that one run writes out. No module holds as many relays, and a slip of the
# keyboard such as "R1..R99999999" would fill the memory before the count is compared.
_MOST = 1000


class RelayOption(PartOption[str | None]):
    """The option of a type that names the relays of a module, such as `relays="R5..R8"`.

    It builds no part. On a device, `module.relays` is a tuple with a
    reference to each relay, in the order of the module. The field is called
    `relays` in every type, because the hints write `module.relays`.
    """

    builds: ClassVar[bool] = False

    def __set_name__(self, owner: type, name: str) -> None:
        if name != "relays":
            # Python 3.11 turns an error that this method raises into a RuntimeError. The class
            # statement raises this one (`Device.__init_subclass__`).
            err = PartError(
                f"{owner.__name__}.{name}",
                f"a RelayOption can't be called {name}",
                "call the RelayOption relays",
                name=name,
            )
            self.mistakes = (err,)
        super().__set_name__(owner, name)

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> str | None: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> tuple[RelayRef, ...]: ...
    # A `PartOption` gives one reference, and a module has several relays.
    def __get__(  # ty: ignore[incompatible-method-override]
        self, obj: object | None, owner: type | None = None
    ) -> Any:
        return _relays_of(obj) if isinstance(obj, Device) else super().__get__(obj, owner)

    def __set__(self, obj: object, value: str | None) -> None:
        rec = vars(obj).get("_rec")
        if rec is None:
            super().__set__(obj, value)
        else:
            _report_set(rec, value)


class RelayRef(Ref):
    """One relay of a module, as a row writes it: the R5 of `R5, R6, R7, R8 = module.relays`.

    A row reads it as it reads a relay with a tag of its own. It means the
    coil in `load()`. In `wire()` and `power()` it means the only NO
    contact, or with `.nc` the only NC one, and `R5.no` a side of the only
    changeover contact. In `feed()` it means no part, so
    the row writes `R5.ch`. `R5.coil` and `R5.ch` name the parts of the
    relay, and `R5.ch[2]` the second contact of a relay that has several.

    The relay keeps a reference to each of its parts (`Relay.refs`). So a
    row means the same relay when a later `.mount()` takes it off the
    module, or gives it another place there.
    """

    __slots__ = ("relay",)

    relay: Relay

    def __init__(
        self,
        device: Device | Places,
        relay: Relay,
        labels: tuple[str, ...] = (),
        side: SideWord | None = None,
        details: Details = NONE_STATED,
    ) -> None:
        super().__init__(device, None, labels, side, details=details)
        self.relay = relay

    def __call__(
        self,
        *labels: str | int,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
    ) -> RelayRef:
        """Label the wire that leaves the relay's contact: `R5("17")`, or `R5("17", color="VIO")`."""
        numbers, stated = _marks(self, labels, color, gauge, kind)
        copy = RelayRef(self.device, self.relay, numbers, self._side, stated)
        return self._of(copy, called=True)

    def _with(self, side: SideWord) -> RelayRef:
        return self._of(RelayRef(self.device, self.relay, self.labels, side, self.details))

    def _meant(self) -> Sequence[ContactSide]:
        return self.relay.contacts()

    def _no_side(self) -> Ref:
        return self._part("no")

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_") or name in (*Ref.__slots__, "relay"):
            raise AttributeError(name)
        if name in ("pin", "spare", "mount"):
            return functools.partial(self._for_module, name)
        return self._part(name)

    def _for_module(self, name: str, *args: Any, **keywords: Any) -> Ref:
        """Report `R5.pin(...)`, `R5.spare(...)` or `R5.mount(...)`, and leave out what it names."""
        found = self._part(name)
        points = [point for arg in args if isinstance(arg, dict) for point in arg.values()]
        leave_out(current(), [*args, *points, *keywords.values()])
        return found

    @stands_in
    def _part(self, name: str) -> Ref:
        """Return the part that `R5.ch` names, or raise UnknownName."""
        relay, rec, parts = self.relay, self.device._rec, self.relay.parts
        if self._side and name in map(family_of, parts):
            raise UnknownName(
                "unknown-part",
                where(),
                f"{self.text} has no part {name!r}",
                self._moved_hint(relay.code, name, relay.contacts(name)),
                token=name,
            )
        same = [ref for ref in relay.refs if (ref.part or "").split("[")[0] == name]
        one = same[0] if len(same) == 1 else None
        if relay.contacts(name):
            part = None if one is None else one.part
            found = ContactRef(
                self.device, name, part, self.labels, self._side, details=self.details, relay=relay
            )
            return found if one is None else one._of(found)
        if one is not None:
            return one._of(
                Ref(self.device, one.part, self.labels, self._side, details=self.details)
            )
        if not parts:
            # A later line took the relay off the module, as a second `.mount()` of it does.
            # With this note, `report_relays()` is sure to have a finding for it.
            rec.reads.append(RelaysRead(where(), len(rec.coils), explained=rec.mount_lost))
            return STAND_IN  # ty: ignore[invalid-explicit-return]
        if name == "no" and not self._side:
            raise UnknownName(
                "unknown-part",
                where(),
                f"{relay.name} has no part {name!r}",
                no_hint(self, relay.contacts(None), relay.name, relay_part(relay, "wire", False)),
                token=name,
            )
        if name in ("pin", "spare", "mount"):
            keys = ", ".join(json.dumps(part) for part in parts)
            owner, coil = rec.names.get(parts[0], (rec, parts[0]))
            screw = json.dumps(owner.number(owner.parts[coil].pins[0]))
            args = {"pin": f"{screw}, point", "spare": keys, "mount": "..."}[name]
            raise UnknownName(
                "unknown-part",
                where(),
                f"{relay.name} is a relay of {rec.tag}, and .{name}() is for the module",
                Hint("write ", Code(rec.code, f".{name}({args})")),
                token=name,
            )
        raise UnknownName(
            "unknown-part",
            where(),
            f"{relay.name} has no part {name!r}",
            Hint("use ", spread([rec.part_code(part) for part in parts], last=" or ")),
            token=name,
        )

    @stands_in
    def __getitem__(self, index: object) -> Ref:
        """Report `unknown-part`, because the module has the screws of its relays: `module["13"]`."""
        rec, screw = self.device._rec, str(index)
        if screw not in rec.pins:
            raise UnknownName(
                "unknown-part", where(), f"{self.text} takes no index", Hint("write ", self.code)
            )
        raise UnknownName(
            "unknown-part",
            where(),
            f"{screw} is a screw of the module {rec.tag}",
            Hint("write ", Code(rec.code, f"[{json.dumps(screw)}]")),
        )

    @property
    def plain_text(self) -> str:
        return self.relay.text

    @property
    def plain_code(self) -> Code:
        return self.relay.code


class _Relays(tuple[Any, ...]):
    """What `module.relays` returns: a reference to each relay, or stand-ins.

    `module` is the record of the module when the items are its relays, and
    None when they are stand-ins.

    A statement can ask for another number of relays than the module has, as
    in `R5, R6, R7 = module.relays` or `module.relays[4]`. The record then
    notes it (`RelaysRead`), and Python raises no error. Each relay that
    isn't there is a stand-in.
    """

    module: DeviceRec | None

    def __new__(cls, items: Iterable[Any], module: DeviceRec | None = None) -> _Relays:
        found = super().__new__(cls, items)
        found.module = module
        return found

    def __iter__(self) -> Iterator[Any]:
        found = list(super().__iter__())
        asked = unpacking(sys._getframe(1))
        if asked is None:
            return iter(found)
        count, star = asked
        if len(found) == count or (star and len(found) > count):
            return iter(found)
        self._note(f"{_counted(count, 'name')} for {_counted(len(found), 'relay')}")
        return iter([*found, *[STAND_IN] * count][:count])

    def __getitem__(self, index: SupportsIndex | slice) -> Any:
        try:
            found = super().__getitem__(index)
        except (IndexError, TypeError):
            last = len(self) - 1
            self._note(
                f"relays takes a position from 0 to {last}"
                if self
                else "no relay is at that position"
            )
            return STAND_IN
        return _Relays(found, self.module) if isinstance(index, slice) else found

    def _note(self, asked: str) -> None:
        if self.module is not None:
            self.module.reads.append(RelaysRead(where(), len(self.module.coils), asked))


def _counted(count: int, what: str) -> str:
    """Return *count* things in words: "no relays", "1 relay" or "4 relays"."""
    return f"{count or 'no'} {what}{'' if count == 1 else 's'}"


def _relays_of(device: Device) -> _Relays:
    """Return a reference to each relay of *device*, for `module.relays`.

    The items are stand-ins when the module doesn't have the relays that
    `relays=` names at this line. This only notes the line, because a later
    `.mount()` can add a relay. `report_relays()` decides once the file has
    run. There are at least as many items as the module has relays, so
    `list(module.relays)` unpacks too.
    """
    if spoiled(device):
        # The finding that leaves the module out covers its relays. Only `relays=` counts them.
        names = relay_names(device.option("relays"))
        return _Relays([STAND_IN] * (0 if isinstance(names, Wrong) else len(names)))
    rec = device.__dict__.get("_rec")
    if rec is None:
        raise AttributeError("relays")
    names, had = len(rec.relays), len(rec.coils)
    if names and names == had:
        for relay in rec.relays:
            relay.refs = relay.refs or tuple(Ref(device, part) for part in relay.parts)
        return _Relays((RelayRef(device, relay) for relay in rec.relays), rec)
    rec.reads.append(RelaysRead(where(), had, explained=rec.mount_lost))
    return _Relays([STAND_IN] * max(had + len(_tagged(rec)), names))


# ── whether the relays have their names ─────────────────────────────────


def _named(project: RecordedProject, rec: DeviceRec, mounting: Mounting) -> bool:
    """Say whether each relay of *rec* has its name, and each line that reads them got them all.

    When this is False, a finding says why. It is one that is there already,
    or this reports it. Rows with a stand-in then name less than the drawing
    says, so this hides the module from the checks (`LeftOut`).
    """
    if rec.relays and len(rec.relays) == len(rec.coils) and not rec.reads:
        return True
    # A `.mount()` with a mistake explains only the lines after it. The mistake can be a relay
    # that an earlier line read from this module, and then no other finding says what is wrong.
    read = next((read for read in rec.reads if not read.explained), None)
    # The build pairs the same calls, and it reports each device that `pair()` drops.
    dropped = any(
        mounting.is_dropped(call.device) and rec in (call.receiver, call.on, call.device)
        for call in project.mounts
    )
    if rec.unnamed is None and not dropped and (read is not None or not rec.mount_lost):
        _report_names(project, rec, read)
    if rec.reads:
        held = [rec, *rec.mounted]
        project.cover([(each, pin) for each in held for pin in each.pins], held)
    return False


def _tagged(rec: DeviceRec) -> list[DeviceRec]:
    """Return the relays in the sockets of *rec* that have tags of their own."""
    return [device for device in rec.mounted if device.tagged and device.coils]


def _report_names(project: RecordedProject, rec: DeviceRec, read: RelaysRead | None) -> None:
    """Report the first of these that is so on the module *rec*:

    - its relays have tags;
    - it has too few relays, now or at the line of *read*;
    - the names don't match the relays, in `relays=` or at the line of *read*.
    """
    names, count, tagged = len(rec.relays), len(rec.coils), _tagged(rec)
    had = count if read is None else read.had
    free = any(not face.plug and rec.partner(name) is None for name, face in rec.attach.items())
    label = f"{_counted(names, 'name')}, and {rec.tag} has {_counted(count, 'relay')}"
    at = site(rec.where, label, _TOKEN if names else "")
    hint: Words
    if tagged:
        relay, held = tagged[0], _and([each.tag for each in tagged])
        at = at if read is None else site(read.at, token="relays")
        at = replace(at, label=f"{rec.tag} holds {held}, and a tag is a name already")
        out: list[str | Code] = ["leave "]
        out += [_TOKEN] if names else []
        out += [" and "] if names and rec.reads else []
        out += [Code(rec.code, _READ)] if rec.reads else []
        out += [" out"]
        hint = Hint(
            "write each of these relays in the rows by the name of its own declaration, such as ",
            # The tag is the name here, also when the file binds that name to a stand-in, as in
            # `K1, K2 = module.relays`.
            Code(Named(relay, Code(_bound(relay.tag))), f" = {relay.type}({_quoted(relay.tag)})"),
            ". Then ",
            *([f"name only the other relays in {_TOKEN}"] if count else out),
        )
    elif had < max(names, 1) and (free or had < count or not had):
        hint = f"mount the relays on {rec.tag} with .mount()"
        if not free and not count:
            hint = f"say in the moves of {rec.type} which contacts each coil moves"
        elif read is not None:
            hint += " above this line"
        if read is not None:
            at = site(read.at, f"{rec.tag} has {_counted(had, 'relay')} here", "relays")
        if not names:
            hint += f", and name the relays in the declaration with {_TOKEN}"
    elif read is None or names != count:
        first = [relay.name for relay in rec.relays] or ([rec.tag] if "-" in rec.tag else [])
        text = _written(_usual(first, count))
        line = Code(text) if names else _declaration(rec, text)
        hint = Hint("name each relay once, in the order of the module, such as ", line)
    else:
        bound = [_bound(relay.name) for relay in rec.relays]
        to = f"({bound[0]},)" if count == 1 else ", ".join(bound)
        at = site(read.at, read.asked)
        hint = Hint("write a name for each relay, such as ", Code(f"{to} = ", rec.code, _READ))
    project.report("option-value", at, hint=hint)


def _bound(name: str) -> str:
    """Return *name* as a drawing file can bind it: `K1`, or `_1CR5` for 1CR5."""
    text = py_name(name)
    return text if is_name(text) else f"_{text}"


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _declaration(rec: DeviceRec, names: str) -> Code:
    """Return the declaration of *rec* with *names*, the option as `_written` writes it."""
    return Code(f"{rec.type}({_quoted(rec.tag)}, {names})")


# ── the option ──────────────────────────────────────────────────────────


def read_relays(project: RecordedProject, rec: DeviceRec, given: object) -> tuple[Relay, ...]:
    """Return the relays that *given*, the `relays=` of the module *rec*, names, or none for None.

    Names that can't be read are an `option-value` finding. The module then
    stays on the drawing, and its relays have no names.
    """
    if given is None:
        return ()
    names = relay_names(given)
    if isinstance(names, Wrong):
        label = site(rec.where, names.message, names.token)
        rec.unnamed = project.report("option-value", label, hint=names.hint)
        return ()
    fixed = _written(name.replace(":", "") for name in names)
    # One finding is enough, because its hint writes every name without a colon.
    for name in [name for name in names if ":" in name][:1]:
        project.report_colon(name, rec.where, _TOKEN, fixed)
    return tuple(Relay(rec, name, place) for place, name in enumerate(names))


def _report_set(rec: DeviceRec, given: object) -> None:
    """Report `module.relays = "R5..R8"`, which comes after the declaration of the module *rec*.

    The module keeps what its declaration says, as it does for every other
    option. A row can't use the names when the declaration gives none.
    """
    names = relay_names(given)
    usual = _usual([rec.tag] if "-" in rec.tag else [], len(rec.coils) or len(rec.relays) or 1)
    text = _written(usual if isinstance(names, Wrong) else [str(given)])
    found = current().report(
        "option-value",
        site(where(), f"{rec.tag} is declared already, so this names no relay", "relays"),
        site(rec.where),
        hint=Hint("name the relays in the declaration, such as ", _declaration(rec, text)),
    )
    if not rec.relays and rec.unnamed is None:
        rec.unnamed = found


def relay_names(given: object) -> tuple[str, ...] | Wrong:
    """Return the names that *given* lists: a run such as "R5..R8", or names with spaces between them.

    A run counts up, and each name of it has the text before the number and
    as many digits as the first one, so "R08..R10" is R08, R09 and R10.
    """
    if not isinstance(given, str):
        names = list(given) if isinstance(given, list | tuple) else []
        texts = names if names and all(isinstance(n, str) for n in names) else ["R5..R8"]
        such = "" if texts is names else "such as "
        return Wrong(
            f"{shown(given)} is not text",
            f"write the names in one text, {such}{_written(texts)}",
            _TOKEN,
        )
    words = given.split()
    if not words:
        return Wrong("it names no relay", f"name each relay, such as {_EXAMPLE}", _TOKEN)
    if any(_BETWEEN.search(word) for word in words):
        names = [word for word in _BETWEEN.split(given) if word]
        return Wrong(
            "a mark between the names",
            f"write only spaces between them: {_written(names)}",
            _TOKEN,
        )
    names = []
    for word in words:
        if ".." not in word:
            names.append(word)
            continue
        run = _RUN.fullmatch(word)
        if run is None or run[3] not in ("", run[1]):
            return Wrong(
                f"{shown(word)} is not a run of names",
                f"write a run as {_EXAMPLE}, or list the names with spaces between them",
                _TOKEN,
            )
        first, last = int(run[2]), int(run[4])
        if last < first:
            up = f"{run[1]}{run[4]}..{run[1]}{run[2]}"
            return Wrong(
                f"{word} counts down",
                f"write the run upward, {_written([up])}, or list the names in the order of the "
                "module with spaces between them",
                _TOKEN,
            )
        if (count := last - first + 1) > _MOST:
            return Wrong(
                f"{word} is {count} names",
                f"name each relay of the module once, such as {_EXAMPLE}",
                _TOKEN,
            )
        names += [f"{run[1]}{str(n).zfill(len(run[2]))}" for n in range(first, last + 1)]
    twice = [name for name, times in Counter(names).items() if times > 1]
    if twice:
        return Wrong(f"it names {_and(twice)} twice", "give each relay a name of its own", _TOKEN)
    if len(words) > 1 and any(".." in word for word in words):
        return Wrong(
            "a run and other names in one text",
            f"write the run out: {_written(names)}",
            _TOKEN,
        )
    return tuple(names)


def _written(names: Iterable[str]) -> str:
    """Return the option as the declaration writes it: `relays="R5 R6"`."""
    return f"{_TOKEN}{_quoted(' '.join(names))}"


_TOKEN = "relays="
_READ = ".relays"
_EXAMPLE = _written(["R5..R8"])


def _usual(names: Sequence[str], count: int) -> list[str]:
    """Return the text that names *count* relays from the first of *names* on, for an example.

    It is a run, or one name for one relay. With no name that ends in a
    number, it starts at R1.
    """
    # "R5-R8" and "R5-8" are a run that somebody wrote with a hyphen, so it starts at R5.
    start = re.match(r"(.*?\D)(\d+)(?:-.*)?$", names[0]) if names else None
    prefix, first = (start[1], start[2]) if start else ("R", "1")
    last = str(int(first) + count - 1).zfill(len(first))
    return [f"{prefix}{first}" + (f"..{prefix}{last}" if count > 1 else "")]


# ── once the file has run ───────────────────────────────────────────────


def report_relays(project: RecordedProject) -> None:
    """Report each module whose relays don't have their names, and each name that is taken.

    The recorder calls it once the file has run. A `.mount()` can add a
    relay to a module after its declaration, and a later device can have the
    tag.
    """
    modules = [rec for rec in project.devices if rec.relays or rec.reads]
    if not modules:
        return
    mounting = pair(project.mounts)
    places = [*project.strips, *project.cables]
    others = [rec for rec in project.devices if rec.tagged]
    others += [place._rec for place in places if "_rec" in vars(place)]
    # Names that are one too many, or that belong to no relay, clash with nothing.
    modules = [rec for rec in modules if _named(project, rec, mounting)]
    for at, rec in enumerate(modules):
        names = [relay.name for relay in rec.relays]
        for other in others:
            if other.tag not in names:
                continue
            if other is rec:
                # The only relay of a module can have the tag of the module. Both are one thing.
                if len(names) == 1:
                    continue
                project.report(
                    "duplicate-tag",
                    site(rec.where, f"{rec.tag} is the tag of the module too", _TOKEN),
                    hint="give the module a tag that names all of its relays, such as "
                    f'"{names[0]}-{names[-1]}"',
                )
                continue
            project.report(
                "duplicate-tag",
                site(rec.where, token=_TOKEN),
                site(other.where, token=f'"{other.tag}"'),
                problem=f"{other.tag} names a relay of {rec.tag} and another device.",
                hint="give the relay or the device another name, because the pages print both",
            )
        for other in modules[:at]:
            shared = [relay.name for relay in other.relays if relay.name in names]
            if shared:
                project.report(
                    "duplicate-tag",
                    site(rec.where, token=_TOKEN),
                    site(other.where, token=_TOKEN),
                    problem=f"{rec.tag} and {other.tag} both name a relay {_and(shared)}.",
                    hint="give each relay a name of its own",
                )
