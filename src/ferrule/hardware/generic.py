"""Generic device types: a breaker, a contactor, an overload and the like.

A type lives here when many makers build the device that it describes.
`RelayModule` has the pins of the RS4N-DE. Its part class `RS4N_DE` is in
`automationdirect`.

The contacts of `ControlRelay`, `LimitSwitch` and `TempSwitch` use the
standard markings of EN 50005 (decisions #213). The first digit is the
contact's position on the device, counted from 1. The second digit is its
function: 3-4 for a NO contact and 1-2 for an NC contact. So a first NO
contact is 13-14, and a first NC contact is 11-12. A coil is A1-A2.

The poles of `Breaker` are 1-2, 3-4 and 5-6, and `Fuse` is 1-2 (decisions
#214). The main poles of `Overload` and `Contactor` are 1L1-2T1, 3L2-4T2
and 5L3-6T3.

A drawing whose parts print other labels declares a stand-in class, a
subclass that maps the type's pins to the printed labels in `labels`, such
as `labels = {"13": "1", "14": "2"}` on a limit switch.
"""

# The table "Terminal Markings According to IEC/EN 60947" in AutomationDirect's
# WEG CWB catalog, page tMRC-193, shows the rule. It marks the coil A1-A2, the
# built-in NO contact 13-14 and the built-in NC contact 21-22, and the four NC
# contacts of the BFB-04 block 51-52 to 81-82.
# https://cdn.automationdirect.com/static/specs/wegcwbseriescontactors.pdf

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ferrule import (
    Attach,
    Contact,
    Decl,
    Device,
    DeviceView,
    Each,
    Earth,
    Finding,
    Host,
    Jumper,
    Load,
    PartOption,
    Pin,
    Port,
    Return,
    Source,
    Supply,
    Through,
    Transform,
    check_interlock,
    finding,
    site,
    tolerance_of,
)

__all__ = [
    "HMI",
    "AuxBlock",
    "Breaker",
    "Contactor",
    "ControlRelay",
    "Fuse",
    "GasValve",
    "Horn",
    "IgnitionControl",
    "LimitSwitch",
    "MechInterlock",
    "Motor",
    "Overload",
    "PlcModule",
    "PowerSupply",
    "Prox3W",
    "RelayModule",
    "TempSwitch",
    "Thermocouple",
    "Transformer",
]

_THREE_POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))
_POLES = (("1", "2"), ("3", "4"), ("5", "6"))
_TAPS = ("240v-7", "480v-3", "H1", "X1-1", "2", "24v-3", "115v-4")


def _load_keywords(part: str) -> dict[str, tuple[Literal["draw", "volts"], str]]:
    """Return the `takes` of a plain load: what *part* draws, and its voltage."""
    return {k: ("draw", part) for k in ("watts", "va", "ma")} | {"volts": ("volts", part)}


@dataclass(kw_only=True)
class Breaker(Device):
    """A circuit breaker of one to three poles, on 1-2, 3-4 and 5-6 (CB1).

    Each pole runs from its odd screw to its even one. Sam chose these
    labels for the generic breaker and fuse (decisions #214). No sheet in
    the repo confirms them yet, so they are marked unconfirmed.
    """

    takes = {"amps": ("rating", "poles")}
    poles: PartOption[Literal[1, 2, 3]] = PartOption()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        poles: int = self.option("poles")
        parts["poles"] = Through(*_POLES[:poles], symbol="breaker", confirmed=False, protects=True)
        return parts


@dataclass(kw_only=True)
class Fuse(Device):
    """A fuse in its holder, from 1 to 2 (FU1).

    The labels are those of a breaker's first pole, and they are marked
    unconfirmed for the same reason (decisions #214).
    """

    takes = {"amps": ("rating", "path")}
    path = Through(*_POLES[0], symbol="fuse", protects=True, confirmed=False)


