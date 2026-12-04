"""Declarations around the rows: the project, locations, rails, strips and cables.

Each of these objects is both what the drawing file holds and what the
project records.
"""

from __future__ import annotations

import json
import math
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from keyword import iskeyword
from typing import Any, ClassVar, NoReturn, Self, TypeGuard, overload

from ferrule.context import current, where
from ferrule.device import Device, Ref, to_element
from ferrule.findings import RecordError, UnknownName, Where, site
from ferrule.parts import Core, Pin, Terminal
from ferrule.project import (
    NUMBERINGS,
    DeviceRec,
    Element,
    Numbering,
    RecordedProject,
    lines_text,
    misused_point,
    part_name,
    py_name,
)


class Project:
    """Name the drawing package and set its options: `Project("Tumbler", numbering="sequential")`.

    The call sets the name and settings of the project being recorded, and
    the build reads them from there. Without one, the name is the drawing
    file's stem and numbering is sequential. `numbering` says how the build
    numbers a point that has no number: `"sequential"` counts up from the
    highest number in use, and `"sheet-line"` is not built yet.
    """

    def __init__(self, name: str, /, *, numbering: Numbering = "sequential") -> None:
        self.name = name
        self.numbering = numbering
        self.where = where()
        project = current()
        if project.declared_at is not None:
            project.report(
                "project-twice",
                self.where,
                project.declared_at,
                problem="The project is declared twice.",
                hint="declare the project once, at the top of the drawing file",
            )
            return
        project.declared_at = self.where
        project.name = name
        if numbering in NUMBERINGS:
            project.numbering = numbering
        else:
            shown = ", ".join(f'"{n}"' for n in NUMBERINGS)
            project.report(
                "project-value",
                site(self.where, "not a numbering format", "numbering="),
                hint=f"write one of {shown}",
            )

    def __repr__(self) -> str:
        return f"Project({self.name!r}, numbering={self.numbering!r})"


