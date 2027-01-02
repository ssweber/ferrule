"""Move the devices of a drawing in a test, and look at what has power.

    from line import drawing, pump, start

    with Panel(drawing) as panel:
        panel.press(start)
        assert panel.on(pump)

`drawing` is the `Project(...)` of line.py. A `Panel` records that file again, so it shares nothing
with another `Panel`. It finds a device that the test imported in its own recording by the tag, the
type and the line.

`ferrule.engine` works out what has power, and its docstring lists what it can't tell. This module
says what moves together when a test names a device:

- All contacts of the device move, and those of the blocks on it. When the test names one contact,
  the others on its actuator move too, as on a pushbutton. So do both outputs of an antivalent
  sensor. The handle of a breaker moves everything.
- An overload trips. Its heaters stay closed.
- Each output of a PLC and each output and relay of a drive moves by itself, because a program or
  a parameter turns it on. So a drive doesn't follow its RUN input.
- A test can't move what power moves, and can't press what stays where it is put.
"""

from __future__ import annotations

import functools
import os
import sys
from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence, Set
from operator import and_, eq, ge, gt, le, lt, or_, sub, xor
from pathlib import Path
from traceback import walk_stack
from types import ModuleType
from typing import Any

from ferrule.build import build
from ferrule.circuit import At
from ferrule.connect import collect
from ferrule.context import current
from ferrule.declare import Project
from ferrule.device import ContactRef, Device, Ref, RefList, ScrewRef, default_part, family_members
from ferrule.engine import OFF, ON, Ask, Engine, Unsettled, has_handle, mover_of
from ferrule.findings import count, shown
from ferrule.lock import lock_path, read_lock
from ferrule.movers import trips
from ferrule.parts import Contact, Input, Load, Source, Transform
from ferrule.positions import Turn, closes_of, row_name
from ferrule.project import DeviceRec, RecordedProject, family_of
from ferrule.record import declaring, module_name, reached, record
from ferrule.relays import RelayRef
from ferrule.resolve import resolve
from ferrule.volts import has_lines, points_of

# The device on which a row names a load or an input, and its name there.
Spot = tuple[DeviceRec, str]

# A set of loads reads many names, and each one asks for the path of each device.
_real = functools.cache(os.path.realpath)

# pytest leaves the code of this module out of a traceback, so an error points at the test.
__tracebackhide__ = True


