"""The read-only view of one device, which a device type's `check(view)` rule reads.

`device_views(model)` returns a view of each device in the resolved model.
A view is made of strings, tuples, frozen records and read-only mappings.
A rule that reads the view can't change what the build resolved.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

from ferrule.data import with_tolerances
from ferrule.findings import Where
from ferrule.groups import groups
from ferrule.parts import Load, Part, Through
from ferrule.project import py_name
from ferrule.quantities import Value

if TYPE_CHECKING:
    from ferrule.model import Model

# What a file that writes its own device type imports from this module.
__all__ = ["DeviceView", "PartView"]

Side = tuple[int, str, bool]
"""One side of a Through part: the device's index in the project, the part's name, and True
for the NC side."""

Edge = tuple[int, int, Side, int]
"""The points of the two ends of a pole, its side, and its place in the part's `poles` and `nc`."""


@dataclass(frozen=True)
class Circuit:
    """The poles of every Through part as links between points, and the points with a source.

    `edges` holds no resistor that is no path (`resistors()`). `sources` are
    the indexes of the points that a rail or a source pin is on.
    """

    edges: tuple[Edge, ...]
    sources: frozenset[int]

    @classmethod
    def of(cls, model: Model, opened: Set[frozenset[int]] = frozenset()) -> Circuit:
        """Return the circuit of *model*, without the poles in *opened*, each written as its two pins."""
        opened = opened | resistors(model).beside
        edges = tuple(edge for pins, edge in through_poles(model) if pins not in opened)
        return cls(edges, frozenset(p.index for p in model.points if p.sources))

    def powered(self, ends: Set[int], opened: Set[Side] = frozenset()) -> bool:
        """Say whether a source reaches every point in *ends* through poles not in *opened*."""
        return ends <= self.reached(opened)

    def reached(self, opened: Set[Side] = frozenset()) -> set[int]:
        """Return the points that a source reaches through poles not in *opened*."""
        links: dict[int, list[int]] = {}
        for a, b, side, _ in self.edges:
            if side not in opened:
                links.setdefault(a, []).append(b)
                links.setdefault(b, []).append(a)
        reached = set(self.sources)
        queue = deque(self.sources)
        while queue:
            for nxt in links.get(queue.popleft(), ()):
                if nxt not in reached:
                    reached.add(nxt)
                    queue.append(nxt)
        return reached


def through_poles(model: Model) -> Iterator[tuple[frozenset[int], Edge]]:
    """Yield the two pins and the edge of each pole that lies between two points."""
    for index, rec in enumerate(model.project.devices):
        for name, part in rec.parts.items():
            if isinstance(part, Through):
                for i, pole in enumerate((*part.poles, *part.nc)):
                    pins = [model.collected.pin(rec, pin.name) for pin in pole]
                    a, b = map(model.point_of.get, pins)
                    if a is not None and b is not None and a != b:
                        yield frozenset(pins), (a, b, (index, name, i >= len(part.poles)), i)


@dataclass(frozen=True)
class Resistors:
    """The poles of resistors that are no path, each as its two pins, and the points past the others."""

    beside: frozenset[frozenset[int]]
    dropped: frozenset[int]


def resistors(model: Model) -> Resistors:
    """Decide once which poles of `parts.Resistance` are wires, with every contact closed.

    A pole is a wire when one of its ends gets a source only through it. When
    both ends get one without it, as beside a contact, it is no path. So it
    shorts nothing. Where either of two poles can be the wire, one across a
    load comes last, and one with a source at an end comes first. Between two
    that are equal in both, such as one in each of two ways to a load, the
    name of the device decides.
    """
    if model.resistors is None:
        at, devices = model.point_of, model.project.devices
        links, poles = list[tuple[int, int]](), list[tuple[list[int], int, int]]()
        for pins, (a, b, (index, name, _), _) in through_poles(model):
            if devices[index].parts[name].resists:
                poles.append((sorted(pins), a, b))
            else:
                links.append((a, b))
        near = groups(links)
        loads = [
            {near(at.get(model.collected.pin(rec, pin), -1)) for pin in part.pin_names}
            for rec in devices
            for part in rec.parts.values()
            if poles and isinstance(part, Load)
        ]
        # The point -1 stands for every source.
        links += [(-1, point.index) for point in model.points if point.sources]
        fed = joined = groups(links)
        beside = set[frozenset[int]]()
        for _, _, pins, a, b in sorted(
            (any({near(a), near(b)} <= x for x in loads), -1 not in (fed(a), fed(b)), pins, a, b)
            for pins, a, b in poles
        ):
            if joined(a) == joined(b):
                beside.add(frozenset(pins))
            links.append((a, b))
            joined = groups(links)
        dropped = frozenset(x for x in at.values() if joined(x) == -1 != fed(x))
        model.resistors = Resistors(frozenset(beside), dropped)
    return model.resistors


