# The look of the pages

`ferrule.toml` sets how the pages look. It stands beside your drawing file, as in the [Quickstart](quickstart.md#start-a-project). Write the settings of this page above any table, such as `[wire_colors]`. This page shows the paper and the borders that you can choose, which way the circuits run, and where a comment prints. Each picture is the page of this small panel, or a part of it:

```python
from ferrule import *
from ferrule.hardware.generic import ControlRelay, PilotLight, Pushbutton

with Location("Panel"):
    L, N  = Rail.supply("L", neutral="N", volts="120vac")
    stop  = Pushbutton("PB1", "Stop", contacts="NC")
    start = Pushbutton("PB2", "Start", contacts="NO")
    run   = ControlRelay("CR1", "Run", contacts="NO NO")
    lamp  = PilotLight("PL1", "Running")

with Sheet("Control"):
    with power(L, ret=N):
        comment("Runs until Stop")
        with wire(stop.nc, Or(start, run.contact[1])):  load(run)
        with wire(run.contact[2]):                      load(lamp)
```

## The paper

`sheet_size` is the paper: `"11x17"`, `"letter"`, `"A3"` or `"A4"`. `sheet_layout` says which way it lies: `"landscape"` or `"portrait"`. Without these settings, the pages are 11x17 in landscape.

```toml
style = "us"
sheet_size = "letter"
sheet_layout = "portrait"
```

![A whole letter page in portrait, with the circuits in the upper part and the title band along the foot](../images/look-letter.svg)

Symbols and texts have the same size on every paper. So less fits on a small one, and a sheet can take more pages. The two settings don't change [which way the circuits run](#which-way-the-circuits-run).

## The border

`border` says what stands around the page, and what a reference under a contact names.

A line is a small step down the page, and not a rung. The margin prints the number of each line that a reference names. It also prints every fifth line, unless the line beside it has a number already.

### `"both"`

Zones on the border and line numbers beside the rail. `(2-09)` means sheet 2, line 9. This is the default of the `us` style.

```toml
style = "us"
border = "both"
```

![Zones on the border, line numbers beside the rail, and the reference (2-09) under each contact](../images/look-both.svg)

### `"zones"`

Zones only. `(2-B-7)` means sheet 2, row B, column 7. This is the default of the `iec` style. The [circuits of that style run down the page](#which-way-the-circuits-run), and such a page can't have line numbers.

```toml
style = "us"
border = "zones"
```

![Zones on the border, no line numbers, and the reference (2-B-7) under each contact](../images/look-zones.svg)

### `"lines"`

A plain frame, with line numbers beside the rail.

```toml
style = "us"
border = "lines"
```

![A plain frame, line numbers beside the rail, and the reference (2-09) under each contact](../images/look-lines.svg)

### `"hundreds"`

The same, but each line number starts with its sheet. Line 9 of sheet 2 is 209.

```toml
style = "us"
border = "hundreds"
```

![A plain frame, line numbers from 205 beside the rail, and the reference (209) under each contact](../images/look-hundreds.svg)

When sheet 2 needs a second page, that page is 2.1, and its line 9 is 2.109.

## Which way the circuits run

`circuits` says which way the circuits run on the page. It doesn't turn [the paper](#the-paper).

### `"horizontal"`

From left to right, between two rails at the sides. This is the default of the `us` style. `style` picks the symbols. This page has IEC symbols on horizontal circuits:

```toml
style = "iec"
circuits = "horizontal"
```

![Two rails at the sides, and circuits with IEC symbols between them](../images/look-horizontal.svg)

### `"vertical"`

Down the page, with the power across the top. This is the default of the `iec` style. These pages can't have line numbers, so a page with US symbols needs `border = "zones"` too:

```toml
style = "us"
circuits = "vertical"
border = "zones"
```

![The power across the top, and circuits with US symbols down the page](../images/look-vertical.svg)

## Where comments print

`comments` says which end of the row the text of a `comment()` stands at.

### With horizontal circuits

`"end"` prints comments right of the return rail. This is the default.

```toml
style = "us"
comments = "end"
```

![The comment right of the return rail and the contact list](../images/look-ladder-end.svg)

`"start"` prints them left of the first rail.

```toml
style = "us"
comments = "start"
```

![The comment between the line numbers and the first rail](../images/look-ladder-start.svg)

### With vertical circuits

`"end"` prints comments along the foot of the page. This is the default.

```toml
style = "iec"
comments = "end"
```

![The foot of the page, with the comment under its circuit](../images/look-upright-end.svg)

`"start"` prints them along the head of the page.

```toml
style = "iec"
comments = "start"
```

![The head of the page, with the comment above its circuit](../images/look-upright-start.svg)
