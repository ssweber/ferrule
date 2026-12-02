# Tumbler

> **For illustration only.** This example shows how ferrule's language reads. It is not a design for construction: it hasn't been checked against NFPA 79, the NEC, UL 508A or any local code, and the drawing it was transcribed from has known errors (listed below). Don't build, wire, modify or troubleshoot equipment from it. Any real installation needs its own design by a qualified person.

A real 9-sheet control package (`Tumbler_Electrical_Package.pdf`) and its transcription into ferrule (`tumbler.py`). Use it as the answer key: derived outputs should match what the PDF shows, except where the PDF is wrong or silent. Those places are corrected in the transcription and listed below.

Tumbler is a controls retrofit. The old controls were removed, and some of the factory wiring was left in place. The lead colours (`leads=` in `tumbler.py`) document that wiring.

## Sheets

| # | Title | What it exercises |
| --- | --- | --- |
| 1 | Table of Contents | Generated from `Sheet` blocks |
| 2 | AC Power | Two motor feeders (one phase-swapped), breaker feeding PSU and a transformer across two phases |
| 3 | DC & TB Blocks | Generated terminal strips (`show=`) |
| 4 | PLC | Fused tee to two field switches; interposing relay contact; aux feedback; outputs to a relay module |
| 5 | PLC - Therm Card | Thermocouple as a Source |
| 6 | Control | Relay module channels on different commons (24vac-A and 24vdc); overload contacts in coil circuits; wires continuing to other sheets |
| 7 | HMI | Second enclosure; HMI power and ground; horn driven from another sheet |
| 8 | Burner Loop | Long series string across locations; motor speed switch; NC high limits; an ignition control drawn as a relay (call-for-heat input, valve output); factory harness colours |
| 9 | Cables | Generated cable drawings (WireViz) |

## Mistakes in the PDF, corrected in the transcription

ferrule's checks should catch each of these. Since the transcription is corrected, each one becomes a small test that reproduces the mistake.

| Where | What the PDF shows | Corrected to |
| --- | --- | --- |
| Sheets 2, 6 | One contactor under three tags: C1 (poles), R1 (coil), C3 (overload contact); same for C2, R2, C4 | One device each: `C1`, `C1.coil`, `OL1.trip` |
| Sheet 9 vs 4 | Cable ends use old tags: C3-Door, C4-Lint, C13-BurnerLoop for LS1, LS2 and the burner loop | Derived from the rows |
| Sheet 9 vs 7 | cbl2's far end lands on TB5; the HMI panel strip is TB1 | TB5 in the HMI panel |
| Sheet 9 vs 4, 8 | Core colours: sheet 4 says #1 Red/White, #3 Red, #4 Red/Black; sheet 9 draws every core black | Black |
| Sheet 8 | R3's valve output is drawn as a relay contact, and wire 7 into it has no source | Wire 7 is a stand-in, not a real wire. R3's valve output feeds SV1 through one White/Purple wire, number 8 |
| Sheets 4, 7 | HMI1 has power but no comms link to PLC1 | Ethernet |
| Sheet 6 | Overload trip contacts (C3, C4) drawn NC on terminals 97–98, which are the NO pair | 95–96, from the overload's device definition |
| Sheet 4 | LS4, a 3-wire prox, is drawn with two wires and no 0V lead | `Prox3W(...).pin(Return, DC_0V)` |
| Sheet 9 vs 4, 8 | cbl1 has no core for 24 (the sail switch), or for LS4's 0 V and signal (4) | 24 is its own wire, straight to the panel. LS4's 24 V, 0 V and signal are on an M12 cable. The transcription does not model either route yet |
| Sheet 4 | PLC1's GRD terminal is unconnected | Grounded (`.pin(Earth, PE)`); earth pins can't be declared unused |
| Sheet 2 | Motors drawn without a location | On the machine (`MACH`); leads run `direct` to the overloads, the shop default |

## Transcription caveats

- LS1–LS3 are NO limit switches (LS3 is the sail switch); LS4 is a NO 3-wire prox.
- TS1 and TS2 are high limits in the call-for-heat string: closed when cool, written `~TS1`, `~TS2`.
- R3 is an intermittent burner (ignition) control, not a relay. A call for heat goes in, and power for the gas valve comes out. The PDF draws it as a relay. Its other terminals are omitted, as on the PDF.
- TH1 is type J (not on the drawing).
- Ratings (HP, VA, watts) aren't on the drawing and are omitted.
