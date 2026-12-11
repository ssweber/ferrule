# Symbols

```python
from dataclasses import replace

from ferrule import symbols
from ferrule.style import STYLE

coil = symbols.symbol("coil", lines=2)
upright = symbols.symbol("coil", lines=2, upright=True)
refs = coil.slot("refs")
iec = symbols.symbol("coil", lines=2, style=replace(STYLE, symbol_set="iec"))
```

Each symbol of a set is a function in `src/ferrule/symbols.py` that returns the symbol in its own coordinates (decisions #139). `SYMBOLS[set][name]` holds the entry of each symbol. There are two sets, "ansi" and "iec", and `Style.symbol_set` names the set that a style draws with. The default is "ansi", which the `us` preset of `PRESETS` keeps. The `iec` preset sets "iec" (decisions #183). The set and the direction of a path are two settings: each set draws on a level path and on an upright one. `symbol()` returns the symbol on a level path. Its slots stand where its `texts` argument says, and the default is `Texts()`. Only the grid passes `Style.texts`, so the layout draws the same pages for every value (decisions #183). With `upright=True`, it returns the same symbol turned to stand on an upright path. The layout and the ladder find the tag, the references and the stubs of a symbol through its named slots. `boxed()` says whether the set of a style draws a symbol as a box. Every set lists the symbol `box`. When a device type writes a `symbol=` that the sets do not list, the build warns about the name (`symbol-unknown`) and gives the part the symbol `box` (`BuiltPart.symbol`, decisions #182). So every symbol that a sheet draws is an entry of the set. A type can also write `symbol="box"` itself, and gets no warning.

This page lists the rules that every symbol follows. Each rule names the test in `tests/test_symbols.py` that checks it. The tests draw every symbol of each set on one to four lines, in its normally open form and, when it has one, its normally closed form. `make test` draws a fixed sample of these variants, and `make test-hypothesis` draws the rest. The sample draws each symbol of each set, in each of its forms, at least once. It draws each set on each number of lines.

## See the whole set

```bash
make specimen
make specimen SPECIMEN_ARGS="--ref main"
```

The first command writes `dist/specimen/symbols.svg`. The page draws each symbol on one to four lines, in each of its forms, and once more with each stub that it has, with a grid of 0.1 inch behind it. Each row draws these on a level path first, and then on an upright path. A red dot marks each pin. A blue cross marks the anchor of each text slot, and the slot's text names it: `TAG`, `description`, `refs`, `strip`, `screw`, `RAIL`, or a pin and its line, such as `in0`. A slot that stacks under another slot stands under one line of it. Git ignores `dist/`.

The second command also draws the set with the code of `main`, and it writes `dist/specimen/compare.html`. For each drawing that differs, the page shows three pictures: the drawing at `main`, the drawing in your tree, and both on top of each other. The drawing at `main` is red and yours is green. The overlay draws the grid, the anchor crosses and the caption once, from your tree. You can pass any commit that git knows. The script draws with the code in `src/ferrule` at that commit. If that code lacks a function that the script calls, the script prints the commit's error and writes no compare page.

## The rules

The rules give lengths in grid units. One unit is 0.1 inch, `Style.grid` (decisions #176). Two lines of one part are 2 units apart, `Style.line_gap`. `SymbolSizes` gives the size of each body in grid units too. `Style.sizes` returns them in points, for the unit of the style. The ink of a symbol includes each text that it draws, such as the "M" of a motor, measured as its box in the drawing's font.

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

14. The tag stands over the ink. The description stands under the ink and under the pin names, and the references stand under the description. All three are centred on the width. A box and a terminal print no description on a sheet. Their description and their references stand under the ink. (`test_the_tag_stands_over_the_ink_and_the_description_and_references_under_it_all_centred`)
15. A terminal prints its strip and its screw as one marking over it, such as `TB4-1`. Its tag stands over the marking. (`test_a_terminal_prints_its_strip_and_its_screw_as_one_marking_over_it`) With `Style.texts.terminals` set to `"split"`, the strip stands over the terminal and the screw under it, and the references start under the screw. (`test_a_split_terminal_prints_its_strip_over_it_and_its_screw_under_it`)
16. Each pin's name stands under its line, just outside its pin. A name on the left ends at its pin, and a name on the right starts at its pin. A box puts each name inside, on the line of its pin. A box also has a slot in the middle of each line, for a line whose two pins have one name. (`test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box`)
17. A pin's name keeps `Style.line_clear` from every other line of its symbol. (`test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol`)

**Sets and paths**

18. Every set lists the same symbols. (`test_every_set_lists_the_same_symbols`)
19. The style picks the set. `symbol()`, `boxed()`, the layout and the ladder each draw from the set that `Style.symbol_set` names. The tests also list a third set, for the tests only. It draws each symbol that ANSI draws as a box as a coil, and each other symbol as a box. (`test_the_style_picks_the_set_that_draws_each_symbol`, and `test_the_style_picks_the_set_that_says_which_parts_print_as_a_box` in `tests/test_ladder.py`)
20. The sets can't be changed after import. So a symbol that `symbol()` drew and cached always matches its entry. (`test_the_sets_are_read_only_so_a_drawn_symbol_matches_its_entry`)
21. A symbol of either set has the same pins and the same slot names on both paths. Every symbol has the slots `tag`, `description`, `refs` and `pin`. (`test_every_symbol_of_every_set_has_the_same_pins_and_slots_on_both_paths`)
22. The upright symbol is the level symbol with x and y swapped. One function turns every symbol, so no symbol is drawn twice by hand. A pin on the left goes to the top, a pin on the right goes to the bottom, and a pin on the bottom goes to the right. (`test_an_upright_symbol_is_the_level_symbol_with_x_and_y_swapped`)
23. Upright, the tag, the description and the references stack left of the ink, in that order. Each ends `Style.label_gap` left of the ink. A terminal's stack starts under a text that the terminal prints on its left. (`test_upright_the_tag_the_description_and_the_references_stack_left_of_the_ink`) When the pin names stand on the left too, each slot of the stack names the pin slots in `Slot.clear`. `Symbol.cleared()` takes the boxes of the pin names that a sheet prints, and returns the symbol with the stack ending `Style.label_gap` left of the leftmost of them. (`test_upright_the_stack_stands_clear_of_the_pin_names_on_its_side`)
24. Upright, each pin's name stands beside its line, by its pin. `Style.texts.upright_pins` sets the side: `"left"`, the default, or `"right"`. A name inside a box stands right of its line with either value. (`test_upright_each_pin_name_stands_beside_its_line_by_its_pin`)
25. Upright, a terminal prints its strip and its screw as one text beside it, such as `TB4-1`, on the side of the pin names. (`test_upright_a_terminal_prints_one_text_on_the_side_of_the_pin_names`) With `Style.texts.terminals` set to `"split"`, the strip stands on the left and the screw on the right. (`test_upright_a_split_terminal_has_its_strip_left_and_its_screw_right`)
26. Upright, the name of a return stands right of the end of its stub. (`test_upright_the_name_of_a_return_stands_right_of_the_end_of_its_stub`)
27. A slot that stacks under another slot moves down one line for each line that the slot above prints. (`test_the_references_follow_the_lines_of_the_slots_above_them`)
28. When every slot prints a text of a usual length, no two texts overlap, on either path. The middle of a line of a box counts in place of the names of its two pins. (`test_no_two_slots_of_a_symbol_overlap_when_each_prints`)

## Stubs and names

These rules hold for what the grid of `ferrule.grid` reads from a symbol. Today's sheets do not read it yet.

29. `Stub.pin` is the slot for the names of the pins that a stub draws. `Stub.mark` is the slot for the name of the rail beside an earth mark, and a return stub has none. On a level path, both slots are where today's sheets print those texts. (`test_a_stub_has_a_slot_for_the_names_of_its_pins_and_an_earth_stub_one_beside_its_mark`, and `test_the_slots_of_a_stub_are_where_the_layout_of_today_prints` in `tests/test_place.py`)
30. `stubs()` returns the stubs that a symbol has a pin for. The grid hangs an earth stub or a return stub only under a symbol that has the pin. (`test_stubs_names_the_stubs_that_a_symbol_has_a_pin_for`)
31. The sizes of the earth mark are counts of grid units, in `SymbolSizes`. `Style.earth_extent` returns how far the mark reaches past the end of its stub and to each side. The symbols, the layout and the figures all read the size from there. (`test_the_earth_mark_has_its_size_in_grid_units`)
32. A name has no symbol in a set. `name_mark()` returns what stands at a name: the slots `rail` and `refs` for its text, clear of each line that leaves the name, and pin "in" at the end of each line. (`test_the_text_of_a_name_stands_clear_of_its_lines_and_its_mark`)
33. The arrow of a line that goes on to another sheet lies along the line and points right or down, the way the current runs. (`test_an_arrow_at_a_name_points_right_or_down`)
34. A name of several lines that stand side by side has a bracket between the lines and the text. (`test_a_name_of_three_lines_side_by_side_has_a_bracket`)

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
| `overload` | A box with a step in the line through it | `relais_mono` |
| `terminal` | A circle | `borne_2`. OpenECraft's terminals of strip X2 |
| `coil`, `relay_coil` | A box | `bobine3`. OpenECraft's coil K1 |
| `transformer` | Two rings that overlap | `transfo_mono` |

The IEC set draws these symbols with the drawing of the ANSI set:

- `fuse`, `lamp`, `motor`, `valve`, `horn` and `thermocouple`. The ANSI drawing already has the IEC form: a box on the line for a fuse (`pojistka1p`), a circle with a cross for a lamp (`lampe2`), a circle with an M for a motor (`moteur_tri`), a box with a diagonal for a solenoid (`electrovanne`), a body and a flare for a horn (`avertisseur`), and two leads from a junction for a thermocouple (`thermocouple`).
- `box`, and each name drawn as one, such as `plc_input`. IEC draws a module as a box too.
- `speed_switch` and `overload_contact` are the IEC contact, with no mark. IEC has a mark for each of them. QElectroTech draws them as `con_centrifuge_no` and `act_thermique_nf_esclave`. The ANSI set draws both as a plain contact, so the IEC set does too.

The small contact before a cross-reference (`ref_mark()`) draws the ANSI contact in both sets.

### Where IEC needs another proportion

- A pole of an IEC contact is about half as tall as an ANSI one. Its blade stands 6 pt off the line on one side. The plates of an ANSI contact reach 6 pt to each side.
- An IEC coil is a box 12 pt along the line. An ANSI coil is a ring 21 pt across. Across the line, both are as tall.
- An IEC transformer is two rings 14 pt across. The rings keep their size on any number of lines, and the transformer is 4 grid units wide, as the ANSI one is. On two lines or more, the lead from each line bends to meet its ring. The windings of the ANSI transformer reach every line.
- The diamond of an IEC proximity switch reaches 3 pt to each side. The ANSI diamond reaches 10 pt. The IEC diamond hangs under the contact, and its pin "return" is where the ANSI one is.
- The mark θ of an IEC temperature switch stands over the fixed lead of the contact. The ANSI zigzag hangs under the contact, and under an IEC contact it would make the pole too tall for the gap between two lines. The fixed lead is long enough to hold the mark, so the IEC switch is 6 grid units wide. The ANSI one is 4.
- The width table has no width for θ, because Adobe's metrics for Helvetica do not list it. The layout counts θ as one em, 10 pt, and the switch leaves room for that.

## Where the set breaks a rule

The tests mark each of these as a strict expected failure. When you fix a symbol, its case passes, and pytest fails the run until you remove the mark.

- Rule 5: the thermocouple has no lead to pin "in" on any number of lines, in both sets. Its ink starts at the junction dot, 4.5 pt right of the pin.
- Rule 5: the ANSI transformer on two lines or more has no lead to pin "out". Its second winding ends 8.8 pt left of the pin.
- Rule 13: in the ANSI set, one pole of a normally open limit switch is 16 pt tall, a prox is 20 pt tall and a temperature switch is 26 pt tall. The gap between two lines is 14.4 pt. On two lines or more, each pole runs into the next.

This is not tested:

- The small contact before a cross-reference (`ref_mark()`) is 6.5 pt wide. It has no pins, so it is off the grid.
