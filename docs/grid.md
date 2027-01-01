# The grid

Read this before you change the code that draws a page. Every ladder sheet is drawn from a grid of cells, in `src/ferrule/grid/`. The docstring of each module says what the module does. This page says how the steps fit together, and what to look out for when you add something.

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

`dump()` writes the cells of a grid as text with box-drawing characters, for a person to read.

## The steps

| Step | Function | Returns |
| --- | --- | --- |
| box | `grid.boxed.boxed(built)` | the build with a figure for each wired device that no row draws, and a block for each arrow to it. It has the sheet "Devices" for the figure of each device that no `show=` lists. It also has a block for each arrow at a pin that a text of another sheet stands for. The next steps read this build. A cut can part a pin from a text of the same sheet that stands for it. `package()` then composes the sheet again, with an arrow at that pin (`grid.boxed.with_crossed()`) |
| join | `grid.joined.rows_joined(built, number, apart)` | the build with one row for the rows of a sheet that end at one place, such as two contactors at one motor. A row that joins no other row ends at the first terminals or cores after which an earlier row names the same places. With `apart=True` no rows join. Compose and the check read this build |
| compose | `grid.compose.grid(built, sheet)` | a `Grid` of the whole sheet: cells on tracks and columns |
| check | `grid.nets.check(grid, built, sheet)`, `check_pages(pages, built, sheet)` | faults, such as a short, a wire that is not drawn, a loose side or a false line |
| pitch | `grid.place.pitched(grid, entries, style)` | the same `Grid`, with the gap before each track that stands close under another, measured once on the whole sheet. No page has a smaller gap there |
| cut | `grid.cut.cut(grid, built, over)` | the pages that fit, each a `Grid` |
| layers | `grid.layers.layers(grid, built, style)` | the texts and the stubs of a page, each on an anchor |
| place | `grid.sheet.Fitter.placed(page)` for a page of a package, `grid.place.place(grid, entries, style)` for a sheet with no cut | a `Placed`: a place for each column, track and layer entry. The placement widens the gap between two close lines until `overlaps()` finds nothing on the page that a wider gap can part. The cut measures its pages with the same placement |
| draw | `grid.draw.draw(placed, built)` | a `Scene` of the rows of a page |
| page | `grid.page.package(built, style)`, `grid.page.draw(built, page)` | the pages, with the border, the figures, the tables of strips, the drawings of cables, the pictures and the references |

`ferrule.grid.cells` gives the model: a track, a column, the tokens of a cell, the link between two cells, and the one rule that joins them.

## The limits of the check

`ferrule.grid.nets` compares the cells of the pages with the wires of the build. Its docstring ends with the cases that it misses, under "The check has these limits". Read them before you trust a clean result. The tests erase each line of their drawings and ask the check to report it, except in those cases (`_limit()` in `tests/test_grid.py`). When you close a limit, take it out of both places.

## When you add something to a page

A level page and an upright page come from the same code. Only `ferrule.flow` knows which way the lines run. So count a place along the lines and across them, and let the flow return x and y:

- **A box**, such as a PLC's. Take its size from the tracks and the columns that it covers, and its corner from `flow.xy()`.
- **A block of text**, such as a list at the end of a line. Its lines stand one under the other on both pages. `flow.along(width, height)` is the room that the block needs along the line, and `flow.across(width, height)` the room across it.
- **A label by a line or a symbol.** Say where it stands along the lines and across them, as a method of `Labels` in `ferrule.labels`. `_off()` turns that place into the x, the baseline and the anchor of a text. When only the side of the line differs between the two pages, add the side to `Sides`. Add a field to `Labels` only when the rule itself differs.
- **A list of references.** Make its entry with `refs_at()` in `grid/refs.py`. The list then breaks between two references when its line has no room for it, and its lines stand together, each aligned as the first. The rows of a page leave it at least the width `fonts.narrowest()`. That width has a limit, so more pages make a long list taller, and they do not make the rows narrower. A contact list breaks at `Style.comment_width` instead.
- **A text that names one line.** Give it an entry in `grid/layers.py` and a slot in `Labels`. The placement then makes room for it.

The contact list of a coil stands past the end of the coil's line, at an `AtList` anchor. The placement makes room for it across the lines and along them, so the cut counts it. The text of a `comment()` stands past the lists, at an `AtComment` anchor, and it gets its room in the same way. Any other block of text by a row can use that anchor too.

A test in `tests/test_layers.py` finds most code that asks which way the lines run. It can't find all of it. These pass the test and are still wrong:

- `LABELS[flow].stack_before`, which is True only on an upright page.
- A local name that `f, g = self.flow, 1` gives to a flow.
- A comparison of `flow.xy(1, 0)` with `(1, 0)`, of `Pin.step` with `(0, 1)`, or of a width with a height.

To draw a new symbol, see [symbols.md](symbols.md).
