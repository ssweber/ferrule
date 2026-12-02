"""What a device type says about itself: its pins, its parts with their roles, and how it fits.

A device type lists parts as class attributes (`coil = Load("A1", Return("A2"))`),
or builds them in `define()` when they depend on the declaration. Attachment
points (`Attach`) and jumpers (`Jumper`) are declared the same way. Nothing
here records a drawing. These objects are the definitions that a recorded
device refers to.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, overload

if TYPE_CHECKING:
    from ferrule.device import Ref

Role = Literal["Source", "Through", "Load", "Transform", "Input", "Port"]


class PinFunction:
    """A role that pins of many device types share: Return, Supply, Earth or Shield.

    In a device type, `Return("A2")` makes a pin with the function. In a
    declaration, `.pin(Return, DC_0V)` connects every pin of the device that has it.
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def __call__(self, name: str, *, label: str | None = None, confirmed: bool = True) -> Pin:
        """Return a pin called *name* that has this function."""
        return Pin(name, function=self.name, label=label, confirmed=confirmed)

    def __repr__(self) -> str:
        return self.name


Return = PinFunction("Return")
"""The always-connected side of a load: coil A2, lamp X2, prox BU."""
Supply = PinFunction("Supply")
"""A device's own power: prox BN, V+."""
Earth = PinFunction("Earth")
"""Protective earth. An earth pin can't be declared unused."""
Shield = PinFunction("Shield")
"""A cable shield or drain."""


@dataclass(frozen=True)
class Pin:
    """One screw or lead of a device.

    `label` is the text printed on the device when two pins share it (a card
    with two terminals marked "Common"). It defaults to `name`.
    `confirmed` is False for a label that no drawing, datasheet or design
    document shows. Someone must check it before anything is built from it.
    `spare` marks a pin that the device type leaves unconnected on purpose,
    such as a transformer tap that the declared voltages don't use.
    """

    name: str
    function: str | None = None
    label: str | None = None
    confirmed: bool = True
    spare: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            _not_a_pin_name(self.function or "Pin", "Pin", (self.name,), 0)

    @property
    def text(self) -> str:
        """The label printed on the device."""
        return self.label or self.name


PinLike = str | Pin


def _not_a_pin_name(kind: str, role: str, items: Sequence[Any], index: int) -> None:
    # The grammar imports this module, so the import waits until a mistake needs it.
    from ferrule.grammar import part_type

    part_type(kind, role, items, index)


def _check_pins(part: Part, items: Sequence[Any], *, poles: bool = False) -> bool:
    """Return True if each of *items* is a pin, or a pair of pins when *poles* is True.

    Otherwise report the first item that is not, and return False.
    """
    kinds = (str, Pin, tuple) if poles else (str, Pin)
    for index, item in enumerate(items):
        if not isinstance(item, kinds):
            _not_a_pin_name(type(part).__name__, part.role, items, index)
            return False
    return True


def _pin(item: PinLike, confirmed: bool) -> Pin:
    pin = item if isinstance(item, Pin) else Pin(str(item))
    return pin if confirmed else replace(pin, confirmed=False)


class Part:
    """A group of pins with one role. Subclasses set the role.

    `symbol` names the drawing symbol for the part. `default=True` makes the
    part the one that the bare device name means for the verb that takes its
    role (a contactor is its coil in `load()` and its poles in `wire()`).
    `guards` names what this part must be in series with: a pin, a label or
    a part of the same device, or `"host:X"` for one of the device that this
    one is fitted to. On an overload's trip contact, `guards="host:coil"`
    names the coil of the overload's host.
    """

    role: ClassVar[Role]

    def __init__(
        self, pins: Sequence[Pin], *, symbol: str, default: bool, guards: str | None = None
    ) -> None:
        self.pins: tuple[Pin, ...] = tuple(pins)
        self.symbol = symbol
        self.default = default
        self.guards = guards
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> Self: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> Ref: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        if obj is None:
            return self
        return obj._ref(self.attr)  # ty: ignore[missing-attribute]

    @property
    def pin_names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.pins)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({', '.join(self.pin_names)})"


