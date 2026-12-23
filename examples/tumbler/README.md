# Tumbler

> **For illustration only.** This example shows how ferrule's language reads. It is not a design for construction: it hasn't been checked against NFPA 79, the NEC, UL 508A or any local code, and the drawing it was transcribed from has known errors (listed below). Don't build, wire, modify or troubleshoot equipment from it. Any real installation needs its own design by a qualified person.

A real 9-sheet control package (`Tumbler_Electrical_Package.pdf`) and its transcription into ferrule (`tumbler.py`). Use it as the answer key: derived outputs should match what the PDF shows, except where the PDF is wrong or silent. Those places are corrected in the transcription and listed below.

Tumbler is a controls retrofit. The old controls were removed, and some of the factory wiring was left in place. The lead colors (`leads=` in `tumbler.py`) document that wiring.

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
| 8 | Burner Loop | Long series string across locations; motor speed switch; NC high limits; an ignition control drawn as a relay (call-for-heat input, valve output); factory harness colors |
| 9 | Cables | Generated cable drawings (WireViz) |

## Mistakes in the PDF, corrected in the transcription

ferrule's checks should catch each of these. Since the transcription is corrected, each one becomes a small test that reproduces the mistake.

| Where | What the PDF shows | Corrected to |
| --- | --- | --- |
| Sheets 2, 6 | One contactor under three tags: C1 (poles), R1 (coil), C3 (overload contact); same for C2, R2, C4 | One device each: `C1`, `C1.coil`, `OL1.trip` |
| Sheet 9 vs 4 | Cable ends use old tags: C3-Door, C4-Lint, C13-BurnerLoop for LS1, LS2 and the burner loop | Derived from the rows |
| Sheet 9 vs 7 | cbl2's far end lands on TB5; the HMI panel strip is TB1 | TB5 in the HMI panel |
| Sheet 9 vs 4, 8 | Core colors: sheet 4 says #1 Red/White, #3 Red, #4 Red/Black; sheet 9 draws every core black | Black |
| Sheet 9 vs 8 | Sheet 9 labels cbl1 core 5 `R7` at the panel, and R7's output is wire 15. Sheet 8 marks wire 26 `#5 Blue` | Sam ruled that core 5 is wire 26 |
| Sheet 8 | R3's valve output is drawn as a relay contact, and wire 7 into it has no source | Wire 7 is a stand-in, not a real wire. R3's valve output feeds SV1 through one White/Purple wire, number 8 |
| Sheets 4, 7 | HMI1 has power but no comms link to PLC1 | Ethernet |
| Sheet 6 | Overload trip contacts (C3, C4) drawn NC on terminals 97–98, which are the NO pair | 95–96, from the overload's device definition |
| Sheet 4 | LS4, a 3-wire prox, is drawn with two wires and no 0V lead | `Sensor(...).pin(Return, DC_0V)` |
| Sheet 9 vs 4, 8 | cbl1 has no core for 24 (the sail switch), or for LS4's 0 V and signal (4) | 24 is its own wire, straight to the panel. LS4's 24 V, 0 V and signal are on an M12 cable. The transcription does not model either route yet |
| Sheet 4 | PLC1's GRD terminal is unconnected | Grounded (`.pin(Earth, PE)`); an earth pin can't be a spare |
| Sheet 4 | PLC1's C0 terminal is on 24vdc | 0vdc. The CLICK wiring diagram puts C0 on the 0 V of the output supplies. ferrule reports C0 on 24vdc as a `reference-supply` error |
| Sheet 2 | Motors drawn without a location | On the machine (`MACH`); leads run `direct` to the overloads, the shop default |

Sheet 6 of the PDF draws R5-8 as one box and prints R5 to R8 beside its contact screws. ferrule draws each coil and each contact in its row, and prints R5 to R8 at both.

## Terminals

The rows name some of the terminals that the PDF shows. On the PDF, most marks of a terminal show one of these: its wire number (`15`), its strip (`TB2`), or its strip and terminal number (`TB4 - 2`). A few show a supply's name (`24vdc`). The strip tables on sheets 7 and 8 give the numbers.

| Terminal | Wire | PDF |
| --- | --- | --- |
| `TB4[1]`, `TB4[2]`, `TB4[3]`, `TB4[4]` | 15, 24, 25, 26 | Sheet 8, marks 15, TB4 - 2, 25 and 26, and the TB4 table |
| `TB5.V24` (TB5-1), `TB5.T16` (TB5-4) | 24vdc, 16 | Sheet 7, marks 24vdc and 16, and the table of the HMI panel strip |

Sheet 8 draws three wires on TB4-2, from LS3, R4 and MTR2. Sam said on 2026-12-03 that TB4 is a barrier strip, and that each of its terminals accepts four wires.

These terminals are on the PDF, and the rows do not name them yet:

- **TB5-2 and TB5-3.** They are jumpered. Sheet 7 lands AS1's 0 V wire on TB5-2 (printed `TB1 - 2`), and a row cannot choose a terminal inside a bank. HMI1's 0 V wire is marked `TB1` with no number.
- **TB1, TB2 and TB3.** Sheet 3 numbers their terminals 1, 2, 3, 30, 31, 32 (TB1), 4 to 13 and 16 to 19 (TB2), and 21 to 26 (TB3). ferrule numbers the terminals of each strip from 1 with no gaps.
- **Marks with no strip.** `24vdc` at R5-8 pin 16 (sheet 6) and `24vac-B` at R4 A2 (sheet 8) show only a supply's name.

## Transcription caveats

- LS1–LS3 are NO limit switches (LS3 is the sail switch); LS4 is a NO 3-wire prox.
- TS1 and TS2 are high limits in the call-for-heat string: closed when cool, written `~TS1`, `~TS2`.
- R3 is an intermittent burner (ignition) control, not a relay. A call for heat goes in, and power for the gas valve comes out. The PDF draws it as a relay. Its other terminals are omitted, as on the PDF.
- TH1 is type J (not on the drawing).
- The PDF names no part for CB1, FU1, LS1–LS3, TS1, TS2, R4, HMI1, TH1, MTR1 or MTR2, and it prints labels on them that differ from the standard markings of their generic types. For example, the PDF prints 1-2 on LS1's NO contact, where `LimitSwitch` uses 13-14, 1L1-2T1 on FU1, where `Fuse` uses 1-2, and U, V, W and E on MTR1, where `Motor` uses T1, T2, T3 and PE. So `tumbler.py` declares each of them with a stand-in class, such as `TumblerLimitSwitch`, that maps the pins of its type to the PDF's labels in `labels`. The class of R4 gives the numbers of its contact in `contacts={"1..2": "NO"}` instead, because `labels` renames no contact of a relay.
- The PDF names no part for C1 and C2 either. Their stand-in class, `TumblerContactor`, states the draw of a WEG CWB coil, 7.5 VA sealed and 75 VA inrush, so that the build can check T1.
- Ratings (HP, VA, watts) aren't on the drawing and are omitted.
- `tumbler.nicknames.csv` is a CLICK nickname file for the I/O points. The PDF prints no names, so its names are stand-ins. `ferrule build tumbler.py --nicknames tumbler.nicknames.csv` prints them in the Name column of the I/O list.
