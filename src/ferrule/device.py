"""Device instances, and the references that rows and declarations are written with.

A device type is a dataclass whose fields are its declaration options, with
its parts as unannotated class attributes:

    @dataclass(kw_only=True)
    class Contactor(Device):
        aux: Literal["NO", "NC"] | None = None
        coil = Load("A1", Return("A2"), default=True)

        def define(self):
            parts = super().define()
            if self.aux == "NO":
                parts["aux"] = Contact(no=("54", "53"))
            return parts

Declaring a device records it. A Device knows its definition well enough to
refuse an unknown part or pin name, and nothing more. Which pins a row joins
is decided by the build.
"""

from __future__ import annotations

import ast
import re
import types
import typing
import weakref
from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, fields
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, Self, TypeVar, overload

from ferrule.context import current, user_frame, where
from ferrule.findings import Finding, RecordError, UnknownName, Where, site
from ferrule.names import call_node, node_where
from ferrule.parts import (
    HOST,
    Attach,
    Decl,
    Joins,
    Jumper,
    Part,
    Pin,
    PinFunction,
    PinLike,
    Through,
    pins_named,
)
from ferrule.project import DeviceRec, Element, PinDecl, RecordedProject, UnusedDecl, Verb, py_name

if TYPE_CHECKING:
    from ferrule.view import DeviceView

ROLES: dict[Verb, tuple[str, ...]] = {
    "wire": ("Through",),
    "load": ("Load", "Transform"),
    "sense": ("Input",),
    "power": ("Source",),
}
_BASE_FIELDS = ("tag", "description", "part", "fitted", "leads")
_RANGE = re.compile(r"^(\D*)(\d+)\.\.(\D*)(\d+)$")


class OptionError(RecordError, TypeError):
    """Raised when a declaration gives an option a value its type does not allow."""


def _labels(value: object) -> tuple[str, ...]:
    return tuple(s.strip() for s in str(value).split(","))


class Ref:
    """A device, or one of its parts, as written in a row: `C1`, `~OL1.trip("17")`.

    `part` is None for the bare device name. `labels` are the wire numbers or
    supply names written in the call, split at commas.
    """

    __slots__ = ("device", "labels", "nc", "part", "where")

    def __init__(
        self,
        device: Device,
        part: str | None,
        labels: tuple[str, ...] = (),
        nc: bool = False,
        at: Where | None = None,
    ) -> None:
        self.device = device
        self.part = part
        self.labels = labels
        self.nc = nc
        self.where = at or where()

    def __call__(self, labels: str | int) -> Ref:
        """Label the wire that leaves this part, or name a supply output: `C1("L4,L5,L6")`."""
        return Ref(self.device, self.part, _labels(labels), self.nc, where())

    def __invert__(self) -> Ref:
        """Use the normally closed side of this contact."""
        return Ref(self.device, self.part, self.labels, not self.nc, where())

    @property
    def text(self) -> str:
        name = py_name(self.device.tag)
        return ("~" if self.nc else "") + (name if self.part is None else f"{name}.{self.part}")

    def __repr__(self) -> str:
        labels = f"({','.join(self.labels)!r})" if self.labels else ""
        return f"<{self.text}{labels}>"


class RefList:
    """A family of indexed parts before the index: `PLC1.x` in `PLC1.x[1]`."""

    def __init__(self, device: Device, name: str) -> None:
        self.device = device
        self.name = name

    def __getitem__(self, index: int) -> Ref:
        key = f"{self.name}[{index}]"
        if key not in self.device._parts:
            raise UnknownName(
                "unknown-part",
                where(),
                f"{self.device.tag} has no part {key}",
                f"use {_family_range(self.device, self.name)}",
            )
        return Ref(self.device, key)

    def __repr__(self) -> str:
        return f"<{py_name(self.device.tag)}.{self.name}>"


