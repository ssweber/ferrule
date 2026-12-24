"""Example part classes for parts that AutomationDirect sells.

Each class names one part that you can buy, as a subclass of its generic
type. A shop writes its own parts the same way, in a module of its own, and
a drawing declares the part class:

    from ferrule.hardware.automationdirect import C0_10DD2E_D
    PLC1 = C0_10DD2E_D("PLC1", "PLC")

A part class needs no `@dataclass` unless it adds an option. It fixes or
narrows an option on its class line, as `PSR_24_120_3(PowerSupply,
phases=3)` fixes `phases` to 3. `maker` names
the company that makes the part. AutomationDirect also sells the Fuji
Electric RS4N-DE and the Hammond PH50MLI. `catalog` is the part's short
description, worded from the maker's sheet. The comment above each class
names the sheet and says whether the text is quoted from it or composed
from its cells. The sheets were read on 2026-12-16.

A part class states its ratings in two ways. A value of one
part of the type goes on that part, such as `draw=Amps(0.12)` on a `Load` or
`per_point=` on a `Group`. A value that the type takes as a keyword, such as
`volts=` on a relay module, is a plain class attribute: `volts = "24vdc"`.
Each declaration of the class then has it, unless the declaration writes its
own. The comment above each rating names the page that it comes from.
"""

from __future__ import annotations

from ferrule import Earth, Return, Strip, Terminals
from ferrule.device import Each
from ferrule.findings import Finding, finding, site
from ferrule.hardware.generic import (
    BreakoutCable,
    ContactBlock,
    ControlRelay,
    EStop,
    PlcModule,
    PowerSupply,
    Pushbutton,
    RelayModule,
    RelaySocket,
    Suppressor,
    Tap,
    Transformer,
)
from ferrule.parts import (
    Attach,
    Bus,
    Contact,
    Decl,
    Group,
    Input,
    Joins,
    Load,
    Pin,
    Port,
    Reference,
    Through,
)
from ferrule.quantities import Amps
from ferrule.view import DeviceView

__all__ = [
    "AD_BSMD_250",
    "AD_BSMM_24",
    "ADC_782_2C_24D",
    "ADC_782_2C_SKT",
    "C0_04AD_1",
    "C0_04THM",
    "C0_10DD2E_D",
    "C0_16ND3",
    "C0_16TD2",
    "ECX1030",
    "ECX1040",
    "GCX3221_24",
    "GCX3221_120",
    "GCX3226_24",
    "GCX3226_120",
    "KN_T12",
    "KN_TL14",
    "PH50MLI",
    "PSR_24_120_3",
    "RB105_DE",
    "RS4N_DE",
    "ZL_C0_CBL20",
    "ZL_C0_CBL20_1",
    "ZL_C0_CBL20_2",
    "ZL_RTB20",
]

# The I/O pins of the C0-10DD2E-D on its 20-position connector, and the position of each.
# Position 11 is empty.
_CPU_IO = (
    "C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8",
    "V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0",
)  # fmt: skip
_CPU_POSITIONS = tuple(str(n) for n in (*range(1, 11), *range(12, 21)))


# The catalog text is quoted from the heading of the spec sheet, page tCLP-97:
# https://cdn.automationdirect.com/static/specs/c010dd2ed.pdf
class C0_10DD2E_D(PlcModule):
    """A CLICK Ethernet CPU with 8 DC inputs and 6 sourcing DC outputs (PLC1).

    The PDF prints the input and output labels in lower case (x1, y1). The
    type uses X1 and Y1, as tumbler.py writes them.
    """

    part = "C0-10DD2E-D"
    maker = "AutomationDirect"
    catalog = "8 DC Input/6 Sourcing DC Output Micro PLC"
    # Order and groups from the CLICK C0-10DD2E-D wiring diagram.
    terminals = (
        "C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8",
        "V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0", "24vdc", "0V", "GRD", "ETH",
    )  # fmt: skip
    # The order of the terminals is from the spec sheet, page 1 (tCLP-97). Its front view puts
    # all 20 I/O terminals on one connector down the right edge. The 4-pin 24 VDC connector is on
    # the bottom of the unit (the same PDF, page 8, tCLP-18). The figure does not follow the unit
    # for the I/O terminals: it puts the inputs on its left and the outputs on its right. Sam
    # chose that for the drawing, because people read inputs on the left and outputs on the
    # right. The Ethernet port goes on the left, after the inputs.
    west = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 ETH"
    east = "V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0"
    south = "24vdc 0V GRD"

    x = Each()
    y = Each()

    def define(self) -> dict[str, Decl]:
        parts = super().define()
        # CLICK addresses the points of the CPU itself from 001: X1 is X001 and Y1 is Y001.
        # The project reader of pyclickplc (project.py, `_discrete`) gives them the same addresses.
        for n in range(1, 9):
            parts[f"x[{n}]"] = Input(f"X{n}", symbol="plc_input", address=f"X{n:03d}")
        # V1 feeds Y1-Y4 and V2 feeds Y5-Y6, as the CLICK wiring diagram shows.
        for n in range(1, 7):
            parts[f"y[{n}]"] = Through(
                "V1" if n <= 4 else "V2", f"Y{n}", symbol="plc_output", address=f"Y{n:03d}"
            )
        # The wiring diagram puts X1-X4 on C1 and X5-X8 on C2.
        parts["inputs"] = Group(*(f"x[{n}]" for n in range(1, 5)), common="C1")
        parts["inputs2"] = Group(*(f"x[{n}]" for n in range(5, 9)), common="C2")
        # The spec sheet, page tCLP-97, rates each output at 0.1 A and the common at 0.6 A.
        # It lists one common for Y1-Y6. Sam ruled on 2026-12-04 that its 0.6 A covers all
        # six outputs, although V1 feeds Y1-Y4 and V2 feeds Y5-Y6. The same page gives an
        # inrush of 150 mA for 10 ms, which no calculation reads yet.
        parts["outputs"] = Group(
            "y", common=("V1", "V2"), per_point=Amps(0.1), per_common=Amps(0.6)
        )
        # The wiring diagram puts V1 and V2 on the + of their supplies, and C0 on
        # the 0 V bus that the loads and the minus of both supplies share. No load
        # current flows through C0. If C0 is not on the other side of the supply
        # that V1 or V2 is on, the reference-supply check reports it. If V1 or V2
        # is on the - of that supply, the polarity check reports it.
        parts["outputs_v1"] = Reference("V1", "C0", plus="V1")
        parts["outputs_v2"] = Reference("V2", "C0", plus="V2")
        # The CPU takes its own power from 24vdc and 0V, as the wiring diagram shows. It
        # draws 120 mA from the 24 VDC supply: the power budget table of the same PDF, page
        # tCLP-19, read on 2026-12-04.
        parts["logic"] = Load("24vdc", Return("0V"), symbol="plc_power", draw=Amps(0.12))
        parts["grd"] = Earth("GRD")
        parts["ethernet"] = Port("ETH", confirmed=False)
        # The 20-position I/O connector takes a ZIPLink cable (ZL_C0_CBL20). The order of
        # its pins is the order of the CPU's front view on the spec sheet, page tCLP-97. The
        # position of each pin, with 11 empty, is from the P1 column of the cable's drawing,
        # page 1 (see _CBL20_TERMINALS). The face is a plug, so a wire to X1 lands on the module.
        # The module marks each terminal with the name of the pin that reaches it. The cable's
        # label sheet, page 1, prints the same marks for the C0-10DD2E-D, such as X1 on 12.
        parts["io"] = Attach(*_CPU_IO, kind="click-20", plug=True, numbers=_CPU_POSITIONS)
        return parts


