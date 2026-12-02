"""The read-only view of one device, which a device type's `check(view)` rule reads.

`device_views(model)` returns a view of each device in the resolved model.
A view is made of strings, tuples, frozen records and read-only mappings.
A rule that reads the view can't change what the build resolved.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from ferrule.findings import Where
from ferrule.project import py_name

if TYPE_CHECKING:
    from ferrule.resolve import Model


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

    `part` is the part's name, and `nc` is True when the row wrote `~`.
    `written` is the text that the row wrote, such as `~OL1.trip("17")`.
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


@dataclass(frozen=True, eq=False)
class DeviceView:
    """One device as a `check(view)` rule sees it.

    `options` are the declaration's options. `pins` lists the pin names in
    drawing order, and `points` maps each to the point it is on, or None.
    `uses` lists the rows that use its parts, in the order of the files.
    `jumpers` lists the jumpers that the build adds with an end on it.
    `host` is the device it is fitted to, and `fitted` the devices fitted
    to it.
    """

    tag: str
    type: str
    where: Where
    options: Mapping[str, Any]
    pins: tuple[str, ...]
    points: Mapping[str, PointView | None]
    uses: tuple[UseView, ...]
    jumpers: tuple[JumperView, ...]
    _host: int | None = field(default=None, repr=False)
    _fitted: tuple[int, ...] = field(default=(), repr=False)
    _all: tuple[DeviceView, ...] = field(default=(), repr=False)

    @property
    def name(self) -> str:
        """The Python name that the drawing file most likely gives the device."""
        return py_name(self.tag)

    @property
    def host(self) -> DeviceView | None:
        """The device that this one is fitted to, or None."""
        return None if self._host is None else self._all[self._host]

    @property
    def fitted(self) -> tuple[DeviceView, ...]:
        """The devices fitted to this one, in the order `fitted=` lists them."""
        return tuple(self._all[i] for i in self._fitted)


def device_views(model: Model) -> list[DeviceView]:
    """Return a view of each device of *model*, in the order they are declared."""
    project = model.project
    col = model.collected
    index = {id(rec): i for i, rec in enumerate(project.devices)}
    points: list[PointView] = []
    for p in model.points:
        nodes = [col.nodes[n] for n in p.nodes]
        points.append(
            PointView(
                id=p.id,
                name=p.name,
                pins=tuple(n.text for n in nodes if n.kind == "pin"),
                rails=tuple(col.nodes[n].text for n in p.rails),
            )
        )
    uses = sorted(
        [*col.uses, *col.endpoints], key=lambda el: (el.where.file, el.where.line, el.where.col)
    )
    views: list[DeviceView] = []
    for rec in project.devices:
        on: dict[str, PointView | None] = {}
        for name in rec.pins:
            at = model.point_of.get(col.pin(rec, name))
            on[name] = None if at is None else points[at]
        mine = {col.pin(rec, name) for name in rec.pins}
        views.append(
            DeviceView(
                tag=rec.tag,
                type=rec.type,
                where=rec.where,
                options=MappingProxyType(dict(rec.options)),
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
                _host=index.get(id(rec.host)) if rec.host is not None else None,
                _fitted=tuple(index[id(f)] for f in rec.fitted),
            )
        )
    every = tuple(views)
    for view in views:
        # The views refer to each other, so the tuple is set once they all exist.
        object.__setattr__(view, "_all", every)
    return views
