"""Generic device types: a breaker, a contactor, an overload and the like.

A type lives here when many makers build the device that it describes.
`RelayModule` has the pins of the RS4N-DE. Its part class `RS4N_DE` is in
`automationdirect`.

`Contactor` and `AuxBlock` list their contacts in `aux=`. `ControlRelay`,
`Pushbutton`, `EStop` and `ContactBlock` list theirs in `contacts=`. The
text lists the contacts in physical order. Its words are `NO`, `NC`, and
`SPDT` for a changeover contact. `DPDT`, `3PDT` and `4PDT` are two, three
and four changeover contacts.

The contacts use the standard markings of EN 50005. The first digit is the
contact's position on the device, counted from 1. The second digit is its
function: 3-4 for a NO contact and 1-2 for an NC contact. So "NO NC" is
13-14 and 21-22, and "DPDT" is 11-12-14 and 21-22-24. The positions of an
`AuxBlock` start at 5, so its "NO NC" is 53-54 and 61-62. A `ContactBlock`
marks only the function digit. Once the block is mounted, the build prints
its position on the operator in front of that digit. `FootSwitch` lists its
contacts in `contacts=` too. `LimitSwitch` has an NO side on 13-14 and an NC
side on 21-22. `TempSwitch` has one contact, on 11-12. A coil is A1-A2.

A part class whose maker prints other numbers on the contacts writes a dict
on its class line, from the two numbers of a contact to when it is closed:
`class OddContactor(Contactor, aux={"25..26": "NO", "31..32": "NC"})`. A NO
and an NC that share a number are one changeover contact.

A row names a contact by its position, `C1.aux[2]`, or by its numbers,
`C1.aux["23..24"]`. `C1.aux` is the only NO contact, and `C1.aux.nc` the only
NC one. With two of a kind, the row names one of them. A changeover contact
is one contact with two sides, and a row says which: `CR1.contact[2].no` or
`CR1.contact[2].nc`.

`TimerRelay` and `TimerBlock` list their timed contacts in `timed=`. The
function digits of a timed contact are 7-8 for NO, 5-6 for NC, and 5-6-8 for
a changeover contact.

`Selector` lists the contacts of a selector switch in `contacts=` too, each
by the position that closes it, such as `contacts="HAND AUTO"`. A row names
each side of a contact by the positions that close it: `SS1.hand` and
`SS1.off_auto`.

The lamp of a `PilotLight` or an illuminated button is on X1-X2.

`FloatSwitch` and `PressureSwitch` have a changeover contact on 1, 2 and 4.
The one of `FlowSwitch` is on Red, Yellow and Blue. `SpeedSwitch` and
`AntiPluggingSwitch` have one contact, on 1-2.

`HeldLimitSwitch` is a `LimitSwitch` and `MaintainedPushbutton` a
`Pushbutton`, each with a symbol of its own.

The poles of `Breaker`, `Disconnect`,
`FusedDisconnect` and `Fuse` are 1-2, 3-4 and 5-6.
The main poles of `Overload` and `Contactor` are 1L1-2T1, 3L2-4T2
and 5L3-6T3.

`Reactor`, `Resistor` and `Capacitor` stand in a row, as a fuse does. The
coils of `Reactor` are A1-A2, B1-B2 and C1-C2. `Resistor` and `Capacitor`
are on 1 and 2, and so is `HeatingElement`, which is a load.
`Potentiometer` has its ends on 3 and 1 and its wiper on 2.

The leads of `Motor` are T1, T2 and T3, as US makers mark them, or T1 and
T4 with `phases=1`. Its earth is PE. `PowerSupply` takes its input on L and
N, or on L1, L2 and L3 with `phases=3`. `Transformer` has its primary on
H1-H2 and its secondary on X1-X2.

A wire passes uncut through the opening (`ferrule.parts.Window`) of
`CurrentTransformer`, `GroundFaultTransformer`, `CurrentSwitch` and
`CurrentTransducer`.

`Drive`, `SoftStarter`, `MonitoringRelay`, `SafetyRelay` and
`SolidStateRelay` each have the labels of one maker's model, which the
docstring of the type names. The labels of `SafetyRelay` and
`SolidStateRelay` still need a check against the makers' sheets.

`__all__` lists the device types
and the connectors `M12_4`, `M8_3` and `M8_4`. A part
class imports `Tap` by name: `from ferrule.hardware.generic import Tap`.

A drawing whose parts print other labels declares a stand-in class, a
subclass that maps the type's pins to the printed labels in `labels`, such
as `labels = {"13": "1", "14": "2"}` on a limit switch. The numbers of the
contacts in `aux=` or `contacts=` go in the dict instead.
"""

# The table "Terminal Markings According to IEC/EN 60947" in AutomationDirect's
# WEG CWB catalog, page tMRC-193, shows the rule. It marks the coil A1-A2, the
# built-in NO contact 13-14 and the built-in NC contact 21-22, and the four NC
# contacts of the BFB-04 block 51-52 to 81-82.
# https://cdn.automationdirect.com/static/specs/wegcwbseriescontactors.pdf

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, ClassVar, Literal

from ferrule import Earth, Return, Supply, tolerance_of
from ferrule.device import (
    REQUIRED,
    ContactList,
    ContactOption,
    ContactsText,
    Device,
    Each,
    PartOption,
)
from ferrule.findings import Finding, finding, site
from ferrule.parts import (
    Attach,
    Capacitance,
    Connector,
    Contact,
    Decl,
    Faces,
    Host,
    Input,
    Jumper,
    Load,
    Main,
    Pin,
    Port,
    Resistance,
    Source,
    Through,
    Transform,
    Window,
)
from ferrule.positions import WordsText, contacts_of
from ferrule.relays import RelayOption
from ferrule.rules import check_interlock
from ferrule.view import DeviceView

__all__ = [
    "HMI",
    "M8_3",
    "M8_4",
    "M12_4",
    "AntiPluggingSwitch",
    "AuxBlock",
    "Breaker",
    "BreakoutCable",
    "Capacitor",
    "ContactBlock",
    "Contactor",
    "ControlRelay",
    "Cordset",
    "CurrentSwitch",
    "CurrentTransducer",
    "CurrentTransformer",
    "Disconnect",
    "EStop",
    "Extension",
    "FieldBox",
    "FloatSwitch",
    "FlowSwitch",
    "FootSwitch",
    "Fuse",
    "FusedDisconnect",
    "GasValve",
    "GroundFaultTransformer",
    "HeatingElement",
    "HeldLimitSwitch",
    "Horn",
    "IgnitionControl",
    "LimitSwitch",
    "MaintainedPushbutton",
    "MechInterlock",
    "Motor",
    "Overload",
    "PilotLight",
    "PlcModule",
    "LoopTransmitter",
    "Potentiometer",
    "PowerSupply",
    "PressureSwitch",
    "PremadeCable",
    "Pushbutton",
    "Reactor",
    "RelayModule",
    "RelaySocket",
    "Resistor",
    "Rtd",
    "Selector",
    "Sensor",
    "Sensor2W",
    "SolenoidValve",
    "SpeedSwitch",
    "Suppressor",
    "TempSwitch",
    "Thermocouple",
    "TimerBlock",
    "TimerRelay",
    "Transformer",
    "Transmitter",
    # Motor controls and relays
    "Drive",
    "SoftStarter",
    "MonitoringRelay",
    "SafetyRelay",
    "SolidStateRelay",
]

# The connectors of a sensor and its cordset, each with the color of the lead on each pin.
# M12 5-pin and 1/2"-20 come later.
#
# AutomationDirect, "Connection Cables Sensor and Signal", PDF page 3 (catalog page tSCC-9),
# "Wiring Diagrams", read 2026-12-17. The 4-wire A-coded M12 cordset: pin 1 BN, 2 WH, 3 BU
# and 4 BK. https://cdn.automationdirect.com/static/specs/m12sensorcbl.pdf
M12_4 = Connector("M12_4", {1: "BN", 2: "WH", 3: "BU", 4: "BK"})
# AutomationDirect, "M8 Sensor Cables with Quick-Disconnect", PDF page 3 (catalog page tSCC-3),
# "Contact Diagrams" and "Wiring Diagrams", read 2026-12-17. The 3-pole M8 has pins 1 BN, 3 BU
# and 4 BK, and no pin 2. The 4-pole M8 has 1 BN, 2 WH, 3 BU and 4 BK.
# https://cdn.automationdirect.com/static/specs/m8sensorcbl.pdf
M8_3 = Connector("M8_3", {1: "BN", 3: "BU", 4: "BK"})
M8_4 = Connector("M8_4", {1: "BN", 2: "WH", 3: "BU", 4: "BK"})

_THREE_POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))
_POLES = (("1", "2"), ("3", "4"), ("5", "6"))


def _load_keywords(part: str) -> dict[str, tuple[Literal["draw", "volts"], str]]:
    """Return the `takes` of a plain load: what *part* draws, and its voltage."""
    return {k: ("draw", part) for k in ("watts", "va", "ma")} | {"volts": ("volts", part)}


@dataclass(kw_only=True)
class Breaker(Device):
    """A circuit breaker of one to three poles, on 1-2, 3-4 and 5-6 (CB1).

    Each pole runs from its odd screw to its even one. Sam chose these
    labels for the generic breaker and fuse. No sheet in
    the repo confirms them yet, so they are marked unconfirmed.

    `main=True` says that it is the main switch of the panel.
    """

    takes = {"amps": ("rating", "poles")}
    poles: PartOption[Literal[1, 2, 3]] = PartOption()
    main: bool = Main()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        poles: int = self.option("poles")
        parts["poles"] = Through(
            *_POLES[:poles], symbol="breaker", confirmed=False, protects="breaker"
        )
        return parts


# ABB System proS, 1SXP133001C0201, p. 35, "Across the Line Starter".
# Both switches mark the external terminals 1-2, 3-4, 5-6. A fuse rating
# belongs to the cartridges installed in the switch, never to the handle.
@dataclass(kw_only=True)
class Disconnect(Device):
    """A three-pole disconnect with one handle and no overcurrent protection.

    Its IEC symbol is that of a switch-disconnector, which may open under load.

    `main=True` says that it is the main switch of the panel.
    """

    main: bool = Main()
    poles = Through(*_POLES, symbol="disconnect")


@dataclass(kw_only=True)
class FusedDisconnect(Device):
    """A three-pole disconnect with one fuse per line. `amps=` rates each fuse.

    Its IEC symbol is that of a switch-disconnector with fuses, which may open
    under load.

    `main=True` says that it is the main switch of the panel.
    """

    main: bool = Main()
    takes = {"amps": ("rating", "poles")}
    poles = Through(*_POLES, symbol="fused_disconnect", protects="fuse")


@dataclass(kw_only=True)
class Fuse(Device):
    """A fuse holder of one to three poles, with one fuse in each (FU1).

    A row on three lines passes a holder with three poles:
    `Fuse("FU1", poles=3, amps=10)`. `amps=` rates each fuse. The poles are
    on 1-2, 3-4 and 5-6. The labels are those of a breaker, and they are
    marked unconfirmed for the same reason.
    """

    takes = {"amps": ("rating", "poles")}
    poles: PartOption[Literal[1, 2, 3]] = PartOption(1)

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        poles: int = self.option("poles")
        parts["poles"] = Through(*_POLES[:poles], symbol="fuse", protects="fuse", confirmed=False)
        return parts


