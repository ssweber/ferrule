"""Device types for AutomationDirect parts: the CLICK PLC CPUs and modules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ferrule import (
    Bus,
    Decl,
    Device,
    Each,
    Earth,
    Faces,
    Group,
    Host,
    Input,
    Joins,
    Load,
    Pin,
    Port,
    Reference,
    Return,
    Through,
)

__all__ = ["Click"]


def _c0_10dd2e_d() -> dict[str, Decl]:
    parts: dict[str, Decl] = {}
    for n in range(1, 9):
        parts[f"x[{n}]"] = Input(f"X{n}", symbol="plc_input")
    # V1 feeds Y1-Y4 and V2 feeds Y5-Y6, as the CLICK wiring diagram shows.
    for n in range(1, 7):
        parts[f"y[{n}]"] = Through("V1" if n <= 4 else "V2", f"Y{n}", symbol="plc_output")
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


def _c0_04thm() -> dict[str, Decl]:
    # The wiring diagram shows cable shields landed on the three COM terminals.
    # A thermocouple uses only TCn+ and TCn-.
    return {
        # The module draws its logic power through the CPU's bus. Its draw is the
        # data row logic_draw, and it counts on the supply that feeds the CPU's logic.
        "logic": Bus("cpu", "logic"),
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
# The terminals on each face of the figure. A part number with no entry draws every terminal
# down one face. Nobody has read the faces of the C0-04THM from its spec sheet yet.
_CLICK_FACES = {
    # The order of the terminals is from the C0-10DD2E-D spec sheet, page 1 (tCLP-97):
    # https://cdn.automationdirect.com/static/specs/c010dd2ed.pdf. Its front view puts all 20
    # I/O terminals on one connector down the right edge. The 4-pin 24 VDC connector is on the
    # bottom of the unit (the same PDF, page 8, tCLP-18). The figure does not follow the unit
    # for the I/O terminals: it puts the inputs on its left and the outputs on its right. Sam
    # chose that for the drawing, because people read inputs on the left and outputs on the
    # right. The Ethernet port goes on the left, after the inputs.
    "C0-10DD2E-D": Faces(
        west="C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 ETH",
        east="V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0",
        south="24vdc 0V GRD",
    ),
}


@dataclass(kw_only=True)
class Click(Device):
    """An AutomationDirect CLICK CPU or module, chosen by `part=` (PLC1, AI2).

    `cpu=` names the CPU that a module plugs into, as in
    `Click("AI2", part="C0-04THM", cpu=PLC1)`. A module needs it, and a CPU
    takes none.

    The PDF prints the input and output labels in lower case (x1, y1). The
    type uses X1 and Y1, as tumbler.py writes them.
    """

    drawn_as = "block"
    # Each type that is chosen by part number narrows `part` to the numbers it knows.
    part: Literal["C0-10DD2E-D", "C0-04THM"]  # ty: ignore[incompatible-mutable-override]
    cpu: Device | None = Host()

    x = Each()
    y = Each()
    tc = Each()

    def define(self) -> dict[str, Decl]:
        # The terminals come first, so the pins keep the order the drawing shows.
        # A subclass's own declarations come after them. A pin that the subclass
        # repeats keeps its place among the terminals.
        terminals: dict[str, Decl] = {t: Pin(t) for t in _CLICK_TERMINALS[self.part]}
        return terminals | super().define() | _CLICK_PARTS[self.part]()

    def sides(self) -> Faces:
        return _CLICK_FACES.get(self.part, Faces())
