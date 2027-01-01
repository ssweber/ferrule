# The look of the pages

`ferrule.toml` sets how the pages look. It stands beside your drawing file, as in the [Quickstart](quickstart.md#start-a-project). Write the settings of this page above any table, such as `[wire_colors]`. Each picture is a page of this small panel, or a part of it:

```python
from ferrule import *
from ferrule.hardware.generic import ControlRelay, PilotLight, Pushbutton

panel = Location("Panel")

with panel:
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

## The style

`style` picks the symbols, and the usual page that goes with them. Start with one of the two. Every other setting of this page changes one thing in it.

### `"us"`

US symbols on a ladder. This is the style when `ferrule.toml` names none.

```toml
style = "us"
```

![The circuits with US symbols from left to right between two rails, with line numbers and a border with zones](../images/look-us.svg)

### `"iec"`

IEC symbols, with the circuits down the page.

```toml
style = "iec"
```

![The same circuits with IEC symbols, down the page from the power across the top, in a border with zones](../images/look-iec.svg)

## Which way the circuits run

`circuits` says which way the circuits run on the page. It doesn't turn [the paper](#the-paper).

### `"horizontal"`

From left to right, between two rails at the sides. This is the default of the `us` style. With `iec`, it makes a ladder with IEC symbols.

```toml
style = "us"
circuits = "horizontal"
border = "zones"
```

![Two rails at the sides, and circuits with US symbols between them](../images/look-horizontal.svg)

### `"vertical"`

Down the page, with the power across the top. This is the default of the `iec` style. These pages can't have line numbers, so a page with US symbols needs [`border = "zones"`](#zones) too:

```toml
style = "us"
circuits = "vertical"
border = "zones"
```

![The power across the top, and circuits with US symbols down the page](../images/look-vertical.svg)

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

Zones only. `(2-B-7)` means sheet 2, row B, column 7. This is the default of the `iec` style. [Vertical circuits](#vertical) need it, because their pages can't have line numbers.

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

## The wire numbers

`wire_numbers` says how `ferrule` numbers a wire that has no number yet. Choose it before you [lock the wire numbers](concepts.md#lock-the-wire-numbers), because a locked wire keeps its number.

### `"sequential"`

1, 2, 3 and so on. This is the default, as in the pictures above.

### `"line"`

The number starts with the line where the pages first print it. 2091 is the first wire on line 209, which is line 9 of sheet 2. 2092 is the second one. Use it with [`border = "hundreds"`](#hundreds), so that the margin prints the line in the same way.

```toml
style = "us"
border = "hundreds"
wire_numbers = "line"
```

![The circuits with the line numbers from 205 in the margin, and wire numbers that start with the number of their line](../images/look-wire-numbers.svg)

The tenth wire on line 209 is 209-10. A number that you write in a row stays as it is. Pages without line numbers, such as those with [vertical circuits](#vertical), still count 1, 2, 3, and an info says so.

ferrule never gives a number of the lock to another wire. But if a number left the lock before your first `ferrule lock` with `"line"`, ferrule doesn't know it any more, and another wire can get it.

## Where comments print

`comments` says which end of the row the text of a `comment()` stands at.

### With horizontal circuits

`"end"` prints comments right of the return rail. This is the default, and the picture of [the `us` style](#us) shows it. `"start"` prints them left of the first rail.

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

## The paper

`sheet_size` is the paper: `"11x17"`, `"letter"`, `"legal"`, `"A3"` or `"A4"`. `sheet_layout` says which way it lies: `"landscape"` or `"portrait"`. Without these settings, the pages are 11x17 in landscape.

```toml
style = "us"
sheet_size = "letter"
sheet_layout = "landscape"
```

![A whole letter page in landscape, with the circuits in the upper half and the title band along the foot](../images/look-landscape.svg)

```toml
style = "us"
sheet_size = "letter"
sheet_layout = "portrait"
```

![A whole letter page in portrait, with the circuits in the upper part and the title band along the foot](../images/look-letter.svg)

Symbols and texts have the same size on every paper. So less fits on a small one, and a sheet can take more pages. The two settings don't change [which way the circuits run](#which-way-the-circuits-run).

## The spare cores of a cable

`draw_spares` says whether the rows draw the spare cores of a cable. To show it, the panel gets a second sheet, with a cable that has a spare core:

```python
from ferrule.hardware.generic import FloatSwitch

machine = Location("Machine")

with panel:
    full = PilotLight("PL2", "Tank full")
with machine:
    tank = FloatSwitch("FS1", "Tank full")
W1 = Cable("W1", "Tank", cores=["BN", "BU", "BK"], ends=(panel, machine))

with Sheet("Tank"):
    with power(L, ret=N):
        with wire(W1.BN, tank.no, W1.BU):  load(full)
```

### `true`

The row draws the core BK too, with the word "spare". This is the default.

```toml
style = "us"
draw_spares = true
```

![The row through the cores BN and BU, with the spare core BK under BN](../images/look-spares.svg)

### `false`

```toml
style = "us"
draw_spares = false
```

![The same row, with no core BK](../images/look-no-spares.svg)

The rows always draw a spare core with a `note=`. When a `show=` lists [the cable with its cores](concepts.md#a-cable-with-its-cores), its other spare cores are only in that drawing.

## The colors of the wires

The table `[wire_colors]` holds the wire colors of your shop. The wire list prints them, and the pages don't. [Core concepts](concepts.md#wire-colors) has the table.