@dataclass(frozen=True)
class PointView:
    """A circuit point, with every pin and rail on it.

    `name` is the point's rail name or wire number, or None for a point that
    has neither, such as one that fitting makes. `pins` are written
    `"TAG:PIN"`.
    """

    id: str
    name: str | None
    pins: tuple[str, ...]
    rails: tuple[str, ...]


@dataclass(frozen=True)
class UseView:
    """A row that uses a part of the device.

    `part` is the part's name, and `nc` is True when the row wrote `.nc`.
    `written` is the text that the row wrote, such as `OL1.trip.nc("17")`.
    """

    part: str
    nc: bool
    written: str
    where: Where


@dataclass(frozen=True)
class JumperView:
    """A jumper that the build adds with an end on the device.

    `device` is the tag of the device whose type declares it, and `name` its
    attribute on that type. `ends` are written `"TAG:PIN"`. `when` is the
    option that adds it, or None.
    """

    device: str
    name: str
    ends: tuple[str, str]
    when: str | None


@dataclass(frozen=True)
class PartView:
    """One part of the device, as its type declares it.

    `role` is Source, Through, Load, Transform, Input or Port. `pins` lists
    the part's pins. `default` is True for the part that a row means when
    it names the bare device, such as a contactor's coil. For a Through
    part, `poles` lists the (in, out) pins of each pole that a row without
    `.nc` uses, and `nc` those of its NC side. `symbol` is the name of the
    symbol that the part states.
    """

    name: str
    role: str
    pins: tuple[str, ...]
    default: bool = False
    poles: tuple[tuple[str, str], ...] = ()
    nc: tuple[tuple[str, str], ...] = ()
    symbol: str = ""


@dataclass(frozen=True, eq=False)
class DeviceView:
    """One device as a `check(view)` rule sees it.

    `tag` is the tag of the device, and `type` the name of its class. `where`
    is the line that declares the device. Pass it to `site()` for a finding
    about the device.

    `options` are the declaration's options. `stated_by` maps each option that
    a class line or a keyword of the declaration writes to "class" or
    "declaration". `parts` maps the name of each part that the type
    declares to the part. `pins` lists the pin names in drawing order, and
    `points` maps each to the point it is on, or None.
    `uses` lists the rows that use its parts, in the order of the files.
    `jumpers` lists the jumpers that the build adds with an end on it.
    `parts_on_host` is True for a block, a device whose type sets
    `parts_on_host`. `hosts` are the devices whose sockets take this one's
    plugs, and `mounted` the devices whose plugs this one's sockets take
    (`.mount()`). A device whose mounting has a mistake is in neither.

    `part`, `maker` and `catalog` are the part number, the maker and the
    part's short description that the device's class states, or None where
    it states none. `values` lists each draw, rating and voltage that the
    declaration or the device type states, with the line that states it.
    `ratings` lists what the part class states, each with `part_class` set:
    its keyword values, such as `volts = "24vdc"`, the values that it writes
    on its parts, and the limits of its groups. A keyword
    value of the declaration replaces the class's in `values` but not here.
    """

    tag: str
    type: str
    where: Where
    options: Mapping[str, Any]
    parts: Mapping[str, PartView]
    pins: tuple[str, ...]
    points: Mapping[str, PointView | None]
    uses: tuple[UseView, ...]
    jumpers: tuple[JumperView, ...]
    parts_on_host: bool = False
    part: str | None = None
    maker: str | None = None
    catalog: str | None = None
    values: tuple[Value, ...] = ()
    ratings: tuple[Value, ...] = ()
    stated_by: Mapping[str, Literal["class", "declaration"]] = field(default_factory=dict)
    _index: int = field(default=0, repr=False)
    _hosts: tuple[int, ...] = field(default=(), repr=False)
    _mounted: tuple[int, ...] = field(default=(), repr=False)
    _on: Mapping[str, int | None] = field(default_factory=dict, repr=False)
    _all: tuple[DeviceView, ...] = field(default=(), repr=False)
    _circuit: Circuit = field(default=Circuit((), frozenset()), repr=False)

    @property
    def name(self) -> str:
        """The Python name that the drawing file most likely gives the device."""
        return py_name(self.tag)

    @property
    def hosts(self) -> tuple[DeviceView, ...]:
        """The devices that hold this one, in the order of its faces."""
        return tuple(self._all[i] for i in self._hosts)

    @property
    def host(self) -> DeviceView | None:
        """The device that holds this one, or None when no device or more than one holds it."""
        return self._all[self._hosts[0]] if len(self._hosts) == 1 else None

    @property
    def mounted(self) -> tuple[DeviceView, ...]:
        """The devices that this one holds, in the order of its faces."""
        return tuple(self._all[i] for i in self._mounted)

    def powered(self, part: str, opened: Iterable[tuple[DeviceView, str]] = ()) -> bool:
        """Say whether a source reaches every pin of *part* while the NC sides in *opened* are open.

        *opened* lists NC sides of Through parts as (device, part name).
        Current passes through the poles of every other Through part. So
        the result says whether *part* has power without the parts in
        *opened*. Return False when the device has no part named *part*, or
        when a pin of the part is on no point.
        """
        if part not in self.parts:
            return False
        ends = [self._on.get(pin) for pin in self.parts[part].pins]
        if any(end is None for end in ends):
            return False
        sides = frozenset((device._index, name, True) for device, name in opened)
        return self._circuit.powered({end for end in ends if end is not None}, sides)


