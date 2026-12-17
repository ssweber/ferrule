# Decisions

What is decided or built now, by topic. A rule marked "(not built)" is decided but not yet in the code. The numbered entries that code and docs cite, with what each rejected and why, are in [decisions-history.md](decisions-history.md).

Tags: [engine] holds for every style. [style] is a drawing choice that is to become a setting of a style preset, and the word after the colon names that setting. `border`, `symbol_set` and `texts` are settings today. The two presets in code, `us` and `iec`, differ in each of them (#180, #183). [dsl] is the language, and [process] is how we work.

## T1 Principles and scope

- A drawing is a Python file of `with` blocks that reads like the drawing. [dsl]
- Every pin is connected by a row or a declaration, and the build never guesses one. [engine]
- Running the file only records, and the build resolves everything from the complete set. [engine]
- The order of rows, sheets and declarations never changes which pins share a point, or which findings the build reports. It may change a choice among equal answers until the lock holds it, where a thing is drawn, where a finding points, the comment that a channel's Name falls back to in the I/O list, and whether a `.mount()` call is `mount-late`, because you add to a device before you use it (#201, #211, #219). The build sorts devices, strips and cables by tag and rails by name. So the place where one of them is declared changes no choice among equal answers. Two devices with one tag keep the order of their declarations, and `duplicate-tag` reports them (#202). [engine]
- Every mistake is to be a finding with its `file:line` and a hint, and only a Python error is to stop a run (#163, not built). Today some mistakes stop the run before the build: an unknown part, pin, screw label, terminal or core, an option value that the type does not allow, a bank name that Python cannot use, a device or strip declared outside a Location block, and a `wire` outside a `power`. The run then prints one finding for the mistake and writes nothing. [engine]
- No check names a maker's part. [engine]
- Calculations return facts and Options, and an agent picks (not built). [engine]
- Panel layout and routing are out of scope. [process]

## T2 DSL words and grammar

- The language has fourteen words. A new word needs Sam's agreement and a rule in design §3. The device verb `.mount()` is the fourteenth (#216). `.via()` (#169) is to be the fifteenth when it is built. [dsl]
- A row is `with wire(...)`, listing the parts that current passes through, in order. [dsl]
- `power()` starts a circuit and never starts mid-row. [dsl]
- `as NAME` names a point that a later `power(NAME)` continues from. [dsl]
- `Or` and `And` are parallel and series contacts in one header. [dsl]
- `load()` ends on a consumer, `sense()` on an input, and `feed()` on a line side. [dsl]
- The plain name is the NO side, and `~` the NC contact (#161). [dsl]
- Part names come from the device's printed labels (#170). [dsl]
- An odd return is logic in the pin, `.pin("X2", And(~K1, DC_0V))` (#166, #175). [dsl]
- `.pin()` connects pins that no row reaches, and `.unused()` marks pins open on purpose. [dsl]
- `.pin()` and `.unused()` read a range of labels, such as `"1..4"`, and a range of indexed parts, such as `"ch[1..4]"`. A range counts up, includes both ends, and names only what the device has (#222). [dsl]
- A row names a screw, never a pyrung tag. [dsl]

## T3 Sheets, Project and locations

- A sheet is layout only. [dsl]
- Sheet 1 is the cover, and a stated `number=` anchors the sheets after it. [engine]
- `show=` places a block device, or it goes on its first sheet of use. [dsl]
- The numbering format is set in `Project(...)` (#73). The title-block data is to be set there too (#73, not built). [dsl]
- The style preset is to be set in pyproject.toml or ferrule.toml (#173, not built). [dsl]
- The lock holds no setting. [engine]
- Every device and strip is declared inside a Location block, and a cable outside one. [dsl]
- A rail declared inside a Location block is mounted there. A rail outside every block has no location, and that is no finding (#205). [dsl]

## T4 Devices, parts and pins

- Each part of a device has one of eight roles. [engine]
- A bare name means the part that the type marks as its default. [dsl]
- A contact set that no row uses needs `.unused()`. [engine]
- A device type states its own rules. [engine]
- A part that you can buy is a subclass of its device type. The class states `part`, `maker` and `catalog`, and the drawing declares the class (#209). [dsl]
- A subclass of a part class that sets its own `part` inherits `maker`, and states its own `catalog` or has none (#209). [dsl]
- A part class states its ratings on its parts, such as `draw=` on a `Load` or `per_point=` on a `Group`, and as class keyword values, such as `volts = "24vdc"`. A subclass that sets its own `part` inherits none of them. A subclass that keeps the part number keeps them, and a keyword value that it states raises `TypeError` (#210). [dsl]
- An agent that selects parts reads the user's module of part classes and writes a part class into the declaration. A part never bought before is a new class (#24, #210). [process]
- ferrule ships no shop's parts. `ferrule.hardware.automationdirect` is an example of a user's module of parts (#209). [process]
- The generic switches and relays use the markings of EN 50005, such as 13-14 for a first NO contact. A breaker's poles are 1-2, 3-4 and 5-6, and a fuse is 1-2. An overload and a contactor keep 1L1 to 6T3. A motor's leads are T1, T2 and T3, and its earth is PE, the protective earth. A supply's input is L and N, or L1, L2 and L3 with `phases=3`. The generic transformer is H1-H2 and X1-X2, and each winding takes one AC voltage. The labels of `Breaker`, `Fuse`, `HMI` and `Thermocouple`, the motor's PE, the single-phase input and the transformer's windings are marked unconfirmed, because no source in the repo shows them yet (#213 to #215). [dsl]
- A part class lists a transformer's taps in `primaries` and `secondaries`, each a map from a voltage to a `Tap`. A tap's link is a `Jumper`, because the shop fits it (#215). [dsl]
- The contactor coil's tolerance is one maker's figure, which the generic `Contactor` uses as its default. A part class restates its coil with `Load(tolerance=)` from its own sheet (#215). [engine]
- A drawing whose parts print other labels declares a stand-in class (#213). Its `labels` maps each pin that it renames, by the pin's name in the type, to the printed label, such as `labels = {"13": "1", "14": "2"}`. The stand-in restates no part. A key that no declaration has as a pin is the error `labels-pin`. A label that two keys give, or that is the name or the printed label of a pin that keeps its name, is the error `labels-twice`, and so is a key written twice. A name that `labels` renamed is an error that names the new label (#214). [dsl]
- A device screw takes two wires unless its type says otherwise (#108). [engine]
- A switching type lists in `moves` which part moves which (#165). [engine]
- An I/O card names its CPU with `cpu=`. [dsl]
- ferrule does not validate safety functions. [engine]

## T5 Fitting and mounting

- `.mount()` mounts devices on each other, in either direction, and calls add up. A positional device goes on the receiver, a keyword names a face, and a list is a stack, front to back (#216). [dsl]
- Two faces are interchangeable when neither has pins, both have one kind, and both are plugs or both are sockets. Several calls fill them in the order of the tags, so the order of the file picks no face (#218). [engine]
- When you list several devices in one call from the side that holds identical faces with pins, they fill those faces in the order of the type: `relays.mount(R5, R6, R7, R8)` (#216). One device for a choice of such faces is `mount-misfit`, from either side. A keyword holds its face in any call, and devices that a call fills by place take the faces that no keyword holds. Two calls that fill the same faces by place are `mount-misfit` (#218). [dsl]
- Inside a type, a face name such as `top:` names the part or pin of the device on that face. The text before a colon names a face only when the type has that face, and a name that could be read both ways raises `TypeError` (#217). [dsl]
- A mounted plug pin carries no wire. A wire drawn to it lands on the socket's pin (#216). [engine]
- A device's hosts are the devices that its plugs go into, so a block's host is the block below it (#218). [engine]
- A part class may mount its own accessories with `self.mount(...)` in `__post_init__` (#216). They ship with the part, and the BOM lists them after it with no quantity: "4 included with R5-8" (#220). [dsl]
- Any `ControlRelay` can plug into a socket: `ControlRelay("CR1").mount(RelaySocket())`. The socket is optional, and a slim relay is one part with none. A socket's screws carry the relay's pin names, so a wire end reads CR1:A1, and the socket draws no figure of its own (#220). [dsl]
- A socket that the drawing mounts has its own BOM line, tagged with the relay's tag (#220). [engine]
- `ControlRelay(...).mount(RelaySocket(), Suppressor())` puts a suppressor module in the socket. A `Suppressor` fits a socket's module face or a contactor's `coil_socket`, and its `volts=` feeds `volts-mismatch` (#220). [dsl]
- The card module is the one base whose screws differ from its relays' pins. `RS4N_DE` mounts four `RB105_DE()` relays, and rows name them on the base: `R5_8.coil[2]`, `R5_8.ch[2]` (#220). [dsl]
- The RS4N-DE is polarized (Sam, 2026-12-17). Page tREL-13 marks screws 5 to 8 + and 1 to 4 -, with a diode, and an LED with a resistor, across each coil. `RS4N_DE` has a polarized load, `suppressor[n]`, across the coil screws of each socket. The relay is not polarized (tREL-14), so `RB105_DE` marks nothing. Sam did not rule where the mark goes (#220). [engine]
- A device declared with no tag takes the tag of the one device that it is mounted with, and rows name its parts there. A device that is mounted only with devices that have no tag takes the tag that one of them took, so the suppressor in CR1's socket takes CR1. With no mate, several mates that could lend a tag, or only mates with no tag, it is `untagged` (#220). [dsl]
- A message names a device that borrows its tag as "CR1's RelaySocket". Code in a hint names a device with no tag of its own by a call of its type, such as `RelaySocket()` (#220). [engine]
- A finding about a device that a part class ships points at the line that declares the part (#220). [engine]
- When a plug and its socket have the same tag, each pin of the plug prints as the socket's screw under it, on the page and in every list: R5-8:5. A plug under its own tag keeps its pin names on the page. A socket under its own tag is in use when its plug is (#220). [engine]
- Devices mounted on each other in a cycle are `mount-cycle` (#216, #218). [engine]
- Rows name a block's parts on its host, as `M1.aux[2]`. [dsl]
- Add to a device before you use it. A `.mount()` that puts a plug into a socket of a device that a row, a `.pin()` or an `.unused()` has used is `mount-late`. The device that plugs in may be used first (#219). [dsl]
- A block's part is moved by what moves its family on the host, and draws as the host's part (#160). The block's own `moves` hold on the host too, so `coil[2]` moves `ch[2]` on R5-8 (#220). [engine]
- A mount or a jumper ties pins but does not place them. [engine]
- A mounted device connects its host's pin only when it leads past the host. It leads past the host when it has a Source pin on that pin, or when one of its poles leads to a pin outside the host that has a wire or needs one. A fitted load, such as an LED module or a suppressor across a coil, never connects the host's pin. A pole that leads past the host to a spare pin leaves the host's pin spare (#207). [engine]
- The build closes every tie before it judges any pin or `ret=`. The ties are mounting, a device's jumper and a `Joins`. Pins that ties connect, also through other pins, are judged as one pin. Two `Joins` that share a pin act as one `Joins` (#200). [engine]

## T6 Points, wires and numbering

- A wire number belongs to the point, not the wire. [engine]
- A point's id is its first Source pin. A point with none takes its first rail or supply output whose id no other rail or supply output has, then its first pin. A rail and a supply output with one name have two ids. Pins sort by device tag, then by their place in the device's type (#202, #208). [engine]
- The ids of points, wires and their ends are typed values of `ferrule.ids`, such as `PinId("R1", "A1")` and `RailId("L1")`. Two ids of different kinds are never equal, even when they print alike. `str()` prints an id as the wire list writes it, and ids sort by that text. The resolve layer holds typed ids. The built project holds a typed id for each point, each wire and each end of a wire, and for the pins and rails of each point. `as_dict()` prints each id as its text. No reader parses an id's text. A reader matches on the id's class, and reads the text only to print it or to read a `[terminals]` key of the lock. `BuiltPart.pins` holds the names of the pins in the device's type (#208). [engine]
- A colon in a rail name, a supply output name, a device, strip or cable tag, a pin name in a type, or the marking of a terminal or a core is a `name-colon` warning, and the build keeps the name as written. The warning on a pin name or a marking points at the class body, the strip or the cable that declares it, once for each declaration. A pin that `define()` makes has its warning at each device's declaration. The lock can't key an entry by a pin whose name has a colon. So the build writes no number and no chain for it, and the number of its point can change from one build to the next. A `[numbers]`, `[gauges]` or `[chains]` key written by hand on such a pin is `lock-stale`. The build checks a supply output's name where a row in `power()`, a `ret=` or a `.pin()` uses it, so it reads the part that the row's verb names. A rail name that is not text is a `rail-name` error, with a stand-in such as `<1>` (#208). [engine]
- Derived numbers count up and never fill a gap. [style]
- Extra wires on a screw chain device to device. [engine]
- Once the lock holds a chain, reordering the rows does not change it (#177). [engine]

## T7 The lock and commands

- The lock holds numbers, terminal picks, chains and hand-set gauges, and the build only adds to it (#177). [engine]
- The build follows a locked chain, or chains by the rows and warns `lock-chain` (#177). [engine]
- The lock file is text. The build reads each key and screw of `[numbers]`, `[gauges]` and `[chains]` as a `PinId`, with `ids.pin_key`, which splits it at its last colon. The build reads each `[terminals]` key once, against the drawing. The build pairs a stale `[terminals]` key with a wire only by a device pin that the key names. When two ends of the drawing print the same text, that text names neither of them. Neither does a text that is part of a longer end in the key (#208). [engine]
- `ferrule build` always writes. An error exits non-zero, marks the output not clean and leaves the lock alone (#174). [engine]
- `ferrule build` writes nothing when a mistake stops the run before the build (T1). [engine]
- The BOM reads the Maker and Description columns from the part's class, and its Type column names the generic type (#209). [engine]
- The PLC program owns the name of each I/O point. The build reads the CLICK nickname file that `--nicknames` or `nicknames=` names, and joins it to the channels by the address that each Input, Through or Source part states with `address=`. A part keeps its address as the type writes it, and only the join reads it as a CLICK address. The I/O list's Name column holds the nickname, else the first `comment()` among the rows that name the channel, else the devices' descriptions (#211). [engine]
- The BOM has a line with an empty part for each strip, the bars of each bank and each cable (#204). [engine]
- In the field connection list, a rail is in the location of its block (#205). A wire to a rail with no location and no Source pin, such as an incoming line declared outside every block, is listed under its other end, with an empty Far location (#204). [engine]
- The terminal list names a terminal's jumper bars in a Jumper column, such as "to TB4:3", on its first row (#204, #205). The bars cover the whole bank, spares too, as the BOM orders them (#198). The Wire column holds only wire numbers. [engine]

## T8 Returns

- `ret=` names the return of a block. It is a fallback: it lands a wire on each Return pin that a row of the block reaches and nothing else places, and it never removes a connection (#15, #84, #175). A row reaches the Return pins of the part that a `load()` ends it on. A row whose `wire()` header passes through a part of a device also reaches the Return pins that no part of the device holds, such as BU of a prox. [engine]
- Pins that mounting, a jumper or a `Joins` ties together are judged as one pin, and they get one `ret=` wire at most. Two `ret=` on two pins of one group name one point (#200). When a row places a pin of the group, the pin stays on the row's point, `ret=` lands no wire, and the build reports nothing (#66). When a `.pin()` puts a pin of the group on another point, the pin stays there, and the build reports `pin-two-points`, or `linked-apart` for a jumpered run. Two `ret=` on different points, or a Source pin of the group on another point, land no wire, and the build reports `ret-two-points`. [engine]
- A nested `power()` with its own `ret=` replaces the outer one for its own rows. A nested one-line `power()` without `ret=` keeps the outer one. A nested `power()` of two or three lines does not inherit it, and `ret=` on such a block is the error `ret-lines` (#84). [dsl]
- A Return pin that no part holds draws as a stub under its symbol, off the signal path. The stub ends at the screws that its wires land on and the name of its point (#175, #179). [style]
- Each screw, pin or core that a sheet names is the one that the build lands the wire on (#179). [style]
- A rail's name gives a strip's terminal or a cable's core, such as `TB-8 / N1`, when each line on the page that lands on that strip or cable lands on that one screw. On a bank whose first terminal that the page has not drawn yet has a bar into it, it gives the terminal that the bar comes from, such as `TB-6 / P` (#198). Otherwise it gives the tag alone, such as `TB / P`. It gives a device's pin only when the device has several screws on the point (#179). [style]

## T9 Earth, supplies and bonds

- The earth rail is declared. Earth pins land only on it. Shield pins and supply outputs may land on it too (#74). [engine]
- A supply output pinned to earth is a bond, not a short. [engine]
- Two sources on one point are an error, except shared DC minus outputs and the screws of one output that the supply joins inside (#111). [engine]
- `Rail.supply(...)` is the only way to state a rail's voltage. [dsl]
- A load with the same supply on every pin is `same-supply`. The loads under one tag on the same points get one finding that names each of them, such as a coil and the diode beside it. The check does not walk from a load through a load in parallel with it (#221). [engine]
- A Supply pin is never connected unless a row or a `.pin()` connects it (#175). [engine]

## T10 Strips and terminals

- A terminal is in a circuit only if a row names it. [dsl]
- A terminal takes the number of wires that `wires=` allows, two by default. Taking the number from a strip part's rating is not built (#168). More wires than that is to be a warning (#168, not built). Today it is the error `terminal-full`. [engine]
- Different circuits on one terminal are `rows-joined`. [engine]
- The build picks terminals left to right in source order. Sam has not ruled on this order, and design §12 keeps it open. [engine]
- `TB.unused()` marks a terminal with one side empty on purpose. [dsl]
- A strip item takes no `part=` keyword. A strip part is to be a part class that states its wire spots, levels, jumpers and amps (#87, #209, not built). [dsl]
- The jumper bars of a bank are wires of the kind `bar` that the build derives after the picks. They chain the terminals that wires end at, each to the next in the strip's order, so a spare between two of them is under a bar. Sam ruled the chain of adjacent terminals in marking order, and that the jumper bars cover the whole bank, which the BOM is to size from the whole bank. The bars of the build stay along the used run, the build's choice: they are the connections that a page draws and checks, and the spares past the last used terminal carry no wire. A wire on a full bank's own pin, such as TB:P, takes a bar from the last terminal, since the pin stands for the terminal that the bank lacks (the orchestrator's choice). They have no number, the lock holds none, the wire list leaves them out, and the BOM is to list them as jumper bar parts. A wire that a row draws between two of them does not stand for a bar, which runs beside it with an id that ends in `#bar` (#198). [engine]
- PLC I/O lands on ZIPLink modules (#29, not built). [process]
- A breakout such as a ZIPLink is written with `.via()` (#169, not built). [dsl]

## T11 Cables and ports

- A row names a cable core as it names a terminal. [dsl]
- The build never picks a core. [engine]
- Cables are drawn on the schematic, with no harness sheet; no WireViz export for now (#194). [render]

## T12 Findings and checks

- A finding is an error, a warning or an info, printed like pyrung's diagnostics. [engine]
- A check that depends on contact state only warns. [engine]
- `.pin()`s that disagree with each other connect nothing. [engine]
- An empty `power()` block is a warning (#162). [engine]
- A wired channel with no nickname warns `io-unnamed`. A nickname on the address of a channel that no row wires warns `nickname-unwired`. A nickname on an address that no channel states is not checked. An address that two channels state joins neither, and warns `address-twice` (#211). A mistake in the nickname file is a `nickname-file` warning at its line (#211). [engine]
- `Load(polarized=True)` marks a part that takes + on its pins without a function and - on its Return pins. A part with its + pin on the - side of a DC voltage and its Return pin on the + side is the error `polarity`. DC supply outputs give a side, and so do the lines and the neutral of one DC `Rail.supply()`: the neutral is at 0 V, so the lines are + (Sam). AC, a rail with no voltage, two rails at one voltage, and the rails of two supplies give no side. `power()` and `ret=` never give one (#220). The finding also names each other load across the same two points: "K.suppressor[2], across K.coil[2], takes + on K:6 ..." (#221). [engine]
- An `Or` with one point or rail as two branches warns (`branch-twice`), and so does an `Or` whose every branch is only terminals or cores (`or-always-closed`). Both build and draw as written. A branch of terminals beside a branch with a part stays the error `bypassed` (#96, #181). [engine]

## T13 Calculations and data

- Standards data comes from files that cite their sources. A part's ratings are on its part class, with a comment that names the sheet and the page (#113, #210). [process]
- A declaration's keyword replaces the part class's value, and a different value is the warning `rating-differs`. Two part classes with one part number are the warning `part-twice`, and so is a rating on a part of a subclass that keeps the part number (#210). [engine]
- Every voltage is text, such as `"24vac"`. [dsl]
- A part's tolerance must hold the supply's swing. [engine]
- Each supply totals its loads, all on at once. [engine]
- An unusable stated value is `Unusable`, never `None`. [engine]

## T14 Drawing: the engine

- Layout derives from the rows, never from coordinates. [engine]
- A sheet is a scene of plain shapes, and symbols are keyed by `symbol=`. [engine]
- The build gives every part a symbol that the sets list. A `symbol=` that they do not list becomes `box`, with the `symbol-unknown` warning, and `box` is a name that a type can write (#182). [engine]
- Every ladder sheet is drawn from a grid of cells (#185, #189). Two cells side by side join when each has the side that faces the other open, and nothing else joins. A cell where two lines cross is a crossing, the only cell of two nets, so a join of four lines is two tees (#192). The layout that drew each sheet before #189 is deleted. A decision about that layout holds for the grid only where this file or `docs/grid.md` says so. [engine]
- The grid draws a line only where the build joins both ends. [engine]
- A column is shared by every row of a sheet. An upright line runs only in a lane, and a symbol stands only in a symbol column (#187). [engine]
- A row that a block outside it starts from ends at arrows. A row of one line keeps its arrow on its line when nothing else ends there. A row of several lines, or a row with a body, has a track of its own under it for each arrow (#188). [engine]
- A row whose header alone is taller than a page is the error `row-not-drawn`. A block whose sources and first load are taller than a page is `block-too-tall`. The rest of the page draws (#156, #189). [engine]
- `ferrule check` and `ferrule build` draw every page and print its findings after the build's: `row-not-drawn`, `block-too-tall`, `earth-not-drawn`, `look-principle`, the warnings `page-crowded` and `block-split-between-rows`, and the `border-*` warnings (#154, #180, #189, #195). [engine]
- The cut decides the pages of a sheet from its grid. It cuts between two tracks, and between two columns when a page is too wide. #189 replaced the rule of #156 that pages are decided from heights alone. [engine]
- Pages fill in source order, with no balancing. A top-level block that fits on a page is never split. A taller one breaks only at a boundary of the block tree: before or after a nested `power()` block, or between children that draw different `Group`s of a type, comparing each with the nearest earlier child that draws a group. The largest boundaries come first, and a piece still too tall breaks at its own. No page ends after a heading alone, or after the heading of a block and its first row alone. A block with no boundary breaks between rows, and the innermost block or row that holds the break gets one warning `block-split-between-rows`, which lists the pages and names each line to split at (#195, Sam). [engine]
- A block device's figure comes from the side lists of its type. [engine]
- Each page whose rows draw a terminal of a block device draws the terminal's piece: its `Group`, or the device's terminals that are in no group. So a device can have a figure on several pages. A reference to a terminal of a figure, under a box, after a rail's name or in a `rest:` note, lists every figure that draws it, in the order of the pages. A `show=` adds a place for a figure and takes none from the rows. The zone at a terminal names the first row on the figure's own page that draws the pin, or else the first row in the package (#206, amends #158, Sam). [engine]
- Several parts of a block device can take a line in at one pin, such as V1 of a PLC's outputs. Each wire into the pin is drawn once on the sheet, by the topmost row that brings that wire in (#175, #189, #190). A lower row that brings in the same wire draws no pin there and no line into it, and nothing on it refers to the row above. A row that brings in another wire, such as one from a terminal, draws its own. Only a pin that several parts take a line in at follows this rule. At any other pin, each header that names the pin draws it. The composer decides this from the build's wires, before the cut, and no step takes a line away after it. A span on a later page draws no line into the pin unless one of its rows is the topmost that brings a wire in. [engine]
- The check has one rule for the ends of wires: each end that a port draws, by `Port.wire` or `Port.wires`, is on that port's net, and every wire and bar that the sheet draws (`BuiltWire.sheets`) is held whole by one net, once. A bank's terminals are asked for by its bars, with no clause of their own. A name that lists a terminal of a bank says which terminal the bank's line comes from or gives, so a name that carries a bar and lists a terminal of its strip lists one of the bar's two ends. A name that lists the bar's other end still passes, and a name of the point that lists no terminal holds any terminal that the page does not draw, so past that one rule bars are checked at the level of the point. The pin that a block starts from is asked for by itself, because a name of its point would hold the wires that leave it, except a supply output on a named rail and a bank that no wire ends at (#190, #196, #197, #198, Sam). [engine]
- Each end of a wire records the places in the file that put it there, and a wire is drawn on the sheets of those places (`BuiltWire.places`, `BuiltWire.sheets`). A `power()`, a row, an end or a `ret=` is a place of its sheet. A `.pin()` is on no sheet, so it is drawn with the rows that name its own pin on a line of a part. An end that comes from an `as` name is on the block whose `as` names it too, and an end at a device's screw that the file names is on the rows of the same sheet that name that pin. A bar is on the places of the wires' ends at the terminal that it runs into. No row names an earth pin, a Return pin that no part holds or a pin that only a block's figure draws, so a wire that only a `.pin()` asks for to one lists no sheet, and a stub or the figure draws it. The stamps run only the wires of the sheet on its links, though the ports where another sheet's wire starts and ends still list it, and the check asks for a terminal by a port where a place of the sheet puts an end at it (#199). [engine]
- A bank pin that a wire ends at, because the bank was full, is a screw of the page, drawn once and printed `TB:P` as the wire list writes it. A bank pin that no wire ends at is never a cell: a block from it starts at a name of the bank's rail, fed or not, and the check asks for no cell of it. `grid.screws` holds the one rule that the composer and the check ask (#197, Sam). A block from a bank draws the trunk that the bars say: its line comes from the first terminal that it or a block inside it picks, or by the bar from the terminal before, at that terminal's cell or at a name of it, as `TB-6 / P` (#198). [engine]
- The parts of a block device on rows that follow each other on a page are one box, a span (#158, #190). A span is a run of heads, which rows start from, or of ends, where rows end, in one column. A part in the middle of a row never joins one. The composer makes the span in the grid, and a page break splits it. [engine]
- The lines of a page sit in groups of part, point and wire with the ids of the build. A link that several wires run along belongs to the wire with the shortest run on the whole sheet, counted in links, and to the smallest id of those (#136, #189, #191, #192). [engine]
- Each cell owns two links, east and south, and reads west and north from its neighbours. A link has the point of its line and the wires that run along it. Compose sets the links, and a link set twice is set once. A crossing, where a level line and an upright line both run through a cell, is the only cell of two nets, and no glyph stands on one. Junction dots are derived. Compose chains no line, since a step drawn twice is one link (#192 supersedes #191 on this). Each wire is stamped on the shortest way along the links of its point, with the names of the point as one place, found by an exact search, and no later step infers a wire or a point from where lines run (#191, #192, Sam). [engine]

## T15 Drawing: style defaults

- Drawing styles are settings applied at emission (#159). [style]
- Styles follow existing conventions, never new ones (#171). [process]
- A build with no style preset draws `us` (#180). [engine]
- Text is Helvetica. The PDF package uses the standard Helvetica of PDF and embeds no font. The SVG names Helvetica, its copies, then fonts with Arial's widths (#212). [engine]
- `ferrule init` is to ask a few questions, preview each style in the terminal and write the preset into pyproject.toml or ferrule.toml. A build with no preset is to say that it drew `us` (#173, not built). [engine]
- Each style preset has its own grid unit, and density changes only the gaps (#171). The unit and the gap counts are one record (#176). #176 also placed every line a whole number of units below the top rail and right of the left rail. That rule held for the layout, and the layout is deleted. The figure of a device drawn as a block is on the same grid, and its sizes are counts of the same record (#178). Only the ANSI unit and the normal density are built. [engine]
- Where two lines of a row cross, the level line hops over the upright one in a cell of its own (#185). So a rail never hops. On a figure, a jumper hops over each stub that it crosses (#176). [engine]
- How a line crosses another that it does not join is `Style.crossing`: `hop`, an arc of the level line, on the `us` preset, and `plain`, two straight lines with no dot, on the `iec` preset (#193, Sam). [style: look]
- Two presets are in code. `us` prints the zones and numbers the lines beside the left rail, and a reference names a line, `(6-06)`. `iec` prints the zones alone, and a reference names a zone, `(6-B-3)`. No place on a sheet depends on the border (#180). If a setting of the border leaves a reader nothing to follow a reference by, `package()` reports a `border-*` warning. An example is references to lines on a border that prints no line numbers. The pages still draw. [style: border]
- `iec` draws the IEC symbols, and `us` the ANSI symbols (#183). [style: symbol_set]
- `Style.texts` sets where the grid prints three texts (#183). A wire number stands over the middle of its run, and no setting puts it in a break of the line. An upright wire number is turned to read up its line (`upright_numbers="turned"`), or stays level (`"level"`). An upright pin name stands left of its line (`upright_pins="left"`), after the tag and before the line, or right of it (`"right"`), and the wire number stands on the other side. A terminal prints its strip and its screw as one text, `X2-1` (`terminals="joined"`), or the strip and the screw apart (`"split"`). `us` has the first value of each. `iec` differs in `terminals="split"`. A text that a setting crowds draws, and the placement reports it. Every page reads these settings (#189). [style: texts]
- The grid draws with the look of eight principles (#184). `Look` holds the relations: a line gap of 3 units, a pen of a thirtieth of it, a filled mark of 4 pens, an open mark of 5 pens and text sizes of 6, 7 and 8 pt. Every wire and every line of a symbol draw in that one pen, and no text on the drawing is bold. `looked()` works out each size, and both presets of `PRESETS` have the look (#189). A style that breaks a principle draws with a `look-principle` warning. With the look, an ANSI terminal is an open circle with no slash, and a description prints as it is typed. The pole pitch stays 2 units. It is a value of its own, separate from the look's line gap of 3 units. [style: look]
- The ANSI fuse with the look is a capped box. The IEC fuse is a box with the line through it (#184). [style: symbols]
- Each dashed line starts and ends on a full dash. The SVG writer fits the count of dashes to the length of each line (#184). [style: look]
- A solid wire ends square. A free end, one that touches no other line, symbol or mark, stops half a pen short, so that its cap ends where the line was placed. What draws the end decides whether it is free: a symbol says whether it puts ink at its pin, and a stub's far end says the same (#184, #189, #191). [style: look]
- Coil cross-references under the coil (#60, #155). [style: cross_reference]
- Horizontal rungs, L1 L2 L3 from the left. [style: orientation]
- "Sheet n", with no "of N" (#132), and "Sheet 4.1" for an extra page (#156, #172). [style: sheet_label]
- The build warns for each extra page, naming the row to split at (#172, not built). [engine]
- ANSI B sheets, landscape. [style: sheet]
- ANSI symbols on a grid of 0.1 inch (#176). [style: symbols]
- Block figures at the right edge. [style: figures]
- A name of several lines beside a bracket. [style: names]
- Earth pins as stubs to an earth mark. [style: earth]
- NFPA 79 conductor colours (not built). [style: colours]
- Sequential wire numbers. [style: numbering]

## T16 Process

- A new decision takes the next history number and is folded in here. [process]
- Tumbler is the answer key; ask Sam about shop practice. [process]
- Milestone 6 follows design §5, "Milestone 6 plan". Milestone 7 is the symbol library. Milestone 8 reads the I/O names from the CLICK nickname file, which pyrung reads and writes too, and has no TagMap export (#211). WireViz and uniwire are dropped for now (#194). [process]
- The test oracle reads the grid by identity. `grid.nets.check` compares the grid's nets with the build's wires, a test per cell checks `draw`, and one check of the SVG's geometry stays on Tumbler (#167, #186). [process]

## Open questions for Sam

- How does a row pick a selector's contact by its label (#170)?
- Which marking does a relay socket print, the NEMA number or the IEC name (#220)?
- How is `.via()` written (#169)?
- A row that names no strip or cable is a direct wire. Does a wire that leaves the panel that way need anything more?
