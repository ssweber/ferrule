"""Give the text of Tumbler with the rows of PLC1 on one sheet.

This file imports no other test module, so each of them can import it.
"""

from __future__ import annotations

from pathlib import Path


def tumbler_with_one_plc_sheet() -> str:
    """Return Tumbler with the rows of PLC1 on one sheet, 4, and no terminal module, as the PDF draws them.

    Its later sheets have the numbers of the PDF. The tests use it for a
    page with two groups of a card, whose wires end at the pins of the card.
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
        ('with Sheet("PLC Inputs"):', 'with Sheet("PLC"):'),
        ('with Sheet("PLC Outputs"):\n    with power(TB2.P):\n', ""),
    ):
        assert text.count(row) == 1, row
        text = text.replace(row, bare)
    return text
