"""Declarations around the rows: the project, locations, rails, strips and cables.

Each of these objects is both what the drawing file holds and what the
project records.
"""

from __future__ import annotations

import ast
import inspect
import json
import math
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from keyword import iskeyword
from types import MethodType
from typing import Any, ClassVar, Literal, NoReturn, Self, TypeGuard, get_args, overload

from ferrule.carets import assigned_value, line_of
from ferrule.context import current, user_frame, where
from ferrule.device import (
    Device,
    Ref,
    _arg_places,
    check_fact_texts,
    class_key,
    mount_on,
    spoiled,
    stands_in,
    to_element,
)
from ferrule.findings import UnknownName, Where, site
from ferrule.ids import TerminalId
from ferrule.names import call_node, node_where
from ferrule.parts import Attach, Core, Pin, Terminal
from ferrule.project import (
    NUMBERINGS,
    DeviceRec,
    Element,
    Numbering,
    RecordedProject,
    TitleBlock,
    lines_text,
    misused_point,
    part_name,
    py_name,
)
from ferrule.quantities import Voltage, Wrong, accepted, number, shown, supply_voltage

# The example in the hint of a `text-value` finding on each title-block keyword of `Project`.
_TITLE_EXAMPLES = {
    "customer": "Acme Foods",
    "job": "1042",
    "drawing": "E-100",
    "drawn_by": "J. Smith",
    "date": "2026-12-17",
    "checked_by": "R. Jones",
}


class Project:
    """Name the drawing package and set its options: `Project("Tumbler", numbering="sequential")`.

    The call sets the name and settings of the project being recorded, and
    the build reads them from there. Without one, the name is the drawing
    file's stem and numbering is sequential. `numbering` says how the build
    numbers a point that has no number: `"sequential"` counts up from the
    highest number in use, and `"sheet-line"` is not built yet.

    The other keywords are the title-block data (decisions #73, #234):
    the customer, the job number, the drawing number, who drew the
    drawing, its date, and who checked or approved it. Each is text, and
    the title band of every page prints it as written. A keyword that you
    leave out prints nothing. A value that is not text is a `text-value`
    finding, and the title band leaves that keyword out.
    """

    def __init__(
        self,
        name: str,
        /,
        *,
        numbering: Numbering = "sequential",
        customer: str | None = None,
        job: str | None = None,
        drawing: str | None = None,
        drawn_by: str | None = None,
        date: str | None = None,
        checked_by: str | None = None,
    ) -> None:
        self.numbering = numbering
        self.title_block = TitleBlock()
        self.where = where()
        project = current()
        self.name = project.stated_name(name, self.where, example='Project("Tumbler")')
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
        project.name = self.name
        if numbering in NUMBERINGS:
            project.numbering = numbering
        else:
            shown = ", ".join(f'"{n}"' for n in NUMBERINGS)
            project.report(
                "project-value",
                site(self.where, "not a numbering format", "numbering="),
                hint=f"write one of {shown}",
            )
        given = {
            "customer": customer,
            "job": job,
            "drawing": drawing,
            "drawn_by": drawn_by,
            "date": date,
            "checked_by": checked_by,
        }
        stated = {
            key: project.text(
                value, self.where, example=f'{key}="{_TITLE_EXAMPLES[key]}"', token=f"{key}="
            )
            for key, value in given.items()
        }
        self.title_block = project.title_block = TitleBlock(**stated)

    def __repr__(self) -> str:
        stated = "".join(f", {key}={text!r}" for key, text in self.title_block.stated().items())
        return f"Project({self.name!r}, numbering={self.numbering!r}{stated})"


class Location:
    """Where devices are mounted: a panel, an enclosure, the machine.

    `with MAIN:` frames declarations. Every device, strip and rail declared
    inside the block is mounted there. The block can be opened again as
    often as you like.
    """

    def __init__(self, name: str) -> None:
        self.where = where()
        project = current()
        self.name = name = project.stated_name(name, self.where, example='Location("Main")')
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
    """A named point: an incoming line, a neutral or protective earth.

    `Rail("PE", earth=True)` declares an earth rail: earth pins land on it,
    and supplies are bonded to it. `Rail("L1")` declares a rail with no
    voltage. `Rail.supply()` declares the lines of one supply and its
    neutral, with their voltage.

    A rail declared inside a `Location` block is mounted there, where its
    bar is, and `location` holds that block. A rail declared outside every
    block has no location, and `location` is None. Neither is a finding.

    A line keeps the voltage between two lines of its supply as `voltage`,
    and the voltage from a line to the neutral as `to_neutral`. Only a long
    form, such as "480y/277vac" or "120/240vac", sets `to_neutral`. On a
    supply with one line, the build reads a short form as the voltage to the
    neutral too (`volts.to_neutral()`). `supply_names` names the rails of
    the supply, lines first and then the neutral. It is empty on a rail
    that `Rail.supply()` did not declare.

    On `Rail()`, `volts=` and `neutral=True` give one `rail-supply`
    finding, because only `Rail.supply()` states a voltage or a neutral.
    `earth=` and `neutral=` that are not a bool are `rating-value`
    findings, and so is a voltage on an earth rail. `_rail_call()` lists
    these findings, and each hint is fixed text. After a finding, the rail
    has no voltage and is not a neutral. It is an earth rail only when
    `earth=True`. A name that is not a non-empty str is a `rail-name`
    finding, and a name with a colon is a `name-colon` finding
    (`_declare()`).
    """

    def __init__(
        self, name: str, *, earth: bool = False, neutral: bool = False, volts: object = None
    ) -> None:
        at = where()
        project = current()
        for code, token, label, hint in _rail_call(earth, neutral, volts):
            project.report(code, site(at, label, token), hint=hint)
        earth = earth is True
        self._declare(name, "earth" if earth else "rail", at, earth=earth)

    def _declare(
        self, given: object, role: str, at: Where, *, earth: bool = False, lines: Sequence[str] = ()
    ) -> None:
        """Set up the rail named *given* and add it to the project.

        *role* is "rail", "earth", "line" or "neutral", and picks the fixed
        hint when the name is wrong. A name that is not a non-empty str is a
        `rail-name` error, and the rail gets a stand-in name in angle
        brackets, such as `<1>`. A name with a colon is a `name-colon`
        warning, and the rail keeps the name. Two rails that the file names
        alike in text are a `duplicate-tag` finding. *lines* are the names
        that the file writes for the lines of the neutral's own supply.
        """
        project = current()
        self.earth = earth
        self.neutral = role == "neutral"
        self.where = at
        # A rail declared outside every block has no location, and the recorder reports nothing.
        # That is no mistake, because an incoming line can come from outside every panel.
        self.location: Location | None = project._locations[-1] if project._locations else None
        self.voltage: Voltage | None = None
        self.to_neutral: Voltage | None = None
        self.supply_names: tuple[str, ...] = ()
        examples = {
            "rail": 'Rail("L1")',
            "earth": 'Rail("PE", earth=True)',
            "line": 'Rail.supply("L1", "L2", volts="480vac")',
            "neutral": 'neutral="N"',
        }
        if spoiled(given):
            # A finding reports the name already. The rail is left out, with every row
            # that names it.
            self._written, self.name, self._dead = None, "<?>", True
            return
        # The name as the file writes it, or None for a name that is not text. Two rails
        # whose names are not text share a stand-in, but they are not declared twice.
        self._written = given if isinstance(given, str) and given.strip() else None
        if self._written is None:
            self.name = f"<{shown(given)}>"
            whom = {"line": "each line", "neutral": "the neutral"}.get(role, "the rail")
            hint = f"give {whom} a name in quotes, such as {examples[role]}"
            token = "neutral=" if role == "neutral" else '""' if given == "" else shown(given)
            label = f"{shown(given)} is not a rail name"
            project.report("rail-name", site(at, label, token), hint=hint)
            project.rails.append(self)
            return
        written = self.name = self._written
        project.report_colon(written, at, f'"{written}"', examples[role])
        for other in project.rails:
            if other._written == written:
                token = f'"{written}"'
                if role == "neutral" and written in lines:
                    project.report(
                        "duplicate-tag",
                        site(at, "the neutral has the name of a line", "neutral="),
                        hint="give the neutral a name that no line of its supply has",
                    )
                    break
                project.report(
                    "duplicate-tag",
                    site(at, token=token),
                    site(other.where, token=token),
                    problem=f"The rail {written} is declared twice.",
                    hint="declare each rail once, and use the same name everywhere",
                )
                break
        project.rails.append(self)

    @classmethod
    def supply(
        cls, *lines: str, neutral: str | None = None, volts: object = None
    ) -> tuple[Rail, ...]:
        """Declare the rails of one supply, and return them: the lines, then the neutral.

        `L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N",
        volts="208y/120vac")`. `volts=` is the voltage between two lines,
        and a long form also gives the voltage from a line to the neutral
        (`supply_voltage()`). With one line, a short form is the voltage to
        the neutral too. A load sees a voltage only between rails of one
        supply. A voltage that doesn't fit the supply is a `rating-value`
        finding, and the lines then have no voltage. A supply with no lines
        is a `rail-supply` finding. A name that is not a non-empty str is a
        `rail-name` finding, and a name with a colon is a `name-colon`
        finding. A name used twice is a `duplicate-tag` finding.
        """
        at = where()
        rails = []
        for given in lines:
            rails.append(cls.__new__(cls))
            rails[-1]._declare(given, "line", at)
        if neutral is not None:
            written = [rail._written for rail in rails if rail._written is not None]
            rails.append(cls.__new__(cls))
            rails[-1]._declare(neutral, "neutral", at, lines=written)
        names = tuple(rail.name for rail in rails)
        for rail in rails:
            rail.supply_names = names
        if not lines:
            current().report(
                "rail-supply",
                site(at, "a supply with no lines"),
                hint='name each line before neutral=, as in Rail.supply("L", neutral="N", '
                'volts="120vac")',
            )
            return tuple(rails)
        read = accepted(supply_voltage(volts, len(lines), neutral is not None), at)
        if read is not None:
            for rail in rails[: len(lines)]:
                rail.voltage, rail.to_neutral = read.line, read.neutral
        return tuple(rails)

    def __repr__(self) -> str:
        return f"Rail({self.name!r}, earth=True)" if self.earth else f"Rail({self.name!r})"

    def __invert__(self) -> Rail:
        misused_point(self.name, "rail", None)
        return self

    def __call__(self, *labels: object) -> Rail:
        misused_point(self.name, "rail", labels)
        return self


