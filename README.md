# ferrule

Control panel wiring as code, the companion to [pyrung](https://pyrung.com).

Write the panel the way the schematic reads. ferrule derives the wire numbers, terminal banks, I/O list, cross-references and drawings, and checks the result.

```python
with Sheet("PLC"):
    with power(P24):
        with wire(FU1("20")):
            with wire(LS1("1")):        sense(PLC1.x[1])
            with wire(LS2("2")):        sense(PLC1.x[2])
        with wire(C1.aux("5")):         sense(PLC1.x[5])

        with wire(PLC1.y[1]("9")):      load(R5_8.coil[1])

with Sheet("Control"):
    with power(ACA):
        with wire(R5_8.ch[1]("13"), ~OL1.trip("17")):   load(C1.coil)
```

**Status:** design in progress, implementation not started. Read [`docs/design.md`](docs/design.md) for the language and [`docs/decisions.md`](docs/decisions.md) for why it looks this way.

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
examples/tumbler/       a real 9-sheet package: transcription (the answer key); the PDF is local only
parts/                  parts history and selection preferences
src/ferrule/            the library (empty)
tests/                  tests
```

The examples are for illustration only. They show how the language reads and are not designs to build from.