# AutomationDirect, "LR(2) Series Line Reactors", PDF pages 1 and 5, read 2026-12-27. The wiring
# diagrams mark the three coils A1-A2, B1-B2 and C1-C2. "For single-phase applications, use coils
# A and C". https://cdn.automationdirect.com/static/specs/lr2linereactors.pdf
_REACTOR_COILS = {
    1: (("A1", "A2"),),
    2: (("A1", "A2"), ("C1", "C2")),
    3: (("A1", "A2"), ("B1", "B2"), ("C1", "C2")),
}


@dataclass(kw_only=True)
class Reactor(Device):
    """A line reactor, a load reactor or a DC choke, with a coil for each line (LR1).

    It stands in the row of a drive: `with power(L1, L2, L3), wire(CB1, LR1):
    load(VFD1)`. `poles=` is the number of its coils. Three coils are on
    A1-A2, B1-B2 and C1-C2, and two are on A1-A2 and C1-C2. `amps=` is the
    current that each coil may carry.

    The labels come from a maker's sheet for AC line reactors. They are not
    confirmed for a DC choke.

    A reactor passes current as a wire does, so the supply behind it is the
    supply in front of it. A reactor straight across two lines is a
    `short-when-closed` warning.
    """

    takes = {"amps": ("rating", "poles")}
    poles: PartOption[Literal[1, 2, 3]] = PartOption()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        poles: int = self.option("poles")
        parts["poles"] = Through(*_REACTOR_COILS[poles], symbol="reactor")
        return parts


@dataclass(kw_only=True)
class Resistor(Device):
    """A resistor, on 1 and 2 (R1). A row passes through it: `with power(P), wire(R1): load(PL1)`.

    Write its ohms and its watts in the description, because the build reads
    neither. So it doesn't check the `volts=` of a load behind a resistor. For
    a bleeder, write `R1 = Resistor("R1").pin("2", N)`, and end a row on it:
    `with power(X): feed(R1)`. No source in the repo shows the labels 1 and 2.
    """

    element = Resistance("1", "2", symbol="resistor", confirmed=False)


@dataclass(kw_only=True)
class Capacitor(Device):
    """A capacitor, on 1 and 2 (C1). A row passes through it: `with wire(C1): load(M1.start)`.

    The build treats it as a `Resistor`, on DC too. Only at an analog input it is
    no shunt (`Capacitance`). The labels are unconfirmed.
    """

    plates = Capacitance("1", "2", symbol="capacitor", confirmed=False)


@dataclass(kw_only=True)
class PowerSupply(Device):
    """A DC power supply (PWS1).

    `phases` is the number of phases of its input. With `phases=1`, the
    default, the input is on L and N, and N is a Return pin. Sam confirmed
    L and N for the shop on 2026-12-16. No source in the repo shows them
    yet, so they are marked unconfirmed. With `phases=3`, the input is on
    L1, L2 and L3, the labels that the Tumbler PDF prints on PWS1. A 24 VDC
    supply that takes three phases is written
    `PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3)`.

    A part class whose sheet prints other input labels restates `input`,
    such as `input = Transform("L1", Return("L2/N"), symbol="power_supply",
    default=True)`. The figure then puts the pins of that part on its west
    face.

    The Tumbler PDF draws no earth terminal. tumbler.py pins Earth to PE, so
    the type has one, with an unconfirmed label.

    `volts_in` is the input voltage, such as "480vac". `volts_out` is the
    voltage between + and -, such as "24vdc". `amps=` is the most current
    that the outputs supply.
    """

    groundable = True
    drawn_as = "block"
    takes = {
        "amps": ("rating", "pos", "neg"),
        "volts_in": ("volts", "input"),
        "volts_out": ("volts", "pos", "neg"),
    }
    volts_in: str | None = None
    volts_out: str | None = None
    phases: Literal[1, 3] = 1
    # A stand-in. No spec sheet in this repo shows the faces of a supply, so the figure puts
    # the input on its left and the outputs on its right. sides() fills the west face from
    # the input's pins when a class leaves it out.
    east = "+ - PE"

    pos = Source("+")
    neg = Source("-", minus=True)
    earth = Earth("PE", confirmed=False)

    def define(self) -> dict[str, Decl]:
        # The input comes first, as the supply draws it. An `input` that a part class
        # restates in its body replaces the one for `phases`.
        if self.phases == 1:
            own = Transform("L", Return("N"), symbol="power_supply", default=True, confirmed=False)
        else:
            own = Transform("L1", "L2", "L3", symbol="power_supply", default=True)
        return {"input": own, **super().define()}

    def sides(self) -> Faces:
        """Return the faces of the class, with the input's pins on the west face when it has none."""
        faces = super().sides()
        part = self.define()["input"]
        if faces.west or not isinstance(part, Load):
            return faces
        west = " ".join(pin.name for pin in part.pins)
        return Faces(north=faces.north, south=faces.south, east=faces.east, west=west)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report a `phases=` that doesn't fit the pins of the input that a class restates."""
        supply = view.parts.get("input")
        fits = 2 if view.options["phases"] == 1 else 3
        if supply is None or (len(supply.pins) >= 3) == (fits == 3):
            return []
        has = f"the input of {view.type} has the pins {' '.join(supply.pins)}"
        return _wrong_phases(view, has, f"write an input with {fits} pins")


def _wrong_phases(view: DeviceView, has: str, fix: str) -> list[Finding]:
    """Return the finding about a written `phases=` that the part of the class contradicts.

    *has* says what the part has, and *fix* how to change it. The default of
    `phases` is no statement, so it gets no finding.
    """
    if "phases" not in view.stated_by:
        return []
    phases = f"phases={view.options['phases']}"
    drop = "leave phases= out"
    if view.stated_by["phases"] == "class":
        drop = f"remove {phases} from the class that fixes it"
    return [
        finding(
            "option-value",
            site(view.where, f"{phases}, but {has}", "phases="),
            hint=f"{drop}, or {fix}",
        )
    ]


class Tap:
    """The two pins of a winding that one voltage lands on, and the links that the voltage needs.

    `Tap("H1", "H4", links=[("H2", "H3")])` feeds H1 and H4, and links H2 to
    H3. A link is a `Jumper` that the shop fits, so the build numbers it and
    lists it as a wire. A pin is a name, or a `Pin` with its own flags, such
    as `Pin("240v-7", confirmed=False)`. The pin keeps its flags whether the
    declaration picks the tap or not.
    """

    def __init__(
        self, a: str | Pin, b: str | Pin, *, links: Sequence[tuple[str, str]] = ()
    ) -> None:
        self.ends: tuple[str | Pin, str | Pin] = (a, b)
        self.links: tuple[tuple[str, str], ...] = tuple((str(x), str(y)) for x, y in links)

    @property
    def pins(self) -> tuple[str, ...]:
        """The names of the pins that the voltage lands on, and of the pins that it links."""
        ends = tuple(p.name if isinstance(p, Pin) else p for p in self.ends)
        return ends + tuple(pin for link in self.links for pin in link)

    def __repr__(self) -> str:
        links = f", links={list(self.links)!r}" if self.links else ""
        return f"Tap({self.ends[0]!r}, {self.ends[1]!r}{links})"


# The windings of a transformer that lists no taps.
_PRIMARY = Tap(Pin("H1", confirmed=False), Pin("H2", confirmed=False))
_SECONDARY = Tap(Pin("X1", confirmed=False), Pin("X2", confirmed=False))


@dataclass(kw_only=True)
class Transformer(Device):
    """A single-phase control transformer, with its primary on H1-H2 and its secondary on X1-X2 (T1).

    `primary` and `secondary` are voltages, such as "480vac". `secondary` is
    the voltage between x1 and x2. `va=` is how many volt-amps the
    transformer can give, so it is a rating of x1 and x2. Each is one AC
    voltage. A value that is not a voltage, or that is a DC voltage, a range
    or an AC/DC voltage, is an `option-value` error. Sam confirmed the labels
    H1, H2, X1 and X2 for the shop on 2026-12-16. No source in the repo
    shows them yet, so they are marked unconfirmed.

    `inrush_va=` is how many volt-amps the transformer can give for a
    moment, while a coil closes, with its secondary still at 90% of its
    voltage. Hammond prints it as "Inrush VA @ 40% Power Factor" in the
    "90% Secondary Voltage" column of its regulation table. Hammond says to
    take the 95% column when the supply voltage varies by up to 10%. In
    another maker's table, take the column for a power factor of 40%, or the
    nearest one. With no `inrush_va=`, the build prints what the coils take
    and compares it with nothing.

    A part with taps lists them in `primaries` and `secondaries`. Each maps
    a voltage to the `Tap` that it lands on, such as
    `primaries = {240: Tap("240v-7", "H1"), 480: Tap("480v-3", "H1")}`.
    `primary` and `secondary` then pick the taps. A voltage that no tap fits
    is an `option-value` error too. The pins of the other taps, and the pins
    in `terminals` that no tap names, are spare. `PH50MLI` in
    `ferrule.hardware.automationdirect` lists its taps this way.

    The earth of the core and the case is optional. Write `T1.pin(Earth, PE)`
    to ground it, or end a row on it: `with power(PE), wire(X1.PE):
    feed(T1.earth)`. A drawing that doesn't connect it gets no finding. The
    label PE is unconfirmed, as on `Motor`. A part class that declares an
    earth pin of its own has only that one. This earth never grounds the
    secondary. For that, write a row from X2: `with power(T1.x2): feed(PE)`.
    """

    groundable = True
    takes = {
        "va": ("rating", "x1", "x2"),
        "inrush_va": ("inrush", "x1", "x2"),
        "primary": ("volts", "primary"),
        "secondary": ("volts", "x1", "x2"),
    }
    primary: str
    secondary: str
    primaries: ClassVar[Mapping[float, Tap]] = {}
    secondaries: ClassVar[Mapping[float, Tap]] = {}
    earth = Pin("PE", function="Earth", confirmed=False, spare=True)

    def define(self) -> dict[str, Decl]:
        high, low = self._tap("primary", self.primaries), self._tap("secondary", self.secondaries)
        named = [p.name if isinstance(p, Pin) else p for p in self.terminals]
        flagged = {p.name: p for p in self.terminals if isinstance(p, Pin)}
        for tap in (*self.primaries.values(), *self.secondaries.values()):
            named += tap.pins
            flagged |= {p.name: p for p in tap.ends if isinstance(p, Pin)}
        used = {*high.pins, *low.pins}
        ends = {*high.pins[:2], *low.pins[:2]}
        links = (*high.links, *low.links)
        # The windings come first, so that their pins come first when no `terminals` orders them.
        parts: dict[str, Decl] = {
            "primary": Transform(*high.ends, symbol="transformer", default=True),
            "x1": Source(low.ends[0]),
            "x2": Source(low.ends[1]),
        }
        parts |= {
            t: replace(flagged.get(t, Pin(t)), spare=True)
            for t in dict.fromkeys(named)
            if t not in used
        }
        # A pin that only a link names belongs to no part. The link's jumper lands on it.
        parts |= {p: flagged.get(p, Pin(p)) for link in links for p in link if p not in ends}
        for n, link in enumerate(links, 1):
            parts[f"link{n}"] = Jumper(*link)
        return parts | {k: v for k, v in super().define().items() if k not in parts}

    def _tap(self, name: str, taps: Mapping[float, Tap]) -> Tap:
        """Return the tap that option *name* picks, or the plain winding when the class lists no taps."""
        if taps:
            return self.option_tap(name, taps)
        # The generic winding takes any one AC voltage. Any other value leaves the device out.
        self._option_ac(name)
        return _PRIMARY if name == "primary" else _SECONDARY


