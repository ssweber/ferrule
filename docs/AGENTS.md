# ferrule documentation: style guide

This guide is for the user pages: `index.md`, everything in `getting-started/`, and the cheat sheet. The cheat sheet is `src/ferrule/cheatsheet.md`, so that it ships with the version that it describes. `cheatsheet.md` in this folder includes it. The other files in this folder are for people who work on ferrule.

## The reader

One person: someone who wires control panels, knows a little Python, and has never seen ferrule. They know what a seal-in contact is, so don't explain it. They don't know what `ret=` is, so do.

## The pitch

You write what connects, and the file reads like the schematic. ferrule draws the pages, numbers the wires, writes the lists, and reports what you left out. It never guesses a connection.

Don't present an example as a design to build from. Say so once on a page that links to the examples.

## Tone and style

- **Direct.** Say what it does. No "powerful" or "elegant".
- **Code first.** Show a drawing file that builds, then one short paragraph on how to read it.
- **Show what the build makes.** Where a page has rows, show the drawing of them.
- **A real panel, not a tour of the API.** The quickstart is a motor starter, not "Step 1: Declare devices".
- **One concept per section.** Short paragraphs. Use a list only when the items are a list.
- **One way to write each thing.** The next section lists them.
- **Explain a thing once.** Link to it from the other pages.
- **Only what works today.** No plans and no history.
- **No list of findings.** A finding explains itself where the mistake is. The quickstart shows one, because reading one is part of using ferrule. If a finding needs a paragraph in the docs, fix its message.
- **Keep a line only if the reader would write something different after reading it,** and couldn't find it out by running `ferrule check`. A review asks "what can go?" as well as "is it right?".

Use American spelling: color, gray, center, labeled.

## One way to write each thing

- Name a Python variable for what the device does, `pump_starter`. The string is the tag on the drawing, `"M1"`.
- Give the project the name `drawing`: `drawing = Project("Pump")`. A test imports it.
- Name devices and locations in snake_case, as PEP 8 does: `pump_starter`, `panel`, `plc`. Rails and points keep the names that the drawing prints: `L1`, `N`, `PE`, `DC_24V`.
- Put the return on the block: `with power(DC_24V, ret=DC_0V):`. Write `.pin(Return, ...)` only for a return that goes somewhere else.
- Write the bare device name in a row. Add the part's name only when the row needs another part: `pump_starter.aux`. For a contact with both sides, add `.no` or `.nc`: `guard.no`.
- List the contacts of a device as words: `aux="NO NC"`. Write two changeover contacts as `DPDT`, not as `SPDT SPDT`.
- Connect several pins with one dict: `.pin({...})`.
- Declare incoming power with `Rail.supply(...)` and its `volts=`, with all the lines of one supply in one call. Declare earth with `Rail.earth(...)`.
- Put `chain()` last in the header of its block: `with power(DC_24V, ret=DC_0V), wire(jam.no), chain():`. Write it as a block of its own only below a `wire()` that has other rows too.
- Name a terminal `TB1[5]`, a bank `TB1.P`, a bank from terminal 2 on `TB1["2.."]`, or a run `TB1["5..7"]`.
- Only nine keys of `ferrule.toml` are for users: `style`, `sheet_size`, `sheet_layout`, `circuits`, `border`, `wire_numbers`, `comments`, `draw_spares` and the table `wire_colors`.

## The site

The nav of `mkdocs.yml` lists the pages of the docs site, and no other file of this folder goes on it. A page works on GitHub too, so write its links as links to files. On the site, a link to a file that is not a page leads to that file on GitHub. Scripts write the API reference from the docstrings. Run `make docs-check` after a change to a page.

## The device pages

`docs/gen_devices.py` writes a page for each group of device types, from the entries in `docs/devices.toml` and from ferrule itself. A new device type needs an entry there, and so do a new part and a new option of a type: `tests/test_gen_devices.py` fails without it. Write only what a thing is. The script adds the pins, the names of the parts and the symbols. Its docstring explains the keys of an entry.

`docs/gen_symbols.py` writes the page with every symbol. It takes the symbols, and the device types that draw each one, from the drawings of the device pages. A symbol that none of them has needs a drawing and a few words in `docs/symbols.toml`, and the script stops without them.

## Examples and pictures

`tests/test_docs.py` runs every Python block and checks every picture and every link to a file. The Python blocks of a page are one drawing file, in order. A block marked `py` is not part of that file, because it needs a package that the tests don't have. It has a test of its own, with a stand-in for the package. In the quickstart, the second block replaces a line of the first.

A picture is a page that `ferrule lock` wrote, cropped to the corner that has the rows. So no picture says DRAFT. Never edit one by hand. After a change to the drawing, write them again with `PYTHONPATH=devtools uv run python tests/test_docs.py`.

`tests/test_cheatsheet.py` checks the cheat sheet. It builds each example, and it checks each piece of code in a table or a sentence. When you add a piece, add its check there. The links of the cheat sheet are full addresses, because the installed file has no pages beside it.
