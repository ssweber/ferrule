"""Example part classes for parts that AutomationDirect sells.

Each class names one part that you can buy, as a subclass of its generic
type. A shop writes its own parts the same way, in a module of its own, and
a drawing declares the part class:

    from ferrule.hardware.automationdirect import C0_10DD2E_D
    PLC1 = C0_10DD2E_D("PLC1", "PLC")

A part class needs no `@dataclass` unless it adds an option or narrows one,
as `PSR_24_120_3` narrows `phases` to 3. `maker` names
the company that makes the part. AutomationDirect also sells the Fuji
Electric RS4N-DE and the Hammond PH50MLI. `catalog` is the part's short
description, worded from the maker's sheet. The comment above each class
names the sheet and says whether the text is quoted from it or composed
from its cells. The sheets were read on 2026-12-16.

A part class states its ratings in two ways (decisions #210). A value of one
part of the type goes on that part, such as `draw=Amps(0.12)` on a `Load` or
`per_point=` on a `Group`. A value that the type takes as a keyword, such as
`volts=` on a relay module, is a plain class attribute: `volts = "24vdc"`.
Each declaration of the class then has it, unless the declaration writes its
own. The comment above each rating names the page that it comes from.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ferrule import (
    Amps,
    Attach,
    Bus,
    Contact,
    Decl,
    Each,
    Earth,
    Group,
    Input,
    Joins,
    Load,
    Pin,
    Port,
    Reference,
    Return,
    Through,
)
from ferrule.hardware.generic import (
    ControlRelay,
    PlcModule,
    PowerSupply,
    RelayModule,
    Tap,
    Transformer,
)

__all__ = ["C0_04THM", "C0_10DD2E_D", "PH50MLI", "PSR_24_120_3", "RB105_DE", "RS4N_DE"]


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
        # that V1 or V2 is on, the reference-supply check reports it.
        parts["outputs_v1"] = Reference("V1", "C0")
        parts["outputs_v2"] = Reference("V2", "C0")
        # The CPU takes its own power from 24vdc and 0V, as the wiring diagram shows. It
        # draws 120 mA from the 24 VDC supply: the power budget table of the same PDF, page
        # tCLP-19, read on 2026-12-04.
        parts["logic"] = Load("24vdc", Return("0V"), symbol="plc_power", draw=Amps(0.12))
        parts["grd"] = Earth("GRD")
        parts["ethernet"] = Port("ETH", confirmed=False)
        return parts


# The catalog text is quoted from the heading of the spec sheet, page tCLP-161:
# https://cdn.automationdirect.com/static/specs/c004thm.pdf
class C0_04THM(PlcModule):
    """A CLICK 4-channel thermocouple input module (AI2). It names its CPU with `cpu=`.

    Nobody has read the faces of the module from its spec sheet yet, so the
    figure draws every terminal down one face.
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


# The catalog text is quoted from the first sentence of the Description cell of the RB105-DE
# row in "Electromechanical Relay RB105-DE Specifications", page tREL-14 (PDF page 3):
# https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
class RB105_DE(ControlRelay):
    """A Fuji Electric RB105-DE card relay, with a 24 VDC coil and one NO contact.

    It plugs into a socket of an RS4N-DE, which mounts four of them itself.
    The sheet prints no pin labels, so the relay keeps the markings of
    `ControlRelay`. They never print: each pin is a plug pin, and the wire
    lands on the screw of the base under it. The contact is named `ch`, so
    rows on an RS4N-DE name the contact of relay n as `ch[n]`.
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
        # Sam ruled on 2026-12-16 that rows keep naming a relay of an RS4N-DE as a channel,
        # R5_8.ch[2]. The RS4N-DE marks no screw of a channel as the common (tREL-13), so a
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
    the module, and the BOM lists them as included with it.
    """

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


# The sheet has no catalog text for each part. This composed text joins the cells of the
# PSR-24-120-3 row of the selection chart in "PSR Series DC Switching Power Supplies", page
# tPWR-130: https://cdn.automationdirect.com/static/specs/rhinopsr.pdf
@dataclass(kw_only=True)
class PSR_24_120_3(PowerSupply):
    """An AutomationDirect RHINO PSR supply with a three-phase input and a 24 VDC output (PWS1).

    The part takes three phases only, so the class narrows `phases` to 3. A
    declaration that writes `phases=1` is an `option-value` error.
    """

    part = "PSR-24-120-3"
    maker = "AutomationDirect"
    catalog = "PSR Series DC switching power supply, 3-phase input, 24 VDC @ 5A/120W"
    # The selection chart on page tPWR-130 lists the PSR-24-120-3 as a 3-phase input supply.
    # ty reports a narrowed field as an unsafe override. The recorder checks each declaration's
    # value against this Literal, so the narrowing holds where it matters.
    phases: Literal[3] = 3  # ty: ignore[incompatible-mutable-override]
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
