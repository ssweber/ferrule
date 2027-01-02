"""Declarations around the rows: the project, locations, rails and cables.

Each of these objects is both what the drawing file holds and what the
project records. Strips have a module of their own, `ferrule.strips`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import (
    Any,
    ClassVar,
    Self,
    TypeGuard,
)

from ferrule.class_facts import CABLE_FACTS, is_marking_list
from ferrule.colors import NoColor, color_of_marking, read_color
from ferrule.context import current, where
from ferrule.details import (
    DETAILS,
    EXAMPLES,
    Detail,
    Details,
    Gauge,
    LineValues,
    Value,
)
from ferrule.device import (
    Device,
    Ref,
    _arg_places,
    _class_statement,
    _in_body,
    _report_mistake,
    check_class_line,
    check_fact_texts,
    check_facts,
    mixin_keywords,
    read_class_gauge,
    read_statement,
    report_class,
    spoiled,
    to_element,
)
from ferrule.findings import Level, PartError, Where, count, site
from ferrule.hints import Code, Hint, Named, New, Words, spread
from ferrule.markings import (
    PartLine,
    Places,
    TerminalRef,
    _note_part,
    _runs,
    _token,
)
from ferrule.parts import Core, Pin
from ferrule.project import (
    DECLARE_EARTH,
    DeviceRec,
    Element,
    RecordedProject,
    TitleBlock,
    earth_rails,
    misused_point,
    part_name,
)
from ferrule.quantities import Voltage, accepted, shown, supply_voltage
from ferrule.truth import NoTruth

# The example in the hint of a `text-value` finding on each title-block keyword of `Project`.
_TITLE_EXAMPLES = {
    "description": "Bottling line, main panel",
    "company": "Smith Controls",
    "customer": "Acme Foods",
    "job": "1042",
    "drawing": "E-100",
    "drawn_by": "J. Smith",
    "date": "2026-12-17",
    "checked_by": "R. Jones",
}


class Project:
    """Name the drawing package and state its title block: `Project("Tumbler", job="1")`.

    The call sets the name and the title block of the project being
    recorded, and the build reads them from there. Without one, the name is
    the drawing file's stem. A test gives the object to `ferrule.Panel`.

    The keywords are the title-block data:
    a description of the panel, the company that made the drawing, the
    customer, the job number, the drawing number, who drew the
    drawing, its date, and who checked or approved it. Each is text. The
    cover prints all of them as written, and the title band of every other
    page prints all but the description and the company. A keyword that you
    leave out prints nothing. A value that is not text is a `text-value`
    finding, and the pages leave that keyword out.
    """

    def __init__(
        self,
        name: str,
        /,
        *,
        description: str | None = None,
        company: str | None = None,
        customer: str | None = None,
        job: str | None = None,
        drawing: str | None = None,
        drawn_by: str | None = None,
        date: str | None = None,
        checked_by: str | None = None,
    ) -> None:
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
        taken, here = project.file, self.where.file
        if taken is not None and os.path.realpath(taken) != os.path.realpath(here):
            file, other = Path(taken).name, Path(here).name
            project.report(
                "project-elsewhere",
                self.where,
                problem=f"The project is declared in {other}, and the drawing is {file}.",
                hint=f"write `drawing = Project(...)` in {file}. In a test, Panel(drawing) sees only "
                "the file with the `Project(...)` and what it imports",
                level="warning",
            )
        given = {
            "description": description,
            "company": company,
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
        return f"Project({self.name!r}{stated})"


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

    @property
    def code(self) -> Code:
        """The location in the code of a hint."""
        return Code(Named(self, self.name))

    def __repr__(self) -> str:
        return f"Location({self.name!r})"


class Rail(NoTruth):
    """A named point: an incoming line, a neutral or protective earth.

    A drawing declares a rail in one of two ways. `Rail.supply()` declares
    the lines of one supply and its neutral, with their voltage.
    `Rail.earth()` declares an earth rail: earth pins land on it, and
    supplies are bonded to it. The plain call `Rail(...)` is a `rail-kind`
    error whose hint shows both forms. The build leaves out the rail that
    the call returns, and every row that names it. A keyword that the form
    does not take is a finding too, and the build goes on without it.

    A rail declared inside a `Location` block is mounted there, where its
    bar is. A supply comes from there too. When no switch says `main=True`,
    the build reads the location to find the supplies from another panel. A
    rail declared outside every block has no location, and that is no
    mistake.

    A name that is not a non-empty str is a `rail-name` finding, and a name
    with a colon is a `name-colon` finding.
    """

    # `location` is the Location block that the rail is declared in, or None.
    #
    # A line keeps the voltage between two lines of its supply as `voltage`, and the voltage from
    # a line to the neutral as `to_neutral`. Only a long form, such as "480y/277vac" or
    # "120/240vac", sets `to_neutral`. On a supply with one line, the build reads a short form as
    # the voltage to the neutral too (`volts.to_neutral()`). `supply_names` names the rails of the
    # supply, lines first and then the neutral. It is empty on an earth rail. `details` holds the
    # color, the size and the kind that the supply states for the rail's wires, each with the
    # keyword that states it.

    def __init__(self, *given: object, **keywords: object) -> None:
        # The plain call takes any arguments, so that a mistake in it is a finding and
        # not a TypeError.
        at = where()
        current().report(
            "rail-kind",
            site(at, "Rail() does not say whether the rail is a supply or earth"),
            hint=KIND_HINT,
        )
        self._declare(None, "line", at, dead=True)

    def _declare(
        self, given: object, role: str, at: Where, *, lines: Sequence[str] = (), dead: bool = False
    ) -> None:
        """Set up the rail named *given* and add it to the project.

        *role* is "earth", "line" or "neutral", and picks the fixed hint
        when the name is wrong. Pass *dead* when a finding reports the rail
        already. The build then leaves the rail out, as it does for a
        spoiled name. A name that is not a non-empty str is a `rail-name`
        error, and the rail gets a stand-in name in angle brackets, such as
        `<1>`. A name with a colon is a `name-colon` warning, and the rail
        keeps the name. Two rails
        that the file names alike in text are a `duplicate-tag` finding.
        *lines* are the names that the file writes for the lines of the
        neutral's own supply.
        """
        project = current()
        self.is_earth = role == "earth"
        self.neutral = role == "neutral"
        self.where = at
        # A rail declared outside every block has no location, and the recorder reports nothing.
        # That is no mistake, because an incoming line can come from outside every panel.
        self.location: Location | None = project._locations[-1] if project._locations else None
        self.voltage: Voltage | None = None
        self.to_neutral: Voltage | None = None
        self.supply_names: tuple[str, ...] = ()
        self.details: dict[Detail, tuple[Value, LineValues]] = {}
        examples = {
            "earth": Code('Rail.earth("PE")'),
            "line": Code('Rail.supply("L1", "L2", volts="480vac")'),
            "neutral": Code('neutral="N"'),
        }
        if dead or spoiled(given):
            # A finding reports the name already. The rail is left out, with every row
            # that names it.
            self._written, self.name, self._dead = None, "<?>", True
            return
        # The name as the file writes it, or None for a name that is not text. Two rails
        # whose names are not text share a stand-in, but they are not declared twice.
        self._written = given if isinstance(given, str) and given.strip() else None
        if self._written is None:
            self.name = f"<{shown(given)}>"
            whom = {"line": "each line", "neutral": "the neutral", "earth": "the rail"}[role]
            hint = Hint(f"give {whom} a name in quotes, such as ", examples[role])
            token = "neutral=" if role == "neutral" else '""' if given == "" else shown(given)
            label = f"{shown(given)} is not a rail name"
            if given is None and role == "earth":
                token, label = "", "the rail has no name"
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
    def earth(cls, name: str | None = None, *more: object, **wrong: object) -> Rail:
        """Declare an earth rail, such as `PE = Rail.earth("PE")`.

        Earth pins land on it, and the supplies are bonded to it. An earth
        rail takes one name and no keyword. A call with no name is a
        `rail-name` finding. A second name is a `rail-kind`
        finding, and the build declares the rail with the first name only.
        Each keyword is a finding too.
        """
        at = where()
        if more:
            second = str(more[0]) if isinstance(more[0], str) and more[0].strip() else "PE"
            call = f" = Rail.earth({json.dumps(second, ensure_ascii=False)})"
            current().report(
                "rail-kind",
                site(at, "Rail.earth() takes one name"),
                hint=Hint(
                    "declare each earth rail in a call of its own, such as ",
                    Code(New(second), call),
                ),
            )
        for keyword in wrong:
            _wrong_keyword("earth", keyword, at)
        rail = cls.__new__(cls)
        rail._declare(name, "earth", at)
        return rail

    @classmethod
    def supply(
        cls,
        *lines: str,
        neutral: str | None = None,
        volts: object = None,
        color: str | None = None,
        gauge: str | None = None,
        kind: str | None = None,
        **wrong: object,
    ) -> tuple[Rail, ...]:
        """Declare the rails of one supply, and return them: the lines, then the neutral.

        `L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N",
        volts="208y/120vac")`. `volts=` is the voltage between two lines,
        and a long form also gives the voltage from a line to the neutral.
        With one line, a short form is the voltage to the neutral too. A
        load sees a voltage only between rails of one
        supply. A supply with no `volts=` builds, and so does a DC supply of
        three or more rails. The `volts-missing` check notes both. A voltage
        that doesn't fit the supply is a `rating-value` finding, and the
        lines then have no voltage. A supply with no lines is a
        `rail-supply` finding. A name that is not a non-empty str is a
        `rail-name` finding, and a name with a colon is a `name-colon`
        finding. A name used twice is a `duplicate-tag` finding. Any other
        keyword is a finding, and the supply is declared without it.

        `color=` states the color of the wires on the lines, such as
        `color="ORG"` for each line, or `color="BRN,ORG,YEL"` in the order of
        the tags. The neutral keeps the shop color, unless the list has one
        more color for it. A list of any other length is a `color-count`
        warning. `gauge=` and `kind=` state the size and the kind of the wires
        on each line and on the neutral.
        """
        at = where()
        for keyword in wrong:
            _wrong_keyword("supply", keyword, at)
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
        _detail_rails(rails, len(lines), current().details(color, gauge, kind, at))
        if not lines:
            current().report(
                "rail-supply",
                site(at, "a supply with no lines"),
                hint='name each line before neutral=, as in Rail.supply("L", neutral="N", '
                'volts="120vac")',
            )
            return tuple(rails)
        if volts is None:
            return tuple(rails)
        read = accepted(supply_voltage(volts, len(lines), neutral is not None), at)
        if read is not None:
            for rail in rails[: len(lines)]:
                rail.voltage, rail.to_neutral = read.line, read.neutral
        return tuple(rails)

    @property
    def code(self) -> Code:
        """The rail in the code of a hint."""
        return Code(Named(self, self.name))

    def __repr__(self) -> str:
        return f"<Rail {self.name!r}>"

    def __invert__(self) -> Rail:
        misused_point(self.name, "rail", "~", self.code)
        return self

    @property
    def nc(self) -> Rail:
        """Report `.nc`, because a rail is no contact."""
        misused_point(self.name, "rail", ".nc", self.code)
        return self

    @property
    def no(self) -> Rail:
        """Report `.no`, because a rail is no contact."""
        misused_point(self.name, "rail", ".no", self.code)
        return self

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Rail:
        details = {"color": color, "gauge": gauge, "kind": kind}
        misused_point(self.name, "rail", labels, self.code, **details)
        return self


KIND_HINT = Hint(
    "declare the lines of one supply in one call, such as ",
    Code('L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")'),
    ", and earth with ",
    Code('PE = Rail.earth("PE")'),
)
"""The fixed hint of `rail-kind` on the plain call. Each of its two declarations builds."""


def _detail_rails(rails: Sequence[Rail], lines: int, details: Details) -> None:
    """Set the *details* that a supply states on *rails*, its *lines* and then its neutral.

    One color is for the lines alone, because the shop has a color for a
    neutral. A size or a kind is for the neutral too.
    """
    if not lines:
        return
    for name, stated in details.stated:
        if name == "color":
            _color_rails(rails, lines, stated)
            continue
        for rail, value in zip(rails, stated.of(len(rails)) or (), strict=True):
            if value is not None:
                rail.details[name] = value, stated


def _color_rails(rails: Sequence[Rail], lines: int, stated: LineValues) -> None:
    """Set the colors *stated* on *rails*, the *lines* of one supply and then its neutral."""
    colors = stated.of(len(rails) if len(stated.values) == len(rails) else lines)
    if colors is None:
        given = count(len(stated.values), "color")
        current().report(
            "color-count",
            site(stated.where, f"{given} for {count(lines, 'line')}", "color="),
            hint="state one color for every line, or one for each line in the order of the tags, "
            "separated by commas",
            level="warning",
        )
        return
    for rail, color in zip(rails, colors, strict=False):
        if color is not None:
            rail.details["color"] = color, stated


def _wrong_keyword(form: str, keyword: str, at: Where) -> None:
    """Report *keyword* on `Rail.earth()` or `Rail.supply()`, which *form* names.

    `volts=` on an earth rail is a `rating-value` finding. `earth=` on a
    supply, and any other keyword, is a `rail-kind` finding. Each hint is
    fixed text that says what to remove. `color=`, `gauge=` or `kind=` on an
    earth rail is only a warning, because the drawing connects the same
    without it.
    """
    project = current()
    level: Level = "warning" if form == "earth" and keyword in DETAILS else "error"
    if form == "earth" and keyword == "volts":
        label, code = "an earth rail has no voltage", "rating-value"
    elif form == "supply" and keyword == "earth":
        label, code = "Rail.supply() declares no earth rail", "rail-kind"
    else:
        label, code = f"Rail.{form}() takes no {keyword}=", "rail-kind"

    def hint() -> Words:
        if keyword in ("gauge", "kind") and form == "earth":
            return (
                f"remove {keyword}=, and state it on the .pin() of each ground wire, such as "
                f"M1.pin(Earth, PE, {EXAMPLES[keyword]})"
            )
        if level == "warning":
            return (
                "remove color=. Every ground wire has the color that `earth` states in the "
                "[wire_colors] table of ferrule.toml"
            )
        if keyword != "earth" or form != "supply" or earth_rails(project):
            return f"remove {keyword}="
        return Hint("remove earth=, and declare earth with ", DECLARE_EARTH)

    project.report_named(code, site(at, label, f"{keyword}="), hint=hint, level=level)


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

    `colors` is the color of each core, in the order of `cores`, such as
    `colors=["BK", "WH", "RD", "GN"]` or `colors=["BK"] * 8 + ["GN"]`. The
    pages print the color after the marking, such as "1 BK", as you wrote it.
    The wire list has it too. Leave it out when the
    markings are the colors, as in `cores=["BN", "BU"]`. When the number of
    colors is not the number of cores, the build reports `cable-colors` and
    the cable has no colors.

    A cable that you buy is a subclass that states the part facts
    as plain class attributes: `part`, `maker` and `catalog`. It may state
    `cores` and `colors` too, in the same forms as the keywords. If a
    declaration of such a class writes `cores=` as well, the build reports
    `cable-cores` and keeps the class's cores. For `colors=` it is
    `cable-colors`. The BOM prints the part facts on the
    cable's line. It may state `gauge`, the size of each core, such as
    `gauge = "18 AWG"`. The wire list prints it, and the check of a fuse or
    a breaker reads it. A mistake in the class is a `part-class` finding at
    its line, and the build leaves out each cable of the class.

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
    colors: ClassVar[Sequence[str] | None] = None
    gauge: ClassVar[str | None] = None
    # The size that `gauge` states, read at the class statement.
    _gauge: ClassVar[Gauge | None] = None
    _part_line: ClassVar[PartLine | None] = None
    # The line of the class statement, and its mistake (`ferrule.device.read_statement`).
    _class_at: ClassVar[Where | None] = None
    _mistake: ClassVar[PartError | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        taken = mixin_keywords(cls, Cable, kwargs)
        super().__init_subclass__(**{k: v for k, v in kwargs.items() if k in taken})
        unread = [name for name in kwargs if name not in taken]
        read_statement(cls, _class_statement(), lambda: cls._read_class(unread))

    @classmethod
    def _read_class(cls, options: Iterable[str]) -> None:
        """Check the class statement and keep what it states. Raise PartError for a mistake.

        The class line accepts no keyword, so each of *options* is a mistake.
        """
        check_class_line(cls, options)
        check_fact_texts(cls)
        _note_part(cls)
        cls._gauge = read_class_gauge(cls)
        check_facts(cls, CABLE_FACTS)
        if cls.colors is not None and not _is_color_list(cls.colors):
            label, hint = _no_color_list(cls.colors, "colors = ")
            raise _in_body(cls, "colors", label, hint)

    def __init__(
        self,
        tag: str,
        description: str | None = None,
        /,
        *,
        cores: int | Sequence[int | str] | None = None,
        colors: Sequence[str] | None = None,
        ends: tuple[Any, ...] = (),
        shield: Location | None = None,
    ) -> None:
        self.where = where()
        project = current()
        if self._mistake is not None:
            report_class(type(self))
            self._dead = True
            return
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
        # The cores that `.spare()` marks, by how a row names them.
        self._spares: dict[str, CoreSpare] = {}
        self._keys: dict[int | str, str] = {}
        try:
            pins = self._read(project)
        except PartError as err:
            # The class states the cores, and one of its markings is wrong.
            _report_mistake(type(self), err)
            self._dead = True
            return
        # The color of each core as the drawing writes it, by how a row names the core.
        self._colors = self._read_colors(project, colors, pins)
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
        self._rec = DeviceRec(
            places=self,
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
            conductors={
                name: color_of_marking(self._colors.get(name, pin.text))
                for name, pin in pins.items()
            },
            gauge=type(self)._gauge,
        )

    def spare(self, *markings: int | str, note: object = None) -> Self:
        """Mark cores that no wire lands on: `W4.spare("RD", "WH", note="cut")`.

        Each marking names one core, as `cores=` writes it. *note* says what
        to do with the cores. The pages print it by the cable's capsule, and
        nothing reads a meaning into it. A core with no wire is a spare
        without this call, so a call with no *note* only states it. A
        mistake in a marking is a finding, and the call goes on to the next
        marking.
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
                hint=Hint(
                    "write the marking of each spare core, such as ",
                    Code(self._rec.code, f".spare({example})"),
                ),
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
                    hint=Hint("write ", Code(_token(named[0]))),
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
        hint: Words
        if alike:
            hint = Hint("write ", Code(_token(alike[0])))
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
        ends = self.ends or ()
        places = [end if isinstance(end, Location) else end.device.location for end in ends]
        if not isinstance(shield, Location):
            ground = next((Code("shield=", p.code) for p in places if p is not None), "shield=MAIN")
            project.report(
                "cable-shield",
                site(self.where, f"{shown(shield)} is not a Location", "shield="),
                hint=Hint("name the Location where the drain is grounded, such as ", ground),
            )
            return None
        if self.ends is None:
            return shield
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
        """Return a pin for each core, by how a row names it: "[18]", "BN" or '["24V"]'.

        Raise PartError for a wrong marking in the `cores` that the class states.
        """

        def wrong(label: str, hint: str) -> None:
            if type(self).cores is not None:
                raise _in_body(type(self), "cores", label, hint, code="cable-cores")
            project.report("cable-cores", site(self.where, label, "cores="), hint=hint)

        cores = self._cores
        if cores is None:
            return {}
        if type(cores) is int and cores > 0:
            cores = range(1, cores + 1)
        elif not is_marking_list(cores):
            wrong(
                f"{shown(cores)} is not a number of cores or a list of them",
                'write how many cores the cable has, or list their markings: cores=["BN", "BU"]',
            )
            return {}
        pins: dict[str, Pin] = {}
        for core in cores:
            key = self._mark(core, wrong, "give each core its own marking")
            if key is not None:
                pins[key] = Pin(key, label=str(core))
        cls = type(self)
        # The place of a mistake in `cores` is the value that the class writes.
        at = None if cls.cores is None else _in_body(cls, "cores", "", "", "cores").where
        for core in dict.fromkeys(c for c in cores if isinstance(c, str)):
            self._colon_mark(project, core, at)
        return {} if self._is_link() else pins

    def _read_colors(
        self, project: RecordedProject, given: object, pins: Mapping[str, Pin]
    ) -> dict[str, str]:
        """Return the color that the class or `colors=` states for each core of *pins*.

        Each mistake is a warning, because a color changes no wire. Text that
        is no color still prints, but the core then has no color in the wire
        list. A core whose marking is another color keeps the color of its marking.
        """
        cls = type(self)

        def wrong(label: str, hint: str, token: str = "", code: str = "cable-colors") -> None:
            if cls.colors is None:
                spot = site(self.where, label, token or "colors=")
                project.report(code, spot, hint=hint, level="warning")
                return
            err = _in_body(cls, "colors", label, hint, token, code=code)
            err.level = "warning"
            project.report_part(err)

        if cls.colors is not None and given is not None:
            project.report(
                "cable-colors",
                site(self.where, f"{cls.__name__} states its colors", "colors="),
                hint="remove colors=",
                level="warning",
            )
        colors = given if cls.colors is None else cls.colors
        if colors is None or spoiled(colors):
            return {}
        if not _is_color_list(colors):
            wrong(*_no_color_list(colors, "colors="))
            return {}
        if self._is_link():
            wrong(
                "colors for a link between two ports",
                "remove colors=. The cores of a link have no names, so no page prints them",
            )
            return {}
        cores = self._cores
        if cores is None:
            hint = (
                f"add cores={len(colors)}, or write the colors in cores= when the cores have no "
                "other marking"
            )
            wrong(f"{count(len(colors), 'color')} for a cable with no cores=", hint)
            return {}
        total = 0 if not pins else cores if isinstance(cores, int) else len(cores)
        if not total or len(pins) != total:
            # A finding reports the cores.
            return {}
        if len(colors) != total:
            wrong(
                f"{count(len(colors), 'color')} for {count(total, 'core')}",
                "state one color for each core, in the order of the cores",
            )
            return {}
        found: dict[str, str] = {}
        for (key, pin), text in zip(pins.items(), colors, strict=True):
            read, marked = read_color(text), color_of_marking(pin.text)
            if marked is not None and read != marked:
                wrong(
                    f"the core {pin.text} is {marked} by its marking, and not {text}",
                    f'write "{pin.text}" as the color of that core',
                )
                continue
            if isinstance(read, NoColor):
                wrong(
                    read.problem, read.hint(), json.dumps(text, ensure_ascii=False), "color-unknown"
                )
            found[key] = text.strip()
        return found

    def _is_link(self) -> bool:
        return self.ends is not None and not isinstance(self.ends[0], Location)

    def _use(self, each: str = "") -> Hint:
        """Return what to write in place of the bare cable, or of a core that it does not have."""
        if self._is_link():
            return Hint(
                "use a cable between two Locations, because the cores of a link between ports "
                "have no names"
            )
        codes = [self._part_code(key) for key in self._rec.pins]
        if not codes:
            return Hint("give the cable its cores, such as cores=4")
        if isinstance(self._cores, int) and len(codes) > 1:
            return Hint(f"name one core{each}: ", codes[0], " to ", codes[-1])
        return Hint(f"name one core{each}: ", spread(codes))

    def _bare(self, verb: str, other: str) -> Hint:
        """Return the hint for the bare cable in *verb*, which accepts *other* too."""
        if self._is_link():
            return Hint(f"rows do not name the cores of a link between ports; {other}")
        if verb in ("load", "sense") and self._rec.pins:
            return Hint("end the row on a core with feed(); ", self._use())
        return self._use()

    def __repr__(self) -> str:
        # A cable that a finding left out has no tag.
        tag = vars(self).get("tag")
        return f"Cable({'' if tag is None else json.dumps(tag, ensure_ascii=False)})"


