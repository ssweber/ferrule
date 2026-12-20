# Decisions

What is decided now, by topic. Each entry cites the numbered entries of [decisions-history.md](decisions-history.md) that it comes from, where it has one. The history says what each entry rejected and why. A decision about the layout from before the grid (#189) holds only where this file or [grid.md](grid.md) restates it. "Not built" at the end lists what is decided and not yet in the code. The open questions are in design.md §12.

A tag ends the first line of each entry in T1 to T16:
- [dsl]: the language.
- [engine]: holds for every style.
- [style] or [style: name]: a drawing choice. The word after the colon names the setting of a style preset that holds the choice, or will hold it. `direction`, `foot`, `border`, `symbol_set` and `labels` are settings today. The presets `us` and `iec` differ in each of them (#180, #183, #243, #247).
- [process]: how we work.

## T1 Principles and scope

- A drawing is a Python file of `with` blocks that reads like the drawing (#1, #2). [dsl]
- Every pin is connected by a row or a declaration. The build never guesses one (#15). [engine]
- Running the file only records. The build resolves everything from the complete set (#56, #75). [engine]
- The order of rows, sheets and declarations never changes which pins share a point, or which findings the build reports (#201, #202). AGENTS.md, "Two passes", lists the things that the order can change, and how the build sorts devices, strips, cables and rails. [engine]
- A mistake is a finding with its `file:line` and a hint (#50). Only a Python error stops the run (#163). [engine]
- When the recorder can't tell what a statement means, it reports the statement and leaves it out (#230). [engine]
  - An unknown part, pin, screw label, terminal or core gives the drawing a stand-in. A row, `power()`, `ret=`, `.pin()`, `.spare()`, `.mount()`, `show=` or `ends=` that holds it records nothing. So does a declaration that takes it as a value, such as `leads=R1.nope`.
  - A device or strip outside a Location block, or with an option value that its type does not allow, is left out with every statement that names it. So is a transformer whose voltage fits no tap.
  - A `wire` outside a `power` records nothing, and neither does its body.
  - A bank name that Python cannot use is an error. The recorder records the bank under that name, so a row can name its terminals by number.
  - No check reports on its own what a left-out statement names: its pins, its devices and its named points. All the pins of a device whose name the recorder could not read are hidden too. The build counts those pins as connected and fed until the finding is fixed. So each name that the recorder can't read gives one finding and no other.
  - `hasattr()` on a device or a strip reads the name, so a name that it does not have is `unknown-part`.
- No check names a maker's part. [engine]
- Panel layout and routing are out of scope (#32). [process]

## T2 DSL words and grammar

- The language has fourteen words (#216). A new word needs Sam's agreement, a rule in design §3 and a history entry (#13). [dsl]
  - blocks: `Sheet`, `power`, `wire`, `as`;
  - ends: `load`, `sense`, `feed`;
  - pin verbs: `.pin()`, `.spare()`;
  - the device verb: `.mount()`;
  - from pyrung: `~`, `Or`, `And`, `comment`.
- `power()` starts a circuit, and never starts mid-row (#4, #100). A row is `with wire(...)`, and it lists the parts that current passes through, in order (#2, #3). It ends with `load()` on a consumer, `sense()` on an input, or `feed()` on a line side (#10, #39, #85). [dsl]

  ```python
  with power(DC_24V, ret=DC_0V):
      with wire(PLC.y[1]):                        load(PUMP_RELAY)
      with wire(PUMP_RELAY, ~PUMP_OVERLOAD.trip): load(PUMP_STARTER)
  ```
- `as NAME` names a point, and a later `power(NAME)` continues from it (#5). [dsl]
- A nested `power()` taps the block around it when each line that it starts from is on a point that a block around it, or a row in one, carries. One that taps nothing is the warning `not-tapped` (Sam, #239). The build gives this warning only when the build has no error. [dsl]
- In a header, `Or` is contacts in parallel and `And` is contacts in series (#34). [dsl]
- A device's plain name is its NO side, and `~` is its NC contact (#36, #161). [dsl]
- Part names come from the labels printed on the device (#170). [dsl]
- An odd return is logic in the pin: `.pin("X2", And(~K1, DC_0V))` (#166, #175). [dsl]
- `.pin()` connects pins that no row reaches. `.spare()` marks pins that are open on purpose (#38, #49, #236). [dsl]
  - It marks terminals on a strip (#110) and cores on a cable (#236).
  - `note=` says what to do with a spare conductor, such as `W4.spare("RD", "WH", note="cut")`. It is free text that ferrule prints and never interprets. Only a core of a cable, and a lead of a cordset or a pigtail, take one. The page prints the conductors first: "RD, WH cut" (#236).
  - A part, pin or face called `spare` is the error `part-name` (#236).
- `.pin()` and `.spare()` read a range of labels, such as `"1..4"`, and a range of indexed parts, such as `"ch[1..4]"`. A range counts up, includes both ends, and names only what the device has (#222). [dsl]
- A row names a screw, never a pyrung tag (#43). [dsl]

## T3 Sheets, Project and locations

- A sheet is layout only (#8). [dsl]
- Sheet 1 is the cover. A sheet's `number=` anchors the sheets after it, and a sheet without one takes the number after the sheet before it (#131, #133). [engine]
- `show=` places a block device. A block device that no `show=` lists goes on the first sheet that uses it (#130, #134). [dsl]
- The numbering format is set in `Project(...)` (#67, #73). [dsl]
- The title-block data is set in `Project(...)` as text: `customer`, `job`, `drawing`, `drawn_by`, `date` and `checked_by` (#73, #234). The title band prints a cell for each keyword that the project states, between the sheet's title and the sheet number. A text wider than its cell is a `title-crowded` warning. [dsl]
- The style preset is set by `style = "us"` in a ferrule.toml, or under `[tool.ferrule]` in a pyproject.toml. ferrule reads the nearest ferrule.toml, or pyproject.toml with a `[tool.ferrule]` table, in the drawing file's folder or a folder above it. The search stops at the root of the repository, the first folder with `.git` or `.hg`, or else at the home folder. With no preset, the pages draw in `us`, and the info `style-default` says so (#173, #234). [engine]
- `draw_spares = false` beside `style` leaves out the spare conductors that have no note. It defaults to true. It hides no note, no ZIPLink pin, and nothing about contacts, pins or PLC points (#236). [engine]
- Every field of `ferrule.style.Style`, and of each dataclass that it holds, can be set from the file, through one helper that walks the fields (Sam, #261). Only `pens` and `types` can't, because `line` and `text` set them. Each number of the file has one range. The docs list only the public keys, `style` and `draw_spares`. Any other key can change in any release. [engine]
  - A table has the name of the field that holds its dataclass, such as `[border]` or `[text.pin]`. `"none"` stands for `None`.
  - The preset comes first, then the file, then the sizes that `looked()` works out. A size that the file sets too has the file's value.
  - An unknown key is the warning `config-key`. A value that the field can't have, or that the style refuses, is the error `config-value`. The other keys still apply, and the pages still draw.
- The lock holds no setting (#73). [engine]
- Every device and strip is declared inside a Location block, and a cable outside one (#40). [dsl]
- A rail declared inside a Location block has that location. A rail outside every block has none, and that is not a finding (#205). [dsl]

## T4 Devices, parts and pins

- Each part of a device has one of eight roles (#19, #20, #65, #93, #125). [engine]
- A device's bare name means the part that its type marks as the default (#70, #81). [dsl]
- A contact set that no row uses needs nothing written, on a device that has something hooked up. It makes no pin of another part a spare. A device with nothing hooked up is reported, mounted or not. Once one pin of a contact set is wired, its other pins need a connection or a `.spare()`. A coil, a supply pin and a PLC point always need one of the two (#52, #236). [engine]
- A device type states its own rules (#55, #77). A switching type lists in `moves` which part moves which (#165). [engine]
- A type is built by composing small primitives: parts, contact blocks and operators. It takes no keyword argument for each variant. The depth is 1 or 2 and never over 3 (Sam, #251). For example, a part class derives from a generic type, which composes the primitives. [dsl]
- A current sensor is a `Window` part that you list in the `wire()` header, such as `with wire(CB3("T1"), CT1): load(M1)`. It adds no word. The wire passes through it with one number and lands on no screw, and the window joins nothing. The page draws it as the CT loop. One part serves a current transformer, a ground-fault transformer, a current switch and a Hall-effect sensor (Sam, #252). [dsl]
  - A window that nothing passes through is an unconnected finding. A window that a `ret=` or a jumper passes is an error. Later, the load current is checked against the range of the transformer (#252). [engine]
- A part you can buy is a subclass of its device type. The class states `part`, `maker` and `catalog`, and the drawing declares that class (#209). [dsl]

  ```python
  class PSR_24_120_3(PowerSupply):
      part = "PSR-24-120-3"
      maker = "AutomationDirect"
      catalog = "PSR Series DC switching power supply, 3-phase input, 24 VDC @ 5A/120W"
      volts_out = "24vdc"  # tPWR-130
      amps = 5
  ```
- A part class states its ratings in two places: on its parts, such as `draw=` on a `Load` or `per_point=` on a `Group`, and as class values, such as `volts = "24vdc"` (#210). [dsl]
- A part class fixes or narrows an option of its type with a keyword on its class line, such as `class QO120(Breaker, poles=1)` (Sam, #223). [dsl]
  - One value fixes it, such as `switching="PNP"`, and the declaration writes nothing.
  - A tuple narrows it, such as `contacts=("NO", "NC")`, and the declaration picks one.
  - A plain attribute or an annotation in the body that restates an inherited option raises `TypeError`. A value that the type takes as a keyword, such as `volts`, stays in the body.
  - A value that the part doesn't allow is `option-value`. So is an option that the declaration must pick and leaves out, such as a `Breaker`'s `poles`.
  - A type marks a plain option that each declaration must give with the default `REQUIRED`, such as `connector: Connector = REQUIRED` on `Cordset`. `REQUIRED` is typed `Any`, so a type checker accepts it with no ignore (#224).
  - A keyword that is no option, and a list or a set as its value, raise `TypeError`. A subclass that names its own `part` may allow a value that its parent does not.
  - `BuiltDevice.settings` holds each option that the class leaves open. No sheet prints it yet.
- Sensors take one generic type for each electrical shape: `Sensor` (3- or 4-wire DC), `Sensor2W`, `LoopTransmitter`, `Transmitter`, `Thermocouple` and `Rtd` (#223). [dsl]
  - A powered sensor's power is a Load from BN to BU. Each output is a `Contact` from BN, or from BU when `switching="NPN"`, to BK or WH. The lead colours are those of EN 60947-5-2.
  - An NC output is `Contact(nc=...)`, so a row writes `~PX1`. `contacts=` is "NO", "NC", "NO NC", "NO NO" or "NC NC".
  - The transmitters and `Rtd` have their pins and power. `LoopTransmitter` puts out 4..20 mA unless the declaration says otherwise, and `Transmitter` states no signal until the drawing or the part class gives one (Sam, #225).
  - A sensor's output is a transistor. Rows from two sensor outputs that meet at a terminal are `rows-joined`, as rows from two PLC outputs are (Sam, #224). OR the sensors in the PLC program, with pyrung's `Or`. Contacts in parallel stay allowed (Sam, #224).
  - Rows from one sensor output and from switch contacts that meet stay the warning `paths-meet` (#224).
- A quick-disconnect sensor names its connector with `connector=`, such as `class CylSwitch(Sensor, connector=M8_3)`. A sensor with no connector has a pigtail (Sam, #224). [dsl]
- An analog input and an analog output each state their signal with `signal=`, an argument of `Input`, `Source` and `Through` like `rating=` (Sam, #225). The text is a range and a unit, such as `"4..20ma"` or `"0..10vdc"`, and the recorder parses it once into a `Signal` (Sam, #225). [dsl]
  - The units are mA and VDC. A range may run below zero, such as `"-10..10vdc"`. `"0..10v"` and one value, such as `"20ma"`, are refused (#225).
  - A part class narrows the signal on its class line, such as `class PT(Transmitter, signal=("4..20ma", "0..10vdc"))` (Sam, #225). The declaration's text must be one of the allowed texts as written, and each text on the class line must read (#225).
  - A signal that does not read is the error `rating-value`, and the build keeps it as a value that it can't read (#225).
  - A signal from the type's default or from a class line that fixes it cites that class, not the declaration. It stands in only for a part that states no signal of its own (#225).
  - The sheet does not print the setting yet. Printing it on a part that lets you choose comes later (#225).
- A subclass of a part class follows these rules (#209, #210). [dsl]
  - If it sets its own `part`, it inherits `maker` and no ratings. It states its own `catalog`, or has none.
  - If it keeps the part number, it keeps the ratings. A class value that it states, such as `volts = ...`, raises `TypeError`. A rating that it writes on one of its parts is the warning `part-twice` (T13).
- An agent that selects parts reads the user's module of part classes and writes a part class into the declaration. A part never bought before is a new class (#24, #210). [process]
- ferrule ships no shop's parts. `ferrule.hardware.automationdirect` is an example of a user's module of parts (#209). [process]
- The generic types use standard markings (#213 to #215). Some labels are marked unconfirmed, because no source in the repo shows them yet: those of `Breaker`, `Fuse`, `HMI` and `Thermocouple`, the motor's PE, the single-phase input, and the transformer's windings. [dsl]

  | Type | Markings |
  | --- | --- |
  | Switches and relays | EN 50005, such as 13-14 for the first NO contact |
  | `Breaker` | Poles 1-2, 3-4 and 5-6 |
  | `Fuse` | 1-2 |
  | `Overload`, `Contactor` | 1L1 to 6T3 |
  | `Motor` | Leads T1, T2 and T3, and PE for the protective earth |
  | Supply input | L and N, or L1, L2 and L3 with `phases=3` |
  | `Transformer` | H1-H2 and X1-X2, one AC voltage on each winding |
- A pushbutton has a generic form for quick drawings and a form with stacked contact blocks for real parts (Sam, #226). [dsl]

  ```python
  PB1 = Pushbutton("PB1", "Start", contacts="NO")
  ES1 = EStop("ES1", "E-stop", contacts="NC NC")
  PB2 = Pushbutton("PB2", "Jog").mount([ECX1040(), ECX1030()])   # a stack, front to back
  PB3 = Pushbutton("PB3", "Reset", contacts="NO", color="green", lamp=True)
  ```

  - `EStop` is its own type, drawn with the mushroom (Sam, #226). Its default is one NC contact, which it has only while no block is mounted on it (#226).
  - `contacts=` lists one or two contacts in physical order. A button with more takes blocks (#226).
  - The contacts that `contacts=` writes, on the declaration or on a class line, always count, and the blocks number on after them (#226).
  - A button's contacts are always indexed: `ES1.contact[1]` names the first contact whether the type, the declaration or a block brings it. A family that a host declares with `Each` keeps its index when one block is its only member (#226).
  - Each contact is marked by its position and its function, from AutomationDirect's selection guide, which cites EN 50013. A first NO contact is 13-14, and an NC contact in the second place is 21-22. A `ContactBlock` marks 3-4 or 1-2, and the build prints its position on the operator in front (#226).
  - `lamp=True` adds the part `lamp` on X1-X2, which a row loads with `load(PB3.lamp)` (Sam, #226). It draws the lamp symbol. The ANSI pilot-light look is picked and not built (Sam, #226, #255).
  - A button with no contacts and no blocks is the warning `no-contacts` (#226).
  - ferrule ships the blocks `ECX1030` (NC) and `ECX1040` (NO), and the illuminated mushrooms GCX3221 and GCX3226, from AutomationDirect's GCX sheet. Each mushroom writes `contacts="NC"` for the block in its box. The momentary GCX3221 is a `Pushbutton` that draws the symbol `mushroom`, and the latching GCX3226 is an `EStop`. A GCX stack deeper than the sheet's three blocks is the warning `stack-depth` (#226).
  - `color` is free text until the pilot-light step. A lamp's voltage goes on a part class's `lamp` Load, not on a generic option. Blocks two wide are a later step (#226).
- A part class lists a transformer's taps in `primaries` and `secondaries`, each a map from a voltage to a `Tap`. A tap's link is a `Jumper`, because the shop fits it (#215). [dsl]
- The generic `Contactor` takes one maker's coil tolerance as its default. A part class restates its coil with `Load(tolerance=)`, from its maker's data sheet (#215). [engine]
- A drawing whose parts print other labels declares a stand-in class (#213). The stand-in's `labels` maps each pin that it renames, by the pin's name in the type, to the label printed on the part. The stand-in restates no part (#214). [dsl]

  ```python
  class LS(LimitSwitch):
      labels = {"13": "1", "14": "2"}
  ```

  The build reports these errors:
  - `labels-pin`: a key that is not a pin of the type.
  - `labels-twice`: a label that two keys give, a label that is the name or the printed label of a pin that keeps its name, or a key written twice.
  - A name that `labels` renamed is an error that names the new label.
- A device screw takes two wires unless its type says otherwise (#108). [engine]
- An I/O card names its CPU with `cpu=` (#127). [dsl]
- ferrule does not validate safety functions (#47). [engine]

## T5 Mounting

- `.mount()` mounts devices on each other (#216). [dsl]

  ```python
  C1 = Contactor("C1").mount(OL1, AuxBlock("AUX1"))
  MI1.mount(left=C1, right=C2)
  PB1 = Pushbutton("PB1").mount([ECX1040(), ECX1030()])
  ```

  - The direction means nothing electrically: `C1.mount(OL1)` and `OL1.mount(C1)` pair the same faces.
  - The call returns the device, so calls chain, and several calls add up.
  - A positional device goes on the device that receives the call. A keyword names a face. A list is a stack, front to back.
- Two faces are interchangeable when neither has pins, both have one kind, and both are plugs or both are sockets. Several calls fill them in the order of the tags, so the order of the file picks no face (#218). [engine]
- Faces that are identical and have pins fill only within one call (#216, #218). [dsl]
  - When you list several devices in one call from the side that holds those faces, they fill them in the order of the type: `relays.mount(R5, R6, R7, R8)`.
  - One device for a choice of such faces is `mount-misfit`, from either side. Name the face with a keyword.
  - Two calls that fill the same faces by place are `mount-misfit`.
  - A keyword holds its face in any call. Devices that a call fills by place take the faces that no keyword holds.
- Inside a type, a face name, as in `guards="top:coil"` and `Jumper("4T2", "top:5L3")`, names the part or pin of the device on that face. The text before a colon names a face only when the type has that face. A name that could be read both ways raises `TypeError` (#217). [dsl]
- A mounted plug pin (`plug=True`) carries no wire. A wire drawn to it lands on the socket's pin (#216). [engine]
- A device's hosts are the devices that its plugs go into, so a block's host is the block below it. Rows still name the block's parts on the device at the bottom of the stack (#218). [engine]
- A block whose type sets `parts_on_host = True` has its parts named on the device at the bottom of its stack, as `M1.aux[2]` (#81, #160, #218). [dsl]
- A block whose type sets `positioned = True` prints its pins on the host with its place in the family in front, so the second contact block of a stack prints 21-22. The host's family can name the symbol that a block's part draws, with `Each(symbol=)`, so a block on an `EStop` draws the mushroom (#226). [engine]
- A family that the type declares with `Each` stays indexed with one member. So a bare `ES1.contact` is `bare-family`, "ES1.contact names 1 part", and its hint says to write `ES1.contact[1]` (#228). [dsl]
- What moves the matching family on the host moves the block's part, and the part draws as the host's part (#160). The block's own `moves` hold on the host too, so `coil[2]` moves `ch[2]` on R5-8 (#220). [engine]
- Add to a device before you use it. A `.mount()` that puts a plug into a socket of a device that a row, a `.pin()` or a `.spare()` has used is `mount-late`. The device that plugs in may be used first (#219). [dsl]
- Devices mounted on each other in a cycle are `mount-cycle` (#216, #218). [engine]
- A part class may mount its own accessories with `self.mount(...)` in `__post_init__` (#216). They ship with the part, and the BOM lists them after it with no quantity, such as "4 included with R5-8" (#220). [dsl]
- A finding about a device that a part class ships points at the line that declares the part (#220). [engine]
- Mounting and jumpers tie pins together, but they do not place them (#80, #86). [engine]
- A mounted device connects its host's pin only when it leads past the host (#207). [engine]
  - It leads past the host when it has a Source pin on that pin, or when one of its poles leads to a pin outside the host that has a wire or needs one.
  - A mounted load, such as an LED module or a suppressor across a coil, never connects the host's pin.
  - A pole that leads past the host to a spare pin leaves the host's pin spare.
- The build closes every tie before it judges any pin or `ret=`. The ties are mounting, a device's jumper and a `Joins`. Pins tied together, directly or through other pins, are judged as one pin. Two `Joins` that share a pin act as one (#200). [engine]

### Relays, sockets and untagged devices

- Any `ControlRelay` can plug into a socket: `ControlRelay("CR1").mount(RelaySocket())` (#220). [dsl]
  - The socket is optional. A slim relay is one part with no socket.
  - A socket's screws carry the relay's pin names, so a wire end reads CR1:A1.
  - A socket prints the IEC names by default. The NEMA numbers can become an option in a later pass over the `us` and `iec` presets (#220; Sam, 2026-12-17). The plan view of AutomationDirect's 784-4C-SKT-1 drawing marks the IEC name above each screw and the NEMA number below it (https://cdn.automationdirect.com/static/drawings/2d/784-4c-skt-1.pdf).
  - The socket draws no figure of its own.
  - A socket that the drawing mounts has its own BOM line, tagged with the relay's tag.
- `ControlRelay(...).mount(RelaySocket(), Suppressor())` puts a suppressor module in the socket. A `Suppressor` fits a socket's module face or a contactor's `coil_socket`, and its `volts=` feeds `volts-mismatch` (#220). [dsl]
- The card module is the one base whose screws differ from its relays' pins. `RS4N_DE` mounts four `RB105_DE()` relays, and rows name them on the base: `R5_8.coil[2]`, `R5_8.ch[2]` (#220). [dsl]
- The RS4N-DE is polarized (Sam, 2026-12-17). Page tREL-13 marks screws 5 to 8 + and 1 to 4 -, with a diode, and an LED with a resistor, across each coil. `RS4N_DE` has a polarized load, `suppressor[n]`, across the coil screws of each socket. The relay is not polarized (tREL-14), so `RB105_DE` marks nothing. Sam did not rule where the mark goes (#220). [engine]
- A device declared with no tag takes the tag of the one device that it is mounted with, and rows name its parts there (#220). [dsl]
  - A device that is mounted only with devices that have no tag takes the tag that one of them took. So the suppressor in CR1's socket takes CR1.
  - A device with no mate, with several mates that could lend a tag, or with only mates that have no tag, is `untagged`.
- Two screws never share one id. Suppose a device borrows its tag, and one of its pins has the name of a pin that the host or another block already shows under that tag. That device is `pin-clash` at its mount, and the hint says to give it a tag of its own. A device with a tag of its own prints its pins under that tag, such as K1:13 (#228). [engine]
  - Suppose a block with a tag of its own and a block that borrows the host's tag have pins with the same names. The block with the tag of its own prints its pins under that tag, such as AUXA:x1. So the build reports nothing, whatever the face order. If the block that borrows the tag prints a label of the block with the tag of its own, `label-clash` names the block with the tag of its own. A block that borrows its tag from the block with the tag of its own does not count (#231).
- A message names a device that borrows its tag as "CR1's RelaySocket". Code in a hint names a device with no tag of its own by a call of its type, such as `RelaySocket()` (#220). [engine]
- When a plug and its socket have the same tag, each pin of the plug prints as the socket's screw under it, on the page and in every list: R5-8:5. A plug under its own tag keeps its pin names on the page. A socket under its own tag is in use when its plug is (#220). [engine]

### Connectors and cordsets

- A cordset mounts on its sensor with no tag, and takes the sensor's tag: `CylSwitch("LS1").mount(M8Cord())`. An extension or a whip goes between them, in a stack from the sensor outward: `.mount([M12Ext(), M12Cord()])` (Sam, #224). Each piece has its own BOM line, and `Extension` is a type of its own (#224). [dsl]
- Each kind of connector has its own pin table, from a cited source (Sam, #224). `Connector(name, pins)` maps each pin number to the colour of its lead. ferrule ships `M12_4`, `M8_3` and `M8_4`, each from an AutomationDirect cordset sheet. A user defines another kind with the same constructor (#224). [dsl]
- Pins pair by number at each joint, never by position. Each panel wire lands on the cordset's lead, and the wire list prints the lead's colour, such as `LS1:BK` (Sam, #224). [engine]
- A cordset whose sheet gives other colours lists every lead in `colours`, such as `{1: "BN", 3: "BU", 4: "BK"}` for a 3-wire cordset. A connector pin that nothing plugs into is spare (#224). [dsl]
- A sensor with a connector and no cordset is a warning, and a mismatched connector and a lead that the cordset lacks are findings (Sam, #224). The codes and their levels were chosen in the build (#224). [engine]
  - `cordset-missing` warns about a sensor with a connector and no cordset, or with a chain that ends in an extension.
  - `connector-mismatch` is an error at a joint whose two pieces name different connectors.
  - `cordset-pin` is an error at a row whose wire lands on a sensor pin with no lead on the cordset.
- If a connector fixes which core carries which pin, the piece is a Device that you mount. If a row chooses the core, it is a `Cable` (Sam, #227). [dsl]
  - A cordset, an extension and a ZIPLink cable are pre-made cables. Each type derives from `PremadeCable`. A ZIPLink cable is a `BreakoutCable` (#227).
  - A pre-made cable may run between two Locations, so `mount-location` skips it (Sam, #227). [engine]
  - The field list puts the lead of a pre-made cable in its Cable column, such as `LS1:BK` (Sam, #227). [engine]
  - The field list has a row for a pre-made cable that runs between two Locations with no wire, such as a ZIPLink cable from PLC1:X1 in Main to ZL1:X1 in Machine. Its Cable column names the cable's pin, ZL1:P1-2. A span with no wire at either end is left out (Sam, #227). [engine]
  - The I/O list, the field list and the nickname check follow a wire through a pre-made cable, so a wire on ZL1:X1 reaches PLC1:X1 (#227). [engine]
  - Each lead of a cordset takes one wire. The build chains a second wire, as at any full screw (#227). [engine]
  - A pre-made cable between two tagged devices takes the tag of the device that its plug goes into (#227). [engine]
  - `cordset-missing` is for a sensor's connector only. A PLC card's connector is another kind of face (Sam, #227). [engine]
- A row step between two pins that mounting ties is one point already, so it lands no wire (#227). [engine]

## T6 Points, wires and numbering

- A wire number belongs to the point, not the wire (#18). [engine]
- A point's id is chosen in this order (#202, #208). A rail and a supply output with one name have two ids. Pins sort by device tag, then by their place in the type. [engine]
  1. its first Source pin;
  2. failing that, its first rail or supply output whose id no other rail or supply output has;
  3. failing that, its first pin.
- The ids of points, wires and their ends are typed values of `ferrule.ids`, such as `PinId("R1", "A1")` and `RailId("L1")` (#208). [engine]
  - Two ids of different kinds are never equal, even when they print alike.
  - `str()` prints an id as the wire list writes it, and ids sort by that text.
  - The resolve layer and the built project hold typed ids: for each point, each wire, each end of a wire, and the pins and rails of each point. `as_dict()` prints each id as its text.
  - A reader matches on the id's class. It reads the text only to print it, or to read a `[terminals]` key of the lock.
  - `BuiltPart.pins` holds the names of the pins in the type.
- A colon in a name is a `name-colon` warning, and the build keeps the name as written (#208). This covers a rail or supply output name, a device, strip or cable tag, a pin name in a type, and the marking of a terminal or a core. [engine]
  - The warning on a pin name or a marking points at the class body, the strip or the cable that declares it, once for each declaration. A pin that `define()` makes has its warning at each device's declaration.
  - The build checks a supply output's name where a row in `power()`, a `ret=` or a `.pin()` uses it.
  - The lock can't key a pin whose name has a colon. So the build writes no number and no chain for it, and the number of its point can change from one build to the next. A `[numbers]`, `[gauges]` or `[chains]` key written by hand on such a pin is `lock-stale`.
  - A rail name that is not text is a `rail-name` error, with a stand-in such as `<1>`.
- Derived numbers count up and never fill a gap. They are sequential unless `Project(numbering=...)` says otherwise (#67, #72, #73). [style: numbering]
- Extra wires on a screw chain device to device (#112). [engine]
- Once the lock holds a chain, reordering the rows does not change it (#177). [engine]

## T7 The lock and commands

- `ferrule check` reports the findings and writes no file (#72). [engine]
- `ferrule build` always writes. On an error it exits non-zero, marks the output not clean and leaves the lock alone (#174). [engine]
- The lock holds wire numbers, terminal picks, chains and gauges set by hand. The build only adds to it (#58, #177). [engine]
- The build follows a locked chain. If it can't, it chains by the rows and warns `lock-chain` (#177). [engine]
- The lock is text, and the build reads its keys in two ways (#208). [engine]
  - Each key and screw of `[numbers]`, `[gauges]` and `[chains]` is a `PinId`, read by `ids.pin_key`, which splits it at its last colon.
  - Each `[terminals]` key is read once, against the drawing. A stale key pairs with a wire only by a device pin that the key names. When two ends of the drawing print the same text, that text names neither of them. Neither does a text that is part of a longer end in the key.
- The PLC program owns the name of each I/O point (#211). The build reads the CLICK nickname file that `--nicknames` or `nicknames=` names. It joins the file to the channels by the address that each Input, Through or Source part states with `address=`. A part keeps its address as the type writes it, and only the join reads it as a CLICK address. [engine]

  ```
  ferrule build tumbler.py --nicknames tumbler.nicknames.csv
  ```

  The Name column of the I/O list holds the first of these that exists:
  1. the nickname;
  2. the first `comment()` among the rows that name the channel;
  3. the descriptions of the devices.
- The BOM has these columns and lines (#204, #209). [engine]
  - The Maker and Description columns come from the part class, and the Type column names the generic type.
  - The terminals of a part class are counted on the line of their part number, and the bars of each bank of them on the line of each bar's part number (#232).
  - It has a line with an empty part for the terminals of each strip that have no part, for the bars of each bank whose terminals have no part or list no bars, and for each cable with no part.
- In the field connection list, a rail is in the location of its block (#205). A wire to a rail with no location and no Source pin, such as an incoming line declared outside every block, is listed under its other end, with an empty Far location (#204). [engine]
- The terminal list names a terminal's jumper bars in a Jumper column on its first row, such as "to TB4:3" (#204, #205). The bars cover the whole bank, spares too (#198). The Wire column holds only wire numbers. [engine]

## T8 Returns

- `ret=` names the return of a block (#84). It is a fallback: it lands a wire on each Return pin that a row of the block reaches and nothing else places. It never removes a connection (#15, #175). [engine]
  - A row reaches the Return pins of the part that its `load()` ends on.
  - A row whose header passes through a part of a device also reaches the Return pins that no part of the device holds.
  - The same row also reaches the Return pin of a Load whose other pins are all Supply pins, such as BU of a sensor's power. A coil's A2 is not such a pin (#223).
- Pins tied by mounting, a jumper or a `Joins` get one `ret=` wire at most. Two `ret=` on two pins that are tied together name one point (#200). [engine]
  - When a row places one of the tied pins, the pin stays on the row's point, `ret=` lands no wire, and the build reports nothing (#66).
  - When a `.pin()` puts one of the tied pins on another point, the pin stays there, and the build reports `pin-two-points`, or `linked-apart` for a jumpered run.
  - Two `ret=` on different points, or a Source pin among the tied pins on another point, land no wire, and the build reports `ret-two-points`.
- A nested `power()` with its own `ret=` replaces the outer one for its rows. A nested one-line `power()` without `ret=` keeps the outer one. A nested `power()` of two or three lines does not inherit it, and `ret=` on one is the error `ret-lines` (#84). [dsl]
- A Return pin that no part holds draws as a stub under its symbol, off the signal path. The stub ends at the screws that its wires land on and the name of its point (#175, #179). [style]
- Each screw, pin or core that a sheet names is the one that the build lands the wire on (#179). [style]
- A `ret=` that names one terminal prints that terminal and the rail, such as `BOX1-2.3 / 0V`. An `iec` page also prints it at the return stub (#260). [style]
- The name of any other rail on a page gives one of three things (#179, #198). It gives a device's pin only when the device has several screws on the point. [style]
  - A strip's terminal or a cable's core, such as `TB-8 / N1`, when every line on the page that lands on that strip or cable lands on that one screw. The rail of a bank counts only the terminals on the bar of that bank.
  - The terminal that a bar comes from, such as `TB-6 / P`, when the first terminal of a bank that the page hasn't drawn yet has a bar into it.
  - Otherwise, the tag alone, such as `TB / P`.

## T9 Earth, supplies and bonds

- The earth rail is declared. Earth pins land only on it. Shield pins and supply outputs may land on it too (#74). [engine]
- A supply output pinned to earth is a bond, not a short (#74). [engine]
- Ground terminal blocks on one DIN rail share one point, the rail. The build does not bond them to earth. You land a wire on one to bond it (Sam, #253). Not built (issue #212). [engine]
- Two sources on one point are an error, with two exceptions: shared DC minus outputs, and the screws of one output that the supply joins inside (#97, #111). [engine]
- `Rail.supply(...)` is the only way to state a rail's voltage (#119). [dsl]
- A load with the same supply on every pin is `same-supply` (#98). The loads under one tag on the same points get one finding that names each of them, such as a coil and the diode beside it. The check does not walk from a load through a load in parallel with it (#221). [engine]
- A PLC input in a group with a common is `same-supply` when its pin and its common reach the same supply point, because it never turns on (#223). An NPN sensor on an input whose common is on 0 V is one. [engine]
- The walks of `same-supply` do not pass through a device's own power, a Load whose other pins than its Return pins are all Supply pins, such as a sensor's Load from BN to BU (#223). [engine]
- A Supply pin is connected only if a row or a `.pin()` connects it (#175). [engine]

## T10 Strips and terminals

- A terminal is in a circuit only if a row names it (#85). [dsl]
- A terminal accepts the number of wires in its group's `wires=`, else the `wires` that its part states, else two. More is the warning `terminal-full`, whose hint says that one wire per clamp is shop practice (#95, #105, #168, #232). [engine]
- Different circuits on one terminal are `rows-joined` (#88). [engine]
- The build picks terminals left to right, in source order (#94). Sam has not ruled on this order, and design §12 keeps it open. [engine]
- `TB.spare()` marks a terminal that has one side empty on purpose (#110). It takes a marking, or the named terminal of a group that holds one: `TB5.spare(TB5.V24)` (#238). [dsl]
- A strip names each group of terminals: by keyword in a call, or by attribute in a class body (Sam, #238). A group is a `Bank`, a `Terminals` or a `Comb`. There is no list and no name string. A row names a bank by its group's name, `TB2.P`, and a separate terminal by its number. When a `Terminals` group holds one terminal, its name names that terminal too: `TB5.V24` is `TB5[1]` (Sam, #238). [dsl]

  ```python
  TB2 = Strip("TB2", part=KN_T12, P=Bank(10), J=Comb(), N=Bank(4), T=Terminals(8))

  class Sensors(Strip):
      part = KN_TL14
      P = Bank(16, level=1)
      N = Bank(16, level=2)
      S = Terminals(16, level=3)
  ```

  - `part` on the strip is the part of each group that names none. A group names its own with `Bank(KN_T12(10))` or `Terminals(KN_T12(8))`. `T=KN_T12(8)` is `strip-item`, because it does not say whether the terminals are joined (#238).
  - `level=` puts a group on a level of a multi-level block. Level 1 is the bottom, nearest the DIN rail, and the default. Each level counts its positions from 1, and a row writes `X1["5.3"]` for position 5 on level 3. The strip has as many blocks as its longest level, and a shorter level leaves its last positions free (Sam, #238).
  - A bare `TB5` picks from the `Terminals` groups on level 1, left to right (#238). [engine]
  - A strip that is declared more than once is a class. A subclass or a call may add a group, or replace one by its name. Its groups replace all those of the class only when the class is a part that you buy whole. A `part` that it states is for the groups that name none. A strip class has one strip class as its parent, and two are `strip-item`. More than one level of subclassing is the warning `strip-depth` (#238).
  - A color is the second argument of a part class, `KN_T12(4, "red")`, or `color` beside `part` on the strip. With none written, the block is gray. The color changes the order number in the BOM and nothing in the wiring (Sam, #238).
  - Two banks side by side are two points. A `Comb()` between them, a wire or a jumper joins them (#87, #238).
  - A strip has an end stop at each end, and `stop_after=True` on a group adds one. The build records them, and no output shows them yet (#238). [engine]
  - Shop defaults add the stops, the end covers and the separators, and a drawing writes only the exceptions (Sam, #253). A separator stands between groups at different voltages, and between a bus bank and plain feed-through terminals. A stop stands at each end, and an end cover where a family of terminals ends. Sam ruled the separators, and did not object to the other defaults. Where the defaults live, in `ferrule.toml` or on the part class, is not decided. Only the end stops are built (#238, issue #212).
- A part class of terminals is a subclass of `Terminals` that states `part`, `maker` and `catalog`, and its ratings as plain class attributes (#232). [dsl]

  ```python
  class KN_T12(Terminals):
      part = "KN-T12"
      wires = 2
      jumpers = {2: "KN-2J12", 3: "KN-3J12", 4: "KN-4J12", 10: "KN-10J12"}
      colors = {"blue": "KN-T12BLU-100", "red": "KN-T12RED-100"}
  ```

  - The ratings are `wires`, `levels`, `kind` ("plain", "fuse", "disconnect" or "ground"), `jumpers`, `amps` and `colors`, each optional. The class statement raises `TypeError` for one that does not parse, and for one on a class that states no part number or keeps its parent's (#210, #232).
  - A group's `wires=` that differs from its part's is the warning `rating-differs`, and the build reads the group's value (#232). [engine]
  - No check reads `kind` or `amps` yet. A fuse or disconnect part is drawn as a plain terminal, with the warning `strip-kind` (#232). [engine]
- A ZIPLink module is a strip, and a ZIPLink cable mounts between it and the PLC card (Sam, #227). [dsl]

  ```python
  ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
  with wire(LS1): sense(PLC1.x[1])          # lands on ZL1:X1, terminal 12
  with wire(LS2, ZL1.X2): sense(PLC1.x[2])
  ```

  - A wire to a pin of the card lands on the module terminal under it. The header may name the terminal too, like any terminal. There is no `.via()` (Sam, #227).
  - A module's terminals take the labels of the card that the cable joins them to, as the label sheet prints them: C1 on 11, X1 on 12. The names come from the card's part class. A module with no card keeps 1 to 20, and the groups of the declaration win (Sam, #227).
  - Whichever `.mount()` call completes the chain from the module to the card applies the labels, even after a row has used the module. A label changes what a terminal prints and its name after a dot. It never moves a wire, because a number in brackets names the place: a wire to `ZL1[14]` stays on terminal 14, which then prints X3. A row that names `ZL1.X3` before the chain is complete gets `unknown-part`, whose hint says to mount the cable and its card first or to name the place in brackets. (#227)
  - A row names a terminal after a dot, `ZL1.X1`, or by its number, `ZL1[12]`. A number in brackets always names the place printed on the module, even where it is another terminal's label. `ZL1["X1"]` is replaced (Sam, #101, #227).
  - The build never picks a module terminal for a bare `ZL1`, because each one carries a pin of the card. `strip-too-small` then names the tied terminal on the row's own point, such as `ZL1.X2`, or suggests a terminal strip of its own when none is on it (#227).
  - The cable takes the module's tag. The BOM lists the module and the cable each on a line (Sam, #227).
  - The same module and cable serve the C0-16ND3 and the C0-16TD2 (#233). AutomationDirect's CLICK ZIPLink selector pairs them.
  - A pin of the card that nothing wires is `unconnected-pin`, as it is with no ZIPLink. `ZL1.spare(14)` marks the card's pin under terminal 14 as a spare too (#227).
  - A pre-made cable that a `.mount()` call joins at one end only, such as a ZIPLink cable on its module with no card, is the error `cable-open` at the mount: "ZL1's ZL_C0_CBL20 has nothing mounted on its card end". The pins of its open end are not `unconnected-pin` too, because a row can't name them. An extension whose far end waits for a cordset is `cordset-missing` alone. (#227) [engine]
- A strip part class states `part`, `maker`, `catalog` and its terminals as groups, such as `T = Terminals(20)`. A class attribute `Attach(kind=...)` is a socket face that numbers every terminal by its place on the strip, and `.mount()` on the strip fills it (#227). [dsl]
  - The groups of a declaration or of a subclass replace those of the class. They only say how you group the part's terminals, so they hold as many terminals as the part. A subclass of it that states a `part` of its own is a new part, with the terminals that its groups hold (#238). A group that puts a terminal of the face in a bank is `strip-item` (#227).
  - On a strip part, a number in brackets or in `.spare()` names a place, whatever the terminal's marking, and a bank's terminals too. A hint that writes a terminal by its number writes its place. A number that is no place is `unknown-part`, "TB has no place 10" (#227, #233).
- The BOM counts terminal blocks in pieces, by part and color, with no pack arithmetic (Sam, #238, #253). A red block is on the line of its colored order number, with the number of blocks beside it. [engine]
- A knife-disconnect block is the part kind `disconnect`: one point, drawn as in the look below. This is the working default and Sam has not ruled on it (#253). [engine]
- A strip draws as Sam picked from options (#254). [style: look]
  - A terminal of a multi-level block prints its position, a dot and its level: `X1-5.1`.
  - In the strip figure, a bar in the middle of a block is a column of dots in the bar column. A comb stands under the clamp on its own side of the block, and a comb that joins a seam is drawn that way.
  - A fuse block is drawn as a fuse with its own tag, such as `FU5`, and the terminal `TB3-9` under it. A knife-disconnect block is two circles with a closed blade.
  - The strip figure of a multi-level strip has a row for each block and a cell for each level.
  - Only the position and level text is built. The pages draw a fuse or disconnect part as a plain terminal, with the warning `strip-kind`.
- A bank's jumper bars are wires of the kind `bar`, which the build derives after the picks (#198). [engine]
  - They chain the used terminals in marking order, each to the next, so a spare between two used terminals is under a bar.
  - The build's bars stop at the last used terminal. In the panel, and in the BOM's line for the bank, the bars cover the whole bank.
  - A wire on a full bank's own pin, such as `TB:P`, takes a bar from the last terminal.
  - Bars have no number and no lock entry, and the wire list leaves them out.
  - A wire that a row draws between two terminals is not a bar. The bar runs beside it, with an id that ends in `#bar`.
- Each row that uses a bank starts at the rail, though the wire from the rail lands on one terminal and the bar feeds the others. The terminal list says which terminal it is (Sam, #260). [style]
  - To the check of a page, the terminals of a bar are one place, and so are the banks that a comb joins. A line to any terminal of the bar is true when a wire joins the bar to the other end of the line.
  - Something on the line of each terminal has to feed it. [engine]
- The BOM orders the bars of each bank whose part lists `jumpers`, from the whole bank (#87, #198, #232). [engine]
  - A bank that one bar fits takes the bar of its size. Otherwise it takes the next larger bar, cut to fit, with the warning `bar-cut`.
  - A bank longer than the longest bar takes longest bars first, and each bar after the first starts on the last terminal of the bar before it. Sam ruled another way. Jumper bars never join, and a comb in the screw clamps spans the seam between two bars. The build does not do this yet (#253, issue #212).
- Jumper bars come in stocked lengths and are rarely cut. Two bars never join. A bank longer than the longest bar, or two bars that meet, takes a comb in the screw clamps at the seam. A cut bar is an exception that the user writes. Sam: "SOMETIMES we cut them, but not typically." (#253). [engine]

## T11 Cables and ports

- A row names a cable core as it names a terminal (#101). [dsl]
- The build never picks a core (#101). [engine]
- A `Cable` subclass states `part`, `maker`, `catalog` and `cores` as class attributes. The BOM lists each cable on a line of its own with those facts. A declaration that writes `cores=` for such a class is `cable-cores` (Sam, #227). [dsl]
- A comms link is a `Cable` with two ports as `ends=` (#54, #227). [dsl]
- Cables are drawn on the schematic. There is no harness sheet, and the WireViz export is dropped for now (#194). [engine]
- A page draws the cores of a cable on rows that follow each other in one capsule, in one lane (Sam, #229). [engine]
  - Each core has a slash and its marking. The tag stands over the capsule, and the description between the tag and the capsule.
  - A cable on rows that do not follow each other has a capsule for each run, and each prints the tag. A capsule never crosses a row whose line is not a core of its cable.
  - A core is a lone core, a slash and one text such as W5-BK, when it is the only core of its cable that the sheet draws and the sheet draws none of the cable's spares and prints none of its notes. A run on the second line of a row is lone cores too, since a tag over it would stand on the line above.
  - A spare core is a stub in the capsule that ends in "spare", on a track under the capsule that holds only spares. The spares of two cables share those tracks, each under its own capsule (#235). The first sheet whose rows draw a core of the cable draws its spares. Spares that do not fit under the capsule on the page go on to the next page, with the warning `cable-spares-split`.
  - A spare core with a note draws no stub. Each note is a line over the cable's first capsule, with its cores: "RD, WH cut". It prints with the spares off too (#236).
  - A shielded cable's capsule is dashed. The page draws only the drain rows that the build states, and adds no earth of its own (Sam: "Yeah I think it should only draw what the build states.").
  - A core that ends a row, such as a drain, is drawn in a capsule too. It shares a capsule only with other cores that end their rows.
  - The cut splits a capsule where a page ends, and each piece prints the tag.
- A pin has a chevron for each molded plug that its lead meets, such as one for a sensor on a cordset, and two for a sensor on an extension in a bulkhead's receptacle. Only a face of the kind `connector` counts. So a PLC card or a ZIPLink module, whose card end is a terminal block, has none (Sam, #229, #235). [engine]
- A cordset, an extension and a receptacle draw no oval and no core. Each lead prints its connector pin and its colour at the device's pin, such as "4 BK", the Return lead too. A spare lead, one that no pin of the sensor is on, prints in a line under the sensor, such as "WH spare", or with its note, such as "WH cut" (#236). The page prints no tag of a cordset, so a cordset with a tag of its own draws as one without a tag, also where a block starts from its lead, as in `power(CB["BK"])`. The wire list names the tag. A pigtail is not drawn yet (Sam, #235). [engine]
- A page draws a ZIPLink cable as it draws a field cable, though no row names it. The page draws it from what the build knows (Sam, #235). [engine]
  - A core of the cable stands between the card's pin and the module's terminal, which the page draws where the wire lands. The terminal stands outermost, even where a row names it, unless the line comes from it already.
  - Each pin of a drawn cable is on a page. A pin that no row draws stands on a row of its own under the capsule, on the first sheet, by number, whose rows draw a pin of the cable. Its line joins the module terminal, the core and the card's pin, and no stub ends "spare". The card's pins join the card's box above them.
  - Pins that no row draws stand closer together than rows do, each on a line of its own (Sam, #237). The pitch is the least one on the grid that keeps their texts clear of each other: 0.2 inch in the `us` preset and 0.4 inch in the `iec` preset. With the IEC symbols on level pages it is 0.3 inch (#243). Sam chose the rule from a sheet of level pages, which showed 0.2 and 0.3 inch beside wider and closer pitches. No setting changes the pitch, and a cable has one pitch on all the pages of its sheet.
  - The first of them on each page prints the tag of the module over its marking. The others print only their marking (#237).
  - When a wire ends at the terminal of such a pin, as `PLC1.pin("C1", N1)` asks, the line goes on to the name of the wire's point, "N1". Such a pin stands at the same pitch. It prints the module's tag only when it is the first on the page (#237).
  - A row with no body, as `with wire(LS2) as A: ...`, always ends at its name `A`, whatever uses the name (#237).
  - The cut can end a page between two such rows. A block whose own rows fit on a page gets no `block-split-between-rows` warning.
  - A pin that several lines of a block device share, such as a card's V1, has its cores on the line that draws its wire, once.
  - A line between a plug pin and its socket, such as from a ZIPLink cable's core to the card, is backed by the tie of mounting (`BuiltProject.ties`). A tie is the only reason for a line that no wire gives. The port of a pin whose wire lands elsewhere, such as the card's X1, names no wire. Neither does the port of the terminal after the core, where the wire leaves it.
  - The cores of one ZIPLink cable join capsules as a field cable's do. The capsule prints the cable's description or part.

## T12 Findings and checks

- A finding is an error, a warning or an info, printed like pyrung's diagnostics (#76, #92). [engine]
- A check that depends on contact state only warns (#90). [engine]
- `.pin()` calls that disagree with each other connect nothing (#80). [engine]
- An empty `power()` block is a warning (#162). [engine]
- The nickname file has these warnings (#211). A nickname on an address that no channel states is not checked. [engine]
  - `io-unnamed`: a wired channel with no nickname.
  - `nickname-unwired`: a nickname on the address of a channel that no row wires.
  - `address-twice`: an address that two channels state, which joins neither of them.
  - `nickname-file`: a mistake in the file, at its line.
- `Load(polarized=True)` marks a part that takes + on its pins without a function and - on its Return pins (#220). [engine]
  - A part with its + pin on the - side of a DC voltage and its Return pin on the + side is the error `polarity`.
  - DC supply outputs give a side. So do the lines and the neutral of one DC `Rail.supply()`: the neutral is at 0 V, so the lines are + (Sam).
  - AC, a rail with no voltage, two rails at one voltage, and the rails of two supplies give no side. `power()` and `ret=` never give one.
  - The finding also names each other load across the same two points: "K.suppressor[2], across K.coil[2], takes + on K:6 ..." (#221).
- `signal-mismatch` reads each `Input` that states a signal, and the Source or Through that the build's rows connect to it, never the geometry (Sam, #225). [engine]
  - A different unit is an error: "AI1.ch[1] reads 0..20 mA, and PT2 is set to 0..10 VDC". A range outside the input's range is a warning (Sam, #225).
  - A side that states no signal, or a signal that does not read, is not checked (#225).
  - The check reads only the outputs on the input's own point, so an output one step away, through an indicator in series, is not checked (#225).
- An `Or` with one point or rail as two branches warns `branch-twice`. An `Or` whose every branch is only terminals or cores warns `or-always-closed`. Both build and draw as written. A branch of terminals beside a branch with a part is the error `bypassed` (#96, #181). [engine]

## T13 Calculations and data

- Standards data comes from files that cite their sources. A part's ratings are on its part class, with a comment that names the sheet and the page (#25, #113, #210). [process]
- A declaration's keyword replaces the part class's value, and a different value is the warning `rating-differs` (#210). [engine]
- `part-twice` is a warning in two cases (#210). [engine]
  - two part classes have one part number. The classes may be of devices, strips, terminals or cables (#232). When they are of two kinds, the hint asks for a part number for each;
  - a subclass that keeps the part number writes a rating on one of its parts.
- Every voltage is text, such as `"24vac"` (#115). [dsl]
- A part's tolerance must hold the supply's swing (#118). [engine]
- Each supply totals its loads, as if all are on at once (#122). [engine]
- A stated value that a calculation can't use is `Unusable`, never `None` (#124). [engine]
- You draw with generic parts, and `ferrule check` says what each part with no rating needs, in the note `rating-missing` (Sam, #250). There is no command `ferrule requirements`. [engine]
  - The note gives the load, the rating to pick and the keyword that states it. The rating passes the check that reads it, with no warning.
  - It names each load that it does not count, and says that the total can be higher. When it counts none, it gives no number.
  - The build does not add up the current that returns through a breaker or a fuse. When current can return through one, the note names the loads, says so and gives no number.
  - To find the loads of a part, the build opens its poles and sees which loads go off. A load with a second path gets named as a doubt. A breaker or a fuse then gets no number. Neither does an overload, unless the load is the only motor that it may carry. A contactor keeps the horsepower of its motors, unless the doubt is about another motor.
  - A breaker or a fuse on a motor gets the motor's full-load current and no rating, because NEC 430.52 is not built.
  - The build gives these notes only when it has no error.

## T14 Drawing: the engine

How the grid works is in [grid.md](grid.md). The rules here are the ones that a drawing's author or a contributor needs.

- Layout derives from the rows, never from coordinates (#60, #189). [engine]
- A sheet is a scene of plain shapes, and symbols are keyed by `symbol=` (#139). The build replaces a `symbol=` that the sets don't list with `box`, and warns `symbol-unknown`. `box` is a name that a type can write (#182). [engine]
- Every ladder sheet is drawn from a grid of cells (#185, #189). [engine]
  - Two cells side by side join only when the facing side of each is open.
  - A crossing is the only cell with two nets, so a join of four lines is two tees (#192).
  - The grid draws a line only where the build joins both ends.
- One module, `ferrule.flow`, knows which way the lines of a page run: to the right, or down. The layout counts places along the lines and across them, and a `Flow` turns them into x and y. No other code of the layout asks which page it draws (#240). [engine]
  - One table, `ferrule.labels.LABELS`, says where each text stands by its line or its symbol on each page. A rule that is the same on both pages, counted along the lines and across them, is written once (#241).
  - The function of a symbol draws it once, with its lines running to the right, and states no place for a text. It returns the ink, the pins and which texts the symbol prints (#241).
  - `Style.direction` says which way the pages of a project run, and no function takes the direction beside the style (#243).
  - An upright page has no line numbers. A style with upright pages and a border that prints or cites lines raises `ValueError` where it is built (#243).
- In a style with a foot rail, the return rail of a block stands at one place on every page whose circuits leave the room, and the loads of a page stand in line before it. `Style.foot` is the depth of the band past the rail, and lists and texts are to stand there. No code asks which way the page runs. The `iec` preset has a foot rail of 19 grid units. The `us` preset has none (Sam, #247). [style: foot]
  - The foot band holds three things (Sam, 2026-12-18, #256). Each is not built. Issues #208, #209 and #210 hold them.
    - The contact list of each coil has a line for each contact, the main poles included, with the pins as the part marks them and the place of each contact. There is no condensed form and no setting for one. [picture](mockups/choice-2-contact-list.png), option A.
    - The text of `comment()` stands level, wrapped to the width of its path, in one band along the foot. [picture](mockups/choice-3-function-text.png), option A.
    - A PLC card is one wide box. Each point has its terminal, its address and its function text. Inputs stand at the foot of the page and outputs at the top. [picture](mockups/choice-4-plc.png), option B.
  - A circuit that is too long for the foot moves the rail of its page into the band. It keeps its page.
  - Loads of one block that return to one place share one rail with one name. A `ret=` rail that no load reaches draws no name. Each block has rails of its own.
  - A level (`us`) page draws the same PLC box. The box holds the terminal and the address, and the comment stands in the comment column on the right. [picture](mockups/choice-4-ansi.png), the lower drawing (Sam, #256).
  - A page prints the address and the comment of a point, and no nickname. A user who wants the nickname on the page writes it as the `comment()`. There is no setting. The I/O list keeps its Name column (Sam, #256).
  - Two rails of one block that run beside each other take a lane each. Only this can make a page longer than it is with no foot rail.
- One rule gives each text of a page its room. The placement measures each text in the type of its own role. From that it sets the gap between two lines of a part or of a row, the size of a box and the length of a stub (#245). [engine]
  - A long name moves only the lines that it stands between, and the other lines of their symbol, which stay evenly apart.
  - A tag or a description moves no line. When it has no room, the page warns.
  - A page cut moves no line of an upright page either. Where a cut ends or starts an upright line, the name and the reference stand past the end of the line, in line with it, and read from the bottom up. The name is next to the line. A name at a level line stays level (Sam, #249). [style: texts]
  - The gaps come from the whole sheet, so a line stands at one gap on all its pages.
  - Where a style prints the strip and the number of a terminal as two texts, terminals of one strip side by side print the strip once, at the first line. The `us` preset prints "TB-7" at each. [style: texts]
  - `page-crowded` names every overlap of two texts, or of a text with a line or a symbol, in the ladder, in the figures of block devices and between the two. It does not look at the border.
- Every row of a sheet shares its columns. An upright line runs only in a lane, and a symbol stands only in a symbol column (#187). [engine]
- A row that a block outside it starts from ends at arrows. A row of one line keeps its arrow on its line when nothing else ends there. A row of several lines, or a row with a body, gets a track of its own under it for each arrow (#188). [engine]
  - A row also ends at its name when a line inside it starts at that name, and when a `ret=` names it (#244). [engine]
- A nested block goes on from the line outside it when that line can draw the block's wires. It can when the build starts each wire at an end that the line touches, at a terminal or a core, or at the end of a row that a name on the line leads to. Otherwise the block starts at a name, or at the cell that draws its pin. The rule is the same for a rail, an `as` name, a pin and a supply output (#244, #246). [engine]
- An `as` name stands for one row, and not for its text. When a file uses one name for several rows, each use means the row that Python binds it to (#246). [engine]
- A line from a cell left of a header runs through no branch of the header. What it feeds stands below the header (#246). [engine]
- `ferrule check` and `ferrule build` draw every page, and print its findings after the build's (#154, #180, #189, #195). The rest of the page still draws. [engine]
  - `row-not-drawn`: a header taller than a page;
  - `block-too-tall`: a block whose sources and first load are taller than a page;
  - `earth-not-drawn`;
  - `look-principle`;
  - the warnings `page-crowded`, `block-split-between-rows`, `cable-spares-split` and `border-*`;
  - the warning `page-mismatch`: a sheet whose final pages have lines that are not the wires of the build (#259). A sheet gets one warning, and it does not say which page is wrong. The hint says that the wire list is right and asks for a report. The wires that design §5 lists as not drawn yet go in the info `wire-not-drawn`. It asks for no report. A build with an error gets neither.
- The cut decides a sheet's pages from its grid. It cuts between two tracks, and between two columns when a page is too wide (#189). [engine]
- Pages fill in source order, with no balancing (#195). [engine]
  - A top-level block that fits on a page is never split.
  - A taller block breaks only at a boundary of the block tree: before or after a nested `power()`, or between children that draw different `Group`s of a type. Each child is compared with the nearest earlier child that draws a group.
  - The largest boundaries come first, and a piece that is still too tall breaks at its own.
  - No page ends after a heading alone, or after a block's heading and its first row alone.
  - A block with no boundary breaks between rows. The innermost block or row that holds the break gets one `block-split-between-rows` warning, which lists the pages and names each line to split at. It speaks only of the rows that the author wrote, not of a ZIPLink cable's free pins (#235).
- A block device's figure comes from the side lists of its type (#158). [engine]
- Each page whose rows draw a terminal of a block device draws that terminal's piece: its `Group`, or the device's terminals that are in no group. So a device can have figures on several pages (#206). [engine]
  - A reference to a terminal of a figure, under a box, after a rail's name or in a `rest:` note, lists every figure that draws it, in page order.
  - A `show=` adds a place for a figure, and takes none from the rows.
  - The zone at a terminal names the first row on the figure's own page that draws the pin, or else the first row in the package.
- At a pin where several parts of a block device take a line in, such as V1 of a PLC's outputs, each wire into the pin is drawn once on the sheet. The topmost row that brings that wire in draws it. At any other pin, each header that names the pin draws it (#175, #189, #190). [engine]
- The parts of a block device on rows that follow each other on a page are one box, a span. A part in the middle of a row never joins one. A page break splits the span (#158, #190). [engine]
- The capsule of a cable is a span too, of the cores of one cable (#229). [engine]
- grid.md holds the rules for the check, the stamps, the links, and the sheets that draw each wire, in "Cells", "Compose" and "The check" (#190, #192, #196 to #199). The search for the shortest way of a wire goes on from few ways at each place, so its work does not double with each `Or` (#248). No step infers a wire or a point from where lines run (#191, #192). [engine]
- When several wires run along one link, the link belongs to the wire with the shortest run on the whole sheet, counted in links. A tie goes to the smallest id (#136, #189, #191, #192). [engine]

## T15 Drawing: style defaults

- Drawing styles are settings applied at emission (#159). [style]
- Styles follow existing conventions and never invent new ones (#171). [process]
- A project with no style preset draws `us`, and the info `style-default` says so (#173, #180, #234). [engine]
- Text is Helvetica. The PDF uses PDF's standard Helvetica and embeds no font. The SVG names Helvetica, then its copies, then fonts with Arial's widths (#212). [engine]
- Each preset has its own grid unit, 0.1 inch for ANSI, and density changes only the gaps (#171, #176). The unit and the gap counts are one record, and a block figure's sizes are counts of that same record (#176, #178). [engine]
- Where two lines of a row cross, the level line hops over the upright one, in a cell of its own. So a rail never hops (#185). On a figure, a jumper hops over each stub that it crosses (#176). [engine]
- `Style.crossing` says how a line crosses one that it doesn't join: `hop` (an arc of the level line) on `us`, and `plain` (two straight lines with no dot) on `iec` (#193). [style: look]
- The two presets print references differently. No place on a sheet depends on the border (#180). [style: border]
  - `us` prints the zones, numbers the lines beside the left rail, and a reference names a line: `(6-06)`.
  - `iec` prints the zones alone, and a reference names a zone: `(6-B-3)`.
  - A border setting that leaves a reader nothing to follow a reference by is a `border-*` warning. An example is references to lines on a border that prints no line numbers. The pages still draw.
- `iec` draws the IEC symbols, and `us` the ANSI symbols (#183). [style: symbol_set]
- `Style.labels` places three texts and says how a sensor's leads print (#183, #224). A wire number stands over the middle of its run, never in a break of the line. `us` takes the first value of each setting but `leads`, and `iec` differs only in `terminals="split"`. A text that a setting crowds still draws, and its placement reports it. [style: labels]
  - `upright_numbers`: `"turned"` to read up the line, or `"level"`. The texts at a page cut of an upright line follow it (#249).
  - `upright_pins`: `"left"` or `"right"` of the line. The wire number takes the other side.
  - `terminals`: `"joined"` (`X2-1`) or `"split"`.
  - `leads`: how a pin on a sensor's connector prints, `"colour"` (`BK`), `"pin"` (`4`) or `"both"` (`4 BK`). Both presets print both, the default since Sam ruled on 2026-12-18 that each lead of a cordset prints its pin and its colour (Sam, #224, #235). A sensor's symbol and its return stub print a pin as the lead that it sits on. The wire list prints the colour with every setting (#224).
- The grid draws with the look of eight principles, and both presets have the look (#184, #189). A style that breaks a principle warns `look-principle`. An ANSI terminal is an open circle with no slash, and a description prints as typed. The pole pitch is a separate value of 2 units, and the lines of a symbol stand further apart when the names of its pins need it (#245). `Look` holds these relations. [style: look]
  - a line gap of 3 units;
  - a pen of a thirtieth of the gap;
  - a filled mark of 4 pens and an open mark of 5 pens;
  - text of 6, 7 and 8 pt.
- `Style.line` says which pen each kind of line takes, and `Style.text` which size and weight each kind of text takes (Sam, #242, #261). [style: look]
  - A connected line never changes its pen along the way. So every wire, every line of a symbol, every stub of a spare core and every unused row of a ZIPLink uses one pen.
  - A mark around a line or across it uses two thirds of that pen: a cable's capsule, a core's slash and a dashed link.
  - A device's tag is 8 pt bold. No other text on the drawing is bold. A reference and a pin with its device, such as `R3:2`, are not tags.
  - A cable's tag is 7 pt.
- The ANSI pilot light is a small ring with four short diagonal rays, and a color letter inside it. An illuminated pushbutton has one tag on the button and the lamp, and no link between them. A selector contact is the pushbutton's posts and bridge with a lever, tagged once, with the position written at the lever and the position that closes the contact written under it. A spring return is written in words beside the tag. The IEC set may draw the IEC triangle. ferrule invents no mark (Sam, #255). Not built. [style: symbols]
- A run of one location along a row has a dash-dot box that is labelled with the name of the location. The wires stay solid, and adjacent runs that line up share one box (Sam, #257). Not built (issue #211). [style: look]
- The ANSI fuse is a capped box. The IEC fuse is a box with the line through it (#184). [style: symbols]
- Each dashed line starts and ends on a full dash (#184). [style: look]
- A solid wire ends square. A free end, one that touches no other line, symbol or mark, stops half a pen short. The symbol or the stub at the end decides whether the end is free (#184, #189, #191). [style: look]
- Coil cross-references go under the coil (#60, #155). [style: cross_reference]
- `us` draws level pages: the rungs are horizontal, with L1 L2 L3 from the left (#159). `iec` draws upright pages: the power runs across the top and the circuits run down the page (#236, #243). The direction and the symbol set are two settings. A ladder with IEC symbols is a style that no preset has. [style: direction]
- A sheet is labelled "Sheet n" with no "of N", and an extra page is "Sheet 4.1" (#132, #156, #172). [style: sheet_label]
- Sheets are ANSI B, landscape (#128). [style: sheet]
- A block's figures go at the right edge (#158). [style: figures]
- A name of several lines goes beside a bracket (#149). [style: names]
- Earth pins are stubs to an earth mark (#150). [style: earth]

## T16 Process

- A new decision takes the next history number and is then folded in here. [process]
- Open faults, and decided work that is not built, are GitHub issues. These docs keep the rulings, the limits and the open questions. A pull request that fixes an issue closes it with "Closes #N". [process]
- The live view and the CLICK I/O work are tabled. The next stage is to replicate reference drawings and ask advisors to compare ours with the original (Sam, 2026-12-18, #258). [process]
- Tumbler is the answer key. Ask Sam about shop practice. [process]
- The test oracle reads the grid by identity. `grid.nets.check` compares the grid's nets with the build's wires, a test per cell checks `draw`, and one check of the SVG's geometry stays on Tumbler (#167, #186). `package()` runs the check of the nets on every page that it returns (#259). [process]

## Not built

- Calculations return facts and Options, and an agent picks (#24).
- `ferrule init` asks a few questions, previews each style in the terminal and writes the preset (#173). Its questions and its preview are not decided (#234).
- A check of a terminal's current against the amps of its part, and fuse and disconnect terminals with two sides (#232).
- A project setting that limits jumper bars to the sizes that a shop stocks, and "never cut a bar" (#87, #232).
- The 11-position ZIPLink cable ZL-C0-CBL11, for the CLICK cards with 11 terminals such as the C0-04AD-1. It takes each of positions 1 to 9 to two module terminals, and that needs a ruling (#29, #227, #233).
- The page draws a pigtail, with a capsule on its leads (#229, #235).
- The word on a module terminal that no field wire uses (#235).
- A preset for a ladder with IEC symbols (#243). [style: direction]
- References as `/6.3`, the sheet and the column, on the upright pages of `iec` (#180, #243). [style: border]
- Contact images, which list every contact that a coil moves. Until then, a spare contact has no line under its coil (#236, #256, issue #208).
- The function text, the PLC box and the page text of `comment()` (#256, issues #209 and #210).
- Strip hardware: ground blocks that share the rail, separators, end covers, stops on the page, stocked bar lengths and the comb at the seam of two bars (#253, issue #212).
- The looks of a strip, a fuse block and a knife disconnect (#254), and the ANSI pilot light and selector (#255).
- The `Window` part of a current sensor (#252).
- The dash-dot box of a run of one location (#257, issue #211).
- NFPA 79 conductor colours (#48). [style: colours]
- Grid units and densities other than the ANSI unit and the normal density (#171, #176).
