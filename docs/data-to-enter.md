# Standards data not yet in the code

These tables were read from their sources and recorded, but no check uses them yet. Each is entered into `src/ferrule/data/` when the check that needs it is built. NFPA and NEC notes are in our own words.

## Branch short-circuit protection: NEC Table 430.52(C)(1)

Source: NEC 2026 Table 430.52(C)(1) (viewer page 400, printed 70-397), first read from NEC 2023 (viewer page 353), both on 2026-12-04. Every percentage is the same. The row labels below are the 2023 ones, shortened. NEC 2026 extends the 800 % and 1100 % squirrel-cage rows to Design C motors and adds Design BE and CE motors to the 1100 % row.

| Motor type | Non-time-delay fuse | Dual-element (time-delay) fuse | Instantaneous-trip breaker | Inverse-time breaker |
|---|---|---|---|---|
| Single-phase | 300 | 175 | 800 | 250 |
| AC polyphase, other than wound-rotor | 300 | 175 | 800 | 250 |
| Squirrel cage, not Design B high-efficiency | 300 | 175 | 800 | 250 |
| Design B high-efficiency | 300 | 175 | 1100 | 250 |
| Synchronous (note 3) | 300 | 175 | 800 | 250 |
| Wound-rotor | 150 | 150 | 800 | 150 |
| DC (constant voltage) | 150 | 150 | 250 | 150 |

Notes:
- 430.54 has exceptions to these values.
- 1: the non-time-delay column also covers time-delay Class CC fuses.
- 2: the inverse-time column also covers non-adjustable inverse-time breakers that may be modified per 430.52(C)(1)(a) and (C)(1)(b).
- 3: low-torque, low-speed synchronous motors (about 450 rpm or lower) that start unloaded don't need a fuse or breaker above 200% of FLC.

## NFPA 79 conductor colours, 13.2.x

Source: NFPA 79 2024, section 13.2, read on 2026-12-04 (NFPA free access, viewer page 50, printed page 79-47).

| Conductor role | Colour (and any stripe) | Clause | Must or may |
|---|---|---|---|
| Equipment grounding (PE) | Green, with or without yellow stripes; or green-and-yellow | 13.2.2.1 | must; reserved for PE |
| Grounded AC (neutral) | White, grey, or three white stripes on another colour (not green, blue or orange) | 13.2.3.1 | must |
| Grounded DC | White with a blue stripe | 13.2.3.2(1) | must |
| Grounded, left live with the disconnect off | White with an orange stripe | 13.2.3.2(2) | must |
| Ungrounded AC, left live with the disconnect off | Orange | 13.2.4.1(1) | must; reserved for this |
| Ungrounded DC, left live with the disconnect off | Orange with a blue stripe | 13.2.4.1(2) | must; reserved for this |
| Ungrounded AC and DC, power | Black | 13.2.4.3(1) | may |
| Ungrounded AC, control | Red | 13.2.4.3(2) | may |
| Ungrounded DC, control | Blue | 13.2.4.3(3) | may |

Notes:
- 13.2.1.1: every conductor is identified at each termination by a number, letter, colour or a mix, matching the drawings. Wiring inside a bought, fully wired device needs no more.
- 13.2.1.2: wire numbers are Arabic numerals; letters are Roman, either case.
- PE exceptions: green may be used for other things in a multiconductor cable under 50 V or Class 2 (13.2.2.1 Exception 1); any colour may be PE if marked at every access point (Exception 2); a grounded control circuit may use green, or a bare wire, from the transformer to the panel's ground terminal (Exception 3). Where PE is plain by its shape, such as a braid, no colour is needed but the ends carry the ground symbol or green (13.2.2.2).
- Orange exceptions: wiring inside a bought, fully wired device; and insulation not made in that colour, such as high-temperature wire (13.2.4.1 Exceptions 1 and 2).
- 13.2.4.2: a colour runs the whole length of the wire, by insulation or by colour markers. Multiconductor cable may be reidentified at installation.
- 13.2.3 Exception 2: where the required colours are too restrictive for a machine, other identification at selected places is allowed, such as colour coding, marking tape or tagging, posted inside the main panel.
- 13.2.4.4: any scheme other than 13.2.4.3 must be posted inside the main panel.
- Sam decided on 2026-12-04 that the shop uses the allowed NFPA 79 colours as well as the required ones: black for power, red for AC control and blue for DC control. The colour check, when it is built, will only warn.
- Black, red and blue are allowed, not required. Tumbler keeps factory lead colours in places (see `examples/tumbler/README.md`).

## Contactor sizes from a maker's catalog (NEMA)

Source: Schneider Electric (Square D) Digest Plus, Starters Type S, Class 8536, tables "3-Pole Polyphase, 600 Vac Maximum" and "2-Pole Single Phase, 600 Vac Maximum" (productinfo.se.com), read on 2026-12-04. The page cites catalog 8502CT9701.

| NEMA size | Continuous A | HP 3-ph 200 V | HP 3-ph 230 V | HP 3-ph 460 V | HP 3-ph 575 V | HP 1-ph 115 V | HP 1-ph 230 V |
|---|---|---|---|---|---|---|---|
| 00 | 9 | 1.5 | 1.5 | 2 | 2 | 1/3 | 1 |
| 0 | 18 | 3 | 3 | 5 | 5 | 1 | 2 |
| 1 | 27 | 7.5 | 7.5 | 10 | 10 | 2 | 3 |
| 1P | 36 | — | — | — | — | 3 | 5 |
| 2 | 45 | 10 | 15 | 25 | 25 | 3 | 7-1/2 |
| 3 | 90 | 25 | 30 | 50 | 50 | — | — |
| 4 | 135 | 40 | 50 | 100 | 100 | — | — |

- Size 1P is single-phase only. Sizes 3 and 4 have no single-phase rating in this catalog.
- The catalog goes on: size 5 is 270 A (75/100/200/200 hp) and size 6 is 540 A (150/200/400/400 hp), three-phase.
- These are one maker's ratings. A second maker's catalog would confirm them.
