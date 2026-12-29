"""What a device type says about itself: its pins, its parts with their roles, and how it fits.

A device type lists parts as class attributes (`coil = Load("A1", Return("A2"))`),
or builds them in `define()` when they depend on the declaration. Attachment
points (`Attach`) and jumpers (`Jumper`) are declared the same way. Nothing
here records a drawing. These objects are the definitions that a recorded
device refers to.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence, Set
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, overload

from ferrule.quantities import (
    HP,
    VA,
    Amps,
    Delay,
    Kind,
    Quantity,
    TableTolerance,
    UnreadSignal,
    Watts,
    Wrong,
    one_line,
    quantity,
    shown,
    signal,
    voltage,
    written_at,
)
from ferrule.quantities import tolerance as read_tolerance

if TYPE_CHECKING:
    from ferrule.device import Ref
    from ferrule.findings import Level, PartError, Where
    from ferrule.positions import Turn

# What a file that writes its own device type imports from this module. The pin functions,
# such as Return, are not here, because a drawing writes them and `ferrule` exports them.
__all__ = [
    "Attach",
    "Bus",
    "Capacitance",
    "Connector",
    "Contact",
    "Decl",
    "Faces",
    "Group",
    "Host",
    "Input",
    "Joins",
    "Jumper",
    "Load",
    "Main",
    "Pin",
    "Port",
    "Reference",
    "Resistance",
    "Source",
    "Through",
    "Transform",
    "Window",
]

Role = Literal[
    "Source",
    "Through",
    "Load",
    "Transform",
    "Input",
    "Port",
    "Reference",
    "Terminal",
    "Window",
]

LoadCircuit = Literal["power", "control"]
"""The kind of circuit that a load is on. It decides the color of the wires that feed the load."""

DEFINING: ContextVar[type | None] = ContextVar("ferrule.defining", default=None)
"""The device type whose own `define()` is running, or None.

`Device.__init_subclass__` wraps each type's own `define()` so that this
names the type while it runs. A `super().define()` runs the parent's
wrapper, which names the parent. Each Part, Group and Bus that is made
meanwhile, by `define()` itself or by a function that it calls, keeps the
type as its `owner`.
"""

SCREW_WIRES = 2
"""How many wires a device screw accepts when its type does not say."""


def counted(wires: object) -> bool:
    """Say whether *wires* is a right `wires=`: an int above 0."""
    return type(wires) is int and wires > 0


class Declared:
    """Base of everything that a device type declares.

    `mistakes` holds each mistake in the call that made the object. The class
    whose body or `define()` has the object reports them, for each recording
    that uses the class (`ferrule.device`). The call itself can't, because
    Python runs a file of parts once, and a later recording doesn't run the
    call again.
    """

    mistakes: ClassVar[tuple[PartError, ...]] = ()

    def _keep(
        self,
        wrong: Wrong,
        *,
        what: str = "",
        at: Where | None = None,
        code: str = "part-class",
        level: Level = "error",
        fatal: bool = False,
    ) -> None:
        """Add *wrong*, a mistake in the call that is running. Raise it outside a recording.

        *what* names the call in the text of the error, such as "Contact". The
        rest is as on `PartError`.
        """
        # These modules import this one, so the import waits until a mistake needs it.
        from ferrule.context import recording
        from ferrule.findings import PartError

        err = PartError(
            what or type(self).__name__,
            wrong.message,
            wrong.hint,
            token=wrong.token,
            where=at or _here(),
            code=code,
            level=level,
            fatal=fatal,
        )
        if recording() is None:
            raise err
        self._add(err)

    def _symbol(self, given: object) -> str | None:
        """Return *given*, the `symbol=` of the call, or None after keeping the mistake in it."""
        if isinstance(given, str):
            return given
        problem = f"symbol={shown(given)} is not text, and a symbol is named in quotes"
        hint = 'write the name of the symbol, such as symbol="coil"'
        self._keep(Wrong(problem, hint, "symbol="))
        return None

    def _add(self, *mistakes: PartError) -> None:
        # A Pin is frozen, so a plain assignment would raise.
        object.__setattr__(self, "mistakes", (*self.mistakes, *mistakes))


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
"""The always-connected side of a load: coil A2, lamp X2, sensor BU."""
Supply = PinFunction("Supply")
"""A device's own power: sensor BN, V+."""
Earth = PinFunction("Earth")
"""Protective earth. An earth pin can't be a spare."""
Shield = PinFunction("Shield")
"""A cable shield or drain."""


@dataclass(frozen=True)
class Pin(Declared):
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
        kind = self.function or "Pin"
        if not isinstance(self.name, str):
            _not_a_pin(self, kind, "Pin", (self.name,), 0)
            object.__setattr__(self, "name", "?")
        elif not self.name.strip():
            hint = "write the name that the device prints at the pin"
            self._keep(Wrong("the name of a pin is blank", hint), what=kind, fatal=True)
        if self.wires is not None and not counted(self.wires):
            problem = f"{shown(self.wires)} is not a number of wires"
            hint = "write how many wires the screw accepts, such as wires=4"
            self._keep(Wrong(problem, hint, "wires="), what=f"{kind}(wires=...)", code="pin-wires")

    @overload
    def __get__(self, obj: None, owner: type | None = None) -> Pin: ...
    @overload
    def __get__(self, obj: object, owner: type | None = None) -> Any: ...
    def __get__(self, obj: object | None, owner: type | None = None) -> Any:
        """Return the pin itself, or for an earth pin on a device, what a row names: `M1.earth`."""
        if obj is None or self.function != "Earth":
            return self
        return obj._ground(self)  # ty: ignore[missing-attribute]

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

        `dataclasses.replace` would run `__post_init__` again and add a wrong
        `wires=` twice.
        """
        out = copy.copy(self)
        for name, value in changes.items():
            object.__setattr__(out, name, value)
        return out


PinLike = str | Pin


def _here() -> Where:
    """Return the place in the user's file that makes the declaration, for a finding about its pins."""
    # `ferrule.context` needs this module, so the import waits for a call.
    from ferrule.context import where

    return where()


def _as_tuple(given: object) -> object:
    """Return the numbers in *given* as a tuple of texts, or *given* itself when it is no list."""
    # A text is one number, and the items of a set or a dict have no order to pair pins by.
    if isinstance(given, str | bytes | Set | Mapping) or not isinstance(given, Iterable):
        return given
    return tuple(str(number) for number in given)


