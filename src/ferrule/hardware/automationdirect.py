"""Example part classes for parts that AutomationDirect sells.

Each class names one part that you can buy, as a subclass of its generic
type. A shop writes its own parts the same way, in a module of its own, and
a drawing declares the part class:

    from ferrule.hardware.automationdirect import C0_10DD2E_D
    PLC1 = C0_10DD2E_D("PLC1", "PLC")

A part class needs no `@dataclass` unless it adds an option. `maker` names
the company that makes the part. AutomationDirect also sells the Fuji
Electric RS4N-DE and the Hammond PH50MLI. `catalog` is the part's short
description, worded from the maker's sheet. The comment above each class
names the sheet and says whether the text is quoted from it or composed
from its cells. The sheets were read on 2026-12-16.
"""

from __future__ import annotations

from ferrule import (
    Bus,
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
from ferrule.hardware.generic import PlcModule, PowerSupply, RelayModule, Transformer

__all__ = ["C0_04THM", "C0_10DD2E_D", "PH50MLI", "PSR_24_120_3", "RS4N_DE"]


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
        # The spec sheet lists one common for Y1-Y6. Sam ruled on 2026-12-04 that its
        # 0.6 A covers all six outputs, although V1 feeds Y1-Y4 and V2 feeds Y5-Y6.
        parts["outputs"] = Group("y", common=("V1", "V2"))
        # The wiring diagram puts V1 and V2 on the + of their supplies, and C0 on
        # the 0 V bus that the loads and the minus of both supplies share. No load
        # current flows through C0. If C0 is not on the other side of the supply
        # that V1 or V2 is on, the reference-supply check reports it.
        parts["outputs_v1"] = Reference("V1", "C0")
        parts["outputs_v2"] = Reference("V2", "C0")
        # The CPU takes its own power from 24vdc and 0V, as the wiring diagram shows.
        # Its draw is the data row logic_draw.
        parts["logic"] = Load("24vdc", Return("0V"), symbol="plc_power")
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
            # The module draws its logic power through the CPU's bus. Its draw is the
            # data row logic_draw, and it counts on the supply that feeds the CPU's logic.
            "logic": Bus("cpu", "logic"),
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


# This composed text follows the wording of the card relay descriptions in "Relays RS Series
# Specifications", page tREL-12, and states the RS4N-DE's ratings from that page:
# https://cdn.automationdirect.com/static/specs/emcardrelays.pdf
class RS4N_DE(RelayModule):
    """A Fuji Electric RS4N-DE card relay module, with four relays and 24 VDC coils (R5-8)."""

    part = "RS4N-DE"
    maker = "Fuji Electric"
    catalog = (
        "Fuji Electric card relay, in-socket mount, finger-safe, 24 VDC coil voltage, 4PST, "
        "(4) N.O., 5A contact rating, screw terminal(s)."
    )


# The sheet has no catalog text for each part. This composed text joins the cells of the
# PSR-24-120-3 row of the selection chart in "PSR Series DC Switching Power Supplies", page
# tPWR-130: https://cdn.automationdirect.com/static/specs/rhinopsr.pdf
class PSR_24_120_3(PowerSupply):
    """An AutomationDirect RHINO PSR supply with a three-phase input and a 24 VDC output (PWS1)."""

    part = "PSR-24-120-3"
    maker = "AutomationDirect"
    catalog = "PSR Series DC switching power supply, 3-phase input, 24 VDC @ 5A/120W"


# The sheet has no catalog text for each part. This composed text joins the title of the table
# and its PH50MLI row in "HPS Imperator 480x240 / 120x25 Control Transformer Specifications",
# page tTXF-10:
# https://cdn.automationdirect.com/static/specs/oldspec/hpsxformers480240mli_2026_09_23.pdf
class PH50MLI(Transformer):
    """A Hammond HPS Imperator 50 VA control transformer (T1)."""

    part = "PH50MLI"
    maker = "Hammond"
    catalog = "HPS Imperator control transformer, 50 VA"