# The catalog text is quoted from the heading of the spec sheet, page tCLP-158, read on
# 2026-12-17: https://cdn.automationdirect.com/static/specs/c004ad1.pdf
class C0_04AD_1(PlcModule):
    """A CLICK 4-channel analog current input module (AI1). It names its CPU with `cpu=`.

    Each channel reads 0..20 mA. Nobody has read the faces of the module
    from its spec sheet yet, so the figure draws every terminal down one
    face.
    """

    part = "C0-04AD-1"
    maker = "AutomationDirect"
    catalog = "4-Channel Analog Current Input Module"
    # Order from the wiring diagram on page tCLP-158: CH1 to CH4, five 0V terminals, then
    # 24V and 0V for the module's own supply. The 11-pin cable ZL-C0-CBL11 on the same page
    # agrees with the count.
    terminals = (
        "CH1", "CH2", "CH3", "CH4", "0V-1", "0V-2", "0V-3", "0V-4", "0V-5", "24V", "0V-6",
    )  # fmt: skip

    ch = Each()

    def define(self) -> dict[str, Decl]:
        zero = [f"0V-{n}" for n in range(1, 7)]
        # The inputs state no address=, because the CLICK project, not the module, assigns
        # each channel its DF register.
        return super().define() | {
            # The power budget table of "CLICK PLCs", page tCLP-20 of the same PDF, gives a
            # draw of 20 mA through the CPU's bus, and 65 mA from the external 24 VDC. Page
            # tCLP-158 gives the same two numbers.
            "logic": Bus("cpu", "logic", draw=Amps(0.02)),
            "field": Load("24V", Return("0V-6", label="0V"), symbol="plc_power", draw=Amps(0.065)),
            **{name: Pin(name, label="0V") for name in zero[:5]},
            # The wiring diagram says that all 0V terminals are connected internally.
            "zero": Joins(*zero),
            # The Input Specifications table on page tCLP-158 gives an input range of
            # 0-20 mA (sink), single ended with one common.
            **{
                f"ch[{n}]": Input(f"CH{n}", symbol="plc_analog_input", signal="0..20ma")
                for n in range(1, 5)
            },
            "inputs": Group("ch", common="0V-1"),
        }


# The catalog text is quoted from the heading of the spec sheet, page tCLP-161:
# https://cdn.automationdirect.com/static/specs/c004thm.pdf
class C0_04THM(PlcModule):
    """A CLICK 4-channel thermocouple input module (AI2). It names its CPU with `cpu=`.

    Nobody has read the faces of the module from its spec sheet yet, so the
    figure draws every terminal down one face. AutomationDirect's CLICK
    ZIPLink selector, page tCLP-167, lists no ZIPLink cable for it.
    """

    part = "C0-04THM"
    maker = "AutomationDirect"
    catalog = "4-Channel Thermocouple Input Module"
    # Order from the CLICK C0-04THM wiring diagram, which shows three COM terminals.
    terminals = (
        "Common-1", "TC1+", "TC1-", "TC2+", "TC2-",
        "Common-2", "TC3+", "TC3-", "TC4+", "TC4-", "Common-3",
    )  # fmt: skip

    tc = Each()

    def define(self) -> dict[str, Decl]:
        # The wiring diagram shows cable shields landed on the three COM terminals.
        # A thermocouple uses only TCn+ and TCn-. The inputs state no address=, because the
        # CLICK project, not the module, assigns each channel its DF register.
        return super().define() | {
            # The module draws its logic power through the CPU's bus, so its draw counts
            # on the supply that feeds the CPU's logic. It draws 25 mA: the power budget
            # table of "CLICK PLCs", page tCLP-20, read on 2026-12-04 from
            # https://cdn.automationdirect.com/static/specs/c010dd2ed.pdf
            "logic": Bus("cpu", "logic", draw=Amps(0.025)),
            "com1": Pin("Common-1", label="Common"),
            "com2": Pin("Common-2", label="Common"),
            "com3": Pin("Common-3", label="Common"),
            # The wiring diagram shows the three COM terminals connected inside the module.
            "commons": Joins("Common-1", "Common-2", "Common-3"),
            **{
                f"tc[{n}]": Input(f"TC{n}+", f"TC{n}-", symbol="plc_analog_input")
                for n in range(1, 5)
            },
        }