class Each:
    """Declares a family of indexed parts that `define()` builds as `"x[1]"`, `"x[2]"`, ...

    Write it as a class attribute, `x = Each()`, so that an editor knows
    `PLC1.x[1]` is a reference.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    @typing.overload
    def __get__(self, obj: None, owner: type | None = None) -> Self: ...
    @typing.overload
    def __get__(self, obj: object, owner: type | None = None) -> RefList: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        if obj is None:
            return self
        return obj._lookup(self.attr)  # ty: ignore[missing-attribute]


V = TypeVar("V")
_REQUIRED: Any = object()


class PartOption(Generic[V]):
    """An option that builds a part of the same name: Contactor's `aux`, Breaker's `poles`.

    Write it as a dataclass field, `aux: PartOption[Literal["NO", "NC"] | None] =
    PartOption(None)`, or `PartOption()` for an option the declaration must
    give. The device's `__init__` accepts the option value, and `__set__`
    stores it. On a device,
    `C1.aux` is the part, so an editor types it as a reference. `define()`
    reads the value with `self.option("aux")`, and the record keeps it in
    `options`.

    Type checkers show an option with no default as optional. A declaration
    that leaves it out still fails when it runs.
    """

    def __init__(self, default: V = _REQUIRED) -> None:
        self.default = default
        self.name = ""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> V: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> Ref: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        if obj is None:
            # `dataclass` reads the default through the class. AttributeError
            # tells it there is none.
            if self.default is _REQUIRED:
                raise AttributeError(self.name)
            return self.default
        return obj._ref(self.name)  # ty: ignore[missing-attribute]

    def __set__(self, obj: object, value: V) -> None:
        obj.__dict__.setdefault("_options", {})[self.name] = value


@dataclass(eq=False, repr=False)
class Device:
    """Base for device types. Declaring an instance records it in the current project.

    `tag` is the name on the drawing. `description` is the text printed under
    it. `part` is the catalog part number. `fitted` lists accessories and
    devices mounted on this one. `leads` maps pins to factory lead colours.
    A lead key is a pin name, `"in"` or `"out"` for the one pole of the
    device's only Through part, or `"part.in"` and `"part.out"`.

    A subclass sets `terminals` when the drawing order of its pins differs
    from the order its parts list them, `links` for the pin rows that its
    supplied jumpers can join, and `drawn_as = "block"` for a device drawn as
    one block with every terminal. A rule that no flag on a part covers is a
    `check(view)` static method.
    """

    tag: str
    description: str | None = None
    _: KW_ONLY
    part: str | None = None
    fitted: Sequence[Device] = ()
    leads: Mapping[str, str] | None = None

    terminals: ClassVar[tuple[PinLike, ...]] = ()
    links: ClassVar[tuple[tuple[str, ...], ...]] = ()
    drawn_as: ClassVar[str | None] = None
    _class_defs: ClassVar[dict[str, Decl]] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        defs = dict(cls._class_defs)
        for name, value in vars(cls).items():
            if isinstance(value, Part | Pin | Each | Attach | Jumper | Joins):
                _check_part_name(cls, name)
            if isinstance(value, Part | Pin | Attach | Jumper | Joins):
                defs[name] = value
        rule = vars(cls).get("check")
        if rule is not None and not isinstance(rule, staticmethod):
            raise TypeError(
                f"{cls.__name__}.check: declare it with @staticmethod. A rule reads only the "
                "view that the build passes to it."
            )
        cls._class_defs = defs

    def __post_init__(self) -> None:
        project = current()
        at = where()
        cls = type(self)
        _use_identity(cls)
        if not project._locations:
            raise RecordError(
                "outside-location",
                at,
                "declared outside a Location block, so nothing says where it is mounted",
                f'declare it inside one: with MAIN: {py_name(self.tag)} = {cls.__name__}("{self.tag}", ...)',
            )
        options = {f.name: self.option(f.name) for f in fields(self) if f.name not in _BASE_FIELDS}
        _check_literals(self, options, at)
        parts, pins, attach, jumpers, joins = _assemble(cls, self.define(), tuple(self.terminals))
        self._parts = parts
        self._pins = pins
        rec = DeviceRec(
            tag=self.tag,
            type=cls.__name__,
            description=self.description,
            part=self.part,
            location=project._locations[-1],
            options=options,
            pins=pins,
            parts=parts,
            leads={},
            links=cls.links,
            drawn_as=cls.drawn_as,
            where=at,
            attach=attach,
            jumpers=jumpers,
            joins=joins,
            check=cls.check,
        )
        self._rec = rec
        for key, colour in (self.leads or {}).items():
            rec.leads[self._lead_pin(key, at)] = colour
        for item in self.fitted:
            if isinstance(item, Device) and item._rec.host is not None:
                project.report(
                    "fitted-twice",
                    site(at, token=py_name(item.tag)),
                    site(item._rec.host.where, token=py_name(item.tag)),
                    problem=f"{item.tag} is fitted to {item._rec.host.tag} and {self.tag}.",
                    hint=f"list {item.tag} in one fitted= only",
                )
            elif isinstance(item, Device):
                rec.fitted.append(item._rec)
                item._rec.host = rec
            else:
                project.report(
                    "fitted-item",
                    site(at, "not a device", _written(item)),
                    hint="list declared devices only, such as fitted=[OL1]",
                )
        for other in project.devices:
            if other.tag == self.tag:
                tag = f'"{self.tag}"'
                project.report(
                    "duplicate-tag",
                    site(at, token=tag),
                    site(other.where, token=tag),
                    problem=f"The tag {self.tag} is declared twice.",
                    hint="give each device its own tag",
                )
                break
        project.devices.append(rec)

    def define(self) -> dict[str, Decl]:
        """Return the parts, lone pins, attachment points, jumpers and joins of this device.

        Parts and pins come in drawing order. The default returns the class
        attributes. Override it when the parts depend on the declaration's
        options, and start from `super().define()`.
        """
        return dict(self._class_defs)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Return the findings of the rules that belong to this type of device.

        The build calls it for each device once the model is resolved. *view*
        is read-only. It holds the device's pins and the points they are on,
        the rows that use its parts, and its host and fitted devices. Override
        it with a static method. The default has no rules.
        """
        return []

    def option(self, name: str) -> Any:
        """Return the value the declaration gave option *name*.

        `define()` reads a PartOption through this, because `self.aux` means
        the part of that name.
        """
        options = self.__dict__.get("_options", {})
        return options[name] if name in options else getattr(self, name)

    # ── rows ────────────────────────────────────────────────────────────

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_") or "_parts" not in self.__dict__:
            raise AttributeError(name)
        return self._lookup(name)

    def _lookup(self, name: str) -> Ref | RefList:
        if name in self._parts:
            return Ref(self, name)
        if any(key.startswith(name + "[") for key in self._parts):
            return RefList(self, name)
        raise UnknownName(
            "unknown-part",
            where(),
            f"{type(self).__name__} has no part {name!r}",
            f"use one of its parts: {_part_list(self)}",
            token=name,
        )

    def _ref(self, name: str | None) -> Ref:
        if name is None or "_parts" not in self.__dict__:
            raise AttributeError(name)
        ref = self._lookup(name)
        if not isinstance(ref, Ref):
            raise AttributeError(name)
        return ref

    def __call__(self, labels: str | int) -> Ref:
        """Label the wire that leaves the device's default part: `CB1("L10,L11,L12")`."""
        return Ref(self, None, _labels(labels))

    def __invert__(self) -> Ref:
        """Use the normally closed side of the device's contact."""
        return Ref(self, None, nc=True)

    def __repr__(self) -> str:
        return f'{type(self).__name__}("{self.tag}")'

    # ── declarations ────────────────────────────────────────────────────

    def pin(self, what: Any, point: Any = None, /, *, jumpered: bool = False) -> Self:
        """Connect pins that no row reaches: `.pin(Return, DC_0V)` or `.pin({Earth: PE, ...})`.

        *what* is a pin function, a pin label, a range such as `"1..4"`, a part
        name, or a tuple of these. `jumpered=True` says the pins are linked by
        the jumpers supplied with the device.
        """
        project = current()
        at = where()
        items = list(what.items()) if isinstance(what, dict) else [(what, point)]
        places, extra = _pin_places(project, len(items), isinstance(what, dict))
        if isinstance(what, dict) and point is not None:
            project.report(
                "pin-extra",
                site(extra or at, "not used, because the dict gives each pin its point"),
                hint=f"remove {_describe(point)}, or put it in the dict",
            )
        for (key, target), (what_at, target_at) in zip(items, places, strict=True):
            resolved = self._resolve(key, what_at or at)
            if resolved is None:
                _report_bad_key(project, key, what_at or at)
                continue
            pins = tuple(dict.fromkeys(name for name, _ in resolved))
            via = tuple(dict.fromkeys(name for name, by_function in resolved if by_function))
            project.pin_decls.append(
                PinDecl(
                    device=self._rec,
                    what=_key_text(key),
                    pins=pins,
                    function_pins=via,
                    target=_pin_target(project, target, target_at or at),
                    jumpered=jumpered,
                    where=at,
                    what_at=what_at,
                    target_at=target_at,
                )
            )
        return self

    def unused(self, *what: Any) -> Self:
        """Declare pins left unconnected on purpose: labels, part names, or nothing for all.

        An earth pin can't be left unused. With no arguments, earth pins stay
        to be connected.
        """
        project = current()
        at = where()
        places: dict[str, tuple[Where, str]] = {}
        if not what:
            pins = [name for name, pin in self._pins.items() if pin.function != "Earth"]
        else:
            pins = []
            for key, key_at in zip(what, _arg_places(project, "unused", len(what)), strict=True):
                key_at = key_at or at
                resolved = self._resolve(key, key_at)
                if resolved is None:
                    _report_bad_key(project, key, key_at)
                    continue
                for name, _ in resolved:
                    if self._pins[name].function == "Earth":
                        project.report(
                            "unused-earth",
                            site(key_at, f"{name} is an earth pin", _written(key)),
                            hint=f"connect it instead: {py_name(self.tag)}.pin(Earth, PE)",
                        )
                    else:
                        pins.append(name)
                        # The caret goes under the pin's own label when the key writes it.
                        token = f'"{name}"' if name in _key_labels(key) else ""
                        places.setdefault(name, (key_at, token))
        project.unused_decls.append(
            UnusedDecl(
                device=self._rec,
                what=tuple(_key_text(k) for k in what),
                pins=tuple(dict.fromkeys(pins)),
                where=at,
                places=places,
            )
        )
        return self

    def _resolve(self, key: Any, at: Where) -> list[tuple[str, bool]] | None:
        """Return the pins *key* names, each with whether a pin function chose it.

        Return None when *key* is not something that can name a pin.
        """
        if isinstance(key, PinFunction):
            found = [(n, True) for n, p in self._pins.items() if p.function == key.name]
            if not found:
                raise UnknownName(
                    "unknown-pin",
                    at,
                    f"{type(self).__name__} has no {key.name} pin",
                    f"name the pin instead: {', '.join(self._pins)}",
                    token=key.name,
                )
            return found
        if isinstance(key, tuple):
            out: list[tuple[str, bool]] = []
            for item in key:
                one = self._resolve(item, at)
                if one is None:
                    return None
                out += one
            return out
        if isinstance(key, Pin):
            # A lone pin written as a class attribute: `LS4.pin(LS4.ret, DC_0V)`.
            key = key.name
        if isinstance(key, int) and not isinstance(key, bool):
            key = str(key)
        if not isinstance(key, str):
            return None
        return [(n, False) for n in self._names(key, at)]

    def _names(self, key: str, at: Where) -> list[str]:
        named = pins_named(self._parts, self._pins, key)
        if named:
            return named
        m = _RANGE.match(key)
        if m and m[3] in ("", m[1]) and int(m[2]) <= int(m[4]):
            return [
                name
                for i in range(int(m[2]), int(m[4]) + 1)
                for name in self._names(f"{m[1]}{i}", at)
            ]
        raise UnknownName(
            "unknown-pin",
            at,
            f"{type(self).__name__} has no pin or part {key!r}",
            f"use a pin ({', '.join(p.text for p in self._pins.values())}) "
            f"or a part ({_part_list(self)})",
            token=f'"{key}"',
        )

    def _lead_pin(self, key: str, at: Where) -> str:
        """Return the pin a `leads=` key names."""
        part_name, _, side = key.rpartition(".")
        if side in ("in", "out"):
            if part_name:
                part = self._parts.get(part_name)
            else:
                throughs = [p for p in self._parts.values() if isinstance(p, Through)]
                part = throughs[0] if len(throughs) == 1 else None
            if isinstance(part, Through):
                poles = part.poles or part.nc
                if len(poles) == 1 and not (part.poles and part.nc):
                    return poles[0][0 if side == "in" else 1].name
        if key in self._pins:
            return key
        raise UnknownName(
            "unknown-pin",
            at,
            f"{key!r} is not one of {self.tag}'s pins",
            f"use a pin ({', '.join(self._pins)}), or 'in' and 'out' for a one-pole part",
            token=f'"{key}"',
        )