SUPPLY_HINT = (
    "remove volts= and neutral= from Rail(), and state the supply's voltage and neutral "
    'with Rail.supply, such as L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", '
    'volts="480y/277vac")'
)
"""The fixed hint of `rail-supply` on `Rail()`. Its example builds with no finding."""


def _rail_call(earth: object, neutral: object, volts: object) -> list[tuple[str, str, str, str]]:
    """Return a finding for each wrong keyword of `Rail(...)`, as (code, token, label, hint).

    `earth=` and `neutral=` that are not a bool are `rating-value`
    findings. On an earth rail, `volts=` is a `rating-value` finding and
    `neutral=True` is a `rail-supply` finding, and each hint says to remove
    the keyword. On any other rail, `volts=` and `neutral=True` give one
    `rail-supply` finding with `SUPPLY_HINT`. No hint is built from the
    values in the call.
    """
    found = []
    if not isinstance(earth, bool):
        hint = "write earth=True" if earth else "remove earth="
        found.append(("rating-value", "earth=", f"earth={shown(earth)} is not a bool", hint))
    if not isinstance(neutral, bool):
        label = f"neutral={shown(neutral)} is not a bool"
        found.append(("rating-value", "neutral=", label, "remove neutral="))
        neutral = False
    if earth:
        if volts is not None:
            found.append(
                ("rating-value", "volts=", "an earth rail has no voltage", "remove volts=")
            )
        if neutral:
            label = "an earth rail is not a neutral"
            found.append(("rail-supply", "neutral=", label, "remove neutral="))
    elif volts is not None or neutral:
        token = "volts=" if volts is not None else "neutral="
        label = "only Rail.supply states a voltage or a neutral"
        found.append(("rail-supply", token, label, SUPPLY_HINT))
    return found


WIRES = 2
"""How many wires a terminal accepts when neither the drawing nor its part says (#87, #95, #168)."""

TerminalKind = Literal["plain", "fuse", "disconnect", "ground"]
"""What a terminal part is: a plain feed-through, a fuse, a disconnect or a ground terminal."""

# The ratings that a part class of `Terminals` may state in its body (decisions #232).
_TERMINAL_RATINGS = ("wires", "levels", "kind", "jumpers", "amps")


@dataclass(frozen=True)
class TerminalPart:
    """What the part class of a strip item states about its part (decisions #232).

    `part`, `maker` and `catalog` are the facts of #209. `generic` is the
    first class up the MRO that states no part number, such as "Terminals".
    `part_class` is the class's module and qualified name. `wires` is how
    many wires the terminal accepts, `levels` how many levels it has, `kind`
    what it is, and `amps` the current that it carries. `jumpers` lists each
    jumper bar that fits it as its number of poles and its part number,
    from the shortest. Each rating is None, or empty, when the class doesn't
    state it. `part_at` and `wires_at` are where the class states `part`
    and `wires`, for a finding.
    """

    part: str
    maker: str | None
    catalog: str | None
    generic: str
    part_class: str
    wires: int | None = None
    levels: int | None = None
    kind: TerminalKind | None = None
    amps: float | None = None
    jumpers: tuple[tuple[int, str], ...] = ()
    part_at: Where | None = None
    wires_at: Where | None = None


@dataclass(frozen=True)
class PartLine:
    """The part number that a part class of a strip or a cable states, and where (decisions #210).

    `part_class` is the key of the class that states it (`device.class_key`).
    `part_at` is the `part = "..."` line, or None when it can't be found.
    The check `part-twice` reads it.
    """

    part: str
    part_class: str
    part_at: Where | None


def _note_part(cls: type[Strip | Cable]) -> None:
    """Set `_part_line` of *cls* when its body states `part`. A subclass that keeps it inherits it.

    The class's module is loaded while its body runs, so its file can be read here.
    """
    if "part" in vars(cls):
        part = vars(cls)["part"]
        cls._part_line = (
            None if part is None else PartLine(part, class_key(cls), line_of(cls, "part"))
        )