def _face_numbers(
    entries: Sequence[str], named: Sequence[Sequence[str]], given: object
) -> tuple[tuple[str, ...] | None, Wrong | None]:
    """Return a number for each pin of a face from *given*, and the mistake in *given*.

    *named* holds the pins that each of *entries* names. *given* is right
    when each entry names one pin, and *given* is a tuple with one number
    for each pin and each number once. `Attach` makes a tuple of any list.
    A pin with no number, or with the number of an earlier pin, gets a
    stand-in that no other face has, and `Pair.pins` finds its mate.
    """
    pins = list(dict.fromkeys(pin for one in named for pin in one))
    numbers = given if isinstance(given, tuple) else ()
    twice = [n for n in dict.fromkeys(numbers) if numbers.count(n) > 1]
    several = next((i for i, one in enumerate(named) if len(one) > 1), None)
    if not isinstance(given, tuple):
        problem = f"numbers={shown(given)} is not a list of numbers"
    elif several is not None:
        those = f"{', '.join(named[several][:-1])} and {named[several][-1]}"
        problem = f"{entries[several]} names the pins {those}, and one number goes with one pin"
    elif len(numbers) != len(pins):
        have = f"{len(pins)} pin{'s' * (len(pins) != 1)}"
        problem = f"the face has {have} and {len(numbers)} number{'s' * (len(numbers) != 1)}"
    elif twice:
        problem = f"{' and '.join(twice)} {'stands' if len(twice) == 1 else 'stand'} twice or more"
    else:
        return numbers, None
    if not pins:
        hint = "list the pins of the face in Attach(...), or leave out numbers="
        return None, Wrong(problem, hint, "numbers=")
    # An entry of one pin can be the pin's label, so the hint keeps it as the file writes it.
    texts = [
        text
        for entry, one in zip(entries, named, strict=True)
        for text in ([entry] if len(one) == 1 else one)
    ]
    listed = ", ".join(json.dumps(text, ensure_ascii=False) for text in dict.fromkeys(texts))
    hint = f"write one number for each pin of Attach({listed}, ...), and each number once"
    if not isinstance(given, tuple):
        example = '["1"]' if len(pins) == 1 else '["1", "2"]'
        hint += f", in a list such as numbers={example}"
    # The number that stands beside each pin.
    if several is not None and len(numbers) == len(entries):
        beside = {one[0]: n for one, n in zip(named, numbers, strict=True) if len(one) == 1}
    else:
        beside = dict(zip(pins, numbers, strict=False))
    held: list[str] = []
    for pin in pins:
        number = beside.get(pin)
        held.append(f"<{pin}>" if number is None or number in held else number)
    return tuple(held), Wrong(problem, hint, "numbers=")


def _load_circuit(part: Load, given: object) -> LoadCircuit | None:
    """Return *given*, the `circuit=` of *part*, or None when it names no circuit.

    A value that names none is a `circuit-unknown` warning.
    """
    match given:
        case None:
            return None
        case "power":
            return "power"
        case "control":
            return "control"
    problem = f"{shown(given)} is not a kind of circuit that a load can be on"
    wrong = Wrong(problem, 'write circuit="power" or "control"', "circuit=")
    part._keep(wrong, code="circuit-unknown", level="warning")
    return None


def _source_circuit(part: Source, given: object) -> str | None:
    """Return *given*, the `circuit=` of *part*, or None when it is None or no name.

    Any text that is not blank is a name. Anything else is a
    `circuit-unknown` warning.
    """
    if given is None:
        return None
    if isinstance(given, str) and given.strip():
        return given.strip()
    problem = f"{shown(given)} is not the name of a kind of circuit"
    hint = 'write a name in quotes, such as circuit="drive_signal"'
    part._keep(Wrong(problem, hint, "circuit="), code="circuit-unknown", level="warning")
    return None


def _not_a_pin(
    made: Declared, kind: str, role: str, items: Sequence[Any], index: int, inner: object = None
) -> None:
    """Report that a call got something that is no pin, and keep the mistake on *made*, its result.

    `ferrule.grammar.part_type` reports it at the call, because the call can
    also stand in a row. There, no class has *made* to report.
    """
    # The grammar imports this module, so the import waits until a mistake needs it.
    from ferrule.grammar import part_type

    made._add(part_type(kind, role, items, index, inner))


def _check_pins(part: Part, items: Sequence[Any], *, poles: bool = False) -> bool:
    """Return True if each of *items* is a pin, or a pair of pins when *poles* is True.

    Otherwise report the first item that is not, and return False. A pole
    written as a tuple is checked pin by pin, so `Through(("1L1", R1))` is
    reported too. *part* takes over the mistakes of each pin.
    """
    kinds = (str, Pin, tuple) if poles else (str, Pin)
    for index, item in enumerate(items):
        if not isinstance(item, kinds):
            _not_a_pin(part, type(part).__name__, part.role, items, index)
            return False
        for inner in item if isinstance(item, tuple) else (item,):
            if isinstance(inner, Pin):
                part._add(*inner.mistakes)
            elif not isinstance(inner, str):
                _not_a_pin(part, type(part).__name__, part.role, items, index, inner)
                return False
    return True


def _pin(item: PinLike, confirmed: bool) -> Pin:
    pin = item if isinstance(item, Pin) else Pin(str(item))
    return pin if confirmed else pin._copy(confirmed=False)


class Part(Declared):
    """A group of pins with one role. Subclasses set the role.

    `symbol` names the drawing symbol for the part. `default=True` makes the
    part the one that the bare device name means for the verb that takes its
    role (a contactor is its coil in `load()` and its poles in `wire()`).
    `guards` names what this part must be in series with: a pin, a label or
    a part of the same device, or `"top:X"` for one of the device mounted on
    its face `top`. On an overload's trip contact, `guards="top:coil"` names
    the coil of the contactor that the overload is mounted on.

    `stated` maps "draw" or "rating" to the quantity that the type writes on
    the part. `at` is the line that writes it. A Load takes `draw=`, and a
    Through part takes `rating=` and `draw=`. An Input, a Source and a
    Through part take `signal=`, kept under "signal". An Input takes `volts=`,
    kept under "volts". A Load and an Input take `tolerance=`, kept under
    "tolerance". `declared` is the line that makes the part, in the device
    type. `owner` is the device type whose own `define()` made the part
    (`DEFINING`), or the class whose body holds it. It is None for a part made
    anywhere else.

    `address` is the PLC address of a channel, which an Input, a Through or
    a Source part may state with `address=`, such as
    `Input("X1", address="X001")`. The part keeps the text as the type
    writes it, without the spaces around it, because each family of PLC
    writes its addresses its own way. It is None when the part states none.
    """

    role: ClassVar[Role]
    resists: ClassVar[bool] = False
    # Only a Contact can be replaced by a mounted block (`Contact(until_mounted=True)`).
    until_mounted: bool = False
    # Only a Contact can have a delay (`Contact._timed`).
    delay: Delay | None = None

    def __init__(
        self, pins: Sequence[Pin], *, symbol: str, default: bool, guards: str | None = None
    ) -> None:
        named = self._symbol(symbol)
        symbol = "path" if named is None else named
        # A pin that a part writes as text is made only here, so its mistakes come here too.
        self._add(*(err for pin in pins for err in pin.mistakes if err not in self.mistakes))
        if guards is not None and not isinstance(guards, str):
            problem = f"guards={shown(guards)} is not the name of a pin or a part"
            hint = 'write one name in quotes, such as guards="A1"'
            self._keep(Wrong(problem, hint, "guards="))
            guards = None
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
        """Keep *given* as the part's PLC address. Report it when it is not text, or blank."""
        if given is None:
            return
        if not isinstance(given, str) or not given.strip():
            problem = f"address={shown(given)} is not a PLC address"
            hint = 'write it in quotes, as the PLC writes it, such as address="X001"'
            self._keep(Wrong(problem, hint, "address="))
            return
        self.address = given.strip()

    def _state(self, keyword: Kind, given: object, kinds: tuple[type[Quantity], ...]) -> None:
        """Parse *given* as one of *kinds* and keep it as the part's *keyword*."""
        if given is not None:
            self._read(keyword, quantity(keyword, given, kinds))

    def _read(self, keyword: Kind, read: Quantity | Wrong) -> None:
        """Keep *read* as the part's *keyword*, or keep the mistake in it."""
        if isinstance(read, Wrong):
            self._keep(read, code="rating-value")
        else:
            self.stated[keyword] = read
            self.at = written_at()

    def _signal(self, given: object) -> None:
        """Parse *given* as the analog signal of the part, such as "4..20ma", and keep it.

        Text that does not read is a `rating-value`, and the part keeps an
        `UnreadSignal` in its place, so the build still knows that it states
        a signal.
        """
        if given is None:
            return
        read = signal("signal", given)
        if isinstance(read, Wrong):
            self._keep(read, code="rating-value")
            read = UnreadSignal(read.message)
        self.stated["signal"] = read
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

    def with_pins(self, new: Callable[[Pin], Pin]) -> Self:
        """Return a copy of the part with `new(pin)` in place of each pin."""
        out = copy.copy(self)
        out.pins = tuple(new(p) for p in self.pins)
        return out

    def __repr__(self) -> str:
        return f"{type(self).__name__}({', '.join(self.pin_names)})"