def _click20(pins: tuple[str, ...]) -> Attach:
    """Return the plug face of a CLICK 20-position I/O connector that holds *pins* in order.

    A ZIPLink cable such as `ZL_C0_CBL20` takes the face. Position n holds
    the nth pin.
    """
    return Attach(*pins, kind="click-20", plug=True, numbers=[str(n) for n in range(1, 21)])


# The terminals of the C0-16ND3 in order, from its wiring diagram on page tCLP-142, top to
# bottom: four groups of four inputs, each after its common.
_ND3_IO = (
    "C1", "1", "2", "3", "4", "C2", "5", "6", "7", "8",
    "C3", "9", "10", "11", "12", "C4", "13", "14", "15", "16",
)  # fmt: skip

# The terminals of the C0-16TD2 in order, from its wiring diagram on page tCLP-149, top to
# bottom.
_TD2_IO = (
    "V1", "1", "2", "3", "4", "C1", "5", "6", "7", "8",
    "V2", "9", "10", "11", "12", "C2", "13", "14", "15", "16",
)  # fmt: skip


# The catalog text is quoted from the heading of the spec sheet, page tCLP-142, read on
# 2026-12-17: https://cdn.automationdirect.com/static/specs/c016nd3.pdf
class C0_16ND3(PlcModule):
    """A CLICK 16-point sink/source DC input module (DI1). It names its CPU with `cpu=`.

    The terminals print the inputs as 1 to 16, so rows name the input on
    terminal 1 as `DI1.x[1]`. Nobody has read the faces of the module from
    its spec sheet yet, so the figure draws every terminal down one face.
    """

    part = "C0-16ND3"
    maker = "AutomationDirect"
    catalog = "16-Point Sink/Source DC Input Module"
    terminals = _ND3_IO

    x = Each()

    def define(self) -> dict[str, Decl]:
        # The inputs state no address=, because the module's slot decides its X addresses.
        parts = super().define() | {
            # The Input Specifications table on page tCLP-142 gives a bus power of 40 mA with
            # all inputs on. The power budget table of "CLICK PLCs", page tCLP-20 of the same
            # PDF, gives 40 mA from the bus and 0 mA from the external 24 VDC.
            "logic": Bus("cpu", "logic", draw=Amps(0.04)),
            **{f"x[{n}]": Input(str(n), symbol="plc_input") for n in range(1, 17)},
        }
        # The same table lists 4 isolated commons with 4 points each, and the wiring diagram
        # puts 1-4 on C1, 5-8 on C2, 9-12 on C3 and 13-16 on C4. The groups are named as the
        # CPU's are: inputs, then inputs2 to inputs4.
        for c in range(1, 5):
            group = (f"x[{n}]" for n in range(4 * c - 3, 4 * c + 1))
            parts["inputs" if c == 1 else f"inputs{c}"] = Group(*group, common=f"C{c}")
        # The connector takes a ZIPLink cable. Page tCLP-142 names ZL-C0-CBL20 and ZL-RTB20,
        # and the label sheet of that cable prints these marks for the C0-16ND3. The comment
        # above _CBL20_TERMINALS names the sheet.
        parts["io"] = _click20(_ND3_IO)
        return parts


# The catalog text is quoted from the heading of the spec sheet, page tCLP-149, read on
# 2026-12-17: https://cdn.automationdirect.com/static/specs/c016td2.pdf
class C0_16TD2(PlcModule):
    """A CLICK 16-point sourcing DC output module (DO1). It names its CPU with `cpu=`.

    The terminals print the outputs as 1 to 16, so rows name the output on
    terminal 1 as `DO1.y[1]`. Nobody has read the faces of the module from
    its spec sheet yet, so the figure draws every terminal down one face.
    """

    part = "C0-16TD2"
    maker = "AutomationDirect"
    catalog = "16-Point Sourcing DC Output Module"
    terminals = _TD2_IO

    y = Each()

    def define(self) -> dict[str, Decl]:
        # The outputs state no address=, because the module's slot decides its Y addresses.
        parts = super().define() | {
            # The Output Specifications table on page tCLP-149 gives a bus power of 80 mA with
            # all outputs on. The power budget table of "CLICK PLCs", page tCLP-20 of the same
            # PDF, gives 80 mA from the bus and 0 mA from the external 24 VDC.
            "logic": Bus("cpu", "logic", draw=Amps(0.08)),
        }
        # The wiring diagram puts the + of a 12-24 VDC supply on V1 and its - on C1, with the
        # loads of 1-8 on that -. V2 and C2 do the same for 9-16. The Output Specifications
        # table lists 2 isolated commons with 8 points each. It rates each output at 0.1 A and
        # each common at 0.8 A. The groups are named as the CPU's are: outputs, then outputs2.
        # The references are outputs_v1 and outputs_v2, as on the CPU.
        for c in (1, 2):
            v, numbers = f"V{c}", range(8 * c - 7, 8 * c + 1)
            for n in numbers:
                parts[f"y[{n}]"] = Through(v, str(n), symbol="plc_output")
            parts["outputs" if c == 1 else f"outputs{c}"] = Group(
                *(f"y[{n}]" for n in numbers),
                common=v,
                per_point=Amps(0.1),
                per_common=Amps(0.8),
            )
            parts[f"outputs_v{c}"] = Reference(v, f"C{c}", plus=v)
        # The connector takes a ZIPLink cable. Page tCLP-149 names ZL-C0-CBL20 and ZL-RTB20,
        # and the label sheet of that cable prints these marks for the C0-16TD2. The comment
        # above _CBL20_TERMINALS names the sheet.
        parts["io"] = _click20(_TD2_IO)
        return parts


