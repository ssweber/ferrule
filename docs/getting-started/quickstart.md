# Quickstart

Draw a pump panel: a motor starter with stop and start buttons.

## Install

You need Python 3.11 or later, and Git. The `ferrule` on PyPI is only a placeholder, so install from GitHub.

```bash
pip install git+https://github.com/ssweber/ferrule
```

## Draw the panel

Make an empty folder. In it, save this line as `ferrule.toml`. It picks ANSI symbols (`"iec"` picks IEC symbols).

```toml
style = "us"
```

Save the panel beside it as `pump.py`:

```python
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload, PowerSupply, Pushbutton

Project("Pump")

PANEL = Location("Panel")
FIELD = Location("Field")

with PANEL:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail("PE", earth=True)

    PUMP_BREAKER   = Breaker("CB1", "Pump", poles=3)
    SUPPLY_BREAKER = Breaker("CB2", "24V supply", poles=3)
    POWER_SUPPLY   = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V  = POWER_SUPPLY.pos("24vdc"), POWER_SUPPLY.neg("0vdc")

    PUMP_OVERLOAD  = Overload("OL1", "Pump overload")
    PUMP_STARTER   = Contactor("M1", "Pump starter", aux="NO").mount(PUMP_OVERLOAD)
    STOP           = Pushbutton("PB1", "Stop", contacts="NC")
    START          = Pushbutton("PB2", "Start", contacts="NO")

with FIELD:
    PUMP           = Motor("MTR1", "Pump")

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(PUMP_BREAKER, PUMP_STARTER, PUMP_OVERLOAD):  load(PUMP)
        with wire(SUPPLY_BREAKER):                             load(POWER_SUPPLY)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(~STOP, Or(START, PUMP_STARTER.aux), ~PUMP_OVERLOAD.trip):  load(PUMP_STARTER)
```

Declare each device once, with its tag. Then read each row left to right, like the schematic. In the last one, 24 V goes through the stop button, then the start button or the seal-in contact, then the overload's trip contact, to the starter's coil. `~` means a normally closed contact. `ret=` names where the other side of the coil goes.

## Check it

```bash
ferrule check pump.py
```

```text
[unconnected-pin] error
 --> pump.py:24:22
  |
  |  PUMP           = Motor("MTR1", "Pump")
  |                   ^^^^^^^^^^^^^^^^^^^^^ MTR1:PE (Earth) is unconnected
  |
  = hint: connect it with MTR1.pin(Earth, PE); an earth pin can't be a spare

1 error, 0 warnings.
```

The file never says where the motor's ground wire goes, and ferrule doesn't guess a connection. The message points at the line, names the pin and tells you the fix. Hints use the tag, so put the `.pin(...)` on the line that declares `MTR1`:

```python
    PUMP           = Motor("MTR1", "Pump").pin(Earth, PE)
```

Check again. The error is gone, and the last line reads:

```text
0 errors, 0 warnings, 5 info.
```

Each info names a part that has no rating yet. You can draw first and rate the parts later.

## Build it

```bash
ferrule build pump.py
```

Open `pump.page-3.svg` in a browser. This is its top left corner:

![The Control sheet, with the seal-in contact under the start button](../images/quickstart-control.svg)

You wrote one row. ferrule added the pin numbers, the wire numbers and the references: `(2-08)` means sheet 2, line 8. The motor circuit is on sheet 2, in `pump.page-2.svg`. Sheet 1 is kept for a cover, which ferrule doesn't draw.

The build also writes lists for a spreadsheet. `pump.wires.csv` has every wire, from pin to pin, and `pump.bom.csv` has the parts.

`ferrule.lock` holds the wire numbers. Keep it with `pump.py`. When you add a row later, the wires you already labeled keep their numbers.

## Next steps

- [Core concepts](concepts.md): PLC inputs and outputs, named points, terminals, and devices of your own.
- [`examples/pump/pump.py`](../../examples/pump/pump.py): a pump like this one, run by a CLICK PLC.

The examples show how ferrule reads. They are not designs to build from.