Pole = tuple[PinLike, PinLike]


def _poles(part: Part, args: Sequence[Any], what: str) -> tuple[Pole, ...]:
    """Read the poles of *part*, written as one (in, out) pair of pins, or as several pairs."""
    if not args:
        return ()
    if len(args) == 2 and all(isinstance(a, str | Pin) for a in args):
        return ((args[0], args[1]),)
    if all(isinstance(a, tuple) and len(a) == 2 for a in args):
        return tuple((a[0], a[1]) for a in args)
    written = ", ".join(_as_written(a) for a in args)
    hint = 'write one pole as two pins, "1", "2", or each pole as a pair, ("1", "2"), ("3", "4")'
    wrong = Wrong(f"{written} can't be read as poles of two pins", hint)
    part._keep(wrong, what=what, fatal=True)
    return ()


def _as_written(item: Any) -> str:
    """Return a pin, or a tuple of pins, as a device type writes it, with the name of each pin."""
    if isinstance(item, tuple):
        return f"({', '.join(map(_as_written, item))})"
    name = item.name if isinstance(item, Pin) else item
    return json.dumps(name, ensure_ascii=False) if isinstance(name, str) else shown(name)


class Through(Part):
    """A path that current passes through, one (in, out) pair per pole.

    `Through("1L1", "2T1")` is one pole. `Through(("1L1", "2T1"), ("3L2", "4T2"))`
    is two. Fuses, breaker poles, overload heaters, PLC outputs and sensor
    outputs are Through parts. `.nc` on one is a mistake, because it is not a
    contact. Use `Contact` for a part that has a normally open or a normally
    closed side.

    `symmetric=True` means neither screw of a pole is marked as the common, so
    the declaration decides which side is fed (a relay module channel).

    `rating=` is what the part carries: `Amps(10)`, or `HP(5, volts="480vac")` on
    a contactor's poles. `draw=` is what the part draws for its own power,
    such as a 3-wire sensor's `Amps(0.015)`.

    `protects="fuse"` or `protects="breaker"` marks a part that protects the
    wires after it, and says which of the two it is. Its `rating=`, or the
    keyword that the device type maps to it, is what it opens at. NEC Table
    240.6(A) lists some ratings for fuses only, and the `rating-missing` note
    offers them to a fuse. The build never works this out from the symbol.

    `address=` is the PLC address of an output channel, such as "Y001".

    `signal=` is the analog signal that the part puts out of each pole's
    second pin, such as "4..20ma" on a loop-powered transmitter. The
    `signal-mismatch` check compares it with the input that a row
    connects to that pin.

    For a resistor, write `Resistance` in its place, and for a capacitor `Capacitance`.
    """

    role = "Through"
    contact: ClassVar[bool] = False
    protects: Literal["fuse", "breaker"] | None = None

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
        protects: Literal["fuse", "breaker"] | None = None,
        address: str | None = None,
        signal: str | None = None,
    ) -> None:
        if not _check_pins(self, poles, poles=True):
            poles = ()
        if protects not in (None, "fuse", "breaker"):
            problem = f"protects={shown(protects)} is neither a fuse nor a breaker"
            hint = 'write protects="fuse" or protects="breaker"'
            self._keep(Wrong(problem, hint, "protects="))
            protects = None
        self.poles = _make_poles(_poles(self, poles, "Through"), confirmed)
        self.nc: tuple[tuple[Pin, Pin], ...] = ()
        self.symmetric = symmetric
        self.protects = protects
        super().__init__(_unique(self.poles), symbol=symbol, default=default, guards=guards)
        self._state("rating", rating, (Amps, HP))
        self._state("draw", draw, (Watts, VA, Amps))
        self._address(address)
        self._signal(signal)

    @property
    def two_sided(self) -> bool:
        """Whether a row has to say which side it uses, with `.no` or `.nc`.

        It is a contact with both sides. The contact of a selector switch is
        no such contact, because its name says when the plain side closes, as
        `mode.hand` does. This is the only place that decides it.
        """
        return False

    def mark(self, nc: bool) -> str:
        """Return what a row writes after the name for the NC side, or for the NO side."""
        return ".nc" if nc else ".no" if self.two_sided else ""

    def with_pins(self, new: Callable[[Pin], Pin]) -> Self:
        out = super().with_pins(new)
        out.poles = tuple((new(a), new(b)) for a, b in self.poles)
        out.nc = tuple((new(a), new(b)) for a, b in self.nc)
        return out


class Resistance(Through):
    """A path that drops an unknown voltage, such as a resistor. It never shorts anything."""

    resists = True


class Capacitance(Resistance):
    """A resistance that passes no steady current, such as a capacitor.

    The `signal-mismatch` check takes a resistor from a voltage input to its
    common as a shunt, which turns a current into a voltage. A capacitor
    there is no shunt.
    """