class Panel:
    """A panel at rest, as the drawing shows it, with the supplies on.

    *drawing* is the `Project(...)` of the file that `ferrule build` takes. When
    the drawing has an error, `Panel` raises a ValueError with the findings.
    """

    def __init__(self, drawing: Project) -> None:
        if not isinstance(drawing, Project):
            raise TypeError(_not_a_project(drawing))
        file = drawing.where.file
        if not os.path.isfile(file):
            raise ValueError(f"Panel() needs a drawing in a file, and {drawing!r} is in {file}")
        project = record(file)
        _check_file(drawing, project)
        errors = [x for x in build(project).findings if x.level == "error"]
        if errors:
            each = "\n\n".join(x.render(shown) for x in errors)
            raise ValueError(f"{shown(file)} has {count(len(errors), 'error')}:\n\n{each}")
        self._title, self._file = drawing.name, Path(file).name
        self._module = module_name(Path(_real(file)))[0]
        self._devices, self._names = project.devices, project.names(file)
        self._engine = Engine(resolve(project, collect(project), read_lock(lock_path(file))))
        self._driven = {x.mover for x in self._engine.driven}
        self._moves: list[str] = []
        self._at = self._engine.start
        self._run(self._engine.settle, self._at)

    def __enter__(self) -> Panel:
        return self

    def __exit__(self, kind: object, error: BaseException | None, trace: object) -> None:
        """Add to a failed `assert` what the test moved, and what has power."""
        if isinstance(error, AssertionError):
            # The inputs are in this line too, because a PLC or a drive acts on them.
            each = [(rec, x) for rec in self._devices if rec.named_on is None for x in _loads(rec)]
            each = [x for x in each if x in self._listed or isinstance(x[0].part_at(x[1]), Input)]
            on = [self._code(*x) for x in each if self._has(*x)]
            error.add_note(f"moves: {', '.join(self._moves) or 'none'}")
            error.add_note(f"on: {', '.join(on) or 'nothing'}")

    def __repr__(self) -> str:
        # pytest writes "AssertionError:" ahead of a failed assert with a single quote in it.
        return f'Panel(Project("{self._title}"))'

    def flip(self, device: Device | Ref, *others: Device | Ref) -> None:
        """Move *device* and each of *others* to the other position, all at the same moment.

        Use it for a device with two positions, such as a button, a limit switch, a breaker or an
        overload, and for an output of a PLC or a drive. A second flip moves it back.
        """
        self._flip("flip", (device, *others))

    def press(self, device: Device | Ref, *others: Device | Ref) -> None:
        """Push *device* and each of *others*, let the coils settle, and let go."""
        self._run(self._engine.settle, self._flipped(self._flip("press", (device, *others))))

    def set(self, position: Ref) -> None:
        """Turn a selector switch to *position*, such as `mode.hand`.

        `mode.off` works too when the switch has no contact that closes only in OFF.
        """
        # A name that the switch has no contact for can be a position all the same.
        word = found.frames[0].token if (found := getattr(position, "_finding", None)) else ""
        rec, parts, code = self._find(position._owner if word else position)
        word = word or (family_of(parts[0]) if parts else "")
        name, turn = _lever(rec)
        if turn is None:
            flip = f". Write panel.flip({code})" if self._movable(rec) else ""
            raise ValueError(f"{code} is no selector switch, so it has no position to set{flip}")
        code = self._code(rec) + (word and f".{word}")
        closes = closes_of(word, turn.positions) or ()
        if len(closes) != 1:
            names = f"{len(closes)} positions" if closes else "no position"
            raise ValueError(f"{code} names {names}. {self._positions(rec, turn, closes)}")
        self._moves.append(f"set({code})")
        self._run(self._engine.settle, {**self._at, mover_of(rec, name): frozenset(closes)})

    def wait(self) -> None:
        """Let every timer finish, also one that another timer starts."""
        self._moves.append("wait()")
        self._run(self._engine.wait, self._at)

    def on(self, device: Device | Ref) -> bool:
        """Say whether *device* has power: a coil, a motor, a lamp, a supply or an input."""
        return self._has(*self._asked(device))

    def powered(self) -> Loads:
        """Return each of `loads()` that has power now. The next move doesn't change the result."""
        return Loads(self, [x for x in self._listed if self._has(*x)])

    def loads(self) -> Loads:
        """Return each motor, coil, lamp, valve, supply and other load, in the order of the drawing.

        A PLC is a load. An input is none. The result also leaves out a load that nothing in the
        drawing feeds, such as a spare coil, and a part that its device type names `suppressor`.
        """
        return Loads(self, self._listed)

    def _asked(self, device: Any) -> Spot:
        """Return the load or the input that *device* names, for `on()` and for `Loads`."""
        rec, parts, code = self._find(device)
        found = [x for x in _loads(rec) if not parts or x in parts]
        if not parts:
            # The name of a PLC means what it runs on, and none of its inputs.
            runs = [x for x in found if not isinstance(rec.part_at(x), Input)]
            found = [x for x in runs if x == default_part(rec, "load")] or runs or found
        if not found:
            such = self._fed(rec, parts, getattr(device, "_side", None))
            raise ValueError(
                f"{code} is no load and no input, so on() can't say whether it has power. "
                f"Ask for a load or an input that it feeds{such}"
            )
        if len(found) > 1:
            such = self._code(rec, found[0])
            raise ValueError(f"{code} has several loads or inputs. Name one, such as {such}")
        return rec, found[0]

    @functools.cached_property
    def _listed(self) -> dict[Spot, Device | Ref]:
        """Each of `loads()`, with the object that the test imported, or a part of it."""
        imported = {_key(rec): rec.device for rec in current().devices}
        found = dict[Spot, Any]()
        for rec in self._devices:
            for name in _loads(rec) if rec.named_on is None else ():
                ask = owner, key = _spots(rec)[name]
                # A suppressor has this name and draws a plain box, mounted or not. A valve that
                # puts out a fire can have the name too, and it draws a symbol of its own.
                across = family_of(key) == "suppressor" and owner.symbol_of(key) == "box"
                if across or isinstance(rec.part_at(name), Input) or not self._engine.is_fed(ask):
                    continue
                device: Any = imported.get(_key(rec), rec.device)
                item = device if name == default_part(rec, "load") else Ref(device, name)
                found[rec, name] = device.relays[x.place] if (x := rec.relay_at(name)) else item
        return found

    def _fed(self, rec: DeviceRec, parts: Sequence[str], side: str | None) -> str:
        """Return the end of a message that names a load beside *parts* that a flip of them switches.

        The text is empty when there is none. *side* is "no" or "nc" when the test wrote one side.
        """
        after, engine = self._tried(rec, parts), self._engine
        own = {y for x in parts or _spots(rec) for y in self._switched(_spots(rec)[x], side)}
        loads = [(on, x) for on in self._devices if on.named_on is None for x in _loads(on)]
        # A coil comes before the suppressor on it.
        for on, x in sorted(loads, key=lambda load: not load[0].part_at(load[1]).default):
            ask = _spots(on)[x]
            if after and own & engine.points(ask) and engine.on(ask, after) != self._has(on, x):
                return f", such as panel.on({self._code(on, x)})"
        return ""

    def _feeder(self, movers: Set[Hashable]) -> str:
        """Return the end of a message that names what to flip to move *movers*.

        That is a part beside a coil or an input that moves them. The text is empty when no flip
        of one part does it.
        """
        asks = [x for y in self._engine.driven if y.mover in movers for x in (*y.needs, *y.resets)]
        ends = {point for ask in asks for point in self._engine.points(ask)}
        for rec in self._devices:
            for name, mover in self._movable(rec).items() if rec.named_on is None else ():
                if mover in self._driven or not ends & self._switched(_spots(rec)[name]):
                    continue
                parts = (name,) if _apart(rec) or rec.relays else ()
                after = self._tried(rec, parts)
                if after and any(after[x] != self._at[x] for x in movers):
                    return f", such as panel.flip({self._code(rec, *parts)})"
        return ""

    def _tried(self, rec: DeviceRec, parts: Sequence[str]) -> At | None:
        """Return where a flip of *parts* of *rec* would end, or None when it can't. Nothing moves."""
        try:
            return self._engine.settle(self._flipped(self._movers("flip", rec, parts, "")))
        except (ValueError, Unsettled):
            return None

    def _switched(self, spot: Ask, side: str | None = None) -> Set[int]:
        """Return the points of the part *spot* where it can switch power. A rail is none of them."""
        rec, pins = spot[0], (part := spot[0].parts[spot[1]]).pin_names
        if side and isinstance(part, Contact):
            pins = tuple(x.name for pole in (part.nc if side == "nc" else part.poles) for x in pole)
        rails = () if isinstance(part, Source) else self._engine.circuit.sources
        return {*points_of(self._engine.model, rec, pins)}.difference(rails)

    def _has(self, rec: DeviceRec, name: str) -> bool:
        return self._engine.on(_spots(rec)[name], self._at)

    def _flip(self, verb: str, devices: Sequence[Any]) -> Set[Hashable]:
        items = [self._find(x) for x in devices]
        movers = {mover for item in items for mover in self._movers(verb, *item)}
        self._moves.append(f"{verb}({', '.join(code for _, _, code in items)})")
        self._run(self._engine.settle, self._flipped(movers))
        return movers

    def _flipped(self, movers: Set[Hashable]) -> At:
        return {**self._at, **{x: ON if self._at[x] == OFF else OFF for x in movers}}

    def _run(self, settle: Callable[[At], At], at: At) -> None:
        try:
            self._at = settle(at)
        except Unsettled as err:
            after = f"after {self._moves[-1]}" if self._moves else "before any move"
            raise ValueError(
                f"{after}, {err}. The drawing can't tell which one wins, or they never stop. "
                "Move one device at a time, or change the rows that feed them"
            ) from None

    def _movers(self, verb: str, rec: DeviceRec, parts: Sequence[str], code: str) -> Set[Hashable]:
        """Return what moves when a test flips or presses *parts* of *rec*, or all of it with none."""
        _, turn = _lever(rec)
        why = ""
        if turn is not None and len(turn.positions) > 2:
            why = f"has {len(turn.positions)} positions, and {verb}() needs two"
        elif verb == "press" and _stays(rec, turn):
            why = "stays where you put it, so press() can't let it go"
        if why:
            how = self._positions(rec, turn) if turn else f"Write panel.flip({self._code(rec)})"
            raise ValueError(f"{self._code(rec)} {why}. {how}")
        movable = self._movable(rec)
        apart = _apart(rec)
        family = [x for x in movable if family_of(x) in map(family_of, parts)]
        sides = {bool(getattr(rec.part_at(x), "nc", ())) for x in family}
        # An antivalent sensor has one output NO and one NC, and what it senses moves both.
        near = family if len(sides) > 1 and not apart else parts
        named = [x for x in movable if not parts or has_handle(rec) or x in near]
        if not named:
            if any(has_lines(rec.part_at(x)) for x in parts):
                raise ValueError(
                    f"{code} is on while {self._code(rec)} has power, so it can't move. "
                    f"If {self._code(rec)} is a drive, write `drive = True` in the class {rec.type}"
                )
            moves = not apart and not self._driven.issuperset(movable.values())
            how = f"Write panel.{verb}({self._code(rec)})" if moves else "Move what feeds it"
            raise ValueError(f"{code} is no contact and no output, so it can't move. {how}")
        if apart and len(named) > 1:
            raise ValueError(
                f"{code} has several outputs, and each one moves by itself. "
                f"Name one, such as panel.{verb}({self._code(rec, named[0])})"
            )
        movers = {movable[x] for x in named} - self._driven
        if not movers:
            why = f"power moves {code}, because the drawing feeds it"
            such = self._feeder({movable[x] for x in named})
            raise ValueError(f"{why}. Move what feeds it{such}")
        return movers

    def _movable(self, rec: DeviceRec) -> dict[str, Hashable]:
        """Return the mover of each part of *rec* that moves, by the name that a row uses."""
        return {
            name: mover
            for name, at in _spots(rec).items()
            if (mover := mover_of(*at)) in self._engine.start
            and (has_handle(rec) or not trips(*at))
        }

    def _positions(self, rec: DeviceRec, turn: Turn, closes: Sequence[int] = ()) -> str:
        """Return the sentence that lists how to set *rec*, to one of *closes* or to any position."""
        words = [turn.positions[i] for i in closes or range(len(turn.positions))]
        each = [f"panel.set({self._code(rec)}.{row_name(word)})" for word in words]
        return f"Write {', '.join(each[:-1])} or {each[-1]}"

    def _find(self, item: Any) -> tuple[DeviceRec, tuple[str, ...], str]:
        """Return the device that *item* means, the parts that it names, and its code for a message."""
        if found := getattr(item, "_finding", None):
            raise ValueError(f"{found.message} (hint: {found.hint})")
        owner = item.device if isinstance(item, Ref | RefList) else item
        if not isinstance(owner, Device) or isinstance(item, ScrewRef):
            raise TypeError(
                f"{item!r} is no device and no part of one. "
                f"Write what a row of {self._file} names, without quotes"
            )
        # A finding that leaves a device out is an error, so each device has a record.
        same = [x for x in self._devices if _key(x) == _key(owner._rec)]
        if not same:
            raise ValueError(
                f"{owner!r} of {shown(owner._rec.where.file)} is not in {self._file}. "
                f"Import the device from {self._module}"
            )
        rec, *more = same
        if more:
            raise ValueError(f"{len(same)} blocks are {owner!r}. Name the device that holds it")
        named: Sequence[str | None] = ()
        match item:
            case RelayRef():
                relay = rec.relays[item.relay.place]
                return rec, relay.parts, relay.code.text(self._names)
            case RefList():
                named = family_members(owner, item.name)
            case ContactRef() if item.part is None:
                named = [side.name for side in item.sides]
            case Ref():
                named = [item.part]
        parts = tuple(rec.named_part(x)[1] for x in dict.fromkeys(named) if x is not None)
        rec = rec.named_on or rec
        code = self._code(rec, parts[0] if parts else None)
        return rec, parts, code if len(parts) < 2 else code.partition("[")[0]

    def _code(self, rec: DeviceRec, name: str | None = None) -> str:
        """Return the code of part *name* of *rec*, or of *rec* alone when its name means that part."""
        if name and (relay := rec.relay_at(name)) and name == relay.coil:
            return relay.code.text(self._names)
        bare = name is None or name == default_part(rec, "load")
        return (rec.code if bare else rec.part_code(name)).text(self._names)