def _part_list(device: Device) -> str:
    names: dict[str, None] = {}
    for key in device._parts:
        family = key.split("[")[0]
        names[family + (f"[{_family_range(device, family, bare=True)}]" if "[" in key else "")] = (
            None
        )
    return ", ".join(names) or "none"


def _family_range(device: Device, family: str, bare: bool = False) -> str:
    idx = [int(k[len(family) + 1 : -1]) for k in device._parts if k.startswith(family + "[")]
    span = f"{min(idx)}..{max(idx)}"
    return span if bare else f"{family}[{min(idx)}] to {family}[{max(idx)}]"


def _key_text(key: Any) -> str:
    if isinstance(key, PinFunction):
        return key.name
    if isinstance(key, tuple):
        return "(" + ", ".join(_key_text(k) for k in key) + ")"
    # Written with double quotes, as the drawing file writes them.
    if isinstance(key, Pin):
        return f'"{key.name}"'
    if isinstance(key, str):
        return f'"{key}"'
    return repr(key)


def _report_bad_key(project: RecordedProject, key: Any, at: Where) -> None:
    project.report(
        "pin-what",
        site(at, "can't name a pin", _written(key)),
        hint="name pins with a pin function (Return, Supply, Earth, Shield), a label such "
        'as "A2", a range such as "1..4", a part name such as "ch[2]", or a tuple of these',
    )