@dataclass(kw_only=True)
class Overload(Device):
    """A motor overload relay that plugs onto its contactor's load side (OL1, OL2).

    The trip contact is NC on 95-96 and NO on 97-98, from the Tumbler README.
    The PDF draws it as NC on 97-98, which is wrong. The trip contact guards
    the coil of the contactor on its face `top`, so its NC side must be in
    series with that coil. When two contactors feed the motor through the
    overload, as in a reversing starter, a trip must stop both. One NC
    contact ahead of both coils does that.

    When that contactor sets `single_phase=True`, a jumper runs from 4T2 to
    the contactor's 5L3. Line 2 then passes through pole 2 and pole 3 in series, so
    all three heaters carry current.

    Write `amps=` for the currents that the overload can be set to trip at:
    a tuple of the lowest and the highest, such as `amps=(2.5, 4)`, or one
    number for an overload with one setting.

    The current through the poles trips the trip contact, so the poles
    move it.
    """

    moves = {"poles": ("trip",)}
    takes = {"amps": ("setting", "poles")}
    terminals = ("1L1", "2T1", "3L2", "4T2", "5L3", "6T3", "95", "96", "97", "98")
    poles = Through(*_THREE_POLES, symbol="overload", default=True)
    trip = Contact(nc=("95", "96"), no=("97", "98"), symbol="overload_contact", guards="top:coil")
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
    single_phase = Jumper("4T2", "top:5L3", when="single_phase")


@dataclass(kw_only=True)
class Contactor(Device):
    """A three-pole contactor with the auxiliary contacts that `aux=` lists (C1, C2).

    `aux="NO NO NC"` has 13-14, 23-24 and 31-32. An `AuxBlock` on the front
    of the contactor adds more, and a `TimerBlock` there adds timed ones.
    `single_phase=True` says a single-phase motor runs through all three
    poles. The mounted overload's type declares the jumper that this adds.

    An overload plugs onto the load side, a motor protector links onto the
    line side, and a coil suppressor goes on the `coil_socket` face, across
    A1 and A2. A mechanical interlock clips into the side socket, and an
    `AuxBlock` or a `TimerBlock` clips into the front socket. Neither socket
    has pins.

    Write `va=`, `watts=` or `ma=` for the power that the coil draws. The
    coil may run 15 % below or 10 % above `volts=`. That number is in the
    "contactor-coil" row of the tolerances data file, with its source. The
    row is one maker's figure, for one series of contactors, and the type
    uses it as the default for every contactor. A part class restates its
    coil with the figure from its own sheet:
    `coil = Load("A1", Return("A2"), symbol="coil", default=True, tolerance=(0.20, 0.10))`.
    Write `hp=` for the horsepower that the poles are rated to switch at the
    voltage of the motor that they switch.

    The coil moves the poles and the aux contacts.
    """

    contactor = True
    moves = {"coil": ("poles", "aux")}
    takes = _load_keywords("coil") | {"hp": ("rating", "poles")}
    contact_list = ContactList("aux", family="aux")
    aux: ContactOption = ContactOption(None)
    single_phase: bool = False

    coil = Load(
        "A1", Return("A2"), symbol="coil", default=True, tolerance=tolerance_of("contactor-coil")
    )
    poles = Through(*_THREE_POLES, symbol="power_contact", default=True)
    line = Attach("1L1", "3L2", "5L3", kind="iec-3p-line")
    load = Attach("2T1", "4T2", "6T3", kind="iec-3p-load")
    coil_socket = Attach("A1", "A2", kind="coil")
    side = Attach(kind="mech-interlock")
    front = Attach(kind="aux-front")

    def _no_part_hint(self, name: str) -> Any:
        """Return the hint for *name*, which names no part. A timed contact needs a timer block."""
        if name != "timed":
            return super()._no_part_hint(name)
        block = 'TimerBlock(on_delay="5 s")'
        return f"mount a timer block on the declaration of {self._rec.tag}: .mount({block})"

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report `single_phase=True` when no mounted device adds a jumper for it."""
        if not view.options.get("single_phase"):
            return []
        if any(j.when == "single_phase" for j in view.jumpers):
            return []
        return [
            finding(
                "single-phase",
                site(
                    view.where,
                    "no three-pole overload is mounted to take the jumper",
                    "single_phase=",
                ),
                hint="mount a three-pole overload on it, or remove single_phase=True",
            )
        ]

    def define(self) -> dict[str, Decl]:
        return super().define() | self.contact_parts()


@dataclass(kw_only=True)
class AuxBlock(Device):
    """An aux contact block on a contactor's front, with the contacts that `aux=` lists (C1, C2).

    You mount it on the contactor: `C1.mount(AuxBlock(aux="NO NC"))`. This
    block has 53-54 and 61-62, because the positions of a front block start
    at 5. Rows name its contacts on the contactor: `C1.aux` is the only NO
    contact and `C1.aux.nc` the only NC one. By position, they are `C1.aux[5]`
    and `C1.aux[6]`, however many contacts the contactor has of its own. If
    the contactor has a contact at position 5 too, a row can't write
    `C1.aux[5]`, and names each contact by its numbers: `C1.aux["53..54"]`.
    The wire list shows the block's pins under the contactor's tag, such as
    `C1:53`.
    """

    # Fuji's SC-NEXT catalog 62C1-E-0307 (Ed10, 2024-11), page 80, "Contact
    # arrangement", marks the 1NO1NC front block SZ3A11 NO 53-54 and NC 61-62.
    # WEG's BFB-11 has the same labels (AutomationDirect's CWB catalog, tMRC-193).
    # https://americas.fujielectric.com/wp-content/uploads/2025/08/SC-Next-62C1-E-0307.pdf

    parts_on_host = True
    contact_list = ContactList("aux", family="aux", first=5)
    aux: ContactOption = ContactOption()
    plug = Attach(kind="aux-front", plug=True)

    def define(self) -> dict[str, Decl]:
        return self.contact_parts() | super().define()


@dataclass(kw_only=True)
class TimerBlock(Device):
    """A block of timed contacts on a contactor's front.

    You mount it on the contactor, and state the delay once:
    `C1.mount(TimerBlock(on_delay="5 s"))`. The coil of the contactor starts
    the delay. Rows name the contacts on the contactor: `C1.timed` is the NO
    contact and `C1.timed.nc` the NC one. The poles and the aux contacts of the
    contactor still move at once.

    Without `timed=`, an on-delay block has NC 55-56 and NO 67-68, and an
    off-delay block has NO 57-58 and NC 65-66. `timed="NO"` lists other
    contacts, with positions from 5 up. The page prints the delay at the
    coil of the contactor.
    """

    # Schneider Electric, "IEC Type Industrial Control Relays", class 8501, 04/01, page 8,
    # "Time Delay Auxiliary Contact Blocks": LADT is the on-delay block and LADR the
    # off-delay one, with these numbers.
    parts_on_host = True
    contact_list = ContactList("timed", family="timed", first=5, delayed=True)
    on_delay: str | None = None
    off_delay: str | None = None
    timed: ContactOption = ContactOption(None)
    plug = Attach(kind="aux-front", plug=True)

    def define(self) -> dict[str, Decl]:
        usual = "NO NC" if self.option("on_delay") is None else "NC NO"
        return self.contact_parts(usual) | super().define()


@dataclass(kw_only=True)
class MechInterlock(Device):
    """A mechanical interlock that clips between two contactors and stops them closing together.

    It has no pins. You mount it on both contactors, `MI1.mount(C1, C2)`, and
    each contactor takes one of its plugs. Its rule warns when the coil circuit of
    either contactor has no NC contact of the other in series.

    A plug fits a socket of kind "mech-interlock". `Contactor` declares
    one. For a maker's series, subclass this type and declare both plugs
    with the series' kind.
    """

    mech_interlock = True
    left = Attach(kind="mech-interlock", plug=True)
    right = Attach(kind="mech-interlock", plug=True)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report a contactor whose coil circuit has no NC contact of the other contactor."""
        return check_interlock(view)


@dataclass(kw_only=True)
class ControlRelay(Device):
    """A relay with a coil on A1-A2, and the contacts that `contacts=` lists (CR1).

    With no `contacts=`, it has one NO contact on 13-14, which rows name
    `CR1` or `CR1.contact`. `contacts="DPDT"` has the changeover contacts
    11-12-14 and 21-22-24. `CR1.contact[2].no` is the NO side of the second
    one, and `CR1.contact[2].nc` its NC side.

    You can plug the relay into a socket: `ControlRelay("CR1").mount(RelaySocket())`.
    Its plug fits a face of kind "relay", and a socket is optional. An
    untagged socket takes the relay's tag, and the wire list prints the
    relay's pins, such as `CR1:A1`.
    """

    moves = {"coil": ("contact",)}
    takes = _load_keywords("coil")
    contact_list = ContactList("contacts", family="contact")
    contacts: ContactsText = "NO"
    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    contact = Each(indexed=False)

    def define(self) -> dict[str, Decl]:
        return _after_coil(super().define(), self.contact_parts())

    def _own_faces(self, defs: Mapping[str, Decl]) -> dict[str, Attach]:
        return _relay_plug(defs)


def _relay_plug(defs: Mapping[str, Decl]) -> dict[str, Attach]:
    """Return the plug that fits a relay socket, or nothing when the class declares one of its own.

    Its own plug has the name `plug`, or it has the pins of the coil and of a
    contact, under any name and of any kind. It can lack another contact, one
    that has screws on the relay itself. A plug for something else, such as
    an LED clip on the coil, stands beside the one that this returns. The
    plug has every pin of the relay: the coil's, then those of the contacts,
    then those of the inputs that a part class adds.
    """
    coil = defs.get("coil")
    pins = list(coil.pin_names) if isinstance(coil, Load) else []
    needed = [{*pins, *part.pin_names} for part in defs.values() if isinstance(part, Contact)]
    if "plug" in defs or any(
        any(some <= face.pins_in(defs) for some in needed or [{*pins}])
        for face in defs.values()
        if isinstance(face, Attach) and face.plug
    ):
        return {}
    for role in (Contact, Input):
        # The pins of a contact are in the order of their numbers, 11-12-14, as a maker's
        # sheet lists them. A socket whose screws have other labels pairs them in order.
        # The plug states no numbers=, because a class can rename a pin in `labels`, and
        # the socket pairs by the label that the pin prints.
        for part in defs.values():
            if isinstance(part, role):
                pins += sorted(part.pin_names, key=lambda pin: (len(pin), pin))
    return {"plug": Attach(*pins, kind="relay", plug=True)}