@dataclass(kw_only=True)
class PowerSupply(Device):
    """A DC power supply with a three-phase input (PWS1).

    The PDF draws no earth terminal. tumbler.py pins Earth to PE, so the type
    has one, with an unconfirmed label.

    `volts_in` is the input voltage, such as "480vac". `volts_out` is the
    voltage between + and -, such as "24vdc". `amps=` is the most current
    that the outputs supply.
    """

    drawn_as = "block"
    takes = {
        "amps": ("rating", "pos", "neg"),
        "volts_in": ("volts", "input"),
        "volts_out": ("volts", "pos", "neg"),
    }
    volts_in: str | None = None
    volts_out: str | None = None
    # A stand-in. No spec sheet in this repo shows the faces of a supply, so the figure puts
    # the input on its left and the outputs on its right.
    west = "L1 L2 L3"
    east = "+ - PE"

    input = Transform("L1", "L2", "L3", symbol="power_supply", default=True)
    pos = Source("+")
    neg = Source("-", minus=True)
    earth = Earth("PE", confirmed=False)


@dataclass(kw_only=True)
class Transformer(Device):
    """A multi-tap control transformer (T1).

    `primary` and `secondary` pick the taps. The PDF shows 480 V across 480v-3
    and H1, and 24 V across X1-1 and 24v-3. The 240 V and 115 V taps are read
    from the tap labels, and no drawing shows them in use. Taps that the
    declared voltages don't use are spare.

    `primary` and `secondary` are voltages, such as "480vac". A value that
    is not a voltage, or a voltage that no tap fits, is an `option-value`
    error. `secondary` is the voltage between x1 and x2. `va=` is how many
    volt-amps the transformer can give, so it is a rating of x1 and x2.
    """

    terminals = _TAPS
    takes = {
        "va": ("rating", "x1", "x2"),
        "primary": ("volts", "primary"),
        "secondary": ("volts", "x1", "x2"),
    }
    primary: str
    secondary: str

    def define(self) -> dict[str, Decl]:
        high = self.option_tap("primary", {240: "240v-7", 480: "480v-3"})
        low = self.option_tap("secondary", {24: "24v-3", 115: "115v-4"})
        used = {"H1", "X1-1", high, low}
        parts = super().define()
        parts |= {t: Pin(t, spare=True) for t in _TAPS if t not in used}
        parts["primary"] = Transform(
            high, "H1", symbol="transformer", default=True, confirmed=high == "480v-3"
        )
        parts["x1"] = Source("X1-1")
        parts["x2"] = Source(low, confirmed=low == "24v-3")
        return parts


@dataclass(kw_only=True)
class Overload(Device):
    """A motor overload relay that plugs onto its contactor's load side (OL1, OL2).

    The trip contact is NC on 95-96 and NO on 97-98, from the Tumbler README.
    The PDF draws it as NC on 97-98, which is wrong. The trip contact guards
    the host's coil, so its NC side must be in series with that coil.

    When the host sets `single_phase=True`, a jumper runs from 4T2 to the
    host's 5L3. Line 2 then passes through pole 2 and pole 3 in series, so
    all three heaters carry current (design.md section 4).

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
    trip = Contact(nc=("95", "96"), no=("97", "98"), symbol="overload_contact", guards="host:coil")
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
    single_phase = Jumper("4T2", "host:5L3", when="single_phase")


@dataclass(kw_only=True)
class Contactor(Device):
    """A three-pole contactor with an optional auxiliary contact (C1, C2).

    `aux="NO"` adds a built-in NO aux contact on 13-14, and `aux="NC"` adds a
    built-in NC aux contact on 21-22. WEG's CWB catalog gives these labels to
    the built-in aux in its table of IEC/EN 60947 terminal markings. An aux
    block on the front of a contactor has other labels. `AuxBlock` declares
    one on 53-54 and 61-62. `single_phase=True` says a single-phase motor runs
    through all three poles. The fitted overload's type declares the jumper
    that this adds.

    An overload plugs onto the load side, a motor protector links onto the
    line side, and a coil suppressor fits across A1 and A2. A mechanical
    interlock clips into the side socket, and an `AuxBlock` clips into the
    front socket. Neither socket has pins.

    Write `va=`, `watts=` or `ma=` for the power that the coil draws. The
    coil may run 15 % below or 10 % above `volts=`. That number is in the
    "contactor-coil" row of the tolerances data file, with its source.
    Write `hp=` for the horsepower that the poles are rated to switch at the
    voltage of the motor that they switch.

    The coil moves the poles and the aux contact.
    """

    contactor = True
    moves = {"coil": ("poles", "aux")}
    takes = _load_keywords("coil") | {"hp": ("rating", "poles")}
    aux: PartOption[Literal["NO", "NC"] | None] = PartOption(None)
    single_phase: bool = False

    coil = Load(
        "A1", Return("A2"), symbol="coil", default=True, tolerance=tolerance_of("contactor-coil")
    )
    poles = Through(*_THREE_POLES, symbol="power_contact", default=True)
    line = Attach("1L1", "3L2", "5L3", kind="iec-3p-line")
    load = Attach("2T1", "4T2", "6T3", kind="iec-3p-load")
    face = Attach("A1", "A2", kind="coil")
    side = Attach(kind="mech-interlock")
    front = Attach(kind="aux-front")

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report `single_phase=True` when no fitted device adds a jumper for it."""
        if not view.options.get("single_phase"):
            return []
        if any(j.when == "single_phase" for j in view.jumpers):
            return []
        return [
            finding(
                "single-phase",
                site(
                    view.where,
                    "no three-pole overload is fitted to take the jumper",
                    "single_phase=",
                ),
                hint="fit its overload with fitted=[...], or remove single_phase=True",
            )
        ]

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        # The table "Terminal Markings According to IEC/EN 60947" in
        # AutomationDirect's WEG CWB catalog, page tMRC-193, marks the built-in
        # aux of a CWB..-11 contactor NO 13-14 and NC 21-22.
        # https://cdn.automationdirect.com/static/specs/wegcwbseriescontactors.pdf
        aux = self.option("aux")
        if aux == "NO":
            parts["aux"] = Contact(no=("13", "14"))
        elif aux == "NC":
            parts["aux"] = Contact(nc=("21", "22"))
        return parts