# The catalog text is quoted from the first sentence of the Description cell of the RB105-DE
# row in "Electromechanical Relay RB105-DE Specifications", page tREL-14 (PDF page 3):
# https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
class RB105_DE(ControlRelay, contacts="NO"):
    """A Fuji Electric RB105-DE card relay, with a 24 VDC coil and one NO contact.

    It plugs into a socket of an RS4N-DE, which mounts four of them itself.
    The sheet prints no pin labels, so the relay keeps the markings of
    `ControlRelay`. They never print: each pin is a plug pin, and the wire
    lands on the screw of the base under it. The contact is named `ch`, so
    rows on an RS4N-DE name the contact of relay n as `ch[n]`. The coil is
    not polarized. Page tREL-14 says that the relay "can be operated with a
    non-polarity magnet". The RS4N-DE carries the polarity.
    """

    part = "RB105-DE"
    maker = "Fuji Electric"
    catalog = (
        "Fuji Electric card relay, socket mount, encapsulated, 24 VDC coil voltage, SPST, "
        "(1) N.O., 5A contact rating, 4-pin."
    )
    # The "Operating Coil" rows of the RB105-DE table on page tREL-14 give a rated voltage of
    # 24 VDC and a power consumption of 200 mW. Read on 2026-12-04 and again on 2026-12-17.
    # The draw leaves out the current of the module's LED.
    volts = "24vdc"
    watts = 0.2
    moves = {"coil": ("ch",)}
    # The relay's four pins plug into a socket of the base, coil first, then the contact.
    plug = Attach("A1", "A2", "13", "14", kind="card-relay", plug=True)

    def define(self) -> dict[str, Decl]:
        # On the module, a row names the contact of a relay as a channel: R5_8.ch[2]. When
        # `relays=` names the relays, a row can also write the relay by its name, such as R6.
        # The RS4N-DE marks no screw of a channel as the common (tREL-13), so a
        # `.pin()` on the base says which side of the contact is fed. The channel takes the
        # contact's place, so a subclass that numbers a pin keeps the pins in order.
        ch = Contact(no=("13", "14"), default=True, symmetric=True)
        return {
            ("ch" if name == "contact" else name): (ch if name == "contact" else decl)
            for name, decl in super().define().items()
        }


# The catalog text is quoted from the first sentence of the Description cell of the RS4N-DE
# row in "Relays RS Series Specifications", page tREL-12:
# https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
class RS4N_DE(RelayModule):
    """A Fuji Electric RS4N-DE card relay module, which ships with four RB105-DE relays (R5-8).

    It mounts its relays itself, untagged, so each relay takes the tag of
    the module, and the BOM lists them as included with it. `relays="R5..R8"`
    names the four, for the rows and the pages.

    The base is polarized. Each socket has a polarized load, `suppressor[n]`,
    on the screws of relay n's coil. If the rows put screw 4+n on the - side
    of a DC supply and screw n on the + side, the `polarity` check reports it.
    """

    suppressor = Each()

    part = "RS4N-DE"
    maker = "Fuji Electric"
    catalog = (
        "Fuji Electric card relay, in-socket mount, finger-safe, 24 VDC coil voltage, 4PST, "
        "(4) N.O., 5A contact rating, screw terminal(s)."
    )

    # The RS4N-DE section of page tREL-12 says that the module holds RB105 relays, and page
    # tREL-14 names the RB105-DE as the relay for the RS4N-DE.
    def __post_init__(self) -> None:
        super().__post_init__()
        self.mount(*(RB105_DE() for _ in range(4)))

    def define(self) -> dict[str, Decl]:
        # Page tREL-12 lists a built-in surge-suppression diode and an indicator LED for each
        # coil. Page tREL-13 draws a diode and an LED, each with its resistor, across the coil
        # of each socket, and marks screws 5 to 8 + and 1 to 4 -. Socket n puts the relay's A1
        # on screw 4+n and its A2 on screw n. Sam ruled on 2026-12-17 that the base is
        # polarized. The relay itself is not (tREL-14), so the mark is on the base.
        parts = super().define()
        for n in range(1, 5):
            parts[f"suppressor[{n}]"] = Load(
                str(4 + n), Return(str(n)), symbol="box", polarized=True
            )
        return parts