def _after_coil(parts: dict[str, Decl], contacts: dict[str, Decl]) -> dict[str, Decl]:
    """Return *parts* with *contacts* placed right after the coil.

    A subclass can then restate a pin, such as `Pin("14", wires=3)`, and the
    pins stay in order.
    """
    out: dict[str, Decl] = {}
    for name, decl in parts.items():
        out |= {name: decl} | (contacts if name == "coil" else {})
    return out


@dataclass(kw_only=True)
class TimerRelay(Device):
    """A relay with timed contacts, and a coil on A1-A2 (TR1).

    The declaration states the delay once:
    `fan_timer = TimerRelay("TR1", "Fan run-on", off_delay="30 s")`. With
    `on_delay=`, the contacts move late after the coil turns on. With
    `off_delay=`, they move at once, and move back late after the coil turns
    off. The time is a number or the range of the dial, such as "0-30 s",
    with the unit ms, s, min or h. The page draws the mark of the delay on
    each timed contact and prints the delay at the coil.

    A row writes the timer as it writes a relay: `load(fan_timer)` is the
    coil, `wire(fan_timer.no)` the NO side of the contact, and
    `wire(fan_timer.nc)` the NC side. `timed=` lists the timed contacts, and
    without it the timer has one changeover contact on 15-16-18.

    `contacts=` lists the instant contacts, which move at once with the
    coil. Such a timer has two kinds of contact, so a row says which it
    means: `TR1.timed.no` or `TR1.contact.no`. The instant contacts start at
    position 2, so `contacts="SPDT"` is 21-22-24. If the timer has two timed
    contacts, position 2 is taken, so write the maker's numbers in a dict.

    A timer whose supply is always on starts from an input of its own. Its
    part class adds the input, `start = Input("B1")`. Then `load(TR1)` is the
    supply, and `sense(TR1.start)` is the input.

    A plug-in timer fits a socket as a `ControlRelay` does. The generic
    `RelaySocket` has no screws for its timed contacts, so write a class
    for the socket: `TimerRelay("TR1", on_delay="5 s").mount(TimerSocket())`
    with `relay = Attach("A1", "A2", "15", "16", "18", kind="relay")`.
    """

    # ABB, "Time relays CT-C, CT-S, CT-D", page 37, "Connection diagrams": A1-A2 is the supply,
    # 15-16/18 the first timed contact, 21-22/24 the instant contact, and Y1/B1 the control input.
    moves = {"coil": ("timed", "contact")}
    takes = _load_keywords("coil")
    contact_list = (
        ContactList("timed", family="timed", delayed=True),
        ContactList("contacts", family="contact", first=2),
    )
    on_delay: str | None = None
    off_delay: str | None = None
    timed: ContactOption = ContactOption("SPDT")
    contacts: ContactsText | None = None
    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    contact = Each(indexed=False)

    def define(self) -> dict[str, Decl]:
        return _after_coil(super().define(), self.contact_parts())

    def _own_faces(self, defs: Mapping[str, Decl]) -> dict[str, Attach]:
        return _relay_plug(defs)

    def _part_symbols(self) -> dict[str, str]:
        way = "off" if self.option("on_delay") is None else "on"
        return {"coil": f"{way}_delay_coil"}


@dataclass(kw_only=True)
class RelaySocket(Device):
    """A socket for a plug-in relay or timer, with a screw under each pin of the relay.

    You mount it on the relay, and you leave out its tag:
    `ControlRelay("CR1").mount(RelaySocket())`. The socket then takes the
    relay's tag. Each screw has the label of the relay pin above it, so the
    wire list prints `CR1:A1` and `CR1:14`. The socket draws no figure of
    its own. The BOM lists it on a line of its own, tagged CR1.

    The `module` face takes a coil suppressor across A1 and A2:
    `ControlRelay("CR1").mount(RelaySocket(), Suppressor())`. The face
    has kind "coil", as a contactor's `coil_socket` face does.

    The socket has a screw for each pin that its `relay` face lists. A part
    class for a maker's socket restates both faces with the pins and the
    kinds of its series, and the screws follow the `relay` face. When the
    screws have the labels of the relay's pins, each pin goes on the screw
    with its label, whatever the order. When they have other labels, state
    the pin on each screw in `numbers=`:
    `relay = Attach("K1", "K2", "COM", "NO", "NC", kind="relay",
    numbers=("A1", "A2", "11", "14", "12"))`. The build warns about a
    changeover contact that lands on other labels with no `numbers=`. It
    also warns when the coil lands on other screws than those of a face of
    kind "coil".

    This generic socket has the screws of a relay with one NO contact. A
    relay with other contacts fits it too, and keeps its own numbers, such
    as `CR1:21`. The build then warns that the socket has no screw for them.

    A socket of an ice-cube relay can print two names at each screw.
    AutomationDirect's drawing of the 784-4C-SKT-1 has the IEC name above
    each screw and the NEMA number below it. The title block of that
    drawing reads 784-1C-SKT:
    https://cdn.automationdirect.com/static/drawings/2d/784-4c-skt-1.pdf
    """

    # With numbers=, a relay with more pins than four fits too. Its pins go on the screws
    # with their labels, and a warning names the pins that have no screw.
    relay = Attach("A1", "A2", "13", "14", kind="relay", numbers=("A1", "A2", "13", "14"))
    module = Attach("A1", "A2", kind="coil")

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        relay = parts["relay"]
        assert isinstance(relay, Attach)
        return {f"screw_{pin}": Pin(pin) for pin in relay.pins} | parts


@dataclass(kw_only=True)
class Suppressor(Device):
    """A coil suppressor that plugs in across a coil, such as a varistor or a diode module.

    It mounts on a face of kind "coil": a contactor's `coil_socket`, or the
    `module` face of a `RelaySocket`. Its pins A1 and A2 join the coil's A1
    and A2. Write `volts=` for the voltage that it is rated for. The
    `volts-mismatch` check compares that voltage with the voltage across the
    coil. So a diode module rated "6..250vdc" on a 24 VAC coil is an error.

    The suppressor is a load beside the coil. It draws nothing, and it
    connects neither pin of the coil.
    """

    takes = {"volts": ("volts", "suppressor")}
    suppressor = Load("A1", Return("A2"), symbol="box")
    plug = Attach("A1", "A2", kind="coil", plug=True)


@dataclass(kw_only=True)
class IgnitionControl(Device):
    """An intermittent burner control (R3).

    A call for heat goes in, and power for the gas valve comes out. One row
    ends on the call input. Another row starts from the valve output.

    The PDF draws the control as a relay, with its call input on A1-A2 and
    the wire to the valve on 2. The contact that it draws from 1 to 2 is a
    stand-in, so this type has no pin 1.
    """

    # On a device with a Transform part, the build reads a label on an output as
    # the name of a supply rail. The label here is a wire number, so call is a Load.
    takes = _load_keywords("call")
    call = Load("A1", Return("A2"), symbol="coil")
    valve = Source("2")


@dataclass(kw_only=True)
class PlcModule(Device):
    """A PLC CPU, or an I/O module that plugs into one (PLC1, AI2). It is drawn as a block.

    The type has no pins of its own. A part class lists them with the
    primitives:

    - A digital input is `Input("X1", volts="24vdc")`, in a `Group` with its
      common. `volts=` is the voltage or the range from the datasheet, and
      an input on another voltage is a `volts-mismatch`.
    - A digital output is `Through(common, "Y1")`, in a `Group` with its
      common. A transistor output adds `Reference(common, other)`, where
      *other* is the other side of the output's supply. `plus=` names the one
      of the two that takes +. A relay output writes `symmetric=True` and no
      `Reference`.
    - An analog or thermocouple input is `Input("CH1+", "CH1-")`. With the
      signs in the names, a source that is wired to it backwards gets a
      `polarity` warning.
    - An analog output is `Source("I+", "I-", signal="4..20ma")`.
    - A CPU takes its own supply through a `Load` named `logic`. A module
      that takes its power through the CPU's bus writes
      `logic = Bus("cpu", "logic")`, and its declaration names the CPU with
      `cpu=`. A CPU takes no `cpu=`.

    Write the symbol of a PLC card on each part, and the rows of the module
    draw as one box with a ring at each terminal:
    `Input("X1", symbol="plc_input", address="X001")`. The symbols are
    "plc_input", "plc_output", "plc_analog_input" and, for `logic`,
    "plc_power". The box prints the text of `address=` beside the
    terminal. A module with none of these symbols draws plain boxes with
    no address. In a module with one of them, an input or an output that
    writes no `symbol=` draws as the card too.

    `ferrule.hardware.automationdirect` holds example part classes.
    """

    drawn_as = "block"
    cpu: Device | None = Host()


# AutomationDirect DURApulse GS20 Quick-Start Guide, Rev E, p. 1,
# Main Wiring. PE names the ground symbol. A part adds the control strip,
# brake terminals and any second earth terminal that the drawing uses.
# https://cdn.automationdirect.com/static/manuals/gs20m/inserts/gs20quick.pdf
@dataclass(kw_only=True)
class Drive(Device):
    """Three-phase variable-frequency drive. Load the input and start the motor row at its output.

    The labels are those of AutomationDirect's GS20. A drive of another
    make needs a subclass with its own `labels`, as the module docstring
    shows. The GS20 sheet prints the ground symbol where the type has PE, so
    that label is marked unconfirmed.

    The build checks `volts_in=` against the supply of the input.
    `volts_out=` is the AC voltage between two lines of the output, and a
    motor that is built for another voltage is a `volts-mismatch`. For a
    drive that you can set to several voltages, write the range, such as
    "380..480vac". The motor must then fit one voltage in the range.
    `amps=` is the current that each line of the output may carry. Motors
    that draw more, by their `fla=`, are a `supply-current` finding.
    """

    drive = True
    drawn_as = "block"
    west = "R/L1 S/L2 T/L3 PE"
    east = "U/T1 V/T2 W/T3"
    takes = {
        "volts_in": ("volts", "input"),
        "volts_out": ("volts", "output"),
        "amps": ("rating", "output"),
    }
    volts_in: str | None = None
    volts_out: str | None = None
    input = Transform("R/L1", "S/L2", "T/L3", default=True)
    output = Source("U/T1", "V/T2", "W/T3")
    earth = Earth("PE", confirmed=False)


# ABB Softstarter Catalog 1SFC132012C0201 Rev I, p. 27, PSR3 to PSR16.
# The Run contact shares A1 with the supply. ST is a separate start input.
# https://library.e.abb.com/public/bb35e59636e4442280934eba1b1d064e/Pages%20from%20SoftstarterCatalog_PSR%20Series.pdf
@dataclass(kw_only=True)
class SoftStarter(Device):
    """Three motor poles, a control supply, a start input and a run contact.

    The labels are those of ABB's PSR3 to PSR16. A soft starter of another
    make needs a subclass with its own `labels`, as the module docstring
    shows.

    `volts=` is the voltage of the control supply. `amps=` is the current
    that each motor pole may carry. A motor that draws more through a pole,
    by its `fla=`, is a `pole-current` finding.

    `soft_starter = True` lets a bypass contactor feed the same motor,
    overload or terminals.
    """

    soft_starter = True
    drawn_as = "block"
    west = "1L1 3L2 5L3 ST A1"
    east = "2T1 4T2 6T3 Run A2"
    takes = _load_keywords("control") | {"amps": ("rating", "poles")}
    poles = Through(*_THREE_POLES, default=True)
    control = Load("A1", Return("A2"), symbol="box", default=True)
    start = Input("ST")
    run = Contact(no=("A1", "Run"))