class Contact(Through):
    """A contact with a normally open side, a normally closed side, or both.

    Give each side as one (in, out) pair or as several pairs. A changeover contact
    lists the common pin on both sides: `Contact(no=("C", "NO"), nc=("C", "NC"))`.
    A row picks a side of a contact with both, with `.no` or `.nc`. For a contact
    with one side, it writes the plain name of an NO contact, and `.nc` on an NC one.

    `solid_state=True` marks a transistor output that switches like a
    contact, such as a sensor's. Rows from two such outputs that meet are the
    error `rows-joined`, as rows from two PLC outputs are. When a contact
    stands in series with one of the outputs, they are the warning
    `outputs-both-on`. Contacts that can never be closed together, such as
    the NO and the NC contact of one relay, get no finding. An output that
    the type's `moves` lists is that of a solid-state relay, and it counts as
    a contact where rows meet. Rows from contacts, or from contacts and one
    transistor output, may meet. At a terminal, they get a warning when they
    can join two supplies (`supplies-meet`), or when they lead back to one wire
    (`paths-meet`).

    `until_mounted=True` marks a contact that the device has only while no
    block is mounted whose parts join the contact's family. An e-stop's
    default NC contact is one: `EStop("ES1")` has 11-12, and
    `EStop("ES1").mount(ECX1030())` has only the block's contact.

    `position=` is the position of the contact in its family, such as 5 for
    the first contact of a front aux block. A row names the contact by it,
    as `C1.aux[5]`. `digits=` maps each pin to its function digit, on a
    contact of a block whose host prints the position in front of that
    digit. A pin that `digits` leaves out prints its own label. When
    `digits` is None, the pins have their function digits as names.
    `ferrule.contacts.parts_of` states both for the contacts that a device
    lists in `aux=` or `contacts=`.

    `delay` is the delay of a contact that a timer moves, and None for any
    other. The device states it, in `on_delay=` or `off_delay=`.

    `turn=` holds the positions of a selector switch and the ones that close
    the contact. It is None for any other contact. `Selector` gives it to
    each contact that the switch lists (`ferrule.positions`).
    """

    contact = True

    @property
    def two_sided(self) -> bool:
        return bool(self.poles and self.nc) and self.turn is None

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
        solid_state: bool = False,
        until_mounted: bool = False,
        position: int | None = None,
        digits: Mapping[str, str] | None = None,
        turn: Turn | None = None,
    ) -> None:
        self.turn = turn
        self.solid_state = solid_state
        self.until_mounted = until_mounted
        self.position = position
        self.digits = digits
        if not no and not nc:
            hint = 'give one of them, or both, such as Contact(no=("13", "14"))'
            wrong = Wrong("the contact has no NO side and no NC side", hint)
            self._keep(wrong, fatal=True)
        for side in (_side(no), _side(nc)):
            if not _check_pins(self, side, poles=any(isinstance(i, tuple) for i in side)):
                no, nc = (), ()
                break
        self.poles = _make_poles(_poles(self, _side(no), "Contact(no=...)"), confirmed)
        self.nc = _make_poles(_poles(self, _side(nc), "Contact(nc=...)"), confirmed)
        self.symmetric = symmetric
        Part.__init__(
            self, _unique(self.poles + self.nc), symbol=symbol, default=default, guards=guards
        )
        self._state("rating", rating, (Amps, HP))

    def _timed(self, delay: Delay) -> Contact:
        """Return a copy of the contact that a timer moves after *delay*.

        The delay picks the symbol too, so the mark on the contact agrees
        with the delay that the page prints at the coil.
        """
        out = copy.copy(self)
        out.delay = delay
        out.symbol = f"{delay.way}_delay_contact"
        return out


def is_contact_set(part: Part) -> bool:
    """Say whether *part* is a contact set, such as a relay's, and not a transistor output."""
    return isinstance(part, Contact) and not part.solid_state


def _side(value: Any) -> Sequence[Any]:
    """Return what `no=` or `nc=` lists. A single value, such as a text, is a list of one."""
    if not value:
        return ()
    single = isinstance(value, str) or not isinstance(value, Iterable)
    return (value,) if single else tuple(value)


def _make_poles(poles: Sequence[Pole], confirmed: bool) -> tuple[tuple[Pin, Pin], ...]:
    return tuple((_pin(a, confirmed), _pin(b, confirmed)) for a, b in poles)


def _unique(poles: Iterable[Iterable[Pin]]) -> list[Pin]:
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
            kind = type(self).__name__
            wrong = Wrong(f"this {kind} has no pin", f'give at least one pin, such as {kind}("1")')
            self._keep(wrong, fatal=True)
        if not _check_pins(self, pins):
            pins = tuple(p if isinstance(p, str | Pin) else "?" for p in pins)
        super().__init__(
            [_pin(p, confirmed) for p in pins],
            symbol=symbol or self.default_symbol,
            default=default,
        )

    @property
    def marks(self) -> tuple[str, str] | None:
        """The + pin and the - pin of a part of two pins, or None when their names don't say which is which.

        The two names differ only in the sign, as in "TC1+" and "TC1-", or "+" and "-".
        """
        if len(self.pins) != 2:
            return None
        a, b = self.pin_names
        for plus, minus in ((a, b), (b, a)):
            if plus.count("+") == 1 and plus.replace("+", "-") == minus:
                return plus, minus
        return None


