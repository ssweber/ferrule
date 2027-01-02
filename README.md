# ferrule

Write a control panel in Python, the way the schematic reads. ferrule draws it, and you can test it before you wire it.

## Write it

```python
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(pump_breaker, pump_starter, pump_overload):  load(pump)
        with wire(supply_breaker):                             load(power_supply)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(stop.nc, Or(start, pump_starter.aux), pump_overload.trip.nc):  load(pump_starter)
```

Each row reads left to right. In the last one, 24 V goes through the stop button, then the start button or the seal-in contact, then the overload's trip contact, to the starter's coil. `.nc` picks a normally closed contact, and `ret=` names where the other side of the coil goes. The [Quickstart](https://pyrung.com/ferrule/getting-started/quickstart/) has the whole file, where each device is declared once with its tag.

## See it

`ferrule build pump.py` draws the Control sheet like this:

![The Control sheet, with the seal-in contact under the start button](https://raw.githubusercontent.com/ssweber/ferrule/main/docs/images/quickstart-control.svg)

ferrule numbers the wires and finds the cross-references. You never place anything on a page. If you forget a connection that a device needs, such as the ground of a motor, ferrule names the line and the fix. It never guesses a connection.

## Test it

Your tests show what runs and what stops. This is `test_pump.py`, beside `pump.py`:

```python
from ferrule import Panel

from pump import drawing, pump, pump_overload, start, stop


def test_the_pump_runs_until_someone_stops_it():
    with Panel(drawing) as panel:
        panel.press(start)
        assert panel.on(pump)  # the seal-in contact holds it
        panel.press(stop)
        assert not panel.on(pump)


def test_an_overload_stops_the_pump():
    with Panel(drawing) as panel:
        panel.press(start)
        panel.flip(pump_overload)
        assert not panel.on(pump)
```

`drawing` is the `Project("Pump")` of `pump.py`. Run `uv add --dev pytest` once, then `uv run pytest` after each change. In version 0.2.0, take `drawing` out of that import, and add the line `import pump as drawing`.

Leave the seal-in contact out of the drawing, and `ferrule check` finds no error, because it can't know that you wanted one. The first test catches it. It fails, because the pump stops when someone lets go of the start button.

A test follows the wiring. It doesn't run the program of a PLC, so you turn each output on in the test, with `panel.flip(plc.y[1])`. [Test what a panel does](https://pyrung.com/ferrule/getting-started/testing/) shows selectors, timers and limit switches too.

## What you get

- **Drawings:** one PDF, and each page as SVG, in US (ANSI) or IEC symbols, with pin numbers, wire numbers and cross-references.
- **Lists:** the wires, the terminals, the field wiring, the I/O and the parts, as CSV files.
- **Checks:** unconnected pins, contacts used twice, overloaded PLC outputs, loads on the wrong voltage. Each message names the line and the fix.
- **Wire numbers that stay:** each page says DRAFT until you run `ferrule lock`. After that, a wire keeps its number when you add or delete a row.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Then run:

```bash
uv init --bare --python 3.11 pump
cd pump
uv add ferrule
uv run ferrule init
```

`ferrule init` writes a first drawing and prints the command that draws its pages. To use pip, you need Python 3.11 or later. Run `pip install ferrule`, then run `ferrule init` in an empty folder.

## Where to go next

- **Start with the [Quickstart](https://pyrung.com/ferrule/getting-started/quickstart/).** You draw this panel, fix one mistake and open the drawing.
- [Core concepts](https://pyrung.com/ferrule/getting-started/concepts/): PLC inputs and outputs, terminals, cables, and devices of your own.
- [Devices](https://pyrung.com/ferrule/devices/): each device type with its US and IEC symbols.
- [Cheat sheet](https://pyrung.com/ferrule/cheatsheet/): the whole language on one page.
- [A real package of nine sheets](https://github.com/ssweber/ferrule/blob/main/examples/tumbler/tumbler.py), written in ferrule.

The examples show how ferrule reads. They are not designs to build from.

ferrule works with any PLC, or with none. Its companion [pyrung](https://pyrung.com) writes and tests ladder logic in Python.
