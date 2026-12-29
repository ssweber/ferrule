"""Give the text of Tumbler with the rows of PLC1 on one sheet.

This file imports no other test module, so each of them can import it.
"""

from __future__ import annotations

from pathlib import Path


def tumbler_with_one_plc_sheet() -> str:
    """Return Tumbler with the rows of PLC1 on one sheet, 4, and no terminal module, as the PDF draws them.

    Its later sheets have the numbers of the PDF. The tests use it for a
    page with two groups of a card, whose wires end at the pins of the card.
    Each sheet lists the devices drawn as blocks that its rows use, so
    there is no sheet "Devices".
    """
    text = (Path(__file__).parent.parent / "examples/tumbler/tumbler.py").read_text(
        encoding="utf-8"
    )
    for row, bare in (
        (
            '    ZL1  = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])'
            "   # the terminal module in the box. The PDF leaves it out\n",
            "",
        ),
        ('with Sheet("PLC Inputs", show=[PLC1]):', 'with Sheet("PLC", show=[PLC1, R5_8]):'),
        ('with Sheet("PLC Outputs", show=[R5_8]):\n    with power(TB2.P):\n', ""),
        ('with Sheet("AC Power"):', 'with Sheet("AC Power", show=[PWS1]):'),
        ('with Sheet("PLC - Therm Card"):', 'with Sheet("PLC - Therm Card", show=[AI2]):'),
        ('with Sheet("Control"):', 'with Sheet("Control", show=[R5_8]):'),
        ('with Sheet("HMI"):', 'with Sheet("HMI", show=[HMI1]):'),
    ):
        assert text.count(row) == 1, row
        text = text.replace(row, bare)
    return text