# A Python name can't start with a digit, so the classes of the 78 series start with ADC_.
# The sheets are "Electromechanical Relays 78 Series", pages tREL-16 to tREL-21:
# https://cdn.automationdirect.com/static/specs/78relays.pdf
# The catalog text joins the title of the relay's drawing with the cells of its row in the
# selection guide, page tREL-17. The drawing is
# https://cdn.automationdirect.com/static/drawings/2d/782-2c-24d.pdf
# "Wiring Diagrams 78 Series", page tREL-20, marks each pin with its NEMA number and its IEC
# marking in brackets. The pins of the class have the IEC markings: A1 and A2 on the coil, 11
# common, 12 NC and 14 NO on the first pole, and 41, 42 and 44 on the second.
class ADC_782_2C_24D(
    ControlRelay,
    contacts={"11..14": "NO", "11..12": "NC", "41..44": "NO", "41..42": "NC"},
):
    """An AutomationDirect 782-2C-24D ice cube relay, with a 24 VDC coil and two changeover contacts.

    It plugs into an `ADC_782_2C_SKT` socket. The contacts are
    `contact[1]` on 11-12-14 and `contact[2]` on 41-42-44.
    """

    part = "782-2C-24D"
    maker = "AutomationDirect"
    catalog = "Ice cube control relay, socket mount, 15A contact rating, 24 VDC coil, DPDT."
    # The coil specifications on page tREL-18 give 24 VDC and a power consumption of 1.15 W DC.
    volts = "24vdc"
    watts = 1.15
    # Page tREL-18 gives a pull-in voltage of 80 % of nominal or less, and a maximum continuous
    # voltage of 110 % of the rated coil voltage. The wiring diagram on page tREL-20 marks A1 +
    # and A2 -.
    coil = Load(
        "A1", Return("A2"), symbol="coil", default=True, tolerance=(0.20, 0.10), polarized=True
    )
    plug = Attach("A1", "A2", "11", "12", "14", "41", "42", "44", kind="adc-782", plug=True)


# The catalog text is quoted from the Description cell of the 782-2C-SKT row of "Relay
# Sockets 78 Series", page tREL-21. The faces are from the socket's drawing, which marks each
# screw with the relay's NEMA number and its IEC marking in brackets:
# https://cdn.automationdirect.com/static/drawings/2d/782-2c-skt.pdf
class ADC_782_2C_SKT(RelaySocket):
    """An AutomationDirect 782-2C-SKT socket for a 782 series relay, such as `ADC_782_2C_24D`.

    Its screws have the relay's IEC markings. The `module` face takes a
    suppressor module of the B family, such as `AD_BSMD_250`.
    """

    part = "782-2C-SKT"
    maker = "AutomationDirect"
    catalog = (
        "AutomationDirect relay socket, 35mm DIN rail or panel mount. "
        "For use with 782 and AD-70S2 series cube relays."
    )
    relay = Attach("A1", "A2", "11", "12", "14", "41", "42", "44", kind="adc-782")
    # The Mating Socket column of "Protection Devices", page tREL-30, pairs the B modules with
    # the 782-2C-SKT. The A modules fit the 783, 784 and 750 sockets only.
    # https://cdn.automationdirect.com/static/specs/relaymov.pdf
    module = Attach("A1", "A2", kind="adc-b-module")


# The catalog text of each module is quoted from its Description cell of "Protection Devices",
# page tREL-30, and its voltage from the Nominal Input Voltage cell of the same row:
# https://cdn.automationdirect.com/static/specs/relaymov.pdf
class AD_BSMD_250(Suppressor):
    """An AutomationDirect AD-BSMD-250 diode module for the socket of a 782 series relay.

    The diode suits a DC coil only. Its rating of 6-250 VDC holds no AC
    voltage, so on an AC coil the `volts-mismatch` check reports it. The
    diode is polarized, so the `polarity` check reports a coil whose A1 the
    rows wire to the - side.
    """

    part = "AD-BSMD-250"
    maker = "AutomationDirect"
    catalog = "Protection diode module for 782 series relays."
    volts = "6..250vdc"
    # The figure of the diode module on page tREL-30 marks A1 + and A2 -.
    suppressor = Load("A1", Return("A2"), symbol="box", polarized=True)
    plug = Attach("A1", "A2", kind="adc-b-module", plug=True)


class AD_BSMM_24(Suppressor):
    """An AutomationDirect AD-BSMM-24 varistor (MOV) module for the socket of a 782 series relay."""

    part = "AD-BSMM-24"
    maker = "AutomationDirect"
    catalog = "MOV module for 782 series relays that operate at 24 VAC coil voltage."
    volts = "24vac/dc"
    plug = Attach("A1", "A2", kind="adc-b-module", plug=True)


# The sheet has no catalog text for each part. This composed text joins the cells of the
# PSR-24-120-3 row of the selection chart in "PSR Series DC Switching Power Supplies", page
# tPWR-130: https://cdn.automationdirect.com/static/specs/rhinopsr.pdf
# The selection chart on page tPWR-130 lists the PSR-24-120-3 as a 3-phase input supply.
class PSR_24_120_3(PowerSupply, phases=3):
    """An AutomationDirect RHINO PSR supply with a three-phase input and a 24 VDC output (PWS1).

    The part takes three phases only, so the class fixes `phases` to 3. A
    declaration that writes `phases=1` is an `option-value` error.
    """

    part = "PSR-24-120-3"
    maker = "AutomationDirect"
    catalog = "PSR Series DC switching power supply, 3-phase input, 24 VDC @ 5A/120W"
    # The PSR-24-120-3 row of the selection chart on page tPWR-130 gives 24 VDC out, 5 A and
    # 120 W. Read on 2026-12-16. The input voltage depends on how the supply is wired, so each
    # declaration states volts_in=.
    volts_out = "24vdc"
    amps = 5