# Schneider Electric RM17 TG00, S1A1958600 04, pp. 1 and 3.
# The three monitored phases also power the relay.
# https://download.se.com/files?p_Doc_Ref=S1A1958600&p_enDocType=Instruction+sheet
@dataclass(kw_only=True)
class MonitoringRelay(Device):
    """A phase monitor with a changeover contact. `.no` is the 11-14 side, and `.nc` the 11-12 side.

    The contact closes 11-14 while the phases are present and in the right
    order. It closes 11-12 on a fault, and when the relay has no power.

    The labels are those of Schneider Electric's RM17 TG00. A monitor of
    another make needs a subclass with its own `labels`, as the module
    docstring shows.

    `volts=` is the voltage between two phases. The type takes no rating
    for its contact, so the build checks no load against one.
    """

    drawn_as = "block"
    west = "L1 L2 L3"
    east = "12 11 14"
    moves = {"supply": ("contact",)}
    takes = _load_keywords("supply")
    supply = Load("L1", "L2", "L3", symbol="box", default=True)
    contact = Contact(no=("11", "14"), nc=("11", "12"), default=True)


# Rockwell Automation 440R-IN079D, pp. 2-3, MSR127TP: the four-wire inputs, the reset
# circuit and table 1.
# https://literature.rockwellautomation.com/idc/groups/literature/documents/in/440r-in079_-en-p.pdf
@dataclass(kw_only=True)
class SafetyRelay(Device):
    """Two input channels, reset, three NO outputs and an NC auxiliary.

    The terminals describe wiring only. The build does not verify the
    safety function or the reset circuit. It warns when a device breaks one
    channel and not the other, and when S11 feeds S22 or S21 feeds S12 or S52.

    The first channel needs S12, and the second one both S52 and S22. One
    contact between S11 and the two inputs S12 and S52, with S21 joined to
    S22, breaks both channels.

    The labels are those of Rockwell's MSR127TP. A relay of another make
    needs a subclass with its own `labels`, as the module docstring shows.
    Its `channels` then name the same parts. A relay with other inputs states
    `channels` of its own.

    With two channels on four wires, S52 is joined to S11. One contact of
    the e-stop is between S11 and S12, and the other between S21 and S22.
    The reset circuit runs from S12 to S34, through the reset button and an
    NC contact of each contactor that the relay switches. S12 is an input,
    so a row can't start from it. Write the reset as a second branch after
    the contact of the e-stop:

        with power(SR1.s11):
            sense(SR1.s52)
            with wire(ES1.contact[1].nc):
                sense(SR1.s12)
                with wire(PB2, K1.aux.nc, K2.aux.nc): sense(SR1.reset)

    `volts=` is the voltage of the supply on A1 and A2. The type takes no
    rating for its contacts, so the build checks no load against one.

    S11 and S21 name their circuit `safety_signal`. A line of that name in
    the `wire_colors` table of ferrule.toml colors the wires of both channels.
    """

    drawn_as = "block"
    west = "A1 S11 S52 S12 S21 S22 S34 A2"
    east = "13 14 23 24 33 34 41 42"
    # The block diagram on page 5-27 of Rockwell's catalog S117-CA001A-EN-P: K1 is between S12
    # and S21, and K2 between S52 and S22.
    # https://vecto-bsp-virginia.s3.us-east-1.amazonaws.com/product/3807/documents/440r-n23126.pdf/440rn23126.pdf
    channels = ({"s12": "s11"}, {"s52": "s11", "s22": "s21"})
    takes = _load_keywords("supply")
    supply = Load("A1", Return("A2"), symbol="box", default=True)
    s11 = Source("S11", circuit="safety_signal")
    s12 = Input("S12")
    s21 = Source("S21", circuit="safety_signal")
    s22 = Input("S22")
    s52 = Input("S52")
    reset = Input("S34")
    out1 = Contact(no=("13", "14"))
    out2 = Contact(no=("23", "24"))
    out3 = Contact(no=("33", "34"))
    aux = Contact(nc=("41", "42"))


# Sensata Crydom Series 1 installation sheet, p. 1, AC output, DC input.
# The polarity marks on terminals 3 and 4 apply to the control circuit only.
# https://www.sensata.com/sites/default/files/a/sensata-series-1-ssr-installation-guide.pdf
@dataclass(kw_only=True)
class SolidStateRelay(Device):
    """A polarized control input switches a solid-state AC output.

    The labels are those of Sensata's Crydom Series 1. A relay of another
    make needs a subclass with its own `labels`, as the module docstring
    shows.

    `volts=` is the voltage of the control input. `amps=` is the current
    that the output may carry. Loads that draw more through it are a
    `pole-current` finding.
    """

    drawn_as = "block"
    west = "3 4"
    east = "1 2"
    moves = {"control": ("out",)}
    takes = _load_keywords("control") | {"amps": ("rating", "out")}
    control = Load("3", Return("4"), polarized=True, symbol="box", default=True)
    out = Contact(no=("1", "2"), solid_state=True, default=True)


@dataclass(kw_only=True)
class Motor(Device):
    """An AC motor, with its leads on T1, T2 and T3 and an optional speed switch (MTR1).

    `phases` is the number of phases of the motor. With `phases=3`, the
    default, its leads are T1, T2 and T3. With `phases=1`, they are T1 and
    T4, and T4 is a Return pin. So a 120 V motor is wired
    `with power(L, ret=N): load(MTR1)`, and a 230 V motor
    `with power(L1, L2): load(MTR1)`. A part class of a single-phase motor
    is written `class Fan(Motor, phases=1)`.

    T1 to T4 are the lead markings that US makers print. The earth is PE,
    the protective earth. It is not GND, because GND reads like 0 V, which
    the shop never bonds. No cut sheet in the repo shows
    PE yet, so it is marked unconfirmed. A motor whose leads are marked U,
    V and W, as IEC 60034-8 marks them, is a subclass that maps the type's
    pins to its labels: `labels = {"T1": "U", "T2": "V", "T3": "W"}`.

    `hp=` is the motor's size, and `fla=` is its full-load current in amps.
    The windings may run 10 % below or above `volts=`. That number is in
    the "motor" row of the tolerances data file, with its source.
    The speed switch closes when the motor turns, so the windings move it.

    The symbol of the windings says how many phases the motor has. The ring
    prints `3~` or `1~`, and the full-load current comes from the NEC table
    for that number. A subclass that writes its own windings must write their
    symbol too: "motor_3ph", "motor_1ph" for a single-phase motor, or "motor"
    for a DC motor. A `phases=` that doesn't fit that symbol is an
    `option-value` error.
    """

    # AutomationDirect's "IronHorse General Purpose AC Motors User Manual", 11th edition,
    # revision D, page 2-14, marks the leads of its three-phase motors T1 to T9, and wires
    # T1, T2 and T3 to L1, L2 and L3. Page 2-13 wires its MTR2 single-phase motors with LINE 1 on T1
    # and LINE 2 on T4, at the low voltage and at the high one.
    # https://cdn.automationdirect.com/static/manuals/ironhorsemanual/ch2.pdf

    moves = {"windings": ("speed",)}
    takes = {
        "hp": ("size", "windings"),
        "fla": ("draw", "windings"),
        "volts": ("volts", "windings"),
    }
    phases: Literal[1, 3] = 3
    speed_switch: Literal["NO"] | None = None

    windings = Load(
        "T1",
        "T2",
        "T3",
        symbol="motor_3ph",
        default=True,
        tolerance=tolerance_of("motor"),
        circuit="power",
    )
    earth = Earth("PE", confirmed=False)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report a `phases=` that doesn't fit the symbol of the windings that a class restates."""
        windings = view.parts.get("windings")
        fits = "motor_1ph" if view.options["phases"] == 1 else "motor_3ph"
        if windings is None or windings.symbol == fits:
            return []
        has = f'the windings of {view.type} have symbol="{windings.symbol}"'
        return _wrong_phases(view, has, f'write symbol="{fits}" on these windings')

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        # The windings that a subclass restates in its body stay as they are.
        if self.phases == 1 and parts["windings"] is Motor.windings:
            parts["windings"] = Load(
                "T1",
                Return("T4"),
                symbol="motor_1ph",
                default=True,
                tolerance=tolerance_of("motor"),
                circuit="power",
            )
        if self.speed_switch == "NO":
            parts["speed"] = Contact(no=("1", "2"), symbol="speed_switch")
        return parts


@dataclass(kw_only=True)
class SpeedSwitch(Device):
    """A speed switch, or plugging switch, whose contact closes when the motor turns (SS1).

    The shaft of the motor turns it. A contact that belongs to the motor
    itself is `Motor(..., speed_switch="NO")`.

    No source in the repo shows the labels 1 and 2, so they are marked
    unconfirmed.
    """

    contact = Contact(no=("1", "2"), symbol="speed_switch", confirmed=False)


@dataclass(kw_only=True)
class AntiPluggingSwitch(SpeedSwitch):
    """A speed switch whose contact opens when the motor turns (SS1).

    It keeps the starter for the other direction off until the motor has
    slowed down: `with power(P), wire(PB2, SS1.nc): load(C2)`.
    """

    contact = Contact(nc=("1", "2"), symbol="speed_switch", confirmed=False)


@dataclass(kw_only=True)
class FloatSwitch(Device):
    """A float switch with one changeover contact. Pins 1 and 4 close when the level rises.

    The pins follow the M12 example in WIKA FLS operating instructions
    001888.05, p. 17. The FLS-SE changeover contact has different AC and DC
    limits (WIKA LM 30.07, p. 4), so there is no single generic amp rating.
    """

    contact = Contact(no=("1", "4"), nc=("1", "2"), symbol="float_switch")


@dataclass(kw_only=True)
class PressureSwitch(Device):
    """A pressure switch with one changeover contact. Pins 1 and 4 close when the pressure rises.

    Danfoss KP and KPI data sheet AI000086439001en-001101, pp. 3–4,
    gives the contact action. Table 1, p. 7, rates each duty separately.
    """

    contact = Contact(no=("1", "4"), nc=("1", "2"), symbol="pressure_switch")


@dataclass(kw_only=True)
class FlowSwitch(Device):
    """A paddle switch with one changeover contact. Red and Yellow close when the flow rises.

    The pins are the terminal colors of one maker. A switch of another make
    is a subclass that maps them to its own labels, such as
    `labels = {"Red": "C", "Yellow": "NO", "Blue": "NC"}`.

    Johnson Controls F61 Series Flow Switches Product/Technical Bulletin,
    p. 7, table 3 and figure 11, gives the F61KB terminals. The motor and
    pilot duty ratings differ (p. 13, table 13).
    """

    contact = Contact(no=("Red", "Yellow"), nc=("Red", "Blue"), symbol="flow_switch")


@dataclass(kw_only=True)
class LimitSwitch(Device):
    """A limit switch with an NO side on 13-14 and an NC side on 21-22, as EN 50005 marks them (LS1).

    A row says which side it uses, `LS1.no` or `LS1.nc`. The other side can
    stay unwired, with no `.spare()`.

    A switch with one side is a class of your own, and `labels` changes the
    marking:
    `class OneSide(LimitSwitch): contact = Contact(no=("13", "14"), symbol="limit_switch")`.
    """

    contact = Contact(no=("13", "14"), nc=("21", "22"), symbol="limit_switch")


