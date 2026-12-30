# Symbols

Read this before you add or change a symbol. Each symbol is a function in `src/ferrule/symbols.py` that draws it once, with its lines running to the right. `tests/test_symbols.py` checks the rules that every symbol follows, and its test names say the rules.

## How to write a symbol

This draws a heater: a plain body over all its lines, with an earth pin under it.

```python
from ferrule.drawing import Drawing, finish, line_pins, line_ys, snap, stubbed
from ferrule.scene import Line, Rect
from ferrule.style import Style
from ferrule.symbols import Entry


def heater(lines: int, nc: bool, style: Style) -> Drawing:
    unit = style.grid
    ys = line_ys(lines, style)
    width = 2 * snap(2 * unit, style)
    top, bottom = ys[0] - unit, ys[-1] + unit
    shapes = [Rect(unit, top, width - 2 * unit, bottom - top)]
    for y in ys:
        shapes += [Line(0, y, unit, y), Line(width - unit, y, width, y)]
    drawn = finish(shapes, width, line_pins(ys, width), style)
    return stubbed(drawn, "earth", bottom, style)


HEATER = Entry(heater, per_line=False)
```

`test_the_symbol_that_the_docs_write_follows_the_rules` runs this code on one to four lines, with the rules that `RULES` lists in `tests/test_symbols.py`.

1. **Draw the lines to the right.** Pin "in" of line 0 is at (0, 0), and y grows down. `line_ys()` returns the y of each line. The page draws a symbol in a style with a wider gap, a larger box or a longer stub when its texts need it, so read every size from the style. The function never asks which way the page runs, because `symbol()` turns the drawing.
2. **Put every pin on the grid.** `snap()` rounds a length up to the grid. `line_pins()` returns pin "in" at x = 0 and pin "out" at the width, on each line. Pass `out=False` for a symbol with no pin on its right, such as a three-phase motor. Its entry then needs `through`, a second function that draws the symbol with pin "out" for a part that has a `Return` pin. A thermocouple has no pin on its left, and its `through` adds pin "in". Draw ink to every pin.
3. **Finish the drawing.** `finish()` works out the box of the ink and returns a `Drawing`. Its argument `names` says which texts the symbol prints. You state no place for a text, because `ferrule.labels` places them all. A text that you draw as part of the symbol, such as the "M" of a motor, needs the anchor "middle". A selector switch also returns the place of the word of each position, from left to right, in `Drawing.stops`.
4. **Add a stub when the symbol needs one.** A stub is the short line that a sheet draws from a symbol to an earth mark, or to the name of the device's return. `stubbed()` adds stub "earth" or "return" under the middle of the body. The pin of the stub stands on the grid, so the width must be an even number of grid units. For a body that is not in the middle of the width, such as the core of a US transformer, pass its x as `middle`. The pin is then on the grid only in y.
5. **Register the symbol.** Add `"heater": HEATER` to `ANSI` in `src/ferrule/symbols.py`. The IEC set draws it too, unless `IEC` lists its own drawing under the same name. When `IEC` lists none, add the name to `REUSED` in `tests/test_symbols.py`. `per_line` is True for a symbol that repeats one pole on each line. Set `nc=True` when the function draws a normally closed form for its argument `nc`. Set `rated=True` when the symbol prints the rating of its part. Set `colored=True` when the page prints the color of the part under its description, as at an IEC lamp. `spread` draws the symbol over rows at any distance, as a box does. Set `across` when `per_line` is True and a load has the symbol. It is a function that draws one body over all the lines, for a load whose row brings all of its lines, such as a heating element on L1 and L2. Without it, such a load is a plain box. A part then names the symbol with `symbol="heater"`. The docs site has a page with every symbol. When no drawing of `docs/devices.toml` has yours, `tests/test_gen_symbols.py` fails until you add one to `docs/symbols.toml`.

| `names` | The symbol prints |
|---|---|
| `"outside"`, the default | a tag, a description, references, and each pin's name outside the symbol |
| `"inside"` | a tag, a description, references, and each pin's name inside a box |
| `"card"` | the texts of a PLC card: a tag, references, and each terminal's name and each PLC address inside a box |
| `"marking"` | references, and a strip and a screw |
| `"cable"` | a tag, a description, references, and the marking of each core |

With `"card"`, your function returns a plain box with its pins. The page then draws the box itself, as long and as high as yours, with an open ring at each terminal that a row uses. No other shape that your function returns is drawn. Your function can't draw the rings, because only the page knows which pins have one.