# The sheet has no catalog text for each part. This composed text joins the title of the table
# and its PH50MLI row in "HPS Imperator 480x240 / 120x25 Control Transformer Specifications",
# page tTXF-10:
# https://cdn.automationdirect.com/static/specs/oldspec/hpsxformers480240mli_2026_09_23.pdf
class PH50MLI(Transformer):
    """A Hammond HPS Imperator 50 VA control transformer (T1)."""

    part = "PH50MLI"
    maker = "Hammond"
    catalog = "HPS Imperator control transformer, 50 VA"
    # The PH50MLI row on page tTXF-10 gives 50 VA. Read on 2026-12-16. The taps that the
    # drawing uses are its own choice, so each declaration states primary= and secondary=.
    va = 50
    # The 50 VA row of "HPS Imperator Transformer Regulation Data Table" on page tTXF-2 of the
    # same PDF, read on 2026-12-23. The table gives the inrush VA at a power factor of 40%: 330
    # at 85% of the secondary voltage, 259 at 90% and 192 at 95%. Step 5 on that page says to use
    # the 90% column when the supply voltage changes by no more than 5%, and the 95% column when
    # it varies by up to 10%. The class assumes 5%.
    inrush_va = 259
    # The taps are from "PH***MLI Schematic for 50, 75 and 100VA Units" on page tTXF-12 of the
    # same PDF, read on 2026-12-16. The class lists the sheet's unfused rows only. Supply lines
    # connect to terminals 1 and 3 for 480, 460 or 440 V, to 1 and 7 for 240, 230 or 220 V, and
    # to 1 and 2 for 208 or 200 V. Load lines connect to 1 and 4 for 120, 115 or 110 V, and to
    # 1 and 3 for 25, 24 or 23 V.
    # The labels are those that the Tumbler PDF prints on T1, sheet 2. H1 is terminal 1 of the
    # primary, and X1-1 is terminal 1 of the secondary. The PDF prints "2" beside the secondary,
    # which has no terminal 2. The class reads it as terminal 2 of the primary, the 208 V tap on
    # the sheet.
    terminals = ("240v-7", "480v-3", "H1", "X1-1", "2", "24v-3", "115v-4")
    primaries = {
        **dict.fromkeys((480, 460, 440), Tap("480v-3", "H1")),
        **dict.fromkeys((240, 230, 220), Tap("240v-7", "H1")),
        **dict.fromkeys((208, 200), Tap("2", "H1")),
    }
    secondaries = {
        **dict.fromkeys((120, 115, 110), Tap("X1-1", "115v-4")),
        **dict.fromkeys((25, 24, 23), Tap("X1-1", "24v-3")),
    }


# "GCX Series 22mm Plastic Illuminated Pushbuttons", page tPIL-10 (PDF page 1), read
# 2026-12-17: "All switches in this series use replacement contact block ECX1030 (Red, N.C.) or
# ECX1040 (Green, N.O.)". The catalog text is quoted from the Description cell that the ECX1030
# and ECX1040 rows share on page tPIL-20 (PDF page 4). The sheet sells each block in packs of
# two and five, such as ECX1030-2 and ECX1030-5.
# https://cdn.automationdirect.com/static/specs/plastic22mmmush.pdf
# "Typical Wiring" in the selection guide, page tPIL-3, marks an N.C. block 1-2 and an N.O.
# block 3-4: https://cdn.automationdirect.com/static/specs/adcpilotselection.pdf
class ECX1030(ContactBlock, contacts="NC"):
    """An AutomationDirect ECX1030 contact block, red, with one NC contact on 1-2."""

    part = "ECX1030"
    maker = "AutomationDirect"
    catalog = "Replacement contact block for 22mm pushbuttons and selector switches."


# The same pages and the same Description cell as ECX1030.
class ECX1040(ContactBlock, contacts="NO"):
    """An AutomationDirect ECX1040 contact block, green, with one NO contact on 3-4."""

    part = "ECX1040"
    maker = "AutomationDirect"
    catalog = "Replacement contact block for 22mm pushbuttons and selector switches."


# "Mushroom-Style Illuminated Pushbuttons" on page tPIL-10 (PDF page 1), read 2026-12-17. "All
# pushbuttons include operator, support base, indicating bulb (if applicable) and contact
# block." The Description cell of each part ends "one N.C. contact block", so each class fixes
# contacts="NC" on its class line, and the build marks that contact 11-12. A block that you
# mount on one adds a second contact, 21-22 or 23-24. The lamp is X1-X2, from "Typical
# Wiring" on page tPIL-3 of the selection guide. The GCX3221 is a "momentary pushbutton", so it
# is a Pushbutton that draws the mushroom head. The GCX3226 is "twist-to-release", so it
# latches and is an EStop. The check of each is `_gcx_stack`.
# The Color cell of each part is "Red", so each class fixes color="red" (read 2026-12-21).
# https://cdn.automationdirect.com/static/specs/plastic22mmmush.pdf
#
# "Features" on PDF page 2 of the same sheet: "Any combination of contact blocks is allowed, up
# to a total of six (two blocks wide and three blocks deep)". ferrule stacks a button's blocks in
# one column, so a GCX button takes three, the block in the box included.
_GCX_DEEP = 3


def _gcx_stack(view: DeviceView) -> list[Finding]:
    """Return the findings of a button, and warn when the stack is deeper than the GCX sheet allows.

    Each contact of the button's own stands for a block in the box.
    """
    own = sum(1 for name in view.parts if name.split("[")[0] == "contact")
    count, block = own, view
    while (block := next((m for m in block.mounted if m.parts_on_host), None)) is not None:
        count += 1
    if count <= _GCX_DEEP:
        return Pushbutton.check(view)
    return [
        *Pushbutton.check(view),
        finding(
            "stack-depth",
            site(
                view.where,
                f"{view.tag} has {count} contact blocks in one stack, "
                f"and the maker allows {_GCX_DEEP}",
                f'"{view.tag}"',
            ),
            hint=f"mount at most {_GCX_DEEP - own} contact blocks on {view.tag}",
            level="warning",
        ),
    ]


