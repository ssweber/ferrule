# ferrule

Control panel wiring as code, the companion to [pyrung](https://pyrung.com).

Write the panel the way the schematic reads. ferrule derives the wire numbers, terminal positions, I/O list, cross-references and drawings, and checks the result.

```python
with Sheet("PLC inputs"):
    with power(DC_24V):
        with wire(door_switch):                     sense(plc.x[1])
        with wire(tank_float):                      sense(plc.x[2])
        comment("Pump running")
        with wire(pump_starter.aux):                sense(plc.x[3])

with Sheet("Pump control"):
    with power(DC_24V, ret=DC_0V):
        with wire(plc.y[1]):                        load(pump_relay)
        with wire(pump_relay, ~pump_overload.trip): load(pump_starter)
```

`DC_24V` is the positive output of a 24 V power supply, and `plc` is a CLICK PLC. Each `with power(...)` starts from a supply. Each `with wire(...)` lists the devices the current passes through, in order, on its way to a `load()` or to a PLC input (`sense()`). `ret=DC_0V` names the return rail, so the coils of the relay and the starter return to 0 V. `~pump_overload.trip` is the overload's normally closed contact. `comment()` describes the next row on the drawing; a `#` comment stays in the code. The file declares each device once, at the top: [`examples/pump/pump.py`](examples/pump/pump.py) is the whole panel, including its power sheet.

**Start with the [Quickstart](docs/getting-started/quickstart.md).** You draw a motor starter, fix one mistake and open the drawing. [Core concepts](docs/getting-started/concepts.md) covers the rest.

**Status:** recording, the build, wire numbering, the lock, the checks and the calculations work. `ferrule check` reports the findings, and `ferrule build` also writes the pages as SVG files, the lists and `ferrule.lock`. There is no PDF yet.

## What it does (planned)

- **Derives** wire numbers (frozen once built), terminal positions, the I/O list, cross-references, the BOM.
- **Checks** unconnected pins, open circuits, contacts used twice, PLC point and common limits, supply mismatches, drift between sheets and cables.
- **Calculates** loads, power supply and transformer sizes, wire gauge, breaker ratings, and hands part *selection* to an agent working from your parts history.
- **Draws** ANSI-style sheets: rows, device blocks, feeders, and cables on the schematic.
- **Names** each I/O point from the PLC program's CLICK nickname file, which pyrung writes too.

## Layout

```
docs/index.md           the user docs start here
docs/decisions.md       the rulings that the code can't explain
docs/data-to-enter.md   standards tables read and cited, not yet used by a check
examples/pump/          the small panel in this README
examples/tumbler/       a real 9-sheet package: transcription (the answer key); the PDF is local only
src/ferrule/            the library
tests/                  tests
```

The examples are for illustration only. They show how the language reads and are not designs to build from.
