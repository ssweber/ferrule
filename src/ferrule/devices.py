"""Device types for the devices in the Tumbler package.

Terminals are listed in the order the Tumbler PDF draws them, unless a
comment names another source. A label that the PDF, `examples/tumbler/tumbler.py`,
its README and the design documents don't show is marked `confirmed=False`.
Someone must check each one against a datasheet before anything is built from it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from ferrule.device import Device, Each, PartOption
from ferrule.findings import Finding, finding, site
from ferrule.parts import (
    Attach,
    Contact,
    Decl,
    Earth,
    Input,
    Joins,
    Jumper,
    Load,
    Pin,
    Port,
    Return,
    Source,
    Supply,
    Through,
    Transform,
)

if TYPE_CHECKING:
    from ferrule.view import DeviceView

_THREE_POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))
_TAPS = ("240v-7", "480v-3", "H1", "X1-1", "2", "24v-3", "115v-4")


@dataclass(kw_only=True)
class Breaker(Device):
    """A circuit breaker. The PDF shows the three-pole labels (CB1)."""

    poles: PartOption[Literal[1, 2, 3]] = PartOption()

    def define(self) -> dict[str, Decl]:
        poles: int = self.option("poles")
        # Labels for one or two poles follow the three-pole pattern. No drawing shows them.
        return {"poles": Through(*_THREE_POLES[:poles], symbol="breaker", confirmed=poles == 3)}


@dataclass(kw_only=True)
class Fuse(Device):
    """A fuse in its holder (FU1)."""

    path = Through("1L1", "2T1", symbol="fuse")


@dataclass(kw_only=True)
class PowerSupply(Device):
    """A DC power supply with a three-phase input (PWS1).

    The PDF draws no earth terminal. tumbler.py pins Earth to PE, so the type
    has one, with an unconfirmed label.
    """

    drawn_as = "block"
    volts_in: float | None = None
    volts_out: float | None = None

    input = Transform("L1", "L2", "L3", symbol="power_supply", default=True)
    pos = Source("+")
    neg = Source("-")
    earth = Earth("PE", confirmed=False)


@dataclass(kw_only=True)
class Transformer(Device):
    """A multi-tap control transformer (T1).

    `primary` and `secondary` pick the taps. The PDF shows 480 V across 480v-3
    and H1, and 24 V across X1-1 and 24v-3. The 240 V and 115 V taps are read
    from the tap labels, and no drawing shows them in use. Taps that the
    declared voltages don't use are spare.
    """

    terminals = _TAPS
    primary: Literal[240, 480]
    secondary: Literal[24, 115]

    def define(self) -> dict[str, Decl]:
        high = "480v-3" if self.primary == 480 else "240v-7"
        low = "24v-3" if self.secondary == 24 else "115v-4"
        used = {"H1", "X1-1", high, low}
        spares = {t: Pin(t, spare=True) for t in _TAPS if t not in used}
        return {
            **spares,
            "primary": Transform(
                high, "H1", symbol="transformer", default=True, confirmed=self.primary == 480
            ),
            "x1": Source("X1-1"),
            "x2": Source(low, confirmed=self.secondary == 24),
        }


@dataclass(kw_only=True)
class Overload(Device):
    """A motor overload relay that plugs onto its contactor's load side (OL1, OL2).

    The trip contact is NC on 95-96 and NO on 97-98, from the Tumbler README.
    The PDF draws it as NC on 97-98, which is wrong. The trip contact guards
    the host's coil, so its NC side must be in series with that coil.

    When the host sets `single_phase=True`, a jumper runs from 4T2 to the
    host's 5L3. Line 2 then passes through pole 2 and pole 3 in series, so
    all three heaters carry current (design.md section 4).
    """

    terminals = ("1L1", "2T1", "3L2", "4T2", "5L3", "6T3", "95", "96", "97", "98")
    poles = Through(*_THREE_POLES, symbol="overload", default=True)
    trip = Contact(nc=("95", "96"), no=("97", "98"), symbol="overload_contact", guards="host:coil")
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load")
    single_phase = Jumper("4T2", "host:5L3", when="single_phase")


@dataclass(kw_only=True)
class Contactor(Device):
    """A three-pole contactor with an optional auxiliary contact (C1, C2).

    `aux="NO"` adds the aux contact the PDF shows, 54 to 53. The labels of an
    NC aux are unconfirmed. `single_phase=True` says a single-phase motor runs
    through all three poles. The fitted overload's type declares the jumper
    that this adds.

    An overload plugs onto the load side, a motor protector links onto the
    line side, and a coil suppressor fits across A1 and A2.
    """

    aux: PartOption[Literal["NO", "NC"] | None] = PartOption(None)
    single_phase: bool = False

    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    poles = Through(*_THREE_POLES, symbol="power_contact", default=True)
    line = Attach("1L1", "3L2", "5L3", kind="iec-3p-line")
    load = Attach("2T1", "4T2", "6T3", kind="iec-3p-load")
    face = Attach("A1", "A2", kind="coil")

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
        aux = self.option("aux")
        if aux == "NO":
            parts["aux"] = Contact(no=("54", "53"))
        elif aux == "NC":
            parts["aux"] = Contact(nc=("61", "62"), confirmed=False)
        return parts


@dataclass(kw_only=True)
class ControlRelay(Device):
    """A relay with one NO contact (R4). The PDF shows the coil and the contact."""

    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    contact = Contact(no=("1", "2"), default=True)


@dataclass(kw_only=True)
class IgnitionControl(Device):
    """An intermittent burner control, drawn as a relay (R3).

    The PDF shows only its call-for-heat input, A1-A2, and its valve output, 1-2.
    """

    call = Load("A1", Return("A2"), symbol="coil")
    valve = Contact(no=("1", "2"))


@dataclass(kw_only=True)
class Motor(Device):
    """A three-phase motor, with an optional speed switch (MTR1, MTR2)."""

    speed_switch: Literal["NO"] | None = None

    windings = Load("U", "V", "W", symbol="motor", default=True)
    earth = Earth("E")

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        if self.speed_switch == "NO":
            parts["speed"] = Contact(no=("1", "2"), symbol="speed_switch")
        return parts


@dataclass(kw_only=True)
class LimitSwitch(Device):
    """A limit switch with one NO contact (LS1 to LS3)."""

    contact = Contact(no=("1", "2"), symbol="limit_switch")


@dataclass(kw_only=True)
class Prox3W(Device):
    """A 3-wire DC proximity sensor. Lead colours from design.md section 4.

    The PDF draws LS4 as a two-wire switch on 1 and 2, which is wrong.
    """

    path = Through(Supply("BN"), "BK", symbol="prox")
    ret = Return("BU")


@dataclass(kw_only=True)
class TempSwitch(Device):
    """A high-limit temperature switch, closed when cool (TS1, TS2)."""

    contact = Contact(nc=("1", "2"), symbol="temp_switch")


@dataclass(kw_only=True)
class GasValve(Device):
    """A gas solenoid valve (SV1)."""

    coil = Load("1", Return("2"), symbol="valve")


@dataclass(kw_only=True)
class Thermocouple(Device):
    """A thermocouple (TH1). The PDF draws a sensor with pins 1 to 4 and wires 1 and 2.

    A thermocouple has two leads, so the type lists only 1 and 2.
    """

    type: str | None = None

    junction = Source("1", "2", symbol="thermocouple")


@dataclass(kw_only=True)
class HMI(Device):
    """An operator panel (HMI1): 24 V on 1, 0 V on 2, earth on 3.

    The PDF doesn't draw the Ethernet port, so its pin label is unconfirmed.
    """

    power = Load("1", Return("2"), symbol="hmi", default=True)
    earth = Earth("3")
    ethernet = Port("ETH", confirmed=False)


@dataclass(kw_only=True)
class Horn(Device):
    """An alarm horn (AS1)."""

    horn = Load("A1", Return("A2"), symbol="horn")


def _c0_10dd2e_d() -> dict[str, Decl]:
    parts: dict[str, Decl] = {}
    for n in range(1, 9):
        parts[f"x[{n}]"] = Input(f"X{n}", symbol="plc_input")
    # V1 feeds Y1-Y4 and V2 feeds Y5-Y6, as the CLICK wiring diagram shows.
    for n in range(1, 7):
        parts[f"y[{n}]"] = Through("V1" if n <= 4 else "V2", f"Y{n}", symbol="plc_output")
    parts["grd"] = Earth("GRD")
    parts["ethernet"] = Port("ETH", confirmed=False)
    return parts


def _c0_04thm() -> dict[str, Decl]:
    # The wiring diagram shows cable shields landed on the three COM terminals.
    # A thermocouple uses only TCn+ and TCn-.
    return {
        "com1": Pin("Common-1", label="Common"),
        "com2": Pin("Common-2", label="Common"),
        "com3": Pin("Common-3", label="Common"),
        # The wiring diagram shows the three COM terminals connected inside the module.
        "commons": Joins("Common-1", "Common-2", "Common-3"),
        **{f"tc[{n}]": Input(f"TC{n}+", f"TC{n}-", symbol="plc_analog_input") for n in range(1, 5)},
    }


_CLICK_TERMINALS = {
    # Order and groups from the CLICK C0-10DD2E-D wiring diagram.
    "C0-10DD2E-D": (
        "C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8",
        "V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0", "24vdc", "0V", "GRD", "ETH",
    ),
    # Order from the CLICK C0-04THM wiring diagram, which shows three COM terminals.
    "C0-04THM": (
        "Common-1", "TC1+", "TC1-", "TC2+", "TC2-",
        "Common-2", "TC3+", "TC3-", "TC4+", "TC4-", "Common-3",
    ),
}  # fmt: skip
_CLICK_PARTS = {"C0-10DD2E-D": _c0_10dd2e_d, "C0-04THM": _c0_04thm}


@dataclass(kw_only=True)
class Click(Device):
    """An AutomationDirect CLICK CPU or module, chosen by `part=` (PLC1, AI2).

    The PDF prints the input and output labels in lower case (x1, y1). The
    type uses X1 and Y1, as tumbler.py writes them.
    """

    drawn_as = "block"
    # Each type that is chosen by part number narrows `part` to the numbers it knows.
    part: Literal["C0-10DD2E-D", "C0-04THM"]  # ty: ignore[incompatible-mutable-override]

    x = Each()
    y = Each()
    tc = Each()

    def define(self) -> dict[str, Decl]:
        # The terminals come first, so the pins keep the order the drawing shows.
        terminals: dict[str, Decl] = {t: Pin(t) for t in _CLICK_TERMINALS[self.part]}
        return terminals | _CLICK_PARTS[self.part]()


@dataclass(kw_only=True)
class RelayModule(Device):
    """A four-relay interface module, chosen by `part=` (R5-8, an RS4N-DE).

    Coil n lands on terminal 4+n, with its common on terminal n. Channel n is
    a NO contact between 12+n and 8+n. No terminal is marked as the common, so
    the declaration says which side is fed. The supplied jumpers link
    terminals 1 to 4 and 13 to 16.
    """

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
    part: Literal["RS4N-DE"]  # ty: ignore[incompatible-mutable-override]

    coil = Each()
    ch = Each()

    def define(self) -> dict[str, Decl]:
        parts: dict[str, Decl] = {}
        for n in range(1, 5):
            parts[f"coil[{n}]"] = Load(str(4 + n), Return(str(n)), symbol="relay_coil")
        for n in range(1, 5):
            parts[f"ch[{n}]"] = Contact(no=(str(12 + n), str(8 + n)), symmetric=True)
        return parts
