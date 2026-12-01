# ferrule

Control panel wiring as code, the companion to [pyrung](https://pyrung.com).

Write the panel the way the schematic reads. ferrule derives the wire numbers, terminal banks, I/O list, cross-references and drawings, and checks the result.

```python
with Sheet("PLC inputs"):
    with power(DC_24V):
        with wire(DOOR_SWITCH):                     sense(PLC.x[1])
        with wire(TANK_FLOAT):                      sense(PLC.x[2])
        with wire(PUMP_STARTER.aux):                sense(PLC.x[3])    # pump running

with Sheet("Pump control"):
    with power(DC_24V):
        with wire(PLC.y[1]):                        load(PUMP_RELAY)
        with wire(PUMP_RELAY, ~PUMP_OVERLOAD.trip): load(PUMP_STARTER)
```

Each `with power(...)` is a supply rail and each `with wire(...)` is what the current passes through on the way to a `load()` or a PLC input (`sense()`). `~` takes a device's normally closed contact. The devices and supplies are declared once at the top of the file: [`examples/pump/pump.py`](examples/pump/pump.py) is the whole panel.

**Status:** recording works: `ferrule.record(path)` runs a drawing file and returns what it declared and what each block said. Wire numbering and checks are next. Read [`docs/design.md`](docs/design.md) for the language and [`docs/decisions.md`](docs/decisions.md) for why it looks this way.

## What it does (planned)

- **Derives** wire numbers (frozen once built), terminal banks with jumper bars, the I/O list, cross-references, the BOM.
- **Checks** unconnected pins, open circuits, contacts used twice, PLC point and common limits, supply mismatches, drift between sheets and cables.
- **Calculates** loads, power supply and transformer sizes, wire gauge, breaker ratings, and hands part *selection* to an agent working from your parts history.
- **Draws** ANSI-style sheets: rows, device blocks, feeders. Exports cables to WireViz, connections to uniwire, I/O to pyrung's TagMap.

## Layout

```
docs/design.md          the language and class model
docs/decisions.md       decisions made and alternatives rejected
docs/research.md        landscape: uniwire, SkyCAD, pyrung, WireViz, parts data
examples/pump/          the small panel in this README
examples/tumbler/       a real 9-sheet package: transcription (the answer key); the PDF is local only
parts/                  parts history and selection preferences
src/ferrule/            the library
tests/                  tests
```

The examples are for illustration only. They show how the language reads and are not designs to build from.