def device_views(model: Model) -> list[DeviceView]:
    """Return a view of each device of *model*, in the order they are declared."""
    project = model.project
    col = model.collected
    indexes = {id(rec): i for i, rec in enumerate(project.devices)}
    points: list[PointView] = []
    for p in model.points:
        nodes = [col.nodes[n] for n in p.nodes]
        points.append(
            PointView(
                id=str(p.id),
                name=p.name,
                pins=tuple(n.text for n in nodes if n.kind == "pin"),
                rails=tuple(col.nodes[n].text for n in p.rails),
            )
        )
    uses = sorted(
        [*col.uses, *col.starts, *col.endpoints],
        key=lambda el: (el.where.file, el.where.line, el.where.col),
    )
    circuit = Circuit.of(model)
    views: list[DeviceView] = []
    for index, rec in enumerate(project.devices):
        on: dict[str, PointView | None] = {}
        at: dict[str, int | None] = {}
        for name in rec.pins:
            at[name] = model.point_of.get(col.pin(rec, name))
            point = at[name]
            on[name] = None if point is None else points[point]
        mine = {col.pin(rec, name) for name in rec.pins}
        views.append(
            DeviceView(
                tag=rec.tag,
                type=rec.type,
                where=rec.where,
                options=MappingProxyType(dict(rec.options)),
                parts=MappingProxyType({name: _part(name, p) for name, p in rec.parts.items()}),
                pins=tuple(rec.pins),
                points=MappingProxyType(on),
                uses=tuple(
                    UseView(el.part or "", el.nc, el.written or el.text, el.where)
                    for el in uses
                    if el.device is rec
                ),
                jumpers=tuple(
                    JumperView(
                        j.device.tag,
                        j.name,
                        (col.nodes[j.a].text, col.nodes[j.b].text),
                        j.jumper.when,
                    )
                    for j in col.jumpers
                    if j.a in mine or j.b in mine
                ),
                parts_on_host=rec.parts_on_host,
                part=rec.part,
                maker=rec.maker,
                catalog=rec.catalog,
                ratings=with_tolerances(rec.ratings),
                values=with_tolerances(rec.values),
                stated_by=MappingProxyType(dict(rec.stated_by)),
                _index=index,
                # A strip that takes a plug, such as a ZIPLink module, has no view.
                _hosts=tuple(indexes[id(host)] for host in rec.hosts if id(host) in indexes)
                if id(rec) in col.fits
                else (),
                _mounted=tuple(indexes[id(m)] for m in rec.mounted if id(m) in col.fits),
                _on=MappingProxyType(at),
                _circuit=circuit,
            )
        )
    every = tuple(views)
    for view in views:
        # The views refer to each other, so the tuple is set once they all exist.
        object.__setattr__(view, "_all", every)
    return views


def _part(name: str, part: Part) -> PartView:
    if not isinstance(part, Through):
        return PartView(name, part.role, part.pin_names, part.default, symbol=part.symbol)
    poles = tuple((a.name, b.name) for a, b in part.poles)
    nc = tuple((a.name, b.name) for a, b in part.nc)
    return PartView(name, part.role, part.pin_names, part.default, poles, nc, part.symbol)
