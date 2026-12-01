"""Declarations that are not devices: the project, locations, rails, strips and cables.

Each of these objects is both what the drawing file holds and what the
project records.
"""

from __future__ import annotations

from typing import Any

from ferrule.context import current, where
from ferrule.device import Device, Ref, to_element
from ferrule.findings import RecordError, site
from ferrule.project import NUMBERINGS, Element, Numbering, misused_point, py_name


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


class Strip:
    """A terminal strip. Which terminal each wire lands on is derived by the build."""

    def __init__(self, tag: str) -> None:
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
        project.strips.append(self)

    def __repr__(self) -> str:
        return f"Strip({self.tag!r})"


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
