"""Declarations around the rows: the project, locations, rails, strips and cables.

Each of these objects is both what the drawing file holds and what the
project records.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, NoReturn

from ferrule.context import current, where
from ferrule.device import Device, Ref, to_element
from ferrule.findings import RecordError, UnknownName, Where, site
from ferrule.parts import Terminal
from ferrule.project import (
    NUMBERINGS,
    DeviceRec,
    Element,
    Numbering,
    RecordedProject,
    misused_point,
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

    The name is an attribute of the strip, such as `TB2.P`.
    """

    name: str
    size: int


@dataclass(frozen=True)
class Terminals:
    """Separate terminals of a strip: `Terminals(10)`.

    Each accepts two wires. `Terminals(4, wires=4)` sets another number.
    """

    size: int
    wires: int = field(default=WIRES, kw_only=True)


@dataclass(frozen=True)
class Comb:
    """A comb that joins the bank before it to the bank after it. It has no terminal number."""


class TerminalRef(Ref):
    """One terminal or bank, as a row names it: `TB4[9]` or `TB2.P`."""

    __slots__ = ()

    def __call__(self, labels: object) -> Ref:
        misused_point(self.text, "terminal", labels)
        return self

    def __invert__(self) -> Ref:
        misused_point(self.text, "terminal", None)
        return self


class Strip:
    """A terminal strip: `Strip("TB2", [Bank("P", 6), Terminals(10)])`.

    Terminals are numbered left to right, in the order of the list. `TB2.P`
    is a bank, and `TB2[7]` is one terminal. Each is one point. In a row, a
    bare `TB2` is a separate terminal that the build picks. A strip with no
    list has a name and a location only.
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
        self._banks: list[tuple[str, range]] = []
        self._combs: list[tuple[str, str]] = []
        self._wires: dict[int, int] = {}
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

        A bank's part has the bank's name, and terminal 9's part is "[9]".
        """

        def wrong(label: str, hint: str) -> None:
            project.report("strip-item", site(self.where, label), hint=hint)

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
            if type(item.size) is not int or item.size < 1:
                wrong(
                    f"{item.size!r} is not a number of terminals",
                    "write how many terminals the item has, such as Terminals(10)",
                )
                continue
            counted = isinstance(item, Terminals) and type(item.wires) is int and item.wires > 0
            if isinstance(item, Terminals) and not counted:
                wrong(
                    f"{item.wires!r} is not a number of wires",
                    "write how many wires each terminal accepts, such as wires=4",
                )
            spots = range(number, number + item.size)
            number += item.size
            if isinstance(item, Terminals):
                parts |= {f"[{n}]": Terminal(f"[{n}]") for n in spots}
                if counted:
                    self._wires |= dict.fromkeys(spots, item.wires)
            elif item.name in parts:
                wrong(f"two banks called {item.name}", "give each bank its own name")
            elif not _bank_name(item.name) or hasattr(self, item.name):
                # `TB2.P` could not name the bank, so the rows would fail too.
                raise RecordError(
                    "strip-item",
                    self.where,
                    f"a bank can't be called {item.name!r}",
                    'use a short Python name for the bank, such as Bank("P", 6)',
                )
            else:
                parts[item.name] = Terminal(item.name)
                self._banks.append((item.name, spots))
        # A bank that has a mistake of its own is not in the list, and its comb joins nothing.
        self._combs = [pair for pair in self._combs if set(pair) <= parts.keys()]
        return parts

    def __getitem__(self, number: int) -> Ref:
        key = f"[{number}]"
        if type(number) is int and key in self._rec.parts:
            return TerminalRef(self, key)
        bank = next((name for name, spots in self._banks if number in spots), None)
        if bank is not None:
            raise UnknownName(
                "unknown-part",
                where(),
                f"terminal {number} is in the bank {bank}",
                f"write {py_name(self.tag)}.{bank}; the build picks a terminal of the bank",
            )
        self._unknown(f"[{number!r}]", where())

    def __getattr__(self, name: str) -> Ref:
        if name.startswith("_") or "_rec" not in self.__dict__:
            raise AttributeError(name)
        if name in self._rec.parts:
            return TerminalRef(self, name)
        self._unknown(f".{name}", where())

    def _unknown(self, text: str, at: Where) -> NoReturn:
        name = py_name(self.tag)
        raise UnknownName("unknown-part", at, f"{self.tag} has no {name}{text}", self._use())

    def _use(self) -> str:
        """Return what to write in place of a name that the strip does not have."""
        name = py_name(self.tag)
        if not self._rec.parts:
            return f'list its terminals: {name} = Strip("{self.tag}", [Terminals(10)])'
        numbers = [key for key in self._rec.parts if key.startswith("[")]
        runs = [f"{name}.{bank}" for bank, _ in self._banks]
        if numbers:
            # Several Terminals() items can leave a gap that a bank fills.
            last = f" to {name}{numbers[-1]}" if len(numbers) > 1 else ""
            runs.append(f"{name}{numbers[0]}{last}")
        return f"name one terminal or bank: {', '.join(runs)}"

    def __call__(self, labels: object) -> Strip:
        misused_point(py_name(self.tag), "terminal", labels)
        return self

    def __invert__(self) -> Strip:
        misused_point(py_name(self.tag), "terminal", None)
        return self

    def __repr__(self) -> str:
        return f"Strip({self.tag!r})"


def _bank_name(name: object) -> bool:
    return isinstance(name, str) and name.isidentifier() and not name.startswith("_")


class Cable:
    """A multi-core cable between two locations, or a comms link between two ports.

    `ends` is two Locations (`ends=(MAIN, MACH)`) or two ports
    (`ends=(PLC1.ethernet, HMI1.ethernet)`). `shield` is the Location where
    a shield's drain is grounded.
    """

    def __init__(
        self,
        tag: str,
        description: str | None = None,
        /,
        *,
        cores: int | None = None,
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
                hint="declare it after the Location blocks; its ends= say where it runs",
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
