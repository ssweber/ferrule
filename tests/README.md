# What the tests check

This file lists what the tests check on each drawn sheet. The limits that remain are listed in [docs/design.md](../docs/design.md) §5, under "Drawing". `tests/test_symbols.py` checks each symbol on its own, by the rules that [docs/symbols.md](../docs/symbols.md) lists.

## The pages that ferrule writes

Every page that ferrule writes comes from the grid (docs/grid.md, decisions #189). `grid.nets.check` compares the cells of each sheet with the wires of the build. `tests/test_grid.py` runs it on every sheet of Tumbler and of the pump, on each drawing of `tests/test_shapes.py`, and on Tumbler with each wire cell taken away and each closed side opened. `tests/test_place.py` checks that the lines of each cell reach the middles of its open sides, and that no text of a placed page stands on another text or a line. `tests/test_geometry.py` joins the lines that each Tumbler page draws by where they touch, in each preset. It fails when the pins on a set of joined lines are not the pins on one net of the grid (decisions #186).

The 150 drawings that Hypothesis composes from the grammar in `tests/random_shapes.py` draw as a package. Most of them have error findings of the build, such as an `Or` whose branches bring different numbers of lines. `check_grid()` in `tests/test_shapes.py` fails on a drawing when:

- the pages report an error other than a row or a block taller than a page;
- the pages of a sheet are not numbered n, n.1, n.2 and so on;
- the pages of a sheet, checked together, join pins that the build does not join or leave a wire undrawn;
- a text stands on a text or on a line where the page had room to keep them apart;
- the drawing has no error and something on a page reaches above the frame or into the title band.

The 150 are the same on every run. `make test-hypothesis` draws 2000 more, and other ones on each run.

## SVG snapshots

`tests/test_unbroken.py` pins the SVG of each page of Tumbler, of the pump and of each drawing of `tests/test_shapes.py` whose sheets each fit on one page. Each page is a page that the grid draws in the `us` preset.

## The layout

The sections below describe the checks of `ferrule.layout`. No output calls the layout. Its tests run until a later change deletes it.

## The drawings that the tests lay out

The tests lay out Tumbler, the pump, every drawing of the ladder, cable, strip, bank terminal and screw tests, and blocks that start from a column of parts. On those, the sheet never draws a short: no line of one point runs along or ends on a line of another. No text covers another text, a part or a line, each crossing has a hop, each dot sits on its own point, and each pin is on the grid. `tests/test_shapes.py` also lays out about 620 generated drawings. Each one starts a block from one kind of source, such as rails, a supply output, terminals, screws or a name of several points. Each one puts one kind of body item first or later in a row of one line or three. `make test` lays out 84 of them. Together they have every pair of values from any two of these lists: the source, the item, the place in the row and the number of lines. `make test-hypothesis` lays out the rest. Some of the drawings have error findings, such as an `Or` whose branches bring different numbers of lines. It also lays out the drawings of `tests/pinned_shapes.py`, which the layout once drew wrong.

`check()` runs `test_no_dot_sits_on_a_pin` of `tests/test_ladder.py` on each drawing of `tests/test_shapes.py`.

## Blocks the layout sets aside

Every drawing lays out with no short and with no block set aside: `check()` in `tests/test_shapes.py` fails on a `block-not-drawn` finding, so an outline never hides a bug in the layout from the tests. It fails on a `row-not-drawn` or a `block-too-tall` finding too, unless `tests/oracle.py` measures the item as taller than a page. The oracle puts the item on a sheet of its own, with no more around it than a page break leaves: a row goes on from the lines of the row it is in, and its body moves to another sheet, so it ends at arrows below its header. A block keeps its sources and its first load. The rest of the sheet moves to other sheets, so each name from them reaches the item by an arrow. The oracle lays this package out with `layout()` on pages 100 times as tall, and it fails when that layout sets anything aside. The item is too tall when the lowest shape of its sheet, outside the border, falls below the page's limit. The oracle runs the layout's code, `pages.py` included, but not with the page height that set the item aside, so it can disagree with the layout. `tests/test_aside.py` makes the layout raise each of the three errors `Short`, `Cycle` and `NoPlace` on purpose, because no known drawing raises one.

## Pages

A test of `tests/test_pages.py` draws a row that fits a page only because a page counts the lines that its parts print. Of the drawings of `tests/test_shapes.py`, 37 have more rows than fit on one sheet, and they go on over extra pages. `check()` checks every page, and it fails when anything on a page reaches above the frame or below the top of the title band. `tests/test_pages.py` checks the pages of a block that moves whole, a block and a row taller than a sheet, a block that starts from a part or from a name, and an `Or` taller than a sheet. It also checks that each rail arrow of a block that two breaks split names the other side of its own break, that rails chain page to page past a row that a break split, and the rails of a `ret=` block and of a block from a supply output at a break. A test of `tests/test_pages.py` checks that every page of Tumbler, of Tumbler with 14 more guard rows and of a three-phase block of 12 motors starts its first row at one y, with nothing over the rails nearer the inner frame than `head_margin` (#157).

## Rail arrows at a page break

`break_problems` of `tests/oracle.py` finds the pairs of the rail arrows from the pages and their order alone (#157). On each page, an arrow down ends the lowest line of its point. It cites an arrow on the same point on the first later page of the sheet that draws one, and the references under that rail's name cite the arrow down back. An arrow under the bracket of a name of several points does not count, because that name prints its zones once, beside its bracket. When the rail starts under the arrow of a row's name, they cite that row's arrows too. That page can start the rail twice, where a split row goes on and where the rest of its block goes on, and each of those arrows pairs with one arrow down only. Each rail that both pieces of a split top-level block draw has its pair of arrows, or the arrows of #156 when the break falls inside a row. The right rail of a `ret=` block needs its pair only when a part of the block on the earlier page, outside a nested block with a `ret=` of its own, has a pin on it. Each arrow over a rail's name on a later page of the sheet prints a zone, and each zone that names a page of the sheet names an arrow down that cites it back, or the arrow of a row's name. A reference to a name of several points cites the zone of the name's first arrow. So the zone can name an arrow on another point beside the same bracket. Six faults patched into the layout's pairing make `check()` fail.

## The sheet against the build

`tests/oracle.py` compares each sheet with the build. The lines that touch each other touch pins of one built point only. An arrow to or from another sheet, a terminal that ends a Return pin, an earth mark and a rail's name are each on the point of the lines that end at them. The stub to an earth mark starts on the point of its earth pin. No line touches a pin that the build left on no point. Each line is on a point of the build, and a line that names a wire names a wire that the build has on that point. No numbered line that is part of no wire ends in the air. Each wire is drawn in one piece on each page. A page break splits a wire when the sheet laid out on one tall page joins its two pins by lines of its point, and no page draws both pins. On each page that draws a pin or a line of such a wire, the wire reaches the arrow of the break along lines of its point (#156).

## Every wire is drawn

Each wire of the build is drawn: `undrawn_wires` of `tests/oracle.py` finds a drawn path between the two ends of each wire. The path runs along lines that touch. It may pass through the screws at the wire's two ends, wherever a page or a figure draws them, and through no other screw. It may jump between two printed copies of a name that stands for a line that leaves the drawing: a name at an arrow, a bracket's name, a name in a header, the name at a figure's stub and an earth mark. A rail's name over the top of its rail, at the end of a return or under a return's stub stands for the rail. It completes only a wire with the rail as one end, so two lines under copies of that name never join each other through it. A wire number joins nothing, with one exception. A branch from a name in a header prints the number of the name's point. The branch is the lines that touch the line under the name, and no name joins them. A path may cross from the branch to a line with that number, or between two names of different text on one branch, such as X2 and X3 of `Or(X2, X3)`. It never goes in and out at one name, or at two names of one text, so the lines with that number never join each other through a branch. So a reader can follow each wire from one end to the other along the sheets. `tests/test_drawn.py` takes out the lines of each wire of Tumbler, the pump and the probe drawings in turn, and the check reports each one, unless a figure, a `ret=` or a second copy of a part draws the wire too. The check reads the geometry of the sheets, the pin that the group of a figure's terminal names, `part.ref`, `part.earth` and `part.ret` of each placed part, and the Return pins that a stub stands for, from `returns` of the built device. It never reads the point or the wire that the layout gives a line. `check()` skips it on a build with a `point-in-header` finding.

## Drawings with no error finding

A drawing with no error finding has no loose end, no line across a text, no text over another and each pin on the grid. On such a drawing, no bracket and no bar of an earth mark crosses a text, a line or a part, and each text keeps `line_clear` from every upright line that passes it and from every level line that it does not label (#153). Each wire number stands over its own line.

## Text beside a right rail

`tests/test_shapes.py` also puts a text of each length from 1 to 24 letters right of the column where a row ends, beside a right rail: a name at an arrow, a bracket's name, a motor's description and the name of a rail at an earth mark.
