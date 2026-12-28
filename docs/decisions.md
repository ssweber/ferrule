# Decisions

These are Sam's rulings that the code can't explain. Somebody who doesn't know them would get the code wrong. A ruling that belongs to one place in the code stands in the docstring there. Open questions and plans are GitHub issues.

To change a ruling, ask Sam, and change the line here in the same pull request.

## Language

- **A new word is rare.** It must name a role that many device types share, change a check or a calculation, and be impossible to write as a device type, a pin function or a lock entry. Sam has to agree. These were refused: `drive`, `indicate`, `monitor`, `signal`, `pair` and `via`.
- **`load`, `sense` and `feed` say what the wire is for.** A load wire runs something, a signal wire goes to an input that senses it, and a feed wire brings power to a point that passes it on. The word is `sense` and not `signal`, because a horn or a stack light is a signal too, and it is a load. A ground row ends with `feed` too. An input draws a little current too, but it stays `sense`, so that a sheet shows which rows run something and which ones only read a signal.
- **Every connection is stated.** A return that looks obvious is still an error when nobody wrote it, because the build would have to guess it.
- **The plain name of a timer is its timed contact.** A row writes a timer as it writes a relay. Only a device with timed contacts and instant ones needs `.timed` and `.contact`. The plain name is then an error that lists both. The plain name of a contactor stays its poles, also when it has a timer block.
- **A relay in a module has a name of its own.** `relays="R5..R8"` names the four relays of a module tagged R5-8, and a row writes R5 as it writes any relay. The page prints R5 at the coil and at the contact. The module stays one part on the BOM, and the wire list keeps its screws, `R5-8:5`.
- **There is no `.no` and no `.nc`.** Otherwise `PDS1` and `PDS1.no` would be two ways to write one contact. `~` picks the normally closed one.
- **A common terminal is a label, and not a pin function like `Return`.** The COM of a datasheet has no direction.
- **A `.pin()` never says which core or terminal its wire passes through.** One row feeds the shared core, and each device names the core.
- **The build never picks a cable core.** A row names it.
- **A row names a terminal or a bank, never a whole strip.** The build picks a terminal only inside a bank.
- **One written name in a row is one terminal.** The wire that arrives at `TB.A` and the wires that leave from it share the terminal while it has room, also at an `Or`. ferrule looks for a terminal with room for all of them on the joined banks too, before it splits them. While the wires fit, the page draws the name once, where the row writes it. When several field wires leave from one name, each gets a terminal of its own while the bank has a free one. The first of them shares the terminal of the wire that arrives, if there is one.
- **A wire that `power()`, `ret=`, `feed()` or `.pin()` lands on a bank takes the next terminal.** That is the first of the terminals with the fewest wires. ferrule counts the wires that come into the bank and the wires that leave it separately, so a feed can share the terminal of the first row. For example, a feed and three returns land on 1 (the feed and the first return), 2 and 3 of `Bank(4)`. The wires of `power()`, `ret=` and `.pin()` get their terminals after the rows that name the bank in `wire()`, field wires before panel wires. ferrule picks the number of a terminal, and the person who wires the panel picks the screw.
- **The feed of a bank gets its terminal before the wires that draw from the bank.** The wire of `feed(TB1.P)` lands on the first terminal of the bank, wherever the file writes the `feed()`. Several feeds land on the first, the second and so on. When the bank is full, a wire that draws from it goes to a joined bank or gets `strip-too-small`. A `feed()` from one bank to another feeds the second bank and draws from the first one. The lock, a row that names a terminal, and `.spare()` still come before a feed.
- **`TB1["6.."]` is the bank that holds terminal 6, and the build counts from 6 on.** The first wire of that name lands on 6 and each later one on the next terminal: the rows that name it in `power()` or `wire()`, then the returns of `ret=`, each in the order of the file, and the `.pin()` lines last. The name has one count, wherever the file writes it: a second block or a second `.pin()` with `TB1["6.."]` goes on where the first one stops. After the last terminal of the bank, the count goes on at the first. A terminal that the lock holds stays where it is. The page draws the bank as for `TB1.N`. On a strip with levels, `X1["6.2.."]` stays on level 2, because a jumper bar runs along one level.
- **Rows that end at one coil or one input get a warning, and its hint says to write an `Or`.** ferrule never joins the rows by itself, and the page draws them as written. Rows of several lines, such as those of a reversing pair, get no such warning. Neither do rows that end at the same terminals.
- **`power()` never starts at a switch in the middle of another row.** Name the point with `as`.
- **An earth rail is declared.** The build never works it out from the pins on it, because one wrong pin could then make a supply rail look like earth. A row from one earth rail that ends on another, `with power(SE): feed(PE)`, is a bond, because both are at ground. It gets only an info. Two rails still can't feed one terminal.
- **A ground line that passes a terminal or a core is a row of its own**, from the earth rail to the pin: `with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)`. Never write it as a fourth line in the `power()` of the phases, or as an `And` in the `.pin()`. `.pin(Earth, PE)` is for a ground wire straight to the bar. A row that grounds a line of a supply ends with `feed(PE)`.
- **A wire through the window of a sensor is one conductor.** The sensor is in the `wire()` header, as any device that the current passes through: `with power(L1, L2, L3), wire(CB3, GF1): load(M1)`. A `Window` joins nothing, so the wire has one number, one entry in the wire list and no screw at the sensor. The page draws a loop around the lines that pass.
- **A sensor in a `wire()` header goes around every line of the row, and a group in parentheses goes line by line.** The group has one entry for each line, as the cores of a cable have: `wire(CB1, (CT1, ..., ...))` puts CT1 around the first of three. `...` means that the line goes straight on, and it stands only in a group that has a sensor. A neutral is a line too: `with power(L1, N), wire((..., CT1))`. An `as` name never follows a sensor.
- **A ground-fault transformer goes around all lines of a circuit. A current transformer, a current switch and a transducer go around one line**, because the currents of all lines add up to about zero.
- **A connector that fixes which core carries which pin is a device that you mount**, such as a cordset. If a row chooses the core, it is a `Cable`.
- **A drawing never states which rows are a safety circuit.** Sam refused `safety=(1, 2)`. The class of the safety relay states its channels, such as S11 to S12, and the build compares the rows.
- **The keyword is `connector=`.** Sam refused "plug", "qd" and "connection". A plug is a relay in a socket.
- **A part that joins terminals keeps the notation of its place.** A comb between two banks is `J=Comb()`, in the order of the strip. The comb that ships with a module is `jumpered=True` on the `.pin()` of the module. A snubber is mounted on its coil. Sam refused a mount that names the terminals, such as `.mount(KN_COMB("3..4"))`.