class GCX3221_24(Pushbutton, contacts="NC", color="red", lamp=True):
    """An AutomationDirect GCX3221-24: a momentary illuminated 40 mm red mushroom, 24 V."""

    part = "GCX3221-24"
    maker = "AutomationDirect"
    check = staticmethod(_gcx_stack)
    contact = Each(symbol="mushroom")
    catalog = (
        "22mm plastic momentary pushbutton with incandescent illuminated 40mm mushroom "
        "actuator, 24 VDC/VAC, one N.C. contact block"
    )


class GCX3221_120(Pushbutton, contacts="NC", color="red", lamp=True):
    """An AutomationDirect GCX3221-120: a momentary illuminated 40 mm red mushroom, 120 V."""

    part = "GCX3221-120"
    maker = "AutomationDirect"
    check = staticmethod(_gcx_stack)
    contact = Each(symbol="mushroom")
    catalog = (
        "22mm plastic momentary pushbutton with incandescent illuminated 40mm mushroom "
        "actuator, 120 VDC/VAC, one N.C. contact block"
    )


class GCX3226_24(EStop, contacts="NC", color="red", lamp=True):
    """An AutomationDirect GCX3226-24: an illuminated 40 mm red twist-to-release mushroom, 24 V."""

    part = "GCX3226-24"
    maker = "AutomationDirect"
    check = staticmethod(_gcx_stack)
    catalog = (
        "22mm plastic pushbutton with incandescent illuminated 40mm mushroom twist-to-release "
        "actuator, 24 VDC/VAC, one N.C. contact block"
    )


class GCX3226_120(EStop, contacts="NC", color="red", lamp=True):
    """An AutomationDirect GCX3226-120: an illuminated 40 mm red twist-to-release mushroom, 120 V."""

    part = "GCX3226-120"
    maker = "AutomationDirect"
    check = staticmethod(_gcx_stack)
    catalog = (
        "22mm plastic pushbutton with incandescent illuminated 40mm mushroom twist-to-release "
        "actuator, 120 VDC/VAC, one N.C. contact block"
    )


# The catalog text is composed from the cells of the ZL-RTB20 column of the "Specifications"
# table on page 1 of the module's spec sheet, read on 2026-12-17:
# https://cdn.automationdirect.com/static/manuals/ziplinks/specsheets/ZL-RTB20_ZL-RTB40.pdf
class ZL_RTB20(Strip):
    """A ZIPLink 20-pole feedthrough module (ZL1), the end of a ZIPLink cable in the panel.

    It is a strip of 20 terminals. Its face `cable` takes the module end of
    a ZIPLink cable, such as `ZL_C0_CBL20`. Terminals 1-10 are the top row
    and 11-20 the bottom row, as the "ZL-RTB20 Pinouts" table on the same
    page numbers them. When a ZIPLink cable joins it to a card, each
    terminal takes the name of the card pin that reaches it, as the label
    sheet prints it, such as X1 on 12. A row names it after a dot,
    `ZL1.X1`, or by its number, `ZL1[12]`. A group in the declaration
    marks the terminals instead: `ZL_RTB20("ZL1", T=Terminals([...]))`.
    """

    part = "ZL-RTB20"
    maker = "AutomationDirect"
    catalog = "ZIPLink feedthrough connector module, 20-pole"
    T = Terminals(20)
    cable = Attach(kind="ziplink-20")


# Which terminal of a ZL-RTB20 each position of the CLICK connector reaches through the
# cable. The cable's drawing gives the module connector pin of each position, page 1:
# https://cdn.automationdirect.com/static/manuals/ziplinks/cabledrawings/ZL-C0-CBL20.pdf
# The module's "ZL-RTB20 Pinouts" table, page 1 of its spec sheet, gives the terminal of each
# connector pin. Two conductors carry each of positions 1, 6, 11 and 16, and they reach one
# terminal. The cable's label sheet, page 1, prints the same terminals, such as C1 on 11:
# https://cdn.automationdirect.com/static/manuals/ziplinks/labelsheets/ZL-C0-CBL20.pdf
_CBL20_TERMINALS = (11, 12, 13, 14, 15, 1, 2, 3, 4, 5, 16, 17, 18, 19, 20, 6, 7, 8, 9, 10)


# The catalog text is composed from the cable's row on page tZIP-53 of the ZIPLink cables
# section, "Cable for module with 20 terminals to 24-pin connector, 24 AWG, 1.6ft. (0.5m)".
# It adds "ZIPLink" and gives the length in meters only. Read on 2026-12-17:
# https://cdn.automationdirect.com/static/specs/fzipcables.pdf
# The CLICK selector on page tCLP-167 pairs the C0-10DD2E-D with this cable and the ZL-RTB20:
# https://cdn.automationdirect.com/static/specs/clickziplinks.pdf
class ZL_C0_CBL20(BreakoutCable):
    """A ZIPLink cable from a CLICK 20-position I/O connector to a ZIPLink module, 0.5 m.

    Mount it between the CPU and the module. It takes the module's tag:
    `ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])`. Its face `card` takes
    the CPU's connector, and its face `module` goes into the module. So a
    wire that a row runs to `PLC1.x[1]` lands on the module's terminal 12.
    Its pins are the 20 positions of its CLICK end, P1-1
    to P1-20.
    """

    part = "ZL-C0-CBL20"
    maker = "AutomationDirect"
    catalog = "ZIPLink cable for module with 20 terminals to 24-pin connector, 24 AWG, 0.5 m"
    # Page tZIP-53, the cable's row.
    gauge = "24 AWG"

    def define(self) -> dict[str, Decl]:
        names = tuple(f"P1-{n}" for n in range(1, 21))
        parts: dict[str, Decl] = {f"p{n}": Pin(name) for n, name in enumerate(names, 1)}
        parts.update(super().define())
        numbers = tuple(str(n) for n in range(1, 21))
        parts["card"] = Attach(*names, kind="click-20", numbers=numbers)
        terminals = tuple(str(n) for n in _CBL20_TERMINALS)
        parts["module"] = Attach(*names, kind="ziplink-20", plug=True, numbers=terminals)
        return parts