def _pin_places(
    project: RecordedProject, count: int, is_dict: bool
) -> tuple[list[tuple[Where | None, Where | None]], Where | None]:
    """Return where the running `.pin()` writes each pin key and point, and its extra argument.

    The extra argument is a point given after a dict. Places that can't be
    read from the source are None.
    """
    blank: list[tuple[Where | None, Where | None]] = [(None, None)] * count
    frame = user_frame()
    found = call_node(project, frame, "pin") if frame is not None else None
    if frame is None or found is None or not found[1].args:
        return blank, None
    source, call = found
    file = frame.f_code.co_filename

    def at(node: ast.expr | None) -> Where | None:
        return None if node is None else node_where(source, file, node)

    first = call.args[0]
    second = call.args[1] if len(call.args) > 1 else None
    if not is_dict:
        return [(at(first), at(second))], None
    if not isinstance(first, ast.Dict) or len(first.keys) != count:
        return blank, at(second)
    return [(at(k), at(v)) for k, v in zip(first.keys, first.values, strict=True)], at(second)


def _arg_places(project: RecordedProject, name: str, count: int) -> list[Where | None]:
    """Return where the running call to *name* writes each of its *count* arguments.

    Places that can't be read from the source are None.
    """
    frame = user_frame()
    found = call_node(project, frame, name) if frame is not None else None
    if frame is None or found is None or len(found[1].args) != count:
        return [None] * count
    source, call = found
    return [node_where(source, frame.f_code.co_filename, arg) for arg in call.args]