## Parts

- **ferrule computes, and a person or an agent picks the part.** Types are generic. A maker's part is a subclass that anybody can write, and the classes in `ferrule.hardware.automationdirect` have no special treatment. No check names a part.
- **A part's facts stand in its class.** There is no parts file. The source of a rating is a comment beside it.
- **Types compose small primitives**, one or two levels deep and never over three. A type takes no keyword for each variant.
- **`labels` is a dict.** A string in the order of the pins would hide two labels that are swapped, and no check could tell.
- **An IO-Link sensor is a plain 3-wire or 4-wire sensor.** It gets no type of its own.
- **A load mounted across the pins of its host never connects the host.** An LED module on a coil stands beside the coil, so the coil still needs its own wires.
- **Standard figures come from a source.** Use a table that is published for free first, and a printed code book only when nobody publishes the number for free.

## Shop practice

- **0 V is never bonded through the earth pin of a device.** Earth pins land on PE ground terminals. A 0 V that is grounded on purpose is a fact to show, so it is an info.
- **Ground blocks share the DIN rail, and the build never bonds them to earth.** Land a wire on one to bond it.
- **Two jumper bars never join.** A comb in the screw clamps spans the seam.
- **Motor leads land on the overload**, with no terminal between.
- **Contactors that feed one motor meet in the panel**, and one set of wires goes out. The same holds for relay contacts that feed one lamp on the door. Switches on the machine each keep their own wire to the panel. A terminal, a cable core, one overload after both contactors, or a screw that a row names decides where the wires meet instead.
- **An `Or` merges its branches before what comes next in the row**, as in pyrung. So the branches join at the devices, and one wire goes on. Out on the machine, an info names the devices that are jumpered. For a wire from each, end each branch at the strip: `Or(And(LS1, TB.A), And(LS2, TB.A))`. Switches that have a row each still keep their own wires.
- **Signal wires land on the ZIPLink module.** Only the power leads of a sensor land on the common banks.
- **The panels are for internal use and not UL 508A listed.** So ferrule enters and checks no UL table. Control wire is 18 or 16 AWG. The checks assume copper.
- **The color of a wire is stated once, at the source.** A wire keeps it through contacts, fuses and terminals. It changes where the circuit does, such as after a power supply. An exception beside the wire number, as in `LS2("14", color="VIO")`, covers every wire with that number. An exception on a `.pin()` covers only the wires that this `.pin()` makes. A factory lead keeps its own color.
- **A line that feeds power loads and control loads has the power color.** The control color starts at the first point that feeds only control loads.
- **The page prints only the exceptions, and the wire list prints every color.** The page draws an exception with the slash of a cable core and the color beside it. The wire number stands alone in its usual place.
- **`gauge=` and `kind=` go where `color=` goes, and cover the same wires.** The page prints them after the color, beside the same slash: `/ ORG 14 AWG HIGH TEMP`. On a `Rail.supply()` they cover its circuit and its neutral, and no page prints them. An output of a power supply states them for its own circuit only.
- **The drawing states the gauge of a wire, and the lock has none.** Two gauges for one wire are an error. Two kinds are a warning, as two colors are.
- **The kind of a wire is any text, printed in capitals.**
- **A cable core and a factory lead keep what they are.** No `color=`, `gauge=` or `kind=` of a row or a supply reaches them, also when their marking is no color.
- **A supply that states no gauge or kind says nothing about the wire.** Where two supplies feed one wire, it has what one of them states. Two different gauges or kinds are a finding. When both supplies state a color for the wire and have none in common, that is a finding too. Two lines of one supply can meet with two colors, as they do behind a reversing contactor.
- **A part class names the kind of circuit that starts at a source**, as in `Source("DCM", circuit="drive_signal")`. A line of that name in `wire_colors` gives the circuit its color, and the rows say nothing. Any name is allowed, so a shop adds its own. With no line, a name of the shop's own changes no color, because NFPA 79 names none for these circuits. A name of ferrule's own kinds, as in `circuit="power"`, gives the circuit the color of that kind, with or without a table. A line that no part names gets a warning, because it can be a typing mistake. The lines `drive_signal` and `safety_signal` never get one.
- **The outputs of a safety relay keep the color of the supply that they switch.** Only its test outputs, such as S11, are a `safety_signal`.
- **Orange is for AC power from outside the panel**, as NFPA 79 13.2.4.1 says. An outside neutral is white with an orange stripe, and outside DC is orange with a blue stripe.
- **The user says which switch is the main one: `Disconnect("DISC1", main=True)`.** ferrule never guesses it, because two panels with the same wiring can have different main switches. What is still live with it off is orange, also a tap ahead of it. The main feed up to it keeps its normal color. The main feed is what comes in on the line side of the main switch. Without a main switch, only a supply that is declared under another panel is orange.
- **When the locations don't say which supply is from another panel, the colors stay empty and ferrule asks once.** Two supplies in one location are both of this panel, and a supply that is alone is never from another panel. The answer is the location of the supply, `color="ORG,WHT/ORG"` on it, or `main=True` on the main switch.
- **`color=` comes first, then the name of the circuit, and then the other lines of the table.**
- **The shop uses the colors that NFPA 79 allows as well as the ones it requires**: black for power, red for AC control and blue for DC control. Checks about colors only warn.
- **Transistor outputs, of a sensor or a PLC, are never wired in parallel.** Combine the sensors in the PLC program. Contacts may meet at a terminal.