class Load(_Ends):
    """Something that consumes power: a coil, lamp, solenoid, motor or horn.

    A row lands on the pins without a function. Pins with the Return function
    are the always-connected side: `Load("A1", Return("A2"))`. The row's power
    block connects them with `ret=`, or you connect them with `.pin()`. A load
    with one pin and one Return pin takes a row of two lines too, such as
    `with power(L1, L2): load(HTR1)`. The first line lands on the pin and the
    second on the Return pin.

    A load with the marks of three lines needs all three: L1 L2 L3, T1 T2 T3,
    or U V W with or without a number. One AC line on two of them is a
    `same-supply` error.

    When both ends of each winding of a motor are on leads of their own,
    write each winding as a pair, its start first:
    `Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")`. Its
    pins are then U1, V1, W1, U2, V2 and W2, in this order. The build reads
    from the pairs whether the wires can put the windings in delta. The draw
    is the current of a line in delta, and a pole that feeds one winding
    carries 1/√3 of it (currents.py). Without the pairs, the build can't
    tell which two leads belong together, and each pole counts the whole
    draw.

    `draw=` is what the load draws: `Watts(1.5)`, `VA(sealed=7, inrush=70)`,
    `Amps(0.05)`, or `HP(5)` for a motor.

    `tolerance=` is how far below and above its own voltage the load may
    run, from its datasheet: `0.10` is ±10 %, and `(0.15, 0.10)` is -15 %
    and +10 %. `tolerance_of("motor")` names a row of a tolerances table,
    which the build reads. A drawing's `tolerance=` on the device replaces
    it.

    `polarized=True` says that the part takes + on the pins without a
    function and - on its Return pins, as the maker's sheet marks them. A
    diode module and a DC coil with an LED are polarized. The `polarity`
    check reports a part that the rows wire the other way round.

    `circuit=` is the kind of circuit that the load is on: "power" for a
    heater, "control" for a coil. The wire list reads it for the color of
    the wires that feed the load. Without it, the load is on a power circuit
    when the build knows that it is a motor, or when its voltage is too high
    for a control circuit. Otherwise it is on a control circuit
    (wire_colors.py).
    """

    role = "Load"
    default_symbol = "coil"
    default_circuit: ClassVar[LoadCircuit | None] = None

    def __init__(
        self,
        *pins: PinLike | tuple[PinLike, PinLike],
        symbol: str | None = None,
        default: bool = False,
        confirmed: bool = True,
        draw: Watts | VA | Amps | HP | None = None,
        tolerance: float | tuple[float, float] | TableTolerance | None = None,
        polarized: bool = False,
        circuit: str | None = None,
    ) -> None:
        if not isinstance(polarized, bool):
            problem = f"polarized={shown(polarized)} is not True or False"
            hint = "write polarized=True, or leave it out"
            self._keep(Wrong(problem, hint, "polarized="))
            polarized = False
        self.polarized = polarized
        self.circuit = _load_circuit(self, circuit) or self.default_circuit
        self.windings = self._pairs(pins, confirmed)
        # The starts of the windings come first, so that the three lines land side by side.
        ends = _unique(zip(*self.windings, strict=True))
        each = ends or [p for p in pins if not isinstance(p, tuple)]
        super().__init__(*each, symbol=symbol, default=default, confirmed=confirmed)
        self._state("draw", draw, (Watts, VA, Amps, HP))
        if tolerance is not None:
            self._read("tolerance", read_tolerance("tolerance", tolerance))

    def _pairs(self, pins: Sequence[Any], confirmed: bool) -> tuple[tuple[Pin, Pin], ...]:
        """Read the windings that *pins* writes as pairs. Return none when it lists single pins."""
        if not any(isinstance(p, tuple) for p in pins):
            return ()
        if not all(isinstance(p, tuple) and len(p) == 2 for p in pins):
            wrong = Wrong(
                f"{', '.join(map(_as_written, pins))} are not all pairs of pins",
                'write each winding as a pair of pins, such as ("U1", "U2"), or write every pin '
                "by itself",
            )
            self._keep(wrong, fatal=True)
        elif _check_pins(self, pins, poles=True):
            return _make_poles(_poles(self, pins, type(self).__name__), confirmed)
        return ((Pin("?"), Pin("?")),)

    def with_pins(self, new: Callable[[Pin], Pin]) -> Self:
        out = super().with_pins(new)
        out.windings = tuple((new(a), new(b)) for a, b in self.windings)
        return out

    @property
    def ins(self) -> tuple[str, ...]:
        """The pins a row lands on."""
        return tuple(p.name for p in self.pins if p.function != "Return")

    @property
    def returns(self) -> tuple[str, ...]:
        """The pins with the Return function."""
        return tuple(p.name for p in self.pins if p.function == "Return")

    def lands(self, lines: int) -> tuple[str, ...]:
        """Return the pins that a row of *lines* lines lands on, one for each line in order.

        They are `ins`, however many lines the row brings. A load with one
        such pin and one Return pin also takes a row of two lines, such as a
        heater on L1 and L2. The second line then lands on the Return pin.
        """
        if lines == 2 and len(self.ins) == len(self.returns) == 1:
            return self.ins + self.returns
        return self.ins


class Transform(Load):
    """A load whose outputs are Sources: a power supply's input, a transformer's primary.

    It is on a power circuit. A small part whose input is on a control
    circuit, such as a signal converter, states `circuit="control"`.
    """

    role = "Transform"
    default_symbol = "transform"
    default_circuit = "power"


class Input(_Ends):
    """An input that something reads: a PLC input or an analog channel.

    `address=` is the PLC address of the channel, such as "X001".

    `signal=` is the analog signal that the channel reads, as a range and a
    unit: `Input("CH1", signal="0..20ma")`. The text reads as a voltage
    does, with ma or vdc for the unit. The `signal-mismatch` check compares
    it with the output that a row connects to the first pin.

    `volts=` is the voltage that the input is made for, from its datasheet:
    `Input("X1", volts="21.6..26.4vdc")`. "24vac/dc" accepts AC and DC. The
    `volts-mismatch` check compares it with the voltage between the first pin
    and the common. The common is the second pin of the input, or the
    `common=` of its `Group`. Without either one, it is a `Return` pin that
    no part of the device has. An input with none of the three is not
    checked. Either of the two pins may be the plus. `tolerance=` works as
    on a `Load`.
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
        signal: str | None = None,
        volts: str | None = None,
        tolerance: float | tuple[float, float] | TableTolerance | None = None,
    ) -> None:
        super().__init__(*pins, symbol=symbol, default=default, confirmed=confirmed)
        self._address(address)
        self._signal(signal)
        if volts is not None:
            self._read("volts", voltage("volts", volts))
        if tolerance is not None:
            self._read("tolerance", read_tolerance("tolerance", tolerance))


class Source(_Ends):
    """Where a circuit can start: a supply output, a transformer secondary, a thermocouple.

    `minus=True` marks the minus output of a DC supply. The minus outputs of
    several supplies may be one point.

    A Source of two pins whose names differ only in the sign, such as
    `Source("+", "-")`, has a + side and a - side. The `polarity` check warns
    when it reaches an `Input("TC1+", "TC1-")` the wrong way round.

    One Source part with three pins, such as U, V and W of a drive, is the
    three lines of one three-phase supply. A winding with a center tap is
    three Source parts, such as `x1`, `x0` and `x2`, with a voltage for each
    pair (`Device.takes`).

    `address=` is the PLC address of an output channel that the type writes
    as a Source part, such as "Y001".

    `signal=` is the analog signal that the part puts out of its first pin,
    such as "0..10vdc" on a transmitter's output.

    `circuit=` names the kind of circuit that starts here, such as
    `Source("DCM", circuit="drive_signal")` on the common of a drive's
    inputs. Any name is allowed. A line of that name in the `wire_colors`
    table of ferrule.toml gives the wires of the circuit their color
    (wire_colors.py). `circuit` is None when the part names none.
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
        signal: str | None = None,
        circuit: str | None = None,
    ) -> None:
        super().__init__(*pins, symbol=symbol, default=default, confirmed=confirmed)
        self.minus = minus
        self.circuit = _source_circuit(self, circuit)
        self._address(address)
        self._signal(signal)


class Port(_Ends):
    """A connector that a Cable joins, such as an Ethernet jack."""

    role = "Port"
    default_symbol = "port"