class Location:
    """Where devices are mounted: a panel, an enclosure, the machine.

    `with MAIN:` frames declarations. Every device and strip declared inside
    the block is mounted there. The block can be opened again as often as you
    like.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self.where = where()
        project = current()
        for other in project.locations:
            if other.name == name:
                project.report(
                    "duplicate-tag",
                    site(self.where, token=f'"{name}"'),
                    site(other.where, token=f'"{name}"'),
                    problem=f"The location {name} is declared twice.",
                    hint="declare each location once, and open its block as often as you like",
                )
                break
        project.locations.append(self)

    def __enter__(self) -> Location:
        current()._locations.append(self)
        return self

    def __exit__(self, *exc: object) -> None:
        current()._locations.pop()

    def __repr__(self) -> str:
        return f"Location({self.name!r})"


class Rail:
    """A named point with no location: an incoming line or protective earth.

    `earth=True` declares an earth rail: earth pins land on it, and supplies
    are bonded to it.
    """

    def __init__(self, name: str, *, earth: bool = False) -> None:
        self.name = name
        self.earth = earth
        self.where = where()
        project = current()
        for other in project.rails:
            if other.name == name:
                project.report(
                    "duplicate-tag",
                    site(self.where, token=f'"{name}"'),
                    site(other.where, token=f'"{name}"'),
                    problem=f"The rail {name} is declared twice.",
                    hint="declare each rail once, and use the same name everywhere",
                )
                break
        project.rails.append(self)

    def __repr__(self) -> str:
        return f"Rail({self.name!r}, earth=True)" if self.earth else f"Rail({self.name!r})"

    def __invert__(self) -> Rail:
        misused_point(self.name, "rail", None)
        return self

    def __call__(self, labels: object) -> Rail:
        misused_point(self.name, "rail", labels)
        return self


WIRES = 2
"""How many wires a terminal accepts when the drawing does not say (decisions #87, #95)."""


@dataclass(frozen=True)
class Bank:
    """Terminals of a strip that are jumpered together, so they are one point: `Bank("P", 6)`.

    The name is an attribute of the strip, such as `TB2.P`. A number is how
    many terminals there are. A list holds the marking of each one, and may
    repeat a marking: `Bank("N", [3] * 9)`. Each terminal accepts two wires.
    `Bank("P", 6, wires=4)` sets another number.
    """

    name: str
    size: int | Sequence[int | str]
    wires: int = field(default=WIRES, kw_only=True)


@dataclass(frozen=True)
class Terminals:
    """Separate terminals of a strip: `Terminals(10)`, or `Terminals([12, 30, "GND"])`.

    A number is how many there are. A list holds the marking of each one.
    Each accepts two wires. `Terminals(4, wires=4)` sets another number.
    """

    size: int | Sequence[int | str]
    wires: int = field(default=WIRES, kw_only=True)


@dataclass(frozen=True)
class BankRec:
    """A bank as a strip records it.

    `marks` holds the marking of each terminal, in order. `wires` is how many
    wires each terminal accepts. It is infinite after a mistake in `wires=`.
    """

    name: str
    marks: tuple[int | str, ...]
    wires: float


@dataclass(frozen=True)
class Comb:
    """A comb that joins the bank before it to the bank after it. It has no terminal number."""


class TerminalRef(Ref):
    """One terminal or bank, as a row names it: `TB4[9]`, `TB4.GND` or `TB2.P`."""

    __slots__ = ()
    kind: ClassVar[str] = "terminal"

    def __call__(self, labels: object) -> Ref:
        misused_point(self.text, self.kind, labels)
        return self

    def __invert__(self) -> Ref:
        misused_point(self.text, self.kind, None)
        return self


class BankTerminalRef(TerminalRef):
    """One terminal of a bank, as a row names it: `X1["1.1"]`, `X4[3]` or `TB2.N1`.

    `part` is the bank. `key` is how the row names the terminal, and `mark`
    is its marking. The wire lands on that terminal. The terminal is on the
    bank's point.
    """

    __slots__ = ("key", "mark")

    def __init__(self, strip: Places, bank: str, key: str, mark: str) -> None:
        super().__init__(strip, bank)
        self.key = key
        self.mark = mark

    @property
    def text(self) -> str:
        return part_name(self.device.tag, self.key)

    @property
    def terminal(self) -> str | None:
        return f"{self.device.tag}:{self.mark}"


class CoreRef(TerminalRef):
    """One core of a cable, as a row names it: `CBL3.BN` or `CBL1[18]`."""

    __slots__ = ()
    kind = "core"


class Places:
    """The names of terminals or cores, which a strip and a cable read in the same way.

    `_keys` holds the part of each number, marking and bank. A row writes a
    part such as "[7]" in brackets, and one such as "BN" after a dot.
    """

    tag: str
    _rec: DeviceRec
    _keys: dict[int | str, str]
    _ref: ClassVar[type[TerminalRef]] = TerminalRef

    def __getattr__(self, name: str) -> Ref:
        if name.startswith("_") or "_rec" not in self.__dict__:
            raise AttributeError(name)
        ref = self._find(name)
        if ref is None:
            self._wrong_name(name)
        return ref

    @overload
    def __getitem__(self, number: int | str) -> Ref: ...
    @overload
    def __getitem__(self, number: tuple[int, ...]) -> tuple[Ref, ...]: ...
    def __getitem__(self, number: Any) -> Any:
        if isinstance(number, tuple) and all(type(n) is int for n in number):
            refs = [self._find(self._key_of(n)) for n in number]
            if all(ref is not None for ref in refs):
                return tuple(refs)
        elif type(number) in (int, str):
            key = self._key_of(number)
            ref = self._find(key)
            if ref is not None and key.startswith("["):
                return ref
        self._wrong(number)

    def _key_of(self, marking: int | str) -> str:
        """Return the part of the place marked *marking*, or an empty string when there is none."""
        return self._keys.get(marking, "")

    def _find(self, key: str) -> Ref | None:
        """Return the place that a row names as *key*, such as "[7]" or "BN", or None."""
        return self._ref(self, key) if key in self._rec.parts else None

    def _found(self) -> dict[str, str]:
        """Return the part of each name and marking, as text, for the hint after a mistake."""
        parts = self._rec.parts
        found = {key: key for key in parts}
        return found | {str(marking): key for marking, key in self._keys.items() if key in parts}

    def _mark(self, marking: object, wrong: Callable[[str, str], None], twice: str) -> str | None:
        """Return the part of a place marked *marking*, or None after reporting a mistake in it.

        *twice* is the hint when another place has the marking.
        """
        if not _is_marking(marking, wrong):
            return None
        return self._add(marking, self._key(marking), wrong, twice)

    def _key(self, marking: int | str) -> str:
        """Return how a row names a place marked *marking*: "GND" after a dot, "[7]" in brackets."""
        name = dot_name(self, marking) if isinstance(marking, str) else None
        return name or _bracket(marking)

    def _add(
        self, marking: int | str, key: str, wrong: Callable[[str, str], None], twice: str
    ) -> str | None:
        """Return *key*, the part of *marking*, or None after reporting that it is taken."""
        taken = {part: other for other, part in self._keys.items()}
        if str(marking) in map(str, self._keys):
            wrong(f"two {self._ref.kind}s are marked {marking}", twice)
        elif key in taken:
            both = f"{taken[key]} and {marking}"
            wrong(f"{both} would both be {part_name(self.tag, key)}", "change one marking")
        else:
            self._keys[marking] = key
            return key
        return None

    def _wrong_name(self, name: str) -> NoReturn:
        """Raise the error for *name*, which a row wrote after a dot."""
        self._unknown(f".{name}", where())

    def _wrong(self, item: object) -> NoReturn:
        """Raise the error for *item*, which a row wrote in brackets."""
        listed: list[object] = [item]
        if isinstance(item, list | tuple | range | slice):
            listed = [] if isinstance(item, slice) else list(item)
        kind = self._ref.kind
        # A name may be written in the wrong way, such as "18" for 18.
        found = self._found()
        keys = list(dict.fromkeys(found[str(i)] for i in listed if str(i) in found))
        hint = self._use("" if len(listed) == 1 else " for each line, in parentheses")
        if keys and len(keys) == len(listed):
            hint = f"write {lines_text([part_name(self.tag, key) for key in keys])}"
        if isinstance(item, list | range | slice):
            label = f"names several {kind}s in one item"
            raise UnknownName("unknown-part", where(), label, hint)
        missing = [i for i in listed if str(i) not in found]
        shown = ", ".join(repr(i) for i in (missing[:1] or listed))
        self._unknown(f"[{shown}]", where(), hint)

    def _unknown(self, text: str, at: Where, hint: str = "") -> NoReturn:
        label = f"{self.tag} has no {py_name(self.tag)}{text}"
        raise UnknownName("unknown-part", at, label, hint or self._use())

    def _use(self, each: str = "") -> str:
        raise NotImplementedError

    def __call__(self, labels: object) -> Self:
        misused_point(py_name(self.tag), self._ref.kind, labels)
        return self

    def __invert__(self) -> Self:
        misused_point(py_name(self.tag), self._ref.kind, None)
        return self


def _is_list(value: object) -> TypeGuard[Sequence[int | str]]:
    """Say whether *value* is a list of markings."""
    return isinstance(value, Sequence) and not isinstance(value, str) and bool(value)


def _is_marking(marking: object, wrong: Callable[[str, str], None]) -> TypeGuard[int | str]:
    """Say whether *marking* is a number or a string that is not blank, and report it if not."""
    if type(marking) is int or isinstance(marking, str) and marking.strip():
        return True
    hint = "write each marking as a number or a string"
    if isinstance(marking, float):
        hint = 'write a marking that has a dot in quotes, such as "1.10"'
    wrong(f"{marking!r} is not a marking", hint)
    return False


def _bracket(marking: int | str) -> str:
    """Return how a row names a place marked *marking* in brackets: "[7]" or '["1.1"]'.

    A marking is written as a drawing file writes it, so that a hint can be pasted.
    """
    return f"[{json.dumps(marking, ensure_ascii=False)}]"


def dot_name(owner: object, marking: str) -> str | None:
    """Return the name that a row writes after a dot for *marking*, such as BU_WH for BU/WH.

    It is None when Python cannot read that name from *owner*. A row then
    writes the marking in brackets.
    """
    # Python normalizes the names in a file in this way.
    text = unicodedata.normalize("NFKC", marking)
    name = "".join(c if f"_{c}".isidentifier() else "_" for c in text)
    if name.startswith("_") or not name.isidentifier() or iskeyword(name) or hasattr(owner, name):
        return None
    return name


class Strip(Places):
    """A terminal strip: `Strip("TB2", [Bank("P", 6), Terminals(10)])`.

    Terminals are numbered left to right, in the order of the list. A list
    in `Terminals([12, "GND"])` or `Bank("N", [3, 3])` gives its terminals
    their own markings. Counted terminals are numbered by their place on the
    strip. `TB2.P` is a bank, `TB2[7]` is one terminal, and `TB2.GND` is the
    terminal marked GND. Each is one point. `TB2[7, 8]` is short for the tuple
    `(TB2[7], TB2[8])`. In a row, the build picks the terminal for a bare
    `TB2` and for a bank such as `TB2.P`. A row can also name one terminal
    of a bank, such as `TB2[3]` or `TB2["1.1"]`. The wire then lands on
    that terminal. The terminal is still on the bank's point. A strip with
    no list has a name and a location only.
    """

    def __init__(self, tag: str, items: Sequence[Bank | Terminals | Comb] = ()) -> None:
        self.tag = tag
        self.where = where()
        project = current()
        if not project._locations:
            raise RecordError(
                "outside-location",
                self.where,
                "declared outside a Location block, so nothing says where it is mounted",
                f'declare it inside one: with MAIN: {py_name(tag)} = Strip("{tag}")',
            )
        self.location = project._locations[-1]
        for other in project.strips:
            if other.tag == tag and other.location is self.location:
                project.report(
                    "duplicate-tag",
                    site(self.where, token=f'"{tag}"'),
                    site(other.where, token=f'"{tag}"'),
                    problem=f"The strip {tag} is declared twice in {self.location.name}.",
                    hint="give each strip in a location its own tag",
                )
                break
        self._banks: list[BankRec] = []
        self._combs: list[tuple[str, str]] = []
        # The wire limit of each separate terminal.
        self._wires: dict[str, int] = {}
        # Whether each separate terminal has the number of its place.
        self._by_place = True
        self._keys = {}
        # How a row names each terminal of a bank, such as "N1" or '["1.1"]', by its marking.
        self._marks: dict[int | str, str] = {}
        # The bank and the marking of each such name.
        self._spots: dict[str, tuple[str, str]] = {}
        # The names in brackets of the bank markings that would share a name after a dot.
        self._alike: dict[str, list[str]] = {}
        parts = self._read(project, items)
        self._rec = DeviceRec(
            tag=tag,
            type="Strip",
            description=None,
            part=None,
            location=self.location,
            options={},
            pins={name: part.pins[0] for name, part in parts.items()},
            parts=dict(parts),
            leads={},
            links=(),
            drawn_as=None,
            where=self.where,
        )
        project.strips.append(self)

    def _read(
        self, project: RecordedProject, items: Sequence[Bank | Terminals | Comb]
    ) -> dict[str, Terminal]:
        """Return a part for each bank and each separate terminal in *items*.

        A bank's part has the bank's name. Terminal 9's part is "[9]", and
        the part of a terminal marked GND is "GND".
        """

        def wrong(label: str, hint: str) -> None:
            project.report("strip-item", site(self.where, label), hint=hint)

        clash = (
            "give each terminal and bank its own marking. A marking may repeat only inside one "
            "bank, and counted terminals are numbered by place on the strip"
        )
        listed = list(items) if isinstance(items, list | tuple) else [items]
        parts: dict[str, Terminal] = {}
        number = 1
        for i, item in enumerate(listed):
            if isinstance(item, Comb):
                beside = [listed[i - 1] if i else None, *listed[i + 1 : i + 2]]
                names = [b.name for b in beside if isinstance(b, Bank)]
                if len(names) == 2:
                    self._combs.append((names[0], names[1]))
                else:
                    wrong("a Comb() with no bank on one side", "put it between two Bank() items")
                continue
            if not isinstance(item, Bank | Terminals):
                wrong(
                    "not an item of a strip",
                    "list only Bank(...), Terminals(...) and Comb() items: "
                    f'Strip("{self.tag}", [Terminals(10)])',
                )
                continue
            size = item.size
            example, listing = "Terminals(10)", 'Terminals([12, "GND"])'
            if isinstance(item, Bank):
                example, listing = 'Bank("P", 6)', 'Bank("P", [3, 3, 3])'
            # A bank with a wrong size has no terminals, but the rows can still name it.
            marks: Sequence[int | str] = ()
            if _is_list(size):
                marks = size
            elif type(size) is int and size > 0:
                marks = range(number, number + size)
            elif type(size) is not int:
                wrong(
                    f"{size!r} is not a number of terminals or a list of them",
                    f"write how many terminals the item has, such as {example}, or list "
                    f"their markings: {listing}",
                )
            else:
                wrong(
                    f"{size!r} is not a number of terminals",
                    f"write how many terminals the item has, such as {example}",
                )
            if not marks and isinstance(item, Terminals):
                continue
            counted = type(item.wires) is int and item.wires > 0
            if not counted:
                wrong(
                    f"{item.wires!r} is not a number of wires",
                    "write how many wires each terminal accepts, such as wires=4",
                )
            spots = range(number, number + len(marks))
            number += len(marks)
            if isinstance(item, Terminals):
                self._by_place &= list(marks) == list(spots)
                for at, mark in enumerate(marks):
                    again = str(mark) in map(str, marks[:at])
                    key = self._mark(mark, wrong, "remove one of them" if again else clash)
                    if key is None:
                        continue
                    parts[key] = Terminal(Pin(key, label=str(mark)))
                    if counted:
                        self._wires[key] = item.wires
            elif any(part.bank and name == item.name for name, part in parts.items()):
                wrong(f"two banks called {item.name}", "give each bank its own name")
            elif not _bank_name(item.name) or hasattr(self, item.name):
                # `TB2.P` could not name the bank, so the rows would fail too.
                raise RecordError(
                    "strip-item",
                    self.where,
                    f"a bank can't be called {item.name!r}",
                    'use a short Python name for the bank, such as Bank("P", 6)',
                )
            elif self._add(item.name, item.name, wrong, clash):
                parts[item.name] = Terminal(item.name, bank=True)
                if not marks:
                    continue
                # 3 and "3" print the same, so they are one marking.
                first: dict[str, int | str] = {}
                # A wrong marking that repeats has one finding.
                for mark in {(type(m), str(m)): m for m in marks}.values():
                    if _is_marking(mark, wrong):
                        first.setdefault(str(mark), mark)
                # A terminal with a wrong marking still counts, so that its bank is not too small.
                own = tuple(first.get(str(mark), str(mark)) for mark in marks)
                self._banks.append(BankRec(item.name, own, item.wires if counted else math.inf))
        self._check_banks({name for name, part in parts.items() if part.bank}, wrong, clash)
        # A bank that has a mistake of its own is not in the list, and its comb joins nothing.
        banks = {bank.name for bank in self._banks}
        self._combs = [pair for pair in self._combs if set(pair) <= banks]
        return parts

    def _check_banks(self, named: set[str], wrong: Callable[[str, str], None], clash: str) -> None:
        """Report each marking of a bank that something else on the strip uses too.

        *named* holds the names of the banks. *clash* is the hint when two
        terminals have the marking.
        """
        # `_keys` holds the names of the banks too.
        parts = {key: marking for marking, key in self._keys.items() if marking not in named}
        separate = {str(marking) for marking in parts.values()}
        # 3 and "3" print the same, so they are one marking.
        banks = [(bank, {str(mark): mark for mark in bank.marks}) for bank in self._banks]
        dots = Counter(self._key(mark) for _, marks in banks for mark in marks.values())
        used: set[str] = set()
        for bank, marks in banks:
            for text, mark in marks.items():
                key = self._key(mark)
                if text in named - {bank.name}:
                    wrong(
                        f"a terminal and a bank are both called {text}",
                        f"give the bank {text} another name, or mark the terminal with something else",
                    )
                elif text in separate or text in used:
                    wrong(f"two terminals are marked {text}", clash)
                elif key in parts:
                    both = f"{parts[key]} and {text}"
                    wrong(f"{both} would both be {part_name(self.tag, key)}", "change one marking")
                else:
                    if dots[key] > 1 or key in named:
                        # The name after a dot is the bank's, or two markings would share it.
                        bracket = _bracket(mark)
                        if dots[key] > 1:
                            self._alike.setdefault(key, []).append(bracket)
                        key = bracket
                    self._marks[mark] = key
                    self._spots[key] = (bank.name, text)
            used |= marks.keys()

    def _key_of(self, marking: int | str) -> str:
        return self._marks.get(marking) or super()._key_of(marking)

    def _find(self, key: str) -> Ref | None:
        if key in self._spots and key not in self._rec.parts:
            bank, text = self._spots[key]
            return BankTerminalRef(self, bank, key, text)
        return super()._find(key)

    def _found(self) -> dict[str, str]:
        spots = {key: key for key in self._spots}
        return super()._found() | spots | {str(m): key for m, key in self._marks.items()}

    def _wrong_name(self, name: str) -> NoReturn:
        if name in self._alike:
            keys = self._alike[name]
            marks = [self._spots[key][1] for key in keys]
            listed = " and ".join([", ".join(marks[:-1]), marks[-1]])
            every = "both" if len(keys) == 2 else "all"
            raise UnknownName(
                "unknown-part",
                where(),
                f"{listed} would {every} be {py_name(self.tag)}.{name}",
                f"write {' or '.join(part_name(self.tag, key) for key in keys)}",
            )
        super()._wrong_name(name)

    def _use(self, each: str = "") -> str:
        """Return what to write in place of a name that the strip does not have."""
        name = py_name(self.tag)
        if not self._rec.parts:
            return f'list its terminals: {name} = Strip("{self.tag}", [Terminals(10)])'
        numbers = self._rec.separate
        runs = [f"{name}.{bank.name}" for bank in self._banks]
        if not self._by_place:
            runs += [part_name(self.tag, key) for key in numbers]
        elif numbers:
            # Several Terminals() items can leave a gap that a bank fills.
            last = f" to {name}{numbers[-1]}" if len(numbers) > 1 else ""
            runs.append(f"{name}{numbers[0]}{last}")
        return f"name one terminal or bank{each}: {', '.join(runs)}"

    def __repr__(self) -> str:
        return f"Strip({self.tag!r})"


def _bank_name(name: object) -> bool:
    return isinstance(name, str) and name.isidentifier() and not name.startswith("_")


class Cable(Places):
    """A multi-core cable between two locations, or a comms link between two ports.

    `cores` is how many cores the cable has, or a list of their markings.
    `cores=24` marks them 1 to 24. In a row, `CBL1[18]` names a core with a
    number, and `CBL3.BN` names a core with a name. `CBL2[1, 2, 3]` is short
    for the tuple `(CBL2[1], CBL2[2], CBL2[3])`.
    `ends` is two Locations (`ends=(MAIN, MACH)`) or two ports
    (`ends=(PLC1.ethernet, HMI1.ethernet)`). `shield` is the Location where
    a shield's drain is grounded.
    """

    _ref = CoreRef

    def __init__(
        self,
        tag: str,
        description: str | None = None,
        /,
        *,
        cores: int | Sequence[int | str] | None = None,
        ends: tuple[Any, ...] = (),
        shield: Location | None = None,
    ) -> None:
        self.tag = tag
        self.description = description
        self.cores = cores
        self.shield = shield
        self.where = where()
        project = current()
        if project._locations:
            project.report(
                "cable-in-location",
                site(self.where, f"inside the Location block for {project._locations[-1].name}"),
                hint="declare it before or after the Location blocks; its ends= say where it runs",
            )
        self.ends: tuple[Location, Location] | tuple[Element, Element] | None = _ends(self, ends)
        for other in project.cables:
            if other.tag == tag:
                project.report(
                    "duplicate-tag",
                    site(self.where, token=f'"{tag}"'),
                    site(other.where, token=f'"{tag}"'),
                    problem=f"The cable {tag} is declared twice.",
                    hint="give each cable its own tag",
                )
                break
        project.cables.append(self)
        self._keys: dict[int | str, str] = {}
        pins = self._read(project)
        self._rec = DeviceRec(
            tag=tag,
            type="Cable",
            description=description,
            part=None,
            location=None,
            options={},
            pins=pins,
            parts={name: Core(pin) for name, pin in pins.items()},
            leads={},
            links=(),
            drawn_as=None,
            where=self.where,
        )

    def _read(self, project: RecordedProject) -> dict[str, Pin]:
        """Return a pin for each core, by how a row names it: "[18]", "BN" or '["24V"]'."""

        def wrong(label: str, hint: str) -> None:
            project.report("cable-cores", site(self.where, label, "cores="), hint=hint)

        cores = self.cores
        if cores is None:
            return {}
        if type(cores) is int and cores > 0:
            cores = range(1, cores + 1)
        elif not _is_list(cores):
            wrong(
                f"{cores!r} is not a number of cores or a list of them",
                'write how many cores the cable has, or list their markings: cores=["BN", "BU"]',
            )
            return {}
        pins: dict[str, Pin] = {}
        for core in cores:
            key = self._mark(core, wrong, "give each core its own marking")
            if key is not None:
                pins[key] = Pin(key, label=str(core))
        return {} if self._is_link() else pins

    def _is_link(self) -> bool:
        return self.ends is not None and not isinstance(self.ends[0], Location)

    def _use(self, each: str = "") -> str:
        """Return what to write in place of the bare cable, or of a core that it does not have."""
        if self._is_link():
            return (
                "use a cable between two Locations, because the cores of a link between ports "
                "have no names"
            )
        names = [part_name(self.tag, key) for key in self._rec.pins]
        if not names:
            return "give the cable its cores, such as cores=4"
        if isinstance(self.cores, int) and len(names) > 1:
            return f"name one core{each}: {names[0]} to {names[-1]}"
        return f"name one core{each}: {', '.join(names)}"

    def _bare(self, verb: str, other: str) -> str:
        """Return the hint for the bare cable in *verb*, which accepts *other* too."""
        if self._is_link():
            return f"rows do not name the cores of a link between ports; {other}"
        if verb in ("load", "sense") and self._rec.pins:
            return "end the row on a core with feed(); " + self._use()
        return self._use()

    def __repr__(self) -> str:
        return f"Cable({self.tag!r})"


def _ends(
    cable: Cable, ends: tuple[Any, ...]
) -> tuple[Location, Location] | tuple[Element, Element] | None:
    if len(ends) == 2 and all(isinstance(e, Location) for e in ends):
        return (ends[0], ends[1])
    if len(ends) == 2 and all(isinstance(e, Ref | Device) for e in ends):
        a, b = (to_element(e, "wire") for e in ends)
        if all(e.part is not None and e.device.parts[e.part].role == "Port" for e in (a, b)):
            return (a, b)
    current().report(
        "cable-ends",
        site(cable.where, "needs two Locations or two ports", "ends="),
        hint="write ends=(MAIN, MACH) for a cable between locations, or "
        "ends=(PLC1.ethernet, HMI1.ethernet) for a link between two ports",
    )
    return None
