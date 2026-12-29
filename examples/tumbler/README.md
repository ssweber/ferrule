# Tumbler

> **For illustration only.** This example shows how ferrule's language reads. It is not a design for construction: it hasn't been checked against NFPA 79, the NEC, UL 508A or any local code, and the drawing it was transcribed from has known errors (listed below). Don't build, wire, modify or troubleshoot equipment from it. Any real installation needs its own design by a qualified person.

A real 9-sheet control package (`Tumbler_Electrical_Package.pdf`) and its transcription into ferrule (`tumbler.py`). Use it as the answer key: derived outputs should match what the PDF shows, except where the PDF is wrong or silent. Those places are corrected in the transcription and listed below.

The PDF is the drawing of a 480 V machine. Where its control box is wired in another way than the PDF, the transcription follows the box. A table below lists those places too.

Tumbler is a controls retrofit. The old controls were removed, and some of the factory wiring was left in place. The lead colors (`leads=` in `tumbler.py`) document that wiring.

## Sheets

The sheet numbers in this file and in the comments of `tumbler.py` are the PDF's. The transcription draws sheet 4 on two sheets, "PLC Inputs" (4) and "PLC Outputs" (5). So from the PDF's sheet 5 on, ferrule's number is one higher.

| # | Title | What it exercises |
| --- | --- | --- |
| 1 | Table of Contents | Generated from `Sheet` blocks |
| 2 | AC Power | Incoming feeder on named terminals; two motor feeders from the banks of a strip; breaker feeding PSU and a transformer across two phases |
| 3 | DC & TB Blocks | Feed of two banks; tables of three terminal strips (`show=`) |
| 4 | PLC | Fused tee to two field switches; interposing relay contact; aux feedback; outputs to a relay module; a terminal module on a pre-made cable, with the inputs and the outputs on two sheets |
| 5 | PLC - Therm Card | Thermocouple as a Source |
| 6 | Control | Relay module channels on different commons (24vac-A and 24vdc); overload contacts in coil circuits; wires continuing to other sheets |
| 7 | HMI | Second enclosure; HMI power and ground; horn driven from another sheet |
| 8 | Burner Loop | Long series string across locations; motor speed switch; NC high limits; an ignition control drawn as a relay (call-for-heat input, valve output); factory harness colors |
| 9 | Cables | The drawing of two cables, core by core (`show=`) |

ferrule adds sheet 11, "Devices", which the PDF doesn't have. It holds the boxes of PWS1, AI2 and HMI1. The box of PLC1 stands on "PLC Inputs", and the one of R5-8 on "PLC Outputs".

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
| Sheet 4 | LS4, a 3-wire prox, is drawn with two wires and no 0V lead | `Sensor(...).pin(Return, TB2.N)` |
| Sheet 9 vs 4, 8 | cbl1 has no core for 24 (the sail switch), or for LS4's 0 V and signal (4) | 24 is its own wire, straight to the panel. LS4's 24 V, 0 V and signal are on an M12 cable. The transcription does not model either route yet |
| Sheet 4 | PLC1's GRD terminal is unconnected | Grounded (`.pin(Earth, PE)`); an earth pin can't be a spare |
| Sheet 4 | PLC1's C0 terminal is on 24vdc | 0vdc. The CLICK wiring diagram puts C0 on the 0 V of the output supplies. In the box, C0 is on 0vdc too. ferrule reports C0 on 24vdc as a `reference-supply` error |
| Sheet 2 | Motors drawn without a location | On the machine (`MACH`); leads run `direct` to the overloads, the shop default |

Sheet 6 of the PDF draws R5-8 as one box and prints R5 to R8 beside its contact screws. ferrule draws each coil and each contact in its row, and prints R5 to R8 at both.

## Where the box of the 480 V machine differs from the PDF

The transcription follows the box in each of these places.

| Where | What the PDF shows | What the box has |
| --- | --- | --- |
| Sheet 2 | T1's primary on L11 (H1) and L10 (480v-3) | L12 on H1 and L10 on 480v-3 |
| Sheet 2 | C2 fed with L1, L3, L2 | L1, L2, L3, as C1 is. When a motor turns the wrong way, the shop swaps two of its leads wherever that is easiest. So a swap belongs to one machine and not to the drawing |
| Sheet 4 | The aux contacts of C1 and C2 have 24vdc on 54, and wires 5 and 6 on 53 | 24vdc on 53, and wires 5 and 6 on 54 |
| Sheet 4 | R4's contact on 1 and 2 | 11 and 14 of a relay with one changeover contact |
| Sheet 4 | The wires of the inputs and outputs run straight to PLC1 | They pass a ZL-RTB20 terminal module, `ZL1`. The transcription gives it a ZL-C0-CBL20 cable, the one that AutomationDirect lists for this CPU and this module. Its length, 0.5 m, is a choice of the transcription |
| Sheet 7 | The 0 V wire of the horn AS1 on terminal 2 of the HMI panel strip | TB5-3. The cable from the main panel and HMI1 are on TB5-2 |
| Sheet 7 | No ground terminals on the HMI panel strip | Two ground blocks, `TB5[PE1]` and `TB5[PE2]`. The ground of HMI1 passes the first, and the second is empty |
| Sheet 7 | HMI1's power on pins 1, 2 and 3 | A plug with four places: +, -, PF and ground. PF is empty |