class Reference(_Ends):
    """A pin that must be on the other side of the supply that another pin of the device is on.

    `Reference("V1", "C0")` says that C0 must be on the other side of the
    supply that V1 is on, as on a CLICK's outputs. The first pin is the one
    that the supply reaches, and the second is the reference pin. It draws no
    current by design, so no total and no output current counts or lists it.
    No row names it. The device's declaration connects both pins with
    `.pin()`. The `reference-supply` check reports the reference pin when the
    build can't tell a voltage between the two pins.

    `plus=` names the pin that takes +, as in
    `Reference("V1", "C0", plus="V1")` on a sourcing module. The `polarity`
    check then reports a module that is wired the other way round. Without
    `plus=`, the build doesn't check which pin is on +.
    """

    role = "Reference"
    default_symbol = "reference"

    def __init__(
        self, pin: PinLike, ref: PinLike, *, plus: str | None = None, confirmed: bool = True
    ) -> None:
        super().__init__(pin, ref, confirmed=confirmed)
        names = [p.name for p in self.pins]
        if plus is not None and plus not in names:
            problem = f"plus={shown(plus)} is neither of the two pins of this Reference"
            hint = f'write plus="{names[0]}" or plus="{names[1]}", or leave it out'
            self._keep(Wrong(problem, hint, "plus="))
            plus = None
        # A place and not a name, because the `labels` of a type can rename the pins.
        self._plus = None if plus is None else names.index(plus)

    @property
    def pin(self) -> str:
        """The pin that the supply reaches."""
        return self.pins[0].name

    @property
    def ref(self) -> str:
        """The pin that must be on the other side of that supply."""
        return self.pins[1].name

    @property
    def polar(self) -> tuple[str, str] | None:
        """The + pin and the - pin, or None when the part doesn't say which pin is +."""
        if self._plus is None:
            return None
        return self.pins[self._plus].name, self.pins[1 - self._plus].name


class Window(Part):
    """The opening of a sensor that a wire passes through, such as that of a current transformer.

    A device type lists it beside the pins of the sensor's own circuit:

        class CurrentTransformer(Device):
            line = Window()
            out = Source("X1", "X2")

    A row names the opening in a `wire()` header. Every line of the row
    passes through `wire(CT1)`, and only the first of three through
    `wire((CT1, ..., ...))`. The wire is not cut there and lands on no
    screw, so a Window has no pins. The wire keeps its number and its one
    entry in the wire list. The sheet draws the symbol `symbol=` around it.

    In a `wire()` header, the bare name of a device means its Window. A
    device that also has a contact, such as a current switch, has no default
    part there, so the row names the one that it means.

    `all_lines=True` marks a sensor that goes around every line of a circuit,
    such as one for a ground-fault relay. Any other sensor gets a warning
    when it goes around every line of a motor, because their currents add up
    to about zero.
    """

    role = "Window"

    def __init__(self, *, symbol: str = "current_transformer", all_lines: bool = False) -> None:
        super().__init__((), symbol=symbol, default=False)
        self.all_lines = all_lines


class Terminal(Part):
    """One terminal of a strip, or the bar of a bank of terminals that are jumpered together.

    A `Strip` makes these. No device type declares one. `bank` is True for
    the bar of a bank. For a terminal in a bank, `in_bank` is the bank's
    name. For a separate terminal it is None.
    """

    role = "Terminal"

    def __init__(self, name: PinLike, *, bank: bool = False, in_bank: str | None = None) -> None:
        pin = name if isinstance(name, Pin) else Pin(name)
        super().__init__([pin], symbol="terminal", default=False)
        self.bank = bank
        self.in_bank = in_bank


class Core(Terminal):
    """One core of a cable. It follows the rules of a separate terminal. A `Cable` makes these."""


class Attach(Declared):
    """A face: a place on a device where another device can be mounted.

    A face is a socket unless it is declared with `plug=True`. The name of
    the attribute is the face's name. `C1.mount(OL1)` puts a plug of one
    device into a free socket of the same kind on the other, and a keyword
    names a face: `MI1.mount(left=C1, right=C2)` (`ferrule.mount`). Each
    socket takes one plug. A mounted device brings its own sockets, so a
    contact block with a plug and a socket can carry the next block. Each
    plug of a mounted device needs a socket. A mechanical interlock has two
    plugs, so you mount it on both of its contactors.

    Each entry names pins the way `.pin()` reads a name: a pin, a label or
    a part. Mounting joins each pin of the plug to the pin of the socket
    with the same label. When the labels of the two faces differ, it joins
    the pins in the order that each face lists them. It then warns if the
    plug has a changeover contact, or if a coil lands on other screws than
    those of the socket's face of kind "coil". The point that two joined
    pins make has no wire and no number, and a wire that reaches it lands on
    the socket's pin. A face with no pins fits mechanically, as a contact
    block does. The kind decides what fits, so `Attach("1L1", "3L2", "5L3", kind="iec-3p-load",
    plug=True)` on an overload fits a contactor's `Attach("2T1", "4T2",
    "6T3", kind="iec-3p-load")` and nothing else.

    `numbers=` gives the number of the connector pin under each entry, such
    as `Attach("BN", "BU", "BK", kind="connector", plug=True, numbers=("1",
    "3", "4"))` on a sensor with an M8 3-pin connector. When both faces of
    a pair have numbers, mounting joins the pins that have the same number,
    and the two faces may list different numbers. Each entry of a face with
    numbers names one pin.

    A socket whose screws have other labels than the plug, such as a relay's,
    states in `numbers=` the label of the pin that goes on each screw. A
    connector or a strip never does, because its numbers are the
    connector's. Mounting warns about a pin that has no screw, and about a
    number that is no pin of the plug. It doesn't when the plug's own
    numbers are positions, not labels, and one or more match.

    `stack=` is how many contact blocks the maker allows on the socket, one on
    the back of the other. The build warns about a deeper stack. A plug takes
    no `stack=`.

    A `Sensor` with `connector=`, a
    `Cordset` and an `Extension` build these faces from their connector.
    """

    def __init__(
        self,
        *pins: str,
        kind: str,
        plug: bool = False,
        numbers: Sequence[str] | None = None,
        stack: int | None = None,
    ) -> None:
        self.pins: tuple[str, ...] = tuple(one_line(p) for p in pins)
        self.kind = kind
        self.plug = plug
        if stack is not None and not counted(stack):
            problem = f"stack={shown(stack)} is not a whole number above 0"
            self._keep(Wrong(problem, "write how many blocks fit, such as stack=2", "stack="))
            stack = None
        elif stack is not None and plug:
            problem = "stack= is on a plug, and only a socket takes contact blocks"
            hint = "leave out stack= here, and write it on the socket that the blocks go on"
            self._keep(Wrong(problem, hint, "stack="))
            stack = None
        self.stack = stack
        self.attr: str | None = None
        # What the call states in numbers=, and its place. Only `resolved()` knows the pins, so it
        # checks the numbers. A class body can run once for many drawings, so the recorder reports
        # the mistake for each device that has the face (`ferrule.device.report_faces`).
        self._stated: object = _as_tuple(numbers)
        self.numbers = self._stated if isinstance(self._stated, tuple) else None
        self.wrong: Wrong | None = None
        self.at: Where | None = _here()

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    @property
    def misnumbered(self) -> bool:
        """Whether a finding reports the numbers, so that mounting says nothing more about them."""
        return self.wrong is not None

    def pins_in(self, defs: Mapping[str, Decl]) -> set[str]:
        """Return the pins of *defs* that the entries name: a pin, a label or a part."""
        parts = {name: decl for name, decl in defs.items() if isinstance(decl, Part)}
        pins = {pin.name: pin for part in parts.values() for pin in part.pins}
        pins |= {pin.name: pin for pin in defs.values() if isinstance(pin, Pin)}
        return {name for entry in self.pins for name in pins_named(parts, pins, entry)}

    def resolved(self, named: Sequence[Sequence[str]]) -> Attach:
        """Return a copy of this face that lists its pins. *named* holds the pins of each entry.

        `wrong` of the copy holds the mistake in `numbers=`, if there is one.
        """
        out = copy.copy(self)
        out.pins = tuple(dict.fromkeys(pin for one in named for pin in one))
        # A face with a mistake keeps the first one when `labels` renames its pins.
        if self._stated is not None and self.wrong is None:
            out.numbers, out.wrong = _face_numbers(self.pins, named, self._stated)
        return out

    def by_number(self, other: Attach) -> list[tuple[str, str]]:
        """Return each pin of this face with the pin of *other* that has its number, in this face's order.

        A number that only one face lists pairs no pin.
        """
        assert self.numbers is not None and other.numbers is not None
        theirs = dict(zip(other.numbers, other.pins, strict=True))
        return [
            (pin, theirs[n]) for pin, n in zip(self.pins, self.numbers, strict=True) if n in theirs
        ]

    def __repr__(self) -> str:
        plug = ", plug=True" if self.plug else ""
        numbers = f", numbers={self.numbers!r}" if self.numbers is not None else ""
        stack = f", stack={self.stack}" if self.stack is not None else ""
        return f"Attach({', '.join(self.pins)}, kind={self.kind!r}{plug}{numbers}{stack})"