A project can't register a symbol of its own (issue #257).

## Where the mark of a contact stands

A mark on a contact says what moves the contact: a button, a float, a delay. Its side has a meaning too. The sides here are those of a level page. On an upright page, above becomes left and below becomes right.

- **US:** What a person operates stands above the line, such as a pushbutton, a selector switch or a foot switch. What the machine or the process operates hangs below it, such as a limit, float, pressure, flow or temperature switch. The fork or the arrowhead of a delay hangs below the line too. The source is Table 1 of Square D's Wiring Diagram Book. In two of its symbols, the mark is on both sides. The diamond of a proximity switch stands around the contact, and the rod of a speed switch runs through it.
- **IEC:** A mark stands above the line. An on-delay is a dome, and an off-delay is a dish that opens away from the contact. Only the curve of the arc tells the two apart. The contact is slow when it moves from the arc toward the center of the arc. You can move the arc to the other side of the contact and it means the same, as long as you don't mirror it. If you mirror it, an off-delay becomes an on-delay. The one mark on the other side is the diamond of a proximity switch on one line. It stands below the line, because the third wire of a sensor starts at the diamond. The diamond of a switch with two wires stands there too, so that the two look alike.

The wedge of a limit switch lies along the blade, so it moves with the blade. It is on the lower side of a US blade and on the upper side of an IEC one. So the wedge of a closed IEC contact is under the line. The blade of a held US limit switch that is normally closed stands above the line, and its wedge is above the line too.

Before you draw a symbol, compare it with at least two published sources, and name a source in the docstring of the function. Then add the symbol to `MOVED_BY` in `tests/test_symbols.py`, which says who operates each contact. A test checks the side of its mark. For a limit switch, it checks the side of the blade that the wedge is on.

## See the whole set

```bash
make specimen
make specimen SPECIMEN_ARGS="--ref main"
```

The first command writes `dist/specimen/symbols.svg`. It draws each symbol on one to four lines, in each of its forms and with each of its stubs, on a level page and on an upright one. A red dot marks each pin. A blue cross marks the anchor of each text slot, and the slot's text names it.

The second command also writes `dist/specimen/compare.html`. For each drawing that differs, the page shows the drawing at `main`, the drawing in your tree, and both on top of each other. A shape that only `main` has is red, one that only your tree has is green, and one that both have is gray. You can pass any commit that git knows.

To see how whole pages change, run `make pages`, or `make pages PAGES_ARGS="--ref 1d252e8"` for a commit other than `main`. It compares Tumbler, the pump and the drawings of `tests/test_shapes.py`, and writes each page that differs to `dist/pages/compare.html`. It draws every page with both versions, so a run takes a few minutes. It shows at most 40 pages, and `--all` shows the rest. The output holds pages of Tumbler, so never commit it.

After a change that is on purpose, write the hashes of the pinned pages again with `uv run python tests/test_unbroken.py`.

## The eight principles

These say how big each part of a drawing is and which pen draws it. `Look` in `src/ferrule/style.py` holds the numbers, and `looked()` works every size out from them. `tests/test_look.py` has a test for each principle. A project's style that breaks one gets a `look-principle` warning, and the pages still draw.

A module is a quarter of the line gap. A pen is the line gap over 30.

1. **One module on a ladder.** The gap of a contact is 1 module, its plate 2, a coil 3 and the line gap 4.
2. **A symbol leaves room in its line gap.** No symbol on one line is taller than 0.85 of the line gap. A motor is the one exception.
3. **One stroke.** The pen is between 3 % and 4 % of the line gap. The stroke of a letter that is not bold is 0.75 to 1.1 pens.
4. **A connected line keeps one pen.** Sam: "we never make step changes on Connected lines, that makes things look cheap". A mark around a line or across it, such as a capsule or a slash, draws in two thirds of that pen. Only the outer frame is heavier. Only the tag of a device is bold.
5. **A small round mark is 4 or 5 pens across.** A filled mark is 4 and an open one is 5, because a filled mark reads heavier. The circle of an IEC switch-disconnector is the one exception. It is 3 pens across, because a larger one would crowd the fuse on the blade.
6. **At most three text sizes.** The largest is at most 1.4 times the smallest. The title band doesn't count.
7. **A text belongs to one symbol, and its place shows which.** It stands at most half its size from its symbol, and at least twice as far from every other one. A reference may stand up to its own size away. Under a level symbol, the distance counts from the names of its pins.
8. **A line breaks only at a device or a contact.** A text never stands on a wire.