def _is_color_list(value: object) -> TypeGuard[Sequence[str]]:
    """Say whether *value* is a list of texts. A text or an empty list is not one."""
    return is_marking_list(value) and all(
        isinstance(each, str) and bool(each.strip()) for each in value
    )


def _no_color_list(value: object, key: str) -> tuple[str, str]:
    """Return what a finding says of *value*, which is no list of colors, and its hint. *key* starts the example."""
    label = f"{shown(value)} is not a list of colors"
    return label, f'list one color for each core, such as {key}["BK", "WH"]'


def _ends(cable: Cable, ends: object) -> tuple[Location, Location] | tuple[Element, Element] | None:
    if spoiled(ends):
        # A finding reports the port already, and the cable has no ends.
        return None
    pair = tuple(ends) if isinstance(ends, tuple | list) else ()
    if len(pair) == 2 and all(isinstance(e, Location) for e in pair):
        return (pair[0], pair[1])
    if len(pair) == 2 and all(isinstance(e, Ref | Device) for e in pair):
        a, b = (to_element(e, "wire") for e in pair)
        if all(e.part is not None and e.device.parts[e.part].role == "Port" for e in (a, b)):
            return (a, b)
    current().report(
        "cable-ends",
        site(cable.where, "needs two Locations or two ports", "ends="),
        hint="write ends=(MAIN, MACH) for a cable between locations, or "
        "ends=(PLC1.ethernet, HMI1.ethernet) for a link between two ports",
    )
    return None