@dataclass(kw_only=True)
class AuxBlock(Device):
    """An aux contact block with one NO and one NC contact, on a contactor's front (C1, C2).

    You list it in the contactor's `fitted=[...]`. Rows name its contact on
    the contactor: `C1.aux` is the NO side and `~C1.aux` is the NC side.
    When the contactor has a built-in aux as well, the built-in one is
    `C1.aux[1]` and the block's is `C1.aux[2]`. The wire list shows the
    block's pins under the contactor's tag, such as `C1:53`.

    The NO side runs from 54 to 53, in the order that the Tumbler PDF draws
    it. The NC side runs from 61 to 62.
    """

    # Fuji's SC-NEXT catalog 62C1-E-0307 (Ed10, 2024-11), page 80, "Contact
    # arrangement", marks the 1NO1NC front block SZ3A11 NO 53-54 and NC 61-62.
    # WEG's BFB-11 has the same labels (AutomationDirect's CWB catalog, tMRC-193).
    # https://americas.fujielectric.com/wp-content/uploads/2025/08/SC-Next-62C1-E-0307.pdf

    parts_on_host = True
    aux = Contact(no=("54", "53"), nc=("61", "62"))
    plug = Attach(kind="aux-front", plug=True)


@dataclass(kw_only=True)
class MechInterlock(Device):
    """A mechanical interlock that clips between two contactors and stops them closing together.

    It has no pins. You list it in the `fitted=` of both contactors, and each
    contactor takes one of its plugs. Its rule warns when the coil circuit of
    either contactor has no NC contact of the other in series.

    A plug fits a socket of kind "mech-interlock". `Contactor` declares
    one. For a maker's series, subclass this type and declare both plugs
    with the series' kind.
    """

    left = Attach(kind="mech-interlock", plug=True)
    right = Attach(kind="mech-interlock", plug=True)

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        """Report a contactor whose coil circuit has no NC contact of the other contactor."""
        return check_interlock(view)


