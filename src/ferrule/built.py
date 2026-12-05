"""The built project: plain data that every output reads.

`ferrule.build()` returns a BuiltProject. It holds strings, numbers, lists and
dicts only, so `as_dict()` gives JSON-ready data and nothing downstream needs
the recorder. A pin is written `"TAG:PIN"`, such as `"LS1:2"`. A rail is
written by its name, such as `"24vdc"` or `"L1"`. Wires, bonds and devices
refer to a point by its `id`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from ferrule.findings import Finding

if TYPE_CHECKING:
    from ferrule.data import Rating
    from ferrule.project import Numbering
    from ferrule.quantities import Quantity, Unusable, Value, Voltage


@dataclass(frozen=True)
class BuiltPoint:
    """One circuit point: a set of pins and terminals that are connected.

    `id` names the point in this build: its first device pin in declaration
    order. A point with no device pin has the name of its rail, or of its
    first terminal, bank or core. It does not change when rows are
    reordered.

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

    `pins` lists the device pins on the point, and then its terminals, banks
    and cores, such as TB4:9, TB2:P and CBL3:BN. A bare strip that got no
    terminal is TB4.
    `rails` lists the rail and supply names on the point. A bond to earth
    leaves the two points apart, so it adds no name. `anchor` is the device
    pin that keys the point's entry in the lock, for a derived or locked
    number. `as_names` lists the names that `with wire(...) as NAME` gave the point.

    `supplies` lists the rails and supplies whose stated voltage reaches the
    point. The voltage reaches it through wires, terminals and the poles of
    contacts (volts.py). A supply is listed by its tag, such as PWS1.
    `volts` is the voltage that they all state: a rail's voltage, or the
    voltage between a supply's two outputs. So the 0 V side of a 24 V DC
    supply shows 24 VDC too. `volts` is None when the list is empty, or when
    the rails and supplies on it state different voltages.
    """

    id: str
    name: str | None
    origin: Literal["rail", "inline", "lock", "derived"] | None
    pins: tuple[str, ...]
    rails: tuple[str, ...]
    wired: bool
    anchor: str | None = None
    as_names: tuple[str, ...] = ()
    supplies: tuple[str, ...] = ()
    volts: Voltage | None = None


@dataclass(frozen=True)
class BuiltWire:
    """One conductor, from one end to the other, with the number of its point.

    An end is a pin, a rail's name, a terminal such as TB4:9, or a cable core
    such as CBL3:BN. When no terminal is left for the wire, the end is the
    strip, such as TB4, or the bank, such as TB2:P.
    `kind` is `"wire"` for a wire that a row, a `ret=` or a `.pin()` asks for, and
    `"jumper"` for a wire that a device's options add, such as the
    single-phase jumper. `point` is the id of the point whose name the wire
    carries. A wire that bonds a source to earth carries the earth point's
    name. `file` and `line` point at the row, the `ret=` or the declaration.
    `chain` names the full screw, such as SS1:2, when the build ran this
    wire as part of a chain from that screw (decisions #112). `drawn` is
    then the start and the end of the wire as the rows draw it, as a branch
    from that screw. Both are None for any other wire.
    """

    number: str | None
    start: str
    end: str
    kind: Literal["wire", "jumper"]
    sheet: str | None
    file: str
    line: int
    point: str = ""
    chain: str | None = None
    drawn: tuple[str, str] | None = None


@dataclass(frozen=True)
class BuiltBond:
    """A connection that bonds a source's point to the earth point, without joining them.

    `point` and `earth` are point ids.
    """

    point: str
    earth: str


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


@dataclass(frozen=True)
class BuiltTerminal:
    """A terminal that the build picked for a bare strip, or for one wire on a bank.

    `strip` is the strip's tag. `number` is the terminal's number, or the marking
    that the strip's list gives it. `key` is the pick's key in the lock. `origin`
    is `"lock"` when the lock has the pick, and `"derived"` when it is new. A
    bank terminal with two wires is listed twice, and terminals of one bank may
    have the same `number`.
    """

    strip: str
    number: int | str
    key: str
    origin: Literal["lock", "derived"]


@dataclass(frozen=True)
class BuiltPart:
    """One part of a device: its name in the type, its role, and its pins."""

    name: str
    role: str
    pins: tuple[str, ...]


@dataclass(frozen=True)
class BuiltDevice:
    """One declared device, its parts, and the point that each pin is on.

    `points` maps each pin name to the id of its point, or to None for a pin
    that no connection reaches. `hosts` are the tags of the devices that
    hold this one, in the order of their declarations. A device whose
    listings are in error has none. `host` is the tag of the only device
    that holds this one, or None.

    `ratings` lists the ratings of the device's part number, each with the
    page it was read from. The build looks the part number up in every data
    file. A device with no part number has no ratings.

    `values` lists each draw, rating and voltage that the drawing or
    the device type states, each with the file and line that states it.
    Every number in them is a float above 0.
    """

    tag: str
    type: str
    description: str | None
    part: str | None
    location: str
    host: str | None
    hosts: tuple[str, ...]
    parts: tuple[BuiltPart, ...]
    points: dict[str, str | None]
    ratings: tuple[Rating, ...] = ()
    values: tuple[Value, ...] = ()


@dataclass(frozen=True)
class BuiltRail:
    """One rail, the voltage that its declaration gives, and the line that declares it.

    `voltage` is the voltage between two lines. It is None when the
    declaration gives none. `to_neutral` is the voltage from the line to the
    neutral, which only a long form such as "480y/277vac" gives. `neutral` is
    True for the rail that `neutral=` of `Rail.supply()` names. `supply`
    names the rails that the same `Rail.supply()` declares, lines first and
    then the neutral. It is empty for a rail that `Rail.supply()` did not
    declare.
    """

    name: str
    earth: bool
    voltage: Voltage | None
    file: str
    line: int
    neutral: bool = False
    to_neutral: Voltage | None = None
    supply: tuple[str, ...] = ()


@dataclass(frozen=True)
class BuiltLoad:
    """A part that draws current, the voltage across it, and the current it draws.

    The list holds every Load part, such as a coil. It also holds every
    other part that has a voltage or a draw from the drawing, its type or a
    data row, such as a sensor's path. `device` is the tag and `part` the part's name.

    `points` maps each pin that the voltage is measured on to the id of its
    point, or to None when the pin is on no point. A part with no Return pin
    of its own, such as a sensor's path, also has the device's Return pins
    that no other part has.

    `volts` is None when the build can't tell the voltage across the part,
    and `supplies` is then empty. Otherwise `supplies` lists the rails and
    supplies that the voltage comes from. `draw` is the part's first stated
    draw, such as `VA(sealed=12)`. When the drawing and the type state none,
    `draw` is the draw that the data row `<family>_draw` of the device's
    part number gives, such as `Watts(0.2)` for an RS4N-DE coil. With
    neither, it is None. `amps` is the current that the draw gives:

    - watts ÷ volts on DC;
    - VA ÷ volts on AC, and VA ÷ (volts × √3) when lines feed three or more
      of the part's points;
    - the amps that the part or its data row states, such as `ma=` or
      `fla=`. These need no voltage.

    `amps` is None only when the part has no draw. When the build can't
    turn the draw into amps, `amps` is an `Unusable` with the reason, such
    as "watts on AC give no current, so state VA or amps".

    The list also holds each draw that a device takes through its host's
    bus, such as an expansion module's logic power. `part` is then the name
    of the `Bus`, and `bus` names the host's part that carries the power,
    such as "PLC1.logic". `points` is empty, and `volts` and `supplies` are
    those of the host's part. When the declaration names no host that fits,
    `bus` is an `Unusable` with the reason, such as "cpu= names no declared
    device". `bus` is None for every other entry.
    """

    device: str
    part: str
    points: dict[str, str | None]
    volts: Voltage | None
    supplies: tuple[str, ...]
    draw: Quantity | None
    amps: float | Unusable | None
    bus: str | Unusable | None = None


@dataclass(frozen=True)
class BuiltLimit:
    """The most current that each output or each common of a group may carry, and its source.

    `source` cites the page of a data row, such as "AutomationDirect, CLICK
    PLCs, tCLP-97". For a `per_point=` or `per_common=` in the device type,
    it is the file and line of the `Group` that writes it.
    """

    amps: float
    source: str


@dataclass(frozen=True)
class BuiltCurrent:
    """The current through one output of a group, or through the group's common.

    `part` is the output's part name, such as "y[1]". It is None for the
    common. `counted` lists the loads whose current is in `amps`, and
    `uncounted` the loads that state no current the build can use. A
    counted load is written "TAG.part", such as "SV1.coil". An uncounted
    load also gives the reason, such as "SV1.coil: states no draw" or
    "SV2.coil: the build can't tell the voltage". After those loads,
    `uncounted` lists each pole that no row passes on a point that the
    output reaches, such as "FU1.path: no row passes it". The build does
    not cross such a pole, so the loads behind it are missing from `amps`.
    It also lists each load with a known current or draw that the output
    reaches and does not count, with the reason: "SW1.path: no pin to
    count its draw through" or "SV2.coil: only its Return is on this
    point".
    """

    part: str | None
    amps: float
    counted: tuple[str, ...]
    uncounted: tuple[str, ...]


@dataclass(frozen=True)
class BuiltGroup:
    """A `Group` of a device: parts that share a common and a current budget.

    `name` is the group's name in the device type, such as "outputs".
    `parts` are its part names, and `common_pins` the names of its common
    pins. `output` is True for a group of Through parts, and False for a
    group of Input parts.

    An output group has its ratings, `per_point` and `per_common`, each
    None when neither the type nor a data row gives it. A rating is None
    too when the build can't give it in amps. The build then reports a
    `rating-value` finding. `currents` has one
    entry for each output, in the order of `parts`, and `common` is the sum
    for the group. Every load counts as on at once. An input group has no
    ratings and no currents.
    """

    device: str
    name: str
    parts: tuple[str, ...]
    common_pins: tuple[str, ...]
    output: bool
    per_point: BuiltLimit | None = None
    per_common: BuiltLimit | None = None
    currents: tuple[BuiltCurrent, ...] = ()
    common: BuiltCurrent | None = None


@dataclass(frozen=True)
class BuiltSupply:
    """The total load on one supply output pair, such as PWS1's + and -, and its rating.

    `device` is the supply's tag, and `parts` the two parts of the pair,
    such as ("pos", "neg") or ("x1", "x2"). `volts` is the voltage between
    them. `unit` is "A" on DC and "VA" on AC. Every load counts as on at
    once.

    `total` is in `unit`. It counts each load whose voltage comes from this
    pair alone. On DC, a load adds its current, and watts give W ÷ V. On
    AC, a load that states VA adds its sealed VA, and a load in amps adds
    its amps times `volts`. `counted` lists those loads, written
    "TAG.part", such as "PLC1.logic".

    `uncounted` lists the loads that are not in `total`, each with the
    reason, such as "HMI1.power: states no draw". It holds each load that
    the pair gives its voltage to and that adds nothing to `total`. It also
    holds each load on a point that the pair feeds when the build can't
    tell its source: a load that two sources feed at once, or a load whose
    voltage the build can't tell. A `<family>_draw` data row whose device
    type has no such part is on the list of every pair.

    `rating` is the most that the pair supplies, in `unit`, from a keyword
    such as `amps=` or `va=`. `source` is the file and line that state it.
    Both are None when nothing states a rating. Both are None too when the
    stated rating can't be given in `unit`, such as watts on AC. The build
    then reports a `rating-value` finding.
    """

    device: str
    parts: tuple[str, str]
    volts: Voltage
    unit: Literal["A", "VA"]
    total: float
    counted: tuple[str, ...]
    uncounted: tuple[str, ...]
    rating: float | None = None
    source: str | None = None


@dataclass
class BuiltProject:
    """Everything the build derived from a recorded project and the lock."""

    project: str
    file: str | None
    numbering: Numbering
    points: list[BuiltPoint] = field(default_factory=list)
    wires: list[BuiltWire] = field(default_factory=list)
    bonds: list[BuiltBond] = field(default_factory=list)
    links: list[BuiltLink] = field(default_factory=list)
    devices: list[BuiltDevice] = field(default_factory=list)
    rails: list[BuiltRail] = field(default_factory=list)
    loads: list[BuiltLoad] = field(default_factory=list)
    groups: list[BuiltGroup] = field(default_factory=list)
    supplies: list[BuiltSupply] = field(default_factory=list)
    spares: list[str] = field(default_factory=list)
    terminals: list[BuiltTerminal] = field(default_factory=list)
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
    """Return *finding* as JSON-ready data: its code, level, problem, hint and frames.

    Each frame has its `file`, `line` and `col`, the source `lines`, the
    `caret` as `[line index, 0-based column, length]` or None, and the caret
    `label`. A column of 0 means the column is not known.
    """
    return {
        "code": finding.code,
        "level": finding.level,
        "problem": finding.problem,
        "hint": finding.hint,
        "frames": [
            {
                "file": frame.where.file,
                "line": frame.where.line,
                "col": frame.where.col,
                "lines": list(frame.lines),
                "caret": list(frame.caret) if frame.caret is not None else None,
                "label": frame.label,
            }
            for frame in finding.frames
        ],
    }
