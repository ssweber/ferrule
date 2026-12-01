# Decisions

Each entry: what was decided, what was rejected, and why. Don't reverse one without adding a new entry here.

## Language shape

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 1 | Python DSL, pyrung-style `with` blocks | YAML/JSON format; drawing-first GUI as the source | Text reads like the drawing, diffs cleanly, agents write it well, pyrung users already know the shape. Drawing-first tools must infer meaning from geometry. |
| 2 | Header = path, body = what it feeds (pyrung's rung shape) | One flat call per row, `wire(a, b, end)` | Uniform with pyrung; the body is where loads and continuations go. |
| 3 | Always `with wire(...)`, never bare `wire(...)` | Mixing statement and block forms | One form to remember. A short wire still fits on one line. |
| 4 | `power()` names where a circuit starts, including subsets of lines and named points | Picking lines inside a wire header, `wire(L4, L12)` | A wire header holds only devices the current passes through. Choosing a start point is power's job. |
| 5 | Two ways to continue: nesting and named points (`as`) | `.continued()` / `continued()` | "Continue from the last wire written" is implicit and ambiguous at fan-outs. Python keeps `as` names after the block, so named points are explicit and work across sheets. |
| 6 | A nested `with wire` is a tee | A separate `branch()` | pyrung's branch is exactly a parallel path ANDed with its parent; nesting already says that. |
| 7 | Named points cross files by import (`from sheet3 import AIR_OK`) | String registry, `power("AIR_OK")` | A typo fails immediately instead of creating a silent new point; imports show cross-sheet links. |
| 8 | `with Sheet(...)` is layout only | Sheets as comments; sheets with electrical meaning | Comments can't feed the TOC, title blocks or cross-references. A sheet never changes a connection. |
| 9 | An empty body `...` is allowed only on a named wire whose name is used (by `power()`, or by `.pin()` since #66) | Requiring a load in every wire body | Needed for circuits that continue on another sheet (CALL_HEAT, HORN in Tumbler). |
| 34 | Two feeds into one point (a HAND/AUTO selector) are written as one header: `Or(Sel.hand, And(Breaker, Relay, Sel.auto))`. When part of a path is shared with another row, name the point after it and start the branch there: `Or(Sel.hand, And(Feed, Relay, Sel.auto))`. A named point may appear only as the first element of an `Or` branch. | Two rows meeting at the common, which needs a looser empty-body rule (#9); merging by reusing an `as` name, which Python never shows the library; the selector's output as a Source with its feeds in the declaration, which hides the circuit from the sheet; contacts inside `power()` | The inline form needs no new rule. A shared prefix written twice trips "contact used twice", and allowing it would merge points silently. A named point merges only what was named. #9 stays as it is. |

## Vocabulary

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 10 | `load()` for anything that consumes power | `out()` | `out` is pyrung's word for setting a bit; in wiring the same verb would mean the opposite thing at the PLC. "Line side / load side" is familiar. |
| 11 | `sense()` for anything the PLC reads, digital or analog | `input()`; `land()` for everything; `load()` for inputs | `input` shadows a Python built-in. A separate verb separates signal from power at a glance, is checkable, and keeps inputs out of supply sizing. `land()` would lose the distinction. |
| 12 | Generic pin calls `.to() .ground() .shield() .across()`; all others named after the pin. *Superseded by #49.* | A growing set of named helper methods | Keeps the vocabulary fixed; the generic four match uniwire port functions. |
| 13 | Thirteen words total, with a written rule for adding one (twelve since #49) | Adding words per device kind (`drive`, `feed`, `indicate`, `monitor`, `signal`, `pair`, `.feeds()`) | Each rejected word was a device type, a pin call or an existing role in disguise. |
| 14 | Analog uses the same grammar: a thermocouple is a Source | A special `pair()` form | A signal is just another kind of potential. |
| 35 | `comment("...")` above a `power` or `wire` block, as in pyrung; the renderer puts it in the row's description column. Fourteen words. | Python `#` comments; a `desc=` argument on each block | Python comments can't be rendered. It's pyrung's word with pyrung's rules (attaches to the next block; two in a row is an error), so it adds no new idea. |
| 36 | `~` is the only way to say NC: plain name = the NO side, `~` = the NC side, for single contacts, form C changeovers and two-position selectors. Several contacts are indexed (`M1.aux[2]`, `~M1.aux[2]`). Selectors with three or more positions use `.pos("HAND")`. | `.no` / `.nc` part names | `.nc` invites `.no`, and then `PDS1` and `PDS1.no` are two ways to write the same thing. `~` already means this in pyrung. NO/NC stay pin names in the device definition. |
| 38 | `.unused(...)`: a fifth generic pin call for pins left unconnected on purpose. Fifteen words. *Kept by #49 as one of two pin verbs.* | Allowing unconnected pins silently; a per-project ignore list | Real drawings have spare relay channels, unused cable cores and fitted-but-unused modules; without it #15 errors everywhere. It names a case every multi-pin device shares and changes checks (no error, counted as a spare). Earth pins refuse it. |
| 39 | `sense()` ends a row on any Input part: PLC inputs, a VFD's run inputs, a safety controller's inputs. The pyrung I/O-list check applies only to PLC addresses. Amends #11. | `load()` for non-PLC inputs; a separate word | A VFD forward input and a safety input are the same role as a PLC input: signal, not power, and kept out of supply sizing. |
| 40 | Location by block: `with MAIN:` around declarations, using the Location object itself. Declarations only; a device or strip outside any block is an error. Blocks can be reopened. Location is build (what exists and where); sheets and the map are hookup. | `location=` on every device (also kept as a second way); a lowercase `location()` function; a class per location | No new word. Names stay at module level, so rows don't change. Removes the silent "no location means main panel" default, which decided terminals by guess. A class adds namespacing and templates, held until a multi-machine example needs it. Kept in declarations rather than the map because the blocks frame the file: you see what you're building. |
| 41 | Mechanical links are a state table on each switching device: states, the drawn state, which contacts close in each. `~` = closed in the drawn state. Cam chart for selectors; declared blocks for modular operators; a mechanical interlock is its own device. | Per-device-kind link syntax; `.no`/`.nc`; links written in rows | One idea covers contactors, selectors, e-stops, overloads and interlocks. Defaults come from the device type, so most declarations write nothing. `~` matches the drafting convention (contacts drawn as on the shelf). |
| 42 | Accessories (suppressors, add-on aux blocks, timer modules) are devices fitted to a host with `fitted=[...]`: BOM lines whose pins connect straight to the host's, located with the host. | Declaring accessories as separate devices wired with rows; a pin call per accessory | They have no wires or terminals, so rows would invent connections. A list on the host reads like the part being ordered. Enables fit checks and aux-block Options. |
| 43 | A row lands on the physical point (`PLC1.x[1]`), never on a pyrung nickname (`x_DoorClosed`) | `sense(x_DoorClosed)` with pyrung tags imported | You land a wire on a screw, not a name. The nickname belongs to the logic; linking the two is the I/O-list check's job. |
| 45 | Configured devices (motor lead joins, transformer links) are declaration options from which the device derives its internal jumpers | Writing the jumpers as connections | The joins follow from the voltage; deriving them lets a check compare them with the supply. Sam's earlier netlist attempt wrote them by hand. |
| 46 | Supplied jumpers on symmetric contacts: the declaration names the common side and the linked pins; missing links are derived | A fixed common side in the device definition | The RS4N-DE marks no COM: the builder chooses by where the jumpers go (Tumbler used 13–15, an earlier design the 9 row). |
| 47 | Safety pairing is declared on the device (`safety=(1, 2)`); inputs and test outputs are derived from rows; checks are consistency warnings | Declaring pairs on the controller; importing the controller's configuration; exporting a configuration table | The pair is a fact about how the device is used. Declaring it on the controller would duplicate the wiring. Sam's configurations are simple enough to do by hand. ferrule doesn't validate safety functions. |
| 49 | One pin verb, `.pin(what, point)` or `.pin({...})`, plus `.unused()`. `what` is a pin function (Return, Supply, Earth, Shield), a screw label, a range, a part name or a tuple; a label overrides its function. Twelve words. Supersedes #12. | Methods named after each pin (`.neg()`, `.c1()`, `.coil_to()`); `.to() .ground() .shield() .across()`; a `Common` function | Per-pin methods grow with every device type: the two spikes needed dozens. Functions let a declaration pin a return without knowing the screw label. A datasheet COM has no direction, so it is a label, not a function. `.across()` was only for suppressors, which are `fitted=` (#42). |
| 50 | Mistakes are findings collected into one report; recording stops only on a Python error | Raising at the first mistake | Sam: review wants every problem at once, as a checker would mark up a drawing. The Fable spike showed the grammar mistakes fit the findings model. |
| 51 | Supply names are declared by labelling the supply's output, `PWS1.pos("24vdc")`; every wire on a rail point carries the rail's name | Device types inventing rail names; numbering rail branches | Sam: in SkyCAD every terminal fed from 24vac-A *is* 24vac-A. A name typed by the device type would be a guess. Uses the existing label call, no new word. |
| 52 | The other side of a used contact set is a spare without declaring it; a contact set no row uses still needs `.unused()` | `.unused()` for every unwired contact side | Sam. Both spikes flagged OL1's 97–98 next to a wired 95–96; that is how devices come, not a mistake. |
| 53 | Drop the "wire label used only once" check | Keeping it | Numbers belong to points (#18), so a number written once is normal. Found by the Fable spike. |
| 54 | Comms links are cables with port ends: `Cable("eth1", "Cat6 patch", ends=(PLC1.ethernet, HMI1.ethernet))`. Amends #23. | A pin-to-pin call `PLC1.rs485(VFD1.rs485)`; links in the lock | One way to write every cable. The lock never adds a connection. |
| 55 | Device classes are a tool, not a spec: they provide pins, parts with kinds, a state table if they switch, and the part the bare name means. Everything else is optional, and a check missing its data reports "not checked". | A complete device schema up front (uniwire's direction) | Sam: anyone should be able to add a device in a few lines, and extend it with something we hadn't thought of. |
| 56 | The build produces a built project, plain serialisable data, which every output reads. Extensions add facts and findings over it, never connections. | Exporters reading the recorder or the Python objects | One interface keeps exporters independent and testable. Extensions can't change what was wired. |

## The lock

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 57 | `ferrule.lock` (TOML) replaces the map: it holds every assignment, derived or set by hand, keyed by pins. The three levels are sheets, declarations and the lock. Amends #16, #17, #18, #21, #44. | A Python WireMap; a separate map file plus a freeze list | One file for both the derived and the hand-set values, so there is nothing to keep in step. A Python map would be the tool editing code. Factory lead colours move to declarations (`leads=`), since they come with the part. |
| 58 | The build only adds to the lock; hand edits are checked against the sheets; deleting an entry or `ferrule unlock` re-derives it | Re-deriving on every build; forbidding hand edits | Numbers on a built panel must not move. Floor redlines are real and go straight into the lock. |
| 59 | Locked is not issued: every build writes the lock; `ferrule issue "Rev B"` refuses on failing checks, stamps the revision and tags the commit. "As built" is a revision. *Amended by #72: only a `ferrule build` without errors writes the lock.* | A separate built flag (SkyCAD's "Built") | Revisions give revision clouds and reprint-only-changed markers for free. |
| 72 | `ferrule check` runs the build, reports the findings and writes no file. `ferrule build` does the same. When the build finds no error, it then adds new numbers to the lock and writes the outputs. With an error, it writes nothing. Amends #59. A derived number is keyed by the pin end of its point's first wire. The build numbers in source order after the highest number in the rows and the lock, and never fills a gap. | One command with a `--dry-run` flag; writing the lock when the build finds an error; reusing the numbers of deleted rows | A check that writes nothing is safe to run anywhere, such as in CI. A build with an error could lock numbers on points that the error left wrong. A reused number could give two wires the same marker in one panel's history. |
| 73 | Settings that describe the drawing package live in the drawing file, in one `Project("Tumbler", numbering="sequential")` declaration: the numbering format (#67) now, title-block data later. Run options such as `--strict` and `--out` stay on the command line. `Project` is a plain call with keyword options, like `Location`. Without one, the name is the file's stem and numbering is sequential. The lock holds numbers only. `Project` is a declaration, not a sheet word, so the twelve words don't change. | The numbering format in the lock; a `ferrule.toml` | Sam. Deleting the lock lets the build derive numbers again, and it would also reset the format to the default. A `ferrule.toml` would be a second file format to learn and keep beside the drawing. |

## Drawing

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 60 | Drawn the way SkyCAD drew Tumbler: zone grid with sheet-row-column references; off-page arrows with the Python name, number and reference; coil cross-references under coils; modules as blocks with every terminal and jumper; terminals drawn inline plus a strip table; lead colours on field wires; dashed box per location. Layout comes from rows, never coordinates. | Line numbers (sheet×100+row) as in the Claude spike; arrows with the name only | It is what Sam's shop reads. The Python name on the arrow is the one thing SkyCAD lacked. |
| 61 | Returns: a right-hand rail for the usual return, labelled terminal and rail (`TB3 / 24vac-B`); a row with a different return ends at its own terminal symbol | A terminal on every row (SkyCAD); split rails; parallel right-hand rails | Sam: clean, and the odd one out stands out. A module usually shares one return, and another voltage usually gets its own sheet. |

## Explicitness

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 15 | Every pin must be connected somewhere, or it's an error | Inferring a 3-wire sensor's 0V lead, PLC commons, coil returns from the block | Unstated connections are guesses. "Stated elsewhere" (declaration, map) is fine; "unstated" is not. |
| 16 | Three levels: sheet, declarations, map (the lock since #57) | Everything inline on the row | Mirrors pyrung's tags / logic / TagMap; keeps sheets passing the glance test. |
| 17 | Wire numbers inline as `Device("13")` or in the map (the lock since #57) | Type-hint syntax; bare numbers between devices; `.info()` lists | Type-hint targets can't start with a digit. `Device("L6,L7,L8")` keeps the number beside the device the wire leaves. |
| 18 | A wire number belongs to the circuit point; freezing is per point (locking, #57) | Per-wire freezing (uniwire's current `marks --write`) | Matches SkyCAD's nets: new wires on a frozen point (e.g. another sensor on the 24 VDC bus) inherit its number. |

## Model

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 19 | Role belongs to the Part, not the Device | Device-level kinds | A contactor's coil is a Load and its contacts are Through; they appear on different sheets. |
| 20 | Five roles: Source, Through, Load, Input, Transform | More kinds per device family | Covers PLC I/O, VFDs, sensors, valves, transformers, analog. |
| 21 | Feed-through terminals come from Location, assigned in the map (the lock since #57) | Writing `TB2[1]` in rows | A sheet should mean the same whether a device is in the panel or the field. |
| 22 | Symbols per part kind; devices may be drawn as blocks | Symbol per device | Parts of one device are drawn in different places. |
| 23 | Comms as pin-to-pin calls; cable drawings via WireViz. *Amended by #54: cables with port ends.* | A comms sub-language | Not power paths; WireViz already does harnesses well. |
| 62 | A device mounted on another (an overload on its contactor) is `fitted=` to it but keeps its own tag; the point the mounting makes has no wire and no number | A separate keyword for series mounting; numbering the junction | Sam. Both spikes numbered C1→OL1 junctions that have no wire. |
| 63 | The second positional argument is the description; the catalog part is `part=`, which also picks the pins of family types (`Click(..., part="C0-10DD2E-D")`) | A model as the second argument for some types | Sam. One meaning everywhere; the description is what the drawing prints under the tag. |
| 64 | Each I/O card is its own device, listed in the rack's `slots=[...]`; rows use the rack's addresses (`PLC1.x[101]`); commons are pinned on the card | One rack device with dotted card pins (`"x1.C1..C4"`) | Sam. Each card is a BOM line with its own commons and supply pins; the lift's rack needed invented syntax without it. |
| 65 | Ports have numbered pins; a cordset is a `Cable` between two ports that joins pins by number; factory-wired parts fix their internal joins and cores; unused factory cores are spares; the build derives each row's physical route and reports a row no route can carry | Cordsets as wires with numbers; plug joins written in rows; labelling unused cores | The lift's sensors plug through cordsets into an M12 block. WireViz needed invented labels (loose1, loose2) for cores the block provides but nothing uses. |
| 66 | Switching on the return side: start the wire from the return rail, name its end with `as`, and pin the load's return to it (`K1.pin(Return, K1_RET)` in the sheet, after the block). Relaxes #9: a `.pin()` target counts as a use. | A nested `with pin(...)` block; a load allowed in a wire header with contacts after it; a way for rows to end on a rail | Sam: reuse what exists and relax one rule. Reading the wire from the rail gives the same connections, and the renderer still draws the contact after the coil. |
| 67 | The wire-number format is a project setting: sequential, or sheet-line with letter suffixes. *Set by `Project(..., numbering=...)` since #73.* | One fixed scheme | Sam's packages use both: Tumbler is sequential, the washer is sheet-line (20-1, 17-1A). |
| 68 | Cable types mark cores by colour or by printed number (1, 2, 3 plus GNYE earth) | Colours only | Sam: some cables are printed. The washer's VFD cable uses numbered black cores (BK3, BK4). |
| 69 | A shielded cable declares where its drain is grounded (`shield=`); a missing or two-ended shield ground is a warning | Grounding shields implicitly; a Shield pin call on every device | Sam: common. The washer's 4–20 mA pair (CAIT-1) is grounded at one end. |
| 70 | A bare device name in a row means the part that its type marks `default=True` for that verb. A type with one part needs no mark. Every other part is named. Parts are class attributes, or built in `define()` when they depend on the declaration. | Taking any single part of the kind the verb accepts, with no mark | Sam. Without a mark, `wire(MTR2)` would be legal and mean the motor's speed switch. On a glance it reads as the motor in series. With marks, a contactor is its coil in `load()` and its poles in `wire()`. |
| 71 | `single_phase=True` on a contactor with a fitted overload adds a jumper from the overload's 4T2 to the contactor's 5L3, and you give the starter two lines. A line-count mismatch suggests the option. | Writing the jumper in the row, which needs a way to say which line each part is on | Sam. The jumper follows from the setup, as in #45, and the row still reads like the drawing. |
| 74 | Joining a rail or supply output to the earth rail is an info finding ("0vdc is bonded to PE."). A bond connects two points without making them one: earth wires stay PE, the other wires keep their name, and the bonding wire is PE. The earth rail is any rail that an earth pin is pinned to (`.pin(Earth, PE)`). An info states a fact and a hint suggests a change, as in LSP. Neither changes the exit code, even with `--strict`. Two sources other than earth on one point stay an error, and bonding two of them to earth does not join them. | Reporting the bond as a short (`two-sources`); an earth option on `Rail` | Sam. A grounded 0 V system bonds 0vdc to PE on purpose, so the bond is a fact to show, not a mistake. A 24vac-B bonded to PE as well must not rename the earth wires or short to 0vdc. Earth pins already say which rail is earth. |

## Calculation vs judgement

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 24 | Classes return Options with facts; an agent picks; the library validates | The library choosing parts; the agent calculating | Calculations stay testable; choices stay reviewable as diffs. |
| 25 | Standards tables (ampacity, sizes, motor FLA) are data files entered from current editions | Values from memory in code | Correctness and traceability. |
| 26 | Selection preferences live in `parts/preferences.md` | `AGENTS.md` | `AGENTS.md` is the coding-agent instructions convention. |

## Terminal banks (Sam's shop practice)

| # | Decision | Why |
| --- | --- | --- |
| 27 | KN-T12 terminals, KN-2/3/4/10J12 jumpers, never cut | How the shop builds; stock holds each size. |
| 28 | Over 10 positions: KN-2JCC12 comb between bars, or separate feeds | Comb costs one landing point on each terminal it joins. Default still open. |
| 29 | ZIPLink for PLC I/O; sensor power leads to the common banks | Shop practice. |
| 37 | One wire per screw clamp; a terminal position is never reused for a second wire | Shop practice. Two wires in one clamp is an error; doubling up has to be declared. |
| 44 | Motor leads land straight on the overload: `direct` field conductors, no terminal or cable core | Shop practice. One of three crossing routes (`strip`, `cable`, `direct`); unassigned crossings get Options, and the pick is recorded in the lock (#57). |
| 48 | Conductor colours follow NFPA 79 by default, from a shop table keyed by potential with per-circuit and per-wire overrides; 0 VDC terminals are grey | Shop practice. Matches Sam's earlier designs (blue DC, white/blue stripe 0 V, red AC control, violet VFD signals). |

## Scope and ecosystem

| # | Decision | Rejected | Why |
| --- | --- | --- | --- |
| 30 | US/ANSI drawing style first | IEC first | uniwire covers IEC; nobody covers US ladder-style control in open source. |
| 31 | Compile to uniwire 2.0; render from ferrule's own files | Building on uniwire's model directly | uniwire's core is a power-distribution tree and control is deferred; layout order doesn't survive the trip. |
| 32 | Out of scope: panel layout geometry, routing, free drawing, pneumatics | | Each is a product on its own. |
| 33 | Name: `ferrule` (free on PyPI) | `wiregrid`, `rungwire`, `lineside`; `pywire`/`pycircuit` (taken) | Short, trade-specific. Note the unrelated Rust PDF parser `ferrules` (plural) on GitHub. |