def _key_labels(key: Any) -> set[str]:
    """Return the pin labels that *key* writes as strings, such as {"1", "2"} for ("1", "2")."""
    if isinstance(key, str):
        return {key}
    if isinstance(key, tuple):
        return {item for item in key if isinstance(item, str)}
    return set()


def _written(item: Any) -> str:
    """Return how a drawing file most likely writes *item*, for finding it on the line."""
    if isinstance(item, Device):
        return py_name(item.tag)
    if isinstance(item, str):
        return f'"{item}"'
    return _key_text(item)


def _pin_target(project: RecordedProject, target: Any, at: Where) -> Any:
    from ferrule.declare import Rail
    from ferrule.project import Point

    if isinstance(target, Rail | Point):
        return target
    if isinstance(target, Ref | Device):
        el = to_element(target, "power")
        if el.part is not None and el.device.parts[el.part].role == "Source":
            return el
    project.report(
        "pin-target",
        site(at, "not a point"),
        hint="give a Rail, a supply output such as PWS1.neg, or a point named with `as NAME`",
    )
    return None


def _describe(item: Any) -> str:
    if isinstance(item, Ref):
        return item.text
    if isinstance(item, Device):
        return py_name(item.tag)
    return repr(item)


def _check_part_name(cls: type, name: str) -> None:
    base = name.split("[")[0]
    if base in _reserved():
        raise TypeError(
            f"{cls.__name__}.{base}: a part can't be called {base!r}, because Device "
            "already uses that name. Rename the part."
        )