class Connector(Declared):
    """A kind of connector, with the color of the lead on each of its pins.

    `M8_3 = Connector("M8_3", {1: "BN", 3: "BU", 4: "BK"})` is an M8
    3-pin connector, whose pins are numbered 1, 3 and 4. Give each pin's
    number and the color of its lead, from the maker's sheet, with the
    page cited in a comment. A pin's number never gives its color, so
    list each pin. `ferrule.hardware.generic` has M12_4, M8_3 and M8_4.

    A `Sensor` names its connector with `connector=`, and so do a
    `Cordset` and an `Extension`. Two connectors are the
    same when their names and their pins are the same.

    When the table can't be read, the build leaves out each device with the
    connector.
    """

    def __init__(self, name: str, pins: Mapping[int | str, str]) -> None:
        read = _connector_pins(pins)
        if not isinstance(name, str) or not name.strip():
            hint = 'write its name in quotes, such as "M8_3"'
            read = Wrong(f"{shown(name)} is not the name of a connector", hint)
        self.name = str(name)
        self.pins: dict[str, str] = {} if isinstance(read, Wrong) else read
        if isinstance(read, Wrong):
            self._keep(read, what=f"Connector({shown(name)}, ...)", fatal=True)

    def leads(self, cordset: type) -> dict[str, str]:
        """Return the color of each lead of the class *cordset*, by pin number.

        They are the `colors` that the class states, or the connector's own.
        Raise PartError when `colors` names a pin that the connector lacks,
        or gives two leads one color.
        """
        # This module imports this one, so the import waits for a call.
        from ferrule.findings import PartError

        given = getattr(cordset, "colors", None)
        if given is None:
            return dict(self.pins)
        read, token = _connector_pins(given), ""
        extra = [n for n in read if n not in self.pins] if isinstance(read, dict) else []
        if extra:
            hint = f"use the pins of {self.name}: {', '.join(self.pins)}"
            read, token = Wrong(f"{self.name} has no pin {extra[0]}", hint), extra[0]
        if isinstance(read, Wrong):
            what = f"{cordset.__name__}.colors"
            raise PartError(what, read.message, read.hint, name="colors", token=token)
        return {n: read[n] for n in self.pins if n in read}

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Connector):
            return NotImplemented
        return (self.name, self.pins) == (other.name, other.pins)

    def __hash__(self) -> int:
        return hash((self.name, tuple(self.pins.items())))

    def __repr__(self) -> str:
        return self.name


def _connector_pins(pins: object) -> dict[str, str] | Wrong:
    """Return the color of the lead on each pin of a connector, or the mistake in the table *pins*."""
    if not isinstance(pins, Mapping) or not pins:
        problem = f"{shown(pins)} is not a table of the pins of a connector"
        return Wrong(problem, 'give each pin and its color, such as {1: "BN", 3: "BU", 4: "BK"}')
    found: dict[str, str] = {}
    for number, color in pins.items():
        if isinstance(number, bool) or not isinstance(number, int | str) or not str(number):
            return Wrong(
                f"{shown(number)} is not a pin number", "write a number or text, such as 1"
            )
        if not isinstance(color, str) or not color.strip():
            problem = f"pin {number} has the color {shown(color)}"
            return Wrong(problem, 'write its color as text, such as "BN"')
        if str(number) in found:
            return Wrong(f"pin {number} is written twice", f"write pin {number} once")
        found[str(number)] = color
    twice = next((c for c in found.values() if list(found.values()).count(c) > 1), None)
    if twice is not None:
        both = " and ".join(number for number, color in found.items() if color == twice)
        problem = f"two pins have one color: {both} are {twice}"
        return Wrong(problem, "give each pin its own color, because the color names the pin")
    return found


class Jumper(Declared):
    """A jumper that the device adds between two pins, such as a single-phase link.

    Each end is a pin of this device, or `"top:5L3"` for a pin of the device
    mounted on its face `top`. An end is read the way `.pin()` reads a name,
    and it must name one pin. `when` names an option of the device on that
    face, or of the device's one host when no end names a face. The build
    adds the jumper only when that device is mounted and sets the option to
    a true value. Without `when`, the build adds it whenever both ends
    exist. The jumper is a wire, so the build numbers it.
    """

    def __init__(self, a: str, b: str, *, when: str | None = None) -> None:
        self.ends: tuple[str, str] = (one_line(a), one_line(b))
        if when is not None and not isinstance(when, str):
            problem = f"when={shown(when)} is not the name of an option"
            self._keep(Wrong(problem, 'write it in quotes, such as when="bridged"', "when="))
            when = None
        self.when = when
        self.at = _here()
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        when = f", when={self.when!r}" if self.when else ""
        return f"Jumper({self.ends[0]!r}, {self.ends[1]!r}{when})"


