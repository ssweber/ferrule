# ferrule

Write a control panel in Python, the way the schematic reads. ferrule draws it, and you can test it before you wire it.

```python
from ferrule import *
from ferrule.hardware.generic import Fuse, Horn, Pushbutton

with Location("Panel"):
    L, N   = Rail.supply("L", neutral="N", volts="120vac")
    fuse   = Fuse("FU1")
    button = Pushbutton("PB1", "Call", contacts="NO")
    horn   = Horn("AH1", "Dock horn")

with Sheet("Dock horn"):
    with power(L, ret=N):
        with wire(fuse, button):  load(horn)
```

![One row: the fuse, the button and the horn, from L to N](images/index-horn.svg)

Read the last line like the drawing: from L, through the fuse and the button, to the horn. `ret=N` takes the other side of the horn back to N.

**Start with the [Quickstart](getting-started/quickstart.md).** You draw a motor starter, fix one mistake and open the drawing.

## How it works

**You write what connects.** Each device is declared once. Each row says what the current passes through and what it ends on.

**ferrule works out the rest.** It adds the wire numbers, pin numbers, cross-references, terminals, wire list, I/O list and parts list. You never place anything on a page.

**It never guesses a connection.** If you forget a connection that a device needs, ferrule names the line and the fix. A contact that no row uses stays spare.

**Your tests show what runs and what stops.** Press a button or trip an overload in a test, and look at what has power. [Test what a panel does](getting-started/testing.md) shows how.

**Wire numbers stay put.** While you draw, the numbers follow the rows, and each page says DRAFT. Run `ferrule lock`, and a wire keeps its number when you change the rows around it.

## Where to go

1. [Quickstart](getting-started/quickstart.md): a pump panel, from an empty folder to a drawing.
2. [Core concepts](getting-started/concepts.md): the rest of the vocabulary, on a conveyor with a CLICK PLC.
3. [The look of the pages](getting-started/look.md): US and IEC symbols, which way the circuits run, the borders and the paper.
4. [Common circuits](getting-started/circuits.md): a control transformer, a reversing starter, an emergency stop with a safety relay, a solenoid valve, and a device type with several parts.
5. [Test what a panel does](getting-started/testing.md): push a button in a test, and look at what has power.
6. [Cheat sheet](cheatsheet.md): the words, the contacts, the terminals, the cables and the settings on one page, to keep open while you write.
7. [Devices](https://pyrung.com/ferrule/devices/): each device type, with its declaration, its rows and its US and IEC symbols.
8. [`examples/tumbler/tumbler.py`](../examples/tumbler/tumbler.py): a real package of nine sheets.

ferrule is the companion to [pyrung](https://pyrung.com), which writes and tests the ladder logic. The examples are not designs to build from.
