# Symbols

Each symbol of the ANSI set is a function in `src/ferrule/symbols.py` that returns the symbol in its own coordinates (decisions #139). This page lists the rules that every symbol follows. Each rule names the test in `tests/test_symbols.py` that checks it. The tests draw every symbol of `SYMBOLS` on one to four lines, in its normally open form and, when it has one, its normally closed form.

## See the whole set

```bash
make specimen
make specimen SPECIMEN_ARGS="--ref main"
```

The first command writes `dist/specimen/symbols.svg`. The page draws each symbol on one to four lines, in each of its forms, and once more with each stub that it has, with a grid of 0.1 inch behind it. A red dot marks each pin. A blue cross marks the anchor of each text slot, and the slot's text names it: `TAG`, `description`, or a pin and its line, such as `in0`. Git ignores `dist/`.

The second command also draws the set with the code of `main`, and it writes `dist/specimen/compare.html`. For each drawing that differs, the page shows three pictures: the drawing at `main`, the drawing in your tree, and both on top of each other. The drawing at `main` is red and yours is green. The overlay draws the grid, the anchor crosses and the caption once, from your tree. You can pass any commit that git knows. The script draws with the code in `src/ferrule` at that commit. If that code lacks a function that the script calls, the script prints the commit's error and writes no compare page.

## The rules

The rules give lengths in grid units. One unit is 0.1 inch, `Style.grid` (decisions #176). Two lines of one part are 2 units apart, `Style.line_gap`.

**Pins**

1. Pin "in" of line *i* is at x = 0 and y = *i* line gaps, on the left. Pin "out" of the line is at the symbol's width, on the right. A motor has no pin "out". (`test_pin_in_and_pin_out_stand_where_each_line_meets_the_symbol`)
2. A pin on the bottom stands under the middle of the width, below the last line. A motor has pin "earth" there. A prox on one line has pin "return" there (decisions #175). (`test_a_pin_on_the_bottom_stands_under_the_middle_below_every_line`)
3. Every pin is on the grid. (`test_every_pin_is_on_the_grid`)
4. The width is a whole number of units. With a pin on the bottom, the width is an even number of units, so that its middle is on the grid. (`test_the_width_is_a_whole_number_of_grid_units`)
5. A line of the symbol reaches every pin, so that a wire that ends at the pin meets the drawing. (`test_the_ink_of_the_symbol_reaches_every_pin`)
6. The ink stays between pin "in" and pin "out", and above a pin on the bottom. (`test_the_ink_stays_between_pin_in_and_pin_out_and_above_a_bottom_pin`)
7. A pin on the bottom has a stub that runs from the bottom of the ink down to the pin, less than one unit long. When the sheet draws a stub to an earth mark, the description moves beside the symbol. When it draws a stub to the name of a return, the description moves under that name. (`test_a_pin_on_the_bottom_has_a_stub_from_the_ink_down_to_it`)

**Sizes, strokes and text**

8. Every size comes from `style.py`. No number in `symbols.py` is a length. The test doubles every size of the style and expects every place in the symbol to double. Then it halves them and expects every place to halve. The small contact before a cross-reference follows the rule too. (`test_every_size_of_a_symbol_comes_from_the_style`, `test_every_size_of_the_small_contact_before_a_reference_comes_from_the_style`)
9. A symbol draws in the `symbol` stroke. The dashed link between poles draws in the `link` stroke, and it is upright. The only text inside a symbol is a `mark`, such as the "M" of a motor. (`test_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke`)
10. No text is turned. (`test_no_text_of_a_symbol_is_turned`)

**Lines and poles**

11. The ink reaches the first line and the last line. (`test_the_ink_reaches_the_first_and_the_last_line`)
12. A symbol of poles, such as a contact, draws its drawing on one line again on each line. On two lines or more, one dashed link runs down through the middle of the poles. Fuses and terminals have no link. Each fuse opens alone, and each terminal is a part of its own. (`test_a_symbol_of_poles_repeats_its_pole_on_each_line_with_one_link`)
13. The poles of a symbol do not touch. One pole is less tall than the gap between two lines. (`test_the_poles_of_a_symbol_do_not_touch`)

**Text slots**

14. The tag stands over the ink, and the description stands under the ink and under the pin names. Both are centred on the width. A box has no description. A terminal has one slot, over it, for its marking. (`test_the_tag_stands_over_the_ink_and_the_description_under_it_both_centred`)
15. Each pin's name stands under its line, just outside its pin. A name on the left ends at its pin, and a name on the right starts at its pin. A box puts each name inside, on the line of its pin. A box also has a slot in the middle of each line, for a line whose two pins have one name. (`test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box`)
16. A pin's name keeps `Style.line_clear` from every other line of its symbol. (`test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol`)

## Where the set breaks a rule

The tests mark each of these as a strict expected failure. When you fix a symbol, its case passes, and pytest fails the run until you remove the mark.

- Rule 5: the thermocouple has no lead to pin "in" on any number of lines. Its ink starts at the junction dot, 4.5 pt right of the pin.
- Rule 5: the transformer on two lines or more has no lead to pin "out". Its second winding ends 8.8 pt left of the pin.
- Rule 13: one pole of a normally open limit switch is 16 pt tall, a prox is 20 pt tall and a temperature switch is 26 pt tall. The gap between two lines is 14.4 pt. On two lines or more, each pole runs into the next.

These are not tested:

- The sizes in `SymbolSizes` are in points, not in grid units. Only the width and the pins snap to the grid. A preset with another unit, such as IEC's 2.5 mm, would scale the pins and not the bodies.
- The small contact before a cross-reference (`ref_mark()`) is 6.5 pt wide. It has no pins, so it is off the grid.
