# Quickstart

Draw a pump panel: a motor starter with stop and start buttons.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Then make a folder for the drawing and add ferrule to it:

```bash
uv init --bare --python 3.11 pump
cd pump
uv add ferrule
```

uv installs Python if you have no 3.11 or later.

uv writes the version of ferrule in `uv.lock`. Keep that file and `pyproject.toml` with the drawing. The drawing then stays on that version, and a newer ferrule can't change its pages. To move to a newer version, run `uv lock --upgrade`.

To use pip instead, you need Python 3.11 or later. Run `pip install ferrule`, make an empty folder, and leave `uv run` out of the commands below.

## Start a project

Run this in the new folder:

```bash
uv run ferrule init
```

Type `Pump` as the name of the package, and press Enter at each other question. The command writes two files. `ferrule.toml` sets [the look of the pages](look.md). This line picks US symbols:

```toml
style = "us"
```

`pump.py` is a first drawing. Draw its pages with the first command that `ferrule init` prints:

```bash
uv run ferrule build pump.py
```

Open `pump.package.pdf`. It has a cover and one page, with a relay, two buttons and a light.

## Draw the panel

Replace the text of `pump.py` with this panel:

```python
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload, PowerSupply, Pushbutton

drawing = Project("Pump")

panel = Location("Panel")
field = Location("Field")

with panel:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")

    pump_breaker   = Breaker("CB1", "Pump", poles=3)
    supply_breaker = Breaker("CB2", "24V supply", poles=3)
    power_supply   = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V  = power_supply.pos("24vdc"), power_supply.neg("0vdc")

    pump_overload  = Overload("OL1", "Pump overload")
    pump_starter   = Contactor("M1", "Pump starter", aux="NO").mount(pump_overload)
    stop           = Pushbutton("PB1", "Stop", contacts="NC")
    start          = Pushbutton("PB2", "Start", contacts="NO")

with field:
    pump           = Motor("MTR1", "Pump")

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(pump_breaker, pump_starter, pump_overload):  load(pump)
        with wire(supply_breaker):                             load(power_supply)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(stop.nc, Or(start, pump_starter.aux), pump_overload.trip.nc):  load(pump_starter)
```

Declare each device once, with its tag. Then read each row left to right, like the schematic. In the last one, 24 V goes through the stop button, then the start button or the seal-in contact, then the overload's trip contact, to the starter's coil. `.nc` picks a normally closed contact. `ret=` names where the other side of the coil goes.

## Check it

```bash
uv run ferrule check pump.py
```

```text
[unconnected-pin] error
 --> pump.py:24:22
  |
  |  pump           = Motor("MTR1", "Pump")
  |                   ^^^^^^^^^^^^^^^^^^^^^ MTR1:PE (Earth) is unconnected
  |
  = hint: connect it with pump.pin(Earth, PE); an earth pin can't be a spare

1 error, 0 warnings.
```

The file never says where the motor's ground wire goes, and ferrule doesn't guess a connection. The message names the line, the pin and the fix. Put the `.pin(...)` on the line that declares the pump:

```python
    pump           = Motor("MTR1", "Pump").pin(Earth, PE)
```

Check again. The error is gone, and the last line reads:

```text
0 errors, 0 warnings, 5 info.
```

Each info says that a part has no rating yet. You can draw first and rate the parts later.

## Build it

```bash
uv run ferrule build pump.py
```

`pump.package.pdf` has all the pages, to print or to send. Each page is also an SVG file. Open `pump.page-3.svg` in a browser. This is its top left corner:

![The Control sheet, with the seal-in contact under the start button](../images/quickstart-control.svg)

You wrote one row. ferrule added the pin numbers, the wire numbers and the references: `(2-08)` means sheet 2, line 8. The list to the right of a coil has a line for each contact that the coil moves, with its pins and the place where it is drawn. A contact with no reference is free. The reference under a contact points back to its coil. The motor circuit is on sheet 2, in `pump.page-2.svg`. Sheet 1 is [the cover](concepts.md#the-cover), in `pump.page-1.svg`.

The build also writes lists for a spreadsheet. `pump.wires.csv` has every wire, from pin to pin, with its color, and `pump.bom.csv` has the parts.

## Lock the wire numbers

Each page and `pump.wires.csv` say DRAFT, because the wire numbers still change when you add or delete a row. When the drawing is right, and before you print markers, lock them:

```bash
uv run ferrule lock pump.py
```

This writes the numbers to `pump.ferrule.lock`, and the pages and lists again, without DRAFT. Keep the lock with `pump.py`, and wires keep their numbers from now on. [Core concepts](concepts.md#lock-the-wire-numbers) says what happens when you change a locked drawing.

## Next steps

- [Core concepts](concepts.md): PLC inputs and outputs, named points, terminals, and devices of your own.
- [`examples/pump/pump.py`](../../examples/pump/pump.py): a pump like this one, run by a CLICK PLC.

The examples show how ferrule reads. They are not designs to build from.