@dataclass(frozen=True)
class Bank:
    """Terminals of a strip that are jumpered together, so they are one point: `Bank("P", 6)`.

    The name is an attribute of the strip, such as `TB2.P`. A number is how
    many terminals there are. A list holds the marking of each one, and may
    repeat a marking: `Bank("N", [3] * 9)`. A strip item in place of the
    size gives the bank its terminals and their part: `Bank("P", KN_T12(10))`
    (decisions #232). Each terminal accepts the `wires` of its part, or two
    when it has no part or the part states none. `Bank("P", 6, wires=4)`
    sets another number.
    """

    name: str
    size: int | Sequence[int | str] | Terminals
    wires: int | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class Terminals:
    """Separate terminals of a strip: `Terminals(10)`, or `Terminals([12, 30, "GND"])`.

    A number is how many there are. A list holds the marking of each one.
    Each accepts the `wires` of its part, or two when the part states none.
    `Terminals(4, wires=4)` sets another number.

    A part class of a terminal is a subclass that states `part`, `maker` and
    `catalog` as a device's part class does (#209), and its ratings as plain
    class attributes (#232):

    - `wires`, how many wires each terminal accepts;
    - `levels`, how many levels the block has;
    - `kind`, one of "plain", "fuse", "disconnect" and "ground";
    - `jumpers`, the part number of each jumper bar that fits it, by its
      number of poles, such as `{2: "KN-2J12", 10: "KN-10J12"}`;
    - `amps`, the current that it carries.

    `KN_T12(10)` is ten separate terminals of that part, and
    `Bank("P", KN_T12(10))` is a bank of them. The class statement raises
    TypeError for a rating that does not parse.
    """

    size: int | Sequence[int | str]
    wires: int | None = field(default=None, kw_only=True)

    part: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    levels: ClassVar[int | None] = None
    kind: ClassVar[TerminalKind | None] = None
    jumpers: ClassVar[Mapping[int, str] | None] = None
    amps: ClassVar[float | None] = None
    # What the part class states, parsed at the class statement. None for a class with no part.
    _rated: ClassVar[TerminalPart | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        check_fact_texts(cls)
        cls._rated = _terminal_part(cls)


def _terminal_part(cls: type[Terminals]) -> TerminalPart | None:
    """Return what *cls* states about its part, or raise TypeError for a rating that is wrong.

    A class that sets its own `part` is another part, and it inherits none of
    the ratings of the class above it (#210). A class that keeps the part
    number of the class above it states no rating of its own.
    """
    own = vars(cls)
    stated = [name for name in _TERMINAL_RATINGS if name in own]
    annotated = inspect.get_annotations(cls)
    for name in _TERMINAL_RATINGS:
        if name in annotated:
            raise TypeError(
                f"{cls.__name__}.{name}: write it as a plain class attribute, such as "
                f"{name} = ..., with no annotation."
            )
    if "part" not in own:
        if stated and cls.part is None:
            raise TypeError(
                f"{cls.__name__}.{stated[0]}: the class states no part number. A rating "
                'describes one part, so write part = "..." in the class too.'
            )
        if stated:
            raise TypeError(
                f"{cls.__name__}.{stated[0]}: the class keeps the part number {cls.part}, so "
                "it keeps that part's ratings too. Write the rating in the class that states "
                "the part number, or give this class a part number of its own."
            )
        return cls._rated
    part = own["part"]
    if part is None:
        return None
    generic = next(c for c in cls.__mro__ if getattr(c, "part", None) is None)
    rated = TerminalPart(
        part=part,
        maker=cls.maker,
        catalog=own.get("catalog"),
        generic=generic.__name__,
        part_class=class_key(cls),
        wires=_count_rating(cls, "wires", own.get("wires")),
        levels=_count_rating(cls, "levels", own.get("levels")),
        kind=_kind_rating(cls, own.get("kind")),
        amps=_amps_rating(cls, own.get("amps")),
        jumpers=_jumpers_rating(cls, own.get("jumpers")),
        part_at=line_of(cls, "part"),
        wires_at=line_of(cls, "wires") if "wires" in own else None,
    )
    # A variant with its own part number states its own catalog text, or has none (#209).
    if "catalog" not in own:
        cls.catalog = None
    return rated


def _count_rating(cls: type, name: str, value: object) -> int | None:
    """Return *value* as a count above 0, or raise TypeError that names `cls.name`."""
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise TypeError(f"{cls.__name__}.{name}: {shown(value)} is not a whole number above 0.")
    return value


def _kind_rating(cls: type, value: object) -> TerminalKind | None:
    """Return *value* as a kind of terminal, or raise TypeError that lists the kinds."""
    if value is None:
        return None
    kinds = get_args(TerminalKind)
    for kind in kinds:
        if value == kind:
            return kind
    raise TypeError(
        f"{cls.__name__}.kind: {shown(value)} is not a kind of terminal. Write one of "
        + ", ".join(f'"{k}"' for k in kinds)
        + "."
    )


def _amps_rating(cls: type, value: object) -> float | None:
    """Return *value* as amps above 0, or raise TypeError that says why it isn't."""
    if value is None:
        return None
    read = number("amps", value)
    if isinstance(read, Wrong):
        raise TypeError(f"{cls.__name__}.amps: {shown(value)} is not a number of amps above 0.")
    return read


def _jumpers_rating(cls: type, value: object) -> tuple[tuple[int, str], ...]:
    """Return each jumper bar of *value* as its poles and its part number, from the shortest.

    Raise TypeError when *value* is not a dict from a number of poles, 2 or
    more, to a part number.
    """
    if value is None:
        return ()
    example = 'such as jumpers = {2: "KN-2J12", 10: "KN-10J12"}'
    if not isinstance(value, Mapping) or not value:
        raise TypeError(
            f"{cls.__name__}.jumpers: write a dict from the number of poles of each bar to its "
            f"part number, {example}."
        )
    bars: list[tuple[int, str]] = []
    for poles, part in value.items():
        if type(poles) is not int or poles < 2:
            raise TypeError(
                f"{cls.__name__}.jumpers: {shown(poles)} is not a number of poles. A bar joins "
                f"2 terminals or more, {example}."
            )
        if not isinstance(part, str) or not part.strip():
            raise TypeError(
                f"{cls.__name__}.jumpers: the {poles}-pole bar needs its part number as text, "
                f"{example}."
            )
        bars.append((poles, part))
    return tuple(sorted(bars))


@dataclass(frozen=True)
class BankRec:
    """A bank as a strip records it.

    `marks` holds the marking of each terminal, in order. `wires` is how many
    wires each terminal accepts. It is infinite after a mistake in `wires=`.
    `part` is what the part class of its terminals states, or None.
    """

    name: str
    marks: tuple[int | str, ...]
    wires: float
    part: TerminalPart | None = None


@dataclass(frozen=True)
class Comb:
    """A comb that joins the bank before it to the bank after it. It has no terminal number."""


@dataclass(frozen=True)
class Spare:
    """A terminal that `.spare()` marks, because one of its sides is empty on purpose.

    `part` is the part of a separate terminal, such as "[6]". For a terminal
    of a bank, it is the bank's name. `terminal` is the id of a terminal of a
    bank, such as TB:6.3. It is None for a separate terminal.
    A row element names the terminal when its part and its terminal are these
    two. `text` is how a row names the terminal, such as `TB[6]`. `where` is
    the place of the marking in the `.spare()` call. `token` is how the call
    writes it.
    """

    part: str
    terminal: TerminalId | None
    text: str
    where: Where
    token: str


class TerminalRef(Ref):
    """One terminal or bank, as a row names it: `TB4[9]`, `TB4.GND` or `TB2.P`."""

    __slots__ = ()
    kind: ClassVar[str] = "terminal"

    def __call__(self, *labels: object) -> Ref:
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
        return part_name(self.device._rec.tag, self.key)

    @property
    def terminal(self) -> TerminalId | None:
        return TerminalId(self.device._rec.tag, self.mark)


NOTE_HINT = "remove note=. It says what to do with a spare conductor: a core of a Cable, or a lead of a cordset or a pigtail"
"""The hint for a `note=` on something that is no conductor (`spare-note`, decisions #236)."""


@dataclass(frozen=True)
class CoreSpare:
    """A core that `Cable.spare()` marks, and its note, or None when the call gives none.

    `part` is how a row names the core, such as "RD" or "[6]". `where` and
    `token` are for a caret: the place of the marking in the call, and how
    the call writes it.
    """

    part: str
    note: str | None
    where: Where
    token: str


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
    where: Where
    _rec: DeviceRec
    _keys: dict[int | str, str]
    _ref: ClassVar[type[TerminalRef]] = TerminalRef

    def __getattr__(self, name: str) -> Ref:
        if name.startswith("_") or ("_rec" not in self.__dict__ and not spoiled(self)):
            raise AttributeError(name)
        return self._dotted(name)

    @stands_in
    def _dotted(self, name: str) -> Ref:
        ref = self._find(name)
        if ref is None:
            self._wrong_name(name)
        return ref

    @overload
    def __getitem__(self, number: int | str) -> Ref: ...
    @overload
    def __getitem__(self, number: tuple[int, ...]) -> tuple[Ref, ...]: ...
    @stands_in
    def __getitem__(self, number: Any) -> Any:
        if isinstance(number, tuple) and all(type(n) is int for n in number):
            refs = [self._find(self._key_of(n)) for n in number]
            if all(ref is not None for ref in refs):
                return tuple(refs)
        elif type(number) in (int, str):
            key = self._key_of(number)
            ref = self._find(key)
            if ref is not None and (key.startswith("[") or self._names_place(number)):
                return ref
        self._wrong(number)

    def _key_of(self, marking: int | str) -> str:
        """Return the part of the place marked *marking*, or an empty string when there is none."""
        return self._keys.get(marking, "")

    def _names_place(self, number: object) -> bool:
        """Say whether *number* names a place by where it is, apart from its marking."""
        return False

    def _written(self, key: str) -> str:
        """Return how a row writes the part *key*, such as `TB[7]` or `TB.BN`."""
        return part_name(self.tag, key)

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

    def _colon_mark(self, project: RecordedProject, mark: str) -> None:
        """Add a `name-colon` warning when the marking *mark* of a terminal or a core has a colon."""
        fixed = mark.replace(":", "")
        first, _, last = mark.rpartition(":")
        printed = f"{self.tag}:{mark}"
        kind = self._ref.kind
        project.report_colon(
            mark,
            self.where,
            json.dumps(mark, ensure_ascii=False),
            json.dumps(fixed, ensure_ascii=False),
            label=f"the lock and the wire list print this {kind} as {printed}",
            hint=f'mark the {kind} without a colon, such as "{fixed}". {printed} reads like '
            f"the pin {last} of {self.tag}:{first}",
        )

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
            hint = f"write {lines_text([self._written(key) for key in keys])}"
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

    def __call__(self, *labels: object) -> Self:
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
    if name.startswith("_") or not name.isidentifier() or iskeyword(name) or _reads(owner, name):
        return None
    return name


def _reads(owner: object, name: str) -> bool:
    """Say whether a dot after *owner* reads *name* already, as `hasattr()` would.

    A dot that names nothing returns a stand-in with a finding
    (`device.stands_in`), so `hasattr()` can't tell.
    """
    if hasattr(type(owner), name) or name in vars(owner):
        return True
    if not isinstance(owner, Places) or "_rec" not in vars(owner):
        return False
    try:
        return owner._find(name) is not None
    except AttributeError:
        return False


def _listed(items: object) -> Sequence[object]:
    """Return the items of a strip's list, or nothing when *items* is not a list or tuple."""
    return items if isinstance(items, list | tuple) else ()


def _holds_stand_in(item: object) -> bool:
    """Say whether a strip item holds a stand-in, such as `Bank("P", KN_T12(TB.nope))`.

    A finding reports the stand-in already, so the strip reports nothing more
    (decisions #230).
    """
    if isinstance(item, Bank | Terminals):
        fields = [item.size, item.wires, *([item.name] if isinstance(item, Bank) else [])]
        return spoiled(fields) or (isinstance(item.size, Terminals) and _holds_stand_in(item.size))
    return False


@dataclass(frozen=True)
class ItemPlace:
    """Where a strip's call writes one item of its list, and each part of it that a finding marks.

    A finding about the item puts its caret on one of these spans, taken
    from the source's syntax tree, and never searches the line for text.
    `item` is the whole item. `name` is the class name that the item's call
    writes, and `wires` its `wires=` keyword. `inner`, `inner_name` and
    `inner_wires` are the same for the item inside a Bank, such as
    `KN_T12(10)` in `Bank("P", KN_T12(10))`. Each is None when the source
    doesn't write it there, as for an item that a variable holds.

    When the build can't find the list in the source, every span is the
    whole strip, and `lead` names the item in the label instead, such as
    "item 2 (TB:5-8): ". Two items with one mistake then keep two findings.
    """

    item: Where
    name: Where | None = None
    wires: Where | None = None
    inner: Where | None = None
    inner_name: Where | None = None
    inner_wires: Where | None = None
    lead: str = ""

    @property
    def the_inner(self) -> Where:
        """Return the span of the item inside the Bank, else of the whole item."""
        return self.inner or self.item


def _item_places(project: RecordedProject, name: str) -> list[ItemPlace]:
    """Return where the running call to *name* writes each item of its list.

    The list is the second argument, or the keyword `items=`. Return no
    places when the call can't be found, or for a list that `_places_of`
    can't read.
    """
    frame = user_frame()
    found = call_node(project, frame, name) if frame is not None else None
    if frame is None or found is None:
        return []
    source, call = found
    file = frame.f_code.co_filename
    given = call.args[1] if len(call.args) > 1 else None
    given = next((k.value for k in call.keywords if k.arg == "items"), given)
    return _places_of(given, lambda node: node_where(source, file, node))


def _class_item_places(cls: type[Strip]) -> list[ItemPlace]:
    """Return where the body of a strip part class writes each item of its `items` list."""
    owner = next((c for c in cls.__mro__ if "items" in vars(c)), Strip)
    found = None if owner is Strip else assigned_value(owner, "items")
    return [] if found is None else _places_of(*found)


def _places_of(
    given: ast.expr | None, at: Callable[[ast.expr | ast.keyword], Where]
) -> list[ItemPlace]:
    """Return the place of each item that the list *given* writes, with *at* placing a node.

    Return no places when *given* is not a list or a tuple written in place,
    or when it unpacks another list with `*`, because then its elements
    don't line up with the items.
    """
    if not isinstance(given, ast.List | ast.Tuple):
        return []
    if any(isinstance(node, ast.Starred) for node in given.elts):
        return []

    def maybe(node: ast.expr | ast.keyword | None) -> Where | None:
        return None if node is None else at(node)

    places = []
    for node in given.elts:
        inner = _argument(node, 1, "size")
        places.append(
            ItemPlace(
                item=at(node),
                name=maybe(node.func if isinstance(node, ast.Call) else None),
                wires=maybe(_keyword(node, "wires")),
                inner=maybe(inner),
                inner_name=maybe(inner.func if isinstance(inner, ast.Call) else None),
                inner_wires=maybe(_keyword(inner, "wires")),
            )
        )
    return places


def _argument(node: ast.expr | None, index: int, keyword: str) -> ast.expr | None:
    """Return the argument of the call *node* at *index*, or the one named *keyword*."""
    if not isinstance(node, ast.Call):
        return None
    given = node.args[index] if len(node.args) > index else None
    kw = _keyword(node, keyword)
    return kw.value if kw is not None else given


def _keyword(node: ast.expr | None, name: str) -> ast.keyword | None:
    """Return the keyword *name* of the call *node*, or None."""
    if not isinstance(node, ast.Call):
        return None
    return next((k for k in node.keywords if k.arg == name), None)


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

    A part class of a strip names a part that you buy, such as a ZIPLink
    module. It states `part`, `maker` and `catalog` as a device's part class
    does, and its terminals in `items`. A declaration with no list takes
    those. A declaration may give its own list, such as the marks of a
    label strip. That list must hold as many terminals as `items`. A class
    attribute `Attach(kind=...)` is a socket face that holds every terminal,
    numbered by its place on the strip from 1. A list that puts a terminal
    of the face in a bank is `strip-item`, because the plug meets each
    terminal on its own. `.mount()` puts a device's plug into the face, as
    `Device.mount` does, and a wire to a pin of that plug lands on the
    terminal under it. When a pre-made cable joins the face to a card, a
    declaration with no list marks each terminal with the name of the card
    pin that reaches it, as a ZIPLink label sheet does. A row may still
    name a terminal of a strip part by its number, as `ZL1[12]` names the
    terminal marked X1 (decisions #227).
    """

    part: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    items: ClassVar[Sequence[Bank | Terminals | Comb]] = ()
    _part_line: ClassVar[PartLine | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        check_fact_texts(cls)
        _note_part(cls)

    def __init__(self, tag: str, items: Sequence[Bank | Terminals | Comb] = ()) -> None:
        self.where = where()
        project = current()
        if spoiled([tag, items]) or any(_holds_stand_in(item) for item in _listed(items)):
            # A finding reports the value, and the strip is left out with no finding of its own.
            self._dead = True
            return
        if isinstance(tag, str):
            project.report_colon(tag, self.where, f'"{tag}"', f'Strip("{tag.replace(":", "")}")')
        self.tag = tag = project.stated_name(tag, self.where, example='Strip("TB1")')
        if not project._locations:
            # The build leaves the strip out, and every statement that names it.
            project.report(
                "outside-location",
                site(
                    self.where,
                    "declared outside a Location block, so nothing says where it is mounted",
                ),
                hint=f'declare it inside one: with MAIN: {py_name(tag)} = Strip("{tag}")',
            )
            self._dead = True
            return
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
        self._clear()
        # The terminals that `.spare()` marks, by their part and terminal (see `Spare`).
        self._spares: dict[tuple[str, TerminalId | None], Spare] = {}
        # Whether the declaration gives a list of its own, which a card's labels never replace.
        self._own_list = bool(items)
        # Whether the strip took a card's labels (`_take_card_labels`).
        self._labelled = False
        stated = type(self).items
        # Where the call writes each item of its list, so that a finding about one item points
        # at it. A list that the class states has its places in the class body.
        self._item_places = (
            _item_places(project, type(self).__name__) if items else _class_item_places(type(self))
        )
        parts = self._read(project, items or stated)
        if items and stated and _count(items) != _count(stated):
            project.report(
                "strip-item",
                site(
                    self.where,
                    f"{type(self).__name__} has {_count(stated)} terminals, and the list "
                    f"holds {_count(items)}",
                ),
                hint="mark each terminal of the part once, in order, or leave the list out",
            )
        self._rec = DeviceRec(
            tag=tag,
            type="Strip",
            description=None,
            part=type(self).part,
            location=self.location,
            options={},
            pins={name: part.pins[0] for name, part in parts.items()},
            parts=dict(parts),
            leads={},
            links=(),
            drawn_as=None,
            where=self.where,
            maker=type(self).maker,
            catalog=type(self).catalog,
        )
        self._fill_faces(project)
        project.strips.append(self)

    def _clear(self) -> None:
        """Set what `_read` fills from the list of the strip to empty."""
        self._banks: list[BankRec] = []
        self._combs: list[tuple[str, str]] = []
        # The wire limit of each separate terminal.
        self._wires: dict[str, int] = {}
        # What the part class states, for each separate terminal of an item that has one.
        self._terminal_parts: dict[str, TerminalPart] = {}
        # Whether each separate terminal has the number of its place.
        self._by_place = True
        self._keys = {}
        # How a row names each terminal of a bank, such as "N1" or '["1.1"]', by its marking.
        self._marks: dict[int | str, str] = {}
        # The bank and the marking of each such name.
        self._spots: dict[str, tuple[str, str]] = {}
        # The names in brackets of the bank markings that would share a name after a dot.
        self._alike: dict[str, list[str]] = {}
        # The part of each separate terminal, and the bank and the marking of each terminal in a
        # bank, by place.
        self._places: dict[int, str] = {}
        self._banked: dict[int, str] = {}
        self._bank_marks: dict[int, int | str] = {}
        # The part of each card label that a row writes after a dot, such as "[14]" for X3.
        self._dots: dict[str, str] = {}

    def _names_place(self, number: object) -> bool:
        """Say whether *number* names a terminal of a strip part by its place.

        A number in brackets names the place of a strip part's terminal,
        the number printed on the part, whatever its marking. So `ZL1[12]`
        names the terminal marked X1, and a marking is named after a dot,
        such as `ZL1.X1` (decisions #227).
        """
        return bool(type(self).items) and type(number) is int

    def _take_card_labels(self, project: RecordedProject) -> None:
        """Mark each terminal with the name of the card pin that a breakout cable takes to it.

        A ZIPLink module marks its terminals as the label sheet of the card
        does, such as C1, X1 and X2 for a C0-10DD2E-D, with no list in the
        declaration. The names are the card's own pin names, which its part
        class states. A terminal that no pin reaches keeps its number. A
        list in the declaration wins (decisions #227).

        Each `.mount()` call runs this on every strip, so the labels come
        with the call that joins the strip to the card, whichever of the
        calls that is. A label changes only what the terminal prints and
        the name after a dot. Its part keeps the place in brackets, such
        as "[14]" for X3, so a row that named `ZL1[14]` before the labels
        still lands on that terminal.
        """
        stated = type(self).items
        if self._own_list or len(stated) != 1 or not isinstance(stated[0], Terminals):
            return
        if self._labelled:
            return
        labels = self._card_labels()
        if not labels:
            return
        self._labelled = True
        marking = {key: mark for mark, key in self._keys.items()}
        # A card pin named by a number, such as 5 on a 16-point card, marks its terminal with
        # that number. A row names that terminal by its place, as it names any terminal of a
        # strip part in brackets.
        marks: dict[str, int | str] = {
            key: marking[key] if label is None else int(label) if label.isdecimal() else label
            for place, key in self._places.items()
            for label in (labels.get(place),)
        }
        texts = Counter(str(mark) for mark in marks.values())
        if clash := sorted(text for text, n in texts.items() if n > 1):
            project.report(
                "strip-item",
                site(self.where, f"the card's labels and the strip's numbers both mark {clash[0]}"),
                hint=f"give {self.tag} a list of its own with Terminals([...])",
            )
            return
        self._keys = {mark: key for key, mark in marks.items()} | {
            mark: key for mark, key in self._keys.items() if key not in marks
        }
        for key, mark in marks.items():
            pin = Pin(key, label=str(mark))
            self._rec.parts[key] = Terminal(pin)
            self._rec.pins[key] = pin
            name = dot_name(self, mark) if isinstance(mark, str) else None
            if name is not None:
                self._dots[name] = key

    def _card_labels(self) -> dict[int, str]:
        """Return the name of the card pin that reaches each place, through a pre-made cable."""
        labels: dict[int, str] = {}
        place_of = {key: place for place, key in self._places.items()}
        for pair in self._rec.faces.values():
            cable = pair.plug
            if pair.socket is not self._rec or not cable.premade:
                continue
            for key, cable_pin in pair.pins():
                for other in cable.faces.values():
                    if other.socket is not cable or other.plug.premade:
                        continue
                    card = dict(other.pins()).get(cable_pin)
                    if card is not None and key in place_of:
                        labels[place_of[key]] = card
        return labels

    def _fill_faces(self, project: RecordedProject) -> None:
        """Give the strip each face that its class declares, with a pin at each place.

        A face numbers every terminal of the strip by its place on the
        strip, counting banks too, because the part fixes which pin of a
        plug meets which terminal. A terminal of a bank is not a point of
        its own, so no pin of the face meets it, and the build reports
        `strip-item` (decisions #227).
        """
        faces = _faces(type(self))
        if not faces:
            return
        places = sorted(self._places)
        for name, face in faces.items():
            made = Attach(
                *(self._places[p] for p in places),
                kind=face.kind,
                plug=face.plug,
                numbers=[str(p) for p in places],
            )
            made.attr = name
            self._rec.attach[name] = made
        for bank, spots in _by_bank(self._banked).items():
            numbers = ", ".join(map(str, spots))
            project.report(
                "strip-item",
                site(
                    self.where,
                    f"{type(self).__name__} takes a plug on each terminal, and the list puts "
                    f"terminals {numbers} in bank {bank}",
                ),
                hint="list the part's terminals with Terminals(...), and join them with wires "
                "where they share a point",
            )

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
        found = self._item_places
        places = found if len(found) == len(listed) else []
        parts: dict[str, Terminal] = {}
        # A marking that repeats has one warning for its colon.
        colons: set[str] = set()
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
            # A bank of terminals of a part, such as Bank("P", KN_T12(10)), takes its size and
            # its part from the item inside. Its wires= goes on the Bank (decisions #232).
            inner = (
                item.size if isinstance(item, Bank) and isinstance(item.size, Terminals) else None
            )
            size = inner.size if inner is not None else item.size
            # A finding about the item points at the item. When the source can't be read, it
            # points at the strip, and its label names the item.
            place = (
                places[i]
                if places
                else ItemPlace(self.where, lead=self._lead(i, item, size, number))
            )
            if isinstance(item, Bank) and inner is not None:
                self._check_inner(project, item, inner, place)
            source = inner if inner is not None else item if isinstance(item, Terminals) else None
            rated = type(source)._rated if source is not None else None
            declared = item.wires
            wires = self._wires_of(project, declared, rated, source, place)
            if rated is not None and source is not None:
                if inner is not None:
                    kind_at = place.inner_name or place.the_inner
                else:
                    kind_at = place.name or place.item
                self._check_kind(project, rated, type(source).__name__, kind_at, place.lead)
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
            for mark in marks:
                if isinstance(mark, str) and mark not in colons:
                    colons.add(mark)
                    self._colon_mark(project, mark)
            counted = wires is not None
            if not counted:
                wrong(
                    f"{declared!r} is not a number of wires",
                    "write how many wires each terminal accepts, such as wires=4",
                )
            spots = range(number, number + len(marks))
            number += len(marks)
            if isinstance(item, Bank):
                self._banked |= dict.fromkeys(spots, item.name)
                self._bank_marks |= dict(zip(spots, marks, strict=True))
            if isinstance(item, Terminals):
                self._by_place &= list(marks) == list(spots)
                for at, mark in enumerate(marks):
                    again = str(mark) in map(str, marks[:at])
                    key = self._mark(mark, wrong, "remove one of them" if again else clash)
                    if key is None:
                        continue
                    parts[key] = Terminal(Pin(key, label=str(mark)))
                    self._places[spots[at]] = key
                    if wires is not None:
                        self._wires[key] = wires
                    if rated is not None:
                        self._terminal_parts[key] = rated
            elif any(part.bank and name == item.name for name, part in parts.items()):
                wrong(f"two banks called {item.name}", "give each bank its own name")
            elif self._add(item.name, item.name, wrong, clash):
                if not _bank_name(item.name) or _reads(self, item.name):
                    # `TB2.P` could not name the bank. The bank stays, so that a row that
                    # names one of its terminals by number adds no second finding.
                    hint = 'use a short Python name for the bank, such as Bank("P", 6)'
                    if item.name == "spare":
                        hint = "give the bank another name, because .spare() already uses that name"
                    wrong(f"a bank can't be called {item.name!r}", hint)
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
                self._banks.append(
                    BankRec(item.name, own, wires if wires is not None else math.inf, rated)
                )
        self._check_banks({name for name, part in parts.items() if part.bank}, wrong, clash)
        # A bank that has a mistake of its own is not in the list, and its comb joins nothing.
        banks = {bank.name for bank in self._banks}
        self._combs = [pair for pair in self._combs if set(pair) <= banks]
        return parts

    def _lead(self, i: int, item: Bank | Terminals, size: object, number: int) -> str:
        """Return how a label names item *i* of the list, when its caret can only mark the strip.

        A bank is named by its name, such as "item 2 (TB.P): ". A counted item
        is named by its terminals, which start at *number*: "item 3 (TB:5-8): ".
        """
        if isinstance(item, Bank):
            return f"item {i + 1} ({self.tag}.{item.name}): "
        if type(size) is int and size > 1:
            return f"item {i + 1} ({self.tag}:{number}-{number + size - 1}): "
        if type(size) is int and size == 1:
            return f"item {i + 1} ({self.tag}:{number}): "
        return f"item {i + 1}: "

    def _wires_of(
        self,
        project: RecordedProject,
        declared: object,
        rated: TerminalPart | None,
        source: Terminals | None,
        place: ItemPlace,
    ) -> int | None:
        """Return how many wires each terminal of an item accepts, or None for a wrong `wires=`.

        *declared* is what the item writes in `wires=`, or None. The item's
        value replaces the rating of the part, and the build warns
        `rating-differs` when the two differ, as it does for a device
        (#210). With neither, a terminal accepts two (#168, #232). *place* is
        where the strip's list writes the item, for the caret.
        """
        if declared is None:
            return rated.wires if rated is not None and rated.wires is not None else WIRES
        if type(declared) is not int or declared < 1:
            return None
        if rated is not None and rated.wires is not None and declared != rated.wires:
            name = type(source).__name__
            label = f"{place.lead}wires={declared}, but {name} states {rated.wires}"
            frames = [site(place.wires or place.item, label)]
            if rated.wires_at is not None:
                frames.append(site(rated.wires_at, f"{name} states {rated.wires}"))
            project.report(
                "rating-differs",
                *frames,
                hint=f"the build reads the drawing's value; remove wires= to use the value of "
                f"{name}, or correct {name} if the part's sheet gives the drawing's value",
                level="warning",
            )
        return declared

    def _check_inner(
        self, project: RecordedProject, bank: Bank, inner: Terminals, place: ItemPlace
    ) -> None:
        """Report what the item inside a Bank may not say: its own `wires=`, or no part (#232).

        A bank holds a strip item only to give its terminals a part, so
        `Bank("P", Terminals(4))` is `Bank("P", 4)` written another way. The
        wires of a bank are written on the Bank, so each value has one place.
        *place* is where the strip's list writes the Bank.
        """
        name = type(inner).__name__
        if inner.wires is not None:
            written = f"wires={inner.wires!r}"
            project.report(
                "strip-item",
                site(
                    place.inner_wires or place.the_inner,
                    f"{place.lead}{written} on the item inside the Bank",
                ),
                hint=f'write it on the Bank: Bank("{bank.name}", {name}(...), {written})',
            )
        if type(inner)._rated is None:
            project.report(
                "strip-item",
                site(
                    place.inner_name or place.the_inner,
                    f"{place.lead}{name}(...) inside a Bank states no part",
                ),
                hint=f'write Bank("{bank.name}", {inner.size!r}), or put a part class of '
                "terminals inside the Bank",
            )

    def _check_kind(
        self, project: RecordedProject, rated: TerminalPart, name: str, at: Where, lead: str
    ) -> None:
        """Warn when the part of an item is a fuse or a disconnect, which the build draws as plain.

        A plain terminal is one point. A fuse or a disconnect sits between its
        two sides, and the build does not model that yet (decisions #232). *at*
        is where the strip's list writes the item. *lead* starts the label,
        as `ItemPlace.lead` says.
        """
        if rated.kind not in ("fuse", "disconnect"):
            return
        label = f"{lead}{name} is a {rated.kind} terminal, and the build treats it as a plain one"
        project.report(
            "strip-kind",
            site(at, label),
            hint=f"{rated.kind} terminals are not built yet: draw the {rated.kind} as a device, "
            "such as Fuse(...), and land its wires on plain terminals",
            level="warning",
        )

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
        if isinstance(marking, int) and self._names_place(marking):
            if marking in self._bank_marks:
                return self._marks.get(self._bank_marks[marking], "")
            return self._places.get(marking, "")
        if isinstance(marking, str) and marking in self._dots:
            # A card's label is named after a dot, so brackets do not name it.
            return marking
        return self._marks.get(marking) or super()._key_of(marking)

    def _find(self, key: str) -> Ref | None:
        if key in self._spots and key not in self._rec.parts:
            bank, text = self._spots[key]
            return BankTerminalRef(self, bank, key, text)
        return super()._find(self._dots.get(key, key))

    def _found(self) -> dict[str, str]:
        spots = {key: key for key in self._spots}
        dots = {name: name for name in self._dots}
        marks = {str(m): key for m, key in self._marks.items()}
        return super()._found() | spots | marks | dots

    def _row_name(self, key: str) -> str:
        """Return how a row names the part *key*: `ZL1.X3` for a card's label, else `ZL1[14]`."""
        names = [name for name, part in self._dots.items() if part == key]
        return part_name(self.tag, names[0]) if names else self._written(key)

    def _written(self, key: str) -> str:
        """Return how brackets name the part *key*: on a strip part, by its place (#227, #233).

        A strip part with its own list marks its terminal 5 as 105, say. Its
        part is "[105]", but `TB[105]` names place 105, so this returns `TB[5]`.
        """
        place = self._place_of(key)
        return part_name(self.tag, key if place is None else f"[{place}]")

    def _place_of(self, key: str) -> int | None:
        """Return the place that a number names as the terminal *key* on a strip part, or None.

        A number names a place on a strip part, in brackets and in `.spare()`
        alike. Anywhere else, or for a bank as a whole, this returns None.
        """
        if not type(self).items:
            return None
        places = sorted(self._places.keys() | self._bank_marks.keys())
        return next((place for place in places if self._key_of(place) == key), None)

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
                f"write {' or '.join(self._written(key) for key in keys)}",
            )
        if _faces(type(self)) and not self._own_list and not self._labelled:
            # The card's labels come with the mount that joins the strip to the card (#227).
            first, last = sorted(self._places)[0], sorted(self._places)[-1]
            tag = py_name(self.tag)
            self._unknown(
                f".{name}",
                where(),
                f"mount the cable and its card on {tag} before this row, so that its terminals "
                f"take the card's labels, or name the terminal by its place, {tag}[{first}] "
                f"to {tag}[{last}]",
            )
        super()._wrong_name(name)

    def mount(self, *devices: Any, **faces: Any) -> Self:
        """Mount devices on a face of this strip, as `Device.mount` does: `ZL1.mount(...)`.

        Only a strip whose class declares a face takes a device (decisions
        #227). Mount the device before a row names the strip, because the
        mount may mark the terminals with a card's labels.
        """
        mount_on(self, devices, faces)
        return self

    def spare(self, *markings: int | str, note: object = None) -> Self:
        """Mark terminals that have one side empty on purpose: `TB.spare(6, "6.3")`.

        Each marking names a separate terminal or one terminal of a bank, as
        the strip's list writes it. A row may start from a marked terminal
        that no row feeds, and end on one that no row starts from. The build
        never picks a marked terminal for a row. A mistake in a marking is a
        finding, and the call goes on to the next marking. A terminal is no
        conductor, so a *note* is a `spare-note` finding (decisions #236).
        """
        if spoiled(self):
            return self
        project = current()
        at = where()
        if project.note(note, at) is not None:
            project.report(
                "spare-note",
                site(at, "a terminal takes no note", "note="),
                hint=NOTE_HINT,
            )
        if not markings:
            listed = self._spare_marks()
            example = _token(self._as_written(listed[0])) if listed else "6"
            project.report(
                "pin-what",
                site(at, "names no terminal"),
                hint="write the marking of each terminal that has one side empty, such as "
                f"{py_name(self.tag)}.spare({example})",
            )
        places = _arg_places(project, "spare", len(markings))
        for marking, place in zip(markings, places, strict=True):
            spare = self._spare(project, marking, place or at)
            if spare is not None:
                self._spares.setdefault((spare.part, spare.terminal), spare)
        return self

    def _spare(self, project: RecordedProject, marking: object, at: Where) -> Spare | None:
        """Return the terminal that `.spare()` names with *marking*, or None after a finding."""
        token = marking.text if isinstance(marking, TerminalRef) else _token(marking)

        def wrong(code: str, label: str, hint: str) -> None:
            project.report(code, site(at, label, token), hint=hint)

        # `TB.spare(TB[2])` names the terminal itself, and the fix is its marking.
        if isinstance(marking, TerminalRef) and marking.device is self:
            if isinstance(marking, BankTerminalRef):
                listed = [m for m in self._spare_marks() if str(m) == marking.mark]
            else:
                listed = [m for m, key in self._keys.items() if key == marking.part]
                listed = listed if marking.part in self._rec.separate else []
            if listed:
                written = _token(self._as_written(listed[0]))
                wrong("pin-what", "a terminal, not its marking", f"write {written}")
                return None
        if (
            isinstance(marking, bool)
            or not isinstance(marking, int | str)
            or not str(marking).strip()
        ):
            hint = 'write the marking as a number or a string, such as 6 or "GND"'
            if isinstance(marking, float):
                hint = 'write a marking that has a dot in quotes, such as "6.3"'
            wrong("pin-what", "can't name a terminal", hint)
            return None
        parts = self._rec.parts
        # On a strip part a number names a place, as in brackets, whether a bank holds it or not.
        place = self._names_place(marking)
        key = self._places.get(marking) if place else self._keys.get(marking)
        mark = self._bank_marks.get(marking) if place else marking
        if key is not None and key in self._rec.separate:
            return Spare(key, None, self._written(key), at, token)
        if mark is not None and mark in self._marks:
            key = self._marks[mark]
            name, text = self._spots[key]
            bank = next(b for b in self._banks if b.name == name)
            if bank.marks.count(mark) == 1:
                return Spare(name, TerminalId(self.tag, text), self._written(key), at, token)
            wrong(
                "pin-what",
                f"{bank.marks.count(mark)} terminals of {part_name(self.tag, name)} are marked {text}",
                "give the terminal that has one side empty a marking of its own",
            )
            return None
        if key is not None and key in parts:
            bank = next((b for b in self._banks if b.name == key), None)
            own = [m for m in bank.marks if bank.marks.count(m) == 1] if bank else []
            hint = "give one terminal of the bank a marking of its own"
            if own:
                hint = f"mark one terminal of the bank: {_runs(list(map(self._as_written, own)))}"
            wrong(
                "pin-what",
                f"{part_name(self.tag, key)} is a bank, and .spare() marks one terminal",
                hint,
            )
            return None
        listed = self._spare_marks()
        # A marking may be written in the wrong way, such as "6" for 6.
        alike = [m for m in listed if str(m) == str(marking)]
        if alike:
            hint = f"write {_token(self._as_written(alike[0]))}"
        elif listed:
            hint = f"mark one of its terminals: {_runs(list(map(self._as_written, listed)))}"
        else:
            hint = self._use()
        missing = f"no place {token}" if place else f"no terminal marked {token}"
        wrong("unknown-part", f"{self.tag} has {missing}", hint)
        return None

    def _as_written(self, marking: int | str) -> int | str:
        """Return what `.spare()` reads as the terminal marked *marking*.

        On a strip part, a number names a place, not a marking. So when a
        card's labels mark terminal 14 as 3, a hint writes 14 for it, and
        never 3, which names terminal 3 (decisions #227, #233).
        """
        if not self._names_place(marking):
            return marking
        place = self._place_of(self._marks.get(marking) or self._keys.get(marking, ""))
        return marking if place is None else place

    def _spare_marks(self) -> list[int | str]:
        """Return the markings that `.spare()` accepts: the separate terminals, then the banks.

        A marking that several terminals of a bank share is not one of them.
        """
        found = [m for m, key in self._keys.items() if key in self._rec.separate]
        for bank in self._banks:
            found += [m for m in bank.marks if m in self._marks and bank.marks.count(m) == 1]
        return found

    def _method_hint(self) -> str:
        """Return the hint for `TB.spare`, the method, where a terminal goes."""
        key = self._key_of("spare")
        if self._find(key) is not None:
            return f"write {self._written(key)}"
        return self._use()

    def _use(self, each: str = "") -> str:
        """Return what to write in place of a name that the strip does not have."""
        name = py_name(self.tag)
        if not self._rec.parts:
            return f'list its terminals: {name} = Strip("{self.tag}", [Terminals(10)])'
        numbers = self._rec.separate
        # A bank whose name a dot can't write has a finding of its own, and the hint skips it.
        runs = [
            f"{name}.{bank.name}"
            for bank in self._banks
            if _bank_name(bank.name) and not hasattr(type(self), bank.name)
        ]
        # Brackets on a strip part name places, whatever the markings.
        if not self._by_place and not type(self).items:
            runs += [part_name(self.tag, key) for key in numbers]
        elif numbers:
            # Several Terminals() items can leave a gap that a bank fills.
            last = f" to {self._written(numbers[-1])}" if len(numbers) > 1 else ""
            runs.append(f"{self._written(numbers[0])}{last}")
        return f"name one terminal or bank{each}: {', '.join(runs)}"

    def __repr__(self) -> str:
        return f"Strip({self.tag!r})"


def _count(items: Sequence[Bank | Terminals | Comb]) -> int:
    """Return how many terminals *items* hold. An item with a mistake in its size counts none."""
    listed = list(items) if isinstance(items, list | tuple) else [items]
    sizes = [item.size for item in listed if isinstance(item, Bank | Terminals)]
    # A bank of a part holds the strip item whose size counts: Bank("P", KN_T12(4)).
    sizes = [size.size if isinstance(size, Terminals) else size for size in sizes]
    return sum(
        len(size) if _is_list(size) else size if type(size) is int and size > 0 else 0
        for size in sizes
    )


def _by_bank(banked: dict[int, str]) -> dict[str, list[int]]:
    """Return the places of each bank in *banked*, which maps a place to its bank."""
    found: dict[str, list[int]] = {}
    for place, bank in sorted(banked.items()):
        found.setdefault(bank, []).append(place)
    return found


def _faces(cls: type) -> dict[str, Attach]:
    """Return the faces that the strip class *cls* and its bases declare, by name."""
    found: dict[str, Attach] = {}
    for base in reversed(cls.__mro__):
        found |= {name: value for name, value in vars(base).items() if isinstance(value, Attach)}
    return found


def strip_method(item: object) -> tuple[str, str] | None:
    """Return the label and the hint for a method of a strip, such as `TB.spare`, in place of a terminal.

    It is None when *item* is not such a method.
    """
    if isinstance(item, MethodType) and isinstance(item.__self__, Strip):
        strip = item.__self__
        return f"{py_name(strip.tag)}.{item.__name__} is not a terminal", strip._method_hint()
    return None


def _bank_name(name: object) -> bool:
    return isinstance(name, str) and name.isidentifier() and not name.startswith("_")


def _token(marking: object) -> str:
    """Return how a drawing file writes *marking*: 6, or "6.3" with its quotes."""
    if isinstance(marking, int | str) and not isinstance(marking, bool):
        return json.dumps(marking, ensure_ascii=False)
    return repr(marking)


def _runs(markings: Sequence[int | str]) -> str:
    """Return *markings* as a hint lists them, with "1 to 4" for three or more numbers in a row."""
    out: list[str] = []
    run: list[int] = []

    def close() -> None:
        if len(run) > 2:
            out.append(f"{run[0]} to {run[-1]}")
        else:
            out.extend(map(str, run))
        run.clear()

    for marking in markings:
        if type(marking) is int and run and marking == run[-1] + 1:
            run.append(marking)
            continue
        close()
        if type(marking) is int:
            run.append(marking)
        else:
            out.append(_token(marking))
    close()
    return ", ".join(out)


class Cable(Places):
    """A multi-core cable between two locations, or a comms link between two ports.

    `cores` is how many cores the cable has, or a list of their markings.
    `cores=24` marks them 1 to 24. In a row, `CBL1[18]` names a core with a
    number, and `CBL3.BN` names a core with a name. `CBL2[1, 2, 3]` is short
    for the tuple `(CBL2[1], CBL2[2], CBL2[3])`.
    `ends` is two Locations (`ends=(MAIN, MACH)`) or two ports
    (`ends=(PLC1.ethernet, HMI1.ethernet)`). `shield` is the Location where
    a shield's drain is grounded. It must be one of the cable's two
    locations: a Location in `ends`, or the Location of a port's device.
    Any other value is a `cable-shield` finding, and the cable then has no
    shield. A `description` that is not text is a `text-value` finding, and
    the cable then has no description.

    A cable that you buy is a subclass that states the part facts of #209
    as plain class attributes: `part`, `maker` and `catalog`. It may state
    `cores` too, in the same forms as the keyword. If a declaration of
    such a class writes `cores=` as well, the build reports `cable-cores`
    and keeps the class's cores. The BOM prints the part facts on the
    cable's line (decisions #227).

    A rule decides between a `Cable` and a Device that you mount. If a
    connector fixes which core carries which pin, the piece is a Device
    that you mount, such as a `Cordset`. If a row chooses the core, it is
    a `Cable`.
    """

    _ref = CoreRef
    part: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    cores: ClassVar[int | Sequence[int | str] | None] = None
    _part_line: ClassVar[PartLine | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        check_fact_texts(cls)
        _note_part(cls)
        stated = vars(cls).get("cores")
        if stated is not None and not (type(stated) is int and stated > 0 or _is_list(stated)):
            raise TypeError(
                f"{cls.__name__}.cores: {stated!r} is not a number of cores or a list of them. "
                'Write how many cores the cable has, or list their markings: cores = ("BN", "BU").'
            )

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
        self.where = where()
        project = current()
        stated = type(self).cores
        self._cores = cores if stated is None else stated
        if stated is not None and cores is not None:
            project.report(
                "cable-cores",
                site(self.where, f"{type(self).__name__} states its cores", "cores="),
                hint=f"remove cores=, or declare a Cable that states none: Cable({tag!r}, ...)",
            )
        if isinstance(tag, str):
            project.report_colon(
                tag, self.where, f'"{tag}"', f'Cable("{tag.replace(":", "")}", ...)'
            )
        self.tag = tag = project.stated_name(tag, self.where, example='Cable("CBL1", ...)')
        self.description = project.text(
            description, self.where, example=f'Cable("{tag}", "Prox", ...)'
        )
        if project._locations:
            project.report(
                "cable-in-location",
                site(self.where, f"inside the Location block for {project._locations[-1].name}"),
                hint="declare it before or after the Location blocks; its ends= say where it runs",
            )
        self.ends: tuple[Location, Location] | tuple[Element, Element] | None = _ends(self, ends)
        self.shield = self._shield(project, shield)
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
        # The cores that `.spare()` marks, by how a row names them.
        self._spares: dict[str, CoreSpare] = {}
        self._keys: dict[int | str, str] = {}
        pins = self._read(project)
        self._rec = DeviceRec(
            tag=tag,
            type="Cable",
            description=self.description,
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

    def spare(self, *markings: int | str, note: object = None) -> Self:
        """Mark cores that no wire lands on: `W4.spare("RD", "WH", note="cut")`.

        Each marking names one core, as `cores=` writes it. *note* says what
        to do with the cores. The pages print it by the cable's capsule, and
        nothing reads a meaning into it. A core with no wire is a spare
        without this call, so a call with no *note* only states it. A
        mistake in a marking is a finding, and the call goes on to the next
        marking (decisions #236).
        """
        if spoiled(self):
            return self
        project = current()
        at = where()
        text = project.note(note, at)
        if not markings:
            example = next((_token(mark) for mark in self._keys), '"RD"')
            project.report(
                "pin-what",
                site(at, "names no core"),
                hint="write the marking of each spare core, such as "
                f"{py_name(self.tag)}.spare({example})",
            )
        places = _arg_places(project, "spare", len(markings))
        for marking, place in zip(markings, places, strict=True):
            core = self._spare_core(project, marking, place or at)
            if core is None:
                continue
            spare = CoreSpare(core, text, place or at, _token(marking))
            before = self._spares.setdefault(core, spare)
            if before.note is None:
                self._spares[core] = spare
            elif text is not None and before.note != text:
                name = part_name(self.tag, core)
                project.report(
                    "spare-note",
                    site(spare.where, f'the note "{text}"', spare.token),
                    site(before.where, f'the note "{before.note}"', before.token),
                    problem=f"{name} has two notes, and the pages print the first one.",
                    hint="give the core one note",
                )
        return self

    def _spare_core(self, project: RecordedProject, marking: object, at: Where) -> str | None:
        """Return how a row names the core that `.spare()` marks with *marking*, or None after a finding."""
        if spoiled(marking):
            return None
        if isinstance(marking, CoreRef) and marking.device is self:
            named = [mark for mark, key in self._keys.items() if key == marking.part]
            if named:
                project.report(
                    "pin-what",
                    site(at, "a core, not its marking", marking.text),
                    hint=f"write {_token(named[0])}",
                )
                return None
        if not isinstance(marking, int | str) or isinstance(marking, bool):
            project.report(
                "pin-what",
                site(at, "can't name a core", shown(marking)),
                hint='write the marking as a number or a string, such as 6 or "RD"',
            )
            return None
        if marking in self._keys:
            return self._keys[marking]
        # A marking may be written in the wrong way, such as "6" for 6.
        alike = [mark for mark in self._keys if str(mark) == str(marking)]
        if alike:
            hint = f"write {_token(alike[0])}"
        elif self._keys:
            hint = f"mark one of its cores: {_runs(list(self._keys))}"
        else:
            hint = self._use()
        token = _token(marking)
        project.report(
            "unknown-part", site(at, f"{self.tag} has no core marked {token}", token), hint=hint
        )
        return None

    def _shield(self, project: RecordedProject, shield: object) -> Location | None:
        """Return the Location that `shield=` names, or None when it names none or a wrong one.

        A value that is not a Location, or a Location that is not one of the
        cable's two locations, is a `cable-shield` finding. A cable whose
        `ends=` has a mistake has its own finding, so any Location passes.
        """
        if shield is None:
            return None
        if not isinstance(shield, Location):
            project.report(
                "cable-shield",
                site(self.where, f"{shown(shield)} is not a Location", "shield="),
                hint="name the Location where the drain is grounded, such as shield=MAIN",
            )
            return None
        if self.ends is None:
            return shield
        places = [end if isinstance(end, Location) else end.device.location for end in self.ends]
        if any(place is shield for place in places):
            return shield
        names = list(dict.fromkeys(place.name for place in places if place is not None))
        match names:
            case [first, second]:
                hint = f"ground the drain at {first} or at {second}, the two ends of the cable"
            case [only]:
                hint = f"ground the drain at {only}, where both ends of the cable are"
            case _:
                hint = "ground the drain at one end of the cable"
        project.report(
            "cable-shield",
            site(self.where, f"{shield.name} is not at either end of the cable", "shield="),
            hint=hint,
        )
        return None

    def _read(self, project: RecordedProject) -> dict[str, Pin]:
        """Return a pin for each core, by how a row names it: "[18]", "BN" or '["24V"]'."""

        def wrong(label: str, hint: str) -> None:
            project.report("cable-cores", site(self.where, label, "cores="), hint=hint)

        cores = self._cores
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
        for core in dict.fromkeys(c for c in cores if isinstance(c, str)):
            self._colon_mark(project, core)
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
        if isinstance(self._cores, int) and len(names) > 1:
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
    if spoiled(ends):
        # A finding reports the port already, and the cable has no ends.
        return None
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
