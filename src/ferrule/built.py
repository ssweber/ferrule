"""The built project: plain data that every output reads.

`ferrule.build()` returns a BuiltProject. It holds strings, numbers, lists and
dicts only, so `as_dict()` gives JSON-ready data and nothing downstream needs
the recorder. A pin is written `"TAG:PIN"`, such as `"LS1:2"`. A rail is
written by its name, such as `"24vdc"` or `"L1"`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from ferrule.findings import Finding

Numbering = Literal["sequential", "sheet-line"]
NUMBERINGS: tuple[Numbering, ...] = ("sequential", "sheet-line")


@dataclass(frozen=True)
class BuiltPoint:
    """One circuit point: a set of pins that are connected.

    `name` is the point's wire number or rail name. It is None when the point
    has no wire, such as the point that mounting an overload on its contactor
    makes. It is also None under `numbering="sheet-line"` for a point with
    no rail, no number in its rows and no lock entry, because the build does
    not derive sheet-line numbers yet.
    `origin` says where the name came from:

    - `"rail"`: a Rail, or a supply output labelled with its name.
    - `"inline"`: a number written in a row, such as `LS1("1")`.
    - `"lock"`: an entry in `ferrule.lock`.
    - `"derived"`: a number that this build gave the point.

    `rails` lists the rail and supply names on the point, with the earth rail
    last. A point bonded to earth takes the other name. `anchor` is the pin
    that keys the point's entry in the lock, for a derived or locked number.
    """

    name: str | None
    origin: Literal["rail", "inline", "lock", "derived"] | None
    pins: tuple[str, ...]
    rails: tuple[str, ...]
    wired: bool
    anchor: str | None = None


@dataclass(frozen=True)
class BuiltWire:
    """One conductor, from one end to the other, with the number of its point.

    An end is a pin or a rail's name. A wire that a row starts from a rail
    runs from the rail. The terminal it lands on is assigned in a later step.
    `kind` is `"wire"` for a wire a row or a `.pin()` asks for, and
    `"jumper"` for a wire that a device's options add, such as the
    single-phase jumper. `file` and `line` point at the row or declaration.
    """

    number: str | None
    start: str
    end: str
    kind: Literal["wire", "jumper"]
    sheet: str | None
    file: str
    line: int


@dataclass(frozen=True)
class BuiltLink:
    """A jumper link supplied with a device, between two adjacent pins.

    `fitted` is False when the build leaves the link out because the two pins
    are not jumpered together, such as RS4N-DE 15 and 16 when 16 is on
    another point.
    """

    device: str
    pins: tuple[str, str]
    fitted: bool


@dataclass
class BuiltProject:
    """Everything the build derived from a recorded project and the lock.

    `lock` holds the lock's wire numbers after this build: the entries read
    from the file, then `new_numbers`. `lock_file` is the lock that the build
    read. `lock_ok` is False when the build could not read that file, or could
    not add the new numbers to it safely. Then `write_lock()` leaves it alone.
    """

    project: str
    file: str | None
    numbering: Numbering
    points: list[BuiltPoint] = field(default_factory=list)
    wires: list[BuiltWire] = field(default_factory=list)
    links: list[BuiltLink] = field(default_factory=list)
    spares: list[str] = field(default_factory=list)
    lock: dict[str, str] = field(default_factory=dict)
    new_numbers: dict[str, str] = field(default_factory=dict)
    lock_file: str | None = None
    lock_ok: bool = True
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        """The findings at level error."""
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        """The findings at level warning."""
        return [f for f in self.findings if f.level == "warning"]

    def point(self, name: str) -> BuiltPoint:
        """Return the point called *name*."""
        for point in self.points:
            if point.name == name:
                return point
        raise KeyError(name)

    def as_dict(self) -> dict[str, Any]:
        """Return the built project as JSON-ready data."""
        data = asdict(self)
        data["findings"] = [finding_dict(f) for f in self.findings]
        return data


def finding_dict(finding: Finding) -> dict[str, Any]:
    """Return *finding* as JSON-ready data."""
    return {
        "code": finding.code,
        "level": finding.level,
        "file": finding.where.file,
        "line": finding.where.line,
        "message": finding.message,
        "fix": finding.fix,
    }