def _not_a_project(given: object) -> str:
    """Return the message for a `Panel()` that gets *given*, such as the module of the drawing."""
    what, file, source, names = repr(given), "the drawing", "it", list[str]()
    if isinstance(given, ModuleType):
        what, source = f"the module {given.__name__}", given.__name__
        file = Path(getattr(given, "__file__", None) or source).name
        names = [x for x, value in vars(given).items() if isinstance(value, Project)]
    how = (
        f"In {file}, write `drawing = Project(...)`. In the test, import `drawing` from {source}, "
    )
    how += "and then write Panel(drawing)"
    if names:
        how = f"Write `from {source} import {names[0]}`, and then Panel({names[0]})"
    return f"Panel() takes the Project of a drawing, and not {what}. {how}"


def _check_file(drawing: Project, project: RecordedProject) -> None:
    """Raise a ValueError when *project*, the record of the file of *drawing*, is not the drawing.

    The drawing can import the file with its `Project(...)`. Then the imports of the test lead to a
    file that imports that one, and also one with devices or rows that the record doesn't have.
    A file that leads to a second `Project(...)` is a test of several drawings. The imports of
    other tests don't count, so a test does the same alone and among others.
    """
    at, every = drawing.where, current()
    file, own = _real(at.file), Path(at.file).name
    ran = {*map(_real, project._names)}
    more = {*map(_real, declaring(every))} - ran
    second = {_real(x.where.file) for x in every.projects if x.where != at}
    names = [str(x.f_globals.get("__name__")) for x, _ in walk_stack(sys._getframe())]
    found = []
    for path, module in reached(*map(sys.modules.get, names)).items() if more else ():
        files = {*map(_real, reached(module))}
        if file in files and not files & second and (rest := sorted(files & more)):
            found.append((len(files), Path(path).name, Path(rest[0]).name))
    if found:
        # The file with the fewest imports is the drawing, and not its test.
        _, name, rest = min(found)
        why = f"but {name} imports {own}, and the drawing goes on in {rest}"
    elif not any((x.name, x.where.line) == (drawing.name, at.line) for x in project.projects):
        why = f"and {own} alone doesn't make it"
    else:
        return
    raise ValueError(
        f'Project("{drawing.name}") is in {own}, {why}. Write `drawing = Project(...)` in the '
        "file that `ferrule build` takes, and import `drawing` from there"
    )


