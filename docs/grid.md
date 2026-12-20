# The grid

Every ladder sheet that ferrule writes is drawn from a grid of cells (decisions #189). This page says how the package in `src/ferrule/grid/` turns a built project into pages, and what each step promises.

```python
from pathlib import Path

import ferrule
from ferrule.grid.page import draw, package
from ferrule.grid.text import dump
from ferrule.style import PRESETS
from ferrule.svg import svg

built = ferrule.build(ferrule.record("examples/tumbler/tumbler.py"))
pages = package(built, PRESETS["iec"])
for finding in pages.findings:
    print(finding.code, finding.problem)
page = pages.page("8")
Path("sheet-8.svg").write_text(svg(draw(built, page)), encoding="utf-8")
print(dump(page.placed.grid))
```

`package()` draws every sheet of the project as pages and returns them with the findings of the pages. `draw()` returns the scene of one page, in the style that `package()` placed it with, and `svg()` writes it. `dump()` writes the cells of a grid as text with box-drawing characters, for a person to read. `ladder_sheet(built, number)` in `ferrule.ladder` returns the same page as `draw()` for the page whose label is the sheet's number.

`ferrule check` and `ferrule build` call `package()` too. They print the findings of the pages after the findings of the build. The findings of the pages are listed under [Findings](#findings).

## The steps

| Step | Function | Returns |
| --- | --- | --- |
| compose | `grid.compose.grid(built, sheet)` | a `Grid` of the whole sheet: cells on tracks and columns |
| check | `grid.nets.check(grid, built, sheet)`, `check_pages(pages, built, sheet)` | faults, such as a short, a wire not drawn, a loose side or a false line |
| pitch | `grid.place.pitched(grid, entries, style)` | the same `Grid`, with the pitch of the free pins of each ZIPLink cable (`Track.pitch`). `package()` runs the layers and the placer on the whole sheet for it, once, before the cut |
| cut | `grid.cut.cut(grid, built, over)` | the pages that fit, each a `Grid` |
| layers | `grid.layers.layers(grid, built, style)` | the texts and the stubs of a page, each on an anchor |
| place | `grid.place.place(grid, entries, style)` | a `Placed`: a place for each column, track and layer entry |
| draw | `grid.draw.draw(placed, built)` | a `Scene` of the rows of a page |
| page | `grid.page.package(built, style)`, `grid.page.draw(built, page)` | the pages, with the border, the figures and the references |

What a page joins comes from its cells alone. [Order](#order) says what depends on the order of the rows.

## Cells

A track is one level line of a sheet. A column is one upright strip. Each cell that is not blank holds one token and a set of open sides, from `NESW`:

| Token | What it is | Nets inside the cell |
| --- | --- | --- |
| `wire` | a piece of line: level `EW`, down `NS`, a corner `ES`, a tee `ESW` | one net of all open sides |
| `crossing` | a level line over an upright line of another net | two nets: `EW` and `NS` |
| `part` | a contact, a coil or any part with a pin on each side | two nets: the W side with its pin, the E side with its pin |
| `screw` | a terminal, a cable core or one screw of a device | one net through the cell, with one pin |
| `name` | where a line starts or ends at the name of a rail or a point | one net. Every name and arrow of one point on a page is one net |
| `arrow` | where a line ends at a point that another sheet starts from | the same as a name |

**The join rule.** Two cells side by side are joined when each has the side that faces the other open. `cells.groups(cell)` returns the nets inside one cell. Nothing else joins anything (decisions #185).

**A crossing is where two nets share a cell.** The pen makes a cell a crossing when a level line and an upright line both run through it from side to side. E and W join, N and S join, and the two pairs don't touch. No glyph stands on a crossing. Every other cell holds one net, so four lines never join in one cell: a join of four lines is two tees in two cells. A junction dot is derived: a wire cell with three open sides.

A cell names what it stands for in the build. Each open side of a part or a screw has a `Port` with the pin and the id of its built point. A name has the id of its point. So the check compares pins with pins and points with points. It reads no text and no SVG.

**A cell owns two links, east and south.** A link is the step between a cell and its neighbour. It has the point of its line and the id of each wire of the build that runs along it (`Link`). West and north are read from the neighbours (`Grid.link`), so each step between two cells is one link, and a line that the composer draws twice over one step sets one link. The open sides of a cell (`Cell.sides`) are the sides that have a link. The composer sets the links, and no later step works out a wire or a point from where the lines run. The wires on a link join nothing, so the check reads them to find no net. The cut copies the point and the wires of a link onto each arrow and name that it adds, and the check's **continued** ("The check" below) compares that point with the points of the net of its line.

A `Glyph` is what a part, a screw, a name or an arrow draws: its symbol, its texts and its cells. A part of several lines, such as a three-pole breaker, is one glyph with one cell on each of its tracks.

A `Stub` draws an earth pin, or a Return pin that no row draws, as a short line under its glyph to the name of the pin's point. It is the one thing that joins and is not a cell, because a cell for it would need a track under every load. The check reads the ports of every stub with the ports of the cells.

## Tracks and columns

A track's kind says only which gap stands before it:

- `head`: the names over the rails of a block.
- `row`: the first line of a row, of a branch of an `Or` or of a load.
- `line`: a further line of the same row, such as L2 under L1.
- `block`: the first line of a block that shares the rails of the block before it.
- `close`: a free pin of a ZIPLink cable under another free pin of the same cable (decisions #237). The first free pin on a page stands as any row does, because only the names of a page cut can stand over it (`close_tracks`).
- `arrows` and `names`: the arrows and the names that a page cut adds.

A track that holds a further line of a glyph stands one line gap under the track before it, whatever its kind. The gap is wider when a text of the two lines needs it ([Place](#place)).

Columns come in groups. A group is some lanes and then one column for symbols, and a sheet has as many lanes in a group as its widest row has lines. An upright line runs only in a lane, and a symbol stands only in a symbol column. So an upright line never runs through a symbol.

A column is shared by the whole sheet (decisions #187). Two parts in the same column of two rows stand one over the other, such as C1 and OL1 on sheet 2 of Tumbler. A column that nothing uses takes no width.

## Compose

`compose.grid(built, sheet)` reads the header of each row as series-parallel boxes from `ferrule.boxes`, and gives each box a rectangle of cells:

- A part takes one cell on each of its lines, in a symbol column.
- The items of a header, or of an `And`, stand side by side.
- The branches of an `Or` stand one under the other. Lanes left of them split each line, and lanes right of them join each line. Line 1 splits in the rightmost lane and joins in the leftmost, so the lines nest (decisions #147).
- Every load, sense, feed and arrow stands in one column, the column where the rows end.

The composer does not write wire cells. It asks the pen (`grid.pen.Pen`) for level and upright lines, and the pen works out each wire cell from the sides that lines leave it on. The result does not depend on the order of the calls. A line through a glyph, or two points in one cell, is a `Problem` of the grid, and the check reports it.

The composer draws a line between two places only when the build has both on one point. So a part that the build did not wire gets no line. When the composer decides wrong, the check reports it in the tests.

**A pin that several lines start at.** A header draws each pin that it names. A line that starts at such a pin runs from the pin's cell. The topmost line that starts at any other screw draws the screw, and a lower line runs from that cell. Several parts of a block device can take a line in at one pin, such as the outputs of a PLC at V1. The build says which wire each row brings into the pin (`BuiltPinAt.wire`). The topmost row that brings a wire in draws the pin and the line into it. A lower row that brings in the same wire draws neither, and nothing on that row refers to the row above. A row that brings in another wire, such as one from a terminal, draws its own. So the sheet draws each wire into the pin once, and the composer decides it before the cut (decisions #189, #190). The port of the pin names the wire (`Port.wire`), and the check reads it (decisions #198).

**A bank.** A row writes a bank, `TB.P`, and the build picks a terminal of it for each wire. When it picks none, it gives the line the bank pin itself, TB:P. A bank pin that a wire ends at, because the bank was full (`strip-too-small`), is a screw of the page: the topmost line that starts at it draws it once, like a terminal that no row names, and its glyph prints `TB:P` as the wire list writes it. A bank pin that no wire ends at is never a cell. A block whose line starts from it starts at a name of the bank's rail, as from a fed bank, fed or not. When its lines use one terminal, the name prints that terminal and the point's name, as `TB-3 / P` does on a bank that the rail P feeds, and otherwise `TB / P`. The point of a bank that nothing feeds has no rail, so its name is its wire number, as in `TB-1 / 1`. `grid.screws.Screws` says which pin is which (`bank`, `bare`, `text`), and the composer and the check both ask it, so the two have one rule (decisions #197).

**The trunk of a bank.** The build joins the terminals of a bank that wires use by jumper bars, wires of the kind `bar`, each terminal to the next in the strip's order, and on into the bank pin when a wire lands on it because the bank was full (decisions #198). So the bank pin stands after the bank's last terminal wherever the composer sorts screws (`Screws.place`). The composer draws the trunk that the bars say, and infers nothing from where lines run. A block from a bank starts at the first terminal, in the strip's order, that it or a block inside it picks (`Screws.leaves`, which the check asks for the same pin). When no cell draws that terminal yet and a bar that the sheet draws joins it to the terminal before, the block's line comes from the terminal before: from its cell, or from a name of it, such as `TB-6 / P`. The rows of the block then draw their terminals on that line. A rail from a bank names the terminal in the same way, from the first terminal that the block picks, and not one that only the far end of another sheet's wire brings onto the line. A block from a bank inside another block goes on from the line of its own bank that a block outside it draws, though a block from another bank stands between them, and never from another bank's line on the same point, whether that line leaves a terminal of the other bank or starts at a name of its rail, such as `TC / P` over a block that picks nothing of TC (`_on` in compose). No wire has to end at a bank for this: a block that picks nothing goes on from that line too (decisions #246). When no block outside draws a line of the bank, a block from a bank that no wire ends at goes on from the line on its point, if that line can draw its wires. The stamp puts a bar on the links between its two terminals. Where no line joins the two, the bar runs along no link. The check does not ask for that line (decisions #260).

**Which sheets draw a wire.** Each end of a wire records the places in the file that put it there, and a wire is drawn on the sheets of those places (`BuiltWire.places`, `BuiltWire.sheets`, decisions #199):

- A `power()`, a row, an end or a `ret=` is a place of its sheet.
- A `.pin()` is on no sheet. Its wire is drawn with the rows that name its own pin on a line of a part.
- An end that comes from an `as` name is also on the block whose `as` names it.
- An end at a device's screw that the file names is also on the rows of the same sheet that name that pin.
- A bar is on the places of the wires' ends at the terminal that it runs into.

No row names an earth pin, a Return pin that no part holds, or a pin that only a block's figure draws. So a wire to such a pin that only a `.pin()` asks for lists no sheet, and a stub or the figure draws it. The stamps run only the wires of the sheet on its links. The ports where another sheet's wire starts and ends still list it. The check asks for a terminal only at a port where a place on this sheet puts the wire's end.

**Which wire a line draws.** Once every link is set, `grid.stamp` stamps each wire that the sheet draws (`BuiltWire.sheets`, decisions #199) on the links of the shortest way from one of its ends to the other (decisions #192). A wire of another sheet runs along no link here, though the sheet may draw a pin at its end, and the ports where its way starts and ends list it, so the check asks for its line there. The way runs along the links of the wire's point, from the pin of a part or a screw, or from a name that lists the end, through wire cells and straight over crossings, and stops at the first glyph it reaches. The W side of a screw takes only the wire that its row brings in (`Port.wire`). The stamp lists each wire at the ports where its way starts and ends (`Port.wires`), so every drawn end of a wire names its wire, and the check reads it there. All names and arrows of one point on a sheet stand for one place, so a wire can run into one name and on from another. A way through them ranks after every way along links. A name that lists an end holds it only for a way that runs along a line into the name, so a wire whose ends the sheet both draws runs along at least one link. An end that the sheet does not draw is at every name of the point. The way depends only on the links, so the stamps do not depend on the order of the rows or of the lines. Of two ways of one length, the one whose links come first in sorted order counts. A way takes each link once. The search walks a chain of links between two turns as one step. At each place it goes on from the first way to get there, which is the shortest. It goes on from a later way only when that way leaves free a chain into the far end that every earlier one had taken, because a way can't take a chain twice (decisions #248). It finds the same way as a search that goes on from every way: `tests/test_stamp.py` and `tests/test_grid.py` compare the two. A wire whose ends the sheet draws neither of runs along no link.

"Shortest" is one measure: the number of links. `Grid.runs` holds it for the way of each wire, and owners rank the wires that share a link by it.

**Spans.** The parts of a block device on rows that follow each other on a page are one box, a span (decisions #190). A part is a head when its row starts from it, and an end when its row ends at it. A run of heads, or of ends, in one column becomes one glyph with a line on each track. `Glyph.parts` names the part of each line. A part in the middle of a row, a part on a track that reaches the device twice, and a part that prints references of its own or hangs a stub join no span. Only a box has an `Entry.spread`. A part whose symbol has none joins no span either. The composer never moves a part to line up a run. The tracks of a span keep the heights of their rows, and the placer draws the box over them (`symbols.spread`). The tag stands once above the box and the reference once below it. The reference lists every figure that draws a pin of the span, in the order of the pages (decisions #206). The cut can end a page between the rows of a span. It then splits the span (`cut.split()`), so that each page has its own span, or a part when one is left, with the tag above it and the reference below it. A span on a later page draws no line into a shared pin unless one of its rows is the topmost that brings a wire into the pin.

**Cables.** The cores of one cable on rows that follow each other are a span too, drawn as a capsule (decisions #229). A run is the cores of one cable, of one kind of glyph, each alone on its line, in one column, on tracks that follow each other. A core that ends a row, such as a drain fed from PE, is drawn in a capsule too. It shares a capsule only with other cores that end their rows. The capsule's symbol is `cable`, or `shielded_cable` for a cable with `shield=`. A run of one core is a capsule too, unless it is the only core of its cable that the sheet draws and the sheet draws none of the cable's spares and prints none of its notes. That core keeps the symbol `core`. A run that starts one line gap under the line above it (`fixed_tracks`), such as on the second line of a row, keeps the symbol `core` on each core too, since a tag over it would stand on that line. A spare is a core that no wire of the build ends at. The first sheet whose rows draw a core of the cable draws its spares (`first_sheets`), as the last lines of a capsule, and `Glyph.spares` names them. A spare with a `note=` draws no stub, and `draw_spares = false` leaves out the others. The notes print over the capsule (`Glyph.notes`, decisions #236). Compose adds a track for each spare under the capsule, and the spare's cell is a screw with no open side and no port. So no spare stands where another row's line is, and the check sees no line there. The spares go under the first capsule whose last line ends every row that holds it, with no line going on down under it. When the spares of another cable stand under that line already, the spares stand beside them on their tracks, and compose adds a track only for each spare left over (`_spare_room`, decisions #235). Otherwise they stand in a capsule of their own, under the first track, below the cable's topmost capsule or lone core, at which every row around it has ended. When the spares end the row over them, each one is a row of its own, so the cut can start a page between two spares and warns `cable-spares-split`. The cut splits a capsule as it splits any span, and each piece draws the spares on its lines. `Glyph.plugs` says how many molded plugs the lead at each pin of a glyph meets (`BuiltDevice.plugs`), and the symbol draws a chevron for each. The name of the pin moves out past the chevrons. On an upright path, the names over a stub rise clear of them instead, so the name of a return at the end of the stub keeps its room (`symbols.plugged`). A chevron is a mark on the symbol and adds no line.

**Pre-made cables.** A ZIPLink cable is drawn as a field cable is, though no row names it (decisions #235). `BuiltDevice.cords` lists the cables under each pin, from the pin outward, and where the pin's wire lands. The page draws cores only for cables that plug into a strip or another device, as a ZIPLink cable plugs into its module (`BuiltCords.cored`, `drawn_cords`). A cordset, an extension and a receptacle draw no core, with or without a tag of their own. The wire list names the lead of a cordset with a tag, such as CB:BK, and `BuiltWire.drawn` holds the sensor's pin, such as PX1:BK. A row or a block that names `CB["BK"]` draws as one that names `PX1["BK"]`. The device's pin draws a chevron for each molded plug, and prints its connector pin and its colour, such as "4 BK", as the default of `Style.labels.leads` says. A cordset's spare leads print as a line on the sensor's glyph, such as "WH spare" or "WH cut" (`Glyph.notes`), on the first sheet whose rows draw a part of the sensor. Compose puts a core of each drawn cable next to the pin, in symbol columns of its own: in front of a pin that a line enters, and after a pin that a line leaves. In front of a load, a sense or a feed, the cores stand left of the end column. The end column moves right to make room. A device's parts stand right of the deepest cores of any of its pins, so a block device's parts on rows that follow each other stand in one column and join one span. The terminal that the wire lands on stands outermost, even where a row of the sheet names it, unless the line comes from it already. A pin that several lines of a block device share has its cores on the line that draws its wire, the line that claims the pin first (`_brings`). The core is a screw cell whose port is the cable's pin, and `Glyph.cable` holds the cable's class. The cores join capsules as above, keyed by the tag and the class. A free pin of the cable is one whose pin of the card no row names. The build records each cable's free pins and the one sheet that draws them (`BuiltProject.free_pins`), and compose, the check and the cut read that record. A free pin stands on a row of its own under the capsule: the module terminal, the core and the card's pin on one line (`_connected`). The first of these rows stands as any row does, and the others stand close under it. The placer gives them the least pitch on the grid that keeps the texts and the symbols of two such rows `Style.line_clear` apart (`_fit_close`, decisions #237). That is 0.2 inch in the `us` preset and 0.4 inch in the `iec` preset. With the IEC symbols on level pages it is 0.3 inch. On an upright page the lines stand side by side, so the width of a marking sets the pitch, and not its height (decisions #243). `package()` reads the pitch from the texts of the whole sheet, before the cut (`pitched`, `Track.pitch`). So a cable has one pitch on every page, though a page can hold only its cores or only the module's terminals. The first module terminal of the rows prints the tag of its module, and the others print only their marking (`_run_tags` in `ferrule.grid.layers`). The layers are made after the cut, so a page that starts among these rows prints the tag again. The tag has a line of its own over the marking (`Entry.apart`). When a wire of the build ends at the terminal, as `PLC1.pin("C1", N1)` asks, the line goes on from the terminal to the name of the wire's point. The name claims only a wire that no row draws at the terminal (`BuiltFreePin.alone`). A row with no body always ends at the name of its point, as `A` in `with wire(LS2) as A: ...` (`_goes_on`, decisions #237). `drawing_sheets` says which sheets must draw each wire whole, and for such a wire that is the sheet of the free pins. `BuiltWire.sheets` holds only the sheets whose rows draw the wire. The card's pins join the card's box when it ends on the track above them (`_carded`). `BuiltWire.drawn` holds the landing in place of the pin, so the wire's line ends where the cables start. The line from a core to the card's pin, or to the module terminal of a free pin, is a tie of mounting, and the check takes a tie as the reason for a line. The port of the card's pin names no wire, because the wire ends at the terminal.

`tests/once.py` asks that each run be one capsule, that each spare be drawn once, on a track with no line, under a capsule of its cable whenever one has room, and that the cores of each pin stand next to it on its line (`uncabled`, `spare_faults`, `spares_once`, `premade_faults`). The cores of a pin stand on no more tracks than the sheet has wires that land past them, so a core stands once for each wire. `premade_rules` takes what it expects from the part data. No core stands for a cordset, and no pre-made cable has a spare stub. The pages draw each pin that the class of a drawn ZIPLink cable lists. A free pin stands once, joined to what the build ties it to and to the name of its wire's point. The chevrons of each lead and the notes of the spare leads are the ones that the part data gives. `tests/page_checks.py` asks that no chevron stand on other ink or on a text, that each lead print as the style asks, and that a cable draw cores exactly when it plugs into a strip or a device (`chevron_faults`, `lead_faults`, `core_faults`). It asks too that each marking of a free pin lead to a tag of its module on the same page, and that the free pins of a cable stand at one pitch, the least that their texts allow (`tag_faults`, `pitch_faults`, decisions #237).

**The arrows of a named row.** A row that a block outside it starts from ends at arrows. When the row has one line and nothing else ends there, its arrow stands on the row's own line. A row of several lines gets a track of its own under the row for each arrow (decisions #188). A row also ends at its name when a line inside it starts at that name, such as a `power(X)` under another switch, and when a `ret=` names it. The composer learns this as it draws. When a line starts at a name that stands nowhere on the line of its row, it walks the sheet again and ends the row at the name (`_Composer.lacking`).

**The line of a nested block.** A nested block goes on from the line outside it, and prints no name, when that line can draw the block's wires (decisions #244, #246). A line in the composer (`_At`) knows the ends of wires that it touches (`pins`) and the `as` names that stand on it (`names`). A name there stands for one row, because a file can use one name for several rows. The line can draw a wire that starts at an end that it touches. It can draw a wire that starts at a terminal or a core, because `_start` starts the line there. It can also draw a wire that one of its names leads to: the row of that name ends at the wire's start, or at another name that leads there (`_Composer._route`). A name on the point is not enough. After `wire(LS1) as X` and `wire(TB[1]) as Y` in it, a line from Y can't draw a wire from LS1:14, because the row of Y ends at TB:1. Otherwise the block starts at a name, or at the cell that draws its pin. Each name that a wire runs through prints at the end of its row too. So `power(P)` inside `wire(TB[1])` prints P again, because its wire starts at P and the line leaves TB:1. The rule is the same for a rail, an `as` name, a pin and a supply output. A block asks only for the pins that its line enters first. A block nested in it from another source asks for itself.

**A line from the left of a header.** The cell that draws a pin, or a terminal, can stand left of a header of several tracks. A line from that cell can't reach an item beside the header, because the branches of the `Or` are in the way. So the item goes below the header (`_Composer._clear`). The line from a block's own name starts right of the header, so that item stays beside it.

## The check

`nets.check(grid, built, sheet)` reads the nets of the cells and compares them with the wires of the build. It reads the open sides and the ports of the cells, and no wire on a link, so the stamps cannot hide a fault from it:

- **short**: one net holds two points.
- **undrawn**: something that the sheet asks for is not drawn. The sheet asks for these:
  - **The line of each wire.** The check asks for each wire that the sheet must draw (`drawing_sheets`), but not for the bars of a bank. It judges a line by its stretch: the line between two ports, which ends at every port (decisions #259). A wire is drawn when one stretch ends at both of its pins, or when the stretch at each pin ends at a name of its point. A net is not enough, because it goes on through terminals and names, so a way round the missing line can hide it.
  - **The line into a pin.** A W port names the wire into its pin (`Port.wire`). The line at that side leads to the other end of the wire, or to a name of its point. A name that stands after a terminal does not stand for the name before it.
  - **The line of a mounting.** No wire stands for the line between a contactor and the overload that is mounted on it. The check asks for that line when a row goes through it, as in `wire(C1, OL1)`.
  - **The line through a ZIPLink cable.** No wire stands for this line either (decisions #235). A card's pin that a row of the sheet names asks for a core of each ZIPLink cable that it is in. Each free pin of such a cable asks for its core, its module terminal and the card's pin, on the sheet that draws free pins. When a wire ends at the terminal, the free pin asks for a name of its point too. When only the free pin draws the wire, that name lists the wire's far end, as in "LS2 14 / 3" (decisions #237).
  - **The ends that a port lists.** The ports where a wire's way starts and ends, the names and the stubs list their wires (`Port.wires`). Each end that a port lists is on that port's net (decisions #198).
  - **What feeds a terminal of a bank.** The terminals of a jumper bar are one place, and so are the banks that a comb joins (`Screws.one`, decisions #260). So a line to one terminal of the bar stands for a line to any other. Something on the line of each terminal has to feed it: a pin with a wire into the bar, a name of the point, or another terminal of the bar that is fed. A block that starts at the terminal is enough too.
  - **The pin that a block starts from.** The sheet draws the pin, or a name that gives it. A name of its point is not enough. When a block starts at the output of a supply on a named rail, the sheet draws the output or the name of the rail. A bank that no wire ends at is an exception (decisions #197).
- **loose**: an open side faces nothing. So is a pin of a part, a terminal or a core in a row when its point has a wire and no line leaves the pin for another port. A row's line ends at a symbol or at a name, and never in the air (decisions #237). The line into a terminal does not count as the line that leaves it when the terminal is in a bank, or when another wire of the sheet ends at it.
- **false**: the build has no wire for a stretch of line. At a terminal of a bank, that means that no wire joins the bar to anything else on the line (decisions #260). A mounting or a core of a ZIPLink cable between the two pins is a reason for the line too (decisions #235).
- **misnamed**: a port names the wrong wire for its line. The wire that it names has no end at the port, or the build brings another wire into the pin. So is a port that names no wire, when its line leads to the other end of a wire into the pin.
- **join**: a wire cell has four open sides. Where two lines cross, the cell is a crossing.
- **continued**: the arrow or the name at a cut stands for another point than its line, or names a page that has no other end of the line.

The check also reports each `Problem` of the grid.

The check can miss a line in these cases:

- **A line to a name.** The check treats all names of one point as joined. When another name of the point is on the page, the check can miss the line to the first one. It can also miss that line when a pin that the name lists is on the page.
- **A line that ends at both sides of one terminal.** The line at one of the two sides is enough, because the page then joins the same pins.
- **A line that is no wire.** The check asks only for wires, mountings and cables. So it can miss the line that leaves a terminal when no other wire of the sheet ends at that terminal.
- **A terminal of a bank that the build picked.** The page can leave it out when the lines of that terminal run to another terminal of the bar. The check does not report that, because the lines are true and the terminal list gives the terminal.
- **A bank with no wire of its own.** A `feed()` of a bank whose rail lands on a terminal that another row names can draw the bank itself, as `TB:A`. The strip has no such place, and the check does not report it (issue #245).
- **A name of the rail at a terminal of a bank.** A name that gives no terminal, such as `P`, stands for anything that feeds the bar on that point. So the check accepts it before a terminal that another bank of `P` feeds.
- **A name with no line.** A load that returns to a name of its own can stand right at it. When the name is also elsewhere on the sheet, the check can miss that it is gone.
- **A pin that the page draws twice.** One line at one of the two places is enough.
- **A row that starts at a mounted device**, as in `power(B1["a"])` with B1 mounted on C1. No row asks for a line from C1 to B1, so the page does not say what B1 is mounted on. The check does not report that.

`nets.check_pages(pages, built, sheet)` checks the pages of one sheet as one, joined by the names and arrows that a cut adds. `package()` runs it on the final pages of each sheet, after the last cut. `grid.mismatch` writes the faults of a sheet as one `page-mismatch` warning, and the wires that ferrule does not draw yet as one `wire-not-drawn` info (decisions #259). One missing line can leave faults on several pages, and the faults do not say which page misses the line. So the warning names the sheet and its pages, and it never says that one page is wrong.

The tests run the check on every sheet of Tumbler and of the pump, and on the drawings of `tests/test_shapes.py`. They also run it on Tumbler with each wire cell taken away and each closed side opened. And they erase each stretch of line, whole and at each of its ends, on all of these drawings. The check has to report each one, except in the cases above. `tests/test_mismatch.py` erases the lines of the final pages too, also on sheets that a cut made into several pages. The sheet has to get a warning each time, except in the cases above.

The tests check the drawing in three parts (decisions #186):

1. The check above, on the grid, joined by pin and by point id.
2. A test per cell for `draw`, in `tests/test_place.py`: the lines of each token and each set of open sides reach the middle of each open side, and the lead of a part or a screw reaches its pin.
3. One check of the geometry of the SVG, on Tumbler (`tests/test_geometry.py`). It joins the lines that each page draws by where they touch, and it asks that the pins on each set of joined lines are the pins on one net of the grid.

## The cut

`cut.cut(grid, built, over)` cuts the grid of a sheet into the pages that fit. A sheet that fits is one page. A cut runs between two tracks or between two columns. A cut between two tracks falls where a block, a row, a load, a sense or a feed starts, and never between the lines of a part or the branches of an `Or`.

Where a line goes through a cut, the page before gets an arrow and the page after gets a name. Both stand for the line's point and carry the wires of its link, and each names the page of the other. The first page keeps the sheet's number, and the others print as 4.1, 4.2 and so on (decisions #156).

The cut takes no line away and moves none. It adds the arrows and the names where a line goes through it, and it splits each span that it runs through. The point and the wires of an arrow or a name that the cut adds are those of the link of the line on that side. Each page keeps the runs of the whole sheet. `cut.split()` says how a glyph splits, and it returns pieces of that glyph only.

The blocks go onto the pages in the order of the file, and no page is balanced against another (decisions #195). A top-level block that fits on a page is never split: it goes below the blocks before it, or starts the next page. A block taller than a page breaks only at a boundary of the build's block tree: where a nested `power()` block starts or ends, or between two children that draw different `Group`s of a device, such as the inputs and the outputs of a PLC. The composer writes the groups that each block, row and end draws in `Range.groups`, so the cut reads no geometry to find a boundary. The cut takes the boundaries of the smallest depth first, the largest pieces, and fills the pages with them. A piece still too tall breaks at the boundaries inside it. No page ends after a heading alone, or after the heading of a block and its first row alone. A child that draws a group is compared with the nearest child before it that draws one, so a row with no group between two groups keeps the boundary. A block with no boundary breaks between its rows in the same way, and the cut warns `block-split-between-rows` at the innermost block or row that holds the break, once for all its breaks, naming the pages and the line of each child to split at. The warning speaks only of the rows that the author wrote. The cut tests each piece without the tracks of the free pins too, and a piece that fits then gets no warning (`_Tracks.padded`, decisions #235).

Every page that ends before the end of the sheet gets an arrow at its foot under each line that goes on below it. A page that runs on past the end of a piece can have fewer of those arrows, and the last page of the sheet has none. So a page that is too long when it ends with a piece can fit when it runs on further. The cut puts a piece below the rows before it when that page fits up to the end of the piece, up to the end of any piece or block that holds it, or up to the end of the sheet. It starts the next page at the piece when the page from there fits by the same test. The cut does not try the end of a later piece beside it in the same block. It assumes that the arrows that make the shorter page too long are those of lines that go on past that end too, such as the rails.

A sheet with power rows and control rows that fit on one page is one page. A row whose header alone is taller than a page cannot be cut, and the cut reports `row-not-drawn`. A block whose sources and first load are taller than a page is `block-too-tall`. The page still draws the rest.

## Layers and anchors

A page is the grid plus layers. A layer item is some content and an anchor that the grid, a glyph or the page names. The item never states x or y, so one item serves a level page and an upright one.

| Layer | Items | Anchor |
| --- | --- | --- |
| labels | tag, description, rating | a slot of the glyph's symbol |
| pins | pin names, the strip and screw of a terminal | a slot of the symbol |
| numbers | wire numbers | the lead into a glyph |
| references | the reference of a contact, the list under a coil | the `refs` slot of the symbol |
| stubs | an earth mark, a return stub | the stub of the glyph |

Every symbol comes through `grid.symbol.symbol(glyph, style)`. No other module of the grid calls `ferrule.symbols` for a symbol, and a test checks that.

## Which way the page runs

On a level page the lines run to the right and the tracks stand one under the other. On an upright page the lines run down and the tracks stand side by side, from left to right.

`Style.direction` says which of the two a project draws (decisions #243). It is `LEVEL` or `UPRIGHT`, both from `ferrule.flow`. The `us` preset draws level pages and the `iec` preset upright ones. The direction and the symbol set are two settings, so a ladder with IEC symbols is `replace(PRESETS["iec"], direction=LEVEL)`. No function takes the direction beside the style, so the two can't disagree. `Placed.flow` returns the direction of the style that placed the page.

Compose, cut and layers know tracks and columns, and the direction of the page changes nothing in them. Place and draw count each place along the lines and across them. The `Flow` is the one thing that turns those counts into x and y:

| Ask the flow | It returns |
| --- | --- |
| `flow.xy(along, across)` | the x and the y of a place |
| `flow.along(x, y)`, `flow.across(x, y)` | how far a place is along the lines, or across them. For a width and a height, the length that way |
| `flow.spans(box)` | where a box starts and ends along the lines, and then across them |
| `flow.xy(columns, tracks)` | the bands that stand side by side, and then the bands that stand one under the other |
| `flow.face(side)` | the side of the page that a side of a cell faces |
| `flow.turn(angle)` | the angle on the page of an angle that counts from the direction of the lines |

A `Flow` has no public value that says which way the lines run.

A text reads from left to right on both pages, so you can't turn a level page's labels to get an upright page's labels. `LABELS` in `ferrule.labels` is the one table of what differs. It has a `Labels` for each flow (decisions #241). A rule that says the same thing on both pages, counted along the lines and across them, is one method of `Labels`. The fields of `Labels` are what differs:

| Field | Level | Upright |
| --- | --- | --- |
| `sides`: a wire number | over its line | on the side that the pin names are not on, turned or level |
| `sides`: a pin's name outside its symbol | under its line | on the side of `Style.labels.upright_pins` |
| `sides`: a pin's name inside a box | on its line | right of its line |
| `sides`: a terminal's strip and screw as one text | over the line | on the side of the pin names |
| `sides`: a text past the end of a line | level with the line | under the end of the line |
| `stack_before`: the tag, the description and the references | over the symbol and under it. A stub that the sheet draws moves the ones under the symbol: under what the stub ends at, or right of a symbol with an earth stub and no pin "out" | in one stack left of the symbol, with `Style.label_room` for it. A stub moves none of them |
| `core`: the marking of a cable's core | over the line, past the slash | beside the slash |
| `stub_gap`: the names beside a stub | `Style.line_clear` from the stub, out past the chevrons of a plug | `Style.pin_gap` from the stub, over the chevrons of a plug |

`name_slots()` in the same module places the texts of a name, such as the name of a rail at the end of a line. A name goes by the sides of the page that its own lines leave on, and the rule is the same on both pages. So it has no field in the table.

The two ends of a page cut read one value of the table, `Sides.number_angle` (decisions #249). Where the cut ends or starts an upright line, the name and the reference read at the angle of the wire numbers. With turned numbers, they stand past the end of the line and in line with it, with the name next to the line:

| Where | What it prints, read from the bottom up |
| --- | --- |
| the foot of a page, below the arrow | `(2.1-B-2) 4` |
| the top of a page, above the line | `4 (2-E-3)` |

They need no more room across the lines than a wire number, so the lines keep the distance that they have with no cut. They need room along the line, so a long name at a cut leaves less of the page for the row. A cut line that runs across the page has level texts.

The function that draws a symbol knows nothing of this. It draws the symbol once, with its lines running to the right, and says which texts the symbol prints ([symbols.md](symbols.md), "How to write a symbol").

**When you add something to a page**, count its place along the lines and across them, and let the flow return x and y:

- A box such as a PLC's: take its size from the tracks and the columns that it covers, and its corner from `flow.xy()`.
- A block of text such as a list at the end of a line: its lines stand one under the other on both pages. `flow.along(width, height)` is the room that the block needs along the line, and `flow.across(width, height)` the room across it. The placement reserves no room for an `AtEnd` entry, so a block there can run over the next track.
- A label by a line or a symbol: say where it stands along the lines and across them, as a method of `Labels`. `_off()` turns that place into the x, the baseline and the anchor of a text. When only the side of the line differs, add the side to `Sides`. Add a field to `Labels` only when the rule itself differs.

A test in `tests/test_layers.py` reads the source of each module outside `ferrule.flow` and `ferrule.labels`. It fails on each of these:

- The name `LEVEL` or `UPRIGHT`. A preset can still give one to `direction=`, outside any function, `Style.direction` has one as its default, and you can loop over `(LEVEL, UPRIGHT)`. A default of a parameter fails, because a caller that forgot the argument would draw its page one way in every style.
- The private field `Flow._angle`.
- A comparison or a `match` that has a flow, or the side that `flow.face()` returns, on either side. Two flows are no exception, because the flow of a preset says which way its pages run. The test knows a flow by the name `flow` or `direction` of a variable or a field, or by a local name that an assignment to that one name gives it, such as `f = self.flow`.

The test can't find every question. Code can still read `LABELS[flow].stack_before`, which is True only on an upright page. It can give a flow a local name with `f, g = self.flow, 1`. It can compare `flow.xy(1, 0)` with `(1, 0)`, or `Pin.step` with `(0, 1)`, or a width with a height. A reviewer looks for those.

An upright page has no line numbers. A line number counts down the page, and on a level page it names one track. The tracks of an upright page stand side by side, so each of them runs through every line. A `Style` with upright pages therefore raises `ValueError` when its border cites lines, numbers its rows by line or numbers the lines at the rail (`Border.numbered`). The message says which settings to change. An upright page cites zones, such as `(6-B-3)`.

The figures of block devices, the border and the title band stand in x and y on both pages.

## Place

`place.place(grid, entries, style)` gives each column, track and layer entry a place. It sizes the bands that stand side by side first, because a line of text gets its width from them. Each text then wraps to the room of its glyph, and the stacked bands grow from the wrapped texts. A band grows only for a single word that is too long. A text that stands on another text, a line or a symbol is a `page-crowded` finding, and the page still draws.

Before any band has a size, the placement gives the texts of each symbol their room (`_Placer._fit_symbols()`, decisions #245). It lays out the texts, measures each one in the type of its own role, and works out three sizes:

| Size | Least | It grows when |
| --- | --- | --- |
| The gap between two lines of one glyph, or before a track of kind `line` | `Style.line_gap` | a text that names one of the lines would reach the other line, or a name or a symbol there |
| A box, along its lines and across them | `SymbolSizes.width` and `box_half_height` | the names of its pins need more, with `Style.text_gap` around each |
| The stub of an earth pin or a return | `Style.earth_stub` | the name of its pin would pass the end of the stub |

The run of a wire number gets its length from the number and from the texts that the symbols at its two ends print beside it (`_Placer._fit_numbers()`).

`pitched()` works out the gaps once, on the whole sheet, before the cut tries its pages. Each track keeps its gap (`Track.pitch`), and a page measures again only at the names that a cut adds. Turned names don't widen a gap. Level ones can.

The lines of one symbol stay evenly apart. A span and a name of several lines have a gap of their own between each two lines. A tag, a description and a cable's tag name a whole symbol, so they grow no gap.

When you add a text that names one line, give it an entry in `grid/layers.py` and a slot in `Labels`. The rule then gives it room. A symbol reads its sizes from the style that it is drawn in, and it must not hold a size of a text as a constant.

### The foot rail

`Style.foot` says where the return rail of a page stands (decisions #247). It is the depth of the band between the rail and the end of the room for the rows, in grid units. The `iec` preset sets 19, which is 1.9 inches. The `us` preset sets None.

With a foot rail, the placement lengthens the last run of each row until the column `Grid.rail` stands that far before the end of the room (`_Placer._stretch()`). `Grid.rail` is the column of the return rail of a block that no other block holds. The loads of one page stand in one line before the rail. On a page that draws no return rail, the loads stand where they would stand before one. On an upright page that a cut ends, the arrows stand where the rail stands, so their turned names and references stand in the band (#249). Without a foot rail, the rows end halfway along the page or further.

- A page that needs more room than that keeps its own length, and its rail stands in the band. The longer runs add no page, because they end where the room ends.
- A contact or a terminal on the return side of a load stands between the loads and the rail. The loads of that page then stand further from the rail than those of other pages. The rail keeps its place.
- The return rail of a nested block stands one lane further on for each block that holds it. An outer rail that the page does not draw takes no lane.

Nobody has decided yet what stands in the band on a page whose own circuits reach into it. The lists of contacts are to stand in the band, and on such a page a list can have too little room. The branch that draws the lists decides it. No code places anything in the band yet, and the placement reserves no room there.

In a style with a foot rail, a block draws one rail for each of its returns (`_Composer._share()` in `grid/compose.py`):

| The block has | The page draws |
| --- | --- |
| loads that return to the rail of `ret=` | the rail, with its name at the block's first line |
| a `ret=` rail that no load reaches | nothing |
| several loads that return to one place, with no `ret=` for it | one rail with one name. It stands in the column of the return rail, or in the first column past it where no other rail runs beside it |
| one load that returns to a place of its own | a line that ends at a name in the column that its rail would have |

Two rails that run beside each other take a lane each, so a block with several returns can be longer than in a style with no foot rail. With no foot rail, all the returns that end at a name of their own end in one column. A circuit that just fits the page with no foot rail can then go over the page. This is the only way in which a foot rail adds a page.

`package()` gives the placement the room of each page as one `Box`, from `Frame.room(figures)`. It is the room for the rows, less the width of the figures at the right edge. The cut measures a page against the same box.

## Draw

`draw.draw(placed, built)` returns the shapes of each cell, then those of each layer entry. A line of a cell runs from the middle of each open side to what the cell holds. So two cells that are joined in the grid are joined on the page. A crossing draws its line along the row as an arc over the other line when `Style.crossing` is `hop`, the `us` preset, and as a straight line when it is `plain`, the `iec` preset (decisions #193). A crossing has no dot either way.

The shapes sit in groups that carry ids from the built project, so a live view can find them (decisions #136). A part, a terminal and a cable core each have a group. A wire's group holds its lines, and it sits in the group of its point. `grid.owners` says which wire draws each line. It reads the links and the runs that the composer wrote, and follows no line. A line that several wires share, such as the line from a pin to the split of an `Or`, belongs to the wire with the shortest run on the sheet, and to the one with the smallest id of those.

With the look of decisions #184, a solid wire ends square. A free end of a wire, one that touches no other line, symbol or mark, stops half a pen short of its place, so the square cap ends where the line was placed (`Style.free_end`). What draws the line knows that its end is free, and no step searches the page for such ends. A name with no arrow or terminal draws no ink at its pins (`Pin.bare`), so the one line into such a pin ends free. The stub of a Return pin ends free at the name of the return, and the stub of a figure's terminal ends free unless it ends at an earth mark.

## The page

`page.package(built, style)` composes each sheet once, cuts it, places the figures of its block devices at the top of the right edge, places each page and works out the cross-references from the placed pages. The border, the zones, the line numbers and the title band come from `ferrule.frame`. The presets `us` and `iec` of `ferrule.style.PRESETS` both have the look.

## Findings

`package()` returns these findings with the pages. `ferrule check` and `ferrule build` print them.

| Code | Level | When |
| --- | --- | --- |
| `row-not-drawn` | error | A row's header alone is taller than a page. |
| `block-too-tall` | error | A block's sources and first load are taller than a page. |
| `block-split-between-rows` | warning | A block or a row taller than a page, or the rows between two of its boundaries, hold no nested `power()` block and no change of `Group` to break at, so the cut breaks them between two rows. The finding sits at the innermost block or row that holds the break, lists the pages, and the hint names the line of each child to split at (decisions #195). |
| `cable-spares-split` | warning | The spare cores of a cable go on from one page to the next, because the page has no room for them all under the cable's capsule. The finding sits at the row over the spares, lists the pages, and the hint says to start the rows of the cable nearer the top of a sheet, or on a sheet of their own (decisions #229). |
| `note-not-drawn` | warning | No page prints a `note=` of the build (`BuiltProject.notes`), such as one on a cable whose cores no row draws, or on a sensor that only `.pin()` wires. The check compares each note with the lines of the glyphs on the pages. The finding sits at the `.spare()` call, and the hint says what a row must name, or to remove `note=` (decisions #236). |
| `pages-not-settled` | error | The sheets are cut again while a figure needs more room, a page number gets longer or a reference lists more figures, and that did not settle in 12 passes. The package draws the pages of the last pass. The error points at the first sheet whose pages the last pass still changed. This is a bug in ferrule. |
| `page-mismatch` | warning | The lines of a sheet are not the wires of the build: a wire or a pin is not drawn, a line joins two points, or a line ends in the air. The sheet has one warning. It names the sheet and its pages. It lists up to four faults and the number of the others: symbols that are not drawn first, then wires, then lines that join what they should not. It points at the row of the first fault, or at the sheet. ferrule drew the sheet wrong, and the wire list is right. The hint asks you to check the sheet by hand and to report the drawing. It also names the Jumper column of the terminal list, because the wire list has no jumper bars. A build with an error gets no warning, because its wire list is not final (decisions #259). |
| `wire-not-drawn` | info | The sheet leaves out a wire that ferrule does not draw yet: a jumper that a device type fits, or one of the wires that only a `.pin()` asks for (design §5). The info names the wires. It does not call the sheet wrong and asks for no report. A build with an error gets no info (decisions #259). |
| `page-crowded` | warning | A text stands on another text, a line or a symbol, its own symbol included. Or two texts of a block device's figure stand on each other, or a text on a line of the figure. Or a row runs into the figure beside it. Or a symbol starts right under another line of its row, so its tag has no room of its own. The texts of the border and the title block are not checked. |
| `earth-not-drawn` | warning | An earth `.pin()` of a device whose symbols have no earth pin. |
| `look-principle` | warning | A size of the style breaks a principle of the look. |
| `border-without-zones` | warning | The references name zones, and the border does not print them. |
| `border-without-lines` | warning | The references name lines, and the border prints no line numbers. |
| `border-lines-twice` | warning | The line numbers print in the border and beside the rail. |
| `border-line-every` | warning | `Border.line_every` is below 1. The border reads it as 1. |
| `title-crowded` | warning | A text of the title band, such as the sheet's title, is wider than its cell. The title-block fields of `Project(...)` take their room from the title's cell. The warning points at the page's sheet (decisions #234). |

## Order

The rows of a sheet stand in the order of the file, so the place of each glyph follows that order. What a page connects does not. `tests/test_grid.py` composes each shape of `tests/test_shapes.py` that names no point with `as`, once with its blocks in the order of the file and once in reverse. It asks that both grids draw the same glyphs and join the same pins. AGENTS.md lists, under "Two passes", the results that may depend on order. Four of them are about pages: the page that a row lands on (#156), the page of the figure of a block's group that no `show=` lists, the place of each figure on its page, and the row that a terminal's zone cites (#158). Three are about the grid: the row that draws each wire into a pin of a block device that several rows share, the wire that owns a line that several runs share (the shortest run, #189), and the rows that join a span (#190).
