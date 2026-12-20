# Symbols

```python
from dataclasses import replace

from ferrule import symbols
from ferrule.style import PRESETS, STYLE

coil = symbols.symbol("coil", lines=2)
upright = symbols.symbol("coil", lines=2, style=PRESETS["iec"])
refs = coil.slot("refs")
iec = symbols.symbol("coil", lines=2, style=replace(STYLE, symbol_set="iec"))
```

Each symbol of a set is a function in `src/ferrule/symbols.py` that draws the symbol in its own coordinates (decisions #139). `SYMBOLS[set][name]` holds the entry of each symbol. There are two sets, "ansi" and "iec", and `Style.symbol_set` names the set that a style draws with. The default is "ansi", which the `us` preset of `PRESETS` keeps. The `iec` preset sets "iec" (decisions #183). The symbol set and the direction of the lines are two settings: each set draws on a level page and on an upright one. `Style.direction` says which way the lines run. The `us` preset has level pages, and the `iec` preset upright ones (decisions #243). The slots of a symbol stand where the `labels` argument of `symbol()` says, and the default is `STYLE.labels`. The grid passes `Style.labels` (decisions #183). The grid finds the tag, the references and the stubs of a symbol through its named slots. A box prints each pin's name inside it (`Symbol.names` is "inside"), and only a box has an `Entry.spread`. Every set lists the symbol `box`. When a device type writes a `symbol=` that the sets do not list, the build warns about the name (`symbol-unknown`) and gives the part the symbol `box` (`BuiltPart.symbol`, decisions #182). So every symbol that a sheet draws is an entry of the set. A type can also write `symbol="box"` itself, and gets no warning.

This page lists the rules that every symbol follows. Each rule names the test in `tests/test_symbols.py` that checks it. The tests draw every symbol of each set on one to four lines, in its normally open form and, when it has one, its normally closed form. `make test` draws a fixed sample of these variants, and `make test-hypothesis` draws the rest. The sample draws each symbol of each set, in each of its forms, at least once. It draws each set on each number of lines.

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

`test_the_symbol_that_the_docs_write_follows_the_rules` runs this code on one to four lines. It checks the rules of this page that `RULES` lists in `tests/test_symbols.py`: the pins, the ink, the stub and the places of the texts. Two more tests check that no two texts of the heater overlap, alone and on a page that uses its earth pin.

1. **Draw the lines to the right.** Pin "in" of line 0 is at (0, 0), and y grows down. `line_ys()` returns the y of each line, one `Style.line_gap` apart. The grid draws a symbol in a style with a wider gap, a larger box or a longer stub when its texts need it (decisions #245), so read every size from the style. The function never asks which way the page runs, because `symbol()` turns the drawing.
2. **Put every pin on the grid.** `snap()` rounds a length up to the grid. `line_pins()` returns pin "in" at x = 0 and pin "out" at the width, on each line. Pass `out=False` for a symbol with no pin on its right. Draw ink to every pin.
3. **Finish the drawing.** `finish()` works out the box of the ink and returns a `Drawing`. Its argument `names` says which texts the symbol prints. You state no place for a text, because `ferrule.labels` places them all (decisions #241). A text that you draw as part of the symbol, such as the "M" of a motor, needs the anchor "middle".
4. **Add a stub when the symbol needs one.** A stub is the short line that a sheet draws from a symbol to an earth mark, or to the name of the device's return. `stubbed()` adds stub "earth" or "return" under the middle of the body. The pin of the stub stands on the grid, at the end of the lead. So the width must be an even number of grid units.
5. **Register the symbol.** Add `"heater": HEATER` to `ANSI` in `src/ferrule/symbols.py`. The IEC set draws it too, unless `IEC` lists its own drawing under the same name. When `IEC` lists none, add the name to `REUSED` in `tests/test_symbols.py`, or `test_the_iec_set_draws_the_ansi_drawing_only_where_the_docs_say` fails. `per_line` is True for a symbol that repeats one pole on each line. Set `nc=True` when the function draws a normally closed form for its argument `nc`. Set `rated=True` when the symbol prints the rating of its part. `spread` draws the symbol over rows at any distance, as a box does. A part then names the symbol with `symbol="heater"`.

A project can't register a symbol of its own yet (design §12).

| `names` | The symbol prints |
|---|---|
| `"outside"`, the default | a tag, a description, references, and each pin's name outside the symbol |
| `"inside"` | a tag, references, and each pin's name inside a box |
| `"marking"` | references, and a strip and a screw |
| `"cable"` | a tag, a description, references, and the marking of each core |

`symbol()` and `spread()` turn the `Drawing` to the page with `turned()`, give it its text slots with `ferrule.labels.LABELS`, and add the chevrons of molded plugs. The symbol of a cable reads one place of a text: a spare core is as long as the widest marking over it.

## See the whole set

```bash
make specimen
make specimen SPECIMEN_ARGS="--ref main"
```

The first command writes `dist/specimen/symbols.svg`. The page draws each symbol on one to four lines, in each of its forms, and once more with each stub that it has, with a grid of 0.1 inch behind it. Each row draws these on a level page first, and then on an upright page. A red dot marks each pin. A blue cross marks the anchor of each text slot, and the slot's text names it: `TAG`, `description`, `refs`, `strip`, `screw`, `RAIL`, or a pin and its line, such as `in0`. A slot that stacks under another slot stands under one line of it. Git ignores `dist/`.

The second command also draws the set with the code of `main`, and it writes `dist/specimen/compare.html`. For each drawing that differs, the page shows three pictures: the drawing at `main`, the drawing in your tree, and both on top of each other. The drawing at `main` is red and yours is green. The overlay draws the grid, the anchor crosses and the caption once, from your tree. You can pass any commit that git knows. The script draws with the code in `src/ferrule` at that commit. If that code lacks a function that the script calls, the script prints the commit's error and writes no compare page.

## The look

```python
from ferrule.principles import broken
from ferrule.style import PRESETS, Look, looked

style = PRESETS["us"]
assert broken(style) == []
smaller = looked(style, Look(filled_mark=3.5))
assert broken(smaller) == []
```

Eight principles set how big each part of a drawing is and which pen draws it (decisions #184). `Look` in `src/ferrule/style.py` holds the relations that they state. `looked(style, look)` returns the style with every pen, text size and symbol size worked out from the look. Each preset of `PRESETS` has the default `Look()` (decisions #189). A `Style()` built from the defaults of its fields has no look.

A module is a quarter of the line gap of the look. A pen is the line gap over 30. `LOOK_SIZES` gives each size of a symbol as a count of modules, of grid units or of pens. Each principle below names its test in `tests/test_look.py`. Each test runs over each preset, with the pages that it draws, and over the IEC symbols on level pages.

1. **One module on a ladder.** The gap of a contact is 1 module. Its plate is 2 modules, a coil 3 and the line gap 4. (`test_principle_1_a_contact_gap_a_plate_a_coil_and_the_line_gap_are_1_2_3_and_4_modules`)
2. **A symbol leaves a quarter of its line gap empty.** No symbol on one line is taller than 0.85 of the line gap. A motor is the one exception. It is 6 modules across, and it reaches across the three lines of its phases. When the ring does not reach each line within 60° of its middle, the lead of each outer line bends in to meet the ring. (`test_principle_2_no_symbol_on_one_line_is_taller_than_0_85_of_the_line_gap`)
3. **One stroke.** The pen is between 3% and 4% of the line gap. The stroke of a letter that is not bold is 0.75 to 1.1 pens. The stroke of a bold device tag is 1.6 pens. The stroke of a letter is the stem of the capital I of Liberation Sans, from `src/ferrule/data/stems.toml`. Liberation Sans has the widths of Helvetica on ASCII, and its outlines are published. (`test_principle_3_the_pen_is_a_thirtieth_of_the_line_gap_and_a_letter_is_one_pen`)
4. **A connected line keeps one pen.** Sam: "we never make step changes on Connected lines, that makes things look cheap" (decisions #242). A wire keeps its pen through a terminal, a chevron, a cable's capsule and a core's slash, and into a symbol. So every wire and every line of a symbol draw in the same pen. The stub of a spare core and the unused rows of a ZIPLink have that pen too. (`test_principle_4_a_connected_line_never_changes_its_pen`) A mark around a line or across it draws in two thirds of that pen: the capsule, the slash and the dashed link. The outer frame of the border draws heavier, and nothing else does. On the drawing, only a device's tag is bold. A reference is not a tag, and neither is the name of a pin with its device, such as `R3:2`. (`test_principle_4_every_wire_and_symbol_line_takes_one_pen_and_only_a_device_tag_is_bold`)
5. **A small round mark is 4 or 5 pens across.** A filled mark, a dot where lines join or a junction, is 4 pens across (3.5 to 4.5). An open mark, a post or a terminal, is 5 pens across (4.5 to 5.5). A filled mark reads heavier than an open one, so it is smaller (Sam, 2026-12-11). With the look, an ANSI terminal is an open circle with no slash, the same as a post and the IEC terminal (Sam, 2026-12-11). With no look, an ANSI terminal keeps the slash. (`test_principle_5_a_filled_mark_is_four_pens_across_and_an_open_mark_five`, `test_principle_5_a_terminal_with_the_look_is_an_open_circle_with_no_slash`)
6. **At most three text sizes.** The drawing has at most three text sizes. The largest is at most 1.4 times the smallest. (`test_principle_6_the_drawing_has_three_text_sizes_and_the_largest_is_at_most_1_4_times_the_smallest`)
7. **A text belongs to one symbol, and its place shows which.** A text of a symbol stands at most half its size from the ink of the symbol, from another text of the symbol, or from the pin that it names. Every other symbol, and every text of another symbol, stands at least twice as far from it. Each symbol drawn alone places its tag and its pin names within half their size of its ink or their pin. (`test_principle_7_the_tag_and_each_pin_name_of_a_symbol_stand_at_most_half_their_size_off_its_ink`) On the grid pages of Tumbler and the pump, every tag, rail name and terminal marking meets both sentences, but for one rail name in the `iec` preset. (`test_principle_7_on_a_page_each_tag_rail_name_and_terminal_marking_stands_by_its_symbol`) Some references, descriptions and pin names do not. See "Where the set breaks a rule". A reference meets a looser rule on every page. It stands no farther than its own size from the ink of its owner or from a text that its owner prints, and its owner is nearer to it than any other symbol or text. A stub owns only what it draws, so a motor's references stand under its description beside the ring, and none stands under the earth mark. An arrow beside its line prints its references beside its name, on the side away from the line, such as "CALL_HEAT 15 (8-06)", as the Tumbler PDF does. So does the name where a line comes from another page. So each end of a page cut of three lines, one pole pitch apart, keeps its reference. Any other name prints its references under it. (`test_principle_7_on_a_page_each_reference_stands_by_the_glyph_that_prints_it`, and `check_grid()` in `tests/test_shapes.py` on every composed drawing) A wire number is not measured. It belongs to its wire, and principle 8 tests it.
8. **A line breaks only at a device or a contact.** A text never stands on a wire. Every wire of the built project runs whole between its pins on the page. (`test_principle_8_every_wire_runs_whole_between_its_pins_and_no_text_stands_on_it`)

With the default look, the presets draw with these values:

| Value | Size | From |
|---|---|---|
| Line gap | 3 units, 21.6 pt | Principle 1. The rung spacing that sizes the symbols, pens and marks. It places no line |
| Pole pitch | 2 units, 14.4 pt | `Pitch.pole`, the gap between two lines of one part. `Style.line_gap` returns it |
| Module | 5.4 pt | Principle 1 |
| Pen of a wire and a symbol | 0.72 pt | Principles 3 and 4 |
| Cable capsule, core slash, dashed link, thin lines of the border | 0.48 pt | Principle 4. `Look.fine`, two thirds of a pen |
| Outer frame | 1.08 pt | `Look.frame`, a pen and a half |
| Dot, junction | 2.88 pt across | Principle 5, filled |
| Post, terminal | 3.6 pt across | Principle 5, open |
| Device tag | 8 pt bold | Principles 4 and 6 |
| Pin with its device's tag, mark | 8 pt | Principle 6 |
| Cable tag, description, wire number, rail, note, reference | 7 pt | Principle 6 |
| Pin name, zone, caption | 6 pt | Principle 6 |
| Title | 10 pt bold | The title band is not the drawing |
| Gap from a label to its symbol | 3 pt | Principle 7 |
| Fuse | 14.4 pt by 5.4 pt | 2 units by 1 module. The pins must land on whole units |
| Line ends and joins | butt, mitre | `Look.cap`, `Look.join` |
| Wire ends | square | `Look.wire_cap`. A corner and the joint of a wire and a hop have no notch |

`Style.line` and `Style.text` say how heavy each kind of line and text is:

```python
from ferrule.style import STYLE, LineLevel, TextLevel

assert STYLE.line["detail"] == LineLevel("fine")
assert STYLE.text["tag"] == TextLevel("large", bold=True)
assert STYLE.text["cable"] == TextLevel("middle")
```

To change one kind, change its field, and work the sizes out again with `looked()`. In a ferrule.toml, `[text.pin]` with `size = "large"` does both (decisions #261). `size` and `weight` can also be a number of points. To change every fine line, change `Look.fine`. To change a text size, change `Look.texts`. The placement measures each text in the size and the weight of its kind, so a page makes room for a wider text. A larger name of a pin spreads the lines, the box and the stub that it stands by (decisions #245). (`test_one_row_of_the_table_changes_the_look_of_one_kind_of_text`) Principle 4 lets a text be bold when its field says so, so a field made bold gives no `look-principle` warning. `ferrule.scene` says what each kind is. After a change, write the hashes of the pinned pages again with `uv run python tests/test_unbroken.py`.

Each dashed line of the grid starts and ends on a full dash. The SVG writer counts the dashes of a line as `round((length + gap) / (dash + gap))`, at least 1. Then it stretches or shrinks the dash so that the dashes and the gaps fill the line. `ferrule.svg.fitted()` returns the dash and the gap. The writer prints the gap rounded to two decimals, then the dash rounded up from the printed gap, so the last dash reaches the end of the line. This holds with the look and without it, because each scene of the grid asks for it with `Scene.fit_dashes`. (`test_every_dashed_line_that_the_grid_draws_starts_and_ends_on_a_dash`)

The grid warns with `look-principle` about each principle that a project's style breaks. `ferrule.principles.broken()` measures the style. The pages still draw (decisions #174).

A description prints as it is typed (Sam, 2026-12-11).

The pole pitch stays 2 units (Sam, 2026-12-11). So two lines of one part stand 14.4 pt apart, closer than the line gap of the look. If you measure a page, the line gap of the look is not the gap between the poles of a breaker.

`Look.texts` are points. If you change `Look.line_gap` or `Look.strokes`, change `Look.texts` too. Otherwise the stroke of a letter can stop matching the pen, and the grid warns that the style breaks principle 3.

## The rules

The rules give lengths in grid units. One unit is 0.1 inch, `Style.grid` (decisions #176). Two lines of one part are 2 units apart, `Style.line_gap`, or further when the names of its pins need it. `SymbolSizes` gives the size of each body in grid units too. `Style.sizes` returns them in points, for the unit of the style. The ink of a symbol includes each text that it draws, such as the "M" of a motor, measured as its box in the drawing's font.

**Pins**

1. Pin "in" of line *i* is at x = 0 and y = *i* line gaps, on the left. Pin "out" of the line is at the symbol's width, on the right. A motor has no pin "out". (`test_pin_in_and_pin_out_stand_where_each_line_meets_the_symbol`)
2. A pin on the bottom stands under the middle of the width, below the last line. A motor has pin "earth" there. A prox on one line has pin "return" there (decisions #175). (`test_a_pin_on_the_bottom_stands_under_the_middle_below_every_line`)
3. Every pin is on the grid. (`test_every_pin_is_on_the_grid`)
4. The width is a whole number of units. With a pin on the bottom, the width is an even number of units, so that its middle is on the grid. (`test_the_width_is_a_whole_number_of_grid_units`)
5. A line of the symbol reaches every pin, so that a wire that ends at the pin meets the drawing. (`test_the_ink_of_the_symbol_reaches_every_pin`)
6. The ink stays between pin "in" and pin "out", and above a pin on the bottom. (`test_the_ink_stays_between_pin_in_and_pin_out_and_above_a_bottom_pin`)
7. A pin on the bottom has a stub that runs from the bottom of the ink down to the pin, less than one unit long. When the sheet draws a stub to an earth mark, the description and the references move beside the symbol. On a symbol with a pin "out", they move under the earth mark instead, because the line and the name of that pin are beside the symbol. When it draws a stub to the name of a return, the description moves under that name. (`test_a_pin_on_the_bottom_has_a_stub_from_the_ink_down_to_it`)

**Sizes, strokes and text**

8. Every size comes from `style.py`. No number in `symbols.py` is a length. The test doubles every size of the style and expects every place in the symbol to double. Then it halves them and expects every place to halve. It does so with the style that has no look and with the preset of each set. The small contact before a cross-reference follows the rule too. (`test_every_size_of_a_symbol_comes_from_the_style`, `test_every_size_of_the_small_contact_before_a_reference_comes_from_the_style`)
9. A symbol draws in the `symbol` stroke. The solid capsule of a cable and the slash of a core draw in the `detail` stroke, and the core itself keeps the `symbol` stroke. The dashed link between poles draws in the `link` stroke, and it is upright. The capsule of a shielded cable draws in the `link` stroke too: two upright sides and an arc at each end. The only text inside a symbol is a `mark`, such as the "M" of a motor. (`test_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke`, `test_with_the_look_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke`)
10. No text is turned. (`test_no_text_of_a_symbol_is_turned`)

**Lines and poles**

11. The ink reaches the first line and the last line. (`test_the_ink_reaches_the_first_and_the_last_line`)
12. A symbol of poles, such as a contact, draws its drawing on one line again on each line. On two lines or more, one dashed link runs down through the middle of the poles. Fuses, terminals and lone cores have no link. Each fuse opens alone, and each terminal and each core is a part of its own. (`test_a_symbol_of_poles_repeats_its_pole_on_each_line_with_one_link`)
13. The poles of a symbol do not touch. One pole is less tall than the gap between two lines. (`test_the_poles_of_a_symbol_do_not_touch`)

**Text slots**

14. The tag stands over the ink. The description stands under the ink and under the pin names, and the references stand under the description. All three are centred on the width. A box and a terminal print no description on a sheet, so they have no slot for one. Their references stand under the ink. A terminal has no slot for a tag either. A cable's capsule prints its description between the tag and the capsule, and its references under the capsule. (`test_the_tag_stands_over_the_ink_and_the_description_and_references_under_it_all_centred`)
15. A terminal prints its strip and its screw as one marking over it, such as `TB4-1`. (`test_a_terminal_prints_its_strip_and_its_screw_as_one_marking_over_it`) With `Style.labels.terminals` set to `"split"`, the strip stands over the terminal and the screw under it, and the references start under the screw. (`test_a_split_terminal_prints_its_strip_over_it_and_its_screw_under_it`)
16. Each pin's name stands under its line, just outside its pin. A name on the left ends at its pin, and a name on the right starts at its pin. A box puts each name inside, on the line of its pin. A box also has a slot in the middle of each line, for a line whose two pins have one name. When all its pins have one name, it prints its tag and that name as one text, such as `R3:2`, in its slot `port`. The slot stands where the tag would. (`test_a_box_prints_its_tag_and_a_pin_where_its_tag_goes_at_its_own_size`) A terminal has no slot for a pin name. A cable's capsule prints the marking of each core over its line, past its slash, and has no slot for the name of a pin "in" or "out". (`test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box`)
17. A pin's name keeps `Style.line_clear` from every other line of its symbol. (`test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol`)

**Sets and pages**

18. Every set lists the same symbols. (`test_every_set_lists_the_same_symbols`)
19. The style picks the set. `symbol()`, `spread()` and the grid each draw from the set that `Style.symbol_set` names. The tests also list a third set, for the tests only. It draws each symbol that ANSI draws as a box as a coil, and each other symbol as a box. (`test_the_style_picks_the_set_that_draws_each_symbol`, and `test_the_style_picks_the_set_that_says_which_parts_print_as_a_box` in `tests/test_ladder.py`)
20. The sets can't be changed after import. So a symbol that `symbol()` drew and cached always matches its entry. (`test_the_sets_are_read_only_so_a_drawn_symbol_matches_its_entry`)
21. A symbol of either set has the same pins and the same slot names on both pages. A symbol has a slot for each text that a sheet prints with it, and for no other, so the grid prints a text only in a slot that the symbol has. A symbol that prints its pin names outside has the slots `tag`, `description`, `refs` and `pin`. A box has `tag`, `port`, `refs` and `pin`. A terminal has `refs`, `strip` and `screw`. A cable's capsule has `cable`, for its tag, and `description`, `refs` and `pin`. (`test_every_symbol_of_every_set_has_the_same_pins_and_slots_on_both_paths`) The entry of a symbol states two more facts. `Entry.rated` says that the symbol prints the rating of its part, such as `5 A`, in its description slot, above the description. A fuse, a breaker and an overload do. (`test_a_symbol_that_prints_a_rating_has_a_slot_for_it`) `Entry.spread` draws the symbol over the lines of a span. Each line stands as far below the one before as its row is tall (decisions #190). Only a box and a cable's capsule have it. A part joins a span only when it is drawn as a box or is a core of a cable (decisions #229). `spread()` raises `LookupError` for any other symbol. Over lines one line gap apart, it returns the same symbol as `symbol()`. (`test_a_symbol_that_spreads_over_rows_one_line_gap_apart_is_its_own_symbol`, `test_a_symbol_spreads_over_the_rows_of_a_span_only_when_it_draws_as_a_box`, and `test_the_flipped_set_spreads_the_symbols_that_it_draws_as_a_box`) A stub of a symbol that prints no description, such as a box, has no description slot either (`test_a_box_with_an_earth_stub_has_no_description_slot_on_either_path`).
22. The upright symbol is the level symbol with x and y swapped. `turned()` turns every symbol, so no symbol is drawn twice by hand. A pin on the left goes to the top, a pin on the right goes to the bottom, and a pin on the bottom goes to the right. (`test_an_upright_symbol_is_the_level_symbol_with_x_and_y_swapped`)
23. Upright, the tag, the description and the references stack left of the ink, in that order. A box has no description in its stack, and a terminal has only its references. Each ends `Style.label_gap` left of the ink. A terminal's stack starts under a text that the terminal prints on its left. (`test_upright_the_tag_the_description_and_the_references_stack_left_of_the_ink`) When the pin names stand between the stack and the symbol, each slot of the stack names the pin slots in `Slot.clear`. The names of a box stand inside it, and a terminal prints none. So `Slot.clear` is None on the stack of a box and of a terminal. `Symbol.cleared()` takes the boxes of the pin names that a sheet prints, and returns the symbol with the stack ending `Style.label_gap` left of the leftmost of them. (`test_upright_the_stack_stands_clear_of_the_pin_names_on_its_side`)
24. Upright, each pin's name stands beside its line, by its pin. `Style.labels.upright_pins` sets the side: `"left"`, the default, or `"right"`. A name inside a box stands right of its line with either value. A cable's capsule prints the marking of each core beside its line, by its slash. (`test_upright_each_pin_name_stands_beside_its_line_by_its_pin`)
25. Upright, a terminal prints its strip and its screw as one text beside it, such as `TB4-1`, on the side of the pin names. (`test_upright_a_terminal_prints_one_text_on_the_side_of_the_pin_names`) With `Style.labels.terminals` set to `"split"`, the strip stands on the left and the screw on the right. (`test_upright_a_split_terminal_has_its_strip_left_and_its_screw_right`)
26. Upright, the name of a return stands right of the end of its stub. (`test_upright_the_name_of_a_return_stands_right_of_the_end_of_its_stub`)
27. A slot that stacks under another slot moves down one line for each line that the slot above prints. (`test_the_references_follow_the_lines_of_the_slots_above_them`)
28. When every slot prints a text of a usual length, no two texts overlap, on either page. The middle of a line of a box counts in place of the names of its two pins. (`test_no_two_slots_of_a_symbol_overlap_when_each_prints`)

## Stubs and names

These rules hold for what the grid of `ferrule.grid` reads from a symbol.

29. `Stub.pin` is the slot for the names of the pins that a stub draws. `Stub.mark` is the slot for the name of the rail beside an earth mark, and a return stub has none. (`test_a_stub_has_a_slot_for_the_names_of_its_pins_and_an_earth_stub_one_beside_its_mark`, and `test_the_slots_of_a_stub_print_the_pin_and_the_rail_beside_its_end` in `tests/test_place.py`)
30. `stubs()` returns the stubs that a symbol has a pin for. The grid hangs an earth stub or a return stub only under a symbol that has the pin. (`test_stubs_names_the_stubs_that_a_symbol_has_a_pin_for`)
31. The sizes of the earth mark are counts of grid units, in `SymbolSizes`. `Style.earth_extent` returns how far the mark reaches past the end of its stub and to each side. The symbols and the figures read the size from there. (`test_the_earth_mark_has_its_size_in_grid_units`)
32. A name has no symbol in a set. `name_mark()` returns what stands at a name: the slots `rail` and `refs` for its text, clear of each line that leaves the name, and pin "in" at the end of each line. (`test_the_text_of_a_name_stands_clear_of_its_lines_and_its_mark`) `NAME_MARKS` in `ferrule.grid.symbol` states, for each kind of name, its mark and whether its references stand beside it. An arrow and both ends of a page cut have them beside the name. At an upright line, both texts of a page cut are turned as the wire numbers are (#249). (`test_the_name_and_the_reference_at_a_cut_turn_with_an_upright_line` in `tests/test_label_room.py`, `test_each_kind_of_name_states_its_mark_and_where_its_references_stand` in `tests/test_place.py`)
33. The arrow of a line that goes on to another sheet lies along the line and points right or down, the way the current runs. (`test_an_arrow_at_a_name_points_right_or_down`)
34. A name of several lines that stand side by side has a bracket between the lines and the text. (`test_a_name_of_three_lines_side_by_side_has_a_bracket`)

## The ANSI pushbutton

The ANSI `pushbutton` and `mushroom` follow Table 1, "Push buttons – momentary contact", of Square D's Wiring Diagram Book (decisions #226). The table draws a bridge across the two posts. The bridge of a normally open button stands over the posts, and the bridge of a normally closed one runs under them. A push rod rises from the middle of the bridge. The rod ends at the same height in both forms. The `mushroom` is the table's "Mushroom Head", which the table lists among the momentary buttons. An `EStop` draws it, and so does a momentary mushroom button such as the GCX3221. Its head is a shallow arc whose top is the end of the rod, so the arc hangs down to each side of the rod.

The table also draws an illuminated button. ferrule has no symbol for it. An illuminated button is a device with a `lamp` part, and the row that loads the lamp draws the `lamp` symbol (decisions #226).

## The ANSI pilot light and the selector switch

Sam picked these looks from compare sheets on 2026-12-17 (decisions #255). They are not built. Today a lamp is a ring with an X.

- The pilot light is a small ring with four short diagonal rays, and a color letter inside the ring. A lamp with no `color=` has an empty ring. The description says what the light means.
- An illuminated pushbutton has one tag, which stands on the button and on the lamp. No line links them. Each part draws where its row names it. A push-to-test light is a lamp and two contacts with one tag.
- A selector contact is the pushbutton's posts and bridge with a lever, so that a row reads alone as a selector. The positions are written at the lever, and the position that closes the contact is written under it, such as HAND. A two-position switch leans its lever to the position that the page draws. A three-position switch points it up. Each contact is complete under one tag, with no link between rows.
- A spring return is words beside the tag, such as "spring return from H". The IEC set may draw the IEC triangle. ferrule invents no mark of its own.

## Terminals and strips

Sam picked these looks on 2026-12-18 (decisions #254). Only the position text is built.

- A terminal of a multi-level block prints its position, a dot and its level: `X1-5.1`.
- In the strip figure, a bar in the middle of a block is a column of dots in the bar column. A comb stands under the clamp on its own side of the block. A comb that joins the seam of two bars is drawn this way.
- A fuse block is a fuse with its own tag, such as `FU5`, with the terminal `TB3-9` under it.
- A knife-disconnect block is two circles with a closed blade.
- A multi-level strip has a row for each block and a cell for each level.

## Cables and plugs

A page draws the cores of a field cable with three symbols (decisions #229):

- `core` is a core on its own: the line through, with a slash in the middle. The page prints its marking as one text, such as `W5-BK`.
- `cable` is a capsule over the cores of one cable on rows that follow each other. Each core runs straight through and has a slash. The last lines can be spare cores. A spare is a short line with a slash, which ends at pin "spare" past its widest marking. The page prints "spare" past that end.
- `shielded_cable` is `cable` with the capsule dashed.

The capsule stands in the middle of the width, so that its tag and its references are centred as on every symbol. Each slash stands `slash_offset` past the middle of the capsule. `symbols.plugged()` adds a chevron at a pin for each molded plug that the glyph states at the pin. The point of the first chevron is at the pin, and each next one stands `chevron_pitch` further out. The name of the pin moves clear of them, as `Labels.plugged()` says. `SymbolSizes` holds every size of these marks: `capsule_half`, `capsule_reach`, `slash_offset`, `core_slash_half`, `core_slash_rise`, `spare_tail`, `chevron_half` and `chevron_pitch`.

## The IEC set

The IEC set draws each symbol in the form of IEC 60617. A sheet drawn with it should look as if the hand that drew the ANSI set drew it too. The IEC set uses the same strokes, the same grid, the same line gap and the same rules for slots as the ANSI set. Its symbols are built from the same kit of pieces. A pole of an IEC contact, switch or breaker is as wide as the ANSI pole, and its pins are in the same places. The temperature switch is the one exception. Every size is a field of `SymbolSizes`.

No drawing copies the geometry of another library. Each one follows the look of these public drawings:

- The QElectroTech element library, at `github.com/qelectrotech/qelectrotech-elements`, in `10_electric/10_allpole`. The list names each element by its file.
- The OpenECraft example "Pump P1 – direct-on-line starter", at `github.com/nilres/OpenECraft`. Its control page is `docs/launch/ai/demo/control.svg`.

| Symbol | The IEC drawing | Looks like |
|---|---|---|
| `contact`, `overload_contact`, `speed_switch` | A blade that leans off the line. Normally closed: a hook at the fixed end, and the blade across it. | `con_simple`, `con_simple_nf`. OpenECraft's contacts 13-14 and 21-22 |
| `power_contact` | The contact with a half circle at its fixed end | `com_puiss1`, `com_puiss_nf1` |
| `breaker` | The contact with a cross at its fixed end | `disjoncteur2` |
| `limit_switch` | The contact with a flag on its blade | `fin_de_course_no`, `fin_de_course_nf` |
| `temp_switch` | The contact with the mark θ over its fixed lead, on the side of its blade | `thermostat_nc` |
| `prox` | The contact with a dashed link to a diamond with two bars in it | `capteur_inductif_no`, `capteur_inductif_nc` |
| `pushbutton` | The contact with a dashed link up from its blade to a bar with a tail at each end | `poussoir`, `poussoir_nf`, in `380_signaling_operating/20_push_buttons` |
| `mushroom` | The pushbutton with a dome on its bar | `au`, in the same folder |
| `fuse` | A box with the line through it | `pojistka1p` |
| `overload` | A box with a step in the line through it | `relais_mono` |
| `terminal` | A circle | `borne_2`. OpenECraft's terminals of strip X2 |
| `coil` | A box | `bobine3`. OpenECraft's coil K1 |
| `transformer` | Two rings that overlap | `transfo_mono` |

The IEC set draws these symbols with the drawing of the ANSI set:

- `lamp`, `motor`, `valve`, `horn` and `thermocouple`. The ANSI drawing already has the IEC form: a circle with a cross for a lamp (`lampe2`), a circle with an M for a motor (`moteur_tri`), a box with a diagonal for a solenoid (`electrovanne`), a body and a flare for a horn (`avertisseur`), and leads from a junction for a thermocouple (`thermocouple`), one to each pin.
- `box`, and each name drawn as one, such as `plc_input`. IEC draws a module as a box too.
- `core`, `cable` and `shielded_cable`, and the chevron of a plug. IEC 60617 marks the conductors of one cable with a loop across them, and a screened conductor with a dashed loop. This is the builder's reading of the symbols of the standard, and no one has checked it against the standard's text. The IEC set draws the slash and the chevron as the ANSI set does (decisions #229).
- `speed_switch` and `overload_contact` are the IEC contact, with no mark. IEC has a mark for each of them. QElectroTech draws them as `con_centrifuge_no` and `act_thermique_nf_esclave`. The ANSI set draws both as a plain contact, so the IEC set does too.

The small contact before a cross-reference (`ref_mark()`) draws the ANSI contact in both sets.

The fuse is an entry of each set. In a style with no look, the ANSI set draws the IEC fuse, a box with the line through it. In a style with a look, the ANSI fuse is a capped box: the line stops at the box, and a bar crosses the box a third of a unit in from each end. Nothing else is inside it. With the look, both fuses are 2 units long and 1 module high. (`test_with_the_look_a_fuse_is_two_units_long_and_one_module_high`)

### Where IEC needs another proportion

- A pole of an IEC contact is about half as tall as an ANSI one. Its blade stands 6 pt off the line on one side. The plates of an ANSI contact reach 6 pt to each side.
- An IEC coil is a box 12 pt along the line. An ANSI coil is a ring 21 pt across. Across the line, both are as tall.
- An IEC transformer is two rings 14 pt across. The rings keep their size on any number of lines, and the transformer is 4 grid units wide, as the ANSI one is. On two lines or more, the lead from each line bends to meet its ring. The windings of the ANSI transformer reach every line, and a lead runs from each winding to each pin.
- The diamond of an IEC proximity switch reaches 3 pt to each side. The ANSI diamond reaches 10 pt. The IEC diamond hangs under the contact, and its pin "return" is where the ANSI one is.
- The mark θ of an IEC temperature switch stands over the fixed lead of the contact. The ANSI zigzag hangs under the contact, and under an IEC contact it would make the pole too tall for the gap between two lines. The fixed lead is long enough to hold the mark, so the IEC switch is 6 grid units wide. The ANSI one is 4.
- The width table has no width for θ, because Adobe's metrics for Helvetica do not list it. `fonts.text_width()` counts θ as one em.

## Where the set breaks a rule

The tests mark each of these as a strict expected failure. When you fix a symbol, its case passes, and pytest fails the run until you remove the mark.

- Rules 2 and 7: the presets draw a motor with its smallest ring on any number of lines, in both sets. On four lines the ring ends at 37.8 pt, above the last line at 43.2 pt. The lead of the last line ends the ink, and the earth pin stands level with that line, not below it. The stub starts at the ring, inside the ink.
- Rule 13: in the ANSI set, one pole of a normally open limit switch is 16 pt tall, a prox is 20 pt tall and a temperature switch is 26 pt tall. The gap between two lines is 14.4 pt. On two lines or more, each pole runs into the next. With the look, a prox is 16.2 pt tall and a temperature switch 18 pt, and the gap between two poles stays 14.4 pt. A normally open limit switch is 13.5 pt tall with the look, and it fits. The pole pitch stays 2 units (Sam, 2026-12-11), so the prox and the temperature switch on two lines or more stay known failures. (`test_with_the_look_the_poles_of_a_symbol_do_not_touch`)
- Principle 7: on the grid pages of Tumbler and the pump, with each preset, some references, descriptions and pin names stand more than half their size from their symbol. They break the first sentence of the principle. The test checks the second sentence only for a text that meets the first. (`test_principle_7_on_a_page_each_reference_description_and_pin_name_stands_by_its_symbol`)
- Principle 7: in the `iec` preset, the rail name `0vdc` on page 4 of Tumbler stands 8.1 pt from its symbol. Half its size is the most that the principle allows. (`test_principle_7_on_the_iec_pages_each_rail_name_stands_by_its_symbol`)

This is not tested:

- The small contact before a cross-reference (`ref_mark()`) is 6.5 pt wide. It has no pins, so it is off the grid.