def _by_load(act: Callable[[Any, Any], Any]) -> Callable[[Loads, object], Any]:
    """Return the method of `Loads` that does *act* with its loads and those that another set names."""

    def method(self: Loads, other: object) -> Any:
        if not isinstance(other, Set):
            if other == {}:
                raise TypeError(
                    "{} is a dict, and not an empty set. Write `assert not panel.powered()`"
                )
            how = "Compare powered() and loads() with names in braces, such as {pump, valve}"
            raise TypeError(f"{how}, and not with a {type(other).__name__}")
        found = act(self._spots.keys(), {*map(self._spot, other)})
        return found if isinstance(found, bool) else Loads(self._panel, found)

    return method


class Loads(Set[Any]):
    """Loads of a panel, in the order of the drawing: what `powered()` and `loads()` return.

    It works as a set does, also with a set of names that the test writes. Each name of a load
    means what it means in `on()`, so `plc` and `plc.logic` are one. A name that `loads()` never
    has, such as a breaker or an input, is an error.
    """

    def __init__(self, panel: Panel, spots: Iterable[Spot]) -> None:
        self._panel, among = panel, {*spots}
        self._spots = {x: item for x, item in panel._listed.items() if x in among}

    def _spot(self, name: Any) -> Spot:
        if (spot := self._panel._asked(name)) not in self._panel._listed:
            code = self._panel._code(*spot)
            raise ValueError(
                f"{code} is an input, a suppressor or a load that nothing feeds, and powered() "
                f"and loads() have none of these. Write panel.on({code})"
            )
        return spot

    def __contains__(self, name: object) -> bool:
        return self._spot(name) in self._spots

    def __iter__(self) -> Iterator[Any]:
        return iter(self._spots.values())

    def __len__(self) -> int:
        return len(self._spots)

    def __repr__(self) -> str:
        names = ", ".join(self._panel._code(*x) for x in self._spots)
        return f"{{{names}}}" if names else "set()"

    __eq__, __ge__, __gt__, __le__, __lt__ = map(_by_load, (eq, ge, gt, le, lt))
    __and__, __or__, __xor__, __sub__ = map(_by_load, (and_, or_, xor, sub))
    __rand__, __ror__, __rxor__ = __and__, __or__, __xor__
    __rsub__ = _by_load(lambda own, others: others - own)