@dataclass(kw_only=True)
class HeldLimitSwitch(LimitSwitch):
    """A limit switch that the machine holds in the position that the page draws (LS1).

    It is wired as a `LimitSwitch`. The US symbol of its NO side is drawn
    closed, and that of its NC side is drawn open. The IEC symbol is the
    one of a `LimitSwitch`.
    """

    contact = Contact(no=("13", "14"), nc=("21", "22"), symbol="limit_switch_held")


@dataclass(kw_only=True)
class FootSwitch(Device):
    """A foot switch, with the contacts that `contacts=` lists (FS1).

    With no `contacts=`, it has one NO contact on 13-14, which rows name
    `FS1`. `contacts="NO NC"` has 13-14 and 21-22, and a row writes `FS1.nc`
    for the NC contact.
    """

    contact_list = ContactList("contacts", family="contact")
    contacts: ContactsText = "NO"
    contact = Each(symbol="foot_switch", indexed=False)

    def define(self) -> dict[str, Decl]:
        return super().define() | self.contact_parts()


# Pepperl+Fuchs, "Sensor Types: Wire Colors and Plug Assignment According to EN 60947-5-2",
# read on 2026-12-17. A 2-wire DC sensor that observes polarity has its leads on brown (BN)
# and blue (BU). A 3-wire DC sensor has brown (BN), blue (BU) and black (BK). A 4-wire DC
# sensor adds white (WH), and the page names black the NO output and white the NC output.
# https://www.pepperl-fuchs.com/en/support/knowledge-and-literature/knowledge-bases-for-industrial-sensors/knowledge-base-for-inductive-sensors/sensor-versions/connection-methods-gp28962
_OUTPUT_LEADS = ("BK", "WH")


@dataclass(kw_only=True)
class Sensor(Device):
    """A 3-wire or 4-wire DC sensor with switched outputs, with its leads named by color (PX1).

    It covers inductive, capacitive, photoelectric and ultrasonic sensors,
    and the electronic pressure, flow and level switches. The leads are
    brown (BN) for +, blue (BU) for -, and black (BK) and white (WH) for
    the outputs, as EN 60947-5-2 marks them.

    The sensor's own power is the part `power`, a Load from BN to BU. Each
    output is a contact from the lead that it switches: BN for a PNP
    sensor, BU for an NPN sensor. `contacts` lists the outputs in order,
    BK first: "NO", "NC", or two words such as "NO NC". The first output is
    `contact[1]`, which a bare `PX1` names in a row. A row writes `PX1.nc`
    for an NC output. The second is `contact[2]`.

    A row through an output of a PNP sensor lands BU on the row's `ret=`.
    `ma=` is the current that the sensor draws for its
    own power, and `volts=` the voltage that it runs on.

    A part class fixes or narrows `switching` and `contacts` on its class
    line, such as `class E3Z(Sensor, switching="NPN", contacts=("NO",
    "NC"))`.

    `connector=` names the sensor's quick-disconnect connector, such as
    `M8_3`. Without it, the sensor has a pigtail, whose leads are its pins.
    With it, the sensor has a face `cord` that takes a `Cordset`, or an
    `Extension` and then a cordset: `CylSwitch("LS1").mount(M8Cord())`.
    The face lists each lead of the sensor under the connector pin of its
    color. Rows still name BN, BU and BK, and each wire lands on the lead
    of the cordset with the same pin number.
    """

    pigtail = True
    takes = {"ma": ("draw", "power"), "volts": ("volts", "power")}
    switching: Literal["PNP", "NPN"] = "PNP"
    contacts: Literal["NO", "NC", "NO NC", "NO NO", "NC NC"] = "NO"
    connector: Connector | None = None

    power = Load(Supply("BN"), Return("BU"), symbol="box", default=True)
    contact = Each()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        common = "BN" if self.option("switching") == "PNP" else "BU"
        words = str(self.option("contacts")).split()
        for k, (word, lead) in enumerate(zip(words, _OUTPUT_LEADS, strict=False), 1):
            pole = (common, lead)
            no, nc = (pole, ()) if word == "NO" else ((), pole)
            parts[f"contact[{k}]"] = Contact(
                no=no, nc=nc, symbol="prox", default=k == 1, solid_state=True
            )
        connector: Connector | None = self.option("connector")
        if connector is not None:
            leads = {decl.name for decl in parts.values() if isinstance(decl, Pin)}
            leads |= {
                p.name
                for decl in parts.values()
                if isinstance(decl, Load | Contact | Through)
                for p in decl.pins
            }
            held = {n: c for n, c in connector.pins.items() if c in leads}
            parts["cord"] = Attach(*held.values(), kind="connector", plug=True, numbers=tuple(held))
        return parts


@dataclass(kw_only=True)
class PremadeCable(Device):
    """A pre-made cable: a piece with a connector that fixes which core carries which pin.

    You mount it, as you mount a cordset on its sensor. Its two ends may be
    in two Locations, so `mount-location` does not report it, and the field
    list prints it in its Cable column. A cable whose rows choose the cores
    is a `Cable` instead.

    A part class may state `gauge`, the size of each core, such as
    `gauge = "22 AWG"`, as the class of a `Cable` does. The check of a fuse
    or a breaker reads it, also when both ends of the cable plug in. The wire
    list prints it for a wire that lands on a core. A cable with a plug at
    each end has no such wire.
    """

    premade = True
    gauge = None


@dataclass(kw_only=True)
class Cordset(PremadeCable):
    """A cordset: a cable with a socket for a sensor's connector on one end, and flying leads.

    A part class names its connector on its class line, `class
    M8Cord(Cordset, connector=M8_3)`, and you mount it on the sensor with
    no tag: `CylSwitch("LS1").mount(M8Cord())`. The cordset then takes the
    sensor's tag, and the BOM lists it on a line of its own. Its face
    `sensor` takes the sensor's connector, or the far end of an
    `Extension`, pin by number. Each lead is a pin named by its color,
    and the panel wire lands on it, so the wire list prints `LS1:BK`.

    The leads are the connector's colors. A cordset whose sheet gives
    other colors, or that leaves a pin with no lead, lists every lead
    in `colors`, from pin number to color, with the page cited:
    `colors = {1: "BN", 3: "BU", 4: "BK"}` for a 3-wire M12 cordset.
    A lead whose pin no sensor lead plugs into is spare.
    """

    connector: Connector = REQUIRED
    colors: ClassVar[Mapping[int | str, str] | None] = None

    @classmethod
    def _read_class(cls, options: Mapping[str, object]) -> None:
        super()._read_class(options)
        fixed = cls._narrowed.get("connector", ())
        if len(fixed) == 1 and isinstance(fixed[0], Connector):
            fixed[0].leads(cls)

    def define(self) -> dict[str, Decl]:
        connector: Connector = self.option("connector")
        colors = connector.leads(type(self))
        # The leads come first, so a subclass that restates one keeps the order of the pins.
        # A flying lead lands once, so a second wire on it is `screw-full`.
        parts: dict[str, Decl] = {f"lead_{n}": Pin(color, wires=1) for n, color in colors.items()}
        parts.update(super().define())
        parts["sensor"] = Attach(*colors.values(), kind="connector", numbers=tuple(colors))
        return parts


@dataclass(kw_only=True)
class Extension(PremadeCable):
    """A double-ended cordset, such as an extension or a whip, between a sensor and its cordset.

    Its face `sensor` takes the sensor's connector, and its face `cord`
    plugs into the next piece: another extension, or a `Cordset`. Each
    pin passes through by number. You mount the pieces as a stack, from the
    sensor outward: `Prox18("LS2").mount([M12Ext(), M12Cord()])`. The
    extension takes the sensor's tag, and the BOM lists it on a line of its
    own. A part class names its connector on its class line, as a cordset
    does.
    """

    connector: Connector = REQUIRED

    def define(self) -> dict[str, Decl]:
        connector: Connector = self.option("connector")
        numbers = tuple(connector.pins)
        # The pins come first, so a subclass that restates one keeps the order of the pins.
        parts: dict[str, Decl] = {f"pin_{n}": Pin(n) for n in numbers}
        parts.update(super().define())
        parts["sensor"] = Attach(*numbers, kind="connector", numbers=numbers)
        parts["cord"] = Attach(*numbers, kind="connector", plug=True, numbers=numbers)
        return parts


@dataclass(kw_only=True)
class BreakoutCable(PremadeCable):
    """A pre-made cable from a PLC card's connector to a feed-through module, such as a ZIPLink cable.

    A part class states its pins and two faces: one that takes the card's
    connector, and a plug that goes into the module's face. You mount it
    between the module and the card, and it takes the module's tag. A
    wire to a pin of the card then lands on the module terminal under it.
    """


@dataclass(kw_only=True)
class FieldBox(PremadeCable):
    """A field box with its home run molded on, and a port for each sensor.

    A part class names the connector of its ports on its class line, and
    states each core of the cable as a pin named by its color. Each port is
    a face of the kind "connector" that lists the core under each pin, by
    pin number. The ports of a box share the cores for 24 V and 0 V:

        class Box4(FieldBox, connector=M12_4):
            part = "BOX-4"
            BN, BU, WH, GN = Pin("BN", wires=1), Pin("BU", wires=1), Pin("WH"), Pin("GN")
            port1 = Attach("BN", "BU", "WH", kind="connector", numbers=["1", "3", "4"])
            port2 = Attach("BN", "BU", "GN", kind="connector", numbers=["1", "3", "4"])

    You mount each sensor into its port: `Box4("BOX1").mount(port1=PX1,
    port2=PX2)`. A row that names a sensor's pin lands its wire on the core
    under it, so the sensors on the BN core share one wire to the panel.
    A core keeps its own color, as the core of a `Cable` does. An `Earth`
    or a `Shield` pin whose name is no color is a screw of the box, such as
    `Earth("FE")`. So is any other pin whose name is no color and that no
    port lists. A screw needs a wire or a `.spare()`, as the pin of any
    device does. If a core has such a name, the class states its color or
    its marking: `leads = {"4": "GRY"}`. A declaration can state it too, with
    `leads=`.
    A box whose home run plugs into it, or whose cable lands on
    screw terminals, is a `Strip` with a face for each port instead.
    """

    boxed = True
    connector: Connector = REQUIRED


@dataclass(kw_only=True)
class Sensor2W(Device):
    """A 2-wire switched sensor with its leads on BN and BU (PX1).

    The sensor switches the current that its load draws, and takes its own
    power from the same two leads, so it is wired like a limit switch.
    `contacts` is "NO" or "NC", and a row writes `PX1.nc` for an NC sensor.
    `volts=` is the voltage that it runs on. The page cited above `Sensor`
    gives BN and BU for a 2-wire DC sensor only. A part whose leads have
    other colors, such as an AC sensor, maps them in `labels`.
    """

    pigtail = True
    takes = {"volts": ("volts", "contact")}
    contacts: Literal["NO", "NC"] = "NO"

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        pole = ("BN", "BU")
        no, nc = (pole, ()) if self.option("contacts") == "NO" else ((), pole)
        parts["contact"] = Contact(no=no, nc=nc, symbol="prox", solid_state=True)
        return parts


