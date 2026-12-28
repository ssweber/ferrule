# What the tests check

This file lists what the tests check on each drawn sheet. `tests/test_symbols.py` checks each symbol on its own.

## The pages that ferrule writes

Every page that ferrule writes comes from the grid ([docs/grid.md](../docs/grid.md)). `grid.nets.check` compares the cells of each sheet with the wires of the build. `tests/test_grid.py` runs it on every sheet of Tumbler and of the pump, on each drawing of `tests/test_shapes.py`, and on Tumbler with each wire cell taken away and each closed side opened. `tests/test_place.py` checks that the lines of each cell reach the middles of its open sides, and that no text of a placed page stands on another text or a line. `tests/test_geometry.py` joins the lines that each Tumbler page draws by where they touch, in each preset. It fails when the pins on a set of joined lines are not the pins on one net of the grid.

The 150 drawings that Hypothesis composes from the grammar in `tests/random_shapes.py` draw as a package. `make test` draws each one in the `us` preset and one in 4 in the `iec` preset too, and `make test-hypothesis` draws others in both. Most of them have error findings of the build, such as an `Or` whose branches bring different numbers of lines. `check_grid()` in `tests/test_shapes.py` fails on a drawing when:

- the pages report an error other than a row or a block taller than a page;
- the pages of a sheet are not numbered n, n.1, n.2 and so on;
- the pages of a sheet, checked together, join pins that the build does not join or leave a wire undrawn;
- a text stands on a text or on a line where the page had room to keep them apart;
- the drawing has no error and something on a page reaches above the frame or into the title band.

The 150 are the same on every run. `make test-hypothesis` draws 2000 more, and other ones on each run.

## SVG snapshots

`tests/test_unbroken.py` pins the SVG of each page of Tumbler, of the pump and of each drawing of `tests/test_shapes.py` whose sheets each fit on one page. It pins them in the `us` preset, in the `iec` preset, and in the `iec` preset with level pages. For the `iec` preset it also pins the drawings whose sheets run onto several pages. `tests/ways.py` has the styles that the tests draw in.

## The drawings of `tests/test_shapes.py`

`check_grid()` also runs on about 620 generated drawings. Each one starts a block from one kind of source, such as rails, a supply output, terminals, screws or a name of several points. Each one puts one kind of body item first or later in a row of one line or three. `make test` draws 84 of them. Together they have every pair of values from any two of these lists: the source, the item, the place in the row and the number of lines. `make test-hypothesis` draws the rest. The test also draws four sets of drawings: the hand-written shapes of `tests/test_shapes.py`, the drawings of `tests/pinned_shapes.py`, which an earlier layout drew wrong, the ground rows of `tests/ground_rows.py`, and the rows through the window of a sensor of `tests/windows.py`.

`tests/test_shapes.py` also puts a text of each length from 1 to 24 letters right of the column where a row ends, beside a right rail: a name at an arrow, a bracket's name, a motor's description and the name of a rail at an earth mark. `check_grid()` runs on each one.

## Pages and references

`tests/test_cut.py` draws each drawing of the page tests in `tests/page_drawings.py`, and checks the pages of each sheet together with `check_pages`. `tests/test_page.py` checks that each sheet of Tumbler is a page with the figures that the sheet shows, and that each reference names a place that the pages draw: a part, a terminal or an arrow of the other side. `tests/test_line_ends.py` draws each kind of name that stands for a pin of another sheet or of a figure. `tests/test_xref.py` pins the references of Tumbler, and `tests/test_border.py` checks the line numbers and the zones that the border prints. `tests/oracle.py` shares no layout code with the pages, because a fault in shared code would pass both. It reads a drawn page as a reader does: the line numbers, the references, what reaches outside the frame and the figures. `tests/page_checks.py` checks a whole package: that each reference names a place where its target is drawn, the figures and the references to them, that a name at the end of a line and the place that it stands for refer to each other, the references at a page cut, the name beside each earth mark, and the box around the devices of each location outside the panel. `check_grid` of `tests/test_shapes.py` runs these checks on every drawing that it draws, and `tests/test_page_checks.py` checks that each one reports a fault patched into a clean package.

## The cover

`tests/test_cover.py` reads the table of the sheets back from the drawn cover. It draws tables of 0 to 200 pages, and long texts, on each paper in both layouts and both presets. No text leaves its room, touches another text or stands on a line.

## The tables of strips

`tests/test_striptable.py` reads the table of each strip in a `show=` back from the drawn shapes, and compares it with the terminal list: each terminal once, with its wires, its far ends and its jumpers. It does so on each paper in both layouts and in each preset, with levels, bars, a comb, a ground block, spares and a strip that runs over to more pages. The tables of Tumbler's strips have what its PDF prints, or what the box of the 480 V machine has where that differs. Each reference names a line where the page of the rows prints the name of the terminal. No text leaves the page, touches another text or stands on a line.

## Figures

`tests/test_figures.py` reads the figures of each page of Tumbler and of the pump back from the drawn shapes. Each page draws the figures that it lists, inside the frame and above the title band, and the rows of the page end left of its figures.
