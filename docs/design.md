# ferrule design

ferrule describes a control panel as Python that reads like the drawing, so people and agents can write it, review it and check it. The library computes everything that can be computed: wire numbers, terminal positions, loads, wire gauge, breaker sizes. Choosing parts is left to an agent working from your defaults and purchase history.

The full worked example is [`examples/tumbler/tumbler.py`](../examples/tumbler/tumbler.py), a transcription of the 9-sheet PDF next to it.

## 1. Principles

- **The glance test.** Someone skimming a sheet file gets the broad strokes the way they would from the drawing: what is switched, what is driven, in what order. Detail is one level down, never missing.
- **The shape of the code is part of the design.** How a file looks matters as much as what it means. Declarations are framed by Location blocks so you see what you're building and where; sheets are framed by `power` and `wire` so you see how it hooks up.
- **Stated somewhere, not necessarily here.** Every pin of every device must be connected somewhere, or the tool reports an error. It doesn't have to be on the line you are reading. The tool never guesses a connection.
- **Uniform over clever.** One way to do each thing. Sugar is added only when real drawings keep asking for it.
- **Few words.** Fourteen words cover everything (section 3). Device quirks live in classes and surface as findings, not as things to remember.
- **The library computes; the agent judges.** Classes calculate their own options and report the facts; an agent picks; the library validates the pick.
- **A tool, not a spec.** A device class provides the minimum the build reads: its pins, its parts with their kinds, `moves` if it switches, and which part the bare name means in a row. Ratings, pin functions and extra fields are optional. A check whose data is missing reports "not checked"; it never passes silently and never fails for it.
- **Report every mistake.** A run collects every mistake into one report, each with its `file:line` and how to fix it. Only a Python error (a misspelt name, bad syntax) stops the run. When the recorder can't tell what a statement means, such as a row that names an unknown part, it reports the statement and leaves it out. It never guesses a connection in its place (decisions #163, #230).

Detail lives in three levels, mirroring pyrung's tags, logic and TagMap:

| Level | Holds | Read when |
| --- | --- | --- |
| Sheets | `Sheet`, `power` and `wire` blocks: the circuits | Skimming the machine |
| Declarations | What each device is: type, part, ratings, returns and other pins, factory lead colours, location | Checking a device |
| Lock | `ferrule.lock`: wire numbers, terminal picks, chains and gauges set by hand (section 10) | Building, wiring or redlining the panel |

**Not in scope:** panel layout geometry, wire routing and harnessing inside the panel, free-form drawing, pneumatics, mechanical drawings. Anything can be *connected*; only rows, device blocks and feeders are *drawn* well.

## 2. Grammar

A sheet holds `power` blocks; a `power` block holds `wire` blocks. As in pyrung, the header is the path and the body is what it feeds.

```python
with Sheet("PLC"):
    with power(DC_24V):
        with wire(Door):           sense(PLC1.x[1])
        with wire(RotateSensor):   sense(PLC1.x[4])
        with wire(M1.aux):         sense(PLC1.x[7])
```

| Construct | Meaning |
| --- | --- |
| `with Sheet("PLC"):` | Groups blocks onto a drawing sheet. Layout only: never changes a connection. Numbered in the order they run; across files that is the project file's import order (`number=` overrides). Sheet 1 is the cover, which holds the drawing index and the panel ratings, so `number=` starts at 2 (#133). A sheet without `number=` takes one more than the sheet before it, so a stated number is an anchor: the sheets after `number=10` are 11, 12 and so on. If the first sheet has no `number=`, it is sheet 2, because sheet 1 is the drawing index (#131). Splitting sheets into files follows normal Python imports: devices come from the declarations, so only named points cross sheets, and they flow downstream. `show=[TB1, cbl1]` places generated drawings. `show=[PLC1]` places a device drawn as a block on that sheet, whatever the rows say; a block listed twice, on one sheet or two, is a `show-item` error, and the first listing places it (#134). `show=[PLC1.outputs]` places the figure of one `Group` of a block (#158). Rows that don't fit continue on the next page. |
| `with power(a, b, ...):` | Where a circuit starts: rails, a supply's outputs, some of the current lines, a named point, or a screw of a device such as `L1["X1"]` (below). Three names = three-phase. |
| `with power(a, ret=r):` | Also names the block's return rail, `r`. When a row in the block ends on a part, and nothing else places the part's Return pin, that pin lands on `r` (§3). When a row passes through a part of a device, such as the output of a 3-wire sensor, the Return pins that no part of the device holds land on `r` too. So does the Return pin of a Load whose other pins are all Supply pins, such as the sensor's BU. The sheet draws them as a stub to the name of `r` (#175, #223). |
| `with wire(a, b, ...):` | The devices the current passes through, in order. Only Through devices go in a header. |
| `load(device)` | Ends on something that consumes power: coil, light, solenoid, motor, or a Transform. Several `load()` lines are parallel loads. Allowed straight in a `power` body when nothing switches it (`with power(DC_24V): load(HMI1)`). |
| `sense(device)` | Ends on an input the PLC reads, digital or analog. |
| `feed(part)` | Ends on the line side of a part that passes the power on: a terminal, a fuse, a contactor's main poles. Several `feed()` lines are parallel. A terminal accepts the wires that `wires=` allows, or that its part's rating states, two by default. Going over is the warning `terminal-full` (#168, #232). Allowed straight in a `power` body. `power(part)` starts from its load side (Terminal strips, below). |
| `with wire(...)` inside a body | Continues from where the outer wire ends: a tee, like pyrung's `branch`. |
| `with power(...)` inside a body | Starts again from some of the current lines or a named point, e.g. a transformer across two of three phases. A nested `power()` taps the block around it when each line that it starts from is on a point that a block around it, or a row in one, carries. One that taps nothing is the warning `not-tapped` (§9, decisions #239). |
| `with wire(...) as NAME:` | Names the point at the end of the wire; `with power(NAME):` starts from it anywhere. Python keeps the name defined after the block. |
| `with wire(...) as NAME: ...` | A wire that continues elsewhere. An empty body is allowed only when the wire is named and the name is used, by a `power()`, by a `ret=` or as the target of a `.pin()`. |
| `from sheet3 import AIR_OK` | Uses a named point from another sheet file; a typo fails at import. |
| `~Device` | Use the device's normally closed contact. The plain name is the NO side. |
| `Or(...)` branch starting at a named point | `Or(Sel.hand, And(FEED, Relay, Sel.auto))`: two feeds into one point, as at a HAND/AUTO selector. Only the first element of an `Or` branch may be a point. Without sharing, write the path inline instead. |
| `comment("...")` | Description of the next block, drawn in the row's description column, as in pyrung. |
| `Or(...)`, `And(...)` | Parallel and series contacts within one header, as in pyrung. Each row that uses a saved `And` or `Or` uses its parts again, so a second row is `contact-twice`. |

There are two ways to continue a circuit, and they produce the same connections. **Nest** while it reads naturally; **name a point** with `as` when nesting gets deep or the circuit continues elsewhere. The drawing follows the choice: nesting draws a tee, a named point draws off-page arrows. A short wire fits on one line: `with wire(Door): sense(PLC1.x[1])`.

**To say which screw a wire starts from, name the screw** (decisions #106):

```python
with power(TB1[1], ret=N):
    with wire(PB1("10")):
        load(L1)
        with power(L1["X1"]):
            load(L2)                                # L1:X1 to L2:X1
L2.pin("X2", L1["X2"])                              # L1:X2 to L2:X2
```

**To switch a return, write the contacts in the pin** (#166, #175):

```python
LT1.pin("X2", And(~K1, DC_0V))                      # LT1:X2 through K1's NC contact to DC_0V
```

The And lists the contacts, then the point that they switch the pin to. The sheet draws the contacts on the pin's line, past the load. Only a Return pin can be switched, through contacts in series. The build reports the error `pin-target`, and connects nothing, for any of these: an And with no point after its contacts, an Or anywhere in the And, a point between the contacts, a pin that is not a Return pin, or `jumpered=True`. Draw contacts in parallel in a row of their own. A point after the contacts of a `wire` header is the error `point-in-header`, and its hint shows the `.pin()` form.

Without `power(L1["X1"])`, the wire to L2:X1 starts at the switch, PB1. The switch's screw accepts two wires, so both wires stay on it. If a third load were in the block, the screw would be full, and the build would run the wires from device to device instead (below). The points, the wire numbers and the findings are the same both ways. Only the start of the wire differs. There are four exceptions:

- The checks that count the wires on a terminal or a screw see the real wires. So `terminal-full`, `strip-too-small` and `screw-full` can differ.
- With `ret=`, you can pin a return to a point that `as` names. You cannot pin it to a screw on that point (§4).
- A bond to earth does not work through a screw that a terminal feeds (§12).
- A loop through a jumpered run can change the order in which the build numbers wires. Wires outside the loop can change too.

The rules:

- **The brackets accept the label of one screw,** as text or as a whole number: `L1["X1"]`, `LS1[13]`. They do not accept a part name or a range. An unknown label is an error, and the message lists the device's pins.
- **Several labels are one screw for each line:** `power(C1["1L1", "3L2", "5L3"])`. Screws, terminals, banks and cores may stand in one pair of parentheses: `power((C1["1L1"], TB1[2], C1["5L3"]))`.
- **A screw goes in `power()`, in `ret=` and as the target of a `.pin()`.** In a `wire` header, `load()`, `sense()` or `feed()` it is the error `bad-item`.
- **A screw does not connect itself.** A row, a `.pin()`, a `ret=` or a supply must connect it. If nothing does, the error is `not-fed`. Screws that are wired only to each other in a ring are one `not-fed` error. A screw pinned to itself is `pin-target`.
- **The screw stays on the point that it is on.** A wire from the screw puts the wire's other end on that same point. The build finds what brings the circuit to the screw, and checks the wire as if it started there.
- **A fed loop of screws is allowed,** as a fed loop of terminals is. The wire that closes the loop is in the wire list.
- **The order of the rows and declarations does not matter.** A row may start from a screw before the row that feeds it, and a `.pin()` may name a screw that is declared later.

**When a screw is full, the build chains its wires** (decisions #112):

```python
with power(P, ret=N):
    with wire(SS1):
        load(R1)                                    # SS1:2 to R1:A1
        load(R2)                                    # R1:A1 to R2:A1
        load(R3)                                    # R2:A1 to R3:A1
```

The rows ask for three wires on SS1:2, and the screw accepts two. So the build starts each wire after the first at the device before it, in the order of the rows. The chain may go between screws of one device, such as a controller's power input and the commons of its relays.

- **One chain passes every wire that may move.** A wire may move if it runs from the full screw to another device screw and its row names no screw.
- **A wire whose row names a screw stays there.** The build does not move a wire from `power(R1["A1"])`, `ret=R1["A2"]` or `.pin("X2", L1["X2"])`.
- **The chain uses a wire that a row already draws.** Say a row runs a wire from R1:A1 to R2:A1, and both relays also get a wire from the full screw. The chain reaches R1 first, because R1 comes first by name. It goes on to R2 through the row's wire. It draws no second wire beside that one, so R2's own wire stays on the full screw. If R2:A1 has no room for the next link, the chain reaches R2 first instead and leaves from R1. In general, the build tries the devices in name order and takes the first one whose last screw has room. If none has room, it takes the first by name.
- **The chain starts at the full screw if it can.** If that chain doesn't fit, the build tries to start it at the far end of a wire whose row names the full screw, as `power(SS1["2"])` does. It tries the last such wire in the order of the rows first. It skips a wire whose far screw a row already joins to a device on the chain.
- **Only device screws are in a chain.** The build never moves a wire to or from a terminal, a cable core, a rail or a supply name. Terminals have their own picks (§6), and a rail has no screws.
- **A screw with no room for one more wire is the last link.** A screw with `wires=1` can't pass the chain on, so the build puts it last.
- **The build tries a short, fixed list of chains.** It makes one chain for each start, in the order above. For each chain, it counts the wires on every screw that the chain touches. It keeps the first chain that leaves every screw within its limit. If none does, the wires stay as the rows draw them, and the build warns `screw-full` (§9). The build tries no other chain, so it may miss one that would fit. Then you can write the links with `power(R1["A1"])`, as the `screw-full` hint says. Two screws with no room on one chain is a case where no chain fits. The wires also stay when the chains of two full screws would pass through one screw. The build never chains only some of the wires.
- **Only the end at the full screw changes.** The points and the wire numbers are the same as without the chain. The lock gets an entry for the chain (§10). The findings are the same too, except for the `chained` finding below. The built project marks each wire of the chain with the full screw, in `BuiltWire.chain`, and `BuiltWire.drawn` gives the wire as the rows draw it. Your rows still draw those wires as branches from the full screw.
- **The chain follows the order of the rows until the lock holds it.** If you reverse the rows before the first build that writes the lock, the chain runs the other way. Whether the screw gets a chain does not depend on the order. Once `ferrule.lock` holds the chain, the build follows the lock's entry, whatever the order of the rows (#177, §10).
- **Every chain is listed.** Each screw that the build chains gets one `chained` finding, at the level info (§9). It reads `SS1:2 is chained to R1:A1, R2:A1, R3:A1.` The findings make a list of every chain in the drawing. With that list you can decide where to put a terminal or a distribution block instead. `--concise` shows one chain per line.

```python
# Nested: a breaker feeding a supply, with a transformer across two of the lines
with power(L1, L2, L3):
    with wire(CB1("L10,L11,L12")) as (L10, L11, L12):
        load(PWS1)
        with power(L10, L11):
            load(T1)

# Named points: a burner string monitored after each limit
with power(T1.x1):
    with wire(R1.ch[4]("16"), ~BurnerLimit("30")) as LIMIT_OK:   sense(ACIN.x[1])

with power(LIMIT_OK):
    with wire(Sail("31")) as AIR_OK:                              sense(ACIN.x[2])

with power(AIR_OK):
    load(IGN1)
```

### Device roles

A part's role decides where it goes in a row and which two pins the row uses.

| Role | Where it goes | Examples |
| --- | --- | --- |
| Source | In `power()`, including named points | Rails, supply and transformer outputs, thermocouples, analog outputs |
| Through | In a `wire()` header, or in `feed()`. A part that a row feeds can then start a circuit in `power()` (Terminal strips, below) | Contacts, switches, fuses, breakers, terminals, overload contacts, PLC outputs, relay channels, 3-wire sensors, loop-powered transmitters |
| Load | In `load()` | Coils, lights, solenoids, motors |
| Input | In `sense()` | PLC digital and analog inputs |
| Transform | In `load()`; its outputs are Sources | Power supplies, transformers, VFDs |
| Reference | In no row. The declaration connects its pins with `.pin()` (§5) | A CLICK's C0, on the other side of the supply that V1 is on |

A PLC output is Through: it switches power from the card's supply terminal, like a relay channel. Wiring is the mirror image of pyrung logic: an input ends a wiring row and starts a logic rung.

### Analog

Nothing new. A thermocouple or a VFD analog output is a Source, a loop-powered transmitter is Through, the input channel is an Input.

```python
with power(TC1):                  sense(AI2.tc[1])     # thermocouple across its two leads
with power(DC_24V):
    with wire(PT1):               sense(AI1.ch[1])     # 2-wire 4-20 mA transmitter in the loop
with power(VFD1.ao1, VFD1.acm):   sense(AI1.ch[2])     # 0-10 V from a VFD
```

### Terminal strips

A strip is a device. Its parts are terminals, and may also be fuses and disconnects. A row ends at a terminal with `feed()`, or passes through one in a `wire` header (decisions #85).

```python
with MAIN:
    TB1 = Strip("TB1", T=Terminals(3))
    TB2 = Strip("TB2", P=Bank(6), N=Bank(4))    # two jumpered banks
    TB4 = Strip("TB4", T=Terminals(10))
    DC_24V, DC_0V = TB2.P, TB2.N

with Sheet("DC & TB Blocks"):
    with power(L1):
        with wire(CB1):             feed(TB1[1])
    with power(PWS1.pos("24vdc")):  feed(DC_24V)
    with power(PWS1.neg("0vdc")):   feed(DC_0V)

with Sheet("PLC"):
    with power(DC_24V):
        with wire(LS1("1"), TB4):     sense(PLC1.x[1])    # the build picks the terminal
        with wire(FS1("9"), TB4[9]):  sense(PLC1.x[9])    # you pick terminal 9
        with wire(C1.aux("10")):      sense(PLC1.x[10])   # no terminal
```

A `Strip` is the whole row of terminals. It names each group of terminals with a keyword (#238). A `Bank` is terminals that are jumpered together, so they are one point. A row names it after a dot: `TB2.P`. `Terminals(10)` is ten separate terminals, and a row names each one by its number. Terminals are numbered left to right, in the order of the groups. A `Comb()` takes no number. Changing the size of a group renumbers the counted terminals after it. Adding to a list changes its size. The wires on a bank have the name of the supply output that feeds it, such as `24vdc`. Section 6 describes sizes, parts, levels and jumpers (#87).

A strip that you declare more than once is a class. Its body names the groups in the same way:

```python
class Sensors(Strip):
    part = KN_TL14               # a block with three levels
    P = Bank(16, level=1)        # level 1 is the bottom, nearest the DIN rail
    N = Bank(16, level=2)
    S = Terminals(16, level=3)

X1 = Sensors("X1")
X2 = Sensors("X2", S=Terminals(8, level=3))

with power(X1.P):
    with wire(PX1):  feed(X1["5.3"])    # block 5, level 3
```

When a group of separate terminals holds one terminal, the group's name names it: `TB5.V24` for `V24=Terminals(1)`.

A subclass, and a call, may add groups to those of the class. A group with the name of an inherited one replaces it, in the same place. When the class is a part that you buy whole, the groups replace all of its groups (§6). A `part` in a subclass is for the groups that name none. A strip class has one strip class as its parent: `class C(A, B)` with two is `strip-item`. Keep to one class under `Strip` and one subclass of it. A third class is the warning `strip-depth`. Start the name of a value that is no group with an underscore, such as `_COUNT = 16`.

A list gives terminals the markings on the drawing:

```python
TB5 = Strip("TB5", T=Terminals([12, 30, 31, "GND"]))
TB6 = Strip("TB6", T=Terminals(range(101, 121)))    # 101 to 120
TB7 = Strip("TB7", N=Bank([3] * 9), N1=Bank(["1.1", "2.1", "3.1"]))
```

- **A number has brackets and a name has a dot:** `TB5[30]`, `TB5.GND`, `TB5[12, 30, 31]` and `(TB5[30], TB5.GND)`. The rules for a marking are the rules for cores (Communications and cables, below). Otherwise a listed terminal is like one of `Terminals(4)`. Messages, the wire list and the lock show the marking. If you add or move other entries of the list, a wire on a terminal that a row names stays there. A bare `TB5` picks in the order of the list (#104).
- **Counted terminals are numbered by their place on the strip.** A list uses up places too. In `P=Bank(2), S=Terminals([12, "GND"]), T=Terminals(2)`, the last two terminals are 5 and 6.
- **The list of a bank does not change the circuit.** The wire list, the messages and the lock show the marking, such as `TB7:3`. The bank is still one point. A row writes `TB7.N`, and the build picks a terminal of the bank (#105).
- **A row may name one terminal of a bank:** `feed(TB7["1.1"])`, `TB7[3]`. The wire lands on that terminal. The terminal is still on the bank's point. If several terminals of the bank have the marking, as the nine terminals marked 3 do, the wire lands on any one of them. A named terminal accepts as many wires as the other terminals of its bank. If more wires land on it, the build reports `terminal-full`. The build places the wires on named terminals first. Then it picks terminals for the rows that write `TB7.N`. A wire between two terminals of one bank is in the wire list too. You can name a terminal of a bank in a `wire` header, `feed()`, `power()`, `ret=` and `.pin()`. The lock has no entry for such a wire, because the row says where it goes (#107).
- **A marking has a dot name only if no other marking on the strip has the same one.** `TB7.GND` is the terminal marked GND. The markings U/V and U-V would both be `TB7.U_V`. Write each of them in brackets with quotes: `TB7["U/V"]`. Use brackets too when the dot name of a marking is the name of a bank. A marking may be the name of its own bank, as in `TB8 = Strip("TB8", PE=Bank(["PE"] * 4))`. Then `TB8.PE` is the bank, and `TB8["PE"]` is one of its terminals (#107).
- **The terminals of one bank may share a marking.** Nine terminals marked 3 are still nine terminals, and 18 wires fit on them. Write a marking with a dot in quotes: `"1.1"` (#105).
- **Anywhere else, a marking is on a strip once.** `S=Terminals([3, 4]), T=Terminals(2)` is an error, because the counted terminals are 3 and 4 too. `A=Bank([3, 3]), B=Bank([3])` and `A=Bank([3, 3]), T=Terminals(1)` are errors too. A terminal may not have the name of another bank on its strip.

- **A terminal is in a circuit only if a row feeds it or passes through it.** The build never adds one. A row that names no terminal lands on none. For example, its wire can run from a cable straight to a ZIPLink.
- **The build may pick which terminal.** `TB4` or `TB2.P` leaves the choice to the build, and the lock keeps it (section 10). `TB4[9]` names terminal 9, and `TB2["1.1"]` names a terminal of a bank. For `TB4`, the build picks only from the `Terminals` of the strip on level 1, left to right. It never picks from a bank, and it never picks a terminal that a row names. It never picks a terminal that `.spare()` marks either (below). On a strip whose `Terminals` have different parts, you name the terminal.
- **Each bare `TB4` is a terminal of its own.** You can write it only in a `wire` header. `feed(TB4)` and `power(TB4)` are the error `bare-strip`, and `ret=TB4` and `.pin("-", TB4)` are errors too. Name the terminal there. Two uses of one strip that are wired to the same places are also `bare-strip`. This happens when two rows pass through three bare strips. In both rows, the middle strip is wired to the same two strips. It also happens when two rows go from one bank through the same two strips, as in `with wire(TB4, TB5, LS1, TB5, TB4):` under `power(TB2.P)`.
- **A plain terminal is one point.** The wires on both sides have the same number. Write the number where the wire leaves a part, such as `LS1("1")`. A number on a terminal is an error.
- **One circuit for each terminal.** Two rows may land on one terminal when they bring the same point. Two rows that bring different points are an error, and the build leaves out both. The exception is two points that lead back to one wire through switch contacts. The next item describes it. Terminals that a comb or a row joins count as one place. The exception for contactors (#90) does not apply to terminals (#93).
- **Parallel paths may meet at a terminal.** A start button and its hold-in contact may each be a row that ends on `TB1[4]`. The build keeps both rows and reports the warning `paths-meet`. Each path must lead back to the same wire, and only switch contacts and terminals may be on it. A fuse, a breaker, an overload heater, a main pole or a PLC output on a path makes the rows an error. So does a path with no contact, because it shorts the switches on the other path. Two sensor outputs on two paths make the rows an error too, because each is a transistor (#224). One sensor output beside contacts keeps the warning. OR two sensors in the PLC program, with pyrung's `Or`. A path may not pass through the terminal where the paths meet. A `.pin()` on that terminal, or on a wire between the split and that terminal, also makes the rows an error. A `ret=` does not count. Nor does the `.pin()` of a load pin that nothing else is wired to. The same rules apply to a bank (#99).

```python
with power(HOT, ret=N):
    with wire(TB1[1], ~STOP):
        with wire(START):           feed(TB1[4])
        with wire(TB1[3], M1.aux):  feed(TB1[4])    # warning: 2 paths lead to TB1:4
with power(TB1[4], ret=N):          load(M1)
```

- **A terminal may stand inside an `Or`,** at the start, in the middle or at the end of a branch: `wire(~STOP, Or(And(START, TB1[4]), And(TB1[3], M1.aux)))`. It is in the branch as it is in a `wire` header, with a wire on each side. When a branch ends at a terminal, the row leaves the `Or` from a part, so that the terminal gets one wire more. If no branch ends at a part, the row leaves from a bank. A branch that ends on a named terminal of a bank, such as `TB1.B2`, keeps its own wire on that terminal. The wires that join the branches and leave the `Or` go to the bank, and the build picks their terminals. If there is no bank either, the terminals are wired in a chain, and the row leaves from the one that accepts the most wires. That terminal, and each terminal in the middle of the chain, needs room for three wires. The order of the branches does not change how many wires a named terminal or a bank gets. Two branches that end on one terminal or bank follow the rule for parallel paths, so the same errors apply. They get no `paths-meet` warning, because the `Or` already says that they are one circuit. The branches may also end on two terminals that a comb or a jumper row joins. A jumper row is a row outside any `Or` that joins terminals with no part between them, such as `with power(TB1[4]): feed(TB1[5])`. It counts the same as a comb, so the branches still get no warning. A row that goes from `TB1[4]` through a switch to `TB1[5]` is not a jumper row. If a separate row also reaches that place, the build reports the warning, and the warning lists every path. When the `Or` leaves from a part, a row from the end of the `Or` back onto a terminal that a branch ends on is a separate row of this kind. When the `Or` leaves from a terminal or a bank, a row from its end onto a terminal that a branch ends on, with no part between them, is a jumper row. Then the branches get no warning. Another row whose `Or` names a point on the place also counts as a separate row (#96, #99, #109).
- **Each line has its own terminal.** A row of several lines names one place for each line, in parentheses and in that order: `wire(CB1, (TB1[1], TB1[2], TB2.P))`. A place is a separate terminal, a bank or a cable core, and the places may be on different strips and cables. `TB1[1, 2, 3]` is short for `(TB1[1], TB1[2], TB1[3])`. A range has a `*`: `TB1[*range(1, 4)]`. You can write this in `wire()`, `feed()`, `power()`, `Or` and `And`. Each place follows the same rules as it does in a row of one line. The lines need no name, so a thermocouple's two lines can pass through terminals. End the block with `as (A, B, C)` to name the lines (#103).
- **`.pin()` and `ret=` may name a terminal, a bank or one terminal of a bank,** as in `R1.pin(Return, TB2.N)`. A `.pin()` or a `ret=` does not feed it, so a row must.
- **You can pass through a terminal, or end at it and start again.** These two forms build the same wires:

```python
with power(DC_24V):
    with wire(LS1, TB4[2]):  sense(PLC1.x[1])     # passes through

with power(DC_24V):
    with wire(LS1):          feed(TB4[2])         # ends at the terminal
with power(TB4[2]):          sense(PLC1.x[1])     # starts from it
```

- **`feed()` accepts any Through part.** It is mostly for terminals. `feed()` lands on the line side of the part, and `power()` starts from its load side. The two sides of a terminal are the same point. A fuse, a disconnect or a contact sits between its two sides. A part that a row feeds acts as a Source for `power()`. A bare device name in `feed()` follows #70, so a contactor's poles are named.

```python
with power(L1, L2, L3):
    with wire(CB1):   feed(C1.main)    # the line side of C1
with power(C1.main):  load(MTR1)       # the load side of C1
```

`power()` on a Through part that nothing feeds is an error. `power()` on a changeover contact says which side it starts from, `power(CR1)` or `power(~CR1)`. A terminal accepts the wires that `wires=` allows, or that its part's rating states, two by default. Going over is the warning `terminal-full` (#168, #232).

A `feed()` and a `power()` on one part follow these rules:

- A part is fed when a `feed()` row lands on its line side. A `wire` header that names the part does not feed it, and neither does a `.pin()` (decisions #88).
- The `feed()` and the `power()` may be on different sheets, in either order.
- One row feeds a part, and any number of `power()` blocks may start from it. Several contactors may feed one part, with one row each (§3).
- A part that is fed and never started is an error. `.spare()` on the load side says that it was left open on purpose (decisions #89).
- `feed()` and `power()` name the same side of a changeover contact. If `power()` starts from both sides, one `feed()` by either name is right.

**A terminal with one side empty on purpose.** Some terminals have a wire on one side only, and the wire on the other side is not on the drawing. A spare PLC input is one: the field wire that will feed it is not drawn. A dry contact for use outside the panel has two: the outside circuit brings its own voltage to one terminal and takes it back from the other. Mark such terminals with `.spare()` on their strip (decisions #110):

```python
TB = Strip("TB", T=Terminals(8)).spare(5, 6, 7)

with power(TB[5]):          sense(PLC1.x[5])     # spare input: no row feeds TB[5]
with power(TB[6]):
    with wire(R1.contact):  feed(TB[7])          # dry contact: no row feeds TB[6], and no row starts from TB[7]
```

- **A marked terminal needs no row on its other side.** A row may start from it when no row feeds it. The build then reports no `not-fed` error. A row may also end on it when no row starts from it. The build then reports no `not-started` warning. The wire list still shows every wire that the rows draw.
- **Each argument is the terminal's marking on the strip,** a number or a string: `.spare(5)` for `TB[5]`, `.spare("GND")` for `TB.GND` and `.spare("6.3")` for `TB["6.3"]`. It marks one separate terminal or one terminal of a bank. You cannot mark a whole bank. The terminal of a group that holds one can go in by its name: `TB5.spare(TB5.V24)` (#238). `TB5.spare("V24")` is an error whose hint says so, because text is a marking. `note=` is for conductors, so a terminal with one is a `spare-note` error.
- **"spare" is taken.** `TB.spare` is the method, so a bank cannot be called `spare`. A terminal marked "spare" is written `TB["spare"]`. A row, a `ret=` or a `.pin()` that names `TB.spare` gets a finding. If the strip has a terminal marked "spare", the hint says to write `TB["spare"]`.
- **A marked terminal that the rows wire on both sides is an error.** The finding says that the mark is wrong. The check counts a `wire` header that names the terminal as wiring both sides, also inside an `Or`. So does a `feed()` that ends on it with a `power()`, `ret=` or `.pin()` that starts from it. Two `feed()` rows are one side, and so are two rows that start from it. The check reads what the rows say, not which way the wires run, so the order of the rows does not change it. The code is `spare-connected`.
- **The mark counts only when a row, a `ret=` or a `.pin()` names the marked terminal.** A terminal of a bank is on the bank's point. If `TB["6.3"]` is marked, a row that starts from it clears `not-fed` for the whole bank. A `feed()` that ends on it clears `not-started` for the whole bank. If no row names `TB["6.3"]`, the mark clears nothing. A row that starts from `TB["6.1"]` is then `not-fed` when no row feeds the bank.
- **Every other finding stays,** on marked and unmarked terminals alike, such as `rows-joined` and `terminal-full`.
- **The build never picks a marked terminal,** for a bare `TB` or for a bank such as `TB.N`. A lock entry that names a marked terminal is `lock-terminal`, and its hint says that `.spare()` marks the terminal.
- **A mistake in a marking does not stop the run.** A marking that the strip does not have is `unknown-part`, and the hint lists the markings that it has. `.spare("5")` for the number 5 gets the hint `write 5`. A bank's name, a marking that several terminals of a bank share, a float and an empty `.spare()` are `pin-what`. So is a terminal in place of its marking: `TB.spare(TB[5])` gets the hint `write 5`. On a strip part, a number in `.spare()` names a place, as it does in brackets, and the terminals of a bank too. So the hints write places there, and a number that is no place gets "TB has no place 10" (#233).
- **You can call it anywhere,** on the declaration or later in the file, before or after the rows.

### Communications and cables

Ethernet, Modbus, RS-485 are not power paths. A comms link is a cable whose ends are ports: `Cable("eth1", "Cat6 patch", ends=(PLC1.ethernet, HMI1.ethernet))`, drawn as one labelled line. A multi-core cable between locations has locations as its ends, `Cable("cbl1", cores=9, ends=(MAIN, MACH))`. Cables are drawn on the schematic, and the package has no harness sheet (#194).

**A row names the cable core, as it names a terminal** (#101):

```python
PANEL, FIELD = Location("Panel"), Location("Field")
CBL3 = Cable("CBL3", "Prox", cores=["BN", "BU", "BK"], ends=(PANEL, FIELD))
CBL2 = Cable("CBL2", "Motor", cores=[1, 2, 3, "GNYE"], ends=(PANEL, FIELD))
CBL1 = Cable("CBL1", cores=24, ends=(PANEL, FIELD))        # cores 1 to 24

with FIELD:
    PRS1 = Sensor("PRS1").pin(Return, CBL3.BU)
    MTR1 = Motor("MTR1").pin(Earth, CBL2.GNYE)

with power(DC_0V):    feed(CBL3.BU)
with power(PE):       feed(CBL2.GNYE)
with power(DC_24V):
    with wire(CBL3.BN, PRS1, CBL3.BK):           sense(PLC1.x[1])
with power(L1, L2, L3):
    with wire(CB1, M1, OL1, CBL2[1, 2, 3]):      load(MTR1)    # one core for each line
```

- **A core is one point,** the same as a separate terminal such as `TB4[9]`. A row can pass through it, end on it with `feed()` or start from it. `ret=` and `.pin()` can name it. It follows the rules of a separate terminal, with one difference: any number of wires may connect to a core.
- **Numbers go in brackets, names get dots, and several names go in parentheses:** `CBL2[1, 2, 3]` and `(CBL3.BN, CBL3.BU, CBL3.BK)`. Both are one core for each line of the row, in that order. If the row has another number of lines, it is a `line-count` error. You can give the cores a name of their own: `LEADS = CBL2[1, 2, 3]`, then `wire(CB1, LEADS)`.
- **The dot name comes from the marking.** Each character that Python does not allow in a name becomes `_`, so the marking `BU/WH` is `CBL3.BU_WH`. The wire list, the lock and the messages still print `BU/WH`. A marking has no dot name if it starts with a digit (`24V`), would start with `_` (`+24V`), is a Python keyword (`if`) or is the name of something that a cable already has (`tag`). Write it in brackets with quotes: `CBL3["24V"]`. Quotes on any other marking are an error, and the hint shows the dot name: `CBL3.BN` for `CBL3["BN"]`.
- **The name is the marking on the core.** `cores=24` marks the cores with the numbers 1 to 24. `cores=[...]` lists numbers or text. Each marking is used once in a cable. `CBL1["18"]` does not find the core with the number 18, and the hint says to write `CBL1[18]`.
- **A return or an earth goes on a core in two steps.** A row feeds the core once: `with power(DC_0V): feed(CBL1[24])`. Each device then names the core, with `ret=CBL1[24]` or `.pin(Return, CBL1[24])`. Any number of devices may name it. One row can feed a plus core and a return core together, and one block can hold several `feed()` lines. The example after this list does both.
- **Each connection is a line of the wire list:** `24vdc` to `CBL3:BN`, then `CBL3:BN` to `PRS1:BN`. A core that feeds five devices has six lines.
- **You declare a cable only if the drawing shows it.** Other wiring has no cable.
- **The build never picks a core.** If no row, `ret=` or `.pin()` names a core of a cable, the cable adds no wires. A later step may pick cores (section 12).

When many cables are of one type, Python's `partial` writes the cores once:

```python
from functools import partial

ProxCable = partial(Cable, cores=["BN", "BU", "BK"], ends=(PANEL, FIELD))
CBL3, CBL4 = ProxCable("CBL3"), ProxCable("CBL4")

with FIELD:
    PRS1 = Sensor("PRS1").pin(Return, CBL3.BU)
    PRS2 = Sensor("PRS2").pin(Return, CBL4.BU)

with power(DC_24V, DC_0V):
    feed((CBL3.BN, CBL3.BU))
    feed((CBL4.BN, CBL4.BU))
with power(CBL3.BN):
    with wire(PRS1, CBL3.BK):                    sense(PLC1.x[1])
with power(CBL4.BN):
    with wire(PRS2, CBL4.BK):                    sense(PLC1.x[2])
```

**Pre-made cables.** If a connector fixes which core carries which pin, the piece is a device that you mount. If a row chooses the core, it is a `Cable` (#227). A cordset, an extension and a ZIPLink cable are pre-made cables:

```python
with FIELD:
    LS2 = Prox18("LS2").mount([M12Ext(), M12Cord()])      # section 4, Sensors
with PANEL:
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])   # section 6, ZIPLink
```

Each type derives from `PremadeCable`, and a ZIPLink cable is a `BreakoutCable`. You mount it as you mount any device, and its pins pair with its mates' pins by number (#224). A row names the pins at the two ends of the piece, and never a core. The build checks these rules:

- A pre-made cable may run between two Locations, such as from a sensor on the machine to a receptacle in the panel. `mount-location` does not report it.
- When a connection that leaves a Location ends on a lead of a pre-made cable, the field list puts that lead in its Cable column, such as `LS1:BK`.
- A pre-made cable that runs between two Locations with no wire is a connection too. A ZIPLink cable from PLC1:X1 in Main to ZL1:X1 in Machine has a row in the field list, with the cable's pin ZL1:P1-2 in its Cable column. A span with no wire at either end carries nothing, and the list leaves it out.
- The I/O list, the field list and the nickname check follow a wire through a pre-made cable. A wire on ZL1:X1 is a wire on PLC1:X1, so the I/O list names the device at its far end.
- Each lead of a cordset takes one wire. The build chains a second wire, as it does at any full screw.
- A pre-made cable with no tag takes the tag of the one tagged device that it is mounted with. When it is mounted between two tagged devices, it takes the tag of the device that its plug goes into.
- A row step between two pins that mounting ties together is one point already, so the step lands no wire.

A port with numbered pins on a distribution block, and the homerun cable of such a block, are not built yet.

**Cable types** list their cores as they are marked: by colour (BN, BU, GNYE) or by printed number (1, 2, 3 … plus a GNYE earth). A part class of a cable states its part facts and its cores (#227):

```python
class Prox3(Cable):
    part = "P3-22"
    maker = "Cableco"
    catalog = "3-core 22 AWG cable"
    cores = ("BN", "BU", "BK")

CBL3 = Prox3("CBL3", ends=(PANEL, FIELD))
```

The BOM lists each cable on a line of its own, with the facts that its class states. If a declaration of such a class writes `cores=` too, the build reports `cable-cores` and uses the class's cores. A shielded cable says where its drain is grounded, `Cable("CAIT-1", "Shielded pair", ends=(MAIN, FIELD), shield=MAIN)`, usually one end only; the shield end is drawn and checked.

## 3. Vocabulary

| Kind | Words |
| --- | --- |
| Blocks | `Sheet`, `power`, `wire`, `as` |
| Endpoints | `load`, `sense`, `feed` |
| Pin verbs | `.pin()`, `.spare()` |
| Device verb | `.mount()` |
| From pyrung | `~`, `Or`, `And`, `comment` |

`.pin(what, point)` connects pins that no row reaches, in the declaration. `what` is a pin function (section 4), a screw label (`"2T1"`), a range when the labels share a prefix and a number (`"C1..C4"`), a part name (`"ch[2]"`), a range of parts (`"ch[1..4]"`), or a tuple of any of these (`("COM", "0V")`). A dict pins several at once: `.pin({Return: DC_0V, Earth: PE})`. A range of parts names the pins of each part in it, so `K.spare("ch[1..4]")` is the same as `K.spare("ch[1]", "ch[2]", "ch[3]", "ch[4]")`. Both kinds of range count up, include both ends, and must name only parts or labels that the device has. Write the range inside the brackets: `"ch[1]..ch[4]"` is an unknown name (decisions #222). `point` can be a rail, a supply output, a terminal, a bank, one terminal of a bank (`TB2["1.1"]`), a cable core, a point named with `as`, or a screw of a device. With a screw, as in `L2.pin("X2", L1["X2"])`, the wire runs between the two screws (§2). Both verbs return the device, so they chain on the declaration. On a strip, `.spare(5, "6.3")` marks terminals that have one side empty on purpose (§2, Terminal strips). On a cable, `.spare("RD", note="cut")` marks cores that no wire lands on (section 4, Spare conductors).

```python
C1 = Contactor("C1").mount(OL1, AuxBlock("AUX1"))
MI1.mount(left=C1, right=C2)
PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1030()])
```

`.mount(*devices, **faces)` puts devices on a device, as an overload plugs onto its contactor (decisions #216). The pin verbs name pins, and `.mount()` names devices. A positional device takes the face of the device that fits it. A keyword names a face of either device. A list is a stack, from front to back. `C1.mount(OL1)` and `OL1.mount(C1)` mount the same faces, and several calls add up. `.mount()` returns the device too. Section 4, Mounting, gives the rules.

`ret=` on `power()` is a keyword, not a word. It names the block's return rail, the right-hand rail of a ladder:

```python
with power(AC_24V_A, ret=AC_24V_B):
    with wire(R5_8.ch[1]("13"), ~OL1.trip("17")):    load(C1)    # C1:A2 lands on 24vac-B
    with wire(R5_8.ch[2]("14"), ~OL2.trip("18")):    load(C2)    # C2:A2 lands on 24vac-B
```

`ret=` accepts one rail, one supply output, one terminal, bank, terminal of a bank or core, one point named with `as`, or one screw of a device. With `ret=L1["X2"]`, the wires run to that screw, and something else must connect L1's own return (§2). When a `load()` in the block ends a row on a part, each Return pin of the part that nothing else places lands on that point. Rows in nested `wire` and `power` blocks count too. A nested `power()` with its own `ret=` replaces the outer one for its own rows. A nested one-line `power()` without `ret=` keeps the outer one. A nested `power()` that starts two or three lines does not inherit `ret=`. A Return pin that a row already connects keeps that connection (§4, switching on the return side). The row can connect it directly, or through mounting, a device's jumper or a `Joins`. A Return pin that a `.pin()` connects keeps that connection too (§4). Pins tied together in one of those ways are judged as one pin, and they get one `ret=` wire at most (#200). Two `Joins` that share a pin tie all of their pins. When the `ret=` of two blocks name two pins of one tied group, the build takes them as one point. A part with no Return pin, such as a motor's windings, is left alone. So is a block whose rows reach no Return pin. A `power()` that starts two or three lines has no single return, so `ret=` on it is a `ret-lines` error. Pin each device's return with `.pin(Return, point)` instead.

Two or more contactors may feed one part (decisions #90). This is a reversing starter:

```python
with power(L1, L2, L3):
    with wire(C1):  feed(OL1.poles)
with power(L3, L2, L1):
    with wire(C2):  feed(OL1.poles)
with power(OL1.poles):  load(MTR1)
```

The build accepts these rows when all of the following are true:

- Each row ends with `feed()`, and the rows land on the same line side.
- The last part before each `feed()` is the main poles of a contactor. Each row has a different contactor.
- Nothing but that row is on the load side of its contactor. The overload may be mounted there if it is the part that the rows feed.

Rows from different points that meet in any other shape are an error (§9). The build does not work out which contacts are closed. It only warns you to make sure that C1 and C2 cannot be on at the same time (§9).

**Rule for a new word:** it must name a role many device types share, change a check or calculation, and be impossible to express as a device type, a pin function or a lock entry. Decisions-history #13 and the entries that amend it list the rejected words ([decisions-history.md](decisions-history.md)).

## 4. Devices and declarations

A device type is a class whose attributes are its parts, so an editor knows the type of `M1.coil`. A type whose parts depend on its declaration builds them in a `define()` method instead: `Contactor("C1", aux="NO")` adds an aux part that a plain `Contactor("C1")` lacks. An instance is declared once per project with everything true wherever it's used.

```python
class Contactor(Device):
    coil  = Load("A1", ret=Pin("A2", Return), draw=VA(sealed=7, inrush=70), default=True)  # load(M1)
    poles = Through("1L1-2T1", "3L2-4T2", "5L3-6T3", rating=HP(5, volts="480vac"), default=True)  # wire(M1)
    aux   = Through("13", "14", kind="NO")                                               # always M1.aux

class Sensor(Device):
    takes = {"ma": ("draw", "power"), "volts": ("volts", "power")}  # each keyword that fits: its kind and its part
    switching: Literal["PNP", "NPN"] = "PNP"            # the lead that the output closes to: BN, or BU
    power = Load(Supply("BN"), Return("BU"))            # BU lands on ret=, or a .pin() places it
    # define() builds contact[1], BN-BK for PNP, as Contact(no=...) or Contact(nc=...)

M1   = Contactor("M1", volts="24vac").pin(Return, T1.x2)
MTR1 = Motor("MTR1", hp=5, volts="480vac")
PRS4 = Sensor("PRS4", ma=15, volts="10..30vdc").pin(Return, DC_0V)
SOL1 = Solenoid("SOL1", watts=1.5, volts="24vdc").mount(Suppressor("SUP1")).pin(Return, DC_0V)
PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): DC_0V, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})
```

- **Pin functions** say what a pin is for, so a declaration can pin it without knowing the screw label. There are four: **Return**, the always-connected side of a load (coil A2, lamp X2, sensor BU); **Supply**, a device's own power (sensor BN, V+); **Earth**; **Shield**. A screw label overrides its function when one pin of a function goes somewhere else. A label that takes every pin of the function overrides nothing: in `HMI1.pin(Earth, PE).pin("FG", DC_0V)` the two `.pin()`s disagree about HMI1:FG, so the build connects it to neither and reports both. A datasheet "COM" is just a label: it has no direction, so it isn't a function.
- **Returns are stated, never inferred** (decisions #15, #84). The row is the switched side. The block's `ret=` connects the other side of each part that its rows end on, unless something else connects it. It is a fallback, and it never removes a connection. A Return pin that no part holds lands on the block's `ret=` when a row passes through the device (#175). So does the Return pin of a Load whose other pins are all Supply pins, such as BU of a 3-wire sensor, whose power is a Load from BN to BU (#223). A coil's A2 is not such a pin, because A1 is no Supply pin. Without `ret=`, a `.pin()` places it: `PRS4.pin(Return, DC_0V)`. A `.pin()` that puts a Return pin on the block's `ret=` point is allowed. A `.pin()` that puts it on another point is a `pin-two-points` error. The pin stays where the `.pin()` puts it, and `ret=` adds nothing. If the `.pin()` is a jumpered run, the error is `linked-apart` and the run stays whole. When rows in two blocks whose `ret=` points differ end on one part, and nothing else places its Return pin, the build connects the pin to neither point and reports `ret-two-points`. Pins that mounting, a device's jumper or a `Joins` ties together are judged as one pin, also when the ties run through other pins (#200). When one of them is a Source pin and `ret=` names another point, `ret=` adds nothing, and the build reports `ret-two-points`. A pin that is both a Return and a Source counts as a Return when a row lands on it or a `.pin()` places it. Otherwise it counts as a Source.
- **Sensors.** `ferrule.hardware.generic` has one type for each electrical shape of a sensor (#223). The lead colours are those of EN 60947-5-2: BN for +, BU for -, BK for the output and WH for a second output.
  - `Sensor` is a 3- or 4-wire DC sensor. Its power is a Load from BN to BU. Each output is a `Contact` from BN to BK, and from BN to WH for a second output. `switching="NPN"` moves the outputs to BU. `contacts=` is "NO", "NC", "NO NC", "NO NO" or "NC NC". A row writes an NC output as `~PX1`, and the second output as `PX1.contact[2]`.
  - `Sensor2W` is a 2-wire DC sensor: one contact from BN to BU, NO or NC.
  - A sensor's output is a transistor (`Contact(solid_state=True)`). Rows from two sensor outputs that meet at a terminal are `rows-joined`, as rows from two PLC outputs are (#224). Wire each sensor to an input of its own, and OR the inputs in the PLC program. Rows from one sensor output and from switch contacts that meet stay the warning `paths-meet`.
  - A sensor with no `connector=` has a pigtail. Its leads are its pins, and you need nothing else:

    ```python
    class Pigtail(Sensor, switching="PNP"):   # leads BN, BU and BK on its own cable
        part = "AES-AP-1A"

    PX2 = Pigtail("PX2", "Part in place")
    ```

  - A quick-disconnect sensor names its connector, and its cordset mounts on it with no tag (#224):

    ```python
    class CylSwitch(Sensor, switching="PNP", connector=M8_3):
        part = "CPS9Q-AP-F"

    class M8Cord(Cordset, connector=M8_3):
        part = "CD08-0A-020-A1"

    LS1 = CylSwitch("LS1", "Clamp closed").mount(M8Cord())
    with power(DC_24V, ret=DC_0V):
        with wire(LS1):  sense(PLC1.x[3])   # LS1:BK to PLC1:X3
    ```

    The cordset takes LS1, and the BOM lists it on a line of its own. A row names the sensor's leads, BN, BU and BK, and each wire lands on the cordset's lead with the same pin number. `Connector(name, pins)` maps each pin number to a colour. `M12_4` (1 BN, 2 WH, 3 BU, 4 BK), `M8_3` (1 BN, 3 BU, 4 BK) and `M8_4` (1 BN, 2 WH, 3 BU, 4 BK) come from AutomationDirect's cordset sheets. A generic `Sensor("LS1", connector=M12_4)` in a drawing works too. A type of your own takes a connector as an option. Write `connector: Connector | None = None` when None means no connector, or `connector: Connector = REQUIRED` when each declaration must give one. `REQUIRED` is typed `Any`, so a type checker accepts it with no ignore. The build stops with `option-value` when a declaration leaves out a required connector, or gives a value that is not a connector.
  - A cordset whose sheet gives other colours lists every lead in `colours`, such as `colours = {1: "BN", 3: "BU", 4: "BK"}` for a 3-wire M12 cordset. A connector pin that nothing plugs into is spare, so a 3-wire sensor fits a 4-wire cordset.
  - An extension or a whip goes between the sensor and its cordset. You mount the pieces as a stack, from the sensor outward: `Prox18("LS2").mount([M12Ext(), M12Cord()])`, where `class M12Ext(Extension, connector=M12_4)`. Pins pass through each joint by number, and the panel wires land on the leads of the last piece.
  - A sensor with a connector and no cordset, or with a chain that ends in an extension, is the warning `cordset-missing`. A joint whose two pieces name different connectors is the error `connector-mismatch`. A row whose wire lands on a lead that the cordset lacks, such as WH on a 3-wire cordset, is the error `cordset-pin`.
  - `Style.labels.leads` says how a pin on a connector prints on the page: `"colour"` (BK), `"pin"` (4) or `"both"` (4 BK, the default, #235). The wire list prints the colour.
  - `LoopTransmitter` is a 2-wire 4-20 mA transmitter, a Through part from + to -. `Transmitter` has a power Load from + to 0V and an output OUT. `Rtd` has the pins A, B and B'. Their pin labels are unconfirmed.
  - An analog input and an analog output each state their signal with `signal=`, a range and a unit, mA or VDC (#225). `Input("CH1", signal="0..20ma")` in a device type says what the channel reads. `Source` and `Through` take `signal=` too, for what they put out. `LoopTransmitter` puts out 4..20 mA unless the declaration says otherwise, and `Transmitter` states no signal until the drawing or its part class gives one. A part that you can set to either range narrows it on its class line, and the declaration picks one:

    ```python
    class PT(Transmitter, signal=("4..20ma", "0..10vdc")):   # set by a switch on the part
        part = "PT-SEL"

    PT2 = PT("PT2", signal="4..20ma").pin({"+": DC_24V, "0V": DC_0V})
    with power(PT2.out):  sense(AI1.ch[2])   # AI1 is a C0-04AD-1, which reads 0..20 mA
    ```

    The declaration's text must be one of the class line's texts as written, so `PT("PT2", signal="4..20 mA")` is `option-value`. A text that does not read, such as `"0..10v"`, is `rating-value`, with the hint `write "0..10vdc"`. The check `signal-mismatch` (§9) compares each input that states a signal with the output that the build's rows connect to it. The sheet does not print the setting yet.
- **Pushbuttons and e-stops.** A quick drawing lists a button's contacts. A drawing with real parts mounts contact blocks on the operator (Sam, #226):

  ```python
  PB1 = Pushbutton("PB1", "Start", contacts="NO")
  PB2 = Pushbutton("PB2", "Stop", contacts="NC", color="red")
  ES1 = EStop("ES1", "E-stop", contacts="NC NC")
  with power(L1, ret=N):
      with wire(~ES1, ~PB2, Or(PB1, C1.aux)):  load(C1)

  PB3 = Pushbutton("PB3", "Jog").mount([ECX1040(), ECX1030()])   # a stack, front to back
  with wire(PB3.contact[1]):  load(R1)    # L1 to PB3:13, PB3:14 to R1:A1
  with wire(~PB3.contact[2]):  load(R2)   # L1 to PB3:21
  ```

  - `contacts=` lists one or two contacts in physical order: `"NO"`, `"NC"`, or two words such as `"NO NC"`. Each is a part of the family `contact`, and the first is the one that a bare `PB1` names. A button with more contacts takes blocks.
  - Each contact is marked by its position and its function. The first digit is the position, counted from 1. The second is 3-4 for NO and 1-2 for NC. So `contacts="NO NC"` is 13-14 and 21-22.
  - `EStop` is its own type, and it draws the mushroom (Sam, #226). When neither the declaration nor a class line writes `contacts=`, it has one NC contact on 11-12 until you mount a block on it. So `EStop("ES1").mount(ECX1030())` has one contact, the block's, on 11-12. The type marks that default contact `Contact(until_mounted=True)`, and the build drops it when a block whose parts join its family is mounted. A row writes `~ES1` for the first contact and `ES1.contact[2]` for the second.
  - A `ContactBlock` states `contacts="NO"` or `contacts="NC"`, and its type marks it 3-4 or 1-2. Mounted with no tag, it takes the operator's tag, has its own BOM line, and its contact joins the family `contact` on the operator (§4, Mounting). The build prints the block's position in front of its pins, so the second block of a stack prints 21-22 when it is NC. A block's contact draws the operator's symbol, so a block on an `EStop` draws the mushroom.
  - `lamp=True` makes an illuminated button. The part `lamp` is a Load on X1 with its Return on X2, and a row lights it with `load(PB1.lamp)` (Sam, #226). It draws the lamp symbol. The ANSI pilot-light look, with rays and a colour letter, is a later step (Sam, #226).
  - `color=` is the colour of the button, as text. Nothing reads it yet.
  - The contacts that `contacts=` writes, on the declaration or on a class line, always count, and the blocks number on after them. So `Pushbutton("PB4", contacts="NO").mount(ECX1030())` has 13-14 and 21-22. A button with no contacts and no blocks is the warning `no-contacts`.
  - AutomationDirect's GCX3221 and GCX3226 illuminated mushrooms ship with one NC block in the box, so each class writes `contacts="NC"` on its class line. The GCX3221 is momentary, so it is a `Pushbutton` whose `contact = Each(symbol="mushroom")` draws the mushroom head. The GCX3226 latches until it is turned, so it is an `EStop`. The GCX sheet allows three blocks deep, and a fourth in the stack is the warning `stack-depth`. A generic button states no limit, so ferrule checks none.
- **Switching on the return side.** When a contact sits between a coil and its return rail, start that wire from the rail, name its end, and pin the return there:

  ```python
  with power(DC_24V):
      with wire(Start("10")):              load(K1.coil)

  with power(DC_0V):                       # the guard is on K1's return side
      with wire(~Guard("11")) as K1_RET:   ...
  K1.pin(Return, K1_RET)
  ```

  The connections are the same as a contact drawn after the coil, and the renderer draws it there because it knows K1_RET is K1's return. The `.pin()` sits in the sheet, after the block, because the point only exists once the block has run. If K1's row is in a block with `ret=`, K1's return stays on K1_RET. A `.pin()` to a point that `as` names is part of the row, and `ret=` does not replace it. A `.pin()` to a screw or a terminal on that point is not part of the row. With `ret=`, it is a `pin-two-points` error.
- **Supply names are declared, never invented.** A rail fed by a supply is named by labelling the supply's output, the same call that puts a wire number on any part: `DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")`. Every wire on that point carries the rail's name, as SkyCAD does: a branch off 24vac-A *is* 24vac-A, so it gets no number of its own.
- **Draws and ratings.** A device type says what a part draws with `draw=` on a Load part, and what a part carries with `rating=` on a Through part, as the `Contactor` above does. There are four quantities:

  | Quantity | Example | Used for |
  | --- | --- | --- |
  | `Watts` | `Watts(1.5)` | A draw |
  | `VA` | `VA(sealed=7, inrush=70)` | A draw of an AC load |
  | `Amps` | `Amps(0.05)` | One current: a draw or a rating |
  | `HP` | `HP(5, volts="480vac")` | A motor's draw, or a rating |

  A declaration can write the number itself, as `MTR1` and `PRS4` above do. Each keyword is short for a quantity on the part or parts that the type names: `va=10` on a `GasValve` is `draw=VA(10)` on its coil, and `ma=15` is `Amps(0.015)`. You can write a keyword on a device of a part class, such as `RB105_DE("K1", volts="24vdc")`. The build reads the declaration's value. When the part class states another value for the same parts, the build warns `rating-differs` (§5, "Part classes", #210). The type's `takes` maps each keyword that fits to its kind (draw, rating, size, setting or volts) and its part:

  | Types in `ferrule.hardware.generic` | Keywords |
  | --- | --- |
  | `GasValve`, `Horn`, `HMI`, `ControlRelay`, `IgnitionControl` | `watts=`, `va=` or `ma=`, for what the load draws, and `volts=` |
  | `Contactor` | `watts=`, `va=` or `ma=`, for what the coil draws, `volts=`, and `hp=`, for the horsepower that its main poles can switch at the motor's voltage |
  | `Overload` | `amps=`, for the currents that it can be set to: one current, such as `amps=4`, or the lowest and the highest, such as `amps=(2.5, 4)` |
  | `Sensor` | `ma=`, for what the sensor draws for its own power, and `volts=` |
  | `Sensor2W` | `volts=` |
  | `LoopTransmitter`, `Transmitter` | `volts=`, and `signal=`, for the analog signal that it puts out, such as `"4..20ma"`. `Transmitter` takes `ma=` too, for what it draws for its own power |
  | `Motor` | `fla=`, for the full-load amps that the motor draws, `hp=`, for its size, and `volts=`. A motor may state both `hp=` and `fla=`. |
  | `PowerSupply`, `Breaker`, `Fuse` | `amps=`, for what it can carry or give |
  | `Transformer` | `va=`, for how many volt-amps x1 and x2 can give |

  - The type decides whether a number is a draw or a rating, and the recorder does not. `Transformer` writes `"va": ("rating", "x1", "x2")`, because its `va=` is how much it can give, not what it takes.
  - A keyword that the type does not take is the error `rating-keyword`. `GasValve("SV1", hp=3)` gets the hint `write watts=, va=, ma= or volts=`.
  - Every number must be above 0. `va=-5`, `va="10"` and `VA(sealed=0)` are the error `rating-value`, and the build leaves the value out. `ma=` becomes amps before the check, so `ma=1e-321` is an error too: it is 0 A as a float.
  - `draw=` takes `Watts`, `VA`, `Amps` or `HP`, and `rating=` takes `Amps` or `HP`. Anything else is `rating-value` too. A Through part takes `draw=` as well, for what a sensor draws for its own power. The part reads the numbers in the quantity that you write, and keeps a new quantity made from them.
  - The build lists each value in `BuiltDevice.values`: the parts it describes, its kind (draw, rating, size, setting, volts, tolerance or signal), the quantity, and the file and line that wrote it. A value that a part class states is in the list too, unless a keyword of the declaration replaces it (§5, "Part classes").
  - The checks of §7 read the values.
  - A setting is the range of currents that a device can be set to. Only `amps=` on a type's own `takes` can state one, and it describes one Through part. An `Overload` maps it to its poles. `amps=(4, 2.5)` is a `rating-value` error, with the hint `write the lower current first: amps=(2.5, 4)`. So are a tuple of three numbers, a list, and text such as `"2.5..4"`. A range on a type whose `amps=` is a rating, such as `Breaker("CB1", amps=(2, 4))`, is a `rating-value` error too.
- **Voltages are text.** Every voltage is written the same way: a number or a range, then `vac`, `vdc` or `vac/dc`. Case and spaces don't matter.

  ```python
  L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
  PWS1 = PowerSupply("PWS1", volts_in="100..240vac", volts_out="24vdc")
  T1   = Transformer("T1", primary="480vac", secondary="24vac")
  SV1  = GasValve("SV1", va=12, volts="24vac")
  R9   = ControlRelay("R9", volts="24vac/dc")
  ```

  - The recorder reads each one once, into a `Voltage` with a low end, a high end, and whether it is AC, DC or both.
  - Text that doesn't read is `rating-value`, and so is a bare number. The hint builds on what you wrote: for `"24v"` or `24` it is `write "24vac" or "24vdc"`.
  - A supply output pair gives AC or DC, as `Rail.supply()` does. So `volts_out="24vac/dc"` is `rating-value`, with the hint `write "24vac" or "24vdc"`, and the pair has no voltage. A range, such as `volts_out="24..28vdc"`, is accepted.
  - Only incoming rails need a voltage, and `Rail.supply()` is the only way to state one (#119). You declare the lines of one supply and its neutral in one call:

    ```python
    L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="208y/120vac")  # wye
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")                       # delta, no neutral
    L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")             # split phase
    UL, UN = Rail.supply("UL", neutral="UN", volts="120vac")                         # one line, 120 V to UN
    ```

    - `Rail.supply()` returns the rails in the order that it names them: the lines, then the neutral. A supply with one line and no neutral returns one rail, so write `(L1,) = Rail.supply("L1", volts="480vac")`.
    - `volts=` is the voltage between two lines of the supply: `"480vac"` means 480 V between any two of L1, L2 and L3 (#117).
    - A load sees a voltage only between two rails of one supply. Rails of two supplies have no voltage between them, even when both supplies state the same number. If the utility gives L and N and a UPS gives UL and UN, a load from L to UL or to UN gets no voltage and no `volts-mismatch`.
    - With one line, the short form is also the voltage from the line to the neutral: `"120vac"` gives 120 V from UL to UN.
    - With a neutral and two or more lines, a short form is `rating-value`, because it doesn't give the voltage from a line to the neutral. The hint works out the long forms from the number you wrote. For two lines at `"208vac"`, it is `write "208y/120vac" for a wye, or "104/208vac" for split phase`. For three lines, it gives the wye alone. The voltage to neutral keeps a decimal when a whole number would not agree within 1%, as in `"24y/13.9vac"`.
    - Split phase has two lines. `"120/240vac"` on three lines is `rating-value`, because drawings write a high-leg delta that way, and the build doesn't support one yet. The hint: `a high-leg delta isn't supported yet; write "240vac" and declare no neutral`.
    - A supply gives one voltage. A range, such as `"100..240vac"`, and `"24vac/dc"` are `rating-value`. So is a supply with no `volts=`. After any of these findings, the supply's lines have no voltage.
    - A supply with no lines is `rail-supply`. A name used twice, in one supply or in two, is `duplicate-tag`. A neutral with the name of one of its supply's lines is `duplicate-tag` too, and its hint is `give the neutral a name that no line of its supply has`.
    - Every rail name must be text that isn't empty. A name such as `True`, `1`, `""`, another rail, or `neutral=True` is a `rail-name` error. The rail then gets a stand-in name in angle brackets, such as `<True>`, so the build still runs. The hint is fixed for each kind of rail:
      - a line of `Rail.supply()`: `give each line a name in quotes, such as Rail.supply("L1", "L2", volts="480vac")`;
      - a neutral: `give the neutral a name in quotes, such as neutral="N"`;
      - an earth rail: `give the rail a name in quotes, such as Rail("PE", earth=True)`;
      - any other `Rail()`: `give the rail a name in quotes, such as Rail("L1")`.
    - A rail name with a colon is a `name-colon` warning, and the rail keeps the name as the file writes it:

      ```
      [name-colon] warning
       --> panel.py:5:10
        |
        |  X = Rail("R1:A1")
        |           ^^^^^^^ a colon makes 'R1:A1' read like a pin
        |
        = hint: write the name without a colon, such as Rail("L1"). The wire list and the pages print a pin as tag:pin, such as R1:A1
      ```

      The wire list, the lock and the pages print the pin A1 of R1 as `R1:A1`, and they print this rail the same way. The build still tells the two apart, because their ids are of two kinds (#208). The hint gives the example for the kind of rail from the list above.
    - The name of a supply's output with a colon, such as `PWS1.pos("R2:A1")`, is the same warning. The caret points at the name in the call that writes it. The hint's example names the output's part and the name without the colon, such as `.pos("R2A1")`. It leaves out the device, because the file may keep the device in a variable whose name is not its tag. The build checks the name where a row in `power()`, a `ret=` or a `.pin()` uses the output. In those places, a bare name such as `PS("W:1")` means the part that the type marks as the default for `power()`. So `PS("W:1")` gets the warning where that part is the supply's output. In `load(PS("W:1"))`, a bare name means the part that the type marks for `load()`. That part is not an output, so the build does not warn. A part that a mounted block adds to its host is checked the same way.
    - A device, strip or cable tag with a colon, such as `ControlRelay("K:1")`, is the same warning. The wire list prints a terminal or a core as its tag, a colon and its name, such as TB1:3. So a strip or cable tag with a colon reads like a pin too. The hint's example is the call without the colon, such as `ControlRelay("K1")`.
    - Two rails that the file names alike in text are `duplicate-tag`, also when the name has a colon. Two rails whose names are not text share a stand-in, so two `Rail(1)` are both `<1>`. Each rail stays a point of its own, and `number-two-points` reports the name that the two points share, as it does for two `Rail("L1")`.
    - `Rail.supply()` accepts a DC voltage, such as `"24vdc"`. Each point on a line of the supply shows that voltage. A load between two rails of a DC supply gets no voltage, because the build works out the voltage between AC lines only. For a DC supply in the panel, declare the supply as a device and state its voltage with its options, such as `volts_out="24vdc"`.
  - `Rail("L1")` declares a rail with no voltage, and `Rail("PE", earth=True)` declares the earth rail. The hints on `Rail()` are fixed text, and none is built from the values in the call:
    - `earth=` and `neutral=` take `True` or `False`. Any other value, a string included, is `rating-value`. The hint for `earth=` is `write earth=True` when the value is true, and `remove earth=` otherwise. The hint for `neutral=` is `remove neutral=`. The rail is an earth rail only when `earth=True`, but any true value picks the earth rail's hints for the other keywords, so they agree with `write earth=True`.
    - On a rail that is not an earth rail, `volts=` or `neutral=True` gives one `rail-supply` error, even when the call has both. The hint is `remove volts= and neutral= from Rail(), and state the supply's voltage and neutral with Rail.supply, such as L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="480y/277vac")`. The example builds with no finding.
    - So `Rail("L1", neutral="N", volts="120vac")` gets two findings: `rating-value` on `neutral=` and `rail-supply` on `volts=`. Both hints say to remove the keywords.
    - An earth rail gets one finding for each wrong keyword: `volts=` is `rating-value` with the hint `remove volts=`, and `neutral=True` is `rail-supply` with the hint `remove neutral=`.
    - After any of these findings, the rail has no voltage and is not a neutral.
  - When a load from a short-form line to N gets a `volts-mismatch`, the hint starts with advice for the rail. The advice uses the load's own number:
    - A 347 V lamp on a 600 V line fits a wye, because 347 × √3 is about 600: `if L1 is one phase of a wye, write volts="600y/347vac" in the Rail.supply() line that declares L1`.
    - A 120 V lamp on a 240 V line fits split phase, because 120 × 2 is 240: `if L1 is split phase, write volts="120/240vac" in the Rail.supply() line that declares L1`.
    - A load for AC and DC, such as `"120vac/dc"`, gets the same advice as a load for AC.
    - A load that fits neither, such as a 24 V valve on a 480 V line, gets only the usual hint.
  - Long forms give a lower voltage to the neutral. Only a rail takes them; on a part they are `rating-value`, and the hint gives both numbers to choose from.
    - `"480y/277vac"` is a three-phase wye: 480 V between lines, 277 V to neutral. 277 × √3 must be within 1% of 480.
    - Two numbers with a slash that are √3 apart, within 1%, are a wye in either order. `"480/277vac"` and `"277/480vac"` both mean `"480y/277vac"`.
    - `"120/240vac"` is split phase: 240 V between lines, 120 V to neutral. The lower number comes first, and the higher one is double it, within 1%. `"24vac/dc"` is not split phase, because its slash comes after the unit.
    - `"240/120vac"` is `rating-value`. Drawings write a high-leg delta that way, and the build doesn't support one yet. The hint: `a high-leg delta isn't supported yet; write "240vac" and declare no neutral, or "120/240vac" only if this is split phase`.
    - Any other pair of numbers is `rating-value`.
  - Following a hint always gives the right voltage, or no voltage to neutral. So a hint keeps one of the numbers you wrote. For `"480y/300vac"` it is `write "480y/277vac" if the lines are 480 V apart, or "520y/300vac" if each line is 300 V to neutral`. When the two numbers of a wye agree in the other order, as in `"347y/600vac"`, the hint swaps them: `write "600y/347vac"`. When the two numbers fit no form, the hint is `write "250vac" and declare no neutral, or write the two voltages that the supply's nameplate gives`.
  - The recorder reads a rail's voltage into two `Voltage`s: the voltage between lines and the voltage to neutral. `"480y/277vac"` and `"480vac"` therefore have the same voltage between lines.
  - A supply says what it puts out with its own options. The type's `takes` names the parts that each option describes: `"volts_out": ("volts", "pos", "neg")` on `PowerSupply`. A pair of parts means the voltage is between them. `takes` accepts only an option that the type declares as `str`.
  - The voltage in `HP(5, volts="480vac")` reads the same way.
  - A transformer's `primary=` and `secondary=` read the same way too, so `primary="480 VAC"` is fine. Each must be one AC voltage. A DC voltage, a range such as `"100..240vac"`, an AC/DC voltage or a value that is not a voltage, such as `primary=480`, is the error `option-value`, and its message says which.
  - The generic `Transformer` has no taps. Its primary is H1-H2 and its secondary X1-X2, whatever the voltages (#215).
  - A part class lists its taps in `primaries` and `secondaries`. Each maps a voltage to a `Tap`, the two pins that the voltage lands on. `PH50MLI` keys each tap under every voltage of its row on the sheet, such as 480, 460 and 440 V on `Tap("480v-3", "H1")`. On a part class with taps, a voltage that no tap fits, such as `"600vac"`, is the error `option-value` too. Its hint lists the taps: `give primary "480vac" or "460vac" or ...`.
  - A tap may link pins of the windings, as a dual-voltage primary does. The shop fits the link, so it is a `Jumper`. The build numbers it, and the wire list shows it:

    ```python
    from ferrule.hardware.generic import Tap, Transformer

    class DualPrimary(Transformer):
        primaries = {
            240: Tap("H1", "H4", links=[("H1", "H3"), ("H2", "H4")]),
            480: Tap("H1", "H4", links=[("H2", "H3")]),
        }
    ```

    `DualPrimary("T1", primary="480vac", secondary="24vac")` gets one jumper, from H2 to H3. `__all__` of `ferrule.hardware.generic` lists only the device types, so you import `Tap` by name. A shop's own type can pick its taps with `self.option_tap()` in `define()` instead.
  - The build lists each rail in `BuiltProject.rails`, and each other voltage in `BuiltDevice.values`. It works out the voltage at each point from them (§7).
- **Tolerance.** A part's `volts=` is the voltage on its nameplate. Most parts also run a little below or above it. `tolerance=` says how far (#118):

  ```python
  class Contactor(Device):
      coil = Load("A1", Return("A2"), tolerance=tolerance_of("contactor-coil"))  # -15 % / +10 %

  MTR1 = Motor("MTR1", volts="460vac")                            # ±10 %, from its type
  SV1  = GasValve("SV1", volts="120vac", tolerance=(0.15, 0.10))  # from the valve's datasheet
  MTR3 = Motor("MTR3", volts="460vac", tolerance=0)               # exact
  ```

  - `0.10` means 10 % below and 10 % above. `(0.15, 0.10)` means 15 % below and 10 % above. `0` means exact.
  - A device type writes the tolerance on a Load part, from the part's datasheet.
  - A drawing writes `tolerance=` on the device. It replaces the type's tolerance. It covers the same part that `volts=` covers.
  - On a type that takes no `volts=`, `tolerance=` is the error `rating-keyword`.
  - Each number must be from 0 to 1. Anything else is the error `rating-value`: a negative number, a number over 1, text, a list, or a tuple that does not hold two numbers.
  - A part with no tolerance is exact.
  - A type takes its tolerance from a data file with `tolerance_of()` (§7). `tolerance_of("motor")` names the row. The type holds no number. The build looks the number up in the data files. A drawing may write `tolerance=tolerance_of("contactor-coil")` too. In `ferrule.hardware.generic`, the windings of `Motor` take ±10 %, and the coil of `Contactor` takes -15 % / +10 %. The other generic types have no tolerance, because no source for one has been found yet.
  - The `contactor-coil` row is one maker's figure, for one series of contactors. The generic `Contactor` uses it as the default for every contactor until Sam enters a standard's figure from its text (#215). A part class restates its coil with the figure from its own sheet: `coil = Load("A1", Return("A2"), symbol="coil", default=True, tolerance=(0.20, 0.10))`.
  - When a tolerances table has a problem, no part gets a tolerance from a data file (§7, Data files).
  - A kind that no tolerances table lists, such as `tolerance_of("lamp")`, is the error `rating-value` at the line that names it. So is a number that does not read, such as `tolerance=1.5`. The build can't tell how far such a part may run from its voltage. So the `volts-mismatch` check gives it the widest tolerance that reads, `(1, 1)`, and reports it only when it fails even then, such as a 24 VDC motor on 480 VAC. That finding names no tolerance. The tolerances table must list each kind that ferrule names. So only a kind that your own type or drawing names can be unlisted.
  - The build lists each tolerance in `BuiltDevice.values`, with the kind "tolerance".
- **Bonding to earth.** Earth pins land on PE ground terminals, and 0 V is never bonded through a device's earth pin. The earth rail is declared: `PE = Rail("PE", earth=True)`. An earth pin may land only on the earth rail's point; anywhere else, such as on 0vdc, a 0 V rail or L1, it is an error with the hint "pin it to PE", and a project that declares no earth rail gets an error that says to declare one. Shield pins may land on the earth rail too. A supply output is bonded to earth with its own pin, as on a grounded 0 V system: `PWS1.pin("-", PE)` or `T1.pin("24v-3", PE)`. The build reports an info at the line that makes each bond: "0vdc is bonded to PE". A bond connects two points without making them one, so no wire changes its name: earth wires stay PE, 0vdc wires stay 0vdc, and the bonding wire is PE. Bonding 0vdc and 24vac-B to PE therefore joins neither to the other. Any other pin on the earth rail puts a circuit on earth, which is an `earth-rail-circuit` error: a row that starts from PE into a load, or a Return pin pinned to PE (#74, #76). A coil pin that one row lands on PE and another on 0vdc joins PE to 0vdc. That is a `two-sources` error (#75).
- **Tag, then description.** The second positional argument is always the description, as on the drawing (`LimitSwitch("LS3", "Sail")`). A part that you can buy is a subclass of its type, and the declaration names the class: `C0_10DD2E_D("PLC1", "PLC")`. The class states the part number, the maker and a short description of the part (§5, "Part classes", #209).
- **Factory lead colours** are declarations, `LimitSwitch("LS3", "Sail", leads={"in": "ORG/BRN", "out": "WHT/ORG"})`: they come with the part, not the wiring.

- **The project.** `Project("Tumbler", numbering="sequential")` names the drawing package and sets its options. It is a plain call under the import, not a block. `numbering` is the wire-number format (#67): `"sequential"` or `"sheet-line"`. Without a `Project`, the name is the file's stem and numbering is sequential. A second `Project` is an error, and so is a format that does not exist. Settings that describe the package live here, and run options such as `--strict` stay on the command line (#73).

  ```python
  Project("Line 3", customer="Acme Foods", job="1042", drawing="E-100",
          drawn_by="J. Smith", date="2026-12-17", checked_by="")
  ```

  The other keywords are the title-block data, each as text (#234): the customer, the job number, the drawing number, who drew the drawing, its date, and who checked or approved it. The title band of every page prints a cell for each keyword that you state, with its caption, between the sheet's title and the sheet number. A keyword that you leave out prints nothing, and empty text prints a blank cell to fill in by hand. A value that is not text, such as `job=1042`, is a `text-value` error, and the band leaves that keyword out.
- **Where a device is mounted** comes from the `with LOCATION:` block it is declared in (`with MAIN:`, `with MACH:`). A Location block holds declarations only; a `power`, `wire`, `load`, `sense` or `feed` inside it is an error. A device or strip declared outside any Location block is an error. A block can be reopened as often as you like (`with MACH:` again further down), so declarations can follow the machine's sections or functions. A rail declared inside a Location block is mounted there, where its bar is: `with MAIN: PE = Rail("PE", earth=True)`. A rail declared outside every block has no location, and that is not an error, because an incoming line can come from anywhere. Named points have no location. Cables sit outside the blocks, because their `ends=` span two locations (#205). Location is build, not hookup: it frames what you're building, while sheets and the lock say how it connects.
- **Doors** are sub-locations: `with MAIN.door:`. The rows decide how wires cross the hinge. If a row names a strip on the door, its wire goes through that strip. If it names none, the wire goes straight to the device on the door, and there is no finding (#87). A strip on a door is declared in the door's block, like any other strip.
- **Configured devices.** Some devices are wired to suit the supply: a 9-lead motor's lead joins, a control transformer's primary and secondary links. The configuration is a declaration option (`Motor("M1", ..., volts="230vac")`, `Transformer("T1", primary="240vac", secondary="24vac")`) from which the device type derives its internal jumpers; a check compares it with the supply actually connected.
- **Single phase on a three-pole starter.** Declare `Contactor("C3", "Pump", single_phase=True).mount(OL3)` when a single-phase motor runs through a three-pole contactor and overload. The overload type declares the jumper that this adds: from the overload's second output (4T2) to the contactor's third input (5L3). Line 2 then passes through pole 2 and pole 3 in series. All three overload heaters carry current, so the overload trips correctly. You give the starter two lines: `with power(L1, N): with wire(C3, OL3("L13,L14")): load(MTR3)`. The jumper is a wire like any other, so the build draws it and numbers it. Lines land on the poles in the order the type lists them, so a row never says which screw a line uses.
- **Jumpers supplied with a device.** Relay modules and similar devices ship with removable links between adjacent commons. Their contacts are symmetric (RS4N-DE: NO across 9–13, 10–14, ...; no terminal marked COM), so the declaration says which side is the common and which pins are linked: `.pin(("15", "14", "13"), AC_24V_A, jumpered=True)`. The feed wire lands on the pin written first: 15 here, as on the Tumbler drawing. The links carry it to 14 and 13. A link between adjacent pins on different points is left out, and the build reports an info that names the pins ("15 and 16 are not jumpered together"). Linked pins on different points are an error.
- **Safety channels.** A device used for a dual-channel safety function declares which of its parts form the pair: `EStop("ES1", contacts="NC NC", safety=(1, 2))`. Devices that are dual-channel by nature (light curtains, coded gate switches, two-hand controls) get it from their type. Which controller inputs and test outputs the pair uses is derived from the rows. The resulting checks are consistency warnings only: ferrule does not validate safety functions; performance levels (ISO 13849) stay with the safety engineer.
- **Accessories** are devices mounted on a host: `Contactor("M1").mount(SurgeSuppressor("SUP1"), AuxBlock("AUX1"))`. Each is a BOM line, but its pins connect straight to the host's: no wires, numbers or terminals, and its location is the host's. One either sits across a host part (a suppressor across the coil) or adds parts to the host. An aux block adds `M1.aux[2]`, and a timer module adds a timed contact to the state table. Its faces say which hosts it fits (§5). A mechanical interlock is mounted on two hosts (Devices on two hosts, below).
- **Mounting.** `.mount()` pairs a face of each device that it names with a face of the device that the device goes on (§5, Faces). A plug pairs with a socket of the same kind:

  ```python
  C1 = Contactor("C1").mount(OL1, AuxBlock("AUX1"))    # each device takes the face that fits it
  MI1.mount(left=C1, right=C2)                         # a keyword names a face
  PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1030()])   # a stack, front to back
  ```

  - The device whose `.mount()` runs is the receiver. A positional device goes on the receiver, or on a device that the same call mounted before it.
  - A keyword names a face of the receiver. If the receiver has no face by that name, it names a face of the device that the keyword mounts. A keyword that names no face of either device is a `mount-face` error, and its hint lists the faces of both.
  - A list is a stack. Its first device goes on the receiver, and each one after it goes on the device before it in the list.
  - `C1.mount(OL1)` and `OL1.mount(C1)` pair the same faces. Several calls add up, so `C1.mount(OL1)` on one line and `C1.mount(AUX1)` on the next mount both.
  - Two faces are interchangeable when neither has pins, both have one kind, and both are plugs or both are sockets. They can be on either device. A contactor's front and side aux sockets are interchangeable, and so are an interlock's two plugs. Positional devices fill them in the order of the call, after the keywords of every call take their faces: in `MI1.mount(C1, left=C2)`, C1 takes the right plug. Several calls fill them in the order of the receivers' tags, then of the tags of the devices that each call names. So moving a `.mount()` line changes nothing (#201, #218).
  - Two faces with pins are identical when they have one kind and the same number of pins, and both are plugs or both are sockets. When you list several devices in one call from the side that holds such faces, they fill the faces in the order of the receiver's type: `relays.mount(R5, R6, R7, R8)` puts R5 in the first socket and R8 in the fourth (#216). Only devices with a face that pairs with these faces, pin for pin, count as several. A keyword holds its face in any call, and the devices fill the faces that no keyword holds: `relays.mount(R5, R6, s1=R7)` puts R7 in the first socket and R5 and R6 in the next two. The faces never fill across calls. Each call fills them from the first free one, so two calls that fill them are a `mount-misfit` error. Its hint writes one call with every device, and keeps each keyword device on its face. When the faces can't hold every device, the hint says how many to mount elsewhere (#218).
  - One device for a choice of faces with pins is a `mount-misfit` error, from either side: `relays.mount(R5)`, `R5.mount(relays)`, or a suppressor beside two coils. Its hint names the keyword that picks each way, as in `name the face: K1.mount(set_face=SUP1) or K1.mount(reset_face=SUP1)`.
  - A device that one call names twice is a `mount-twice` error. A call that names the receiver itself, or a value that is not a device, is a `mount-item` error. The recorder reports both.
  - Devices mounted on each other in a cycle, such as `B1.mount(plug=B2)` and `B2.mount(plug=B1)`, are a `mount-cycle` error. None of them is mounted.
  - A part class may mount the accessories that ship with it. It calls `self.mount(...)` in `__post_init__`, after `super().__post_init__()`.
  - Add to a device before you use it, such as on the line that declares it. A row that names the device or one of its parts uses it, and so does a `.pin()` on it or with it as the target, and a `.spare()` on it. A later `.mount()` that puts a plug into a socket of that device is a `mount-late` error, whichever device the call starts from. So `load(M1)` and then `M1.mount(AuxBlock("AUX1"))` is late, and so is `AUX1.mount(M1)`. In a chain, `.mount()` comes first: `C1 = Contactor("C1").mount(OL1).spare("A1", "A2")`. The device that plugs in may be used first, so `OL1 = Overload("OL1").spare("95", "96")` before `C1.mount(OL1)` is fine. A mechanical interlock gives a contactor no part to name, but the contactor's socket takes its plug, so it counts too. Mounting uses nothing, so a part class may mount in `__post_init__`. Whether a call is late depends on the order of the file, an exception to #201 (#219).
- **Accessory parts on the host.** An aux block's type declares `parts_on_host = True`. Once the block is mounted, rows name its parts on the host:

  ```python
  AUX1 = AuxBlock("AUX1")                    # a part named aux, on 53-54
  M1 = AuxContactor("M1").mount(AUX1)        # a built-in aux on 13-14

  with wire(M1.aux[2]): load(R1)            # the block's contact
  ```

  `AuxBlock` and `AuxContactor` stand for types that you write, as the tests do. The block's type has a plug, and the contactor's type has a socket of the same kind.

  A part named X on the block joins the host's family X. The host's own parts come first. Then come the parts of each block, in the order of the host's faces that hold them. The blocks of a stack come from front to back. Here the built-in aux is `M1.aux[1]` and the block's is `M1.aux[2]`. A family with one member keeps its plain name, unless the host's type declares the family with `Each`. Such a family is always indexed, so a pushbutton's lone block contact is `PB1.contact[1]`, as its own contact would be (#226).

  The number counts the devices that are mounted, not the faces. So relays in sockets 2 and 4 of a `RelayModule`, and in no other socket, are `coil[1]` and `coil[2]`: `coil[1]` is the relay in socket 2, and `coil[2]` the relay in socket 4. A relay alone in a module keeps the plain name `coil` (#220).

  The host gets only these names. `M1.aux[2]` names the block's part, and the block keeps its own parts and pins. Every declaration on the block's type reads the block: its `Jumper`s, `guards=`, `Joins`, faces and `check(view)`. In those declarations, a face name and a colon, such as `plug:coil`, names something on the device on the other side of that face (§5). `.pin()` and `.spare()` on the block apply to the block, and to the blocks mounted on it (below). On the host, they reach a block's pins by the names that rows use, such as `M1.spare("aux[2]")`.

  The pins keep the labels of the block's type, because those are the screws on the block. The wire list, rows and findings show them under the host's tag: `M1:53`. Two pins on one host that print the same label are a `label-clash` error, and the block's pins are then shown under its own tag. A block with no tag of its own has only the host's tag to show them under. If one of its pins has the name of a pin already shown there, the wire list would name two screws alike, so the build reports `pin-clash` at the block's mount (#228). Suppose a block with a tag of its own and a block that borrows the host's tag have pins with the same names. The block with the tag of its own prints its pins under that tag, such as AUXA:x1. So the build reports nothing, whatever the face order (#231). A bare `M1.aux` when the family has more than one member is a `bare-family` error, and its hint lists the members. The row still counts as a use of each device in the family, so the build reports none of them as `device-unused`. A row that names the block or its part (`AUX1`, `AUX1.aux`) is an `unknown-part` error whose hint gives the name on the host. The finding does not depend on whether the row comes before or after the host's declaration.

  A block can be mounted on another block: `PB1 = Operator("PB1").mount([B2, B3])` puts B2 on PB1 and B3 on B2. Rows then name the parts of both blocks on PB1, the first device down the stack that is not a block. A row that names them on B2 (`B2.block[2]`) is an `unknown-part` error, and its hint gives the name on PB1. A bare `B2.block` is a `bare-family` error, and its hint lists the names on PB1. Neither finding depends on whether the row comes before or after PB1's declaration, and the run goes on to the build in both cases. B2's own declarations name the parts of its stack as PB1 does. So `B2.spare("block[2]")` and `B2.spare("33")` reach B3's contact, and `B2.spare("block")` is an unknown name. The block is still a BOM line, located with its host. A mounted device whose type does not declare `parts_on_host`, such as an overload or a suppressor, keeps its own tag.
- **Devices mounted on devices.** An overload plugged onto its contactor is mounted too, but keeps its own tag because rows use it: `C1 = Contactor("C1").mount(OL1)`. The row still shows both (`wire(C1, OL1("L4,L5,L6"))`); the point between them is made by mounting, so it has no wire and gets no number. Mounting puts the overload's plug into the contactor's socket of the same kind and joins their pins (§5). Devices stack the same way: a contact block goes on an operator, and the next block goes on that block.
- **A mounted plug pin carries no wire.** The plug's pin sits in the socket's screw, so a wire to it lands on that screw (#216). In a reversing starter whose overload is mounted on C1, the row from C2 to `OL1.poles` asks for a wire to OL1:1L1. The wire list runs that wire from C2:2T1 to C1:2T1, the screw that holds the plug. The drawing still draws it to OL1:1L1, as the row does. A `.pin()` on a plug pin lands the same way. In a stack, the wire lands on the socket at the bottom.
- **Devices on two hosts.** A mechanical interlock clips into a socket on each of two contactors, so you mount it on both:

  ```python
  MI1 = MechInterlock("MI1").mount(C1, C2)
  ```

  The generic `Contactor` has a socket for the interlock, and `MechInterlock` has two plugs, `left` and `right`. They have no pins, so they are interchangeable. C1 takes the first and C2 the second. `C1.mount(MI1)` and `C2.mount(MI1)` on two lines mount the same faces. The socket is then taken. A block that a later call mounts on the same socket finds no free socket.

  Every plug that the type declares needs a host. A device that fits one host or another, but not both, needs two types, one for each plug.

  The build checks the mounting of each device, and reports the first of these mistakes:

  - A block mounted on two devices is a `mount-twice` error. A block names its parts on its host, so it can have one host only. Each host still names the block's parts, so a row or a `.pin()` that names one of them on any host reads the same in every order of the declarations. The build drops the block, and the row or `.pin()` connects nothing to it.
  - A device mounted on more devices than it has plugs of that kind is a `mount-twice` error. The finding counts every plug of that kind, also one that a keyword holds. A face that two calls name by keyword is a `mount-twice` error too.
  - A device that fits no face of the device that a call mounts it on, or that fits it in two ways, is a `mount-misfit` error at that call. So are two calls that fill the same faces with pins by place.
  - A plug that no device takes is a `mount-free-plug` error. Mount the device on the other device that it clips to.

  A device with one of these mistakes has no hosts: none in its rule's view, and none in the built project. It joins none of its pins, and the mistake is its only finding (#80). The order of the declarations changes none of this.

  The interlock is a BOM line of its own, located with its hosts. If its hosts are in two locations, the build reports a `mount-location` error. A face prefix in its type, such as `left:coil`, names the contactor on that face.

  The interlock's type declares its rule. It warns when the coil circuit of either contactor has no NC contact of the other contactor in series (§9). The coil circuit is the circuit of the contactor's default Load part, the part that `load(C1)` means. An NC contact on a block mounted on a contactor counts as the contactor's own.
- **Expansion modules.** A module that plugs into a PLC's CPU draws its logic power through the CPU's bus, and no wire carries it. The declaration names the CPU (#127):

  ```python
  PLC1 = C0_10DD2E_D("PLC1", "PLC").pin(...)
  AI2  = C0_04THM("AI2", "Therm card", cpu=PLC1)
  ```

  - The module's draw counts on the supply output pair that gives the CPU's logic part its voltage. That is the pair that counts the CPU's own logic draw (§7).
  - `cpu=` is an option of the `PlcModule` type, not a word of the language. The type declares the module's power with a `Bus` (§5). A type of your own can give its option another name, such as `rack=`.
  - A module with no `cpu=` is a `bus-host` error at its declaration. The hint is `write cpu= with the device that AI2 plugs into`.
  - A `cpu=` that names no declared device, such as `cpu="PLC1"`, is a `bus-host` error. So is a device with no Load part named `logic`, such as a supply or another module. The hint of each is `name the device that AI2 plugs into in cpu=`. `cpu=` on a CPU is a `bus-host` error too, and its hint is `remove cpu=`.
  - Python needs the CPU declared before the module that names it. The result does not depend on the order of any other declaration.
- **Parts of one device.** `M1.coil`, `M1.poles`, `M1.aux` can each appear on a different sheet; they are one contactor because they share a name. That gives cross-references, one BOM line, and a check that no contact is used twice. Several contacts are indexed: `M1.aux[1]`. The device names the parts of its mounted blocks in the same family (Accessory parts on the host, above).
- **The bare name.** A row can name a device instead of one of its parts: `wire(LS1)`, `load(M1)`. Parts are the Load, Source, Through, Input and Transform entries of a type. A `Group`, and a lone `Pin` such as a return, are not parts. A type with one part needs nothing. A type with several parts marks at most one part per verb `default=True`: a contactor is its poles in `wire()` and its coil in `load()`. Naming the default part is also correct (`load(M1.coil)`). Every other part must be named in the row (`M1.aux`, `MTR2.speed`). A mounted block's `default=True` mark does not count on its host. A host's own default, or its only part of its own, stays its bare name when blocks are mounted beside it. A host with no part of its own, such as a pushbutton operator, means a block's contact when that contact is the only part that rows can name on the host: `wire(PB1)`. With two blocks, a bare `PB1` is a `no-default` error that lists `contact[1]` and `contact[2]`. `wire(MTR2)` is an error, because the motor's speed switch would read as the motor in series. The error lists the motor's parts. No mark counts in `feed()`: a bare name there needs a device with one part. In `power()`, a mark on a Source counts before a mark on a Through part.
- **State table.** A switching type lists in `moves` which part moves which, and it carries a state table only when a check needs one (decisions #165). A state table gives the states, the state the drawing shows, and which contact parts close in each. The device type supplies it (contactor: off/on; pushbutton and e-stop: released/pressed; pressure or float switch: below/above; overload: normal/tripped), so most declarations write nothing. `~` means the NC contact (decisions #161). Selectors with three or more positions declare a cam chart: `Selector("SW1", positions=("HAND", "OFF", "AUTO"), drawn="OFF", cam={1: "HAND", 2: "AUTO"})`. A row picks a contact by its label (decisions #170, form not decided). An operator takes its contact blocks with `.mount()`, as in `EStop("ES1", contacts=None).mount([ECX1030(), ECX1030(), ECX1040()])`, and each block is a BOM line (#226). A row must match the block: `~ES1.contact[1]` on an NC block. A mechanical interlock is a device of its own, mounted on both contactors: a BOM line and the fact "never both on". The table is also what a simulation needs.
- **Contacts.** The plain name is the NO side, `~` the NC side (decisions #36). A form C (changeover) contact is two Through parts sharing the common pin: `PDS1` is C–NO, `~PDS1` is C–NC, and both rows land on the same point at C. Two-position selectors work the same way. With three or more positions, a row picks the contact by its label (decisions #170, form not decided).
- **Spare on purpose.** `.spare(...)` declares pins that are deliberately left unconnected. It takes pin names (`"WH"` for a sensor's lead), parts (`"ch[2]"` for a spare relay channel), or nothing for the whole device (a module that is fitted but not used). It clears the unconnected-pin error and counts the pins as spares. An unused device stays on the BOM: it is physically there. Earth pins refuse it. On a strip, `.spare()` takes the markings of terminals instead (§2, Terminal strips). No part, pin or face of a device type can be called `spare`, or have the name of another method or field of `Device`: that is the error `part-name`.
- **Spare conductors.** A core of a cable or a lead of a cordset that no wire lands on is a spare, with no `.spare()`. `note=` says what to do with it: `W4.spare("RD", "WH", note="cut")` or `W5.spare("OR", note="wrap, heat shrink")`. The note is free text. ferrule prints it and reads no meaning into it, so "cut" is a word like any other. The note of a cordset's lead goes on the cordset or on the sensor's pin: `PX1.spare("WH", note="cut")`. A sensor with a pigtail, the cable that is molded into it, takes a note on a lead in the same way. A device type says that its pins are such leads with `pigtail = True`. The page prints the conductors and then the note, such as "RD, WH cut". When no page prints a note, the build reports `note-not-drawn`. A note is for conductors only. On any other pin, contact or terminal, and on a lead of a ZIPLink cable or an extension, it is the error `spare-note` (decisions #236).
- **Spare contacts.** When a row uses one side of a contact set, the other side is a spare without saying so: OL1's NO 97–98 when its NC 95–96 is wired. A contact set that no row uses needs nothing written either, when no wire, `.pin()` or port is on a pin of its own. That makes no pin of another part a spare, such as the coil pin under a timer block. There are three cases for a contactor, a relay or an overload. When some of its contacts are used and others are idle, there is no finding. When the part is wired and nothing uses any contact that it moves, the build warns with `contacts-unused`. When nothing is hooked up to the device at all, no contact of it is idle, and the build reports `device-unused` or each pin with `unconnected-pin`. The last case holds for a device that is mounted on another one or has another one mounted on it. Once one pin of a contact set is wired, each other pin that the wired side needs must be connected or marked. A coil, a supply pin, an Earth pin and a PLC point always need a connection or a `.spare()`, and so does the transistor output of a sensor (decisions #236).
- **Spare taps.** A terminal that the device's configuration doesn't use is a spare without saying so, such as the 240 V and 115 V taps of a `PH50MLI` declared with `primary="480vac", secondary="24vac"`.
- **Wire numbers** go inline when they matter to the reader, as a call on the device the wire leaves: `C1("L6,L7,L8")`, `R1.ch[1]("13")`. Otherwise the build derives them, continuing after the highest inline number in source order, and records them in the lock. The format is a project setting: plain sequential (Tumbler: 1, 2, 3) or sheet-line with a letter for a second point on the same line (the washer: 20-1, 17-1A).
- **A number belongs to the circuit point, not a wire.** New wires on a locked point inherit its number; a new point gets the next free one. A point on a rail is named by the rail; a number written on it is a warning.

## 5. Class model

Fourteen primitives, in four groups. A new device type is a combination of them, not new build code.

A type composes small primitives and takes no keyword argument for each variant. The depth is 1 or 2 and never over 3 (Sam, 2026-12-16, #251). For example, a part class derives from a generic type, and the generic type composes the primitives.

**Connections**

| Primitive | What it is | Example |
| --- | --- | --- |
| Pin | One physical screw or lead. May carry two labels, the screw number and a function, drawn as "9 / L1". | `A1`, `13`, `BN`, `X3` |
| Part | A pair of pins with a role: Source, Through, Load, Input, Transform or Reference. Parts may share a pin: a form C common, a stack light's lamp common, a relay module's coil common. | A coil (A1–A2), an aux contact (13–14) |
| Group | Parts that share a common and a current budget. It names parts that the type already declares, and adds no connection. | PLC inputs X1–X4 on common C1; outputs Y1–Y6 on V1 and V2 |
| Device | A named thing made of parts and groups, with a part number and, if it switches, a `moves` list. May be mounted on a host device (an accessory). | M1, PLC1, PRS4, a coil suppressor |
| Face | A place on a device type where devices fit together, declared with `Attach`, with a kind and optional pins. It is a socket, or a plug when declared `plug=True`. `.mount()` puts a plug into a free socket of the same kind. | A contactor's load side, socket 2T1 4T2 6T3; an overload's line side, plug 1L1 3L2 5L3 |
| Point | A set of connected pins: one circuit point, with its wire number, locked once derived | Wire 105, rail 24V |

**Electrical**

| Primitive | What it is | Lives on |
| --- | --- | --- |
| Supply | AC/DC, volts, phases; or a signal: type K mV, 4–20 mA, 0–10 V. Built so far: `Rail.supply("L1", "L2", "L3", volts="480vac")`, a supply's options such as `volts_out="24vdc"`, a load's `volts=`, and an analog signal in mA or VDC, `signal="4..20ma"` (§4) | Points (rails), Transform outputs, Input, Source and Through parts |
| Draw | What a load consumes: watts, VA or amps, plus inrush. Built so far: `draw=Watts(...)`, `VA(...)`, `Amps(...)` or `HP(...)`, and keywords such as `va=` (§4) | Load parts |
| Rating | What something can carry: amps, volts, AWG range, SCCR. Built so far: `rating=Amps(...)` or `HP(...)`, `amps=` (§4), and `per_point=Amps(...)` and `per_common=Amps(...)` on a Group | Through parts, groups, terminals, wire |

Most checks are one comparison: is the total Draw on something within its Rating, at that Supply? For signals: does the Supply's signal type match what the input accepts?

**Physical**

| Primitive | What it is |
| --- | --- |
| Terminal | A landing position: a KN-T12, a ZIPLink point |
| Bank | Terminals of a strip that are jumpered together into one point |
| Location | Main panel, HMI panel, machine/field; decides what passes through terminals and cables |

**Decisions**

| Primitive | What it is |
| --- | --- |
| Option | One candidate choice with its facts: positions, feeds, part count |
| Check | A rule that reads the model and reports an error, warning or info |

```python
class Card(Device):
    y1 = Through("V", "Y1")
    y2 = Through("V", "Y2")
    x1 = Input("X1")
    com = Pin("C")
    outputs = Group("y1", "y2", common="V", per_point=Amps(0.5), per_common=Amps(1.0))
    inputs  = Group("x1", common="C")
```

A `Group` names parts that the type already declares, so rows name the same parts as before (`wire(CD1.y1)`). It adds no part, no connection and no new way to wire (#120). `C0_10DD2E_D` returns its groups from `define()`:

```python
parts["inputs"]  = Group("x[1]", "x[2]", "x[3]", "x[4]", common="C1")
parts["inputs2"] = Group("x[5]", "x[6]", "x[7]", "x[8]", common="C2")
parts["outputs"] = Group("y", common=("V1", "V2"), per_point=Amps(0.1), per_common=Amps(0.6))
```

- Each entry names a part, such as `"y[1]"`, or a family, such as `"y"` for every part `y[1]`, `y[2]` and so on.
- `common=` names one pin or more, the way `.pin()` reads a name. The build does not connect them.
- The parts are all Through parts, which make an output group, or all Input parts, which make an input group. A part may be in one group only. Each pole of an output has exactly one pin in `common=`. The other pin is its far pin, where its load goes. A type that breaks any of these rules raises TypeError.
- An output group's ratings are `per_point=` and `per_common=` in the type, each an `Amps`: the most that each output carries, and the most that the common carries. A generic type leaves them out, and a part class restates the group with them, as `C0_10DD2E_D` does (§5, "Part classes", #210). A value that is not an `Amps`, such as `per_point=0.5`, or a wrong `Amps`, such as `Amps(-1)`, is `rating-value` at its keyword, and the group has no rating there.
- An input group records its common. Nothing checks an input group's current, so `per_point=` or `per_common=` on it is `rating-value`.
- A type that contradicts itself raises `TypeError` when you declare a device of that type. Examples are an entry that names no part or family, a group that mixes Through and Input parts, and a part in two groups.
- `BuiltProject.groups` lists each group of each device, with its parts, its common pins, its ratings and the current through each output and its common (§7).
- The I/O list reads a device as an I/O module when its type declares an Input part or a `Group`. It lists every Input part of the device as an input, and every Through and Source part as an output, whether a group holds the part or not. So when you write a type with an Input part, each of its Through parts shows in the I/O list as an output. A drive type with a run input `Input("DI1", "DCM")` and a power pole `Through("L1", "T1")` lists the pole as an output channel.
- An Input, a Through or a Source part can state the PLC address of its channel with `address=`, such as `Input("X1", address="X001")`. The part keeps the text as the type writes it, because each family of PLC writes its addresses its own way. A value that is not text, or is blank, raises TypeError. `C0_10DD2E_D` states X001 to X008 and Y001 to Y006, as CLICK prints them, because CLICK numbers the CPU's own points from 001. The I/O list prints the address as written. The build joins the nickname file to the channels by it, and reads both sides as CLICK addresses there, so `x1` and `X001` join (§10, The nickname file; #211). An expansion module's address depends on its slot, and the drawing doesn't state the slot yet (§11, PLC racks). The CLICK project assigns each analog channel a DF register. So `C0_04THM` states no address.

### What a device type declares

A device type says how it fits, what is joined inside it, and what rules apply to it. The build reads these declarations, so it holds no code for any one kind of device (#77).

- **Faces.** The idea comes from IronCAD, where catalog parts carry magnetic attachment points and snap together when their kinds match. Mounting a device (`C1.mount(OL1)`) is the drop. A face is a place on the device, declared with `Attach`. Its name is the attribute's name. The build reads the name in two places only: a keyword of `.mount()`, and a face prefix in the type, such as `top:coil`. A face is a socket unless the type declares it with `plug=True`. The build puts a plug of one device into a free socket of the same kind on the other and joins their pins in order. When both faces give their pins numbers, such as `Attach("BN", "BU", "BK", kind="connector", plug=True, numbers=("1", "3", "4"))`, the build joins the pins with the same number instead, and a pin whose number the other face lacks stays empty (#224). The point that joins them has no wire and no number (#62). Mounting places that point nowhere. A `.pin()` on either pin places it, so `.pin(Return, DC_0V)` on a solenoid puts its suppressor's pin on DC_0V too. The `.pin()` is a `pin-two-points` error only when a row, a supply, a jumper, an `as` name or another `.pin()` puts the point elsewhere (#80). The kind holds the direction: a contactor's line side and load side have different kinds, so an overload fits only below it and a motor protector only above it. A kind can be a pole layout or one maker's series. With a maker's series, only the overloads made for that contactor fit.

  A positional device looks for a face on the receiver first. Then it looks on each device that the same call mounted before it, in the order of the call. On each device, it looks at the faces in the order that the device's type declares them. A face holds one device. A mounted device brings its own sockets, so devices stack. A contact block with a plug and a socket fits an operator, and the next block fits onto it. A block with no socket ends the stack. When a plug matches several free sockets that have no pins, the sockets are interchangeable, and the plug takes the first one that the search finds. Plugs with no pins and of one kind are interchangeable too. A mechanical interlock has two such plugs, and the first device that it is mounted on gets the first plug. When the faces have pins, as two coils do, the device fits in more than one way, and that is a `mount-misfit` error. Its hint names the keyword that picks each way. A device with no free face of its kind is a `mount-misfit` too, and its label names the devices that took the faces. A device that does not fit adds nothing to its host and joins none of its pins, so the `mount-misfit` is its only finding (#80).

  ```python
  class Contactor(Device):
      coil  = Load("A1", Return("A2"))
      poles = Through(*_THREE_POLES)
      line  = Attach("1L1", "3L2", "5L3", kind="iec-3p-line")   # a socket for a motor protector
      load  = Attach("2T1", "4T2", "6T3", kind="iec-3p-load")   # a socket for an overload
      face  = Attach("A1", "A2", kind="coil")                   # a socket for a coil suppressor

  class Overload(Device):
      poles = Through(*_THREE_POLES)
      trip  = Contact(nc=("95", "96"), no=("97", "98"), guards="top:coil")
      top   = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
      single_phase = Jumper("4T2", "top:5L3", when="single_phase")

  class C0_04THM(PlcModule):
      def define(self):
          return super().define() | {"commons": Joins("Common-1", "Common-2", "Common-3")}
  ```

  `"top:X"` names something on the device on the other side of the face `top`. X is read the way `.pin()` reads a name: a pin, a label or a part. A name without a face prefix is read the same way on the device's own type, and so are the names in `Attach` and `Joins`. An `Attach` or `Joins` entry may name several pins, such as the pins of a part. A jumper end must name one pin. The text before the first colon is a face prefix only when the type has a face by that name. Otherwise the whole name is read on the device's own type, so a label may hold a colon (#217). If a name with a colon is neither a face prefix nor a name on the type, defining the class raises TypeError, and the message lists the type's faces. If it is both, defining the class raises TypeError too, and the message says to rename the face. If the type has nothing by the name X, declaring a device of that type raises TypeError. When no device is on the face, the prefix names nothing. A guard on it then checks nothing, and its jumper is not added. If the device on the face has nothing by that name, a guard on it checks nothing. A jumper end on it is a misfit (§9) when the jumper is on and the name matches no pin or more than one.

  An accessory works the same way. A suppressor's plug has two pins, and they join the coil's A1 and A2 (§4). An aux block's plug has a kind and no pins. It fits mechanically, and mounting joins no pins. Its type declares `parts_on_host = True`, so rows name its parts on the host (§4, Accessory parts on the host).

  Mounting joins pins, but it doesn't connect them to a circuit. A host's pin still needs a wire, a `.pin()` or a port, unless a pole of a mounted device leads from it past the host (#207). The pole must lead to a pin that has a wire, or to a pin that needs one and gets a finding of its own. A Source pin of the mounted device starts a circuit by itself. So an overload's poles lead on to its outputs, a cordset's cores lead to its far ends, and a coil driver's Source pins feed the coil. A mounted Load, Transform or Input part is a load beside the host's part, and it never connects the host's pin. So a coil with a suppressor or an LED module across it still needs its own wires. When the far pin of a mounted device's pole is spare, the host's pin is spare too. So `OL1.spare("2T1", "4T2", "6T3")` leaves the contactor's load side open on purpose. `.spare()` on one pin makes the pins mounted on it spare. A mounted device's own `Joins` carries this too, even when the device is also a host. Only the `Joins` of a device that is mounted nowhere doesn't carry it.
- **Internal joins.** Pins that are connected inside the device are declared with `Joins`, one group each. The three Common terminals of a C0-04THM are `Joins("Common-1", "Common-2", "Common-3")`. A type writes a `Joins` as a class attribute, or returns it from `define()`, as `C0_04THM` does. Once a wire or a `.pin()` connects one pin of the group, the whole group is on that point, so no wire between them is needed. A pin of the group that has no wire is a spare. You may name it in `.spare()`, and you don't have to. Two of them on different points is the "Linked pins on different points" error (§9).

  The build closes every tie before it judges any pin (#200). The ties are mounting, a device's jumper and a `Joins`. Pins that ties connect, directly or through other pins, are one group, and the build judges the group as one pin. So `Joins("A2", "M")` and `Joins("M", "B2")` act as `Joins("A2", "M", "B2")`:

  - A `.pin()` or a row on any pin of the chain places the whole chain.
  - When rows or `.pin()`s put two pins of the chain on two points, the build reports one `linked-apart` and leaves out every join of the chain, so the two points stay apart. A group that mounting ties across devices gets one finding too, and it names each pin with its device, as in `LEDB:2i`.
  - When rows from two circuits land on two pins of the chain, the build reports `linked-apart`. When one of the pins is a Source pin, it reports `rows-joined`.
  - A `.pin()` that reaches a part's load side through the chain starts that part. The build reports no `not-started` for it.
- **Two screws for one output.** Many DIN-rail supplies have two + screws and two - screws, and the supply joins each pair inside. Write each screw as a `Source`, and join the pairs (decisions #111):

  ```python
  class Psp(Device):
      inp = Transform("L", "N", default=True)
      pos = Source("+V1")
      pos2 = Source("+V2")
      neg = Source("-V1", minus=True)
      neg2 = Source("-V2", minus=True)
      plus = Joins("+V1", "+V2")
      minus = Joins("-V1", "-V2")
  ```

  - Source pins in one `Joins`, or in two `Joins` that share a pin, are one source, and they are on one point.
  - A row may start from either screw, as in `power(PS1["+V2"])`. The wire leaves the screw that the row names.
  - The build reports no "Linked pins on different points", "Two sources on one point" or "Supplies that share a minus" for the joined screws. If you write the same number on both, the build reports no `number-two-points`.
  - A plus pin and a minus pin are never one source, even when one `Joins` lists both.
  - A wire from a + screw to a - screw, or to the screw of another supply, is still an error. The build reports it as it would for a supply with one + screw: "Two sources on one point", or "Pin put on two points" when a row already puts the other supply's screws on a point (§9).
- **Option jumpers.** A jumper that a host's option adds is declared on the type that owns the pattern. The overload type declares `Jumper("4T2", "top:5L3", when="single_phase")`. The jumper is added only when the overload is mounted on a host that sets `single_phase=True`; otherwise it does nothing. An overload type whose single-phase wiring differs, such as one that mounts beside its contactor on its own base, declares its own jumper pins.
- **What a jumper places.** A type's `Jumper` ties its two pins into one point. It places that point nowhere, so a `.pin()` on either pin places it (decisions #86). Two kinds of jumper do place their pins: a jumper to a Source pin, and a jumper that a row's line runs through, such as the single-phase jumper.
- **Wires on a screw.** A screw of a device accepts two wires. If it accepts more or fewer, the type says so (decisions #108):

  ```python
  class Socket(Device):
      coil = Load(Pin("1", wires=4), Return("2", wires=4))
  ```

  - `wires=` works on `Pin`, `Return`, `Supply`, `Earth` and `Shield`. The number is an int above 0.
  - If the rows put more wires on a screw than it accepts, the build chains them from device to device when it can (§2, decisions #112). A screw that is still full gets a `screw-full` warning. The warning changes no wire.
  - The build counts the wires in the wire list that end on the screw. A jumper that the type declares is in the list, so it counts. A supplied link is not in the list, so it does not count.
  - The wire list starts some wires at a supply's name, such as `24vdc`, and not at its screw. Those wires do not count on the screw.
  - The check skips the pins of a `Port`, because a plug fills a port.
  - To set the number on a catalog type, subclass it and repeat the pin under a name of its own, such as `a2`. This works on every type in `ferrule.hardware`, because each `define()` starts from `super().define()`. For a catalog type, the hint of `screw-full` says "in a subclass of".

    ```python
    @dataclass(kw_only=True)
    class MyRelay(ControlRelay):
        a2 = Return("A2", wires=3)
    ```

  - A type that writes two different numbers for one pin raises `TypeError`.
- **Contactors.** A contactor's type sets `contactor = True`. Its main poles are its Through parts that are not Contacts. The main poles of a block count as poles of the device that names its parts. The build reads this mark to decide which rows may meet (§3), and the `contactors-both-on` check reads it (§9). The generic `Contactor` sets it.
- **Reference pins.** Some pins carry no current, but must be on the other side of the supply that another pin is on. A CLICK's C0 is one (#125):

  ```python
  parts["outputs_v1"] = Reference("V1", "C0")
  parts["outputs_v2"] = Reference("V2", "C0")
  ```

  - The first pin is the one that the supply reaches. The second is the reference pin.
  - A `Reference` says nothing about which pin is +. A sourcing module has V1 on + and C0 on 0 V. A sinking module has them the other way round. The check accepts either way round, because the part does not say which pin is +.
  - No total and no output current counts or lists a `Reference` part, because it has no draw by design. The `same-supply` check does not walk through it.
  - No row names a `Reference` part. The declaration connects its pins with `.pin()`. A row that names one gets `wrong-verb`.
  - The `reference-supply` check (§9) reports the reference pin when the first pin is on a supply output or an AC line of a `Rail.supply()`, and the build can't tell a voltage between the two pins.
- **Power through a host's bus.** An expansion module draws its logic power through the bus of the CPU that it plugs into (§4, #127). Its type declares that power with a `Bus`:

  ```python
  @dataclass(kw_only=True)
  class PlcModule(Device):
      cpu: Device | None = Host()

  class C0_04THM(PlcModule):
      def define(self):
          # 25 mA: "CLICK PLCs", page tCLP-20.
          return super().define() | {"logic": Bus("cpu", "logic", draw=Amps(0.025))}
  ```

  - `Bus("cpu", "logic")` says two things. The declaration names the host with the option `cpu`. The host's Load part `logic` carries the power.
  - The type declares the option with `Host()`, whose default is None. An annotation alone never makes an option a host, so another option such as `partner: Device | None` stays a plain option. A `Bus` that reads an option not declared with `Host()` raises `TypeError` when you declare a device of the type.
  - The name of the `Bus` is the name of the draw. `draw=` states the draw, as on a `Load`. A generic type leaves it out, and the part class restates the `Bus` with it.
  - A `Bus` has no pins, and no row names it. The core knows no CPU or module. It reads only the option and the part name that the `Bus` gives.
  - `C0_04THM` declares a `Bus`, and the CPU's class `C0_10DD2E_D` declares none. If the declaration gives any value to a host option that no `Bus` of the device reads, the recorder reports `bus-host`. So `cpu=PLC1` on a CLICK CPU is an error.
- **Rules.** A rule that belongs to one kind of device is declared on its type. A pattern that recurs is a flag on a part, and one generic check reads it. An overload's trip contact is marked `guards="top:coil"`, and the §9 check "Overload trip contact never wired" reports a trip contact that is not in series with that coil. A rule that fits no pattern is a `check(view)` method. The view is read-only: the device's own parts and pins and the points they are on, what else is on those points, the rows its parts are used in, and its hosts and mounted devices. `view.hosts` lists the devices that hold the device. A device whose mounting has a mistake has none. `view.powered(part, opened)` says whether a source reaches a part while the NC contacts in `opened` are open. A rule that several types share is a function that ferrule exports, such as `check_interlock(view)`. A type's `check(view)` calls it, or the type inherits `check(view)` from a type that calls it. The method returns findings, with frames at the place that a part is used or declared. It changes nothing, so it can't make the result depend on the order of the file. The check registry runs every device's rules once the model is resolved. Limits such as a PLC point's current come from the part class or the standards data files, never from numbers typed into a check.

**Derived, never declared:** wires, wire numbers, which terminal of a strip a wire lands on, the jumper bars of a bank (from the picks, never locked, #198), the BOM, the I/O list, cross-references, drawings.

### The type catalog: `ferrule.hardware`

```python
from ferrule import *
from ferrule.hardware.automationdirect import C0_04THM, C0_10DD2E_D
from ferrule.hardware.generic import Contactor, Overload, PowerSupply
```

`from ferrule import *` imports the language and the primitives for writing a device type. The primitives are:

- `Device`, `PartOption` and `Each`, for the class and its options. A type sets the class attribute `parts_on_host = True` when rows name the parts of its devices on their host. It sets `contactor = True` when its devices are contactors. Its `takes` maps each keyword of §4 that fits, such as `fla=`, to the kind of value that the keyword gives and the part that it describes: `{"fla": ("draw", "windings")}`. The kind is `"draw"`, `"rating"`, `"size"` or `"setting"` for a number, and `"volts"` for `volts=`. A motor's `hp=` is a `"size"`: no total counts it, and it is never a second draw beside `fla=`. When `takes` maps `hp=` to a `"size"` of a part, the build treats that part as a motor (§7, Motors). A `"setting"` is the range of currents that a part can be set to, such as an overload's `{"amps": ("setting", "poles")}`. Only `amps=` can be a setting. A setting describes a Through part, because the motor checks walk from the load side of its poles. A setting of any other part raises `TypeError` when you declare a device of the type. A draw, a size or a setting describes exactly one part, because the build can't split one number among several parts. A type whose `takes` gives a draw, a size or a setting two parts, such as `{"ma": ("draw", "a", "b")}`, raises `TypeError` when Python defines the class.
- The parts `Pin`, `Load`, `Through`, `Contact`, `Source`, `Input`, `Transform`, `Port` and `Reference`, the pin functions, and `Decl`, the type of the values in the dict that `define()` returns.
- The quantities `Watts`, `VA`, `Amps` and `HP`, for `draw=` and `rating=` (§4).
- `Attach`, `Joins` and `Jumper`, for how the device fits and what is joined inside it.
- `Group`, for parts that share a common and a current budget.
- `Bus` and `Host()`, for power that a device draws through the bus of the device that it plugs into.
- `DeviceView`, `Finding`, `finding` and `site`, for a `check(view)` method.

The star import includes no device type. The types that ferrule ships are the type catalog, `ferrule.hardware`, and you import each one that you use by name. A drawing file then shows which parts come from the type catalog and which are your shop's own (#78). A part type such as `Load` declares a part of a device type. A row never calls one. If a row writes `Load(R1)` where it means `load(R1)`, the recorder reports a `part-type` error at that line (§9).

`ferrule.hardware.generic` holds the generic types, such as a breaker, a contactor, an overload, a relay module and a PLC module (`PlcModule`). A generic type names no maker and no part number. `AuxBlock` in `generic` is a front aux block with one NO contact on 53-54 and one NC contact on 61-62. It has one plug of kind `aux-front`. The generic `Contactor` has one socket of that kind, and a built-in aux that `aux="NO"` puts on 13-14 or `aux="NC"` puts on 21-22. `Pushbutton` and `EStop` in `generic` each have one socket of kind `contact-block`. A `ContactBlock` has a plug and a socket of that kind, so blocks stack in one column (#226). `MechInterlock` in `generic` has two plugs of kind `mech-interlock`. The generic `Contactor` has one socket of that kind.

The shipped types have no special powers. A module in `ferrule.hardware` imports from `ferrule` only the names that `from ferrule import *` imports. It may also import from another module of the type catalog, so that a part class can subclass a generic type. A type that you write in your own file can therefore do anything that a shipped type does. A test checks each module's imports.

#### Standard markings and stand-ins

The generic switches and relays use standard markings (#213), and so do the breaker and the fuse (#214), the motor, the supply and the transformer (#215). EN 50005 numbers a contact by its position and its function. The first digit is the contact's position on the device, counted from 1. The second digit is 3-4 for a NO contact and 1-2 for an NC contact. A coil is A1-A2. A breaker numbers its poles 1-2, 3-4 and 5-6, and a fuse is 1-2. An overload and a contactor keep the marks of a starter's main poles, 1L1-2T1, 3L2-4T2 and 5L3-6T3. A motor's leads are T1, T2 and T3, as US makers print them, and its earth is PE, the protective earth.

| Type | Labels |
| --- | --- |
| `Breaker` | poles 1-2, 3-4 and 5-6 |
| `Fuse` | 1-2 |
| `ControlRelay` | coil A1-A2, NO contact 13-14 |
| `LimitSwitch` | NO contact 13-14 |
| `TempSwitch` | NC contact 11-12 |
| `Pushbutton`, `EStop` | contacts by position, such as 13-14 and 21-22; lamp X1-X2 |
| `ContactBlock` | NO 3-4 or NC 1-2, printed with its position in front on the operator |
| `Thermocouple` | + and -, by polarity |
| `HMI` | DC power + and -, functional earth FG, Ethernet ETH |
| `Motor` | leads T1, T2 and T3, earth PE |
| `PowerSupply` | input L and N, or L1, L2 and L3 with `phases=3`; output + and -; earth PE |
| `Transformer` | primary H1-H2, secondary X1-X2 |

Sam chose the labels of `Breaker` and `Fuse` and the motor's PE. He confirmed the single-phase input of `PowerSupply` and the windings of `Transformer` for the shop. The labels of `Thermocouple` and `HMI` follow common maker practice. No source in the repo shows these labels yet, so they are marked unconfirmed. So is the supply's PE. AutomationDirect's IronHorse motor manual marks the leads T1 to T9 (page 2-14), and the Tumbler PDF prints L1, L2 and L3 on its three-phase supply. The markings of the buttons and the blocks come from the "Typical Wiring" of AutomationDirect's selection guide for 22 mm pilot devices (adcpilotselection.pdf, pages tPIL-3 and tPIL-26). It marks NO 3-4, NC 1-2 and the indicator x1-x2, and it cites CENELEC EN 50013 (#226). `ControlRelay` has one NO contact until batch 0 adds `contacts=`, a class attribute that lists a type's contacts in their physical order.

`phases` on `PowerSupply` is `1` or `3`. It builds no part, so it is a dataclass field and not a `PartOption`. A 24 VDC supply that takes three phases is `PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3)`. A part class fixes `phases` to what the part takes on its class line, `class PSR_24_120_3(PowerSupply, phases=3)`, and `phases=1` on its declaration is the error `option-value` (#223). A part class whose sheet prints other input labels restates `input`, and the figure puts the pins of that part on its west face. A motor that prints U, V and W, as IEC 60034-8 marks them, is a subclass with `labels = {"T1": "U", "T2": "V", "T3": "W"}`.

When a drawing's parts print other labels, and you don't know the part, declare a stand-in (#214). A stand-in is a subclass of the generic type. Its `labels` maps each pin that the part prints another label for, by the pin's name in the type, to the printed label. Tumbler's limit switches print 1-2:

```python
class TumblerLimitSwitch(LimitSwitch):      # LS1 to LS3, sheets 4 and 8
    labels = {"13": "1", "14": "2"}

LS1 = TumblerLimitSwitch("LS1", "Door")
```

- Each key names a pin of the type, so a label lands on the pin that you name. The order of the keys doesn't matter. List only the pins that you rename. The others keep their names: Tumbler's HMI writes `labels = {"+": "1", "-": "2", "FG": "3"}`, and ETH stays, because the PDF draws no Ethernet port.
- The stand-in keeps each part of its type, with its role, symbol, default and moves. Only the labels change. Rows, `.pin()`, `leads=` and the lock name the pins by the new labels, and so does a range such as `"1..4"`. So do the type's own faces, jumpers, joins, groups and links. A jumper end or a guard that names a pin by a printed label names it by the new label too.
- A stand-in that also writes its own faces, `terminals` or `links` writes them with the type's names, as it writes the keys of `labels`. The recorder reads them before it renames the pins. A face that names a new label raises `TypeError`, and the message names the type's name for it.
- A name that the stand-in renamed is the error `unknown-pin`, and the error names the new label. `PanelCard("K1").pin("1..4", DC_0V)`, where `PanelCard.labels` renames 1 to 4 as C1 to C4: "PanelCard.labels renames 1, 2, 3 and 4 to C1, C2, C3 and C4". Hint: write "C1..C4", the labels that K1 prints. When the new labels make no range, the hint gives a tuple, such as `("X01", "X02")`. A row's screw, `.spare()` and `leads=` report a renamed name the same way. When a mistake in `labels` left the pin unrenamed, the run prints that finding before the stop. It prints a `labels-pin` finding only when the name that stopped the run is the label of that key.
- A jumper or a guard of a mounted device that names a pin of the device on one of its faces, such as an overload's `top:5L3`, names the pin of that device's type. The type's author writes it, not the drawing. So when the host's `labels` renames that pin, the jumper lands on the same screw by its new label: an `Overload` mounted on a stand-in of `Contactor` that prints L3 jumpers 4T2 to L3. A face-prefixed end or guard that names the pin by the label that the host's type prints, rather than by its name, does not follow the rename. It is the error `mount-misfit`. No shipped type writes such an end or guard.
- A pin that gets a new label is confirmed, because your class states it.
- A key that no declaration of the class has as a pin is the error `labels-pin`. Its caret is on the key, and the hint lists the type's pins. A breaker declared with `poles=1` has no pins 3 to 6, so a stand-in that renames them is no mistake while another declaration has three poles. A label that two keys give is the error `labels-twice`, with its caret on the second key. So is a label that is the name of a pin that keeps its name, such as `{"13": "14"}` on a limit switch, and a label that such a pin prints, such as `{"Common-1": "Common"}` on the C0-04THM, whose three commons print Common. The pin of that key then keeps its name (§9). A key that the dict writes twice is `labels-twice` too, with its caret on the second, because Python keeps only its last label. Two keys may swap two labels: `{"13": "14", "14": "13"}`.
- `labels` is a dict of text. Another value, a key or a label that is not text, or an annotation such as `labels: dict[str, str] = {...}`, raises `TypeError` at the class statement.
- A stand-in states no part number. The BOM's Type column names the first class without a part number, so it prints the stand-in's name, such as `TumblerLimitSwitch`.
- When you know the part, write a part class with the labels from its sheet instead (Part classes, below).

#### Part classes

```python
# The catalog text is quoted from the heading of the spec sheet, page tCLP-161.
class C0_04THM(PlcModule):
    part = "C0-04THM"
    maker = "AutomationDirect"
    catalog = "4-Channel Thermocouple Input Module"

AI2 = C0_04THM("AI2", "Therm card", cpu=PLC1)
```

A part that you can buy is a subclass of its generic type, and the drawing declares the part class (#209). The class states three facts as plain class attributes. `part` is the part number, `maker` is the company that makes the part, and `catalog` is the part's short description, worded from the maker's sheet. Each is text, or None when the class doesn't state it. A comment on the class names the sheet, and says whether the text is quoted from it or composed from its cells. The class can also add pins in `define()`, as `C0_04THM` adds its thermocouple inputs.

- A device type has no `__slots__`, so `Device` raises `TypeError` for `@dataclass(slots=True)`. A slotted copy of the class would lose its keyword values and its ratings.
- A part class needs no `@dataclass` unless it adds an option. Don't annotate the three facts. Under `@dataclass`, `part: str = "X"` would make `part` a keyword of the declaration. `Device` raises `TypeError` at the class statement for an annotation of one of them, for a value that is not text, and for blank text.
- A declaration has no `part=` keyword. A drawing that writes one raises Python's `TypeError`.
- A subclass of a part class that sets its own `part` is another part. It inherits `maker`, because a variant usually has the same maker. It doesn't inherit `catalog`: it states its own, or it has none. So `class RS4N_D12(RS4N_DE): part = "RS4N-D12"` never prints the RS4N-DE's text. Each fact that describes one part number follows the same rule.
- The BOM lists the maker and the short description of each part number. It reads them from the class of the first device on the line. Its Type column names the generic type: the first class in the MRO of the device's class that states no part number. That is `PlcModule` for a `C0_04THM`, and for a subclass of `C0_04THM` too.
- A part class states its part's ratings in two ways (#210). Neither is new:
  - A value of one part of the type goes on that part, as a type writes it. `C0_10DD2E_D` restates its `logic` Load with `draw=Amps(0.12)` and its output `Group` with `per_point=Amps(0.1)` and `per_common=Amps(0.6)`. `C0_04THM` restates its `Bus` with `draw=Amps(0.025)`.
  - A value of a keyword that the type takes is a plain class attribute, such as `volts = "24vdc"` on `RB105_DE`. It has the meaning of the keyword on each declaration of the class. It describes the parts that the class's `takes` names for the keyword. A declaration that writes the keyword replaces it on those parts. A subclass that keeps the part number keeps the value, and its `takes` must map the keyword to the same parts.

  ```python
  # Coil figures: "RB105-DE Card Relay Specifications", page tREL-14, read 2026-12-04.
  class RB105_DE(ControlRelay):
      part = "RB105-DE"
      maker = "Fuji Electric"
      volts = "24vdc"
      watts = 0.2
  ```

  `ControlRelay` maps `volts=` and `watts=` to its coil, so the class states the coil's voltage and draw without writing the coil again.

- A comment above each rating names the sheet, the page and the date that it was read. A finding about a rating points at the line of the class that states it, so a rating has no `source=`.
- A class keyword value is read only for `watts va ma hp fla amps volts tolerance` and the options in `takes`. `Device` parses it at the class statement, and raises `TypeError` when:
  - the type does not take the keyword;
  - the value does not parse;
  - two values state the draw or the rating of the same parts;
  - the class states no part number, or keeps the part number of a class above it;
  - the value is for an option that each declaration must write, such as a `Transformer`'s `primary`. The declaration still has to write it, so a class value could never stand in for it;
  - a class that is not a device type, such as a mixin, states the value;
  - the class keeps the part number of a class that states the value, and its `takes` maps the keyword to other parts or leaves it out;
  - the keyword is annotated, such as `volts: str = "24vdc"`, because a dataclass would read it as a field.
- A rating describes one part number, so one class states it.
  - A subclass that sets its own `part` inherits none of its parent's class keyword values. A value that the parent writes on a part, a `Group` or a `Bus` doesn't count for the subclass either. The subclass states its own ratings.
  - A subclass that keeps the part number keeps its parent's keyword values and states none of its own. A rating that such a subclass writes on a part in its own `define()` describes the part a second time. The build reads it, and warns `part-twice`.
  - A rating on a part belongs to the class whose own `define()` made the part, or whose body holds it. That holds when a helper function or a `Part` subclass makes the part, too.
- A part class fixes or narrows an option with a keyword on its class line (Sam, #223). The option is a field of the type with a `Literal` annotation, such as a `Sensor`'s `switching`, or a `PartOption`, such as a `Breaker`'s `poles`. A type checker accepts the keywords with no ignore comment.

  ```python
  class E3Z_T61(Sensor, switching="PNP", contacts=("NO", "NC")):
      part = "E3Z-T61"

  class QO120(Breaker, poles=1):
      part = "QO120"
  ```

  - One value fixes the option: `switching="PNP"`. The declaration writes nothing, and the device takes that value. A declaration that writes the same value is fine.
  - A tuple narrows it: `contacts=("NO", "NC")`. The declaration must pick one of them, such as `contacts="NC"`.
  - A plain attribute or an annotation in the body that restates an inherited option, such as `poles = 1`, raises `TypeError`, and the message shows the class line. A type that adds a field of its own is fine. A keyword that a mixin's `__init_subclass__` names goes on to the mixin. A value that the type takes as a keyword, such as `volts`, stays in the body (#210).
  - A value that the part doesn't allow is the error `option-value` at its keyword: "contacts='NO NC' is not allowed: Selectable allows 'NO' or 'NC'". A tuple option that the declaration leaves out is `option-value` at the call, and so is a required option that it leaves out, such as `Breaker("CB1")` with no `poles=`.
  - A keyword that is no option of the type, a value that the type's `Literal` doesn't allow, an empty tuple, a value written twice in the tuple, and a list or a set raise `TypeError` at the class statement.
  - A part class checks its values against the type's `Literal`, not against the class above it. A subclass that names its own `part` is another part, so it may allow a value that its parent does not, such as `poles=3` under `poles=(1, 2)`.
  - `BuiltDevice.settings` holds each option that the device's class leaves open, such as `{"switching": "PNP", "contacts": "NC"}`. No sheet prints it yet, because no symbol has a place for a setting.
- When a declaration's keyword states a value for a part that a value of the part class describes, and the two differ, the build reads the declaration's value and warns `rating-differs` at the keyword (§9). A generic type's value is a default that the drawing replaces, so it gets no warning. Two part classes that state one part number get the warning `part-twice`.
- `DeviceView` lists the part, the maker, the short description, the stated values and the ratings, so a `check(view)` can read them. `ratings` lists what the part class states: each keyword value of the class, even one that the declaration replaces, each value that it writes on a part or a `Bus`, and each limit of its groups.

ferrule ships no shop's parts. `ferrule.hardware.automationdirect` is an example of a module of parts that you write for your shop. It holds the CLICK `C0_10DD2E_D` and `C0_04THM`, the `RS4N_DE` relay module and its `RB105_DE` relays, the `PSR_24_120_3` supply and the `PH50MLI` transformer. A module of parts is named for the company that sells them. So the PH50MLI is in `automationdirect`, and its `maker` is Hammond. The module also holds `KN_T12`, the part class of a terminal block (§6, #232).

### Device coverage

| Device | Built from |
| --- | --- |
| Limit, pressure, flow, temperature switches; any NO/NC contact | Through |
| Solenoids, gas valves, lights, fans, heaters, horns | Load |
| Pulse outputs from meters | Through, into a fast Input |
| Laser distance sensor | Supply is a Load; switching output Through; analog output Source |
| Ignition control | Call input is a Load; valve output is a Source |
| VFD | Transform for motor power; relay outputs Through; run and analog inputs are Inputs |
| Motor with speed switch | Load (windings) + Through (speed switch) |
| Dual-voltage motor, multi-tap transformer | Configured device: lead joins or links derived from `volts=` / `primary=` |
| Timing relay | Coil Load + contacts marked on-delay/off-delay |
| Pushbutton, e-stop, illuminated pushbutton | Through contacts, or contact blocks mounted on the operator; a lamp Load on X1-X2 (#226) |
| Selector switch | One device, several contact blocks; a state table (cam chart for selectors). Two positions: plain and `~`. More positions: the contact by its label, and the cam chart says which positions close it (decisions #170, form not decided) |
| Mechanical interlock | Two plugs and no pins, mounted on both contactors; a rule that each coil circuit has an NC contact of the other contactor |
| Form C (changeover) switch or relay | Two Through parts sharing the common pin |
| PLC card, relay module, HMI | Groups of Inputs/Through; drawn as a block |

### Drawing

Layout is derived from the rows, never from coordinates in the code. A project has one drawing style: the default below, plus options that apply to the whole project, such as the numbering format (#67). Nothing sets the style of one sheet or one wire, and the lock holds no drawing coordinates (#126). Two presets are in code (#180, #183). A project names its preset with `style = "iec"` in a ferrule.toml beside the drawing file, or under `[tool.ferrule]` in its pyproject.toml (§10, #173, #234). The default preset, `us`, draws a ladder: the rails stand at the sides and the circuits run across the page. It draws the ANSI symbols, numbers the lines beside the left rail, and cites lines. The `iec` preset draws upright pages: the power runs across the top and the circuits run down the page, side by side (#243). It draws the IEC symbols, prints the zones alone, and cites zones, as SkyCAD did when it drew Tumbler. The direction and the symbols are two settings of a style, so a ladder with IEC symbols is a style too, though no preset has it. The `us` preset draws a hop where a line crosses another that it does not join, and the `iec` preset a plain cross (`Style.crossing`, #193). `Style.labels` holds three settings for where wire numbers, pin names and terminals print (#183). A page shows:

- **Zone grid and line numbers.** The border carries rows A–K and columns 1–14. `Style.border` sets what else it prints and what a reference names (#180). With the default preset, `us`, a column inside the frame left of the left rail numbers the grid lines, and a reference is sheet-line, `(8-26)`. With `iec`, a reference is sheet-row-column, `(8-E-2)`, as on Tumbler's PDF. The examples in this section use the `iec` form.
- **Off-page arrows** show the point's Python name, its number and where it continues. On sheet 6 of Tumbler the arrow reads `▸ CALL_HEAT 15 (8-A-1)`, and the rail where the block starts on sheet 8 reads `CALL_HEAT 15` over `(6-D-6)`. Where a row ends at an arrow, the zones of the other end follow the name on its line. Where a block starts under an arrow, the name stands over its zones (#157). A point with no `as` name gets no arrow yet (step 4).
- **Coil cross-references** sit under each coil. Each line is a small contact, NO or NC as the row draws it, and the zone of a contact that the coil moves: `⊣⊢ (4-D-6)`. Each contact shows the zone of its coil under it. A device type says which of its parts moves which others in `moves`, such as `moves = {"coil": ("poles", "aux")}` on a contactor (#155). An overload's poles move its trip contact, so the poles list the trip and the trip names the poles. A block's part that joins a family on its host is moved by the part that moves that family. A contactor's coil moves `aux`, so it also moves the contact of an aux block mounted on it. The sheets draw that contact as the host's part, `C1.aux`, with the host's tag and description (#79). A spare contact has no line under its coil. The contact images will list it (#236). A part that is wired but that no sheet draws reads `(not drawn)`. That happens when only a `.pin()` wires it. A device whose type sets no `moves` prints no references (#165).
- **Returns.** A rail block whose loads share a return ends on a right-hand rail labelled with its terminal and rail, `TB3 / 24vac-B` (the rail name alone if the row lands on no terminal). Rows are never reordered to tidy the rails. A row whose return is on another point than the rail's ends at a terminal symbol of its own, with the point's name, so the odd one stands out. A return that runs through contacts is written in the pin, `.pin("X2", And(~K1, DC_0V))`. The sheet draws those contacts on the pin's line, past the load (#166, #175). A Return pin that lands on `ret=` this way, such as BU of a 3-wire sensor, draws as a short stub under the symbol. The stub ends at the screws that its wires land on and the name of its point (#175, #179). Each screw, pin or core that a sheet names is the one that the build lands the wire on (#179). When `ret=` names one terminal, the rail prints it, as in `BOX1-2.3 / 0V`. An `iec` page also prints it at the stub (#260). The name of any other rail gives a strip's terminal or a cable's core, such as `TB-8 / N1`, when each line on the page that lands on that strip or cable lands on that one screw. The rail of a bank counts only the terminals on the bar of that bank. Otherwise it gives the tag alone, such as `TB / P`. It gives a device's pin only when the device has several screws on the point, such as `PS1 -2 / 0V`. When a return lands on a terminal or core that the rail's name does not give, the sheet draws it on the return's line, before the rail. A return that lands on another part's pin ends at its own terminal symbol, which gives that pin, such as `R1 A2 / N1`.
- **Modules are blocks.** PLC cards, relay modules, supplies and HMIs each get a figure that looks like the device: every terminal on its own face, with the supplied jumpers that are fitted drawn between the commons. The figure stands at the right edge of the sheet and refers to the rows, which stay a ladder (#158; "Milestone 6 plan", step 4).
- **Terminals inline.** Where a wire passes through a strip, the terminal is drawn on the wire (`TB4-2`), and each strip gets a table: inside device, terminal, outside device.
- **Field wiring.** Factory lead colours are printed on field wires. Each run of one location other than the main panel along a row gets a dash-dot box that is labelled with the name of the location, because one row can pass from one location to another and back. The wires stay solid, and adjacent runs that line up share one box (#128, #257). It is not built (issue #211).
- **Symbols belong to parts.** Each part's `symbol=` names its symbol, such as NO/NC contact, coil, lamp, solenoid, motor, fuse, breaker, overload, transformer, ground, thermocouple, horn. About 15 cover most packages. Each symbol of the ANSI set is an entry of `SYMBOLS["ansi"]` in `symbols.py`, keyed by the part's `symbol=`. Its function draws the symbol in its own coordinates: the shapes, the box of their ink, pin "in" and pin "out" on each line, and which texts it prints. One function turns each drawing to the way of the page, and `ferrule.labels` gives it a slot for each text (#241). A motor also has pin "earth" on its bottom. The slots say where each text goes, and the sheet fills them in from the built project. Every pin falls on the grid of `Style.grid`, 0.1 inch, in the symbol's own coordinates and on the sheet (#151, #176). A symbol's width, the gap between the lines of a part and a lead are each a whole number of grid units. `Pitch` in `style.py` holds the unit and each gap of a page as a count of units. The poles of a breaker, a disconnect or a contactor are joined by a dashed link. The fuses of one part on several lines are not, because each fuse opens alone. Sam agreed to symbols as Python drawing code on 2026-12-05 (#139). A part whose `symbol=` the set does not know gets a `symbol-unknown` warning at the build, and the sheet draws it as a box. [symbols.md](symbols.md) lists the rules that every symbol follows and the symbols that break one. `make specimen` draws the whole set on one page.
- **Some devices are blocks** (`drawn_as="block"`): PLC cards, relay modules, VFDs, power supplies, HMIs.
- **Rows name their terminals** (section 3, Terminal strips). The renderer draws each terminal on its wire.
- **Three ways to cross a boundary:** through a terminal on a strip that the row names (`strip`), on a cable core that the row names (`cable`), or as individual field conductors straight to the device (`direct`, e.g. motor leads landed on the overload). A row that names no strip or cable is a `direct` wire. Whether a wire that leaves the panel that way needs more is an open question (§12). Shop default: motor leads are `direct`.
- **Cross-references** are computed from the sheet and the zone or line, so they can't go stale.

#### Milestone 6 plan

Sam adopted an outside review of what a typical user needs from the drawings (#128). A typical user is a small UL 508A shop, an integrator or a maintenance engineer, and trusts a complete, plain package more than a clever style system.

Defaults:
- References are sheet-line, `(8-26)`, in the default preset `us`, and sheet-row-column, `(8-E-2)`, in the `iec` preset (#60, #180). Wire numbers are sequential (#67).
- Conductor colours follow §6. Gauge shows in the wire list and on the rail, not on every wire.
- The sheet is ANSI B (11×17), landscape. The reviewer named this size without a source, as common North American practice.
- The title block holds the customer, project and job number, the drawing number, the sheet title, the sheet number as "Sheet n" with no "of N" (#132), drawn by and date, checked or approved by, and the current revision. The keywords of `Project(...)` state the data other than the titles, the numbers of the sheets and the revision (#73, #234). The revision waits on `ferrule issue` (#59). The reviewer would put the company name, address and logo in a user-level file outside the public repo. Moving them waits on a ruling (§12).

The package is built in this order. After step 5 a user has a package to build a panel from.

1. **Data for the renderer.** This step is built. The build adds to the built project:
   - a list of sheets with their numbers and the power blocks on each, with their rows (§10);
   - for each part in a row, the pins of each line in the order current flows, with the point of each pin;
   - the sheet that each device drawn as a block is on;
   - each part's `symbol=`;
   - each device's `drawn_as` and `leads=`;
   - each device's `.pin()` entries;
   - the cables;
   - the strips, with each terminal's marking, bank and point;
   - the number of the sheet of each wire.

   Sam ruled on 2026-12-04 for "First use (Recommended)": a device drawn as a block goes on the first sheet, in source order, whose rows use any of its parts or pins. The rule needs no new syntax. A sheet whose `show=` lists the block places it, over the rows (#134). A block that neither places is on the first sheet whose `show=` lists one of its groups (#158). That sheet is the device's `sheet` in the built project. The package places the figure of each group by the rules of step 4, so a device can have figures on several pages. A `.pin()` places no block: its points, such as DC_0V, N or PE, are usually drawn first on the power sheet, far from the module's I/O. A block that is used but that neither places, such as a PLC module wired only through `.pin()`, has no sheet and gets a `block-sheet` warning that asks for it in a `show=`. A device that nothing uses gets `device-unused` instead, unless `.spare()` names it.

   A `.pin()` on a device drawn as a block is drawn with the block, even when it names an `as` point, and the row leaves it out of `pinned`. A `.pin()` on any other device, to a point that `as` names, is drawn in that point's row (§4). The row lists those pins in `pinned`. An earth pin on an earth rail is drawn at the device's symbol when the symbol has a place for it (#150). Where the rest are drawn waits on a ruling (§12).
2. **One ladder sheet as SVG and PDF.** It goes on the border with the zone grid. It shows rails, rows, feeders, symbols, tags, wire numbers and inline terminals. It also shows the pin labels and the ratings of fuses, breakers and overloads. Inspectors check those ratings.

   The SVG is built:

   ```python
   from pathlib import Path

   import ferrule
   from ferrule.ladder import ladder_sheet
   from ferrule.svg import svg

   built = ferrule.build(ferrule.record("tumbler.py"))
   Path("sheet-8.svg").write_text(svg(ladder_sheet(built, 8)), encoding="utf-8")
   ```

   `ladder_sheet(built, number)` returns the sheet as a scene (#139). It draws the page of the package that `ferrule.grid.page` draws from the grid of each sheet (#189). `docs/grid.md` says how the grid composes, checks, cuts, places and draws a sheet. `ferrule check` and `ferrule build` draw every page too, and print the findings of the pages with the findings of the build.

   A sheet whose rows do not fit above its title band goes on over extra pages (#156). The extra pages after sheet 4 are sheets 4.1, 4.2 and so on, and the later sheets keep their numbers. No drawing file names an extra page. The title band of an extra page prints the sheet's title with "(continued)", such as "PLC (continued)", and "Sheet 4.1". A reference to a place on it reads `(4.1-B-7)`. A row whose header alone is taller than a page is a `row-not-drawn` error, and a block whose sources and first load are taller than a page is a `block-too-tall` error. The page still draws the rest. Pages fill in the order of the file. A top-level block that fits on a page stays whole, and a taller one breaks only before or after a nested `power()` block, or between the `Group`s of a device. No page ends after a heading alone, or after the heading of a block and its first row alone (#195).

   A shape in the scene names a role, such as `line`, `symbol`, `tag` or `pin`, and no size. `style.py` gives each role its stroke or its text size, and it holds every other size of the sheet and of the symbols. `svg(scene)` returns the text of the SVG file. Each shape's class is its role, and one `<style>` block sizes the roles. `fonts.text_width()` measures a text in Helvetica or Helvetica-Bold, from Adobe's widths in `data/helvetica.toml`. `tests/README.md` lists what the tests check on each page. The PDF is not built. These limits remain:
   - A `.pin()` that a row lists in `pinned` is not drawn. When the row's sheet should draw its wire, the sheet gets a `wire-not-drawn` info that names the wire (#259).
   - No sheet draws a wire that only a `.pin()` asks for, the bond from 0 V to the earth screw of a supply, or a motor's earth lead to a bank or a cable core.
   - Of the symbols, only the motor has pin "earth". The earth pin of another device that is not a block is not drawn, and the package warns with `earth-not-drawn`. The figure of a block draws its earth pin, such as pin 3 of HMI1 on Tumbler (step 4).
   - The sheet does not draw a jumper that a device type fits yet, such as CB1:1>CB1:3 or a jumper beside a wire of the same ends. The pins have no line between them, and the sheet gets a `wire-not-drawn` info that names the jumper (#259).
   - A wire that two rows ask for is drawn once on each row.
   - A part that one header names twice, as in `Or(TB[1], TB[1])`, is drawn at both places, and its wire in two pieces. The build gives no finding for it yet.
   - The grid draws no `comment()` text.
3. **Cross-references.** Built (#155):
   - After the name at each off-page arrow, the zone of each arrow at the other end. A row with a body gets arrows below its body when a block outside the row starts from its `as` point.
   - Under each part that moves others, such as a coil, one line for each place where a part that it moves is drawn.
   - Under each part that another part moves, such as a contact, the zone of the part that moves it.

   Before `package()` cuts a sheet into pages, it counts from the grids of every sheet how many references each part and each name prints (`grid.refs.room()`). Each reference stands in the page as a stand-in as wide as the widest text that it can print. After every page is placed, `package()` gives each reference its text. So no place on a page depends on the text of a reference.

   These are not built yet:
   - A point with no `as` name that continues on another sheet has no arrow. Step 4 adds it. A page cut draws such arrows already, where a line goes on over an extra page (#156).
   - The contacts of a mounted auxiliary block carry the block's tag, so the coil of the host does not list them.
   - The recorder leaves out a part that `moves` lists and the device does not have, such as `aux` on a contactor with none. It raises TypeError for a name that the type cannot build. A type that builds parts in its own `define()`, as `Motor` builds its speed switch, can build any name, so a misspelt name there is left out with no error. A test builds every shipped type with its options on and checks each name that its `moves` lists.
4. **Blocks.** Built (#158). Each device drawn as a block has a figure: a small drawing of the device with every terminal. `figures.py` places the figures, and the rows stay as they are.
   - **Faces.** A type states which face each terminal is on in side lists: `north`, `south`, `east` and `west`. Each is one string that holds the terminal names in the order along the face, with a space between them: `west = "1 2 3 4 5 6 7 8"`. A type whose faces depend on an option overrides `sides()` and returns a `Faces`: `Faces(west="C1 X1 X2", east="V1 Y1", south="24vdc 0V GRD")`. The recorder splits each string once, where it takes the declaration in. The lists hold every terminal exactly once, or the declaration raises TypeError. It also raises TypeError for a face that is not a string and for a `sides()` that returns no `Faces`. A type with no side lists has every terminal on the west face, in the order of the module. Put long lists on `west` and `east`. A terminal there takes one line of the figure, and a terminal on the top or the bottom takes the width of its texts. The side lists come from the maker's spec sheet, with the document and the page in a comment, or the comment says that the list is a stand-in. `RelayModule` has the two edges of the RS4N-DE: the coil terminals 1 to 8 on the west and the contact terminals on the east, in the order `9 13 10 14 11 15 12 16`. `C0_10DD2E_D` has its terminals in the order of its spec sheet. The device has all twenty on one connector. Sam chose to draw the inputs on the west and the outputs on the east, because people read inputs on the left and outputs on the right. The power connector is on the south, and the Ethernet port is on the west after the inputs. The lists of `PowerSupply` are a stand-in: the input on the west and the outputs on the east. `HMI` and the C0-04THM state none.
   - **Terminals.** Each terminal is a circle inside its face, with its name inside the body. A terminal on a point has a stub out through the face. The stub ends at the point's name, or at an earth mark for a pin on an earth rail. A pin on no point has no stub, such as a port that only a cable lands on. A pin that the build lists as spare reads "spare" (§10), except a pin of a contact set, which prints nothing (#236).
   - **Zones.** After the point's name, a terminal prints the zone of the first row on the figure's own page that draws the pin, such as `(4-B-7)`. When no row on that page draws it, the zone names the first row in the package that does (#206). A pin that no row draws prints none. When a row names the pin and no page draws it, because the cut set the row aside, the terminal prints `(not drawn)`. A second line just inside the face runs beside each terminal that a row of the same page draws.
   - **Jumpers.** A supplied jumper that is fitted is a link just outside the face, halfway along the stubs. It has a dot on the stub of each terminal that it joins, and a hop over each stub that it crosses and does not join. Links that share a terminal make one jumper. A link that is not fitted is not drawn, such as 15-16 of R5-8 on Tumbler.
   - **Place.** The figures of a page stand at the top of the right edge, one under the other, in the order that the page's rows first draw the devices, and then in the order of `show=`. Each body, terminal, stub and jumper is on the grid of the rows, so a figure stands up to one grid unit left of and below its place (#178). Terminals are two units apart. A figure that would reach the title band starts another column to the left.
   - **Pages.** A device splits at the `Group`s of its type. Each group is a piece, and the terminals in no group are one more piece. Each page whose rows draw a terminal of a piece draws that piece (#206). A sheet whose `show=` lists a group draws that piece too: `show=[PLC1.outputs]`. A sheet whose `show=` lists the device draws every piece that no `show=` lists by its group. A piece that `show=` places goes on the first page of the sheet, unless a page of that sheet already draws it. A piece that neither rule places goes on the first page, in the order of the package, that draws another piece of the device. The pieces of one device on one page make one figure, so a device can have a figure on several pages, and a terminal can be on several figures. A figure that is not the whole device prints a note under it that names the other terminals and where they are: `rest: V1..Y6 (4-A-13) (6-A-13)`. Each run in the note lists the zone of its first terminal on every figure that draws it, in the order of the pages. A device that no row draws has a figure only where a `show=` lists it. A group listed twice, on one sheet or two, and a group of a device that is not drawn as a block, are `show-item` errors.
   - **The line to the figure.** Under each box of the device in a row, the sheet prints a small box and the zone of the first of the part's pins on each figure that draws one of them, in the order of the pages: `▭ (4-A-13) (6-C-13)`. The page of the box is always one of them. A part that prints the lines of a coil or of a contact (step 3) prints those lines alone.
   - **Spans.** The parts of a block device on rows that follow each other on a page are one box, a span (#190, `docs/grid.md`). A span is a run of heads or a run of ends in one column. A head is a part that its row starts from, and an end is a part that its row ends at. A part in the middle of a row never joins a span. No part moves to line up a run. The span has the tag once above it, each pin's name inside it, and its reference once below it. The reference lists every figure that draws a pin of the span, so a reader finds the pins of each part. On Tumbler sheet 4, the six inputs of PLC1 are one span and its four outputs another. Several parts can take a line in at one pin, such as V1. The sheet draws each wire into that pin once, at the topmost row that brings the wire in. A lower row that brings in the same wire draws no pin there and no line into it. When a page ends between the rows of a span, each page draws its own span, with its tag and its reference. A span on a later page draws no line into V1 unless one of its rows is the topmost that brings a wire into V1, such as a wire from a terminal.
   - **Rails.** The name of a rail on a supply output of a device drawn as a block is followed by the zone of the output's terminal on each figure that draws it, in the order of the pages: `PWS1 / 24vdc (2-A-14)`. The output is the one that the name names. When a second supply has an output on the same point, `PS1 / 0vdc` still shows the zone of PS1's own terminal. The rail of a device that is not drawn as a block, such as T1, shows no zone.

   `package()` puts the stubs and the jumpers of each page's figures on a board (`figures.board()`). A jumper that touches the stub of a pin of another point raises `Short`, because that is a bug in ferrule.

   `tests/test_figures.py` reads the figures back from the shapes that each page of Tumbler and of the pump draws, with `drawn_figures()` of `tests/oracle.py`. Each page draws the figures that it lists, inside the frame and above the title band, and the rows of the page end left of its figures. The tests run `figure_faults()` of `tests/page_checks.py` on Tumbler, on the pump and on every composed drawing. It checks these things:

   - the zone at each terminal, and the second line beside it;
   - the jumpers;
   - the reference to the figures under each box;
   - the note under a figure that is not the whole device;
   - the zones after a rail's name;
   - that each figure is on the grid of the rows.

   These are not built yet:
   - A figure with more terminals on one face than fit above the title band, about 50, reaches into the title band. Nothing splits a group over two pages.
   - A part that prints the lines of a coil or of a contact prints no line to its figure. The figure still names the row.
   - A jumper between terminals on two faces of a figure is not drawn.
   - A jumper between terminals on two figures of a split device is not drawn, and the figures do not mark it.
   - A `.pin()` on a device that is not drawn as a block, to a point that `as` names, is still not drawn.
5. **The package.** It is one multi-page PDF with text that stays searchable. Its text is set in Helvetica, one of the 14 standard fonts of PDF. Every PDF reader has these fonts, with the same widths that placed the text, so the package embeds no font file (#212). The PDF writer still gives the font's widths, as PDF 1.5 and later ask. A PDF/A copy for an archive would have to embed a font. The SVG names Helvetica, then its copies, then Arial and fonts with Arial's widths (`svg.FONT`). It holds:
   - a cover sheet with the drawing index and the panel ratings: supply voltage, phases, full-load amps and SCCR. The index lists each extra page on a line of its own, such as "4.1 PLC (continued)" (#156);
   - a title block on every sheet, with a revision table that `ferrule issue` fills (#59);
   - a BOM with maker, description and the tags that use each part;
   - the wire list with colour and gauge, the terminal list, the field connection list and the I/O list. The field connection list holds the terminals that leave the panel, with the far-end device. The wire list gives each wire the sheet that draws it, such as 4.1 for an extra page (#156), from the pages. `BuiltWire.sheet` holds the sheet of the file, such as 4, because the build does not know the pages;
   - the marker print files (§10).

   Step 5 needs data that nothing builds yet:
   - the panel's full-load amps (§7 totals them only per supply);
   - the panel's SCCR, which no section designs yet;
   - a maker and a description for each part, which the BOM is to read from the part's class (#203);
   - conductor colours (§6) and gauge (§7).

   The title-block keywords of `Project` are built (#73, #234), and the title band of each page prints them.

   The BOM and the four lists are built, as CSV files that `ferrule build` writes (§10). Each reads the built project, and none reads a drawing's geometry. The wire list also reads which page carries each wire. The terminal, field connection and I/O lists and the BOM sort their rows by tag with `name_order`, so their order does not depend on the order of the drawing file. A wire's end is a device pin such as `LS1:2`, a terminal such as `TB4:1`, a bare strip or bank such as `TB4` or `TB2:P`, a core such as `CBL3:BN`, or the name of a rail or supply such as `24vdc`.
   - **The wire list**, `tumbler.wires.csv`: Wire, From, To, Sheet, Source. Sheet is the page that prints the wire's number, where the wire runs into its pin. A wire from a rail thus names the page of its pin, and not the first page, where the rail starts. A wire whose number no page prints names the page that carries it and holds the most of its ends as pins. A wire that only a `.pin()` asks for names the page that carries it, or else the page whose figure draws its end with a stub, such as the 0 V terminal of a PLC. Colour and gauge wait on §6 and §7.
   - **The terminal list**, `tumbler.terminals.csv`: Strip, Location, Terminal, Wire, Far end, Jumper. It has a row for each wire on each terminal, with the wire's other end. Wire holds only wire numbers. Jumper names the terminals that the jumper bars of a bank join to this one, such as `to TB4:3`, on the first row of the terminal only (#204, #205). The bars join each terminal of a bank to the next one, across the whole bank, as the BOM orders them (#198). So a spare terminal of a bank names its bars too, as TB5-2 and TB5-3 of Tumbler do. A terminal that no wire reaches shows `spare` as its far end. A terminal that mounting ties to a pin, such as a ZIPLink module's, shows `spare` only when the pin is spare, and an empty far end otherwise (#227). A wire that lands on a bare strip or a whole bank, because the strip had no free terminal, lists the bank's name as its terminal, or nothing for a bare strip. A strip that lists no terminals has one row with its tag and location. Terminals of a bank that share a marking, such as `[3] * 4`, are listed as one terminal with all their wires, because the build does not say which of them a wire is on.
   - **The field connection list**, `tumbler.field.csv`: Location, End, Wire, Cable, Far end, Far location, Device, Description. It has a row for each connection whose two ends are in different locations, once from each side. A connection runs through any number of cable cores, which the Cable column lists from the near end on, such as `CBL1:1, CBL2:1`. When an end of the connection is a lead of a pre-made cable, such as a cordset's `LS1:BK`, the Cable column lists that lead too (#227). A pre-made cable between two locations with no wire, such as a ZIPLink cable from PLC1:X1 to ZL1:X1 in another box, is a connection too, with the cable's pin ZL1:P1-2 in the Cable column. The list leaves out such a span when neither end has a wire. The location of a pin is its device's, and of a terminal its strip's. The name of a supply's output, such as `24vdc`, is in the location of the device whose Source pin it is on, whether the supply states its voltage or not. A rail declared in a Location block is in that location, where its bar is mounted (#205). So a wire from PE in the main panel to a motor at the machine is a connection between the two locations, and a wire from PE to a pin in the main panel is not listed. A rail that is declared outside every block and has no Source pin on its point, such as an incoming line or a neutral, has no location. The list never guesses one. A wire to such a rail has one row, under the location of its other end, with the rail as its far end and an empty Far location (#204). Device and Description name each device that the far end reaches, through terminals, cores and pre-made cables, in the far location. A supply's name reaches its supply.
   - **The I/O list**, `tumbler.io.csv`: Module, Channel, Address, Name, Terminal, Wire, Device, Description. It has a row for each channel of each I/O module. An I/O module is a device with an Input part or a `Group`. Its channels are its Input parts and its outputs. Every Through and Source part of an I/O module is an output, whether a group holds it or not. So a type with an Input part lists all of its Through and Source parts as outputs (§5, Group). A channel's terminals are its pins, without the commons of its group. Wire names the wires on the channel's terminals. Device and Description name each device that the channel reaches, through terminals, cores and pre-made cables, such as a ZIPLink cable to its module (#227). A channel that no wire reaches shows `spare` as its device. Address is the address that the module's type states for the channel with `address=` (§5, Group). It is blank for a module whose type states none, such as an expansion module, whose address depends on its slot. Name is the nickname of that address in the PLC program's nickname file (§10, The nickname file). A channel with no nickname takes the first `comment()` among the rows that name it, by file and line. With no comment, it takes the descriptions of the devices that it reaches (#211). The list has no channel tag, because channel tags need a naming rule (§12).
   - **The BOM**, `tumbler.bom.csv`: Part, Type, Maker, Description, Quantity, Tags. It has a line for each part number that a part class states, with the devices that use it, and a line for each device with no part number. Type is the generic type of each device, such as `PlcModule` for a `C0_04THM`. Maker and Description are the `maker` and the `catalog` description that the class of the line's first device states (§5, "Part classes", #209). The blocks of a part class, such as `KN_T12(10)`, are counted on the line of the order number of their color. A block with three levels counts once (#238). Its Type is the generic type, `Terminals`, and its Tags lists the strips. The jumper bars of a bank of such terminals are counted on the line of each bar's part number, with the Type `Jumper bar` and the banks in Tags, such as `TB5:N` (§6, #232). Its Maker is the maker of the terminal part, and its Description is "10-pole jumper bar" for a bar of 10 poles, because the part class states only the number of poles. A strip with terminals that have no part has a line with an empty part and the Type `Strip`, and its Quantity counts those blocks. The bars of a bank whose terminals have no part, or whose part lists no bars, are one line with an empty part and the Type `Jumper bars`, because they cover the whole bank (#204). A cable whose class states no part has a line with an empty part and the Type `Cable`.
6. A dash-dot box for each run of one location along a row, a legend sheet, a tag for each channel of a module, a general-notes sheet, and conductor colours on the drawing as a note on each rail. Channel tags need a naming rule first (§12).
7. Sheet-line numbering (#67), then terminals with several levels, which wait on §12 Terminal strips (#87). Sheet-line numbering has to say how it numbers the lines of an extra page such as 4.1 (#156).

The order of the work from here, set on 2026-12-12 (#194) and revised on 2026-12-16. Each job adds its decision when it is built. The rulings below are Sam's, made before their jobs are built. The order is the plan's: first the model settles, and then the work fans out.

- **Built.**
  - The cut by rules: groups stay whole, and pages fill in order (#195).
  - Figures on each page that uses a figured device (#206).
  - Symbols that declare their own text: what each prints and whether it spans the rows of a span. Each kind of name states whether its references stand beside it.
  - The profile round for compose.
  - Typed ids for points, wires and the ends of wires (#208), and part classes with their ratings (#209, #210). Only the lock's `ids.pin_key` reads an id from text at a colon. A colon in a rail name, a supply output's name, a tag, a pin name, or the marking of a terminal or a core is a `name-colon` warning, and the build keeps the name as written.
  - Standard markings on the relay, the limit switch, the temperature switch, the HMI, the thermocouple, the breaker and the fuse (#213, #214). Breaker poles are 1-2, 3-4 and 5-6, and a fuse is 1-2. An overload and a contactor keep 1L1 to 6T3. Tumbler's printed labels are in stand-in classes, and each stand-in maps the pins of its type to them in `labels`.
  - Standard markings on the motor, the supply and the transformer (#215). A motor's leads are T1, T2 and T3, and its earth is PE. A supply's input is L and N, or L1, L2 and L3 with `phases=3`. The generic transformer is H1-H2 and X1-X2, and a part class lists its taps. The generic contactor reads its coil's tolerance from one maker's row by default.
- **Settle the model first.**
  - **The rest of the parts migration.**
    - A broken data file becomes a finding.
    - A plug-in relay is two devices, a relay mounted on a socket with `.mount()`. Most panels use an ice-cube relay in a socket of its own, or a slim relay that is one part. Built (#220):

      ```python
      CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT(), AD_BSMD_250())
      with power(DC_24V, ret=DC_0V): load(CR1)   # 24vdc to CR1:A1, 0vdc to CR1:A2
      ```

      Any `ControlRelay` can take a socket, and none has to. The socket has no tag, so it takes CR1. Its screws carry the relay's pin names, so a wire end reads CR1:A1 and the socket draws no figure of its own. The BOM orders the socket on its own line, tagged CR1. The diode module plugs into the socket's module face, takes CR1 through the socket, and has its own BOM line too. A slim relay's part class is a plain `ControlRelay` with no socket.

      A card such as the RS4N-DE is the one base whose screws differ from its relays' pins:

      ```python
      class RS4N_DE(RelayModule):
          def __post_init__(self):
              super().__post_init__()
              self.mount(*(RB105_DE() for _ in range(4)))

      R5_8 = RS4N_DE("R5-8")
      with wire(PLC1.y[1]("9")):  load(R5_8.coil[1])   # PLC1:Y1 to R5-8:5
      ```

      Each `RB105_DE()` has no tag, so it takes R5-8, the tag of the base it sits in. Rows name its coil and its contact on the base, as `coil[1]` and `ch[1]`, and each of its pins prints as the screw under it. The relays ship with the module, so the BOM lists them on a line after the module's line, as "4 included with R5-8", with no quantity to order. A device with no tag that sits in no base, or between two devices that could lend a tag, is `untagged`.
    - Sensors take one generic type per electrical shape: Sensor, Sensor2W, LoopTransmitter, Transmitter, Thermocouple and Rtd. A part narrows the modes it allows, such as NO or NC, or 0-10 V or 4-20 mA, and the drawing picks one. IO-Link is metadata: electrically, an IO-Link sensor is a plain 3- or 4-wire device on a cable. Built (#223, #225):

      ```python
      class PnpNo(Sensor, switching="PNP", contacts="NO"):   # a part that comes only as PNP NO
          part = "PNP-NO"

      PX1 = Sensor("PX1", switching="NPN", contacts="NC").pin(Supply, DC_24V)
      with power(DC_0V):
          with wire(~PX1):  sense(PLC1.x[1])   # 0vdc to PX1:BU, PX1:BK to PLC1:X1
      ```

      The connectors and cordsets are built (#224), and section 4 (Sensors) gives them. M12 5-pin and 1/2"-20 connectors come later. The analog signal is built (#225), and section 4 (Sensors) gives it. Printing the setting of a part that lets you choose, such as "SET 4-20 mA", comes later.
- **Then fan out.**
  - **Cables and ZIPLinks** (§2, §6). A pre-made cable is a device that you mount, and a field cable stays a `Cable` with part facts (#227). This item replaces the plan of one `Cable` with `plug` wires, `plugged-pin`, `core-plugged` and `core-lead`.
    - On the page, each core runs straight across on its own row. A capsule spans the cores of a cable on rows that follow each other: solid for a plain cable, dashed for a shielded one. Each core has a slash and its colour as text, and a spare ends in the word "spare". A spare core with a `note=` draws no stub: the note prints over the capsule with its cores, such as "RD, WH cut". `draw_spares = false` leaves out the stubs, and the notes still print (#236). A pin has a chevron for each molded plug that its lead meets, such as a sensor on a cordset. The page draws no drain that no row states (#229, #235).
    - A ZIPLink cable is drawn like any cable, from what the build knows, though no row names it (#235). It stands between the card's pin and the module's terminal, with no chevron, and the line from its core to the card stands for a tie of mounting. Each pin that no row draws is drawn joined from the module terminal to the card's pin, and to the name of its point when a `.pin()` wires it. These pins stand closer together than rows do, and the first on each page prints the module's tag for those under it (#237). A cordset, an extension and a receptacle draw no oval: each lead prints its connector pin and its colour beside its chevrons, such as "4 BK", and a spare lead prints in a line under the sensor, such as "WH spare", or with its `note=`, such as "WH cut". A pigtail, with a capsule on its leads, is not drawn yet (#229).
  - **Contact images** (step 6), after typed ids type the wire ends and pins (step 5). Each coil lists the contacts it moves. A device with no coil hangs its list off the type's default part. The list stands right of the return rail in `us` and at the foot of the path in `iec` (Sam, 2026-12-10). A setting, `Style.contact_images`, is to take `auto`, `always` or `off` (Sam's draft). Sam ruled on 2026-12-18 that each contact gets a line, the main poles included, with the part's own pin markings and the place of the contact. There is no condensed form and no setting for one (#256, [picture](mockups/choice-2-contact-list.png)). Open: what `auto` draws, and whether the column's width is fixed for the package or per sheet. Issue #208 holds the work.
  - **The comment column.** Comment text stands in a column right of the right rail in `us`, and left is a preset setting. The contact list stands next to the rail, and the comment text outermost.
- **The foot band of an upright page** (Sam, 2026-12-18, #256). The text of `comment()` stands level, wrapped to the width of its path, in one band along the foot ([picture](mockups/choice-3-function-text.png)). A PLC card is one wide box with the terminal, the address and the function text of each point, with inputs at the foot and outputs at the top ([picture](mockups/choice-4-plc.png)). A level page gets the same box, with the comment in the comment column ([picture](mockups/choice-4-ansi.png)). The page prints the address and the comment and no nickname. A user who wants the nickname on the page writes it as the `comment()`, and the I/O list keeps its Name column. None of this is built (issues #209 and #210).
  - **Milestone 7 kinds**, from the survey of 16 packages. Pushbuttons, e-stops and illuminated pushbuttons are built (#226), and section 4 (Pushbuttons and e-stops) gives them. Sam picked the ANSI pilot-light and selector looks on 2026-12-17 (#255, [symbols.md](symbols.md)). They are not built. A current sensor gets a `Window` part, with no new word: `with wire(CB3("T1"), CT1): load(M1)`. The wire passes through the window with one number and lands on no screw. The window joins nothing, and the page draws it as the CT loop. The same part serves a ground-fault CT, a current switch and a Hall-effect sensor. A window that nothing passes through is an unconnected finding, and a window that a `ret=` or a jumper passes is an error. Later, the load current is checked against the range of the transformer (#252).
  - **The us and iec defaults.** One pass settles what each preset draws:
    - how each preset numbers lines and zones, and the form of a reference. Today `us` cites `(8-26)` and `iec` cites `(8-E-2)` (#180), and both hold until then.
  - **Upright paths in `iec`.** Built (#243). Sam ruled that the `iec` preset draws upright, with the power across the top and the circuits down the page (#236). `Style.direction` says which way the pages of a style run. A ladder with IEC symbols is a look of its own, and it is not the `iec` preset. The details that are still to settle:
    - where a long label wraps;
    - how pin names stand beside 14.4 pt poles;
    - the form of a reference. An upright page cites a zone, `(8-E-2)`, until the `/6.3` form is built. It has no line numbers, and a style that asks for them on upright pages is an error (#243).
- **Not ruled yet.** An expansion module's slot address. The leaning is `slot=` on the module's declaration, when a drawing needs it.

**The live view** comes after milestone 6 (#136). It shows the package's own SVG, so step 2 gives every drawn part, terminal, core, wire and point a group in the SVG. The group's class names its kind: `part`, `terminal`, `core`, `wire` or `point`. Its `data-` attributes carry its ids from the built project, such as `data-device="OL1" data-part="OL1.trip"`, `data-cable="CBL2" data-core="CBL2:1"` or `data-wire="OL1:96>C1:A1"`. The group of a span names each of its parts, and the group of a cable's capsule names each of its cores, such as `data-core="CBL2:1 CBL2:2 CBL2:3"` (#190, #229). No element has an `id`, because one point or wire can be drawn on several sheets of one file. The package's SVG has no state classes. A live session adds `live` to the points and wires that have power and `on` to the parts that are on, without redrawing the sheet.

## 6. Terminal strips: sizes, parts and jumpers

```python
TB2 = Strip(
    "TB2",
    P1=Bank(10),        # 24 V
    J=Comb(),           # joins P1 to P2
    P2=Bank(4),
    SPARE=Terminals(3),
    IN=Terminals(10),
)
```

- **You write how many.** If there are too few, the build warns, and the extra wires have no terminal number. The wire list shows only the strip or the bank for them: `TB4` or `TB2:P`. The code is `strip-too-small`. A terminal with no wires is a spare, and there is no finding.
- **You join banks yourself,** with a wire (`with power(TB2.P1): feed(TB2.P2)`) or with a `Comb()` between them, such as `J=Comb()`. Two banks side by side stay two points. The build adds neither. A joining wire and a comb each use a wire spot on both banks. A comb uses its spot on the two terminals beside it. A joining wire always has an end on each of its two banks. Any other wire on a full bank goes to another bank of the strip that combs or joining wires connect to it. A bank that is on the same point in another way does not count, because the moved wire could be the only one that connects the two banks (#94).
- **New picks go left to right.** The build takes the rows in source order. It picks the first free terminal for each bare strip. It fills a bank's terminal with as many wires as the terminal accepts (below) before it uses the next one. The build places each wire on a terminal that a row names before it reads the lock and makes new picks. The order of the rows does not change this (#107).
- **Each group has a name** (#238). It is the keyword of the call, or the attribute of the class. It is a Python name: `V24`, not `24V`. The names `part` and `color`, and the names of the strip's own attributes and methods, such as `pin`, `spare`, `tag` and `location`, are taken. A row names a bank by it. It names a separate terminal by its number. A `Terminals` group that holds one terminal works by its name too (Sam): with `V24=Terminals(1)` as the first group, `TB5.V24` and `TB5[1]` are the same terminal. They give the same wires, numbers and lock, and the page prints the position. `Terminals(["24V"])` and `Terminals(KN_T12(1))` hold one terminal as well. `TB2.IN` on a group of ten is an error whose hint lists the numbers. If another terminal of the strip is marked V24, the name is `strip-item`, because `TB5.V24` would mean both.
- **The terminals of a group can be a part that you buy** (#232). The part class of a terminal is a subclass of `Terminals` in a module of parts that you write, as a device's part class is (§5, "Part classes"):

  ```python
  # Page tTBL-3 of https://cdn.automationdirect.com/static/specs/konnectsinglereva.pdf
  class KN_T12(Terminals):
      part = "KN-T12"
      maker = "AutomationDirect"
      catalog = "Single-level screw connection terminal block, 26-12 AWG, 5 mm wide"
      wires = 2
      levels = 1
      kind = "plain"
      amps = 20
      jumpers = {2: "KN-2J12", 3: "KN-3J12", 4: "KN-4J12", 10: "KN-10J12"}

  TB2 = Strip("TB2", part=KN_T12, P=Bank(10), T=Terminals(8))
  TB3 = Strip("TB3", P=Bank(KN_T12(10)), T=Terminals(4))    # only P is of the part
  ```

  `part` on the strip is the part of each group that names none. It is a keyword of the call or an attribute of the class. A group names its own part with a call of the part class, which gives the count too: `Bank(KN_T12(10))` is a bank of ten, and `Terminals(KN_T12(8))` is eight separate terminals. `T=KN_T12(8)` is the error `strip-item`, because it does not say whether the terminals are joined. `wires=`, `level=` and `stop_after=` go on the group: `P=Bank(KN_T12(10), wires=3)`. Each of them on the call inside is `strip-item`. A list of markings works as it does in `Terminals`: `T=Terminals(KN_T12([12, 30, "GND"]))`. A whole strip that you buy as one part, such as a ZIPLink module, is a part class of `Strip` (ZIPLink, below). `KN_T12`, with one level, and `KN_TL14`, with three, are in `ferrule.hardware.automationdirect`.

  - The class states `part`, `maker` and `catalog` (#209), and the part's ratings as plain class attributes (#210). `wires` is how many wires each terminal accepts. `levels` is how many levels the block has. `kind` is "plain", "fuse", "disconnect" or "ground". `jumpers` maps the number of poles of each jumper bar that fits the part to the bar's part number. `amps` is the current that a terminal carries. `colors` maps each color to its order number (below). Each rating is optional. A comment above each rating names the sheet and the page. The core has no list of brands or jumper sizes.
  - The class statement raises `TypeError` for a rating that does not parse, for a rating on a class that states no part number, and for a rating on a subclass that keeps its parent's part number. A subclass that sets its own `part` inherits none of its parent's ratings and no `catalog`.
  - The build reads `levels`, `kind` and `amps` into the built project (`BuiltStripTerminal.terminal_part`). The recorder checks each `level=` against `levels`. No check reads `kind` or `amps` yet. A part whose `kind` is "fuse" or "disconnect" gets the warning `strip-kind`, because the build treats it as a plain terminal: one point, with one wire number on both sides.
- **Levels** (#238). `level=` on a group says which level of a multi-level block it is on. Level 1 is the bottom, nearest the DIN rail (Sam), and it is the default.
  - Each level counts its positions from 1, left to right. A counted terminal is marked with its position and its level: the terminals of `S = Terminals(16, level=3)` are 1.3 to 16.3, and a row writes `X1["5.3"]`. All the counted terminals of the strip are marked so when its part has more than one level, or when a group has a `level=` over 1. `X1[5]` is then `unknown-part`, and the hint lists `X1["5.1"]`, `X1["5.2"]` and `X1["5.3"]`.
  - The strip has as many blocks as its longest level. A shorter level leaves its last positions free, and there is no finding. The BOM counts blocks, not terminals.
  - The levels at one position are one block, so they have one part and one color. Two that differ are `strip-item`. Write the groups of plain blocks after those of the blocks with more levels, because each level counts from 1.
  - A `Comb(level=2)` joins the two banks beside it on level 2.
- **Color** (#238). It is the second argument of a part class: `P=Bank(KN_T12(4, "red"))` (Sam). Beside `part` on a strip, it is `color="red"` in the call, or `color = "red"` in the class. A group that names its own part does not take the strip's color. With no color written, the block is gray. The part class lists its colors and their order numbers in `colors`, as it lists its bars in `jumpers`:

  ```python
      colors = {"blue": "KN-T12BLU-100", "red": "KN-T12RED-100"}
  ```

  The color changes the order number in the BOM and nothing in the wiring. A color that the part does not come in is the error `strip-color`, which lists the ones that it comes in.
- **End stops** (#238). A strip has an end stop at each end. `stop_after=True` on a group puts one after that group too. The build records them in `BuiltStrip.stops`. The pages and the BOM do not show them yet.
- **Jumper bars.** A bank's terminals are joined by jumper bars, which are connections of the build: wires of the kind `bar` in `BuiltProject.wires` (#198). They chain the terminals that wires end at, each to the next in the strip's order, so a spare between two used terminals is under a bar, and a bank of 80 with five used terminals has four bars. Sam ruled the chain of adjacent terminals in marking order, and that the jumper bars cover the whole bank. In the panel the bars cover every terminal of the declared bank, and the BOM sizes them from the whole bank (next item). The bars of the build stay along the used run, which is the build's choice, because the spares past the last used terminal carry no wire. When the bank is full, a wire lands on the bank itself, as TB:P, and a bar runs into it from the last terminal, since it stands for the terminal that the bank lacks. A wire that a row draws between two such terminals does not stand for the bar: the bar is part of the bank and runs beside it, and its id then ends in `#bar`. The build derives the bars after it picks the terminals, so the lock holds none, and they have no number. The wire list leaves them out. A sheet does not have to draw a bar. A row that uses the bank starts at the rail, though the bar feeds its terminal, and the terminal list says which terminal the wire from the rail lands on (#260). To the check of a page, the terminals of a bar are one place, and so are the banks that a comb joins.
- **The BOM orders the bars of the whole bank** (#87, #198, #232). When the part of a bank's terminals lists `jumpers`, the BOM counts each bar on the line of its part number. A bank that one bar fits takes the bar of its size. When no bar has the bank's size, such as 7 among 2, 3, 4 and 10, the BOM lists the next larger bar, cut to fit. The build then warns `bar-cut` and leaves the size as written. A bank longer than the longest bar takes longest bars first. Each bar after the first starts on the last terminal of the bar before it, so that the two bars join. Sam has ruled another way, which is not built yet (section 12). The bars of a bank whose terminals have no part, or whose part lists no bars, are one line with an empty part. "Never cut a bar" is to be a project setting.
- **Stocked sizes.** The BOM uses every bar that the part class lists. A project setting is to limit it to the sizes that you stock. The name of the setting is open (section 12).
- **Amps.** A part class states the amps that its terminal carries, and the build records them. No calculation finds the current through a terminal yet, so no check reads them. Too many amps for a terminal is to be an error once that calculation exists (section 7).
- **Wires per terminal.** A terminal accepts the number in its group's `wires=`. Without it, the terminal accepts the `wires` that its part states. Without either, it accepts two, one on each side (#168). `Terminals(4, wires=4)` allows four on each separate terminal, as on a barrier strip with two wires under each screw (#95). `LP=Bank(9, wires=4)` allows four on each terminal of the bank, so 36 wires fit (#105). Joined banks may have different numbers. A bare `TB4` accepts the smallest number among the strip's `Terminals`. If a group writes a `wires=` that differs from its part's, the build reads the group's value and warns `rating-differs`. More wires than a terminal accepts is the warning `terminal-full` (#168, #232). Its hint says that one wire per clamp is shop practice (#37), and suggests a twin ferrule or a jumper. Pins that are jumpered on the device itself count once. A device screw is different: it accepts two wires, or the number in its type (§5, #108).
- **ZIPLink.** A ZIPLink module is a strip, and a ZIPLink cable mounts between it and the PLC card (#227):

  ```python
  with PANEL:
      PLC1 = C0_10DD2E_D("PLC1")
      ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
  with power(DC_24V):
      with wire(LS1):          sense(PLC1.x[1])     # LS1:14 to ZL1:X1, terminal 12
      with wire(LS2, ZL1.X2):  sense(PLC1.x[2])     # LS2:14 to ZL1:X2, terminal 13
  ```

  - A wire that a row runs to a pin of the card lands on the module terminal under it. The header may name the terminal too, like any terminal that a row passes through. There is no `.via()` (#169, #227).
  - `ZL_RTB20` is a strip part class. Its terminals are numbered 1 to 20 by place, as the module's pin-out table numbers them. When the cable joins the module to a card, each terminal takes the name of the card pin that reaches it, as the label sheet prints it: C1 on 11, X1 on 12 (Sam: "Yes you apply the cards labels they give you like a sheet."). The names come from the card's part class. A terminal that no pin reaches, such as 16 under the C0-10DD2E-D's empty position, keeps its number, and a module with no card keeps 1 to 20. Whichever `.mount()` call completes the chain from the module to the card applies the labels, even after a row has used the module. A label changes what a terminal prints and its name after a dot. It never moves a wire, because a number in brackets names the place: a wire to `ZL1[14]` stays on terminal 14, which then prints X3. A row that names `ZL1.X3` before the chain is complete gets `unknown-part`, whose hint says to mount the cable and its card first or to name the place in brackets. A row names a terminal after a dot, `ZL1.X1`, or by its number, `ZL1[12]` (Sam: "Yes it's by like ZL.X1."). A number in brackets always names the place printed on the module, even where it is another terminal's label. `ZL1["X1"]` is replaced. Each terminal carries a pin of the card, so the build never picks one for a bare `ZL1`, and `strip-too-small` names the tied terminal on the row's own point, such as `ZL1.X2` for a row to `PLC1.x[2]`. When none is on that point, it suggests a terminal strip of its own. A list in the declaration wins over the card's labels: `ZL_RTB20("ZL1", T=Terminals([...]))`. The groups of the call replace the group of the class. They only say how you group the terminals, and the cable still meets each terminal by its place. Groups with another number of terminals are `strip-item`. So is a bank, because a bank is one point and the cable meets each terminal on its own.
  - The cable `ZL_C0_CBL20` takes the module's tag. The BOM lists the module and the cable each on a line, with the tag ZL1.
  - The same module and cable serve every card whose part class has the 20-position face `io`: the C0-10DD2E-D, the C0-16ND3 and the C0-16TD2. Write `ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), DI1])` for each. The 16-point cards name their points 1 to 16. The label sheet prints 1 on terminal 12, so a row to input 1 names `ZL1[12]` or `DI1.x[1]`. `ZL1[1]` names terminal 1, which is marked C2 (#233).
  - The 11-position cable ZL-C0-CBL11 is not built. AutomationDirect pairs it with the ZL-RTB20 for the CLICK cards with 11 terminals, such as the C0-04AD-1. It takes each of positions 1 to 9 to two module terminals, such as position 1 to terminals 11 and 12. A face names each pin once, so the cable needs a ruling on how a row names the two terminals (#233).
  - A pin of the card that nothing wires is `unconnected-pin`, as it is with no ZIPLink. `.spare()` on the card, or on the module's terminal under the pin, marks a spare. `PLC1.spare("X3")`, `ZL1.spare(14)` and `ZL1.spare("X3")` mark the same spare.
  - A pre-made cable that a `.mount()` call joins at one end only, such as a ZIPLink cable on its module with no card, is the error `cable-open` at the mount: "ZL1's ZL_C0_CBL20 has nothing mounted on its card end". The pins of its open end are not `unconnected-pin` too, because a row can't name them. An extension whose far end waits for a cordset is `cordset-missing` alone.
  - Signal wires land on the ZIPLink module. Only sensor power leads (brown, grey) land on the common banks (#29).
  - A strip part class states `part`, `maker`, `catalog` and its terminals as groups, such as `T = Terminals(20)`. A class attribute `Attach(kind=...)` on it is a socket face that numbers every terminal by its place on the strip. `.mount()` on the strip puts a device's plug into the face. A face of a strip with `plug=True` is the error `strip-item`.
- **Conductor colours** follow NFPA 79 by default: a shop colour table keyed by potential (AC control red, DC control blue, grounded DC white with a blue stripe, grounded AC white, earth green or green/yellow, foreign voltages orange; entered from the current edition, like other standards data), with overrides per circuit kind (e.g. violet for VFD signals). Conductor colours are not built, and where per-wire overrides are kept is not decided. You set the gauge of the wires on a point by hand in the lock, and the build checks it against the point's protection (section 7). The build derives no gauge. Whether it should is open (§12).
- **Colours per rail (config):** terminal colours: 120 VAC hot black, neutral white, 24 VDC + blue, 0 VDC grey, ground green/yellow.

## 7. Electrical calculations

Every load declares power and voltage type; the library turns that into currents, sizes and warnings. Calculations only, never part choices.

| Calculation | Rule | Default |
| --- | --- | --- |
| Current per load | I = W / V (DC); VA / V (AC) | |
| Power supply | Sum of the amps of its loads ≤ `amps=`; warn above 80 % | 1.25 |
| Transformer | Sum of sealed VA, or amps × secondary volts, ≤ `va=`; warn above 80 %. Inrush is not checked yet | 1.25 |
| Control breaker | ≥ 1.25 × continuous amps, next standard size (NEC Table 240.6(A)), ≤ what NEC 240.4(D) allows on the wire's gauge | Miniature CB |
| Wire gauge | Smallest copper gauge, from 18 AWG, whose NEC 240.4(D) limit covers the rating of its protection | 18 AWG |
| Terminal | Accepts the gauge, carries the current | KN-T12 |
| PLC outputs | Load ≤ per-point limit; sum ≤ per-common limit | From card definition |
| Contactor | HP rating at motor voltage ≥ the sum of the HP of the motors that it switches | |
| Overload | Range reaches the motor's nameplate FLA, and can be set at or below 115 % of it; up to 125 % is a warning (NEC 430.32(A)(1)) | |

Motor branch circuits follow motor rules, not the 1.25 rule. The full-load current of a motor's table (FLC) comes from NEC Table 430.250 for three phases and Table 430.248 for one (Motors, below). The branch-circuit rule for a motor, 430.52, is not built. A sense input counts on its supply like any other load when it states a draw, such as a prox's `ma=` (#122). The build counts no current for a PLC input that states no draw.

**The numbers that the calculations read.** A device's draw or rating comes from one of two places. The drawing or the device type can write it, with `draw=`, `rating=` or a keyword such as `va=` (§4). Or the device's part class states it, with the same words (§5, "Part classes"). The build lists each value with the file and line that wrote it. Rails, loads and supply outputs can also have a voltage (§4). The recorder reads every value once, when the file runs. The calculations read only the typed values, such as `VA` and `Voltage`, and never check a number again. Of the calculations in the table, only the current per load, the PLC outputs, the power supply, the transformer, the control breaker's load, the wire gauge under its protection, the contactor and the overload are built (below).

**The voltage at each point.** The build traces each point back to the rails and supply outputs that feed it:

```python
with power(DC_24V, ret=DC_0V):
    with wire(LS1("1"), TB[1]):  load(SV1)    # point 1 is 24 VDC from PWS1
```

- A line gives the `volts=` of its `Rail.supply()`. A supply or transformer gives the voltage of its output pair, such as PWS1's `volts_out="24vdc"`. A neutral rail gives no voltage, but the build still traces it.
- The voltage passes through wires, terminals and jumpers. It also passes through the poles of every Through part: contacts, fuses, breakers, overload heaters, PLC outputs and sensor outputs. A contact passes it whether it is open or closed, so the build does not guess which contacts are closed.
- It does not pass through a load, a transformer or a supply. A point fed by the output of any other device, such as R3's valve output on Tumbler, has no voltage.
- A point with no voltage is not a finding.
- `BuiltPoint.supplies` lists the rails and supplies that reach a point, and `BuiltPoint.volts` gives their voltage. Both sides of a supply show the supply's voltage, so 0vdc shows 24 VDC from PWS1. A point on a rail shows the voltage between lines, so a point on a `"480y/277vac"` rail shows 480 VAC.

**The voltage across a load.** A load sits between points, and its voltage is the voltage between them:

- Between the two outputs of one supply, it is that supply's voltage: 24 VDC between 24vdc and 0vdc.
- Between two AC lines of one `Rail.supply()`, it is the supply's line-to-line voltage (#117, #119). A motor across L1, L2 and L3 sees 480 VAC.
- Between an AC line and the neutral of its own supply, it is the line's voltage to neutral (§4, #117). `"480y/277vac"` gives 277 VAC, `"120/240vac"` gives 120 VAC, and `"120vac"` on a supply with one line gives 120 VAC.
- Anything else gives no voltage. That includes rails of two supplies, even when both supplies state the same number, and a line and a rail that is not a supply's neutral.
- When a part has no Return pin, the build also uses the device's Return pins that `ret=` lands, such as BU of a 3-wire sensor.

`BuiltProject.loads` lists every Load part, and every other part that has its own voltage or draw. Each entry has:

- the point of each pin that the voltage is measured on;
- the voltage across the part, and where it comes from;
- the part's draw, such as `VA(sealed=12)`;
- the current that the draw gives.

The list also has each draw that a device takes through its host's bus, such as AI2's `logic` on Tumbler (§5, Power through a host's bus). Its entry has no points. Its voltage is the voltage across the host's part, and `BuiltLoad.bus` names that part, such as `PLC1.logic`. When the declaration names no host that fits, `bus` is an `Unusable` with the reason, such as "cpu= names no declared device" (#124). For every other entry, `bus` is None. A finding names a draw through a bus by its part, such as "AI2.logic", even when it is the device's only draw.

A part has one draw. A keyword in the drawing, such as `ma=`, replaces the `draw=` that the device type writes on the part. If the drawing writes two keywords that each give a draw for one part, such as `GasValve("SV1", va=10, ma=50)`, the build can't tell which one you mean. That is a `rating-value` error at the declaration, with the hint `keep one of va= and ma=`. The part keeps both keywords as one stated draw that gives no current. It does not fall back to the `draw=` of the type or the part class. Its `amps` is `Unusable("states two draws, va= and ma=")`, and each total lists it with that reason. Two keywords that each give a rating for the same parts, such as `amps=` and `watts=` on one supply pair, are the same error. The build doesn't check that supply's total, and it reports the error once. A type's `takes` gives each draw exactly one part. A part class states a draw on the part, as the type does. So each coil of an RS4N-DE, such as `coil[2]`, draws the `Watts(0.2)` that `RS4N_DE` writes on it. A draw that the drawing writes, such as `ma=`, replaces it.

The current is worked out like this:

- `watts=` on DC: I = W / V.
- `va=` on AC: I = VA / V, from the sealed VA. When the part's pins sit on three or more points that lines feed, I = VA / (V × √3). The build counts points, not line names. A coil across two reversing motor leads sees three line names, because one lead carries L1 or L3, but it sits on only two points.
- `ma=`, `fla=` or `Amps(...)`: the current itself. It needs no voltage, so a load gets it even when the build can't tell the voltage across the load (#121).
- `watts=` and `va=` need the voltage. When the build can't tell it, they give no current.
- `watts=` on AC gives no current. On AC, the current depends on the power factor, and watts don't give it, so write `va=` or `ma=` instead (#117).
- Anything else, such as `draw=HP(5)` on a part, gives no current yet.
- A motor's `hp=` is its size, not a draw, so the totals never read it. A motor that states only `hp=` states no draw, and a total lists it as "MTR1.windings: states no draw". Write `fla=` for the current that the totals count. The motor checks read `hp=` (Motors, below).

A load's current is None only when the load states no draw. When the build can't turn a stated draw into amps, `BuiltLoad.amps` is an `Unusable` with the reason, such as "watts on AC give no current, so state VA or amps".

When a part has its own `volts=`, the voltage across it must fit. If it doesn't, that is a `volts-mismatch` error (§9). A range such as `"100..240vac"` fits any voltage inside it, and `"24vac/dc"` fits both 24 VAC and 24 VDC. A supply's `volts_in=` and a transformer's `primary=` are checked the same way.

```python
K1 = RB105_DE("K1")                  # the row gives 24 VDC
K1 = RB105_DE("K1", volts="24vdc")   # the same, typed out
```

A `volts=` that a type maps to several parts describes each of them. `RB105_DE` states `volts = "24vdc"`, so its coil is built for 24 VDC (#129, #210). A drawing that writes `volts="24vdc"` on it states the same voltage, so the class only saves typing. Each of the four relays of an RS4N-DE is an `RB105_DE` (#220). An RS4N-DE coil wired across 24 VAC or 120 VAC is `volts-mismatch` at the declaration of the module, because that line makes the relays. The caret marks the name of the class when the line writes it, and the whole declaration otherwise. A `volts=` that the declaration writes replaces the class's. If it does not parse, the build reports that value and does not read the class's.

**Tolerance.** When a part has a tolerance (§4), the check compares ranges, not single voltages. The range that the supply gives must fit inside the range that the part takes (#118):

- The part takes its own voltage, widened by its tolerance. A 460 V motor at ±10 % takes 414 to 506 V.
- An AC voltage swings ±5 %. That is ANSI C84.1 Range A, which utilities publish for their service voltage. A line at 480 VAC gives 456 to 504 V. A transformer's secondary swings with its line, so it also swings ±5 %.
- A DC supply holds its output steady, so a DC voltage stays at its stated value.
- With no tolerance, or with `tolerance=0`, the check compares the stated voltages, as above.

| Part | What it takes | Supply | What the supply gives | Result |
| --- | --- | --- | --- | --- |
| 460 V motor, ±10 % | 414–506 V | 480 VAC line | 456–504 V | fits |
| 230 V motor, ±10 % | 207–253 V | 208 VAC line | 197.6–218.4 V | `volts-mismatch` |
| `"208..230vac"` motor, ±10 % | 187.2–253 V | 208 VAC line | 197.6–218.4 V | fits |
| 120 V contactor coil, -15 % / +10 % | 102–132 V | 115 VAC secondary | 109.25–120.75 V | fits |
| 460 V motor, `tolerance=0` | 460 V | 480 VAC line | 480 V | `volts-mismatch` |

A plain ±10 % on the stated voltages would let the 230 V motor run on 208 V, because 208 is only 9.6 % below 230. The swing of the supply is what catches it.

A band narrower than the supply's ±5 % fails even at its own nominal voltage. A 120 V valve at ±2 % takes 117.6 to 122.4 V, and a 120 VAC line gives 114 to 126 V.

With a tolerance, the hint offers only changes that clear the error. It never names the voltage that the drawing already gives:

- `change volts= to "480vac"` when the part's band holds the supply's swing at that voltage. If it doesn't, the clause also names the tolerance that the part would need: `change volts= to "480vac" and write tolerance=0.05`.
- `wire MTR1 across 230 VAC` when the part's band holds the swing of its own voltage.
- `write tolerance=(0.15, 0.1) if MTR1's datasheet allows it`. Each end of the band is widened as far as the supply needs, and rounded up to a whole percent. The datasheet decides whether the part takes it, so the hint offers a wide tolerance too, such as `(0.02, 0.82)`. The hint offers no end over 1, because `tolerance=` accepts none.
- `write tolerance=0 to compare the stated voltages only` when the stated voltages fit, as above.

For the 230 V motor on 208 V, the hint is `change volts= to "208vac", or wire MTR1 across 230 VAC, or write tolerance=(0.15, 0.1) if MTR1's datasheet allows it`. The rail advice of §4 comes only when the part's band holds the swing of its own number.

The numbers come from `src/ferrule/data/tolerances.toml`. It follows the rules of #113: each row names its source. A type names a row with `tolerance_of()`, and the build looks the row up.

| Row | Minus | Plus | Source |
| --- | --- | --- | --- |
| `motor` | 10 % | 10 % | U.S. Department of Energy, Motor Systems Tip Sheet #9, "Improve Motor Operation at Off-Design Voltages", page 1 |
| `contactor-coil` | 15 % | 10 % | Schneider Electric FAQ FA101358, for the coils of Square D 8910DPA definite purpose contactors: 85 to 110 % |
| `ac-supply` | 5 % | 5 % | Pacific Gas and Electric Company, "Voltage Tolerance Boundary", page 2, which quotes ANSI C84.1 Range A |

The build keeps each load's current at its nameplate value when the supply's voltage swings. There are no load kinds for this (#123). The build works out the current from the nominal voltage, and the tolerance check above never changes it. Sam ruled on 2026-12-04 that the 1.25 sizing factor, and so the 80 % warning on a supply, leaves room for the swing. Sam also wants the extra room for its own sake, because a supply that runs below its rating lasts longer.

**PLC limits** come from the part class. Each sourcing output of the C0-10DD2E-D is rated for 0.1 A at most, and each common for 0.6 A (spec sheet page tCLP-97). The sheet lists one common for all six outputs. Sam ruled on 2026-12-04 that the 0.6 A covers Y1–Y6 together, although V1 feeds Y1–Y4 and V2 feeds Y5–Y6: "yes I'd do A, since .1 * 6 is .6". Sam's notes give 0.3 A per point for 8-point output modules. No part class states that number yet, because no spec sheet has confirmed it. Over the limit, the hint suggests an interposing relay. It never picks one (#24).

**Suppression** (Sam ruled this on 2026-12-02; the syntax below is planned, except where it says built). An inductive load, such as a solenoid or a contactor or relay coil, needs suppression when a contact or an output switches it. Any one of three sources is enough:
- **The load's own type.** The datasheet says the coil is suppressed, and the type declares it on the Load: `Load("A1", Return("A2"), suppressed="diode")`. The values are `"diode"`, `"varistor"` and `"rc"`. Relay modules such as the RS4N have suppression built in.
- **A suppressor type mounted on the coil.** Its plug lands on the coil's pins (§5). `Suppressor` is built. Its plug face has the kind `coil`, so it fits a contactor's `coil_socket` and the module face of a `RelaySocket`: `ControlRelay("CR1").mount(RelaySocket(), Suppressor())` (#220).
- **A cordset mounted on the load.** An example is a DIN valve connector with an LED and a varistor. Its plug lands on the coil's pins. Its plug declares what it suppresses: `plug = Attach("1", "2", kind="din-a", plug=True, suppresses="plug:coil")`. `plug:` names the part of the device on that face, as it does in `guards=`.

The suppressor must suit the coil's supply. A diode suits DC only, and its voltage rating must cover the coil's voltage. A mismatch is an error. A coil with a built-in diode is polarity-sensitive: its Load pin takes the positive side, and its Return pin takes the negative side. Wiring the positive side to its Return pin is an error.

Built (#220): a suppressor's `volts=` is a rating like any other, so `volts-mismatch` reports a module across a voltage that its rating leaves out. AutomationDirect's AD-BSMD-250 diode module is rated 6..250 VDC, so on a 24 VAC coil it is `volts-mismatch`. A generic `Suppressor` with no `volts=` is not checked. `Load(polarized=True)` marks a polarity-sensitive part. The `polarity` check reports it when its + pin is on the - side of a DC voltage and its Return pin on the + side. Two things give a point a side:
- **DC supply outputs**, such as `PWS1.pos()` and `PWS1.neg()`. The check reports a part when the - output feeds its + pin and the + output of the same supply feeds its Return pin. A transformer's X1 and X2, and any AC output, have no + and -.
- **DC rails of one supply.** The neutral of a `Rail.supply()` that states a DC voltage is at 0 V, and its lines are at that voltage, so the lines are + (Sam, 2026-12-17). So with `V24, V0 = Rail.supply("24V", neutral="0V", volts="24vdc")`, a part with its + pin on 0V and its Return pin on 24V is reported.

An AC rail, a rail that states no voltage, and two rails at one voltage give no side, and a part across them is not checked. Nor do the rails of two supplies. Two supplies have no common 0 V unless the drawing joins them, and a joint drawn in the file merges their points, which the supply-output check then sees (#220). The check never reads a side from a `power()` and its `ret=`, because a sinking output puts the load on the + side.

The RS4N-DE is polarized (Sam, 2026-12-17). Its base has a diode, and an LED with a resistor, across each coil, and page tREL-13 marks screws 5 to 8 + and 1 to 4 -. `RS4N_DE` has a polarized load, `suppressor[n]`, across the coil screws of each socket. If a row puts `R5_8.coil[2]` across 24 VDC the wrong way round, the `polarity` check reports it (#220). The finding names the coil too, because the coil sits across the same two points: "R5_8.suppressor[2], across R5_8.coil[2], takes + on R5-8:6 ..." (#221). The rest of this section is planned.

**Capacity.** Three things must be within their ratings: each output point's draw, each common's sum and each supply's total. Duty cycle is out of scope, so every load counts as on at once. Over a rating is an error. Above 80% of a rating is a warning. The 80% is the same margin as the 1.25 sizing factor above, because a supply sized at 1.25 times its load carries 80% of its rating. The outputs and commons of a `Group` (§5) are built, and so are supply totals (below).

```python
with power(DC_24V, ret=DC_0V):
    with wire(PLC1.y[1]):
        load(SV1)                          # ma=60
        with wire(LS1, TB[1]): load(SV2)   # ma=60: y[1] carries 0.12 A
```

- The current through an output is the sum of the currents of the loads that draw current from a point that a walk reaches. The walk starts from the far pin of each pole of the output, the pin that is not a common pin (§5). It follows wires, terminals and jumpers, and it crosses each pole of a Through part only from the side where a row enters the pole to the side where the row leaves it. So it goes downstream only. A line that runs on through a jumper or mounting passes each pole on its way. The walk crosses an output of a group from its common pin to its far pin, whether a row or a `.pin()` places the output. A contact counts whether it is open or closed. The walk stops at a load, and it never enters a point that a rail or a supply output is on.
- A load draws current from a point only through certain pins: its own pins, less its Return pins and the pins of its poles. A pole's Supply pin stays. So a Load counts through its in pins, and an Input with its own draw, such as a monitor's `ma=`, counts through its Input pins. A 3-wire sensor counts through BN, the Supply pin of its power Load, never through BU or its output's BK. A sensor wired in parallel with an output adds nothing to that output, and a sensor powered from the output counts on it.
- A load with a known current or draw that the walk reaches is either counted or listed in `uncounted`. It is never left out silently. The walk reaches a load when one of the pins that its draw flows through is on a reached point. Those pins are the ones above plus its Return pins. A part with none of the pins above has its draw flow through all its pins. Examples are a two-wire switch, a prox type that gives no pin the Supply function, and a contact with a draw. `BuiltGroup` lists such a part as "SW1.path: no pin to count its draw through". It lists a load whose only reached pin is a Return pin as "SV2.coil: only its Return is on this point". A load that sinks into the output is listed that way. Neither listing is a finding.
- A HAND contact that bypasses an output therefore adds nothing to it, whatever feeds the contact. So does a second card wired in parallel. An output that feeds another common of its own group carries the loads of the outputs on that common.
- The walk never crosses a pole that no row passes, such as a fuse that only `.pin()` connects. A load that the walk could reach only through such a pole is not counted. `BuiltGroup` lists the pole in `uncounted` as "FU1.path: no row passes it", and it is not a finding.
- A load that draws current from the output's own point counts too. On a sourcing output, such as the CLICK's, that is the load that the output switches.
- The common carries the sum of the loads that any output of the group feeds. A load that two outputs feed counts once.
- A load's current is its `amps` in `BuiltProject.loads` (above). A load with no current, such as a coil with no stated draw, adds nothing. `BuiltGroup` lists it in `uncounted` with the reason, as `BuiltProject.supplies` does, and it is not a finding. A load with no draw reads "SV1.coil: states no draw". A load whose draw gives no current reads "SV2.coil: the build can't tell the voltage".
- An output over its rating per point is `point-current`. A common over its rating per common is `common-current`. Each is an error over the rating, and a warning above 80 % of it, up to the rating. A current within one part in a billion of a bound counts as on that bound. So six outputs of 0.1 A on a 0.6 A common get a warning, not an error.
- An output with no rating per point, or a common with no rating per common, is not checked. The ratings come from the group's `per_point=` and `per_common=`, which the type or its part class writes (§5). Each rating goes through `volts.normalize()` into amps. A rating that it can't give in amps is a `rating-value` error at the device's declaration. No drawing reaches that error today, because `per_point=` and `per_common=` accept only `Amps`. The error guards a later kind of rating. Inrush is not checked yet. `C0_10DD2E_D` gives its inrush, 150 mA for 10 ms, in a comment.

On Tumbler, Y1–Y4 each feed one coil of R5-8, an RS4N-DE. Each coil draws the 200 mW that `RB105_DE` states, across 24 VDC, so each output carries 0.2 W ÷ 24 V = 0.0083 A. The common carries 0.033 A. Every coil is counted, and the build reports no capacity finding.

**Supply totals.** A supply output pair is the two parts of a device that its stated voltage is between, such as PWS1's + and - or T1's X1 and X2 (#122):

```python
PWS1 = PowerSupply("PWS1", volts_out="24vdc", amps=2)
T1   = Transformer("T1", primary="480vac", secondary="24vac", va=75)
```

- A load counts on a pair when the voltage across the load comes from that pair alone (above). Every load counts as on at once, so no contact's state is guessed.
- On DC, the total is in amps. On AC, it is in volt-amps.
- One function turns each draw and each rating into the unit of the total, or gives the reason it can't (`volts.normalize()`). The current per load above goes through it too. Amps stay amps, and VA stay their sealed VA. Watts give amps on DC: 0.2 W at 24 VDC is 0.0083 A. Amps give VA: `ma=300` at 24 VAC adds 7.2 VA. Watts on AC give no VA, and VA on DC give no current. No conversion works at a range of voltages, such as `"24..28vdc"`.
- A second supply that only shares the 0 V point carries none of the load's current.
- `BuiltProject.supplies` lists each pair in declaration order, with its voltage, its unit, its total, the loads that it counts, and the loads that it does not count, each with the reason. Nothing is left out silently:
  - a load with no draw: "HMI1.power: states no draw";
  - `watts=` on AC: "SV2.coil: watts on AC give no VA, so state VA or amps";
  - `va=` on DC: "SV1.coil: VA on DC give no current, so state watts or amps";
  - a load that two supplies feed at once, listed on each: "SV1.coil: PWS1 and PWS2 feed it at once";
  - a load whose voltage comes from another source, such as the rails of one `Rail.supply()`, listed on each pair that feeds one of its points: "SV1.coil: its voltage comes from rails L1/N";
  - a load on a point that the pair feeds whose voltage the build can't tell, listed on each pair that reaches it: "SV1.coil: the build can't tell the voltage across it";
  - a module's draw through a CPU whose voltage the build can't tell, listed on each pair that feeds a point of the CPU's logic part, or on every pair when none does: "AI2.logic: the build can't tell the voltage across PLC1.logic, which powers it";
  - a module's draw when the declaration names no CPU that fits, listed on every pair with the reason that `BuiltLoad.bus` holds, such as "AI2.logic: no cpu= names the device whose bus powers it".
- The rating is the keyword that the type's `takes` gives to the pair: `amps=` on a `PowerSupply`, `va=` on a `Transformer`, or another keyword in your own type, such as `watts=`. A pair with no rating is not checked. `BuiltProject.supplies` still shows its total, and a note says what rating it needs (Parts with no rating, below).
- A rating that can't be given in the unit of the total is a `rating-value` error, at the keyword. Examples are `watts=` on AC, `va=` on DC, and `amps=` on a pair whose voltage is a range. `BuiltSupply.rating` and `source` are then None, as when nothing states a rating. When the voltage is a range, the hint is "give PWS2 one voltage".
- A rating on a supply output pair with no voltage is a `rating-value` error at the keyword too: "the build can't check PWS2's amps= without a voltage". The hint names the type's voltage keyword for that pair: "write volts_out=". The build has no total for such a pair. The check looks only at a rating of two `Source` parts, so a two-pole fuse's `amps=` needs no voltage. It matches the voltage to the rating whichever order the type lists the two parts in. A rating that doesn't read, such as `amps=-1`, gets its own finding and not this one.
- A DC pair over its rating is `supply-current`, and an AC pair over its rating is `supply-va`. Each is an error over the rating, and a warning above 80 % of it, as for outputs. The message gives the total in the unit that you wrote the rating in, so `amps=0.5` on a 24 VAC pair reads "PWS2 supplies 0.8 A to SV1 and SV2, over its rating of 0.5 A". The hint names the device by its tag: "use a PWS2 with a larger rating, or move loads off PWS2".
- **Why 80 %.** The warning comes from the 1.25 sizing factor above, as for outputs (#120, #121). Sam confirmed it for supplies on 2026-12-04 (#123). Two published sources recommend at least this much headroom:
  - A Wöhrle POWER-TEC tech tip on DigiKey's TechForum (November 2026) says "Keep a reserve of about 20 % for extensions" ([link](https://forum.digikey.com/t/tech-tip-how-to-size-a-24-v-din-rail-power-supply-reserve-temperature-and-mounting/73202)). That reserve is room for added loads.
  - An Advantech white paper (2018) recommends a supply rated 30 % above the load, so that it runs cooler and lasts longer ([link](https://www.advantech.com/resources/white-papers/14e50967-8023-4b48-9fb4-81e6947e0580)). The load is then about 77 % of the rating.

  Sam notes that some size a supply at up to twice its load, which runs it at about 50 % of its rating. The build does not warn between 50 % and 80 %.
- The CLICK C0-10DD2E-D has a `logic` part, a Load from 24vdc to 0V. Its draw is the 120 mA that `C0_10DD2E_D` states (tCLP-19), so the CPU counts on the supply that feeds those terminals. An expansion module such as the C0-04THM draws its power through the CPU's bus, and its declaration names the CPU with `cpu=` (§4, #127). Its 25 mA, which `C0_04THM` states on its `Bus` (tCLP-20), counts on the pair that counts the CPU's logic draw. A CPU that only rails feed counts on no pair, and neither do its modules. When the build can't tell the voltage across the CPU's logic part, the 25 mA is listed with the reason, never dropped.
- The CLICK C0-10DD2E-D's parts `outputs_v1` and `outputs_v2` are `Reference` parts, from V1 to C0 and from V2 to C0 (§5). No total counts or lists them. The output group's common stays V1 and V2 (#120), because no load current flows through C0.

On Tumbler, PWS1 carries 0.178 A: 0.12 A for PLC1, 0.025 A for AI2 through PLC1's bus, and 0.0083 A for each coil of R5-8. It lists HMI1, AS1, LS4 and the suppressors of R5-8, which state no draw. T1 carries 15 VA for the coils of C1 and C2. It lists R4's coil and R3's call input, which state no draw. It also lists SV1, whose voltage the build can't tell, because R3's valve output has none. Both state a rating well above their totals, so the build reports no finding for them.

**Protection.** A protective part protects the wires after it. A part is protective when its type marks it `protects=True`, as `Breaker` does for its poles and `Fuse` for its path. The type maps a keyword to the part, `amps=` on both. The part's rating is the value of that keyword, or of the part's `rating=`. A load counts on the pole that feeds it. A pole that carries only the load's Return pin lists the load with that reason and counts no current for it, though the same current flows through it.

```python
FU1 = Fuse("FU1", amps=2)

with power(DC_24V, ret=DC_0V):
    with wire(FU1("5")):
        load(SV1)                # fla=0.5
        with wire(R1("6")):
            load(SV2)            # fla=0.3: FU1 carries 0.8 A, and it protects 5 and 6
```

- A pole's load side is the side where a row leaves the pole, as the capacity walk reads it (above). A pole that no row passes protects nothing and carries nothing. `BuiltProtection` lists that pole as "FU1.path: no row passes it".
- The part protects the point on the load side of each pole. It also protects each point that the capacity walk reaches from there before the walk crosses another protective part. The walk never enters a point that a rail or a supply output is on. So a breaker that feeds a transformer's primary does not protect the wires of its secondary.
- `BuiltPoint.protection` lists the tag of each part that protects the point, sorted by tag. The list is empty for a point that no protective part protects, such as a rail.
- Each pole carries the loads that the walk reaches from its load side, past any protective part further down. The count is the one for an output of a group: every load counts as on at once, and a load with no current is listed, not counted.
- A rating that a keyword gives to one protective part wins. A rating that a keyword gives to several parts rates each of them that has none of its own (#250).
- `BuiltProject.protections` lists each protective part with its rating, the current through each pole, and the points that it protects. The build picks no part and no rating (§8). For an agent that picks a part, it also lists:
  - `minimum` is 1.25 times the current of the pole that carries the most.
  - `fuse_rating` and `breaker_rating` are the smallest ratings in NEC Table 240.6(A) at or above `minimum`. A breaker has no fuse-only rating, such as 3 A.
  - `gauge` is the thinnest copper wire, from 18 AWG up, that NEC 240.4(D) allows under the rating. 240.4(D) covers 18 AWG to 10 AWG. Above its largest limit, `gauge` is an `Unusable` with the reason.
- A part whose load is above 80 % of its rating is `protection-current`. It is an error over the rating, and a warning up to the rating, as for a supply. So the rating must be at least 1.25 times the load. The hint gives that number: "use a FU1 rated 1 A or more, which is 125% of its load, or move loads off FU1". The caret marks `amps=`.
- A part with no stated rating is not checked, and a note says what rating it needs (Parts with no rating, below). A rating that the build can't give in amps, such as `rating=HP(1)` on a type's protective part, is a `rating-value` error.
- The motor rule for a breaker or a fuse, 430.52, is not built. A breaker that feeds a motor is checked by the 1.25 rule, like any other part. The contactor and overload rules are built (Motors, below).

On Tumbler, CB1 protects L10, L11 and L12, and FU1 protects 20, 1 and 2. Neither states a rating. CB1 gets a note that PWS1 and T1 state no draw. FU1 feeds PLC inputs only, so it gets no note.

**Wire gauge.** The lock's `[gauges]` table sets the gauge of the wires on a point (§10). An entry is keyed by one pin on the point, as a wire number is. Its value is the size in AWG:

```toml
[gauges]
"SV2:1" = "18 AWG"
```

- The build reads each entry once. A value that is not a size in the data files' ampacity tables, such as "16" or "17 AWG", is a `lock-value` error. So is a key that is not a pin. When the build ignores an ampacity table, because it has a problem (§7, Data files), the lock still accepts each size that the table's awg cells write. When the build can't tell which cells those are, because the file is not TOML, a row's cells don't line up with the columns, or an awg cell is not a size, the lock accepts any size that a data file may write, such as "18 AWG" or "1/0 AWG".
- `BuiltPoint.gauge` is the size, such as "18". Two entries that set different sizes on one point are a `two-gauges` error, and `gauge` is then None. An entry whose pin is on no point is a `lock-stale` warning.
- A locked gauge whose point a part protects at more than NEC 240.4(D) allows for that size is a `wire-gauge` error: "FU1 protects 18 AWG wire at 10 A, and NEC 240.4(D) allows 7 A at most on 18 AWG copper". The hint offers the gauge that the rating needs. It also offers a smaller rating, when 125 % of the load still fits under the limit: `change the entry to "SV2:1" = "16 AWG", or use a FU1 rated 7 A or less`.
- The checks assume copper wire (Sam, 2026-12-05). The aluminum and copper-clad aluminum rows of `nec.toml` are data that no check reads.
- Each part with a rating that protects a point gets one `wire-gauge` error at most for the point, at the first entry whose gauge is too thin. Two entries of one size on a point give one error.
- A gauge thinner than 18 AWG is a `thin-gauge` warning at its entry, whatever protects the point: "22 AWG is thinner than 18 AWG". NFPA 79 2024 12.6.3 sets 18 AWG as the thinnest control wire in an enclosure. Wiring of electronic I/O may be thinner, down to 26 AWG under 12.6.4.2. The build can't tell an electronic I/O circuit, so the hint offers both: `change the entry to "SV1:1" = "18 AWG" (NFPA 79 2024 12.6.3, control wire in an enclosure), or keep 22 AWG only on electronic I/O, which 12.6.4.2 allows down to 26 AWG`. Below 26 AWG, the hint leaves out the second option. The data file `nfpa79.toml` gives both sizes.
- A gauge thicker than 10 AWG, on a point that a part with a rating protects, is a `gauge-unchecked` note at its entry: "FU1 protects 8 AWG wire at 10 A. The build checks a wire against its protection only for 18, 16, 14, 12 and 10 AWG copper, under NEC 240.4(D), so it did not check this wire." Its hint asks you to check the wire by hand.
- A point that no part with a rating protects is not checked against its protection.
- The build writes no gauge to the lock. A point with no entry has no gauge, and nothing checks its wire.

**Motors.** A motor is a part that its type's `hp=` describes as a size, such as the windings of `Motor` (§5). The contactor and the overload of a starter are checked against it:

```python
OL1 = Overload("OL1", amps=(2.5, 4))
C1 = Contactor("C1", hp=3).mount(OL1)
MTR1 = Motor("MTR1", hp=2, fla=3.4, volts="460vac")

with power(L1, L2, L3):
    with wire(C1, OL1): load(MTR1)
```

- `BuiltProject.motors` lists each motor in declaration order. Each entry has its device and part, its `hp`, its voltage, its number of phases, its table current `flc` and the `source` of that current, its nameplate current `fla`, and the tags of its `contactors` and `overloads`, sorted with the numbers in order.
- The motor is three-phase when lines feed three or more of its points. Otherwise it is single-phase. When the build can't tell the voltage across the motor, `phases` is None. The current of a load in VA counts the points in the same way (above).
- `flc` comes from NEC Table 430.250 for three phases and Table 430.248 for one. The build looks it up by `hp=` and the column that the motor's voltage falls in. The voltage is the motor's `volts=`, or else the one that its type or its part class states. When none of them states a voltage, the build uses the voltage across the motor, so a motor on a 480 VAC supply reads the 460 V column. The 460 V column covers 440 V to 480 V, as the table's heading says, so `volts="480vac"` reads that column too. A range such as `"440..480vac"` must fall in one column.
- `flc` is None when the motor states no `hp=`. When the tables don't cover the motor, `flc` is an `Unusable` with the reason, and `source` is None. These are the reasons:
  - "the build can't tell the motor's voltage, so it can't pick a column of the NEC table";
  - "the motor runs on 90 VDC, and the build reads the tables of AC motors only";
  - "the build can't tell the voltage across the motor, so it can't tell its phases";
  - "NEC Table 430.250 has no column for 400 VAC";
  - "NEC Table 430.250 gives no current for 4 hp at 460 V", for a cell that the table leaves blank or a size that it does not list.
- `fla` is the motor's draw in amps, such as `fla=`.
- A contactor switches a motor when the walk downstream from the load side of its main poles reaches the motor. This is the walk that protection reads (above). An overload protects a motor when the walk from the load side of the poles that its `amps=` describes reaches the motor.
- `contactor-hp` is an error when a contactor's HP rating is below the sum of the `hp=` of the motors that it switches: "C1 is rated 3 hp, and it switches MTR1, which is 5 hp." The hint is `use a C1 rated 5 hp or more`. One caret marks the contactor's `hp=`, and another each motor's.
  - The rating is a value of horsepower on the contactor's main poles, such as `hp=`. A rating with no voltage is the rating at the motor's voltage. A rating at a voltage, such as `rating=HP(5, volts="480vac")` in a type, counts only when its voltage falls in the motor's column of the NEC table. When a contactor states several ratings, the check reads the first that applies to every motor that it switches.
  - The motors in the message and the carets are in name order, so the order of the declarations does not change them.
- `contactor-unchecked` is a note on a contactor that states a rating, when the build can't check the rating:
  - A motor that it switches states no `hp=`: "MTR1 states no hp=, so the build did not check the rating of C1". The hint is `write the horsepower on MTR1's nameplate with hp=`.
  - No rating applies at the voltage of a motor that it switches: "C1 states no rating at 460 V, the column of MTR1 in NEC Table 430.250, so the build did not check the rating of C1". The hint is `write hp= with the rating of C1 at 460 V`.
  - The build can't tell a motor's column. The hint asks you to check the contactor by hand.
  - The caret marks the contactor's first rating.
- `overload-range` compares an overload's range with the motor's `fla=`. NEC 430.32(A)(1) bases the setting on the nameplate current:
  - A range whose top is below the FLA is an error: "OL1 can be set to 2.5 A at most, below MTR1's nameplate current of 3.4 A". The hint is `use an overload whose range holds 3.4 A`.
  - A range whose bottom is above 115 % of the FLA is a warning up to 125 %, and an error above 125 %: "OL1 can't be set below 4.5 A. That is 132% of MTR1's nameplate current of 3.4 A, and NEC 430.32(A)(1) allows 125% at most." 430.32(A)(1) allows 125 % on a motor with a service factor of 1.15 or more, or a temperature rise of 40 °C or less, and 115 % on any other motor. The build can't tell which motor it is, so the warning's hint names both.
  - 430.32(A)(1) covers motors over 1 hp. A motor whose `hp=` is 1 or less gets only the first check. A motor with no `hp=` gets both.
  - When the motor states no `fla=`, the overload gets the note `overload-unchecked`: "MTR1 states no nameplate current, so the build did not check the range of OL1".
  - An overload that states no range, or that protects more than one motor, is not checked. One with no range gets a note (Parts with no rating, below).
- The caret of each overload finding marks `amps=`.
- On Tumbler, MTR1 and MTR2 state no `hp=` and no `fla=`, and C1, C2, OL1 and OL2 state no rating. `BuiltProject.motors` lists both motors, each with its contactor, and each of C1, C2, OL1 and OL2 gets a note that its motor states no `hp=` or no `fla=`.

**Parts with no rating.** You can draw with generic parts and state no ratings. The build then adds a note, `rating-missing`, at the declaration of each part whose load it can see. The note says what the part needs (#250):

```
[rating-missing] info
  PWS1 states no rating. Its loads add up to 3.4 A. AS1 states no draw, so the total can be higher.
 --> panel.py:8:12
  |
  |  PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc")
  |         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  |
  = hint: pick one rated 4.25 A or more, and write its rating with amps=
```

| Part | The note gives | The hint gives |
| --- | --- | --- |
| A supply output pair | The total of its loads | 1.25 times the total |
| A breaker, a fuse or another protective part | The current of the pole that carries the most | 1.25 times the current, and the next standard rating in NEC Table 240.6(A) |
| A breaker or a fuse that feeds a motor | The motor's full-load current, from the NEC table or else from its nameplate | No rating, because the build does not have NEC 430.52 |
| A contactor that switches motors | The sum of their `hp=` | That horsepower, at the voltage of the motors |
| An overload | The motor's `fla=` | The current that its range must hold |

- The numbers are the ones that the checks of a stated rating read. A rating in a hint is rounded up to four digits, so a part with that rating passes its check with no warning. When you write the rating, the note goes away and the check takes over.
- The hint names the keyword of the part's own type, and gives the number in its unit. A type that takes `watts=` for its output gets a number in watts. When the type has no keyword for the rating of the part alone, the hint gives the number and says so.
- The note names each load that it does not count, with the reason. With some of them counted, it says that the total can be higher. When it can count none of them, it gives no rating to pick. The hint then names a keyword for the draw of a load. When no load has such a keyword, the hint asks you to pick the part by hand. A breaker that feeds a supply is an example. The build does not work out what a supply draws from its input.
- To find the loads that a part carries, the build opens its poles and sees which loads go off. Every other contact and pole counts as closed. A load goes off when one of its pins loses its supply, so it does not matter whether the pole feeds the load or takes its return. A contactor or an overload opens all its poles together. A breaker or a fuse opens one pole at a time.
- A load that stays on can still draw current through the part, when it has a second path. The build looks for a path from a pin of the load, through a pole of the part, to a source. The path ends at the first source that it meets, and visits no point twice. The note says that the build can't tell: "B keeps a supply when F1 opens, so the build can't tell whether F1 also carries B." The build does not know which contacts never close together. So each contactor of a reversing starter behind a breaker gets this sentence about a load beside the starter.
- A breaker, a fuse or an overload gets a number only when the build can tell every load that it carries. An overload also gets one when the only doubt is its one motor (below). For a breaker or a fuse, those loads must also be the ones that the total counts. The build does not add up the current that returns through a breaker or a fuse. When current can return through one, the note names the loads and gives no number: "CB1 states no rating. It is in the circuit of A and B. Current can return through it, and the build does not add that up." Current returns through a two-pole breaker on L1 and L2 when its loads have their Return on L2.
- A pin has a supply when it and another pin of the load reach two different sources. A source is a rail or an output of a supply. Two sources do not count when the build knows that there is no voltage between them: they are one point, or they share no supply. The build does not see a supply that runs through a bond to PE, or through a contact or a fuse between two minuses. A voltage that the build can't tell counts, so this works on rails with no `volts=` too. When the part may carry a load with no such supply, the note names the load as a doubt. A breaker, a fuse or an overload then gets no number.
- A load whose type takes its draw as `fla=` is a motor here, so its breaker or fuse gets no rating to pick.
- A part whose device states any rating for it gets no note, even a rating that the build does not check.
- A contactor on single-phase motors gets a hint that says so, because contactors have separate single-phase and three-phase ratings. The horsepower of motors of different kinds, such as single-phase and three-phase, does not add up, so the note says the kind of each motor and gives no number. Other loads that it carries or may carry are named, and the horsepower does not include them. The note gives no number when one that it may carry is a motor.
- An overload on more than one motor, or on a motor and another load, gets no number.
- A contactor or an overload is sized for the motors that go off with it, whether it feeds the motor or takes its return. A motor that stays on counts too when it is the only motor that the part may carry. Each contactor of a reversing starter is such a part. With two motors on a reversing starter, the note names both as a doubt and gives no number.
- A part that carries nothing gets no note.
- The notes come only in a build with no error. With an error, a row may be missing, and the totals would then be too low.
- A note never changes the exit code, even with `--strict`.

**Data files.** Standards numbers are TOML files in `src/ferrule/data/` (#113). A part's ratings are on its part class (§5, "Part classes", #210). Here is part of `tolerances.toml`:

```toml
[sources.schneider-fa101358]
publisher = "Schneider Electric"
title = "What is the tolerance or voltage range for Definite Purpose 8910DPA coils?"
page = "FAQ FA101358"
retrieved = 2026-12-04
url = "https://www.se.com/us/en/faqs/FA101358"

[tolerances]
columns = ["kind", "minus", "plus", "source"]
rows = [
    ["contactor-coil", 0.15, 0.10, "schneider-fa101358"],
]
```

- Each row names its source by the source's key. There is no default source.
- A source has a publisher, a title, a page and the date it was retrieved. It also has a URL, or `book = true` and an `edition`. A book source holds numbers that Sam entered from their own copy of a code book.
- The numbers come from free tables that makers and others publish. NFPA 79 and NEC numbers come from Sam's book only where no one publishes them for free. A source that cites a code names the code's edition.
- The title is printed on the page, so a reader can find the page.
- A test reads every data file. It fails on any of these:
  - a row with no source;
  - a source with a missing or empty field;
  - a row with the wrong number of values;
  - a tolerance whose minus or plus is not a number from 0 to 1, or a kind in two rows;
  - an `awg` cell that is not a size as text, such as 18 instead of "18";
  - a table that ferrule reads without a column that ferrule reads from it, such as `[conductor_protection]` with no `metal` column;
  - a cell that ferrule reads whose value is not of its column's kind. `RULES` in `ferrule.data` gives each column a kind: text, a number, a number above 0 (`em`, which a reader divides by), a number from 0 to 1, true or false, a size or a horsepower. A number is finite, so `nan` and `inf` are problems;
  - a table that ferrule reads without a row that ferrule looks up by key. These are the tolerances of `motor`, `contactor-coil` and `ac-supply`, the `control` and `electronic` rows of `minimum_size` in an enclosure, the copper rows of 18 AWG to 10 AWG in `conductor_protection`, the three rows of `overload_max` (all other motors, and the service factor and the temperature rise that the warning's hint names), the fonts `Helvetica` and `Helvetica-Bold` in `extents`, and `regular` and `bold` in `stems`.
- A run never stops on a data file that breaks these rules, such as a file that you edited. The build reports a `data-file` error at each table that has a problem (§9). It then ignores that table. It also ignores each table whose rows cite a source with a problem, and the whole file when the file is missing or is not TOML. A table that ferrule reads and the file lacks is a `data-file` error too. The error says what the build does without the table.
  - A check that needs an ignored table skips what it can't check. A `wire-gauge` error needs 240.4(D), and the warning of an overload set above 115 % needs 430.32(A)(1). The `wire-gauge` check takes the sizes that it covers from the copper rows of 240.4(D), so it needs no ampacity table.
  - No check reads an ampacity table. The lock reads its sizes (§5). When the build can't tell which sizes an ampacity table writes, the `data-file` error says that the lock accepts any size.
  - A motor's table current is an `Unusable` that names the table.
  - A problem in any tolerances table makes the build ignore every tolerances table. A tolerance kind that two files list is such a problem. The build then skips the `volts-mismatch` check, and no part gets a tolerance from `tolerance_of()`. Without the skip, the check would report a part that its tolerance covers, such as a 460 V motor on 480 V.
  - A page still draws when the build can't read the font tables of `helvetica.toml` or `stems.toml`. Each character then counts as 0.65 em wide, and a font reaches 0.75 em above the baseline and 0.25 em below it. No source gives these numbers. The look's check of a letter's stroke is skipped.
- `nec.toml` holds tables of the NEC, 2026 edition: ampacity (Table 310.16), the ambient correction (Table 310.15(B)(1)(1)), the adjustment for more than three conductors (Table 310.15(C)(1)), the protection of small conductors (240.4(D)), the standard ratings (Table 240.6(A)), the protection of motor control conductors (Table 430.72(B)(2)), the protection of transformers (Table 450.5(B)), the full-load current of motors (Tables 430.247, 430.248 and 430.250, with the voltages that each column of 430.248 and 430.250 covers) and the overload settings of 430.32(A)(1). An `hp` cell is text as the table prints it, such as "1/2" or "1-1/2". A number in an `hp` cell is a problem of the file.
- `nfpa79.toml` holds tables of NFPA 79, 2024 edition: ampacity (Table 12.5.1), its corrections (Tables 12.5.5(a) and (b)), the smallest sizes (12.6) and the small power conductors (12.6.1.1 and 12.6.1.2).
- Each of their rows names its source, with the page in NFPA's free-access copy. A cell that a table leaves blank, or that refers to another table, has no row. The protection checks read 240.4(D), 240.6(A), and two rows of NFPA 79 12.6: control wire and electronic I/O in an enclosure. The motor checks read Tables 430.248 and 430.250 and 430.32(A)(1). No calculation reads the other tables yet, such as Table 430.247 for DC motors.
- Sam ruled that his panels are for internal use and are not UL 508A listed. So no UL table is entered, and no check reads one. He also ruled that NFPA 79 §12.6 sets the smallest wire, and that his control wire is 18 or 16 AWG. Wiring to and from a PLC I/O point, such as an output that drives a relay coil, is electronic I/O under 12.6.4. The checks assume copper (Sam, 2026-12-05).
- Never type a number from memory.

## 8. Selection

1. **Compute.** You draw with generic parts, such as `PowerSupply` and `Contactor`. `ferrule check` then says what each part with no rating needs (§7, Parts with no rating, #250).
2. **Select.** An agent reads the user's module of part classes, picks a part for each note, and writes its part class into the declaration. When no class in the module fits, the agent writes a new part class there, from the maker's sheet (§5, "Part classes", #210).
3. **Validate.** The library re-runs every calculation against the chosen part's ratings. A shortfall is an error, whoever picked.

## 9. Checks

Every check adds a finding to the report. Mistakes in the grammar (`~` on a switch with no NC side, a coil in a wire header) are findings too, so one run shows them all. A finding prints like a compiler diagnostic, in the shape that pyrung uses (#76):

```
[earth-on-supply] error
 --> tumbler.py:44:48
  |
  |  Earth:                       DC_0V})  # GRD is unconnected on the PDF
  |                               ^^^^^ earth pin on 0vdc
  |
  = hint: pin it to PE
```

A finding is data. It has a code, a level, one or more frames, an optional problem line and a hint. A frame is one site in a file. It has the location as `file:line:col`, the source line as the file writes it, the span of the caret on that line, and a label. The caret underlines the token that is wrong, such as the point in a `.pin()`, the number in a row, or the pin in a lock entry. The label says what is wrong in a few words. The hint says what to change, as a short instruction. Every output form (§10) is made from these fields, and nothing reads the printed text back.

When no single token is wrong, the finding starts with a problem line, and each site gets a frame with an unlabelled caret. Two `.pin()`s that put one pin on two points make one such finding, with a frame for each `.pin()`:

```
[pin-two-points] error
  Two .pin()s put HMI1:FG on PE and on 0vdc, so it is on neither.
 --> panel.py:8:51
  |
  |  HMI1 = HMI("HMI1").pin({Return: DC_0V, Earth: PE}).pin("FG", DC_0V).spare("ETH")
  |                                                ^^
  |
 --> panel.py:8:66
  |
  |  HMI1 = HMI("HMI1").pin({Return: DC_0V, Earth: PE}).pin("FG", DC_0V).spare("ETH")
  |                                                               ^^^^^
  |
  = hint: keep FG in one .pin() only
```

ferrule finds the caret from the source. The recorder notes the line and column of each call that it records, and of each key and point in a `.pin()` or `.spare()`. When one token is wrong, ferrule parses the file and looks for that token inside the expression that the recorder noted. If the expression runs onto later lines, the token may be on one of them, and the frame moves to that line. If the token is not inside the expression, the first copy after it on the same line counts, such as an `as` name after `wire(...)`. A copy before the expression never counts, so two findings about two places on one line keep their own carets. In the lock, ferrule looks for the token on the entry's line.

If no copy of the token counts, the caret underlines the whole expression. Python started with `-X no_debug_ranges` gives no column. Then ferrule takes the first copy of the token on the line. If there is none, the frame shows the line with no caret, and the label moves to the problem line.

A finding about a fact of a part class points at the line of the class body that states it, such as `part = "X-1"` or `volts = "24vdc"`. The caret underlines the name. ferrule parses the class's file once to find the line. When the file can't be read, or the class's own body doesn't assign the name, the frame goes where the check's row below says.

A finding has one of three levels. An error and a warning report a mistake. An info states a fact worth knowing, and it does not change the exit code (§10).

| Check | Level | Example |
| --- | --- | --- |
| Unconnected pin | Error | `PRS4:BU (Return) is unconnected`. Hint: connect it in a row, or declare `PRS4.pin(Return, point)` or `PRS4.spare("BU")`. A suppressor or an LED module mounted across a coil doesn't connect the coil (§5, #207). Declare `.spare()` on the coil's pin, or on the accessory's pin that is on that coil pin |
| Wire with nothing in its body | Error | Open circuit after `Door` |
| Power block with nothing in its body | Warning | `with power(DC_24V): ...` feeds nothing. You may lay out the power blocks before their loads. The warning lists each empty block until you fill it (#162). The hint says to add a wire, load, sense or feed to its body, or to remove the block. The code is `empty-power` |
| Open wire | Error | `...` body without a name, or a named point no `power()` or `.pin()` uses |
| Comment that describes no row | Warning | `comment-dangling`: no row follows the `comment()` at its level |
| Two comments on one row | Warning | `comment-twice`: the build keeps the first one |
| Wrong sheet number | Error | `Sheet("PLC", number=0)`, `number="3"`, `number=2.0` or `number=True`: the build numbers the sheet as if it had no `number=`. `number=1` is an error too, because sheet 1 is the cover (#133). Two sheets with `number=5` both keep 5. A sheet without `number=` that gets a number another sheet has is reported too, such as the third of three such sheets before `number=4` (#131). The code is `sheet-number` |
| Block on no sheet | Warning | `PLC1 = ...` with only `.pin()` entries: no row names PLC1 and no `show=` lists it, so no sheet draws it. A block with only some pins in `.spare()` is reported too. The hint asks for it in the `show=` of the sheet where it should be drawn (#134). The code is `block-sheet` |
| Symbol that the set does not have | Warning | A device type writes `symbol="lmit_switch"` on a part. The symbol set has no such symbol, so the build gives the part the symbol `box` (#182) and the sheet draws a box. There is one finding for each type and symbol. It points at the line of the type that makes the part, and the hint names `ferrule.symbols.NAMES` (#139). The code is `symbol-unknown` |
| Row taller than a sheet | Error | A row whose header alone is taller than a sheet, such as an `Or` with more branches than fit. A page break cannot fall inside a header, so the row reaches past the foot of its page (§5, #156, #189). The finding comes from the cut of the grid (`ferrule.grid.cut`), and `ferrule check` and `ferrule build` print it. It points at the row, and the hint asks you to split the row into shorter rows. The code is `row-not-drawn` |
| Block taller than a sheet | Error | A block whose sources, with the first load below them, are taller than a sheet, such as `power()` from 80 terminals. A page break cannot fall between them, so the block reaches past the foot of its page (§5, #156, #189). The finding comes from the cut of the grid, and `ferrule check` and `ferrule build` print it. It points at the block, and the hint asks you to split the sources or the load into several `power()` blocks. The code is `block-too-tall` |
| Block with no place to break | Warning | A block or a row taller than a sheet holds no nested `power()` block and no change of `Group` of a device, so the cut breaks it between two rows (#195). The page still draws. It points at the innermost block or row that holds the break, once for all its breaks, and lists the pages. When that block holds a boundary elsewhere, it speaks of the rows between its boundaries. The hint names the line of each child to split at: split the block there into `power()` blocks, or name the point of a row with `as` and start a `power()` block from it. The code is `block-split-between-rows` |
| Spare cores past a page | Warning | A cable has more spare cores than the page has room for under its capsule, so the spares go on to the next page (#229). The page still draws. It points at the row over the spares and lists the pages. The hint says to start the rows of the cable nearer the top of a sheet, or on a sheet of their own. The code is `cable-spares-split` |
| Note that no page prints | Warning | `W4.spare("RD", note="cut")`, and no row draws a core of W4: "no page prints the note "RD cut" of W4". So does a note on a lead of a sensor that only `.pin()` wires, and one on a cordset that is mounted on nothing. The build compares each note with the lines on the drawn pages. The finding is at the `.spare()` call. The hint says what a row must name, or to remove `note=`. The code is `note-not-drawn` (#236) |
| Pages that do not settle | Error | A bug in ferrule. `ferrule.grid.page.package` cuts the sheets again while a figure needs more room, a page number gets longer or a reference lists more figures, and that did not settle in 12 passes. The package draws the pages of the last pass. The error points at the first sheet whose pages the last pass still changed. The hint asks you to report the bug with the drawing file. The code is `pages-not-settled` |
| Sheet that does not match the wiring | Warning (`page-mismatch`), or info for a wire that ferrule does not draw yet (`wire-not-drawn`) | ferrule drew a sheet wrong. `sheet 2 "Pumps" does not match the wiring: the wire from LS1:14 to R1:A1 is not drawn from end to end; ...`. `ferrule check` and `ferrule build` compare the lines of the final pages of each sheet with the wires of the build (§5). A sheet gets one warning. It lists up to four faults and the number of the others. When the sheet has several pages, the warning lists them, because the check does not know which page has the fault. It points at the row of the first fault, or at the sheet. The wire list is right. The hint asks you to check the sheet against it by hand and to report the drawing. §5 lists wires that ferrule does not draw yet: a jumper that a device type fits, and some of the wires that only a `.pin()` asks for. The warning leaves them out. The info names them, as in `sheet 2 "S" does not draw the jumper from OL1:4T2 to C1:5L3`, and `--strict` does not fail on it. A build with an error gets neither, because its wire list is not final (#259) |
| Text with no room of its own | Warning | The placement of a page finds a text that stands on another text, a line or a symbol (#189, #245). An example is the tag of a contact that starts on an inner line of a row, under another contact. The page still draws. The finding points at the row that holds the place, and `ferrule check` and `ferrule build` print it. The code is `page-crowded` |
| Shield not grounded | Warning | A shielded cable with no `shield=` end, or grounded at both ends |
| Wrong `shield=` | Error | `shield="MAIN"` or anything else that is not a Location, or a Location at neither end of the cable. A port end is at its device's Location. The cable then has no shield end. The code is `cable-shield` |
| Stated text that is not text | Error | `Sheet(5)`, `leads={"1": 5}`, `comment(5)`, a title-block keyword such as `Project("Line 3", job=1042)`, or a device or `Cable` description that is not a string. The field then holds None, and a comment describes no row. A wire number that is neither text nor a whole number, such as `C1(2.5)`, is left out, and a call with nothing else writes no wire number. The code is `text-value` |
| Name that is not text | Error | `Location(5)`, `Project(5)`, a device, strip or cable tag, or a `leads=` key that is not a string. The build goes on with a stand-in in angle brackets, such as `<5>`. A rail with a wrong name gets one too (`rail-name`). A `leads=` key that is not text names no pin, and its colour is left out. The code is `text-value` |
| A declaration outside a Location block | Error | `LS9 = LimitSwitch("LS9")` or `Strip("TB3", P=Bank(6))` at the top of the file, where nothing says where it is mounted. The code is `outside-location`. The build leaves the device or strip out, with every statement that names it |
| A `wire` outside a `power` | Error | `with wire(LS1): ...` at the level of the sheet, where nothing says where the circuit starts. The code is `wire-outside-power`. The build leaves the wire and its body out |
| Load or Source in a wire header | Error | A coil in series, unless allowed |
| Wrong endpoint verb | Error | `sense(M1.coil)`, `load(PLC1.x[1])`, `feed(M1.coil)` |
| Part type written in a row | Error | `Load(R1)` where the row means `load(R1)`. Hint: in a row, write load(R1) |
| Line count doesn't match | Error | Two lines into a three-pole starter with a mounted overload: declare `single_phase=True`. Three lines into `TB1[1]` or `(TB1[1], TB1[2])`: the hint says how many places to add. `(TB1[1], TB1[1], TB1[2])`, which names one place twice. Three lines into `wire(TB1[1], TB1[2], TB1[3])`: the hint says `TB1[1, 2, 3]`. The hint never picks a place. The code is `line-count` |
| Wrong item in parentheses | Error | A device, a bare strip or cable, a rail or a name that `as` made in `(TB1[1], LS1, TB1[2])`. Parentheses inside parentheses. Several places in `load()`, `sense()`, `ret=` or `.pin()`. The code is the one for that item, such as `bad-item`, `point-in-header`, `bare-strip`, `wrong-verb` or `pin-target` |
| Bare name with no default | Error | `wire(MTR2)`: write `MTR2.speed`; the message lists the motor's parts |
| Contact used twice | Error | `M1.aux` in two rows; Options list the aux blocks that fit M1. `FU1` is also used twice when two `feed()` rows name it, or a `feed()` row and a `wire` header do. `feed()` rows from different contactors are allowed (§3) |
| One point or rail as two branches of an `Or` | Warning | `Or(T1, T1)`. The second branch adds no path, so it is likely a slip for another name. The sheet draws both branches. The code is `branch-twice` (decisions #181) |
| An `Or` that never opens | Warning | `Or(TB[1, 2, 3], TB[4, 5, 6])`. Every branch is only terminals or cable cores, so no branch has a contact to open it. The build joins the branches, and the sheet draws the `Or` as written. The finding points at the `Or` and names its branches. A branch of terminals beside a branch with a part is the error `bypassed` instead. The code is `or-always-closed` (decisions #181) |
| Rows with different points on one line side | Error | `feed(CR1.contact)` from LS1 and `feed(~CR1.contact)` from LS2 both land on the common, CR1:11. The build leaves out every line-side row there, and reports one finding. It compares the points that the rows start from. The names of the parts do not matter, and neither does the form: `feed()` or a `wire` header. Rows that bring the same point are fine. So are `feed()` rows from different contactors (§3). The code is `rows-joined` (decisions #88 and #90) |
| `power()` on a part that nothing feeds | Error | `power(FU1)` with no `feed(FU1)`. Hint: end a row on it with feed(FU1). Parts that feed each other in a ring, with no source, are also an error: one finding for each ring. The code is `not-fed` |
| A part that is fed and never started | Error | `feed(FU1)` with no `power(FU1)`. Hint: start a row from it with power(FU1). `feed(CR1)` when only `power(~CR1)` starts. Hint: write feed(~CR1). The code is `not-started` |
| A nested `power()` that the block around it doesn't feed | Warning | `with power(TC.P):` inside `with power(TB.P, ret=N1):`, when the bank TC.P is fed somewhere else: "TC.P starts a circuit that the block around it doesn't feed". Hint: give it a block of its own at the sheet's level, `with power(TC.P, ret=N1): ...`. The build gives this warning only when the build has no error. The code is `not-tapped`. Decisions #239 lists what a block carries |
| `~` on a device with no NC contact | Error | `~M1.aux` when the aux is NO only |
| Block type doesn't match the row | Error | `ES1.block[1]` on an NC block: write `~ES1.block[1]` |
| Overload trip contact never wired | Warning | OL1's NC trip contact is not in series with C1's coil. The motor then runs with no overload protection. The code is `guard-not-in-series` |
| Mechanical interlock without an electrical one | Warning | `interlock-not-in-series`: no NC contact of C2 is in series with C1's coil, or no NC contact of C1 with C2's. The coil is each contactor's default Load part. The interlock type's `check(view)` calls `check_interlock(view)`. Hint: put an NC contact of C2 in series with C1.coil |
| Two contactors that feed the same point | Warning | `contactors-both-on`: C1 and C2 both feed OL1, or both are wired straight to MTR1, as in `with wire(C1): load(MTR1)`. "Make sure that they cannot be on at the same time." There is one warning for each pair. It goes away when each coil circuit has an NC contact of the other contactor in series. A contactor with no coil, or with a coil that has no power, counts as lacking the contact. When a mechanical interlock already warns about the pair, there is no second warning. Errors elsewhere do not stop this warning (decisions #90) |
| Supply mismatch | Error | Outputs in a 24 V block with V1 on 0 V |
| Two numbers on one point | Error | Points `105` and `107` joined, inline or in the lock |
| Number written on a rail point | Warning | `R4.contact("7")` where the contact's output is joined to 24vac-A: the point is named by its rail |
| Lock entry contradicts the sheets | Error | A hand-set terminal for a pin that is no longer on that point |
| Two sources on one point | Error | +24 VDC and 0 VDC joined through a terminal: a short. Minus outputs of supplies may share a point (next row) |
| Supplies that share a minus | Info | `PWS2.pin("-", DC_0V)`, where DC_0V is PWS1's minus. A device type marks a minus output with `Source("-", minus=True)`. The code is `shared-minus` |
| One supply on both sides of a load | Error, or a warning if a pin reaches a terminal | `with power(DC_24V, ret=DC_24V): load(R1)`: "R1 has 24vdc on both sides". Every pin that the Load or Transform part needs reaches the same supply point, through any contacts, fuses and other loads, and reaches no other. It is a warning if a pin reaches a terminal, a bank or a core before it reaches the supply, because that place may lead off the drawing. A terminal on the supply itself leaves it an error. The check skips a part that has only one pin, and a load on the earth rail. It also skips a part if one of its pins reaches a cable port, a part with one pin, an unresolved pin, an unconnected pin that has a finding, or an end of a left-out row. The loads under one tag on the same points get one finding: "CR1 and CR1.suppressor have 24vdc on both sides" for a relay and the diode module in its socket (#221). The check also reads each PLC input in a group with a common. When the input's pin and its common reach the same supply point, the input never turns on: "PLC1.x[1] and its common C1 are both on 0vdc, so the input never turns on". An NPN sensor on an input whose common is on 0 V is one. The hint names the other side of the supply when a pin of the PLC is on it: "wire C1 to 24vdc, or switch PLC1.x[1] from 24vdc instead of 0vdc". The walk does not pass through the input's own device. No walk of the check passes through a device's own power, such as a sensor's Load from BN to BU, so a fuse before a sensor hides nothing (#223). The code is `same-supply` |
| Load built for another voltage | Error | `GasValve("SV1", volts="24vac")` between 24vdc and 0vdc: "SV1 is built for 24 VAC but is wired across 24 VDC from PWS1". Hint: change volts= to "24vdc", or wire SV1 across 24 VAC. A wrong number is the same error, and so is a voltage outside a range. The check reads the voltage across the part (§7). When the build can't tell that voltage, there is no finding. For a load from a short-form line to N, the hint starts with advice for the rail when the load's number fits a wye or split phase, as in `if L1 is one phase of a wye, write volts="480y/277vac" in the Rail.supply() line that declares L1` (§4). When the part has a tolerance, the message gives the range that the part takes. On AC, it also gives the range that the supply gives: "MTR1 is built for 230 VAC ±10% (207..253 V) but is wired across 208 VAC ±5% (197.6..218.4 V) from L1, L2 and L3". A DC supply does not swing, so the message gives its voltage alone: "SV1 is built for 26 VDC ±5% (24.7..27.3 V) but is wired across 24 VDC from PWS1". With a tolerance, the hint offers only changes that clear the error (§7). When the part class states the part's voltage, the finding points at the declaration, with the caret on the name of the class when the line writes it. The line of an RS4N-DE makes its relays, so the finding points there: "RB105_DE says that R5.coil[1] is built for 24 VDC, but R5.coil[1] is wired across 24 VAC from T1". Hint: wire R5.coil[1] across 24 VDC, or use a part that is built for 24 VAC. The voltage is a fact about the part, so the hint offers another part, not a keyword. The code is `volts-mismatch` |
| A declaration value that differs from its part class | Warning | The drawing writes `K1 = RB105_DE("K1", volts="120vac")`: "K1's volts= gives 120 VAC for coil, but RB105_DE states 24 VDC". A second frame points at `volts = "24vdc"` in the class, labelled "RB105_DE states 24 VDC". When the build can't find that line, the frame points at the class statement, with no caret and no label. The build reads the declaration's value. Hint: remove volts= to use the value of RB105_DE, or correct RB105_DE if the part's sheet gives the drawing's value. A draw in another unit is compared in amps at the voltage across the part, with √3 on a three-phase part, and the message gives the current of a value that is not in amps. The drawing writes `SV1 = ValveP("SV1", ma=50)`: "SV1's ma= gives 0.05 A for coil, but ValveP states 0.5 W (0.0208 A at 24 VDC)". Two values that agree to 1 part in 1000 are equal, so a drawing may round a value that it converts. When the build can't give both in amps, there is no finding. A generic type's value gets no warning (#210). A strip item's `wires=` that differs from its part's `wires` warns too: `KN_T12(4, wires=3)` gives "wires=3, but KN_T12 states 2", with a second frame at `wires = 2` in the class (#232). The code is `rating-differs` |
| Two part classes with one part number | Warning | `class A(ControlRelay): part = "X-1"` and `class B(ControlRelay): part = "X-1"`, each with a device: one frame at the `part = "X-1"` line of each class, "A states part number X-1". The part classes of strips, cables and terminals count too: `class A1(Terminals): part = "X-1"` and `class A2(Terminals): part = "X-1"` warn in the same way (#232). When the classes are of two kinds, such as a terminal and a relay, the hint is "give each of CR9 and Z its own part number, from the part's sheet". When the build can't find that line, the frame is at the first declaration of the class. Hint: keep one class for X-1. A subclass that keeps its parent's `part` is the same part class (#210). It gets the warning only for a rating that it writes on a part, such as `class Hot(ValveP)` with `draw=Watts(2)` on its coil: "Hot keeps part number V-1 from ValveP, but states 2 W for coil". Each limit of a `Group` gets a finding of its own, which names its keyword, such as "states per_point=0.2 A". One frame is at the rating, and one at the `part = "V-1"` line of ValveP. Hint: state the rating in ValveP, or give Hot a part number of its own. When two part classes in two modules have one name, each message names the class with its module, such as `myparts.RS4N_DE`. The code is `part-twice` |
| Stand-in renames a pin that no device has | Error | `class PanelSwitch(LimitSwitch): labels = {"13": "1", "41": "2"}` and `PanelSwitch("LS1")`: "PanelSwitch.labels renames 41, and LS1 has no pin 41." The caret is on the key `"41"`, "no pin 41". Hint: name a pin by its name in LimitSwitch: 13 14. A key that some declaration of the class has as a pin is no mistake, such as 5 on a breaker stand-in that one declaration gives three poles. Each key gets one finding, which names every device of the class. When a row on such a device then names the key's label, such as `.pin("2", P)`, the run stops on `unknown-pin` and prints this finding first. The code is `labels-pin` |
| Stand-in gives one label to two pins | Error | `class PanelRelay(ControlRelay): labels = {"13": "1", "14": "1"}`: "PanelRelay.labels gives 13 and 14 the label 1, and each pin needs a label of its own." The caret is on the second key, "1 again". Hint: give 14 another label. A label that a pin keeps as its name is the same error: `labels = {"13": "14"}` on a limit switch gives "PanelSwitch.labels gives 13 the label 14, and the pin 14 keeps that name." The caret is on the key, "14 is another pin". Hint: rename 14 too, or give 13 another label. A label that a kept pin prints is the same error: `labels = {"Common-1": "Common"}` on the C0-04THM gives "… and the pin Common-2 prints that label." The pin of that key keeps its name. A key that the dict writes twice, such as `{"13": "1", "13": "3"}`, gives "PanelSwitch.labels lists the key 13 twice, and Python keeps only its last label, 3." The caret is on the second key, "13 again". Hint: write 13 once. Each class gets one finding for each mistake, however many devices declare it. The code is `labels-twice` |
| Reference pin not across the supply | Error | A CLICK with V1, V2 and C0 on 24vdc: "PLC1:C0 is not on the other side of the supply that PLC1:V1 and PLC1:V2 are on". Hint: "connect PLC1:C0 to the other side of PWS1, the supply that PLC1:V1 and PLC1:V2 are on". The check starts when the first pin of a `Reference` part is on a point with one stated voltage, and every feed of that point is a supply output or an AC line of a `Rail.supply()` (§5). The build can tell a voltage from those feeds only. It reports the reference pin when the build can't tell a voltage between the two pins. So it catches C0 on the + point of V1's supply, on a point that the supply reaches through a fuse or a contact, on another supply, and on an AC line. A C0 that `.spare()` marks is reported too, and its hint starts with `remove "C0" from .spare()`. An unconnected C0 is `unconnected-pin` instead. One C0 gets one finding for all the first pins on one supply. When V1 and V2 are on different supplies, C0 gets a finding for each, because each one needs its own fix. A V1 that is unconnected or that `.spare()` marks starts no check. The check does not judge which pin is +, because a sinking module is wired the other way round (§12). The code is `reference-supply` |
| Two circuits on one terminal, bank or core | Error | Two supplies feed one bank, or two circuits use `TB4[3]`. Two sensor outputs that meet there are this error too (decisions #224). The build leaves out the rows and reports `rows-joined`. The next row is about switch paths from one wire |
| Paths from one wire that meet at a terminal, bank or core | Warning | `2 paths from STOP:2 lead to TB1:4: START / TB1:3, M1.aux`. The build keeps the rows. The message lists the switch contacts and the terminals on each path. That list can show you a wrong terminal number, or a path that skips the stop button. There is one warning for each place. For each contact that feeds the place, it lists at most four paths. The hint says that an `Or` can state one circuit in one row. There is no warning when every row that reaches the place comes from one `Or`. Another row's `Or` that names a point on the place counts as a row that reaches it. A jumper row between two terminals of the place does not count as a row that reaches it. A comb does not either. The code is `paths-meet` (§2, decisions #99, #109) |
| A terminal, bank or core that no row feeds | Error | `power(TB4[3])`, `ret=TB2.N` or `.pin(Return, TB2.N)`, and no row lands on it. Terminals that only feed each other are also this error. A ring through two or more parts in `wire` headers is not reported. There is no finding when a `power()`, `ret=` or `.pin()` names a terminal of that place that `.spare()` marks (§2). The code is `not-fed` |
| A screw that nothing else connects | Error | `power(L1["X1"])`, `ret=L1["X2"]` or `.pin("X2", L1["X2"])`, and no row, `.pin()`, `ret=` or supply connects the screw. Screws wired only to each other in a ring are one finding. A ring through two or more parts in `wire` headers is not reported. The code is `not-fed` |
| A screw in the wrong place | Error | `L1["X1"]` in a `wire` header, `load()`, `sense()` or `feed()`. The code is `bad-item`. `~L1["X1"]` is `nc-point` and `L1["X1"]("5")` is `label-point`, as with a named point. `L1.pin("X2", L1["X2"])` is `pin-target` |
| Unknown screw | Error | `L1["Z9"]`, or a part name or a range in the brackets: the message lists the device's pins. Also a printed label that two pins of the device have. A label that the device's `labels` renamed names the new label instead: "PrintedFuse.labels renames 1 to LINE". Hint: write "LINE", the label that FU1 prints. The code is `unknown-pin` |
| Too many wires on a terminal | Warning (#168) | Three wires on `TB4[3]`, or on one bare `TB4`, when its `Terminals` accept two. Also three wires on `TB7["1.1"]` when its bank accepts two. A terminal accepts the item's `wires=`, else its part's rating, else two (§6, #232). If rows name a marking that several terminals of the bank share, the message counts them together. A comb takes the place of a wire. The hint says that one wire per clamp is shop practice, and suggests a twin ferrule or a jumper. The code is `terminal-full` |
| Too many wires on a device screw | Warning | Three wires on `R1:A2`, which accepts two unless the device type says otherwise. The build first tries to chain the wires from device to device (§2). The warning comes when no wire on the screw may move, or when none of the chains that §2 lists fits. For example, the rows name the screw for every wire, as in `ret=R1["A2"]`, or two devices on the chain have no room for one more wire. There is one warning for each screw. The hint says to move a wire to a terminal or to write `wires=` in the type. If a device that the screw reaches has room for one more wire, the hint names its screw, such as `R2["A2"]`, and says to start one of the wires there. For a catalog type, the hint says to write `wires=` in a subclass. The code is `screw-full` (§5) |
| Wires chained from a full screw | Info | `SS1:2 is chained to R1:A1, R2:A1, R3:A1.` Each screw that the build chains (§2) gets one finding. It lists the screws of the chain in order. It points at the row of the first wire that moved. The hint says to put a terminal or a distribution block before these devices, or to start each wire at the screw with `power(SS1["2"])`. Then the screw gets a `screw-full` warning instead. The code is `chained` |
| Wrong `wires=` on a pin | Error | `Pin("1", wires=0)`, or anything but an int above 0, such as `2.0` or `True`. Outside a recording it raises `TypeError`. The code is `pin-wires` |
| A rating keyword that the type does not take | Error | `GasValve("SV1", hp=3)`: "GasValve takes no hp=". The hint lists the keywords that fit, `write watts=, va=, ma= or volts=`. On a type that takes none, it is `remove hp=`. `tolerance=` on a type that takes no `volts=` gets the hint `remove tolerance=`. The code is `rating-keyword` (§4) |
| A wrong draw, rating or voltage | Error | A number that is not above 0, such as `va=-5`, `va="10"`, `VA(sealed=0)` or `va=10**400`. `Amps()` with no current. A quantity of the wrong kind, such as `rating=Watts(5)` or `per_point=0.5` on a `Group`. `per_point=` or `per_common=` on an input group: the hint is `remove per_point=`. A voltage that doesn't read, such as `volts="24v"` or `volts=24`: the hint is `write "24vac" or "24vdc"`. A voltage on an earth rail. `earth=` or `neutral=` on `Rail()` that is not a bool, such as `neutral="N"`. A supply voltage that does not fit the supply: a range, `"24vac/dc"`, no `volts=`, a short form with a neutral and two or more lines, or split phase on three lines (§4). A supply output of `"24vac/dc"`, such as `volts_out="24vac/dc"`. A supply rating that can't be given in the unit of the supply's total, such as `watts=` on AC, `va=` on DC, or `amps=` on a pair whose voltage is a range (§7). An output group's rating that can't be given in amps (§7). No drawing reaches this case today. Two keywords that each give a draw for one part, such as `va=10, ma=50`, or a rating for the same parts: the hint is `keep one of va= and ma=` (§7). A supply rating with no voltage on its pair, such as `amps=` without `volts_out=`: the hint is `write volts_out=`. A tolerance that is not a number from 0 to 1, or a tuple of two of them, such as `tolerance=1.5` or `tolerance=[0.1, 0.1]`. A `tolerance_of()` whose kind no tolerances table lists, at the line that names it: "no tolerances table lists the kind "lamp"", with the hint `add a row for "lamp" to a tolerances table, or write the tolerance as a number, such as tolerance=0.10`. The build leaves the value out. In either case, the `volts-mismatch` check reports the part only when no tolerance could hold the voltage across it (§5). The message shows a whole number too long for Python to print, such as `10**5000`, as `<int too long to show>`. Outside a recording, a part with a wrong quantity raises `TypeError`. The code is `rating-value` (§4) |
| Unknown terminal or bank | Error | `TB4[15]` on a strip of 10, `TB2.Q`, `TB2["P"]` (write `TB2.P`), or `TB7["3"]` (write `TB7[3]`). Also `TB7.U_V` when the markings U/V and U-V both have that dot name: the hint writes each one in brackets. The code is `unknown-part` |
| A strip that needs a terminal named | Error | `power(TB4)`, `feed(TB4)`, or a `wire` header that names a strip with no separate terminal. Two rows through the bare strips `TB3, TB4, TB5` are this error for `TB4`, and so are two rows from one bank through the same two bare strips. The code is `bare-strip` |
| A terminal in the lock that the build cannot use | Error | The strip has no such terminal, a row names it, `.spare()` marks it, two entries have it, or a bank's terminal is full. Wires that rows name on a bank's terminal fill it first. When several terminals of a bank have one marking, all of them must be full. The code is `lock-terminal` |
| A locked terminal whose wires changed | Warning | `LS1` is renamed, or one wire moves to another pin. The terminal keeps its number, and the hint shows the entry to write. The code is `lock-rewired` |
| A terminal in the lock that nothing matches | Warning | The row was deleted, or two rows swapped their switches. The build never picks the entry's terminal, and a changed row gets another one. The hint says how to keep the number. If you change a row from `TB7.N` to `TB7[3]`, its old entry matches nothing too. That entry fills no terminal, and the hint says to delete it. The code is `lock-stale` |
| A chain in the lock that the build cannot follow | Warning | The lock has `"SS1:2" = ["R1:A1", "R2:A1", "R3:A1"]`, and the build cannot run the chain in that order. A relay may have joined or left the chain, the order may no longer fit the screws, the chain may share a screw with the chain of another full screw, or the screw may have room for its wires now (§10, #177). The build chains the wires as if the lock had no entry. When the build made a chain, the hint shows the entry to write for it. When the chains share a screw, the hint names the other full screw and suggests a terminal or a distribution block. Otherwise the hint says to delete the entry. The code is `lock-chain` |
| A mistake in a group of a strip | Error | `P=6`, or `P=KN_T12(6)`, which do not say whether the terminals are joined. A group with no name, as in `Strip("TB", [Bank(6)])`. A misspelt `part=` or `color=`, as in `Strip("TB", prt=KN_T12)`. `level=4` on a part with three levels. Two parts or two colors at one position. A `Comb()` that is not between two banks of its level, two groups with one name in a class body, `T=Terminals(0)`, `T=Terminals([])`, `N=Bank([])`, `wires=0`. One marking twice, as in `S=Terminals([3, 4]), T=Terminals(2)`, is an error too, except inside one bank. A terminal marked with the name of another bank is an error. So are two markings with one dot name when at least one of them is the marking of a separate terminal. The code is `strip-item`. A group called `pin` or `spare` is an error with the same code, because `.pin()` and `.spare()` are verbs of the language. So is a group with the name of an attribute of the strip, such as `tag`. Write a terminal marked "spare" as `TB["spare"]`. The recorder records such a group under its name, so a row can name its terminals by number. A strip part class, such as `ZL_RTB20`, with groups that hold another number of terminals than the class states is an error too, in a call or in a subclass. So is a terminal part in such a strip, as in `ZL_RTB20("ZL1", T=Terminals(KN_T12(20)))`. So is a `part` with no groups, as in `Strip("TB", part=KN_T12)`. `Strip("TB")` alone is allowed. A strip class with two strip classes as parents, as in `class C(A, B)`, is an error at the class. So is a group that puts a terminal of the class's face in a bank (#227). `P=Bank(KN_T12(4, wires=3))` is an error with the same code, with the caret at `wires=3`, and the hint says to write it on the Bank. So is `P=Bank(Terminals(4))`, whose hint is `write P=Bank(4)` (#232, #238). A value that a group does not take is an error, as in `P=Bank("P", 6)` and `P=Bank(2, "red")`. The hint writes the right form |
| A strip that may not mean what it says | Warning | `part = "KN-T12"` in a strip class. Text there says that you buy the strip whole, as one part. The warning comes when a known terminal part class has that number, or when the class has a `Bank` and states no `maker`. `S=Bank(2, level=3)` with no group on level 2 is a warning too, when no part states how many levels the block has (#238). The code is `strip-item` |
| A color that a terminal block does not come in | Error | `P=Bank(KN_T12(6, "pink"))`: "KN_T12 does not come in "pink"". Hint: the colors that it comes in. So is a `color=` on a strip with no `part` (#238). The code is `strip-color` |
| Strip classes three deep | Warning | `class C(B)`, where B is a subclass of A, and A of `Strip`: "A < B < C is three classes deep". A reader then has to look in three places for the groups (#238). The code is `strip-depth` |
| A fuse or disconnect terminal | Warning | `F=Terminals(KN_FUSE(4))`, where the part class states `kind = "fuse"`: "KN_FUSE is a fuse terminal, and the build treats it as a plain one". The build draws it as one point, with one wire number on both sides. Hint: draw the fuse as a device, such as `Fuse(...)`, and land its wires on plain terminals (#232). The code is `strip-kind` |
| A branch of an `Or` that holds terminals only, when another branch holds a part | Error | `Or(LS1, TB4[1])`: the branch bypasses LS1. So does a branch that ends on the place that it starts from, as in `wire(TB4[1], Or(LS1, And(LS2, TB4[1])))`. The build does not join its end to the others. The code is `bypassed` |
| Two strips with one tag | Error | `Strip("TB1", P=Bank(6))` in two locations, or with the tag of a device. The code is `duplicate-tag` |
| A cable and something else with one tag | Error | `Cable("LS1", ...)` and `LimitSwitch("LS1")`, or a strip with terminals, when a row, a `ret=` or a `.pin()` names a core of the cable. The code is `duplicate-tag` |
| Wrong `cores=` | Error | `cores=0`, `cores=[]`, the same marking twice, or two markings with one dot name, such as `BU/WH` and `BU-WH`. A declaration that writes `cores=` for a class that states its cores is an error too (#227). The code is `cable-cores` |
| Unknown core | Error | `CBL1["18"]` when the marking is the number 18, `CBL3["BN"]` (write `CBL3.BN`), `CBL3.BX`, `CBL3["BN", "BU"]` (write `(CBL3.BN, CBL3.BU)`), a core of a cable with no `cores=`, or a core of a cable between ports. The code is `unknown-part` |
| A terminal or core that a row feeds and no row starts from | Warning | `feed(TB4[3])` with no `power(TB4[3])`. There is no warning when `.spare()` marks a terminal that a `feed()` names there (§2). The code is `not-started` |
| A marked terminal that the rows wire on both sides | Error | `TB.spare(3)` with `feed(TB[3])` and `power(TB[3])`, or with `wire(LS1, TB[3])`. The problem line says that the mark is wrong. The code is `spare-connected` |
| A spare core that a wire lands on | Error | `W4.spare("BK")` with `wire(TB1[1], W4.BK)`. Remove the core from `.spare()` or from its row. The code is `spare-connected` (#236) |
| A `note=` in the wrong place | Error | `R1.spare("contact", note="cut")` or `TB.spare(5, note="cut")`: only a core of a cable, or a lead of a cordset or a pigtail, takes a note. Two notes on one conductor are an error too, and the pages print the first. The code is `spare-note`. An empty note, or one that is not text, is `text-value` (#236) |
| A mistake in the markings of a cable's `.spare()` | Error | `W4.spare("YE")` on a cable with no core YE is `unknown-part`, and the hint lists the cores. `W4.spare(W4.RD)`, a marking that is not text or a number, and `.spare()` with nothing in it are `pin-what` (#236) |
| A part with a name that `Device` uses | Error | `spare = Pin("4")` in a device type, because `.spare()` is a method of every device. The build keeps the part, and its screw labels still work. The code is `part-name` (#236) |
| A mistake in the markings of a strip's `.spare()` | Error | `TB.spare(9)` on a strip with no terminal 9 is `unknown-part`, and the hint lists the markings. These are `pin-what`: a bank's name, a marking that several terminals of a bank share, a float, a terminal such as `TB[3]` in place of its marking, and `.spare()` with nothing in it. The run goes on |
| `TB.spare` in place of a terminal | Error | A row, a `ret=` or a `.pin()` names the strip's method. If a terminal is marked "spare", the hint is `write TB["spare"]`. The code is `bad-item`, or `pin-target` for a `.pin()` |
| Too few terminals | Warning | Three rows on the bare strip `TB4` with `Terminals(2)`, or five wires on `P=Bank(2)`. Two combs on a one-terminal bank with `wires=1` are too many as well. A bare strip whose terminals mounting ties to pins, such as a ZIPLink module, has none free. The hint names the tied terminal on the row's point, or suggests a terminal strip of its own (#227). The code is `strip-too-small` |
| A bank size that no bar fits | Warning | `P=Bank(KN_T12(7))`, when the part lists bars of 2, 3, 4 and 10 poles. The BOM lists a 10-pole bar cut to join 7, and the bank keeps its size (§6, #232). The code is `bar-cut` |
| Name on two points | Error | Two supplies both named 24vdc, or `LS2("0vdc")` in a row on a point that is not 0vdc |
| Part bypassed | Error | `wire(LS1): load(R1)` and `load(R1)`, both from 24vdc: LS1's two sides are one point |
| Supply bonded to earth | Info | `PWS1.pin("-", PE)`: "0vdc is bonded to PE". Every wire keeps its name |
| Earth pin off the earth rail | Error | `HMI1.pin(Earth, DC_0V)`: "earth pin on 0vdc". Hint: pin it to PE |
| No earth rail | Error | An earth pin in a project with no `Rail(..., earth=True)`: declare one |
| A voltage or a neutral outside `Rail.supply` | Error | `Rail("L1", volts="480vac")` or `Rail("N", neutral=True)`. A call gets one finding, even with both keywords. The hint is fixed text: `remove volts= and neutral= from Rail(), and state the supply's voltage and neutral with Rail.supply, such as L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="480y/277vac")`. A supply with no lines, such as `Rail.supply(neutral="N", volts="120vac")`, is the same error. The code is `rail-supply` (§4) |
| A rail name that is not text | Error | `Rail(True)`, `Rail("")`, `Rail.supply("L1", 2, volts="480vac")` or `Rail.supply("L1", neutral=True, volts="120vac")`. The hint is fixed for each kind of rail, such as `Rail("L1")`, `Rail("PE", earth=True)` or `neutral="N"`. The code is `rail-name` (§4) |
| A name with a colon | Warning | `Rail("R1:A1")`, `PWS1.pos("R2:A1")`, `ControlRelay("K:1")`, `Strip("TB:1")` or `Cable("CBL:1", ...)`. The wire list and the pages print a pin as tag:pin, so the name reads like a pin. A pin name in a type, such as `Load("A:1", ...)`, and the marking of a terminal or a core, such as `Terminals(["A:1"])` or `cores=["A:1"]`, get the warning too. The lock and the wire list print them as R1:A:1, TB:A:1 and CBL1:A:1. The lock reads R1:A:1 as the pin 1 of R1:A. So the lock holds no number and no chain for a pin whose name has a colon, and the number of its point can change from one build to the next. A key that you write on such a pin is `lock-stale`. The warning points at the class body, the strip or the cable that declares the name, once for each declaration. A pin that `define()` makes has its warning at each device's declaration. The build keeps the name. The code is `name-colon` (§4, #208) |
| Circuit on the earth rail | Error | `with power(PE): load(R1)`, or `R1.pin(Return, PE)`: only earth and shield pins land on the earth rail. Its code is `earth-rail-circuit` |
| Project declared twice, or an unknown numbering | Error | A second `Project(...)`, or `numbering="by-colour"`: the hint lists the formats |
| Title band too full | Warning | A text of the title band is wider than its cell, such as a sheet's title that the title-block cells of `Project(..., customer="...")` leave no room for, or a long project name. A project that states no title-block data can get it too. The page still draws. The warning points at the page's sheet and names the captions of the cells. The code is `title-crowded` (#234) |
| No style preset | Info | No ferrule.toml, and no pyproject.toml with `[tool.ferrule]`, at or above the drawing file names a preset, so the pages draw in `us`. The hint says what to write. The code is `style-default` (§10, #173, #234) |
| A style preset that ferrule can't use | Error or warning | `style = "ansi"` is the error `style-unknown`, and the hint lists the presets. A key that ferrule does not have is the warning `config-key`. A file that is not TOML is the error `config-unreadable`. The pages draw in `us` after either error. `draw_spares = "no"` is the error `config-value`, and the pages draw the spares (§10, #234, #236, #261) |
| Linked pins on different points | Error | RS4N-DE commons 13–16 jumpered with 16 on 24 VDC and 13–15 on 24 VAC |
| Pin put on two points | Error | `PLC1.pin("V1", DC_0V)` when a row already lands 24 VDC on V1, `C1.pin("2T1", B)` when `with wire(C1) as (A, B, C)` names 2T1's point A, or two `.pin()`s that put one pin on different points: the pin goes on neither, and one finding shows both `.pin()`s. `R1.pin(Return, N2)` when R1's row is in `power(P, ret=N1)`: the pin stays on N2, and one finding shows the `.pin()` and the `ret=` |
| Return pin under two `ret=` points | Error | `with power(P, ret=N1): load(R1)` and `with power(P, ret=N2): load(R1)`: R1:A2 goes on neither point, and one finding shows both rows. A `ret=` that names another point than a Source pin that the device ties to the Return pin is the same error. The code is `ret-two-points` |
| `ret=` on several lines | Error | `with power(L1, L2, ret=N)`: a block of two or three lines has no single return. The code is `ret-lines` |
| Supplied link left out | Info | RS4N-DE 15 jumpered to 24vac-A and 16 on 24 VDC: the link 15–16 is not fitted |
| Configuration doesn't match the supply | Error | Transformer linked for 480 V fed from 240 V; 9-lead motor joined for 460 V on a 230 V drive |
| Safety pair inconsistent | Warning | Both channels of ES-1 fed from the same test output, or landing on two controllers |
| Duplicate part number in a catalog | Error | Two entries for `GCX1131` |
| Part fails a requirement | Error | A chosen part below what the calculations need (§8). A breaker above what the wire's gauge allows is `wire-gauge` (below) |
| Protection under 125% of its load | Error, or a warning above 80% of the rating | "FU1 carries 0.8 A to SV1 and SV2, over its rating of 0.7 A". Hint: use a FU1 rated 1 A or more, which is 125% of its load, or move loads off FU1. The caret marks `amps=`. The current counts every load after the part, through contacts open or closed (§7). The code is `protection-current` |
| Wire too thin for its protection | Error | The lock sets `"SV2:1" = "18 AWG"`, and FU1 protects that point at 10 A: "FU1 protects 18 AWG wire at 10 A, and NEC 240.4(D) allows 7 A at most on 18 AWG copper." Hint: change the entry to "SV2:1" = "16 AWG", or use a FU1 rated 7 A or less. One caret marks the lock entry, and the other `amps=`. The code is `wire-gauge` |
| Wire thinner than 18 AWG | Warning | The lock sets `"SV1:1" = "22 AWG"`: "22 AWG is thinner than 18 AWG". Hint: change the entry to "SV1:1" = "18 AWG" (NFPA 79 2024 12.6.3, control wire in an enclosure), or keep 22 AWG only on electronic I/O, which 12.6.4.2 allows down to 26 AWG. It fires whatever protects the point. The caret marks the lock entry. The code is `thin-gauge` |
| Wire the build can't check against its protection | Info | The lock sets `"SV2:1" = "8 AWG"`, and FU1 protects that point at 10 A: "FU1 protects 8 AWG wire at 10 A. The build checks a wire against its protection only for 18, 16, 14, 12 and 10 AWG copper, under NEC 240.4(D), so it did not check this wire." Hint: check by hand that 8 AWG wire may be protected at 10 A. The code is `gauge-unchecked` |
| Two gauges on one point | Error | `"SV1:1" = "16 AWG"` and `"FU1:2" = "14 AWG"` in the lock, on one point. Hint: keep one entry for the point: delete "FU1:2" or "SV1:1". The code is `two-gauges` |
| Part with no rating | Info | `Fuse("FU1")` feeds SV1, which states `ma=400`: "FU1 states no rating. It carries 0.4 A to SV1." Hint: pick one rated 0.5 A or more, and write its rating with amps=. The next standard rating is 1 A (NEC Table 240.6(A)). Supplies, transformers, contactors and overloads get the note too (§7, Parts with no rating). The build gives it only when the build has no error. The code is `rating-missing` (#250) |
| Contactor rated below its motors | Error | `Contactor("C1", hp=3)` switches MTR1, which states `hp=5`: "C1 is rated 3 hp, and it switches MTR1, which is 5 hp." Hint: use a C1 rated 5 hp or more. The contactor's horsepower must reach the sum of the motors that it switches. A rating at a voltage counts only in the motor's column of NEC Table 430.250 or 430.248 (§7, Motors). The carets mark the contactor's `hp=` and each motor's, in name order. The code is `contactor-hp` |
| Contactor rating the build can't check | Info | `Contactor("C1", hp=3)` switches MTR1, which states no `hp=`: "MTR1 states no hp=, so the build did not check the rating of C1". Hint: write the horsepower on MTR1's nameplate with hp=. A contactor whose ratings are all at another column's voltage gets the note too: "C1 states no rating at 460 V, the column of MTR1 in NEC Table 430.250, so the build did not check the rating of C1". The caret marks the contactor's first rating. The code is `contactor-unchecked` |
| Overload range that does not suit its motor | Error, or a warning from 115 % to 125 % | `Overload("OL1", amps=(1.6, 2.5))` on MTR1 with `fla=3.4`: "OL1 can be set to 2.5 A at most, below MTR1's nameplate current of 3.4 A". Hint: use an overload whose range holds 3.4 A. A range whose bottom is above 115 % of the FLA is a warning up to 125 % and an error above, under NEC 430.32(A)(1): "OL1 can't be set below 4.5 A. That is 132% of MTR1's nameplate current of 3.4 A, and NEC 430.32(A)(1) allows 125% at most." The warning's hint says that 125 % needs a service factor of 1.15 or more, or a temperature rise of 40 °C or less. A motor whose `hp=` is 1 or less gets only the first check. The caret marks `amps=`. The code is `overload-range` |
| Overload on a motor with no nameplate current | Info | OL1 states `amps=`, and MTR1 states no `fla=`: "MTR1 states no nameplate current, so the build did not check the range of OL1". Hint: write the full-load current on MTR1's nameplate with fla=. The code is `overload-unchecked` |
| Output over its rating per point | Error, or a warning above 80% of the rating | A 0.15 A solenoid on a 0.1 A output: "PLC1.y[1] carries 0.15 A to SV1, over its rating of 0.1 A per point". Hint: drive SV1 through an interposing relay. A 0.09 A solenoid is a warning: "90% of its rating". The current counts every load that the output feeds, through contacts open or closed (§7). The caret marks the first row that names the output. The code is `point-current` |
| Common over its rating | Error, or a warning above 80% of the rating | "PLC1's outputs carry 0.7 A together, over their rating of 0.6 A per common". `outputs` is the group's name in the device type. Hint: move a load to an output on another common, or drive loads through interposing relays. The finding points at the device's declaration. The code is `common-current` |
| Supply over its rating | Error, or a warning above 80% of the rating | "PWS1 supplies 0.8 A to SV1 and SV2, over its rating of 0.5 A". Hint: use a PWS1 with a larger rating, or move loads off PWS1. The caret marks `amps=`. The total counts every load whose voltage comes from the supply alone (§7). The code is `supply-current` |
| Transformer over its rating | Error, or a warning above 80% of the rating | "T1 supplies 80 VA to SV1 and SV2, over its rating of 75 VA". Hint: use a T1 with a larger rating, or move loads off T1. The caret marks `va=`. The code is `supply-va` |
| Signal mismatch | Error, or a warning for a range outside the input's | `signal-mismatch`. An input that states a signal, such as a C0-04AD-1 channel at 0..20 mA, and an output in another unit that the build's rows connect to it: "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC". Hint: set PT2 to a range in mA within 0..20 mA, or wire PT2 to an input that reads VDC. The caret marks the output's `signal=`, or its declaration when the type or the class line gives the signal. A second frame marks the input's device. The check reads only the outputs on the input's own point, so an output one step away, through an indicator in series, is not checked. An output in the same unit whose range runs outside the input's is a warning: "PT1 is set to 0..24 mA, which runs outside the 0..20 mA that AI1.ch[1] reads". A side that states no signal, or one that does not read, is not checked (decisions #225). A type J thermocouple on a type K channel is the same check, once a signal can name a thermocouple type |
| Wired part whose contacts are never used | Warning | `CR3` energised but never read. A part that moves contacts is wired, by a row or by `.pin()`, and no row names any contact that it moves. No `.pin()` or `.spare()` names one of their pins either, apart from a pin that they share with the part. The device type says in `moves` which part moves which contacts. In a type with no `moves`, each Load moves every Contact and Through part. The check asks nothing about such a type when it has no contact set, such as a PLC or a sensor, because `unconnected-pin` reports its outputs. One contact in use is enough, so a relay with a spare contact set gets no warning. The rule covers an overload whose poles are wired and whose trip contact is in no row: "A trip of OL1 would stop nothing". `.spare("trip")` says that it is on purpose. When `guard-not-in-series` reports the trip contact, this check adds nothing. One finding covers a device (#236). A part that another finding already reports counts as used. The parts of the blocks mounted on the device count as its own, and the finding names them as rows do: `M1.aux[2]`. The code is `contacts-unused` |
| Wired I/O point with no nickname | Warning | `io-unnamed`, when the build reads a nickname file (§10). A row wires `PLC1.x[4]`, and the file names no X004: "PLC1.x[4] is at X004, which has no nickname". Hint: name X004 in the PLC program, and export the nickname file again. The caret marks the first row that names the channel. Only a channel whose type states `address=` is checked |
| Nickname on a point that no row wires | Warning | `nickname-unwired`, at the row of the nickname file. The file names X007, and PLC1.x[7] is spare: "SpareIn7 names X007, but no row wires PLC1.x[7], the channel there", with the hint `wire PLC1.x[7], or remove the nickname of X007`. The build checks only the addresses that a channel states. A nickname on any other address, such as X101 on an expansion module that states no address yet, or C1 or DS1, which hold the program's own data, is not checked |
| Two channels at one address | Warning | `address-twice`, when the build reads a nickname file. Two CLICK CPUs both state X001: "PLC1 and PLC2 state the same addresses: X001, X002, …", with a frame at each device's declaration. A nickname file names one program, so the build joins none of these addresses and checks none of their channels. One device that states an address on two channels gets the same warning |
| Nickname file that does not read | Warning | `nickname-file`: the file is missing or UTF-16, its header has no Address or Nickname column, a row is not CSV, a row's Address is not an address (`'X1.5' is not an address`), or a row names an address again ("X001 is named again here, after line 2"). The build keeps the rows that it read. When it can't read the file at all, it checks no channel against it |
| Data file that breaks the rules | Error | `data-file`, at the header of the table in the data file (§7, Data files). A row of `[conductor_protection]` in `nec.toml` writes its amps as `"7"`: "Row 1 of conductor_protection: write amps as a number, such as 10. Until you correct nec.toml, the build ignores this table. The wire-gauge check compares no gauge with its protection. The build sizes no wire for a fuse or a breaker." Hint: correct nec.toml, or install ferrule again to restore the file that it ships with. A table gets one finding, which says how many more problems the table has. A table that lacks a row that ferrule looks up gets one that names the row: "Table overload_max has no row with motor "all others". Until you correct nec.toml, the build ignores this table. The overload-range check skips the limit of NEC 430.32(A)(1)." When the build can't tell which sizes an ampacity table writes, the finding ends: "The lock accepts any gauge, even one that no ampacity table lists, such as "17 AWG"." A source with a problem gets one at the source. A file that is missing, or is not TOML, gets one for the whole file. A tolerance kind that two files list gets one, with the hint to remove its row from the file that ferrule does not ship. The finding is the same for every drawing |
| Inductive load without suppression | Warning | A contactor coil on a PLC output with no suppression from its type, a mounted suppressor or a cordset (§7) |
| Suppressor doesn't suit the coil | Error | A diode on an AC coil, a suppressor rated below the coil's voltage, or the positive side wired to the Return pin of a coil with a built-in diode. Built through the suppressor's rating: `volts-mismatch` (§7, #220) |
| Polarity reversed | Error | `polarity`: a part with `Load(polarized=True)` whose + pin is on the - side of a DC voltage, and whose Return pin is on the + side. The sides come from DC supply outputs, and from the lines and the neutral of one DC `Rail.supply()` (§7). AC outputs, AC rails and the rails of two supplies have no side. "CR1 and CR1.suppressor take + on CR1:A1 and - on CR1:A2, but the rows wire CR1:A1 to the - output of PWS1 and CR1:A2 to its + output". The parts across the same two points get one finding, with a caret at each declaration. Hint: wire CR1:A1 to the + output of PWS1, and CR1:A2 to its - output (#220) |
| Mounted device finds no free face, or fits in more than one way | Error | `mount-misfit`, at the call: no face of the kind on the device or the stack that the call builds ("fits no face of PB1"), every such face taken ("B1, B2 and B3 already take the pb-block sockets on PB1, B1 and B2"), or a plug that matches two sockets with pins ("fits K1 in 2 ways"). Hint: remove the device from the call, or mount it on a device with a free face of that kind. For two ways, the hint names the keyword that picks each way: "name the face: K1.mount(set_face=SUP1) or K1.mount(reset_face=SUP1)". Two calls that fill the same faces with pins by place: "K1, K2, K3 and K4 are mounted on the s1 and s2 faces of X1, because 2 calls fill the relay sockets of X1 by place, and each call starts at the first free one." Hint: "list every device in one call, X1.mount(K1, K2, K3, K4), or name the face of each, such as X1.mount(s1=K1)". A device that a keyword puts on one of the faces keeps its keyword in that call. When the faces can't hold every device: "mount 1 of these 6 devices on another device, because X1 has 5 relay sockets" |
| Device with no tag that takes none | Error | `untagged`, at the declaration. A device declared with no tag takes the tag of the one device that it is mounted with, or of a mate that took one. Mounted with no device: "it is mounted with no device, so nothing gives it a tag". Mounted with several that could lend one: "it is mounted with PB1 and B3, so it could take the tag of any of them". Mounted only with devices that have no tag: "no device that it is mounted with has a tag". A device that fits no face gets only `mount-misfit` (#220) |
| Keyword that names no face | Error | `mount-face`: `C1.mount(back=OL1)` ("C1 and OL1 have no face back"). Hint: write a face of C1 or OL1, with the list of both devices' faces |
| Mount after the first use | Error | `mount-late`, at the `.mount()` call, with a second caret at the first use: a call that puts a plug into a socket of a device that a row, a `.pin()` or a `.spare()` has used. `load(M1)` and then `M1.mount(AUX1)`: "M1 is already in use (line 12); its assembly is settled". Hint: add to M1 before you use it, such as on the line that declares it: Contactor(...).mount(...). When the use is earlier in the same chain, the hint says to put `.mount()` first in the chain |
| Devices mounted on each other | Error | `mount-cycle`, at each call of the cycle: `B1.mount(plug=B2)` and `B2.mount(plug=B1)` ("B1 and B2 are mounted on each other."). Hint: remove one of these .mount() calls |
| Plug that no device takes | Error | `mount-free-plug`: MI1 mounted on C1 only ("MI1 has a plug that no device takes"). Hint: mount MI1 on the device that its right face clips to |
| Device mounted on more devices than it has plugs, or a face paired twice | Error | `mount-twice`: MI1 mounted on C1, C2 and C3 ("MI1 is mounted on C1, C2 and C3, and it has 2 mech-interlock plugs."). Hint: mount MI1 on 2 devices only. A device with one plug: "OL1 is mounted on C1 and C2, and it has one plug.", with the hint "mount OL1 once, on one device". A block on two hosts ("NC1 is mounted on C1 and C2, and a block can have one host only."): mount NC1 on one device only. MI1 twice in one `.mount()` ("MI1 is listed twice"): list MI1 once |
| Module with no CPU, or a wrong one | Error | `bus-host`, at the declaration of a device whose type draws power through a host's bus (§5). `C0_04THM("AI2")` with no `cpu=`: "AI2 takes its logic power through another device's bus, and no cpu= names that device". `cpu="PLC1"`: "cpu= names no declared device". `cpu=PWS1`: "PWS1 has no logic load to power AI2". The hint with no `cpu=` is `write cpu= with the device that AI2 plugs into`, and with a wrong one it is `name the device that AI2 plugs into in cpu=`. In each case the module's draw is listed on every supply output pair, never counted (§7). `cpu=PLC1` on PLC2, a CPU: "PLC2 takes no power through another device's bus", with the hint `remove cpu=` |
| Mounted device away from its hosts | Error | `mount-location`, at the `.mount()` call: OL1 declared in another Location block than C1 ("mounted on C1, which is in Main"), or MI1 mounted on C1 and C2 in two locations ("MI1 is mounted on C1 in Main and C2 in Field, and it can be in one place only."). A pre-made cable, such as a cordset or a ZIPLink cable, may run between two locations, so the check skips it (#227). |
| Sensor with a connector and no cordset | Warning | `cordset-missing`, at the declaration: "LS1 has connector M12_4, and no cordset is mounted on it", or "LS1 ends in LS1's M12Ext, which has no flying leads" for a chain that ends in an extension. The rows land on the sensor's own pins. Hint: mount a `Cordset` at the end with `.mount()`, or leave `connector=` out for a sensor with a pigtail (decisions #224) |
| Pre-made cable open at one end | Error | `cable-open`, at the mount: "ZL1's ZL_C0_CBL20 has nothing mounted on its card end". The pins of the open end are not `unconnected-pin` too. An extension whose far end waits for a cordset is `cordset-missing` alone. Hint: mount the device for that end with `.mount()`, or remove the cable. Until both ends are mounted, the build doesn't check the pins that the cable joins, such as a card's unwired pins. An extension on a cordset with no sensor is `cable-open` on its sensor end, and each lead that nothing wires is `unconnected-pin` (decisions #227) |
| Two connectors at one joint | Error | `connector-mismatch`, at the piece that does not fit: "LS1 has connector M8_3, and LS1's M12Cord takes M12_4". The check runs at each joint of a chain (decisions #224) |
| A lead that the cordset lacks | Error | `cordset-pin`, at the row: "LS1:WH needs a lead on pin 2, and LS1's M12Cord3 has none", or "LS1:WH has no pin on the M8_3 connector". Hint: mount a cordset with a lead on that pin, or leave the pin unused (decisions #224) |
| A button with no contacts | Warning | `no-contacts`, at the tag: "PB1 has no contacts". Hint: write contacts= on PB1, or mount a contact block on it (decisions #226) |
| A GCX button with too many blocks | Warning | `stack-depth`, at the tag: a GCX3226-24 with three blocks mounted, "ES1 has 4 contact blocks in one stack, and the maker allows 3". The block in the box counts. Hint: mount at most 2 contact blocks on ES1 (decisions #226) |
| Two parts on one host print the same label | Error | `label-clash`: two aux blocks on M1 that both print 53 and 54. Hint: choose a part whose labels differ, or fit it to another host. When a block with a tag of its own and a block that borrows the host's tag print one label, the finding names the block with the tag of its own, in every face order (decisions #231) |
| Two pins under one tag with one id | Error | `pin-clash`, at the mount of a block that borrows its tag, when one of its pins has the name of a pin that the host or another block already shows under that tag: "M1 and M1's SameNames both print the ids M1:13 and M1:14". Hint: give the SameNames a tag of its own, such as SameNames("K1"). A block that `label-clash` reports gets no second finding (decisions #228). A block with a tag of its own prints its pins under that tag when a block that borrows the host's tag has the same pin names. The two never clash, whatever the face order (decisions #231) |
| Bare family name | Error | `bare-family`: `M1.aux` when blocks add aux parts to M1. Hint: name one of them: M1.aux[1] to M1.aux[3]. A family that the type declares with `Each` stays indexed with one member, so a bare `ES1.contact` is "ES1.contact names 1 part", with the hint write ES1.contact[1] (decisions #228) |
| Unknown part | Error | `C1.coill`, or `PLC1.y[9]` on a PLC with six outputs. The hint lists the parts. If an index is not a whole number, the hint puts it in quotes: `D1.o[9]` gets the hint `use o["1, 1"] or o["2, 1"]`. A screw after a dot, such as `E1.BK` for a lead of the cordset that takes E1's tag, gets a hint that names the device that owns the screw. It says to write `E1["BK"]` in `power()` or `ret=`, or to declare `E1.pin("BK", point)`. A device with parts lists them too, for a row: `C1.A1` on a contactor gets "or name one of its parts in a row: coil, poles". A device with no parts lists its screws. The code is `unknown-part` |
| Several indexes on a family | Error | `PLC1.y[1, 2]`, `PLC1.y[1:3]` or `PLC1.y[[1, 2]]`: "PLC1.y takes one index". Hint: name one of its parts: PLC1.y[1] to PLC1.y[6]. The code is `unknown-part` |
| Index on a part that has none | Error | `C1.coil[1]` or `TB4[1][2]`: "C1.coil takes no index". Hint: write C1.coil. The hint keeps the `~` and the wire numbers that the row wrote: `PLC1.y[1]("9")[2]` gets `write PLC1.y[1]("9")`. The code is `unknown-part` |
| Wire number or `~` on a family | Error | `PLC1.y("9")[1]`, `PLC1.y("9", "10")[1]` or `(~PLC1.y)[1]`. The wire number and the `~` belong on one part. Hint: write PLC1.y[1]("9,10"), or write ~PLC1.y[1]. The code is `unknown-part` |
| Wire numbers as separate arguments | Error | `DRV1.phases("90", "91", "92", "93")`. Hint: write "90,91,92,93". The hint leaves out blank arguments, so `LS1("1", "")` gets `write "1"`. The recorder reads the numbers as if the row wrote the string in the hint. If the count does not match the lines, `label-count` reports that too. The code is `label-args`. `C1.coil()` with nothing in the brackets is an empty wire number, the same as `C1.coil("")`. Its code is `label-empty` |
| Part named on its block | Error | `unknown-part`: `AUX1` or `AUX1.aux` for a block mounted on M1, or `B2.block[2]` for a block mounted on B2 when B2 is mounted on PB1. Hint: write M1.aux[2] |

## 10. Build, lock and outputs

**Pipeline.** Running the project file only records. The build first collects every connection that the rows, the `.pin()` declarations, mounting, supplied links and device options ask for. It then resolves points, bonds, wires, numbers and the terminal that each row lands on from the complete set. So the order of rows, sheets and declarations never changes which pins share a point, or which findings the build reports (#201). AGENTS.md, "Two passes", lists the five things that the order can change, and how the build sorts devices, strips, cables and rails. Each check is a function over the resolved model, listed in one registry, that returns findings. A check that only advises runs when the build has no error (#239). The result is the **built project**: plain, serialisable data that is the single interface for everything downstream. It lists the points, each with an id and the names that `as` gave it; the wires, each with its point; the bonds; the devices, with the point that each pin is on; and the terminals that the build picked. It also lists what the calculations of §7 work out: the loads, the groups, the supplies, the protections and the motors. The text of the lock is not part of it.

For the renderer, it also lists these:

- **Sheets**, in source order. Each has its number, its title, the tags that `show=` lists, and its power blocks. A group of a block that `show=` lists reads as the device's tag and the group's name, such as `PLC1.outputs` (#158). Each power block lists what it starts from, its `ret=`, and its body. A body holds the nested power blocks, the rows (`wire`) and the ends (`load`, `sense`, `feed`), in source order, each with a `kind` and its file and line. A row lists its header and the points that its `as` names, each with the ids of its points. Each item of a header or a `power()` is a rail, a point that `as` names, a part, places in parentheses, or an `Or` or `And` with its items. A part has the device's tag, strip or cable, the part's name in the type, the name that the row uses, such as `~OL1.trip`, and the wire numbers that the row writes on it. It also lists the pins of each line in the order current flows, each with the id of its point: `OL1:95` then `OL1:96` for `~OL1.trip`. Each line that ends on a load runs on to all the load's Return pins. A latching relay with inputs A1 and B1 and a shared Return pin A2 lists A2 on both lines. The wire list still lists each wire to A2 once (#135). A bare strip lists the terminal that the build picked, such as `TB4:9`. A bank that a row, a `power()`, a `ret=` or a `.pin()` names whole, such as `TB1.P`, is a bank reference of its own. It lists each pick: each wire that starts or ends at that name, with the terminal that the build picked for it, or the bank, such as `TB1:P`, for a wire that got none. A terminal that two wires share is in two picks. These wires include every wire that leaves the bank through the row's `as` point. When one bank ends two branches of an `Or`, the first of those branches lists the wire that leaves the `Or`. The wire list writes the same terminals. Like a terminal, the bank has one pin on its line, the terminal of its first pick, which is where the sheet draws it (#198). Each pin also names the wire that the row draws to it, by the wire's id, so a renderer never has to work out which wire a line is. On a Return pin, that is the wire that `ret=` asks for. On a supply output that `power()` labels, it is the wire from the output to its name. An `Or` names, for each line and each branch, the wire that joins the branch's end to the end that the line leaves from. It also names the branch that the line leaves from, and the id of the point that the line is on where it leaves the `Or`. A renderer draws the join of the line on that point. The id is None when the build joins no end on the line, for example for an `Or` inside a branch that the `Or` around it leaves out (#142, #145). The branch's end can be a part, a point, a rail or another `Or`, so the renderer reads every join wire from the `Or` and never from the part before it.
- **Wires**: each with its id, and the file and line of the row, `ret=` or declaration that asks for it. When rows or `ret=` points ask for a wire, the file and line are the smallest among them. Otherwise they are the smallest among the declarations. The order of the rows does not change them. Each wire also has the number of the sheet that holds that row or `ret=`. The sheet is None when only a declaration asks for the wire. Each end also lists the places in the file that put it there (`places`, #199): the `power()`, row or end that asks for the wire, or its `ret=`; for a `.pin()`, the declaration and the rows that name its own pin on a line of a part, as a load names its Return pins; the block whose `as` names the point that the end comes from; and, at a device's screw that the file names, as `R1["A2"]`, the rows that name that pin. A row that names a bank whole puts the terminal that the build picks there only when the build made the wire from that row. `sheets` lists the sheets of those places: the sheets that draw the wire. A wire that only a `.pin()` asks for to an earth pin, to a Return pin that no part holds, or to a pin that only a block's figure draws is on no row, so it lists no sheet: a stub or the figure draws it (#175). A renderer and the check of a page read `sheets` to know which wires a sheet draws whole, and the stamps run only those wires on the sheet's links (#198, #199). Each wire has a `kind`: `wire`, `jumper` for a jumper of a device, or `bar` for a jumper bar of a bank (§6). A bar has no number, no sheet and no lock entry, its file and line are its strip's, its id is its two terminals, such as `TB:1>TB:2`, and both of its ends are on the places of the wires' ends at the terminal that it runs into, so it is on the sheets that draw that terminal's wire (#199). The wire list leaves bars out. No two wires of a build have the same id. The id is made like this:
  - It is the two ends joined by `>`, such as `OL1:96>C1:A1`.
  - The ends are in the direction that the rows and declarations draw the wire. When two of them draw it in opposite directions, such as `R1.pin(Return, R2["A2"])` and `R2.pin(Return, R1["A2"])`, the ends are in sorted order.
  - When two wires have the same ends, such as a jumper beside a wire, each one after the first gets `#2`, `#3` and so on. Wires come before jumpers. Then a wire comes first when the first line in the file that asks for it comes first.

  Reordering the rows or the declarations does not change an id, with two exceptions. An end that is a new terminal pick can move to another terminal. Two wires with the same ends that the same lines ask for can swap their `#n`.
- **Devices**: each part's `symbol=`, the device's `drawn_as`, its lead colours by pin, its `.pin()` entries in the order of their declarations, and, for a block, its sheet and its side lists. A block is on the first sheet whose `show=` lists it, else on the first sheet, in source order, whose rows use any of its parts or pins, else on the first sheet whose `show=` lists one of its groups (§5, Milestone 6 plan, #134, #158). The side lists (`sides`) give the terminals on each face of the block's figure, and they are empty for a type that states none. Each entry lists the pins that it connects and the rail, point or part that it names. A row lists in `pinned` each pin that a `.pin()` puts on one of its `as` points, such as `K1:A2`, except the pins of a block.
- **Cables**, in the order of their declarations. Each has its two ends, its cores, and the location of its shield, if any.
- **Strips**, in the order of their declarations. Each has its location, its combs, and its terminals in strip order. A terminal has its marking, the part it belongs to, its bank if any, and the id of its point.

The order of the sheets and of the rows is the drawing itself. Cables, strips and `.pin()` entries follow their declarations. A point's id is its first Source pin. A point with none takes its first rail or supply output whose id no other rail or supply output has, then its first pin. A rail and a supply output with one name have two ids. Pins sort by device tag, with C2 before C10, and then by their place in the device's type (#202, #208). Nothing else depends on the order of declarations. `new_numbers(built)` and `new_terminals(built)` list the numbers and terminals that the lock does not have yet. `write_lock(built)` adds them to the lock. Every output reads the built project: tables (wire list, terminal plan, I/O list, BOM, the check report), marker print files, and SVG sheets (PDF and printing follow from SVG). ferrule writes no TagMap and no nickname file. It reads the CLICK nickname file that the PLC program exports, which pyrung reads and writes too (#211).

**Commands.**

```
ferrule check tumbler.py            # build and report; writes no file
ferrule check --concise tumbler.py  # one line per finding
ferrule check --json tumbler.py     # the findings as JSON
ferrule build tumbler.py            # build, add numbers and terminals to ferrule.lock, write the lists
ferrule build tumbler.py --nicknames tumbler.nicknames.csv   # also name each I/O point
```

Both commands record the file and run the whole build. The build reads only the recorded project, the lock and the nickname file that `--nicknames` names. Both then draw every page of the package and print the findings of the pages, such as a row too long for its page. Neither command writes a page.

They draw in the style preset that the project names (#173, #234):

```toml
# ferrule.toml, beside the drawing file
style = "iec"

# or in pyproject.toml
[tool.ferrule]
style = "iec"
```

`us` draws a ladder with ANSI symbols, and its circuits run across the page. `iec` draws IEC symbols, and its circuits run down the page (§5, #243).

The commands look in the drawing file's folder, then in each folder above it, and take the nearest folder that has a ferrule.toml, or a pyproject.toml with a `[tool.ferrule]` table. In one folder, ferrule.toml comes first. The search stops at the first folder that holds `.git` or `.hg`, after it looks there. Without one, it stops at the home folder. So a file above the project's repository is never read. With no preset, they draw in `us`, and the info `style-default` says so and says what to write. `draw_spares = false` beside `style` leaves out the spare conductors that have no note: the stubs of a field cable's spare cores, and a line such as "WH spare" under a sensor. It is true when the file does not set it. It hides no `note=`, no pin of a ZIPLink cable, and nothing about contacts, pins or PLC points (#236). Every other field of `Style` in `ferrule.style` works as a key too, except `pens` and `types`, which `line` and `text` set. These keys can change in any release (#261). Each mistake in the file is a finding at its key. The other keys still apply:

- `style-unknown`, an error: `style` names no preset, such as `style = "ansi"`. The hint lists the presets, and the pages draw in `us`.
- `config-value`, an error: a key has a value that it can't have, such as `draw_spares = "no"`. The hint lists the values, or says why the style refuses this one. The pages draw as if the file did not set the key.
- `config-key`, a warning: a key that ferrule does not have. The hint lists the keys that can stand there. The commands skip the key. A `[tool.ferrule]` header in ferrule.toml gets this warning too, and its hint says to write `style` at the top of the file, without the header.
- `config-unreadable`, an error: the file is not valid TOML, ferrule can't read it, or `tool.ferrule` is not a table. The pages draw in `us`.

`ferrule init` is to ask a few questions, preview each style in the terminal and write the preset (#173). It is not built, because its questions and its preview are not decided.

Each command prints the findings in one of three forms. The form changes only what is printed. The exit code stays the same.

- **Diagnostic**, the default. Each finding prints as §9 shows, with a blank line after it. A count such as `0 errors, 0 warnings, 1 info.` follows. The count always lists errors and warnings, and lists infos when there are some.
- **`--concise`.** Each finding prints on one line as `file:line:col: level[code]: message`, for CI logs and grep. The message is the problem line if the finding has one, and otherwise the label of its first frame. The count follows.

  ```
  tumbler.py:49:18: info[link-left-out]: 15 and 16 are not jumpered together
  ```
- **`--json`.** The command prints a JSON list of the findings and no count. Each finding has `code`, `level`, `problem`, `hint` and `frames`. Each frame has `file`, `line` and `col` (counted from 1, and 0 when the column is unknown), `lines` (the source lines, without their indentation), `caret` and `label`. `caret` is `[line, col, length]` within `lines`, counted from 0, or `null`. `ferrule build --json` prints the names of the files it writes on stderr.

`ferrule build` writes five lists (§5, step 5): `tumbler.wires.csv`, `tumbler.terminals.csv`, `tumbler.field.csv`, `tumbler.io.csv` and `tumbler.bom.csv`. It writes a file only when its text changes. It writes the lists even when the build finds an error. One mistake then does not hide the rest of the drawing (#174). It writes the lock only when the build finds no error. When the build finds an error, these things happen:

- The command exits with 1.
- The lock is neither created nor changed. The command prints `Did not write ferrule.lock. Fix the errors, and the next build adds the new numbers.`
- Each list starts with a row of one cell, before the header: `NOT CLEAN: the build found 2 errors. This output may be wrong.` When a file changes, the command prints `Wrote tumbler.wires.csv, marked not clean.`

Each file that `ferrule build` adds later, such as the sheets, is to carry the same note. An error that only drawing the pages finds, such as `row-not-drawn`, does not mark the lists. On a clean build, each list has no note and starts with its header. `ferrule build --out DIR` writes the lists to `DIR` instead of the drawing file's folder.

The exit code is 0 when there is no error, 1 when there is one, and 2 when the file does not exist. With `--strict`, a warning also gives 1. An info never does.

**The nickname file.** The PLC program owns the name of each I/O point (#211). CLICK Programming Software exports the names as a nickname file, and pyrung writes the same file with `TagMap.to_nickname_file`:

```
Address,Data Type,Nickname,Initial Value,Retentive,Address Comment
X001,BIT,"DoorClosed",0,No,"LS1, closed when the door is shut"
```

You give the file to the build with `ferrule build tumbler.py --nicknames tumbler.nicknames.csv`, or with `ferrule.build(project, nicknames="tumbler.nicknames.csv")`. Without it, the build reads no file and checks no name.

- The build reads the columns Address and Nickname, and no other. It reads cp1252, which CLICK writes, and UTF-8. A row with a blank Nickname names nothing.
- The build joins each nickname to the channel whose type states that address with `address=` (§5, Group). It reads both sides as CLICK addresses, so `X1` and `X001` join. An address that is not in CLICK's form joins nothing. The I/O list prints the nickname in its Name column (§5, step 5).
- `io-unnamed` warns about each wired channel whose address has no nickname. `nickname-unwired` warns about each nickname on the address of a channel that no row wires. A nickname on an address that no channel states is not checked (§9).
- When two channels state one address, the build joins it to neither and warns `address-twice`. A drawing with two CLICK CPUs gets this warning, because one nickname file names one program. Joining a file to one CPU is a later question (§12).
- A mistake in the file is a `nickname-file` warning with the file's line, never a stop. The build keeps the rows that it read.
- `examples/tumbler/tumbler.nicknames.csv` names Tumbler's wired points. Its names are stand-ins. The PDF prints no names for them.

**Extensions** are plain functions over the built project that add facts and findings under their own name: a shop rule like "PNP only", duct fill, a house BOM format. They never add connections. Renderers needn't know about them.

**The lock.** `ferrule.lock` (TOML, next to the project) holds assignments: wire numbers, terminal picks, chains and gauges set by hand, under `[numbers]`, `[terminals]`, `[chains]` and `[gauges]`. It holds no settings, no coordinates and no cores (decisions.md, "The lock and commands"). The lock holds no crossing route, because a row names its strip or cable (#85, #101). Whether a wire that leaves the panel without naming a strip or cable needs anything more is open (§12). Entries are keyed by pins (`"LS3:C"`), so they survive edits to the sheets. A key names a pin as the wire list prints it. If a block shows its pins under its host's tag, key them under that tag, such as `"M1:53"`. A key under the block's own tag then names no pin, and the build reports it as `lock-stale`.

```toml
[numbers]
"TS2:12" = "27"

[terminals]
"TB4 LS1:14 PLC1:X1" = "1"
"TB2:P LS1:13" = "3"

[chains]
"SS1:2" = ["R1:A1", "R2:A1", "R3:A1"]

[gauges]
"SV2:1" = "18 AWG"
```

The wire-number format is not in the lock. It comes from the drawing file's `Project(..., numbering=...)` (#73). Sheet-line numbering is not built yet. With it set, the build reports an error and derives no number. A point that a rail, a row or the lock names keeps its name. `[numbers]` holds the numbers that the build derived and the numbers that you set by hand. A number written in a row stays in the row and has no entry. Each entry is keyed by one pin on its point. For a derived number, that pin is the pin end of the point's first wire in source order.

- **Wire numbers.** A point is named by its rail if it has one, else by the number in its rows that comes first in the files, else by its lock entry. Each point that is still unnamed and has a wire gets the next number after the highest number in the rows and the lock, in source order. The build never fills a gap, so the number of a deleted row stays unused. If you write a number in a row on a point that the lock already numbers, the row's number names the point. The build reports a warning, and the lock's number stays unused. A point that mounting makes, such as C1 to its mounted OL1, has no wire and gets no number (#62).
- **Terminals.** `[terminals]` lists the terminals that the build picked. The entry of a separate terminal is keyed by the strip and everything the terminal is wired to. Another bare strip is written as its tag. The entry of a wire on a bank is keyed by the bank and the wire's other end. The wire list shows the pick as `TB4:1`. If the strip or the bank lists a marking for the terminal, the entry holds the marking, as in `"TB5 LS1:2 PLC1:X1" = "GND"` and `"TB7:N R1:A2" = "3"`. Several entries may hold a marking that repeats in a bank. The build accepts them until every terminal with that marking is full. The lock does not say which of those terminals each wire is on. A wire on a terminal that a row names has no entry, because the row says where it goes (#107).
- **Chains.** `[chains]` lists the chains that the build made from full screws (§2, #112, #177). Each entry is keyed by the full screw. Its value lists the screws that the chain runs through after it, in order, as the `chained` finding does. When the lock has an entry for a full screw, the build follows the entry, whatever the order of the rows. You can write an entry by hand to choose the order. The entry must name the far end of one wire from each group of the chain, followed by the screws that the wires run on to from it, screw to screw. A group is a device, with every screw that a row's own wire joins to it. The groups may come in any order. The build checks the entry's chain against the screws' limits, as it checks its own chains. An entry whose value is not a list of pins, or that lists a pin twice, is a `lock-value` error.
- **A locked chain stays, or a finding says otherwise.** The build cannot follow an entry when, for example, a device joins or leaves the chain, the entry's chain no longer fits the screws, the chain may share a screw with the chain of another full screw, or the screw has room for its wires. The build follows an entry only if every other full screw gets the same chain as without the entry. Then it chains the wires by the rows, as if the lock had no entry, and warns `lock-chain`. When the build made a chain, the hint shows the entry to write for it. Otherwise the hint says to delete the entry. The build never changes the entry. If an error leaves out the wires of a row, the build gives no `lock-chain` warning.
- **Gauges.** `[gauges]` holds the gauges that you set by hand. Each entry is keyed by one pin on its point, as a number is, and it sets the size of every wire on the point. The build checks each one against the protection of its point (§7, "Wire gauge"). It derives no gauge and writes none. So a `lock-value` error in `[gauges]` does not stop the build adding numbers, terminals and chains to the lock.
- **A locked terminal keeps its number, or a finding says otherwise.** There is one exception. If you leave a `lock-rewired` warning and later draw the old row again, the old row gets the number back. First, each terminal gets the entry with exactly its key. Then the build compares the entries and the terminals that are left. If an entry and a terminal have a device pin in common, and neither has one in common with any other that is left, the terminal keeps the number. An entry names a device pin only when nothing else in the drawing prints the pin's text, and the text is not part of a longer end in the entry. For example, a rail named `LS1:2` prints like the pin 2 of LS1. The build can't tell which of the two an entry with the text `LS1:2` meant, so that text pairs the entry with neither. In an entry with the text `Tank LS1:2`, the text `LS1:2` is part of the pin 2 of the device Tank LS1, so it names no pin of LS1 (#208). The build warns with `lock-rewired`. The warning shows the terminal's number and the entry to write in the lock. Any other entry that is left is `lock-stale`. That warning says that nothing in the drawing matches the entry. Its hint says that a changed row gets another terminal, and how to keep the number. If an error leaves out the wires of a row, the build leaves the lock alone and gives neither warning.
- **The build only adds.** It never moves an existing entry; new points get new entries. A grown point keeps its number; a split point keeps it on the side with the anchor pin.
- **Hand edits are allowed and checked.** A floor redline goes straight into the lock; a check fires if it contradicts the sheets. Deleting an entry, or `ferrule unlock <point>`, lets the build derive it again. The tool never edits the Python.
- **Locked is not issued.** Every `ferrule build` without errors writes the lock (#72). `ferrule issue "Rev B"` refuses while checks fail, stamps the revision in the title blocks and tags the commit. "As built" is just a revision. Comparing two revisions gives the revision clouds and which markers to reprint.

## 11. Relationship to pyrung, uniwire and WireViz

- **PLC racks:** each I/O card is its own device, and it names its CPU with `cpu=`, as an expansion module does (§4, #127): `PLC1 = C2_03CPU("PLC1", "PLC")`, then `X1 = C0_16ND3("X1", "Inputs 1", cpu=PLC1).pin("C1..C4", DC_0V)`, each a part class of `PlcModule`. This replaces the earlier plan of a `slots=[...]` list on the CPU. A card's commons and supply pins are pinned on the card. The I/O addresses, such as `PLC1.x[102]` and `PLC1.y[401]`, depend on the order of the cards in the rack. How a drawing states that order is still open. The plan is to load module knowledge from a catalog source: pyclickplc for CLICK, and others for other families. Until then, the example module `ferrule.hardware.automationdirect` holds part classes for the CLICK parts that the examples and tests use.
- **pyrung:** shares the condition algebra (`~`, `Or`, `And`) and the I/O objects (`x[1]`, `y[1]`). pyrung owns the names of the I/O points (Sam, 2026-12-16, #211). ferrule reads the nickname file that pyrung's TagMap writes, joins it to the channels by address and checks both ways: a wired point with no name, and a name on a point that no row wires (§10, The nickname file). Future: simulate the machine across both (door closes → X1 → logic → Y1 → relay → contactor → aux back on X5).
- **uniwire** ([uniwire.sh](https://uniwire.sh), format 2.0 / UEP-0001): the export is dropped for now (#194). The mapping stays as a note: ferrule would compile to it. Devices → nodes with ports, rows → `wires[]`, rails → `potentials[]`, wire numbers → marks; `sense` ↔ `signal_in`, pin functions Earth ↔ `earth` and Shield ↔ `shield`. Row order and layout hints don't survive, so ferrule renders from its own files. Terminal strips, locations and cables should adopt uniwire's fields. A US ladder view is a natural contribution back.
- **WireViz:** dropped for now (#194). Cables are drawn on the schematic.

## 12. Open questions

Open faults, and decided work that is not built, are GitHub issues. This section keeps the rulings that the code does not follow yet, the limits and the open questions. A pull request closes its issue with "Closes #N". Issues #196 to #212 hold the faults of the drawing and the work of #208 to #212. An item leaves this section only when an issue holds all of it.

- The language, questions for Sam:
  - How does a row pick a selector's contact by its label (#170)?
  - A row that names no strip or cable is a direct wire. Does a wire that leaves the panel that way need anything more?
- Terminal strips (#87, #232). These are not settled:
  - how `Project` writes the "never cut a bar" setting and the stocked bar sizes;
  - how the BOM joins a bank longer than its longest bar. Sam ruled on 2026-12-18 that two bars never join, and that a comb in the screw clamps spans the seam. This is not built yet (issue #212). The BOM still overlaps two bars on one terminal, and it does so only past the longest bar. With bars of 2, 3, 4 and 10 poles, it cuts a 10-pole bar for a bank of 5 or 6, where 3 + 3 or 4 + 3 would overlap and fit. It cuts a second 10-pole bar for a bank of 15, where 10 + 4 + 3 would fit. If bars overlap, "never cut a bar" would want that exact cover;
  - which order number a colored block has in the BOM. Sam ruled on 2026-12-18 that the BOM counts pieces by part and color, not packs. The sheet lists a red KN-T12 only as a pack of 100, KN-T12RED-100, and a gray one under the model KN-T12 too. So the BOM lists KN-T12RED-100 with the number of blocks beside it;
  - how a strip has plain blocks to the left of multi-level blocks. Each level counts its positions from 1, so the plain blocks have to come after them (#238);
  - which part number a terminal with no part class is. Until it has one, the BOM gives it a line with an empty part (#204).
- Terminal strips, not built yet. Rows can land on a terminal or bank, and start from one that they name. The build picks the terminals that the rows do not name. These parts of sections 2 and 6 are missing:
  - The built project lists the terminals that the build picked, and no others.
  - A wire from a bank to a bare strip is keyed by the strip's number, such as `TB2:P TB4:3`. If you change the number of the strip's terminal in the lock, the bank's entry is stale.
  - If you add a comb beside a bank that is full, the locked wires no longer fit, and the build reports `lock-terminal`.
  - If you make a bank larger, the counted terminals after it are renumbered. The numbers in the lock stay the same. If a number is then in another bank, the build reports `lock-terminal`, unless the two banks are joined. Then the wire moves to the other bank without a finding.
  - A wire from a bank to a bare strip that found no free terminal has no terminal number on the bank.
  - No check compares a terminal's current with the amps of its part, and no fuse or disconnect terminal has two sides (#232).
  - A bare strip whose `Terminals` have different parts still lets the build pick among them. Section 2 says that you name the terminal there.
  - A bond to earth through a bank or a core, such as `PWS1.pin("-", TB1.PE)`, does not work. Neither does a bond through a screw that one of them feeds. Write `PWS1.pin("-", PE)`.
  - A bare strip cannot stand in parentheses. Name the terminals.
  - Some rows that bring one circuit get a false `rows-joined`. For example, two fuses land on a bank each and meet at a coil, and both banks then feed a third bank.
- Terminal strips, questions for Sam:
  - May a row from each of two supplies' minus outputs land on one bank? It is a `rows-joined` error today. Pin the second supply to the bank with `PWS2.pin("-", TB2.N)` instead.
  - May two contactors, such as forward and reverse, meet on the motor terminals? That is an error, although #90 allows it at other parts.
  - How does a drawing show the bond from neutral to earth on a strip?
  - May strips in two locations have the same tag?
  - Which wire should a terminal's number follow when a row changes? The build does not choose. Two rows that swap their switches both get new terminals, with two warnings.
  - In what order should the build pick? It picks left to right, in source order, and it fills a bank's terminal before it uses the next one.
  - Should the terminal of a deleted row stay taken? It stays taken, with a warning, until you delete the entry.
  - Is the form of the lock's entries right? `"TB4 LS1:14 PLC1:X1" = "1"`, and `"TB2:P LS1:13" = "3"` for a bank.
  - Should a bare `feed(TB4)` be allowed? It is an error.
  - Two rows from one bank through the same two bare strips must name their terminals. Should the build pick them instead?
  - What should happen to the bank's end of a wire when a redline moves the strip's terminal? Its entry is stale, because the entry names the strip's number.
- Cable cores (#101), not built yet:
  - A shield is not a core, and no wire ends on one.
  - A core that no row names has no finding, and needs no `.spare()`.
  - The wire list does not show the colour of a core, except where the colour is its marking.
  - A cordset, or any cable between two ports, has no cores that a row can name.
  - The build does not derive cores, and the lock does not hold them.
  - A cable has no gauge.
  - Two contactors that reverse a motor cannot both land on its cable, as in `feed(CBL2[1, 2, 3])` and `feed(CBL2[3, 2, 1])`. It is a `rows-joined` error (#93). End both rows on the overload with `feed(OL1.poles)`, and run the cable from there.
  - Nothing checks that the devices on a core are at the locations in `ends=`.
- Pre-made cables on a page (#235), questions for Sam. The builder chose each of these, and Sam has not ruled on them:
  - The card's pins of a ZIPLink cable's free pins join the card's box when it ends on the track above them, so the box lists every pin of the card. A pin of the cable that the card leaves free, such as P1-11, keeps a line of the box with no pin.
  - A pin of the card that rows of two sheets name, such as the shared common V1, has its core on both sheets, because the wire to it runs on both. Every other pin of the cable stands once in the package.
  - A `show=` can place the figure of a card that no row names. The page then draws the card alone, its ZIPLink cable and module stand on no page, and no finding says so. Is the figure enough?
  - The line of a cordset's spare leads, such as "WH spare" or "WH cut", stands under the sensor's description. The page prints no tag of a cordset, and its tag and its part are in the parts list and the wire list. Should the page print the tag, such as beside the chevrons?
  - A device's parts stand right of the deepest cores of any of its pins, so the parts of a block device on rows that follow each other stand in one column (#190). A row with no cores then has a longer line in front of the part.
- Shared minus (#97), limits:
  - A supply whose minus is tied with a `.pin()` has two limits. A row may not start from that minus, as in `power(PWS2.neg)`. A `.pin()` may not give it a name, as in `R3.pin(Return, PWS2.neg("0vdc"))`. Either one makes the tie a `pin-two-points` error. Use the other supply's name. `ret=` is not affected.
  - A supply with its plus and its minus both bonded to earth gets only notes. Both can be bonds, as in `PWS1.pin("-", PE).pin("+", PE)`, or the minus can be shared with one that is bonded.
- Wires on a screw (#108), questions for Sam:
  - The leads of a sensor, such as BN and BU, count like screws. Should they?
  - Wires that the wire list starts at a supply's name, such as `24vdc`, do not count on the supply's screw. Should they?
- Separators and end covers are decided and not built. The build records only the end stops (#238). Shop defaults add this hardware, and a drawing writes only the exceptions. A separator stands between groups at different voltages, and between a bus bank and plain feed-through terminals. They are on the parts list and the strip drawing, with no number. Where the defaults live, in `ferrule.toml` or on the part class, is not decided (Sam, 2026-12-18, #253, issue #212).
- Ideas that Sam has not ruled on:
  - Findings drawn on the page as numbered boxes.
  - Mechanical links, such as a gang bar between two switches, drawn as a dashed line.
  - A switch's position at rest, such as `home=`, for the engine that runs a drawing.
  - A picked terminal that prefers the wire's number, so that a wire keeps its terminal when rows move.
  - A sequence of operation, written from the drawing.
- Classes or templates for repeated machines (`Washer[2].DrainClosed`, like pyrung's `@udt(count=4)`): wait for a real multi-machine package. Open: tag patterns that don't follow `{n}`, and whether sheets loop.
- A drawing with two CLICK CPUs: how does a nickname file say which CPU's program it names, such as `--nicknames PLC1=plc1.csv`? Today both CPUs state X001, and the build joins neither (#211).
- Shop standard for safety inputs: from the controller's test outputs, or plain 24 V?
- Adopt UEP-0001's fields for terminal strips, locations and cables.
- A motor protector above a single-phase starter. The overload's jumper always lands on `top:5L3`. With a motor protector above the contactor in a single-phase starter, the protector's pole 3 is left out of the loop, and the build reports it as `unconnected-pin`. Should the jumper follow the line to the top of the stack?
- Draws, ratings and voltages (§4, #114). These parts are not built or are open:
  - The RS4N-DE relay module has no `Group`. The RS4N-DE section of its spec sheet gives no coil figure. Sam ruled on 2026-12-04 that each coil draws the 200 mW that the RB105-DE section gives, because that section names the RB105-DE as the module's replacement relay. The figure leaves out the current of the module's indicator LED, which `RS4N_DE` doesn't state yet. Sam ruled on 2026-12-04 that each coil is a 24 VDC coil, from the same section. A coil drawn on any other voltage is `volts-mismatch` (#129). The module holds four `RB105_DE` relays, and that class states the 24 VDC and the 200 mW (#220).
  - An output wired straight to the other rail, with no load between them, is a short when the output closes. The build reports nothing for it. The capacity walk never enters a rail's point, so the output carries 0 A. Should a check report an output with no load before the other rail?
  - The current of a sinking output is not counted. The walk goes downstream from the output, and the CLICK in the data is sourcing. A load whose Return pin is on the output's point, or on a point downstream of it, is listed as "SV2.coil: only its Return is on this point". A load that sits upstream of the output behind a contact is neither counted nor listed. Should the walk go upstream from a sinking output, and how would its type say that it sinks?
  - Which types take which keywords is a first list, for Sam to check. `Contactor` takes `watts=`, `va=` or `ma=` for its coil, and `volts=` (#137). It takes `hp=` for the rating of its main poles, and `Overload` takes `amps=` for its range (#138). A rating can also come from `rating=` in a subclass. No part class states a horsepower rating yet. `ControlRelay` takes `volts=` and `tolerance=` for its coil. When the declaration writes no `volts=`, the part class can state it, as `RB105_DE` does.
  - A coil's inrush can't be written with `va=`, which takes one number. Only `draw=VA(sealed=..., inrush=...)` in a type gives it, and the transformer check reads only the sealed draw. If C1 and C2 are WEG CWB18 or CWB25 contactors, as Tumbler's stand-in assumes, each coil pulls in at 75 VA on the 50 VA T1. Sam says Tumbler turns on only one contactor at a time, so an inrush check would count the loads that can pull in together, not every load. Whether to check inrush, and how a drawing states it, is open.
  - R3's valve output has no voltage. Its type would need to say that the output carries the voltage of its call input. Until then, T1's total lists SV1 as not counted.
  - The `reference-supply` check (#125) does not judge polarity. A sourcing module has V1 on + and C0 on 0 V. A sinking module has V1 on 0 V and C0 on +, and that is correct for it. So the build does not report a sourcing CLICK wired the other way round. Later, a type may state which pin of a `Reference` part is +. The check could then report a sourcing module wired backwards, and leave a sinking one alone. This is not built.
  - The `reference-supply` check reports nothing when V1 is on a plain rail, on a line of a DC `Rail.supply()`, or on a supply with no stated voltage. The build can't tell a voltage between such a line and another point (§4), so the check would report every drawing, right or wrong.
  - The build keeps each load's current at its nameplate value when the supply's voltage swings. There are no load kinds for this, and none are planned (#123). Sam ruled on 2026-12-04 that the 1.25 margin leaves room for the swing.
  - A supply's rating comes from a keyword, such as `amps=` or `va=`, on the declaration or as a value of the part class. `PSR_24_120_3` states `amps = 5` and `volts_out = "24vdc"`, and `PH50MLI` states `va = 50`. Tumbler writes the same values on its declarations, so the build gives no `rating-differs`.
  - A supply output pair with no stated voltage gets no total, because the build traces loads to a pair through its voltage. A rating on such a pair is a `rating-value` error, so the rating is never dropped silently.
- Protection and wire gauge (§7). These are built in the narrowest form that the docs support, and they are open for Sam:
  - A type marks a protective part with `protects=True` on a Through part. Only `Breaker` and `Fuse` do. Should an overload's heaters or a motor protector be protective too, once the motor rules are built?
  - A part protects the points that the capacity walk reaches before the next protective part. Should a point that two parts reach be checked against each of them, as now, or only against the nearer one?
  - A part with no stated rating is not checked, and its points need no gauge. Should the build warn about a protected point whose protection states no rating?
  - The lock's `[gauges]` is the only place that sets a gauge, and the build writes none. Should the build write the gauge that the protection needs, so that a later, larger fuse makes the locked gauge fail?
  - A gauge is keyed by a pin and applies to every wire on its point. Should a wire be able to have a gauge of its own?
  - Only 18 AWG to 10 AWG copper are checked against their protection, under 240.4(D). Wire larger than 10 AWG needs the temperature column of Table 310.16, and the build has no rule for choosing it. Wire smaller than 18 AWG on PLC I/O (12.6.4) would be checked against the load's current under Table 12.5.1, and the column is open there too.
  - The build can't tell a power circuit from a control circuit or from electronic I/O. So the only NFPA 79 §12.6 floor that it checks is 18 AWG, the floor of control wire in an enclosure. It does not check the 14 AWG floor of power wire, or the limits of 12.6.1.1 and 12.6.1.2 on 16 AWG and 18 AWG power wire.
  - "Next standard size" is Table 240.6(A). Should it be the stocked family of miniature breakers and fuses instead?
  - A row deleted from `standard_ratings` is not a `data-file` error. Delete the 15 A row, and a minimum of 11 A gets a rating of 20 A with no finding. The rules would need to list the whole series of 240.6(A) in code to catch it, so they don't.
  - Columns B and C of Table 430.72(B)(2), and Table 450.5(B), are entered, and no check reads them yet.
- Protection and wire gauge, ruled by Sam on 2026-12-05:
  - The checks assume copper wire. The aluminum and copper-clad aluminum rows stay in `nec.toml` as data, and no check reads them.
  - A locked gauge thinner than 18 AWG is a `thin-gauge` warning, whatever protects the point. The build can't tell an electronic I/O circuit, whose wire may be thinner.
  - A locked gauge that the build can't check against its protection for another reason, such as one thicker than 10 AWG, is a `gauge-unchecked` note that names the wire.
- Motors (§7, #138). Sam ruled on 2026-12-05 that an overload's range is a tuple, `amps=(2.5, 4)`. The orchestrator of the build that added the motor checks chose these defaults. Sam has not ruled on them, and he may change any of them:
  - `hp=` on a `Contactor` states no voltage, and the check reads it at the motor's voltage. A drawing can't state a rating at a voltage, or several ratings, except through `rating=HP(..., volts=...)` in a subclass.
  - The build reads a motor's phases from the wiring: three lines on three of its points make it three-phase. No type states it. A single-phase motor on a three-pole starter with `single_phase=True` is fed on two points, so the wiring reads it as single-phase.
  - When a motor states no voltage, the FLC column comes from the voltage across the motor.
  - `Motor` takes no keyword for the service factor or the temperature rise. A setting from 115 % to 125 % is a warning.
  - A motor that states no `hp=` gets the percent check of 430.32(A)(1) as if it were over 1 hp.
  - A contactor that switches several motors is checked against the sum of their `hp=`.
  - An overload that protects more than one motor is not checked.
  - Table 430.247, for DC motors, is entered, and no check reads it. A DC motor's `flc` is an `Unusable`.
- Motors, still open:
  - A horsepower rating states no number of phases. A contactor rated 5 hp at 230 V on three phases may be rated less on one phase. The check reads the rating as if it applied to either, so a three-phase rating passes a single-phase motor in the same column. Should `HP` state its phases, or should a drawing state several ratings?
  - 430.32(C), for an overload that is not enough to start the motor, is not entered.
- A part class that sets a type's variant. With it, a part class for the CWB9-11-30D02 would imply the built-in aux without `aux="NO"`. Nothing is built. Sam agreed to these rules:
  1. The part class states only what the maker's sheet states.
  2. The drawing may still write the option. A disagreement between the two is a finding.
  3. A generic type with no part number states no variant.

  Ratings are settled. A part class states its part's ratings, and a drawing value that differs is the warning `rating-differs` (§5, "Part classes", #210). These parts are still open:
  - whether a class value of an option, such as `aux = "NO"`, sets the variant, or whether the part class restates the parts;
  - which finding reports a drawing that disagrees with the variant.
- A part that a row feeds and no `power()` starts from can have an `unconnected-pin` finding beside `not-started`. This happens when two poles in series share a pin, as with `Through("1", "2")` and `Through("2", "3")`: pin 3 has the second finding. No catalog type has this shape. Should `not-started` cover pin 3 too? A load pin that a `Joins` or a jumper ties to a spare pin needs no answer, because `not-started` covers the spare pin (#200).
- A part whose own jumper bridges its pole, as with `Through("1", "2")` and `Jumper("1", "2")`, can lead to a false `rows-joined` finding farther along. The `bypassed` finding on the bridged part is correct. No catalog type has this shape.
- The `contactors-both-on` warning (#90). These cases are open:
  - Two contactors that bring the same lines in the same order still warn, although no phases meet when both are on.
  - A contactor whose type marks no Load part as its default cannot clear the warning.
  - A pair that feeds two overloads in parallel (C1 and C2 both feed OL1 and OL2) is an error.
  - A bypass pair, where both contactors may be on by design, still warns.
  - Two contactors that meet only past another part do not warn. An example is C1 with OL1 and C2 with OL2, when both end on MTR1. Another is a pair where only one contactor has an overload. The check compares only the points on the contactors' own load sides. A later check that follows series and parallel paths could catch these too.
- A finding about an `And` or `Or` that several rows use points at the line where it is written. Should it point at the rows that use it?
- A derived number is keyed by one pin, the anchor. If you delete that pin from the sheets, the rest of its point gets a new number, because no lock entry names any other pin of the point. Should the build move the number to another pin of the point instead?
- Drawing, after the milestone 6 plan (§5, #128). The calls are the outside reviewer's, except where an item says otherwise.
  - **Ruled.** The sheet of a device drawn as a block. Sam ruled on 2026-12-04 for "First use (Recommended)": the block goes on the first sheet, in source order, whose rows use any of its parts or pins, with no new syntax (#130). `show=` on a sheet places a block over the rows, and a used block that neither places gets a `block-sheet` warning (#134).
  - **Ruled, and tabled on 2026-12-18 (#258).** The live view (#136). Sam agreed on 2026-12-05 to the package's SVG in a browser, served by the standard library on 127.0.0.1. State reaches the page as Server-Sent Events, and clicks go back as POST requests. The view is for clicking: pressing a pushbutton, turning a selector switch, forcing an input. A Python object, the live session, stores each part's state and decides what each click does. The page only draws and sends clicks, so a VS Code webview beside pyrung's debugger, or a Tk view, could use the same session later.
  - **Should build.**
    - A selector's position chart, from its type's cam chart (#170).
    - Ratings at a symbol other than those of fuses, breakers and overloads.
    - Future or by-others devices, drawn but not supplied and left off the BOM.
    - A cable list, for jobs with many field cables.
    - A nameplate and legend-plate engraving list. The reviewer marked this one as a guess.
  - **Needs a ruling.** Each item touches a decision or needs a rule before it is built.
    - A symbol of a project's own (#139). A project could register a Python function under a `symbol=` name, or load a simple drawn SVG file as a symbol later. Sam asked on 2026-12-05 for this to stay open. The symbols are to be built from a small shared kit of pieces, such as a contact's plates, a coil's circle and a dashed link between poles. That kit stays internal until projects can register symbols, and then it becomes the public API.
    - Where a `.pin()` is drawn when its device is not a block and its point has no `as` name, such as `HMI1.pin(Earth, PE)` or a pin on a rail. §5 covers a 3-wire sensor's return, and the earth pin of a motor (#150).
    - Moving the company fields of the title block out of the drawing file. The reviewer's call: a user-level file outside the public repo. It would amend #73.
    - A naming rule for a tag on each channel of a module, such as R5 to R8 on one RS4N-DE (step 6), and for a label on one contact. The reviewer's call: should.
  - **Punt.**
    - The comment column on the left of the `us` sheets, and the `/6.3` form of `iec` references for vertical layouts (#180).
    - Numbered note flags on a device or row. The general-notes sheet is step 6.
    - The side of a strip that each wire lands on, because the strip table carries the same facts.
    - Terminal diagrams with cable bars, and cable length.
    - The location in the title block.
    - Two tags for one device.
    - Row descriptions stay right of the row.
    - More than one display mode for wire colour, and a wire-number template language beyond the two formats of #67.
    - Splitting one block across sheets, and per-sheet revision and author data.
  - **Out.**
    - Panel layouts and DIN-rail pictorials (§1). A layout tool would read the BOM and the terminal list.
    - Connector face views, DIP switch charts and point-to-point drawings. IEC symbols and vertical current paths are drawing style settings under #159, not out of scope. The IEC symbol set is built (`Style.symbol_set = "iec"`, [symbols.md](symbols.md)), and the `iec` preset draws with it (#183). The `iec` preset draws vertical current paths (§5, #243).