## Checks

Some of these look like a missing check. They are not one.

- **A check that depends on which contacts are closed only warns.** It never changes a wire.
- **ferrule never says that a safety function is right.**
- **Rows from two contactors may meet**, even where closing one of them alone would short two phases. The build warns that the two must never be on at the same time.
- **Anything that can join two supplies is a short, wherever it happens.** It is an error when wires alone join them. When contacts or other parts stand between them, it is a warning, and there is none when one device or a mechanical interlock never lets the contacts close together. A part that only passes current, such as a surge arrester, is a load when it goes from a supply to a neutral, a minus or the earth. It gets no warning, unless a row brings it to a terminal. Where a wire brings the earth rail, a part that lands there has the error `earth-rail-circuit` instead. A resistor or a capacitor is never a short, because it limits the current. On a wire from the earth rail, it still has the error `earth-rail-circuit`.
- **A wrong terminal number inside an `Or` gives no finding.** The `Or` already says that its branches are one circuit.
- **A terminal that is marked as spare by mistake can hide a missing feed.**
- **Two supplies whose minus outputs are tied get only a note.** Panels often tie them on purpose.
- **The `reference-supply` check accepts either way round**, because a sinking card needs the other one. For the same reason, no check reads a DC side from `power()` and `ret=`.
- **A supply with no voltage builds, and gets an info.** Nothing then checks the loads on it.
- **The build works out no voltage between two supplies**, also when they state the same one, unless their minus outputs are one point. A load or an input between two supplies that no wire joins gets a warning. A high-leg delta is refused, because the build would have to guess.
- **An unused contact on a device that works needs no note.** An unused coil, supply pin or PLC point always does.
- **The note on a part with no rating is an info.** It gives no number when the build is in doubt.
- **One coil closes at a time, with every other load on.** The build warns when that takes more VA than the maker's inrush figure for the transformer. The VA on the nameplate is not the limit. A drawing never says which coils close together, so what all the coils take at once is only a note.
- **A list never leaves out a row in silence.** A strip with no part number still has its line on the BOM.
- **A wire to or from a PLC point is electronic I/O** under NFPA 79 12.6.4, also when an output drives the coil of a relay. So a wire thinner than 18 AWG can be right there.