def _reserved() -> set[str]:
    return {n for n in dir(Device) if not n.startswith("_")} | set(_BASE_FIELDS)


def _use_identity(cls: type) -> None:
    # `@dataclass` gives a subclass field-by-field equality and no hash. A device
    # is one physical thing, so two declarations with equal options are still
    # two devices. Restore identity once per type.
    if cls.__dict__.get("__hash__", 0) is None:
        cls.__eq__ = object.__eq__
        cls.__hash__ = object.__hash__


_LITERALS: weakref.WeakKeyDictionary[type, dict[str, tuple[Any, ...]]] = weakref.WeakKeyDictionary()


def _check_literals(device: Device, options: dict[str, Any], at: Where) -> None:
    cls = type(device)
    allowed = _LITERALS.get(cls)
    if allowed is None:
        allowed = {}
        try:
            hints = typing.get_type_hints(cls)
        except Exception:  # a hint that doesn't evaluate is not ours to check
            hints = {}
        for f in fields(cls):
            hint = hints.get(f.name)
            if typing.get_origin(hint) is PartOption:
                hint = typing.get_args(hint)[0]
            values = _literal_values(hint)
            if values is not None:
                allowed[f.name] = values
        _LITERALS[cls] = allowed
    for name, values in allowed.items():
        value = options[name] if name in options else getattr(device, name)
        if not any(value == v and type(value) is type(v) for v in values):
            shown = ", ".join(repr(v) for v in values)
            raise OptionError(
                "option-value",
                at,
                f"{name}={value!r} is not allowed",
                f"give {name} one of {shown}",
                token=f"{name}=",
            )


def _literal_values(hint: Any) -> tuple[Any, ...] | None:
    if hint is None:
        return None
    if typing.get_origin(hint) is Literal:
        return typing.get_args(hint)
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        values: list[Any] = []
        for arg in typing.get_args(hint):
            if arg is type(None):
                values.append(None)
            elif typing.get_origin(arg) is Literal:
                values += typing.get_args(arg)
            else:
                return None
        return tuple(values)
    return None


