# ferrule

Control panel wiring as code, the companion to [pyrung](https://pyrung.com).

Write the panel the way the schematic reads. ferrule numbers the wires, places the terminals, checks the circuits, and draws the pages.

```python
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(pump_breaker, pump_starter, pump_overload):
            load(pump)
        with wire(supply_breaker):
            load(power_supply)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(stop.nc, Or(start, pump_starter.aux), pump_overload.trip.nc):
            load(pump_starter)
```

Each row reads left to right, like the schematic. In the last one, 24 V goes through the stop button, then the start button or the seal-in contact, then the overload's trip contact, to the starter's coil. `.nc` picks a normally closed contact, and `ret=` names where the other side of the coil goes. The [Quickstart](https://pyrung.com/ferrule/getting-started/quickstart/) has the whole file, where each device is declared once with its tag.

`ferrule build pump.py` draws the Control sheet like this:

![The Control sheet, with the seal-in contact under the start button](https://raw.githubusercontent.com/ssweber/ferrule/main/docs/images/quickstart-control.svg)

**Start with the [Quickstart](https://pyrung.com/ferrule/getting-started/quickstart/).** You draw this panel, fix one mistake and open the drawing. [Core concepts](https://pyrung.com/ferrule/getting-started/concepts/) covers PLC inputs and outputs, terminals, and devices of your own. The [device pages](https://pyrung.com/ferrule/devices/) show each device type with its US and IEC symbols. The [cheat sheet](https://pyrung.com/ferrule/cheatsheet/) has the words, the contacts, the terminals, the cables and the settings on one page.

## What it does

- **Numbers** the wires. Each page says DRAFT until you run `ferrule lock`. After that, the numbers don't change when you add or delete a row.
- **Checks** for unconnected pins, open circuits, contacts used twice, PLC point and common limits, and loads on the wrong voltage. A check never guesses a connection: it names the line and the fix.
- **Draws** the sheets as one PDF and as SVG pages, in ANSI or IEC symbols, with the pin numbers, wire numbers and cross-references.
- **Lists** the wires, the terminals, the field wiring, the I/O and the parts, as CSV files.
- **Names** each I/O point from the CLICK nickname file of the PLC program, which pyrung writes too.

The examples show how ferrule reads. They are not designs to build from.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Then run:

```bash
uv init --bare --python 3.11 pump
cd pump
uv add ferrule
uv run ferrule init
```

`ferrule init` writes a first drawing and prints the command that draws its pages. The [quickstart](https://pyrung.com/ferrule/getting-started/quickstart/) goes on from there. To use pip, you need Python 3.11 or later. Run `pip install ferrule`, then run `ferrule init` in an empty folder.

## Layout

```
docs/index.md           the first page of the docs site
docs/decisions.md       the rulings that the code can't explain
docs/data-to-enter.md   standards tables read and cited, not yet used by a check
examples/pump/          a pump panel run by a CLICK PLC
examples/tumbler/       a real 9-sheet package and its transcription, the answer key
src/ferrule/            the library
tests/                  tests
```