# The same row on page tZIP-53 gives the lengths: no suffix is 0.5 m, -1 is 1.0 m, -2 is 2.0 m.
# All three are 24 AWG.
class ZL_C0_CBL20_1(ZL_C0_CBL20):
    """A ZL_C0_CBL20 that is 1.0 m long."""

    part = "ZL-C0-CBL20-1"
    catalog = "ZIPLink cable for module with 20 terminals to 24-pin connector, 24 AWG, 1.0 m"
    gauge = "24 AWG"


class ZL_C0_CBL20_2(ZL_C0_CBL20):
    """A ZL_C0_CBL20 that is 2.0 m long."""

    part = "ZL-C0-CBL20-2"
    catalog = "ZIPLink cable for module with 20 terminals to 24-pin connector, 24 AWG, 2.0 m"
    gauge = "24 AWG"


# The catalog text is composed from the heading and the "Technical Specifications" table of
# page tTBL-3 of AutomationDirect's single-level terminal block sheet, read on 2026-12-17:
# https://cdn.automationdirect.com/static/specs/konnectsinglereva.pdf
# The part number here is the model, which the BOM lists for a block with no color written. The
# BOM counts blocks and bars, not packs. The sheet sells each color in packs of
# 100 and of 25, and the bars in packs too, such as KN-10J12 at 5 a pack.
class KN_T12(Terminals):
    """An AutomationDirect KN-T12: a single-level screw terminal block for 26-12 AWG wire.

    `T=Terminals(KN_T12(10))` is ten separate terminals, and
    `P=Bank(KN_T12(10, "red"))` is a bank of ten red ones. The BOM orders
    the bars of a bank in the sizes that `jumpers` lists.
    """

    part = "KN-T12"
    maker = "AutomationDirect"
    catalog = "Single-level screw connection terminal block, 26-12 AWG, 5 mm wide"
    # Page tTBL-3 says "One conductor in terminal only", under the UL listing. Page tTBL-24
    # lists a line-side and a load-side conductor range for the KN-T12. So the block accepts
    # one wire on each side.
    wires = 2
    # Page tTBL-3: "Single-Level Terminal Blocks".
    levels = 1
    # Page tTBL-3 calls the block a "Screw connection terminal". It has no fuse and no
    # disconnect, and the ground blocks are on a sheet of their own (konnectgnd.pdf).
    kind = "plain"
    # Page tTBL-3, the UL/CSA row: 600 V, 20 A, 26-12 AWG. The VDE and CE rows give 24 A.
    amps = 20
    # Page tTBL-3, the "Jumpers" rows of the KN-T12 column. The "Multi-Pole Jumper Bars
    # Selection Chart" on page tTBL-73 gives each one's number of poles, and says that it works
    # with KN-T12xx. The 2-pole comb-type KN-2JCC12 is left out, because it lands under the
    # conductor clamp, as a Comb() does.
    jumpers = {2: "KN-2J12", 3: "KN-3J12", 4: "KN-4J12", 10: "KN-10J12"}
    # Page tTBL-3, the "Selection Chart": the pack of 100 in each color. Gray is the model above.
    colors = {
        "blue": "KN-T12BLU-100",
        "brown": "KN-T12BRN-100",
        "black": "KN-T12BLK-100",
        "green": "KN-T12GRN-100",
        "orange": "KN-T12ORG-100",
        "red": "KN-T12RED-100",
        "yellow": "KN-T12YEL-100",
        "white": "KN-T12WHT-100",
    }


# The catalog text is composed from the heading and the "Technical Specifications" table of
# page tTBL-11 of AutomationDirect's triple-level terminal block sheet, read on 2026-12-18:
# https://cdn.automationdirect.com/static/specs/konnecttriple.pdf
class KN_TL14(Terminals):
    """An AutomationDirect KN-TL14: a triple-level screw terminal block for 24-12 AWG wire.

    Each level is a terminal of its own. So a strip for 3-wire sensors puts
    the supply, the return and the signals on one level each:

        class Sensors16(Strip):
            part = KN_TL14
            P = Bank(16, level=1)
            N = Bank(16, level=2)
            S = Terminals(16, level=3)

    The sheet sells it in gray only.
    """

    part = "KN-TL14"
    maker = "AutomationDirect"
    catalog = "Triple-level screw connection terminal block, 24-12 AWG, 6 mm wide"
    # Page tTBL-11 says "One conductor in terminal only", under the UL listing. The sheet's
    # table on page tTBL-24 lists a line-side and a load-side conductor range for the
    # KN-TL14. So each level accepts one wire on each side.
    wires = 2
    # Page tTBL-11: "Triple-Level Terminal Blocks".
    levels = 3
    # Page tTBL-11: "Screw connection terminal". It has no fuse and no disconnect.
    kind = "plain"
    # Page tTBL-11, the UL/CSA row: 300 V, 24 A, 24-12 AWG.
    amps = 24
    # Page tTBL-11, the "Jumpers" rows of the KN-TL14 column. The "Multi-Pole Jumper Bars
    # Selection Chart" on page tTBL-73 says that each works with the KN-TL14.
    jumpers = {2: "KN-2JTL12", 3: "KN-3JTL12", 4: "KN-4JTL12", 10: "KN-10JTL12"}