Pole = tuple[PinLike, PinLike]


def _poles(args: Sequence[Any], what: str) -> tuple[Pole, ...]:
    """Read poles written as one (in, out) pair of pins, or as several pairs."""
    if not args:
        return ()
    if all(isinstance(a, str | Pin) for a in args):
        if len(args) != 2:
            raise TypeError(f"{what}: write one pole as two pins, or each pole as a pair.")
        return ((args[0], args[1]),)
    if all(isinstance(a, tuple) and len(a) == 2 for a in args):
        return tuple((a[0], a[1]) for a in args)
    raise TypeError(f"{what}: write one pole as two pins, or each pole as a pair.")


class Through(Part):
    """A path that current passes through, one (in, out) pair per pole.

    `Through("1L1", "2T1")` is one pole. `Through(("1L1", "2T1"), ("3L2", "4T2"))`
    is two. Fuses, breaker poles, overload heaters, PLC outputs and sensor
    outputs are Through parts. `~` on one is a mistake, because it is not a
    contact. Use `Contact` for a part that has a normally open or a normally
    closed side.

    `symmetric=True` means neither screw of a pole is marked as the common, so
    the declaration decides which side is fed (a relay module channel).
    """

    role = "Through"
    contact: ClassVar[bool] = False

    def __init__(
        self,
        *poles: Any,
        symbol: str = "path",
        default: bool = False,
        symmetric: bool = False,
        confirmed: bool = True,
        guards: str | None = None,
    ) -> None:
        if not _check_pins(self, poles, poles=True):
            poles = ()
        self.poles = _make_poles(_poles(poles, "Through"), confirmed)
        self.nc: tuple[tuple[Pin, Pin], ...] = ()
        self.symmetric = symmetric
        super().__init__(_unique(self.poles), symbol=symbol, default=default, guards=guards)


class Contact(Through):
    """A contact with a normally open side, a normally closed side, or both.

    The plain name in a row means the NO side, and `~` means the NC side. Give
    each side as one (in, out) pair or as several pairs. A changeover contact
    lists the common pin on both sides: `Contact(no=("C", "NO"), nc=("C", "NC"))`.
    """

    contact = True

    def __init__(
        self,
        *,
        no: Any = (),
        nc: Any = (),
        symbol: str = "contact",
        default: bool = False,
        symmetric: bool = False,
        confirmed: bool = True,
        guards: str | None = None,
    ) -> None:
        if not no and not nc:
            raise TypeError("Contact: give its NO side, its NC side, or both.")
        self.poles = _make_poles(_poles(_side(no), "Contact(no=...)"), confirmed)
        self.nc = _make_poles(_poles(_side(nc), "Contact(nc=...)"), confirmed)
        self.symmetric = symmetric
        Part.__init__(
            self, _unique(self.poles + self.nc), symbol=symbol, default=default, guards=guards
        )


def _side(value: Any) -> Sequence[Any]:
    if not value:
        return ()
    if isinstance(value, tuple) and all(isinstance(v, str | Pin) for v in value):
        return value
    return tuple(value)


def _make_poles(poles: Sequence[Pole], confirmed: bool) -> tuple[tuple[Pin, Pin], ...]:
    return tuple((_pin(a, confirmed), _pin(b, confirmed)) for a, b in poles)


def _unique(poles: Sequence[tuple[Pin, Pin]]) -> list[Pin]:
    seen: dict[str, Pin] = {}
    for pole in poles:
        for pin in pole:
            seen.setdefault(pin.name, pin)
    return list(seen.values())


class _Ends(Part):
    default_symbol: ClassVar[str] = ""

    def __init__(
        self,
        *pins: PinLike,
        symbol: str | None = None,
        default: bool = False,
        confirmed: bool = True,
    ) -> None:
        if not pins:
            raise TypeError(f"{type(self).__name__}: give at least one pin.")
        if not _check_pins(self, pins):
            pins = tuple(p if isinstance(p, str | Pin) else "?" for p in pins)
        super().__init__(
            [_pin(p, confirmed) for p in pins],
            symbol=symbol or self.default_symbol,
            default=default,
        )