def _assemble(
    cls: type[Device], defs: dict[str, Decl], terminals: tuple[PinLike, ...]
) -> tuple[
    dict[str, Part],
    dict[str, Pin],
    dict[str, Attach],
    dict[str, Jumper],
    tuple[tuple[str, ...], ...],
]:
    """Return the parts, the pins in drawing order, the attachment points, the jumpers and the joins.

    Raise TypeError when the type contradicts itself, such as an attachment
    point on a pin that the type does not have.
    """
    pins: dict[str, Pin] = {}
    parts: dict[str, Part] = {}
    attach: dict[str, Attach] = {}
    jumpers: dict[str, Jumper] = {}
    joins: dict[str, Joins] = {}

    def add(pin: Pin) -> None:
        old = pins.get(pin.name)
        if old is None:
            pins[pin.name] = pin
            return
        if old.function and pin.function and old.function != pin.function:
            raise TypeError(f"{cls.__name__}: pin {pin.name} has two functions.")
        pins[pin.name] = Pin(
            pin.name,
            function=old.function or pin.function,
            label=old.label or pin.label,
            confirmed=old.confirmed and pin.confirmed,
            spare=old.spare or pin.spare,
        )

    for name, item in defs.items():
        if isinstance(item, Part):
            _check_part_name(cls, name)
            parts[name] = item
            for pin in item.pins:
                add(pin)
        elif isinstance(item, Pin):
            add(item)
        elif isinstance(item, Attach):
            attach[name] = item
        elif isinstance(item, Jumper):
            jumpers[name] = item
        elif isinstance(item, Joins):
            joins[name] = item
        else:
            raise TypeError(
                f"{cls.__name__}.define(): {name} is not a Part, a Pin, an Attach, a Jumper "
                "or a Joins."
            )
    if terminals:
        order = [t if isinstance(t, Pin) else Pin(str(t)) for t in terminals]
        names = [t.name for t in order]
        extra = [n for n in pins if n not in names]
        if extra:
            raise TypeError(f"{cls.__name__}.terminals does not list {', '.join(extra)}.")
        for pin in order:
            add(pin)
        pins = {n: pins[n] for n in names}
    for verb, roles in ROLES.items():
        marked = [n for n, p in parts.items() if p.default and p.role in roles]
        if len(marked) > 1:
            raise TypeError(
                f"{cls.__name__}: {', '.join(marked)} are all marked default for {verb}(). "
                "Mark at most one."
            )
    for name, point in attach.items():
        _known(cls, name, point.pins, pins)
    for name, group in joins.items():
        _known(cls, name, group.pins, pins)
    for name, part in parts.items():
        guards = part.guards
        if guards is not None and not guards.startswith(HOST):
            if not pins_named(parts, pins, guards):
                raise TypeError(
                    f"{cls.__name__}.{name}: the type has no pin, label or part {guards} to guard."
                )
    own = {f.name for f in fields(cls)}
    for name, jumper in jumpers.items():
        for end in jumper.ends:
            if end.startswith(HOST):
                continue
            named = pins_named(parts, pins, end)
            if not named:
                raise TypeError(f"{cls.__name__}.{name}: the type has no pin, label or part {end}.")
            if len(named) > 1:
                raise TypeError(
                    f"{cls.__name__}.{name}: {end} names {len(named)} pins. A jumper end is one pin."
                )
        if jumper.when in own:
            raise TypeError(
                f"{cls.__name__}.{name}: when={jumper.when!r} names an option of "
                f"{cls.__name__}. A jumper's when= must name an option of the host that "
                f"{cls.__name__} is fitted to."
            )
    return parts, pins, attach, jumpers, tuple(group.pins for group in joins.values())


def _known(cls: type, what: str, names: Sequence[str], pins: Mapping[str, Pin]) -> None:
    unknown = [n for n in names if n not in pins]
    if unknown:
        raise TypeError(f"{cls.__name__}.{what}: the type has no pin {', '.join(unknown)}.")


def default_part(rec: DeviceRec, verb: Verb) -> str | None:
    """Return the part a bare device name means for *verb*, or None if the type marks none."""
    if len(rec.parts) == 1:
        return next(iter(rec.parts))
    for name, part in rec.parts.items():
        if part.default and part.role in ROLES[verb]:
            return name
    return None


def to_element(
    item: Ref | Device, verb: Verb, *, at: Where | None = None, written: str | None = None
) -> Element:
    """Return the Element for a device or part reference, resolving a bare name for *verb*.

    *at* is where the row names it, and *written* the text it wrote there. A
    reference kept in a variable (`DC_24V = PWS1.pos("24vdc")`) was made on
    another line, so without *at* the Element has the line of the reference.
    """
    ref = item if isinstance(item, Ref) else Ref(item, None)
    rec = ref.device._rec
    part = ref.part if ref.part is not None else default_part(rec, verb)
    return Element(
        device=rec,
        part=part,
        bare=ref.part is None,
        nc=ref.nc,
        labels=ref.labels,
        where=at or ref.where,
        written=written,
    )
