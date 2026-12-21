# ferrule

Control panel wiring as code, the companion to [pyrung](https://pyrung.com).

Write the panel the way the schematic reads. ferrule numbers the wires, places the terminals, checks the circuits, and draws the pages.

```python
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload, PowerSupply, Pushbutton

Project("Pump")

panel = Location("Panel")
field = Location("Field")

with panel:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")

    pump_breaker = Breaker("CB1", "Pump", poles=3)
    supply_breaker = Breaker("CB2", "24V supply", poles=3)
    power_supply = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V = power_supply.pos("24vdc"), power_supply.neg("0vdc")

    pump_overload = Overload("OL1", "Pump overload")
    pump_starter = Contactor("M1", "Pump starter", aux="NO").mount(pump_overload)
    stop = Pushbutton("PB1", "Stop", contacts="NC")
    start = Pushbutton("PB2", "Start", contacts="NO")

with field:
    pump = Motor("MTR1", "Pump").pin(Earth, PE)

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(pump_breaker, pump_starter, pump_overload):
            load(pump)
        with wire(supply_breaker):
            load(power_supply)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(~stop, Or(start, pump_starter.aux), ~pump_overload.trip):
            load(pump_starter)
```

Declare each device once, with its tag. Then each row reads left to right, like the schematic: 24 V goes through the stop button, then the start button or the seal-in contact, then the overload's trip contact, to the starter's coil. `~` means a normally closed contact, and `ret=` names where the other side of the coil goes.

`ferrule build pump.py` draws the Control sheet like this:

![The Control sheet, with the seal-in contact under the start button](docs/images/quickstart-control.svg)

**Start with the [Quickstart](docs/getting-started/quickstart.md).** You draw this panel, fix one mistake and open the drawing. [Core concepts](docs/getting-started/concepts.md) covers PLC inputs and outputs, terminals, and devices of your own.

## What it does

- **Numbers** the wires and keeps the numbers in `ferrule.lock`, so they don't change when you add a row.
- **Checks** for unconnected pins, open circuits, contacts used twice, PLC point and common limits, and loads on the wrong voltage. A check never guesses a connection: it names the line and the fix.
- **Draws** each sheet as an SVG page, in ANSI or IEC symbols, with the pin numbers, wire numbers and cross-references.
- **Lists** the wires, the terminals, the field wiring, the I/O and the parts, as CSV files.
- **Names** each I/O point from the CLICK nickname file of the PLC program, which pyrung writes too.

There is no PDF yet. The examples show how ferrule reads. They are not designs to build from.

## Install

You need Python 3.11 or later, and Git. The `ferrule` on PyPI is only a placeholder, so install from GitHub:

```bash
pip install git+https://github.com/ssweber/ferrule
```

## Layout

```
docs/index.md           the user docs start here
docs/decisions.md       the rulings that the code can't explain
docs/data-to-enter.md   standards tables read and cited, not yet used by a check
examples/pump/          a pump panel run by a CLICK PLC
examples/tumbler/       a real 9-sheet package and its transcription, the answer key
src/ferrule/            the library
tests/                  tests
```