@dataclass(kw_only=True)
class ControlRelay(Device):
    """A relay with a coil on A1-A2 and one NO contact on 13-14.

    The labels are the standard markings of EN 50005 (decisions #213).
    """

    moves = {"coil": ("contact",)}
    takes = _load_keywords("coil")
    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    contact = Contact(no=("13", "14"), default=True)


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

    - A digital input is `Input("X1")`, in a `Group` with its common.
    - A digital output is `Through(common, "Y1")`, in a `Group` with its
      common. A transistor output adds `Reference(common, other)`, where
      *other* is the other side of the output's supply. A relay output
      writes `symmetric=True` and no `Reference`.
    - An analog or thermocouple input is `Input("CH1+", "CH1-")`.
    - A CPU takes its own supply through a `Load` named `logic`. A module
      that takes its power through the CPU's bus writes
      `logic = Bus("cpu", "logic")`, and its declaration names the CPU with
      `cpu=`. A CPU takes no `cpu=`.

    `ferrule.hardware.automationdirect` holds example part classes.
    """

    drawn_as = "block"
    cpu: Device | None = Host()


@dataclass(kw_only=True)
class Motor(Device):
    """A three-phase motor, with an optional speed switch (MTR1, MTR2).

    `hp=` is the motor's size, and `fla=` is its full-load current in amps.
    The windings may run 10 % below or above `volts=`. That number is in
    the "motor" row of the tolerances data file, with its source.
    The speed switch closes when the motor turns, so the windings move it.
    """

    moves = {"windings": ("speed",)}
    takes = {
        "hp": ("size", "windings"),
        "fla": ("draw", "windings"),
        "volts": ("volts", "windings"),
    }
    speed_switch: Literal["NO"] | None = None

    windings = Load("U", "V", "W", symbol="motor", default=True, tolerance=tolerance_of("motor"))
    earth = Earth("E")

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        if self.speed_switch == "NO":
            parts["speed"] = Contact(no=("1", "2"), symbol="speed_switch")
        return parts


@dataclass(kw_only=True)
class LimitSwitch(Device):
    """A limit switch with one NO contact on 13-14, the standard marking of EN 50005."""

    contact = Contact(no=("13", "14"), symbol="limit_switch")


@dataclass(kw_only=True)
class Prox3W(Device):
    """A 3-wire DC proximity sensor. Lead colours from design.md section 4.

    The PDF draws LS4 as a two-wire switch on 1 and 2, which is wrong.
    `ma=` is the current that the sensor draws for its own power.
    """

    takes = {"ma": ("draw", "path"), "volts": ("volts", "path")}
    path = Through(Supply("BN"), "BK", symbol="prox")
    ret = Return("BU")


@dataclass(kw_only=True)
class TempSwitch(Device):
    """A high-limit temperature switch, closed when cool.

    Its NC contact is on 11-12, the standard marking of EN 50005.
    """

    contact = Contact(nc=("11", "12"), symbol="temp_switch")


@dataclass(kw_only=True)
class GasValve(Device):
    """A gas solenoid valve (SV1)."""

    takes = _load_keywords("coil")
    coil = Load("1", Return("2"), symbol="valve")


@dataclass(kw_only=True)
class Thermocouple(Device):
    """A thermocouple, with its two legs named + and - by their polarity.

    The labels follow common maker practice. No source in the repo confirms
    them yet, so they are marked unconfirmed (decisions #213).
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
    """A four-relay interface module, with the pins of an RS4N-DE (R5-8).

    The part class `RS4N_DE` in `ferrule.hardware.automationdirect` names
    the part.

    Coil n lands on terminal 4+n, with its common on terminal n. Channel n is
    a NO contact between 12+n and 8+n. No terminal is marked as the common, so
    the declaration says which side is fed. The supplied jumpers link
    terminals 1 to 4 and 13 to 16.

    Coil n moves channel n: coil 5-1 moves the NO contact 9-13, 6-2 moves
    10-14, 7-3 moves 11-15 and 8-4 moves 12-16. Source: AutomationDirect,
    "RS Series Electromechanical Card Relays", page 2 (tREL-13), the
    internal wiring of the RS4N-DE,
    https://cdn.automationdirect.com/static/specs/emcardrelays.pdf.

    `volts=` is the voltage of all four coils, and `tolerance=` describes
    the same coils. A part class states the coil voltage as `volts = "24vdc"`
    in its body, and each coil's draw on the coil's `Load`, as `RS4N_DE` does.
    """

    drawn_as = "block"
    takes = {"volts": ("volts", "coil[1]", "coil[2]", "coil[3]", "coil[4]")}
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

    moves = {f"coil[{n}]": (f"ch[{n}]",) for n in range(1, 5)}
    coil = Each()
    ch = Each()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        for n in range(1, 5):
            parts[f"coil[{n}]"] = Load(str(4 + n), Return(str(n)), symbol="relay_coil")
        for n in range(1, 5):
            parts[f"ch[{n}]"] = Contact(no=(str(12 + n), str(8 + n)), symmetric=True)
        return parts
