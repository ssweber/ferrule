"""What a device type says about itself: its pins, its parts with their roles, and how it fits.

A device type lists parts as class attributes (`coil = Load("A1", Return("A2"))`),
or builds them in `define()` when they depend on the declaration. Attachment
points (`Attach`) and jumpers (`Jumper`) are declared the same way. Nothing
here records a drawing. These objects are the definitions that a recorded
device refers to.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, overload

from ferrule.quantities import (
    HP,
    VA,
    Amps,
    Kind,
    Quantity,
    TableTolerance,
    Watts,
    accepted,
    quantity,
    shown,
    written_at,
)
from ferrule.quantities import tolerance as read_tolerance

if TYPE_CHECKING:
    from ferrule.device import Ref
    from ferrule.findings import Where
    from ferrule.project import DeviceRec

Role = Literal["Source", "Through", "Load", "Transform", "Input", "Port", "Reference", "Terminal"]

DEFINING: ContextVar[type | None] = ContextVar("ferrule.defining", default=None)
"""The device type whose own `define()` is running, or None.

`Device.__init_subclass__` wraps each type's own `define()` so that this
names the type while it runs. A `super().define()` runs the parent's
wrapper, which names the parent. Each Part, Group and Bus that is made
meanwhile, by `define()` itself or by a function that it calls, keeps the
type as its `owner`.
"""

SCREW_WIRES = 2
"""How many wires a device screw accepts when its type does not say (decisions #108)."""


def counted(wires: object) -> bool:
    """Say whether *wires* is a right `wires=`: an int above 0."""
    return type(wires) is int and wires > 0


class PinFunction:
    """A role that pins of many device types share: Return, Supply, Earth or Shield.

    In a device type, `Return("A2")` makes a pin with the function. In a
    declaration, `.pin(Return, DC_0V)` connects every pin of the device that has it.
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def __call__(
        self,
        name: str,
        *,
        label: str | None = None,
        confirmed: bool = True,
        wires: int | None = None,
    ) -> Pin:
        """Return a pin called *name* that has this function."""
        return Pin(name, function=self.name, label=label, confirmed=confirmed, wires=wires)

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
    `wires` is how many wires the screw accepts: `Pin("1", wires=4)`. Without
    it, the screw accepts two.
    """

    name: str
    function: str | None = None
    label: str | None = None
    confirmed: bool = True
    spare: bool = False
    wires: int | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            _not_a_pin_name(self.function or "Pin", "Pin", (self.name,), 0)
        if self.wires is not None and not counted(self.wires):
            _not_a_wire_count(self.function or "Pin", self.wires)

    @property
    def text(self) -> str:
        """The label printed on the device."""
        return self.label or self.name

    @property
    def accepts(self) -> float:
        """How many wires the screw accepts.

        It is infinite after a mistake in `wires=`, so that the screw gets no
        second finding.
        """
        if self.wires is None:
            return SCREW_WIRES
        return self.wires if counted(self.wires) else math.inf

    def _copy(self, **changes: Any) -> Pin:
        """Return a copy of the pin with *changes*, and report nothing again.

        `dataclasses.replace` would run `__post_init__` again and report a
        wrong `wires=` twice.
        """
        out = copy.copy(self)
        for name, value in changes.items():
            object.__setattr__(out, name, value)
        return out


PinLike = str | Pin


def _not_a_wire_count(kind: str, wires: object) -> None:
    """Report the `wires=` of a pin that is not a whole number above 0.

    *kind* is the name that the call writes, such as "Pin" or "Return". While
    a file records, this adds a finding at the call. Outside a recording it
    raises TypeError.
    """
    # These modules import this one, so the import waits until a mistake needs it.
    from ferrule.context import _active, where
    from ferrule.findings import site

    project = _active.get()
    problem = f"{wires!r} is not a number of wires"
    if project is None:
        raise TypeError(f"{kind}(wires=...): {problem}.")
    project.report(
        "pin-wires",
        site(where(), problem, "wires="),
        hint="write how many wires the screw accepts, such as wires=4",
    )


def _not_a_pin_name(
    kind: str, role: str, items: Sequence[Any], index: int, inner: object = None
) -> None:
    # The grammar imports this module, so the import waits until a mistake needs it.
    from ferrule.grammar import part_type

    part_type(kind, role, items, index, inner)


def _check_pins(part: Part, items: Sequence[Any], *, poles: bool = False) -> bool:
    """Return True if each of *items* is a pin, or a pair of pins when *poles* is True.

    Otherwise report the first item that is not, and return False. A pole
    written as a tuple is checked pin by pin, so `Through(("1L1", R1))` is
    reported too.
    """
    kinds = (str, Pin, tuple) if poles else (str, Pin)
    for index, item in enumerate(items):
        if not isinstance(item, kinds):
            _not_a_pin_name(type(part).__name__, part.role, items, index)
            return False
        if isinstance(item, tuple):
            for inner in item:
                if not isinstance(inner, str | Pin):
                    _not_a_pin_name(type(part).__name__, part.role, items, index, inner)
                    return False
    return True


def _pin(item: PinLike, confirmed: bool) -> Pin:
    pin = item if isinstance(item, Pin) else Pin(str(item))
    return pin if confirmed else pin._copy(confirmed=False)


class Part:
    """A group of pins with one role. Subclasses set the role.

    `symbol` names the drawing symbol for the part. A symbol that is not a
    str raises TypeError where the type is written. `default=True` makes the
    part the one that the bare device name means for the verb that takes its
    role (a contactor is its coil in `load()` and its poles in `wire()`).
    `guards` names what this part must be in series with: a pin, a label or
    a part of the same device, or `"host:X"` for one of the device that this
    one is fitted to. On an overload's trip contact, `guards="host:coil"`
    names the coil of the overload's host.

    `stated` maps "draw" or "rating" to the quantity that the type writes on
    the part. `at` is the line that writes it. A Load takes `draw=`, and a
    Through part takes `rating=` and `draw=`. `declared` is the line that
    makes the part, in the device type. `owner` is the device type whose own
    `define()` made the part (`DEFINING`), or the class whose body holds it.
    It is None for a part made anywhere else.

    `address` is the PLC address of a channel, which an Input, a Through or
    a Source part may state with `address=`, such as
    `Input("X1", address="X001")`. The part keeps the text as the type
    writes it, without the spaces around it, because each family of PLC
    writes its addresses its own way. It is None when the part states none.
    """

    role: ClassVar[Role]

    def __init__(
        self, pins: Sequence[Pin], *, symbol: str, default: bool, guards: str | None = None
    ) -> None:
        if not isinstance(symbol, str):
            raise TypeError(
                f"{type(self).__name__}(symbol={symbol!r}): a symbol is named in quotes, "
                'such as symbol="coil".'
            )
        self.pins: tuple[Pin, ...] = tuple(pins)
        self.declared: Where = written_at()
        self.symbol = symbol
        self.default = default
        self.guards = guards
        self.attr: str | None = None
        self.stated: dict[Kind, Quantity] = {}
        self.at: Where | None = None
        self.address: str | None = None
        self.owner: type | None = DEFINING.get()

    def _address(self, given: str | None) -> None:
        """Keep *given* as the part's PLC address. Raise TypeError when it is not text, or blank."""
        if given is None:
            return
        if not isinstance(given, str) or not given.strip():
            raise TypeError(
                f"{type(self).__name__}(address={given!r}): write the PLC address in quotes, "
                'as the PLC writes it, such as address="X001".'
            )
        self.address = given.strip()

    def _state(self, keyword: Kind, given: object, kinds: tuple[type[Quantity], ...]) -> None:
        """Parse *given* as one of *kinds* and keep it as the part's *keyword*. Otherwise report it."""
        read = None if given is None else accepted(quantity(keyword, given, kinds))
        if read is not None:
            self.stated[keyword] = read
            self.at = written_at()

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name
        # A part in a class body belongs to that class. A later class that reuses it
        # does not take it over.
        if self.owner is None:
            self.owner = owner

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

    `rating=` is what the part carries: `Amps(10)`, or `HP(5, volts="480vac")` on
    a contactor's poles. `draw=` is what the part draws for its own power,
    such as a 3-wire sensor's `Amps(0.015)`.

    `protects=True` marks a part that protects the wires after it, such as
    a fuse or the poles of a breaker. Its `rating=`, or the keyword that the
    device type maps to it, is what it trips at (design §7, "Protection").

    `address=` is the PLC address of an output channel, such as "Y001".
    """

    role = "Through"
    contact: ClassVar[bool] = False
    protects: bool = False

    def __init__(
        self,
        *poles: Any,
        symbol: str = "path",
        default: bool = False,
        symmetric: bool = False,
        confirmed: bool = True,
        guards: str | None = None,
        rating: Amps | HP | None = None,
        draw: Watts | VA | Amps | None = None,
        protects: bool = False,
        address: str | None = None,
    ) -> None:
        if not _check_pins(self, poles, poles=True):
            poles = ()
        self.poles = _make_poles(_poles(poles, "Through"), confirmed)
        self.nc: tuple[tuple[Pin, Pin], ...] = ()
        self.symmetric = symmetric
        self.protects = protects
        super().__init__(_unique(self.poles), symbol=symbol, default=default, guards=guards)
        self._state("rating", rating, (Amps, HP))
        self._state("draw", draw, (Watts, VA, Amps))
        self._address(address)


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
        rating: Amps | HP | None = None,
    ) -> None:
        if not no and not nc:
            raise TypeError("Contact: give its NO side, its NC side, or both.")
        for side in (_side(no), _side(nc)):
            if not _check_pins(self, side, poles=any(isinstance(i, tuple) for i in side)):
                no, nc = (), ()
                break
        self.poles = _make_poles(_poles(_side(no), "Contact(no=...)"), confirmed)
        self.nc = _make_poles(_poles(_side(nc), "Contact(nc=...)"), confirmed)
        self.symmetric = symmetric
        Part.__init__(
            self, _unique(self.poles + self.nc), symbol=symbol, default=default, guards=guards
        )
        self._state("rating", rating, (Amps, HP))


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
    are the always-connected side: `Load("A1", Return("A2"))`. The row's power
    block connects them with `ret=`, or you connect them with `.pin()`.

    `draw=` is what the load draws: `Watts(1.5)`, `VA(sealed=7, inrush=70)`,
    `Amps(0.05)`, or `HP(5)` for a motor.

    `tolerance=` is how far below and above its own voltage the load may
    run, from its datasheet: `0.10` is ±10 %, and `(0.15, 0.10)` is -15 %
    and +10 %. `tolerance_of("motor")` names a row of a tolerances table,
    which the build reads. A drawing's `tolerance=` on the device replaces
    it.
    """

    role = "Load"
    default_symbol = "coil"

    def __init__(
        self,
        *pins: PinLike,
        symbol: str | None = None,
        default: bool = False,
        confirmed: bool = True,
        draw: Watts | VA | Amps | HP | None = None,
        tolerance: float | tuple[float, float] | TableTolerance | None = None,
    ) -> None:
        super().__init__(*pins, symbol=symbol, default=default, confirmed=confirmed)
        self._state("draw", draw, (Watts, VA, Amps, HP))
        read = None if tolerance is None else accepted(read_tolerance("tolerance", tolerance))
        if read is not None:
            self.stated["tolerance"] = read
            self.at = written_at()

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
    """An input that something reads: a PLC input or an analog channel.

    `address=` is the PLC address of the channel, such as "X001".
    """

    role = "Input"
    default_symbol = "input"

    def __init__(
        self,
        *pins: PinLike,
        symbol: str | None = None,
        default: bool = False,
        confirmed: bool = True,
        address: str | None = None,
    ) -> None:
        super().__init__(*pins, symbol=symbol, default=default, confirmed=confirmed)
        self._address(address)


class Source(_Ends):
    """Where a circuit can start: a supply output, a transformer secondary, a thermocouple.

    `minus=True` marks the minus output of a DC supply. The minus outputs of
    several supplies may be one point.

    `address=` is the PLC address of an output channel that the type writes
    as a Source part, such as "Y001".
    """

    role = "Source"
    default_symbol = "source"

    def __init__(
        self,
        *pins: PinLike,
        symbol: str | None = None,
        default: bool = False,
        confirmed: bool = True,
        minus: bool = False,
        address: str | None = None,
    ) -> None:
        super().__init__(*pins, symbol=symbol, default=default, confirmed=confirmed)
        self.minus = minus
        self._address(address)


class Port(_Ends):
    """A connector that a Cable joins, such as an Ethernet jack."""

    role = "Port"
    default_symbol = "port"


class Reference(_Ends):
    """A pin that must be on the other side of the supply that another pin of the device is on.

    `Reference("V1", "C0")` says that C0 must be on the other side of the
    supply that V1 is on, as on a CLICK's outputs. The first pin is the one
    that the supply reaches, and the second is the reference pin. The part
    says nothing about which side is +, so a sourcing and a sinking module
    use it the same way. It draws no current by design, so no total and no
    output current counts or lists it. No row names it. The device's
    declaration connects both pins with `.pin()`. The `reference-supply`
    check reports the reference pin when the build can't tell a voltage
    between the two pins.
    """

    role = "Reference"
    default_symbol = "reference"

    def __init__(self, pin: PinLike, ref: PinLike, *, confirmed: bool = True) -> None:
        super().__init__(pin, ref, confirmed=confirmed)

    @property
    def pin(self) -> str:
        """The pin that the supply reaches."""
        return self.pins[0].name

    @property
    def ref(self) -> str:
        """The pin that must be on the other side of that supply."""
        return self.pins[1].name


class Terminal(Part):
    """One terminal of a strip, or a bank of terminals that are jumpered together: one point.

    A `Strip` makes these. No device type declares one. `bank` is True for a bank.
    """

    role = "Terminal"

    def __init__(self, name: PinLike, *, bank: bool = False) -> None:
        pin = name if isinstance(name, Pin) else Pin(name)
        super().__init__([pin], symbol="terminal", default=False)
        self.bank = bank


class Core(Terminal):
    """One core of a cable. It follows the rules of a separate terminal. A `Cable` makes these."""


class Attach:
    """An attachment point: a place on a device where another device can be fitted.

    An attachment point is a socket unless it is declared with `plug=True`.
    When you list a device in a host's `fitted=[...]`, the build puts the
    device's plug into a free socket of the same kind. It searches the host
    first, then each device fitted before this one, in the order `fitted=`
    lists them. Each socket accepts one plug. A fitted device brings its own
    sockets, so a contact block with a plug and a socket can carry the next
    block. You list a device in the `fitted=` of one host for each of its
    plugs. A mechanical interlock has two plugs, so you list it in both of
    its contactors. Each plug that the type declares needs a host.

    Each entry names pins the way `.pin()` reads a name: a pin, a label or
    a part. Fitting joins the plug's pins to the socket's pins, in the order
    each lists them. The point that they make has no wire and no number. An
    attachment point with no pins fits mechanically, as a contact block
    does. The kind decides what fits, so `Attach("1L1", "3L2", "5L3",
    kind="iec-3p-load", plug=True)` on an overload fits a contactor's
    `Attach("2T1", "4T2", "6T3", kind="iec-3p-load")` and nothing else. The
    name of the attribute means nothing to the build.
    """

    def __init__(self, *pins: str, kind: str, plug: bool = False) -> None:
        self.pins: tuple[str, ...] = tuple(str(p) for p in pins)
        self.kind = kind
        self.plug = plug
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def resolved(self, pins: Sequence[str]) -> Attach:
        """Return a copy of this attachment point that lists *pins*, the pins its entries name."""
        out = Attach(*pins, kind=self.kind, plug=self.plug)
        out.attr = self.attr
        return out

    def __repr__(self) -> str:
        plug = ", plug=True" if self.plug else ""
        return f"Attach({', '.join(self.pins)}, kind={self.kind!r}{plug})"


# A socket that a plug matches: the plug, the device with the socket, the
# socket's name in that device's type, and the socket.
Match = tuple[Attach, "DeviceRec", str, Attach]


@dataclass
class Fit:
    """How the plugs of one fitted device meet the sockets on its host and the devices before it.

    `matches` lists every socket of a plug's kind. `free` lists the ones that
    no earlier device took. It is cut to the first when the free sockets
    have no pins and the plugs that match them are interchangeable: one
    plug, or plugs of one kind with no pins. `holders` maps each taken
    socket to the device whose plug took it.
    """

    plugs: list[Attach]
    matches: list[Match]
    free: list[Match]
    holders: dict[tuple[int, str], DeviceRec]

    @property
    def one_plug(self) -> bool:
        """Say whether the free sockets all match one plug."""
        return len({id(m[0]) for m in self.free}) == 1

    @property
    def ok(self) -> bool:
        """Say whether the device fits: one free socket, and pins that pair up."""
        if len(self.free) != 1:
            return False
        plug, _, _, socket = self.free[0]
        return not plug.pins or not socket.pins or len(plug.pins) == len(socket.pins)


def fit_all(host: DeviceRec) -> list[tuple[DeviceRec, Fit]]:
    """Fit each device in *host*'s `fitted` list, in its order, and return how each one fits.

    A plug goes into a free socket of its kind on *host* or on a device that
    fitted before it, and the device then brings its own sockets. A device
    with several plugs puts one of them into *host*. The build checks that
    its other hosts take the other plugs. The build and the recorder both
    call this function, so they agree on which devices fit.
    """
    sockets = [(host, name, point) for name, point in host.attach.items() if not point.plug]
    taken: dict[tuple[int, str], DeviceRec] = {}
    out: list[tuple[DeviceRec, Fit]] = []
    for rec in host.fitted:
        plugs = [point for point in rec.attach.values() if point.plug]
        matches = [
            (plug, other, name, socket)
            for plug in plugs
            for other, name, socket in sockets
            if socket.kind == plug.kind
        ]
        free = [m for m in matches if (id(m[1]), m[2]) not in taken]
        fit = Fit(plugs, matches, free, dict(taken))
        if len(free) > 1 and _interchangeable(free, fit.one_plug):
            fit.free = free[:1]
        if fit.ok:
            _, other, name, _ = fit.free[0]
            taken[(id(other), name)] = rec
            sockets += [(rec, n, point) for n, point in rec.attach.items() if not point.plug]
        out.append((rec, fit))
    return out


def _interchangeable(free: Sequence[Match], one_plug: bool) -> bool:
    """Say whether every match in *free* fits the same way, so that the first match is enough.

    Sockets with no pins are interchangeable. Plugs with no pins and of one
    kind are interchangeable too. A mechanical interlock has two such plugs,
    and it makes no difference which one goes into this host.
    """
    if any(m[3].pins for m in free):
        return False
    return one_plug or (len({m[0].kind for m in free}) == 1 and not any(m[0].pins for m in free))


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
    on one point. Each entry names pins the way `.pin()` reads a name: a pin,
    a label or a part. `Joins("Common")` joins every pin labelled Common. The
    entries must name two pins or more. The connection has no wire and no
    number. A type whose groups depend on its options returns a `Joins` from
    `define()`.
    """

    def __init__(self, *pins: str) -> None:
        if not pins:
            raise TypeError("Joins needs two pins or more.")
        self.pins: tuple[str, ...] = tuple(str(p) for p in pins)
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        return f"Joins({', '.join(self.pins)})"


@dataclass(frozen=True)
class Faces:
    """The terminals on each face of the figure of a device drawn as a block (decisions #158).

    Each face is one string that names its terminals in the order printed
    on the device, with a space between the names: `Faces(west="C1 X1 X2",
    east="V1 Y1 Y2", south="24vdc 0V GRD")`. A face with no terminal is left
    out. A type whose faces depend on an option returns one from `sides()`.
    """

    north: str = ""
    south: str = ""
    east: str = ""
    west: str = ""


class Group:
    """Parts that share a common and a current budget, such as a PLC card's outputs.

    `outputs = Group("y", common=("V1", "V2"))` names parts that the type
    already declares. An entry is a part, such as "y[1]", or a family, such
    as "y" for y[1], y[2] and the rest. `common` names one pin or more, the
    way `.pin()` reads a name. A group adds no part and no connection, so
    rows name the same parts as before.

    The parts are all Through parts or all Input parts. An output group is
    a group of Through parts. Its ratings are `per_point=` and `per_common=`,
    each an `Amps`: the most that each output carries, and the most that the
    common carries. A generic type leaves them out, and the part class
    restates the group with them, as `C0_10DD2E_D` does. An input group
    records its common only, and either keyword on it is `rating-value`.
    `owner` is the device type whose own `define()` made the group, or
    whose body holds it, as on a Part.
    """

    def __init__(
        self,
        *parts: str,
        common: str | Sequence[str],
        per_point: Amps | None = None,
        per_common: Amps | None = None,
    ) -> None:
        if not parts:
            raise TypeError("Group needs one part or more.")
        names = (common,) if isinstance(common, str) else common
        if not isinstance(names, tuple | list) or not all(isinstance(c, str) for c in names):
            raise TypeError(
                f"Group: common={shown(common)} is not a pin name. "
                'Write a name such as common="C1", or several, such as common=("V1", "V2").'
            )
        if not names:
            raise TypeError("Group needs a common pin.")
        self.parts: tuple[str, ...] = tuple(str(p) for p in parts)
        self.common: tuple[str, ...] = tuple(names)
        self.output = False
        given = per_point is not None or per_common is not None
        self.at: Where | None = written_at() if given else None
        self.per_point = self._rating("per_point", per_point)
        self.per_common = self._rating("per_common", per_common)
        self.attr: str | None = None
        self.owner: type | None = DEFINING.get()

    def _rating(self, keyword: str, given: object) -> Amps | None:
        """Read *given*, written as `keyword=`, as one current. Otherwise report it."""
        if given is None:
            return None
        read = accepted(quantity(keyword, given, (Amps,)), self.at)
        return read if isinstance(read, Amps) else None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name
        # A group in a class body belongs to that class. A later class that reuses it
        # does not take it over.
        if self.owner is None:
            self.owner = owner

    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        """Return the group itself on the type, and on a device the name that `show=` takes."""
        if obj is None:
            return self
        return obj._ref(self.attr)  # ty: ignore[missing-attribute]

    def resolved(self, parts: Sequence[str], common: Sequence[str], output: bool) -> Group:
        """Return a copy of the group with the part names *parts* and the pin names *common*."""
        out = copy.copy(self)
        out.parts, out.common, out.output = tuple(parts), tuple(common), output
        return out

    def __repr__(self) -> str:
        return f"Group({', '.join(self.parts)}, common={', '.join(self.common)})"


class Bus:
    """Power that a device draws through the bus of the device that it plugs into.

    An expansion module that plugs into a PLC's CPU draws its logic power
    this way. No wire carries that power, so the module has no pin for it.
    `logic = Bus("cpu", "logic")` says two things. The declaration names
    the host with the option `cpu`, which the type declares with `Host()`.
    The host's Load part `logic` carries the power. The attribute's name is
    the name of the draw. `draw=` states the draw, and a part class
    restates the Bus with it, as `C0_04THM` does. The draw counts on the
    supply output pair that gives the host's part its voltage. No row names
    a Bus. `owner` is the device type whose own `define()` made it, or
    whose body holds it, as on a Part.
    """

    def __init__(self, option: str, part: str, *, draw: Watts | VA | Amps | None = None) -> None:
        self.option = str(option)
        self.part = str(part)
        self.stated: dict[Kind, Quantity] = {}
        self.at: Where | None = None
        read = None if draw is None else accepted(quantity("draw", draw, (Watts, VA, Amps)))
        if read is not None:
            self.stated["draw"] = read
            self.at = written_at()
        self.attr: str | None = None
        self.owner: type | None = DEFINING.get()

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name
        # A Bus in a class body belongs to that class. A later class that reuses it
        # does not take it over.
        if self.owner is None:
            self.owner = owner

    def __repr__(self) -> str:
        return f"Bus({self.option!r}, {self.part!r})"


HOST_OPTION = "ferrule.host"
"""The key in a dataclass field's metadata that `Host()` sets."""


def Host() -> Any:
    """Declare an option that names the device that this one plugs into.

    Write it as the option's default: `cpu: Device | None = Host()`. The
    default is then None. A `Bus` reads only an option declared this way.
    An annotation alone never makes an option a host.
    """
    return field(default=None, metadata={HOST_OPTION: True})


Decl = Part | Pin | Attach | Jumper | Joins | Group | Bus
"""Anything that a device type declares by name: a part, a lone pin, an attachment point, a
jumper, a group of joined pins, a group of parts that share a common, or power from a host's
bus."""


HOST = "host:"
"""The prefix that names a pin, label or part of the host, as in `"host:coil"`."""


def renamed(part: Part, names: Mapping[str, str]) -> Part:
    """Return a copy of *part* whose pins are renamed by *names*, each keeping its printed label."""

    def one(pin: Pin) -> Pin:
        new = names.get(pin.name, pin.name)
        return pin if new == pin.name else pin._copy(name=new, label=pin.text)

    out = copy.copy(part)
    out.pins = tuple(one(p) for p in part.pins)
    if isinstance(part, Through) and isinstance(out, Through):
        out.poles = tuple((one(a), one(b)) for a, b in part.poles)
        out.nc = tuple((one(a), one(b)) for a, b in part.nc)
    return out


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


def lone_returns(parts: Mapping[str, Part], pins: Mapping[str, Pin]) -> tuple[str, ...]:
    """Return the Return pins of a device that none of its *parts* has, such as BU of a 3-wire prox.

    Such a pin is the return of the device's own power, and it goes with
    whichever part a row passes through (decisions #175).
    """
    held = {pin for part in parts.values() for pin in part.pin_names}
    return tuple(n for n, p in pins.items() if p.function == "Return" and n not in held)
