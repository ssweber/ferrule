# Research notes

Gathered November 2026. Verify anything here before relying on it.

## Existing tools

- **uniwire** ([PyPI](https://pypi.org/project/uniwire/), [repo](https://github.com/uniwire-dev/uniwire), [uniwire.sh](https://uniwire.sh)). Python, Apache-2.0, alpha (0.1.x, first release Oct 2026), one maintainer. "Electrical diagrams as code" for installations: a power-distribution tree, 53 node types, IEC/French/German rule profiles, single- and multi-line diagrams, wire marking, BOM, MCP server and LLM tooling (`describe`, id-based `patch`, `card`). Format 2.0 draft [UEP-0001](https://uniwire.sh/docs/uep/0001-terminals-and-wires/) adds ports (`KM1#A1`), first-class wires, terminal strips, potentials; port functions include `signal_in`, `signal_out`, `coil`, `earth`, `shield`. Control view (current paths, coil cross-references) is deferred. No ladder/NFPA 79 rendering, no panel layout (a stated non-goal). Good drawing quality; tests audit drawing conventions. Worth contacting: a ladder view and US profile would be a natural contribution.
- **SkyCAD** (skycad.ca). Commercial. Nets (equipotential groups) carry the number shown on the drawing; single wires (physical point-to-point) are generated from nets with "Orient Connections" deciding daisy-chain order. Numbering formats can include sheet and rung/line. Tags freeze individually ("Tag Frozen", Freeze/Thaw); flagging a project "Built" stops renumbering of existing objects.
- **AutoCAD Electrical.** Line-reference wire numbering with suffixes (105, 105A); option to use PLC I/O addresses as wire numbers on I/O points.
- **EPLAN, WSCAD.** Commercial, adding AI (EPLAN Copilot; WSCAD ELECTRIX AI generates cabinet layouts). Community MCP servers exist for EPLAN.
- **QElectroTech.** Open-source desktop editor; XML project format; no agent tooling.
- **PCB-side code tools** (SKiDL, atopile, tscircuit) prove "circuits as code" but don't address panels.
- **WireViz** ([repo](https://github.com/wireviz/WireViz)). YAML → harness/cable drawings via Graphviz. Sheet 9 of the Tumbler package is WireViz output.

## ferrule vs uniwire, side by side

Compared November 2026 against UEP-0001 (format 2.0, draft) and uniwire's Python builder. Tumbler's coil rung in each:

```python
# ferrule
with power(AC_24V_A):
    with wire(R5_8.ch[1]("13"), ~OL1.trip("17")):   load(C1.coil)
```

```json
// uniwire 2.0, written here from the UEP's field shapes (port numbers illustrative)
"wires": [
  {"id": "w1", "from": "T1#X1",   "to": "R5_8#13"},
  {"id": "w2", "from": "R5_8#9",  "to": "OL1#95", "mark": "13"},
  {"id": "w3", "from": "OL1#96",  "to": "C1#A1",  "mark": "17"},
  {"id": "w4", "from": "C1#A2",   "to": "T1#X2"}
]
```

plus node entries declaring each port's function (`contact_nc`, `pair`).

- **ferrule reads as a schematic; uniwire as a netlist.** Series and tees are visible in ferrule's nesting; in uniwire you chase `#port` IDs to rebuild the rung. Contacts are named by meaning (`~OL1.trip`), not by screw.
- **uniwire's Python builder is for distribution** (`with RCD(...): Breaker(...) >> Socket(...)`). It reads as well as ferrule's feeder rows, but has no contacts, coils or PLC I/O; its control view is a non-normative sketch in the UEP.
- **uniwire needs less learning.** Every wire is a from/to pair. ferrule asks you to learn `power`/`wire`, nesting as a tee, `as`, `~` and `.pin()`.
- **Weak spots a controls engineer may trip on in ferrule:** `Or(...)` branches, `~` read as "not", inline wire numbers looking like calls (`C1("L6,L7,L8")`), named points across sheets.
- **Where a wire lands** comes from three places in ferrule: device definitions (which screw: `ch[1]` is RS4N-DE terminals 13 → 9), wire numbers (inline or locked), and `ferrule.lock` (strip terminal, bank clamp, cable core, colour; derived, then kept). uniwire authors all of it on the wire.
- The UEP's full worked control example (a DOL starter) was in a part of the page not read verbatim.

## pyrung (Sam's)

[pyrung.com](https://pyrung.com): ladder logic as Python for AutomationDirect CLICK PLCs. `with rung(cond):` header + instruction body; comma = AND, `Or()`, `And()`, `~Tag` = NC; `branch()` ANDs with parent; boxes with pins chain extra inputs (`.reset()`, `.down()`); tags mapped to CLICK addresses with `TagMap`; pytest, scan-accurate simulation, round-trips CLICK projects via laddercodec; pyclickplc handles Modbus and address/nickname data.

## wiregrid (previous attempt)

`../wiregrid` (Sam's, unreleased): a drawing-first prototype. A tksheet grid is the schematic canvas; devices, functional parts (coil, NO, NC) and pins are immutable records; wires reference pin IDs, never cells; a live CLI drives the GUI. It got as far as one page, generic symbols, routing around symbols and undo. ferrule turns it around: the connections are written as code and the drawing is derived. Worth keeping from it: pin identity separate from placement, association (a contact's owner) separate from nets, and every action drivable without a person at the mouse.

## Wire numbering conventions

No standard mandates one scheme. Common: sequential; line-reference (number from the rung/line where the circuit point starts, suffixes for duplicates); PLC I/O address on I/O wires; named supply rails (24VDC, 0VDC). Whatever the scheme, numbers freeze once the panel is built.

## Parts data (AutomationDirect Konnect-It)

- **KN-T12xxx** feed-through terminal: 26–12 AWG, 20 A, 600 V (UL), 100 kA SCCR, 35 mm DIN; jumpers KN-2J12, KN-3J12, KN-4J12, KN-10J12. [Cut sheet](https://cdn.automationdirect.com/static/specs/cutsheet/KN-T12GRN-25_cutsheet.pdf)
- **KN-10J12** screw-down jumper, 10 pole, 24 A, 750 V, pack of 5. **KN-4J12** 4 pole, pack of 15. [Accessory specs](https://cdn.automationdirect.com/static/specs/konnectacc.pdf)
- **KN-2JCC12** screwless comb jumper, connects under the conductor clamp, pack of 25. Uses one landing point on each terminal it joins (shop experience).
- **KN-T12SP4** common-point feed-through, two connections to two connections, 26–12 AWG, 20 A.
- **KN-TL14SLN / KN-TL14SLP** triple-level sensor blocks for NPN / PNP 3-wire sensors.

## Still to source properly

NFPA 79 ampacity table, NEC 430.250 motor FLA, NEC 430.32 overload settings, CLICK module current limits per point and per common. Enter from current editions and spec sheets.