@dataclass(kw_only=True)
class LoopTransmitter(Device):
    """A 2-wire 4-20 mA transmitter that its loop powers, on + and - (PT1).

    A row runs through it to an analog input: `with power(DC_24V): with
    wire(PT1): sense(AI1.ch[1])`. The labels follow common maker practice.
    No source in the repo confirms them yet, so they are marked
    unconfirmed. `signal=` is the range that it puts out of -, "4..20ma"
    unless the declaration writes another. The `signal-mismatch` check
    compares it with the input that the row reaches.
    """

    takes = {"volts": ("volts", "loop"), "signal": ("signal", "loop")}
    signal: str | None = "4..20ma"
    loop = Through(Supply("+"), "-", symbol="path", confirmed=False)


@dataclass(kw_only=True)
class Transmitter(Device):
    """A 3-wire analog transmitter, powered on + and 0V, with its output on OUT (PT2).

    Its output is a Source, so a row starts at it: `with power(PT2.out):
    sense(AI1.ch[2])`. A 4-wire part restates `out` and `power` in its
    class. The labels follow common maker practice. No source in the repo
    confirms them yet, so they are marked unconfirmed. `signal=` is the
    range that it puts out, such as "0..10vdc". A part that you can set to
    either range narrows it on its class line: `class PT(Transmitter,
    signal=("4..20ma", "0..10vdc"))`.
    """

    takes = {
        "ma": ("draw", "power"),
        "volts": ("volts", "power"),
        "signal": ("signal", "out"),
    }
    signal: str | None = None
    power = Load(Supply("+"), Return("0V"), symbol="box", default=True, confirmed=False)
    out = Source("OUT", confirmed=False)


# AutomationDirect DURApulse GS20 Quick-Start Guide, Rev E, p. 1, "GS20 Control Terminal Wiring",
# read 2026-12-27. A 5 kOhm potentiometer has 3 on +10V, 1 on ACM and its wiper 2 on AI1.
# https://cdn.automationdirect.com/static/manuals/gs20m/inserts/gs20quick.pdf
@dataclass(kw_only=True)
class Potentiometer(Device):
    """A potentiometer that sets an analog input, with its ends on 3 and 1 and its wiper on 2 (POT1).

    Its ends are a load across the supply of the input, and a row starts at
    the wiper:

        with power(VFD1.v10, ret=VFD1.acm): load(POT1)
        with power(POT1.wiper): sense(VFD1.ai1)

    3 is the end on the plus of the supply, and 1 the end on its common.
    `signal=` is the range that the wiper puts out, such as "0..10vdc". The
    `signal-mismatch` check compares it with the input that the row reaches.
    `ma=` is the current from end to end.

    A rheostat uses one end and the wiper, and the wiper is tied to the other
    end. Return the row to the wiper, and start the row of the load there:

        with power(P, ret=POT1.wiper): load(POT1)
        with power(POT1.wiper, ret=N): load(PL1)

    The first row puts a wire from 2 to 1. The build does not add the current
    of PL1 to a fuse in front of POT1, so state it as the `ma=` of POT1. When
    1 is on the common of the supply, a wire from the wiper to that common is
    a `two-sources` error.
    """

    takes = {"ma": ("draw", "track"), "volts": ("volts", "track"), "signal": ("signal", "wiper")}
    signal: str | None = None
    track = Transform("3", Return("1"), symbol="potentiometer", default=True, circuit="control")
    wiper = Source("2")


@dataclass(kw_only=True)
class Rtd(Device):
    """A 3-wire resistance temperature detector, on A, B and B' (RT1).

    A row starts at it: `with power(RT1): sense(AI3.ch[1])`. A 2-wire or
    4-wire part restates `element` in its class. The labels follow common
    maker practice. No source in the repo confirms them yet, so they are
    marked unconfirmed.
    """

    element = Source("A", "B", "B'", confirmed=False)


@dataclass(kw_only=True)
class CurrentTransformer(Device):
    """A current transformer that a wire passes through, with its secondary on X1-X2 (CT1).

    It goes around one line, such as the first phase of a motor:
    `wire(CB3, (CT1, ..., ...))`. The currents of all lines of a motor add up
    to about zero. `ratio=` is its primary and its secondary current, such as
    "100:5". A row starts at the secondary: `with power(CT1):
    sense(PM1.ch[1])`. To ground the secondary, a row runs from one screw to
    earth: `with power(CT1["X2"]): feed(PE)`.

    The labels X1 and X2 are those of a frequently asked question at
    Schneider Electric, FA212245. A part with other labels maps them, such
    as `labels = {"X1": "1", "X2": "2"}`.
    https://www.se.com/us/en/faqs/FA212245/
    """

    groundable = True
    takes = {"ratio": ("ratio", "line")}
    ratio: str | None = None

    line = Window()
    secondary = Source("X1", "X2", default=True)


@dataclass(kw_only=True)
class GroundFaultTransformer(CurrentTransformer):
    """A current transformer around every line of a circuit, for a ground-fault relay (GF1).

    The currents of the lines add up to zero until some of the current
    returns through ground. So all lines of the circuit pass through it, with
    the neutral when the circuit has one, and without the ground wire:
    `wire(CB3, GF1)`. The build does not check which lines do.
    """

    line = Window(all_lines=True)


@dataclass(kw_only=True)
class CurrentSwitch(Device):
    """A switch that closes when the current of the one wire through it is high enough (CS1).

    A row names the part that it means: `wire(CB3, CS1.line)` passes a wire
    through the opening, and `wire(CS1.contact)` runs through the contact.
    The NO contact is on 13-14, the standard marking of EN 50005. A part
    with other labels maps them. `amps=` is the range that it measures, such
    as `amps=(0, 50)`.
    """

    takes = {"amps": ("range", "line")}

    line = Window()
    contact = Contact(no=("13", "14"))


# AutomationDirect, "DCT Series Installation Instructions", rev. 2, PDF page 2, "Power and Output
# Wiring", read 2026-12-23: terminals 1 (+) and 2 (-) are the power supply, and 3 (-) and 4 (+)
# the output. "DCT Series Transducers combine a Hall Effect sensor and signal conditioner".
# https://cdn.automationdirect.com/static/manuals/acuampinserts/dct_installation.pdf
@dataclass(kw_only=True)
class CurrentTransducer(Device):
    """A Hall-effect sensor that puts out an analog signal for the current of the one wire through it (CT2).

    It has the terminals of an AutomationDirect DCT series transducer: the
    supply on 1 (+) and 2 (-), and the output on 4 (+) and 3 (-). A row
    passes the wire through it with `wire(F1, CT2)`, and another starts at the
    output: `with power(CT2.out): sense(AI1.ch[2])`. `amps=` is the range that
    it measures, such as `amps=(0, 50)`, and `signal=` the range that it puts
    out, such as "4..20ma".
    """

    takes = {
        "ma": ("draw", "power"),
        "volts": ("volts", "power"),
        "amps": ("range", "line"),
        "signal": ("signal", "out"),
    }
    signal: str | None = None

    line = Window()
    power = Load(Supply("1"), Return("2"), symbol="box", default=True)
    out = Source("4", "3")


@dataclass(kw_only=True)
class TempSwitch(Device):
    """A high-limit temperature switch, closed when cool.

    Its NC contact is on 11-12, the standard marking of EN 50005.
    """

    contact = Contact(nc=("11", "12"), symbol="temp_switch")


# AutomationDirect, "GCX/ECX Series 22mm Metal Pilot Devices Selection Guide", page tPIL-26
# (PDF page 2), and the plastic series on page tPIL-3 (PDF page 3), read 2026-12-17. "Typical
# Wiring" marks a contact block Normally Open on 3-4 and Normally Closed on 1-2, and the
# Indicator on x1-x2. "Terminal Markings: According to CENELEC EN 50013", and the standards
# reference is CEI EN 60947-5-1. The build prints the position digit in front.
# https://cdn.automationdirect.com/static/specs/adcpilotselection.pdf


# The letter of each color on the US symbol of a lamp, from the electrical legend of the Region
# of Peel's standard SPS-201.
_LAMP_COLORS = {"red": "R", "green": "G", "amber": "A", "yellow": "Y", "white": "W", "blue": "B"}


def _indicator() -> Load:
    """Return the lamp of a pilot light or of an illuminated button, on X1-X2."""
    # The "Typical Wiring" of tPIL-26 and tPIL-3 marks the indicator x1-x2 in small letters. Sam
    # ruled on 2026-12-17 for "a lamp part X1-X2", as the generic transformer's secondary
    # writes it.
    return Load("X1", Return("X2"), symbol="lamp")


@dataclass(kw_only=True)
class _Colored(Device):
    """What a pilot light, a pushbutton and an e-stop share: a color, and a lamp that shows it."""

    color: str | None = None

    def _part_symbols(self) -> dict[str, str]:
        color = (self.color or "").strip().lower()
        for name, letter in _LAMP_COLORS.items():
            if color in (name, letter.lower()):
                return {"lamp": f"lamp_{letter}"}
        return {"lamp": "lamp"}

    def _part_colors(self) -> dict[str, str]:
        color = (self.color or "").strip()
        return {"lamp": color} if color else {}


@dataclass(kw_only=True)
class PilotLight(_Colored):
    """A pilot light on X1 and X2 (PL1). A row lights it with `load(PL1)`.

    `color` is the color of the light, as text. The US symbol shows the
    first letter of red, green, amber, yellow, white or blue. You can also
    write the letter alone. For any other color the ring is empty. The IEC
    symbol is the same for every color, and the page prints the color under
    the description: GN for green, and RD, YE, BU or WH. Amber prints as
    AMBER. Any other color prints as you write it, in capitals, such as
    ORANGE.

    A push-to-test light is a `Pushbutton` with `lamp=True`, because it has
    contacts too.
    """

    takes = _load_keywords("lamp")
    lamp = _indicator()