class Load(_Ends):
    """Something that consumes power: a coil, lamp, solenoid, motor or horn.

    A row lands on the pins without a function. Pins with the Return function
    are the always-connected side, which the declaration pins:
    `Load("A1", Return("A2"))`.
    """

    role = "Load"
    default_symbol = "coil"

    @property
    def ins(self) -> tuple[str, ...]:
        """The pins a row lands on."""
        return tuple(p.name for p in self.pins if p.function != "Return")

    @property
    def returns(self) -> tuple[str, ...]:
        """The pins with the Return function."""
        return tuple(p.name for p in self.pins if p.function == "Return")


class Transform(Load):
    """A load whose outputs are Sources: a power supply's input, a transformer's primary."""

    role = "Transform"
    default_symbol = "transform"


class Input(_Ends):
    """An input that something reads: a PLC input or an analog channel."""

    role = "Input"
    default_symbol = "input"


class Source(_Ends):
    """Where a circuit can start: a supply output, a transformer secondary, a thermocouple."""

    role = "Source"
    default_symbol = "source"


class Port(_Ends):
    """A connector that a Cable joins, such as an Ethernet jack."""

    role = "Port"
    default_symbol = "port"


class Attach:
    """An attachment point: pins where another device can be fitted, and its kind.

    `fitted=[OL1]` joins an attachment point of OL1 to one of its host's
    with the same kind, pin by pin in the order each lists them. The point
    that they make has no wire and no number. The kind says which side of a
    device the point is on, so `Attach("2T1", "4T2", "6T3", kind="iec-3p-load")`
    on a contactor fits only an overload's `Attach("1L1", "3L2", "5L3",
    kind="iec-3p-load")`. An attachment point with no pins fits mechanically,
    as an auxiliary contact block does.
    """

    def __init__(self, *pins: str, kind: str) -> None:
        self.pins: tuple[str, ...] = tuple(str(p) for p in pins)
        self.kind = kind
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        return f"Attach({', '.join(self.pins)}, kind={self.kind!r})"


class Jumper:
    """A jumper that the device adds between two pins, such as a single-phase link.

    Each end is a pin of this device, or `"host:5L3"` for a pin of the device
    that this one is fitted to. An end is read the way `.pin()` reads a name,
    and it must name one pin. `when` names an option of the host. The build
    adds the jumper only when the device is fitted and its host sets that
    option to a true value. Without `when`, the build adds it whenever both
    ends exist. The jumper is a wire, so the build numbers it.
    """

    def __init__(self, a: str, b: str, *, when: str | None = None) -> None:
        self.ends: tuple[str, str] = (str(a), str(b))
        self.when = when
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        when = f", when={self.when!r}" if self.when else ""
        return f"Jumper({self.ends[0]!r}, {self.ends[1]!r}{when})"


class Joins:
    """A group of pins that are connected inside the device, such as a module's commons.

    `commons = Joins("Common-1", "Common-2", "Common-3")` puts the three pins
    on one point. The connection has no wire and no number. A type whose
    groups depend on its options returns a `Joins` from `define()`.
    """

    def __init__(self, *pins: str) -> None:
        if len(pins) < 2:
            raise TypeError("Joins needs two pins or more.")
        self.pins: tuple[str, ...] = tuple(str(p) for p in pins)
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        return f"Joins({', '.join(self.pins)})"


Decl = Part | Pin | Attach | Jumper | Joins
"""Anything that a device type declares by name: a part, a lone pin, an attachment point, a
jumper or a group of joined pins."""


HOST = "host:"
"""The prefix that names a pin, label or part of the host, as in `"host:coil"`."""


def pins_named(parts: Mapping[str, Part], pins: Mapping[str, Pin], name: str) -> list[str]:
    """Return the pins that *name* names: a pin, every pin of a part, or the pins with that label.

    This is how `.pin()` reads a name. Return an empty list when *name* is
    none of them.
    """
    if name in pins:
        return [name]
    if name in parts:
        return list(parts[name].pin_names)
    return [n for n, p in pins.items() if p.label == name]