## Drawings

- **The docs list only eight keys of `ferrule.toml`**: `style`, `sheet_size`, `sheet_layout`, `circuits`, `border`, `comments`, `draw_spares` and the table `wire_colors`. Every other key of the style works too, but it can change in any release.
- **The layout comes from the rows.** No place on a page is in a drawing file or in the lock. No setting is for one sheet or one wire.
- **Use the conventions that readers know.** ferrule invents no mark of its own. Its readers are small shops, integrators and maintenance engineers, and they trust a complete and plain package.
- **A page draws only what the build states.** It adds no earth to a shield.
- **A coil's contact list has a line for each contact**, each main pole included, with the pins as the part prints them. An unused contact has a line with no reference. The page never prints "spare" there.
- **A ground row right under the row of its motor stands beside the phases**, as the fourth line, and one oval holds the cores of the cable that the two rows share. Any other ground row is a block of its own, and it ends in the name and the place of the pin.
- **Two rows fed by one terminal share its symbol.** The later row taps a dot on the line just after the terminal. A row of a block that starts at a bank shares a symbol only with the other rows of that block.
- **A block that starts at a bank is a power line, and each terminal of the bank starts a wire.** The block starts at the name of the bank and the wire number, such as `TB1 / 7`, and each row passes the symbol of its own terminal. The block looks the same whether its feed is above it, below it or on another sheet. So a terminal can have two symbols on one sheet: one where a feed lands, and one where a row of the bank leaves. A block inside another one that goes on from the same line has no name of its own.
- **A block with `ret=` at a bank or a terminal ends at a power line too.** The line has the name of the strip and the wire number, such as `TB1 / 0vdc`, wherever its feed is. Each return goes straight across to it and passes the symbol of the terminal that its wire lands on. The returns never join before the line, because they are separate wires at separate screws. So two returns on one terminal show it twice.
- **A mechanical interlock is a dashed line with an open triangle**, from the poles of one contactor to the poles of the other, where the page draws the two joined at one motor or the same terminals. The point of the triangle is down on every page. The texts between the contactors interrupt the line. The description of the second contactor may wrap to more lines to leave room for it, and nothing else on the page makes room. When another device stands in the way of the line, the page draws no mark.
- **Two contactors that stand apart get no mark for their mechanical interlock**, because the author chose to draw them apart. They stand apart when another device is between them, when both are in one row, when their rows are not one after the other or end at different places, and when they are on two sheets. An info names the interlock and the two contactors, and says how to get the mark.
- **A row from a rail into a jumpered bank starts at the rail**, whichever terminal the row uses, on US and IEC pages. The jumper bar can feed that terminal, with no wire from the rail to it. The terminal list shows where each wire from the rail lands, and the jumper bar. The same holds for each branch of an `Or` and each row of a body. Each one leaves the rail at a dot and passes its own terminal, so no terminal looks as if another one feeds it. When several rows use one terminal, the first one draws it and the others split off after it.
- **A wired device that no row draws gets a small box** with its tag, its description and each wired pin. A wire from a row to such a pin ends at an arrow that names the pin, such as `R3-A1`. The box goes on the sheet of that row, or on the last sheet when no row is wired to the device. `show=` moves it.
- **A connected line keeps one width along its way.** So the width of a line never shows that it carries power.
- **Pages break between whole circuits and leave white space.** They are never balanced.
- **Only a field cable gets an oval**, because its cores need telling apart. A cordset has a molded connector.
- **A sensor's return in a field box is a short stub through the box's 0 V pin, and it ends in the name of the rail.** The drawing stays the same whatever stands at the right end of the row: a PLC input card, a load or the rail. A line under the row to the right rail is out, because an input card on the right would block it. A bus in a lane of its own, as some packages draw for a box with many ports, may come back later.
- **Each unused pin of a ZIPLink cable keeps its own line**, so that somebody can mark it up by hand.
- **No setting hides a `note=`.** It tells the person who wires the panel what to do.
- **A page prints no nickname from the PLC program.** The program owns the names of its I/O, and ferrule only reads them. A script can copy nicknames into `comment()`.
- **The text of a `comment()` prints once, by its own row.** It stands right of the return rail on a ladder page, and in a band along the foot of an upright page. In the band, each comment is centered under the first line of its row and ends halfway to the next path on either side, whether that path has a comment or not. The branches of a row are one path with it, and so are the lines of a part with several poles. Only one long word may reach past halfway.
- **On an upright page, a text about a wire reads along the wire, and a text about a device stays level.** Wire numbers and the names at a page cut turn. Tags, descriptions, PLC addresses, and the numbers of pins and terminals stay level. A style can turn the numbers of pins and terminals.
- **A description prints as it is typed.** Never change its case.
- **On a ladder page, the description of a device stands just under its pin numbers.** A short one never stands between two pin numbers, so the descriptions along a row line up. A symbol that reaches lower than its pin numbers, such as a float switch, has its description under the symbol.
- **A sheet is labeled "Sheet 4", with no "of 12".** A sheet that runs over makes pages 4, 4.1 and 4.2, and the later sheets keep their numbers.
- **The layout of a panel, the routing of its wires and pictures of its DIN rail are out of scope.** Cables are drawn on the schematic, with no harness sheet.