@dataclass(kw_only=True)
class _Operator(_Colored):
    """What a pushbutton and an e-stop share: the color, the lamp, the contacts and the blocks.

    Each subclass declares the family `contact` with its own
    symbol. `unmounted_contacts` is the contacts that a device of the type
    has when its declaration and its class line write none and no contact
    block is mounted on it.
    """

    unmounted_contacts: ClassVar[str | None] = None
    contact_list = ContactList("contacts", family="contact")

    contacts: ContactsText | None = None
    lamp: PartOption[bool] = PartOption(False)

    contact = Each(symbol="pushbutton")
    blocks = Attach(kind="contact-block")

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Warn about a button with no contacts of its own and no contact block."""
        own = any(name.split("[")[0] == "contact" for name in view.parts)
        if own or any(block.parts_on_host for block in view.mounted):
            return []
        return [
            finding(
                "no-contacts",
                site(view.where, f"{view.tag} has no contacts", f'"{view.tag}"'),
                hint=f"write contacts= on {view.tag}, or mount a contact block on it",
                level="warning",
            )
        ]

    def define(self) -> dict[str, Decl]:
        parts = super().define() | self.contact_parts(
            type(self).unmounted_contacts, until_mounted=True
        )
        if self.option("lamp"):
            parts["lamp"] = _indicator()
        return parts


@dataclass(kw_only=True)
class Pushbutton(_Operator):
    """A pushbutton operator, with its contacts, or with contact blocks on its back (PB1).

    `contacts` lists the contacts in their physical order, such as "NO NC".
    Each is a part of the family `contact`. In a row, `PB1` is the only NO
    contact and `PB1.nc` the only NC one. With two of a kind, the row names
    one by its position, `PB1.contact[2]`, or by its numbers. The k-th
    contact is marked by its position and its function, as EN 50013 marks
    it: NO on k3-k4 and NC on k1-k2. So `contacts="NO NC"` has 13-14 and
    21-22.

    The `ContactBlock`s that you mount on it add contacts, front to back:
    `PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1030()])`. Each block
    joins the family `contact` after the button's own contacts, in the
    order of the stack, and prints its position in front of its pins. So
    this stack has 13-14 and 21-22. Each block takes the operator's tag
    and has a line of its own on the BOM. A button with no contacts and no
    block has nothing to draw, and the build warns (`no-contacts`). The
    operator has one column of blocks.

    `color` is the color of the button, as text. `lamp=True` makes it an
    illuminated button: the part `lamp` is a lamp on X1-X2, which a row
    loads with `load(PB1.lamp)`. The lamp draws the symbol of a `PilotLight`
    of the button's color.
    """


@dataclass(kw_only=True)
class MaintainedPushbutton(Pushbutton):
    """A pushbutton that stays where you push it, until you push it again (PB1).

    It has what a `Pushbutton` has, and a symbol of its own. The page draws
    it before the push. The contact blocks mounted on it draw the same
    symbol.
    """

    contact = Each(symbol="maintained_pushbutton")


@dataclass(kw_only=True)
class EStop(_Operator):
    """An emergency stop: a mushroom head that stays pressed until it is pulled or turned (ES1).

    It has what a `Pushbutton` has, and it draws the mushroom. When neither
    the declaration nor a class line writes `contacts`, it has one NC
    contact on 11-12 until a contact block is mounted on it. So
    `EStop("ES1").mount(ECX1030())` has only the block's contact, on 11-12.
    A row writes `ES1.nc` for its only NC contact. With `contacts="NC NC"`,
    rows write `ES1.contact[1].nc` and `ES1.contact[2].nc`. Contact blocks
    mounted on it draw the mushroom too.
    """

    estop = True
    unmounted_contacts: ClassVar[str | None] = "NC"

    contact = Each(symbol="mushroom")


@dataclass(kw_only=True)
class Selector(Device):
    """A selector switch with two or three positions (SS1).

    `positions` lists the positions from left to right, and `contacts` lists
    each contact by the position that closes it:
    `hoa = Selector("SS1", "Pump", positions="HAND OFF AUTO", contacts="HAND AUTO")`.
    A row names a contact by that word, such as `hoa.hand`, and the page
    prints the word under the contact. A contact that closes in two
    positions has both words, in the order of `positions` and joined with an
    underscore: `contacts="HAND_AUTO"` is `hoa.hand_auto`, and the page
    prints HAND AUTO.

    Each contact also has a side that is closed in every other position, and
    its name lists those: `hoa.off_auto` is the other side of `hoa.hand`. The
    k-th contact is marked as a pushbutton's is, so `hoa.hand` is 13-14 and
    `hoa.off_auto` is 11-12. When the maker prints other numbers, write a
    dict from the two numbers of each contact to the position that closes it:
    `contacts={"13..14": "HAND", "21..22": "OFF_AUTO"}`. Such a contact has no
    other side.

    `contacts="HAND HAND"` lists two contacts that close in HAND. A row names
    one by its place in the list, `hoa.hand[2]`, or by its numbers,
    `hoa.hand["23..24"]`. When one contact of the list and the other side of
    another one have the same name, the plain name is the one of the list.

    `spring` lists the positions that the lever springs back from, such as
    `spring="HAND"`. The page prints them beside the tag. Without it, the
    switch stays where it is put.

    A position of two words goes in a list, `positions=["LOW SPEED", "OFF",
    "HIGH SPEED"]`, and a row writes `low_speed` for it.

    The page draws a switch of three positions in the middle one, and a
    switch of two in the first that does not spring back. The drawn position
    never changes which contact a row names.
    """

    word_lists = {"positions": "HAND OFF AUTO", "contacts": "HAND AUTO", "spring": "HAND"}

    positions: WordsText = REQUIRED
    contacts: WordsText = REQUIRED
    spring: WordsText | None = None

    def define(self) -> dict[str, Decl]:
        words = [self.option(name) for name in ("positions", "contacts", "spring")]
        # The contacts come first, so a subclass that restates a pin keeps the order of the pins.
        return contacts_of(type(self), *words) | super().define()


@dataclass(kw_only=True)
class ContactBlock(Device):
    """A contact block for the back of a pushbutton, with the contacts that `contacts=` lists.

    Each declaration or part class states them, such as "NO". A block with
    one contact marks only the function digit: NO on 3-4 and NC on 1-2.
    On its operator, each contact prints its position in front, so the second
    contact of a stack prints 23-24. Numbers in a dict print as they are
    written. Mount the block with no tag,
    `PB1.mount(ECX1040())`, and it takes the operator's tag. Rows name its
    contact on the operator, as `PB1` or `PB1.contact[2]`. A block takes
    another block on its back, so a list mounts a stack:
    `PB1.mount([ECX1040(), ECX1030()])`. The contact draws the symbol that
    the operator's family `contact` names, such as the mushroom on an
    e-stop.

    A part class fixes `contacts` on its class line:
    `class ECX1040(ContactBlock, contacts="NO")`.
    """

    parts_on_host = True
    positioned = True
    contact_list = ContactList("contacts", family="contact")
    contacts: ContactsText = REQUIRED

    plug = Attach(kind="contact-block", plug=True)
    back = Attach(kind="contact-block")

    def define(self) -> dict[str, Decl]:
        return self.contact_parts() | super().define()


@dataclass(kw_only=True)
class SolenoidValve(Device):
    """A solenoid valve, for air, water or oil (SV1). A row opens it with `load(SV1)`.

    `volts=` is the voltage of its coil, and `watts=`, `va=` or `ma=` is
    what the coil draws: `SolenoidValve("SV1", "Fill", volts="24vdc",
    watts=4)`. The coil is on 1 and 2. A valve with other labels maps them,
    such as `labels = {"1": "A1", "2": "A2"}`.
    """

    takes = _load_keywords("coil")
    coil = Load("1", Return("2"), symbol="valve")


@dataclass(kw_only=True)
class GasValve(SolenoidValve):
    """A solenoid valve for a fuel gas (SV1). It is a `SolenoidValve` under a name of its own."""


@dataclass(kw_only=True)
class HeatingElement(Device):
    """A heating element, on 1 and 2 (HTR1). A row heats it with `load(HTR1)`.

    `volts=` is the voltage that it is made for. Write `watts=`, `va=` or
    `amps=` for what it draws. An element is resistive, so its watts give a
    current on AC too.

    A row brings an element its two lines: `with power(L1, L2): load(HTR1)`.
    When only one line goes through a contact, the other one can stand in
    `ret=`: `with power(L1, ret=L2), wire(TS1): load(HTR1)`. Three elements
    in delta are three devices, with a row for each: L1 to L2, L2 to L3 and
    L3 to L1. No source in the repo shows the labels 1 and 2, so they are
    marked unconfirmed.
    """

    resistive = True
    takes = _load_keywords("element") | {"amps": ("draw", "element")}
    element = Load(
        "1", Return("2"), symbol="heating_element", default=True, confirmed=False, circuit="power"
    )


@dataclass(kw_only=True)
class Thermocouple(Device):
    """A thermocouple, with its two legs named + and - by their polarity.

    The labels follow common maker practice. No source in the repo confirms
    them yet, so they are marked unconfirmed.
    """

    type: str | None = None

    junction = Source("+", "-", symbol="thermocouple", confirmed=False)


@dataclass(kw_only=True)
class HMI(Device):
    """An operator panel: DC power on + and -, functional earth on FG, and an Ethernet port.

    No standard marks an HMI's terminals, and each maker prints its own
    labels. So every label here is unconfirmed, and a part class lists the
    labels from its sheet in `labels`. The type states no faces, so
    the figure draws every terminal down one face.
    """

    drawn_as = "block"
    takes = _load_keywords("power")
    power = Load("+", Return("-"), symbol="hmi", default=True, confirmed=False)
    earth = Earth("FG", confirmed=False)
    ethernet = Port("ETH", confirmed=False)


@dataclass(kw_only=True)
class Horn(Device):
    """An alarm horn (AS1)."""

    takes = _load_keywords("horn")
    horn = Load("A1", Return("A2"), symbol="horn")


@dataclass(kw_only=True)
class RelayModule(Device):
    """A base for four plug-in relays, with the screws of an RS4N-DE (R5-8).

    The base has screws and four relay sockets, `socket1` to `socket4`, and
    no parts of its own. A relay plugs into each socket by a face of kind
    "card-relay" with four pins: the two ends of its coil, then the two
    sides of its contact. The part class `RS4N_DE` in
    `ferrule.hardware.automationdirect` mounts its four relays itself. For
    another fill, mount relays in order, `K1.mount(R1, R2, R3, R4)`, or
    write a part class of your own.

    Socket n takes the coil on terminals 4+n and n, and the contact on
    12+n and 8+n. Rows name a relay's parts on the base, by the relay's
    own names. With several relays, each name takes an index, such as
    `K1.coil[1]`. The wire list prints the screws, such as `K1:5`. The
    supplied jumpers link
    terminals 1 to 4 and 13 to 16.

    `relays="R5..R8"` gives each relay a name of its own, and
    `R5, R6, R7, R8 = module.relays` reads them (`ferrule.relays`).

    The sockets are from AutomationDirect, "RS Series Electromechanical Card
    Relays", page 2 (tREL-13), the internal wiring of the RS4N-DE: coil 5-1
    moves the NO contact 9-13, 6-2 moves 10-14, 7-3 moves 11-15 and 8-4
    moves 12-16. https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
    """

    relays: RelayOption = RelayOption(None)

    drawn_as = "block"
    links = (("1", "2", "3", "4"), ("13", "14", "15", "16"))
    terminals = (
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "13",
        "10",
        "14",
        "11",
        "15",
        "12",
        "16",
    )
    # The faces are from AutomationDirect, "RS Series Electromechanical Card Relays", page 2
    # (tREL-13), the internal wiring of the RS4N-DE: the IN edge holds 1 to 8 and the OUT edge
    # holds 9 to 16. https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
    west = "1 2 3 4 5 6 7 8"
    east = "9 13 10 14 11 15 12 16"

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        for n in range(1, 17):
            parts[f"t{n}"] = Pin(str(n))
        for n in range(1, 5):
            # The screws of the base have numbers of their own. Two of them, 13 and 14, are
            # also pins of each relay, so the face says which pin each screw takes.
            parts[f"socket{n}"] = Attach(
                str(4 + n),
                str(n),
                str(12 + n),
                str(8 + n),
                kind="card-relay",
                numbers=("A1", "A2", "13", "14"),
            )
        return parts