def _apart(rec: DeviceRec) -> bool:
    """Say whether a program or a parameter turns on each output of *rec* by itself."""
    return rec.module or rec.drive or any(x.output for x in rec.groups.values())


def _spots(rec: DeviceRec) -> dict[str, tuple[DeviceRec, str]]:
    """Return the owner of each part that rows name on *rec*, and the name of the part there."""
    return rec.names or {name: (rec, name) for name in rec.parts}


def _loads(rec: DeviceRec) -> list[str]:
    """Return the name of each load and each input that rows name on *rec*."""
    return [x for x in _spots(rec) if isinstance(rec.part_at(x), Load | Transform | Input)]


def _key(rec: DeviceRec) -> tuple[object, ...]:
    """Return what tells *rec* from the other devices, the same in each recording of the file."""
    return rec.tag, rec.type, rec.where.line, _real(rec.where.file)


def _lever(rec: DeviceRec) -> tuple[str, Turn | None]:
    """Return a contact that the lever of *rec* turns, with its positions, or None with no lever."""
    turns = ((x, part.turn) for x, part in rec.parts.items() if isinstance(part, Contact))
    return next(((x, turn) for x, turn in turns if turn is not None), ("", None))


def _stays(rec: DeviceRec, turn: Turn | None) -> bool:
    """Say whether *rec* stays as a test puts it, like an emergency stop, a breaker or an overload."""
    if turn is not None:
        return not turn.springs
    return (
        rec.estop
        or has_handle(rec)
        or any(
            trips(owner, name)
            or owner.symbol_of(name) == "maintained_pushbutton"
            or getattr(owner.parts[name], "protects", None)
            for owner, name in _spots(rec).values()
        )
    )