class Joins(Declared):
    """A group of pins that are connected inside the device, such as a module's commons.

    `commons = Joins("Common-1", "Common-2", "Common-3")` puts the three pins
    on one point. Each entry names pins the way `.pin()` reads a name: a pin,
    a label or a part. `Joins("Common")` joins every pin labeled Common. The
    entries must name two pins or more. The connection has no wire and no
    number. A type whose groups depend on its options returns a `Joins` from
    `define()`.
    """

    def __init__(self, *pins: str) -> None:
        if not pins:
            hint = 'name two pins or more, such as Joins("C1", "C2")'
            self._keep(Wrong("this Joins names no pin", hint))
        self.pins: tuple[str, ...] = tuple(one_line(p) for p in pins)
        self.at = _here()
        self.attr: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.attr = name

    def __repr__(self) -> str:
        return f"Joins({', '.join(self.pins)})"


@dataclass(frozen=True)
class Faces:
    """The terminals on each face of the figure of a device drawn as a block.

    Each face is one string that names its terminals in the order printed
    on the device, with a space between the names: `Faces(west="C1 X1 X2",
    east="V1 Y1 Y2", south="24vdc 0V GRD")`. A face with no terminal is left
    out. A type whose faces depend on an option returns one from `sides()`.
    """

    north: str = ""
    south: str = ""
    east: str = ""
    west: str = ""


class Group(Declared):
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
        names = (common,) if isinstance(common, str) else common
        wrong = None
        if not parts:
            hint = 'name its parts, such as Group("y", common="C1")'
            wrong = Wrong("a Group needs one part or more", hint)
        elif not isinstance(names, tuple | list) or not all(isinstance(c, str) for c in names):
            hint = 'write a name such as common="C1", or several, such as common=("V1", "V2")'
            wrong = Wrong(f"common={shown(common)} is not a pin name", hint, "common=")
        elif not names:
            hint = 'name the pin, such as common="C1"'
            wrong = Wrong("a Group needs a common pin", hint, "common=")
        if wrong is not None:
            self._keep(wrong)
            names = ()
        self.parts: tuple[str, ...] = tuple(str(p) for p in parts)
        self.common: tuple[str, ...] = tuple(names)
        self.output = False
        # `at` is the line of the ratings, also in a file of ferrule. A finding about a name of
        # the group points at the user's own line.
        self.named_at = _here()
        given = per_point is not None or per_common is not None
        self.at: Where | None = written_at() if given else None
        self.per_point = self._rating("per_point", per_point)
        self.per_common = self._rating("per_common", per_common)
        self.attr: str | None = None
        self.owner: type | None = DEFINING.get()

    def _rating(self, keyword: str, given: object) -> Amps | None:
        """Read *given*, written as `keyword=`, as one current. Return None for a mistake."""
        read = None if given is None else quantity(keyword, given, (Amps,))
        if isinstance(read, Wrong):
            self._keep(read, at=self.at, code="rating-value")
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


class Bus(Declared):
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
        read = None if draw is None else quantity("draw", draw, (Watts, VA, Amps))
        if isinstance(read, Wrong):
            self._keep(read, code="rating-value")
        elif read is not None:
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


MAIN_OPTION = "ferrule.main"
"""The key in a dataclass field's metadata that `Main()` sets."""


def Main() -> Any:
    """Declare the option that says that a switch is the main switch of a panel.

    Write it as the option's default: `main: bool = Main()`. The default is
    then False. Only a declaration in a drawing writes `main=True`, because
    the same part can be the main switch of one panel and not of another.

    The first pin of each pole of the switch must be its line side, as in
    `Through("1L1", "2T1")`. The build finds the main feed there.
    """
    return field(default=False, metadata={MAIN_OPTION: True})


Decl = Part | Pin | Attach | Jumper | Joins | Group | Bus
"""Anything that a device type declares by name: a part, a lone pin, an attachment point, a
jumper, a group of joined pins, a group of parts that share a common, or power from a host's
bus."""


def split_face(name: str, faces: Collection[str]) -> tuple[str | None, str]:
    """Return the face that *name* names and the rest: `"top:coil"` gives ("top", "coil").

    The text before the first colon names a face only when it is one of
    *faces*, the faces of the type. Any other name names no face, so it
    gives (None, *name*): a pin label may hold a colon. The type's check
    (`device._check_faces`) refuses a name that could be read both ways.
    """
    face, colon, key = name.partition(":")
    return (face, key) if colon and face in faces else (None, name)


def renamed(part: Part, names: Mapping[str, str], labels: Mapping[str, str] | None = None) -> Part:
    """Return a copy of *part* whose pins are renamed by *names*.

    Each renamed pin prints the label that *labels* gives it, or else keeps
    its printed label.
    """

    def one(pin: Pin) -> Pin:
        new = names.get(pin.name, pin.name)
        label = (labels or {}).get(pin.name, pin.text)
        return pin if new == pin.name else pin._copy(name=new, label=label)

    return part.with_pins(one)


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


def is_output_pair(parts: Mapping[str, Part], names: Collection[str]) -> bool:
    """Say whether *names* are two supply outputs of *parts*, so that one value describes the pair."""
    return len(names) == 2 and all(isinstance(parts.get(name), Source) for name in names)


def replaces(
    parts: Mapping[str, Part], kind: str, names: Collection[str], other: Collection[str]
) -> bool:
    """Say whether a value of *kind* stated for *names* replaces one for *other*.

    It does when they share a part. But a voltage, a rating or an inrush of
    two supply outputs describes the pair, so it does not replace the value
    of another pair that shares one of the outputs.
    """
    if (
        kind in ("volts", "rating", "inrush")
        and is_output_pair(parts, names)
        and is_output_pair(parts, other)
    ):
        return set(names) == set(other)
    return not set(names).isdisjoint(other)


def own_power(part: Part, pins: Mapping[str, Pin]) -> bool:
    """Say whether *part* is a device's own power: a Load whose other pins than its Return pins
    are all Supply pins, such as `Load(Supply("BN"), Return("BU"))`.

    *pins* are the device's pins, which give each pin its function. A coil
    is not one, because A1 is no Supply pin.
    """
    if part.role != "Load":
        return False
    others = [pins[p.name].function for p in part.pins if pins[p.name].function != "Return"]
    return bool(others) and all(f == "Supply" for f in others)


def lone_returns(parts: Mapping[str, Part], pins: Mapping[str, Pin]) -> tuple[str, ...]:
    """Return the Return pins of a device's own power, such as BU of a 3-wire sensor.

    Such a pin is one that no part of the device has, or that only the
    device's power Load has (`own_power`). The pin goes with whichever part
    a row passes through.
    """
    held = {pin for part in parts.values() if not own_power(part, pins) for pin in part.pin_names}
    return tuple(n for n, p in pins.items() if p.function == "Return" and n not in held)