The box also has parts that neither the PDF nor the transcription shows. The grounds of the main panel meet at a lug and a lever connector.

PLC1's own power wires, on its 24vdc and 0V terminals, come straight from PWS1, as on the PDF. Their route is not confirmed from the box.

## Terminals

On the PDF, most marks of a terminal show one of these: its wire number (`15`), its strip (`TB2`), or its strip and terminal number (`TB4 - 2`). A few show a supply's name (`24vdc`). The strip tables on sheets 3, 7 and 8 give the numbers.

ferrule numbers the terminals of TB1, TB2 and TB3, from 1 on each strip. So their numbers differ from those of sheet 3. The wire numbers are those of the PDF. TB4 and TB5 keep the terminal numbers of the PDF.

| Terminals | Wire | Numbers on the PDF |
| --- | --- | --- |
| TB1: 1 and 2, 3 and 4, 5 and 6 | L1, L2, L3 | Sheet 3: 1 and 2, 3 and 30, 31 and 32 |
| TB2: 1 to 6, 7 to 10 | 24vdc, 0vdc | Sheet 3: 8 to 13, 16 to 19 |
| TB3: 1 and 2, 3 to 6 | 24vac-A, 24vac-B | Sheet 3: 21 and 22, 23 to 26 |
| TB4: 1, 2, 3, 4 | 15, 24, 25, 26 | The same. Sheet 8, marks 15, TB4 - 2, 25 and 26, and the TB4 table |
| TB5: 1, 2 and 3, 4 | 24vdc, 0vdc, 16 | The same. Sheet 7, the table of the HMI panel strip |

The terminals of one wire are a bank with a jumper. On TB4, each terminal stands alone.

- Sheet 3 also draws terminals 4 to 7 on TB2, which are empty. The box doesn't have them.
- On TB1, the incoming feeder is on the second terminal of each pair (2, 4 and 6), and CB1 is on the first (1, 3 and 5), as in the box. The feeds of C1 and C2 leave the same terminals. The box doesn't show which feed is on which terminal, so the build chooses.
- On TB2 and TB3, most rows name the bank, and the build chooses the terminal. The PDF gives no terminal for these wires.
- On 24vac-A, the box has one wire on each terminal of TB3: the one from T1 and the one to R5-8. Which wire is on which is not known. The transcription puts the wire to R5-8 on TB3-2.
- PE1 and PE2 are names that the transcription gives to the ground blocks of TB5.
- Sheet 8 draws three wires on TB4-2, from LS3, R4 and MTR2. Sam said on 2026-12-03 that TB4 is a barrier strip, and that each of its terminals accepts four wires.

## Transcription caveats

- LS1–LS3 are NO limit switches (LS3 is the sail switch); LS4 is a NO 3-wire prox.
- TS1 and TS2 are high limits in the call-for-heat string: closed when cool, written `TS1.nc`, `TS2.nc`.
- R3 is an intermittent burner (ignition) control, not a relay. A call for heat goes in, and power for the gas valve comes out. The PDF draws it as a relay. Its other terminals are omitted, as on the PDF.
- TH1 is type J (not on the drawing).
- Each row names the cores that sheet 9 gives it. The colors of the cores are those of sheet 9. In the box of the 480 V machine, the wires of cbl2 at TB5 have the same colors.
- Core 9 of cbl1 is the ground of the machine. Sheet 9 ends it at "ground" and gives no terminal there. Sam said on 2026-12-28 that it is just a ground. So the transcription lands it on a ground terminal of its own. GND is a name that the transcription gives to it.
- The PDF names no part for CB1, C1, C2, OL1, OL2, R4 or HMI1. `tumbler.py` has a part class for each, from the label of the part in the box of the 480 V machine. The ratings are from the maker's sheets, and a comment in each class cites the page. Where a label doesn't give the whole number, the comment says how it was found.
- The aux blocks of C1 and C2 show no part number that can be read, so they stay generic. They have an NO contact on 53-54 and an NC contact on 61-62.
- The PDF names no part for FU1, LS1–LS3, TS1, TS2, TH1, MTR1 or MTR2 either, and they are on the machine and not in the box. The PDF prints labels on them that differ from the standard markings of their generic types. For example, it prints 1-2 on LS1's NO contact, where `LimitSwitch` uses 13-14, 1L1-2T1 on FU1, where `Fuse` uses 1-2, and U, V, W and E on MTR1, where `Motor` uses T1, T2, T3 and PE. So `tumbler.py` declares each of them with a stand-in class, such as `TumblerLimitSwitch`, that maps the pins of its type to the PDF's labels in `labels`.
- The horsepower and the current of the motors aren't on the drawing and are omitted. So the build can't check the ratings of C1, C2, OL1 and OL2 against them.
- The colors in `leads=` are those of the PDF. The factory leads in the box have other colors in places, because they differ from one machine to the next.
- `tumbler.nicknames.csv` is a CLICK nickname file for the I/O points. The PDF prints no names, so its names are stand-ins. `ferrule build tumbler.py --nicknames tumbler.nicknames.csv` prints them in the Name column of the I/O list.
