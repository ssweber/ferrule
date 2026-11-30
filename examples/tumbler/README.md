# Tumbler

> **For illustration only.** This example shows how ferrule's language reads. It is not a design for construction: it hasn't been checked against NFPA 79, the NEC, UL 508A or any local code, and the drawing it was transcribed from has known errors (listed below). Don't build, wire, modify or troubleshoot equipment from it. Any real installation needs its own design by a qualified person.

A real 9-sheet control package (`Tumbler_Electrical_Package.pdf`) and its transcription into ferrule (`tumbler.py`). Use it as the answer key: derived outputs should match what the PDF shows, except where the PDF itself is inconsistent.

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
| 8 | Burner Loop | Long series string across locations; motor speed switch; relay coil and its contact on one sheet; factory harness colours |
| 9 | Cables | Generated cable drawings (WireViz) |

## Known drift in the PDF (ferrule should catch these)

| Where | What |
| --- | --- |
| Sheets 2, 6 | One contactor under three tags: C1 (poles), R1 (coil), C3 (overload contact); same for C2, R2, C4 |
| Sheet 9 vs 4 | Cable ends use old tags: C3-Door, C4-Lint, C13-BurnerLoop for LS1, LS2 and the burner loop |
| Sheet 9 vs 7 | cbl2's far end lands on TB5; the HMI panel strip is TB1 |
| Sheet 9 vs 4, 8 | Core colours: sheet 4 says #1 Red/White, #3 Red, #4 Red/Black; sheet 9 draws every core black |
| Sheet 8 | Wire 7 into R3's contact has no source (`SOURCE_7` in the transcription is deliberately undefined) |
| Sheets 4, 7 | HMI1 has power but no comms link to PLC1 |

## Transcription caveats

- NO/NC for LS1–LS4 and TS1–TS2 couldn't be read reliably from the symbols; they're written without `~`. Confirm with Sam.
- TH1's thermocouple type isn't on the drawing.
- Ratings (HP, VA, watts) aren't on the drawing and are omitted.
