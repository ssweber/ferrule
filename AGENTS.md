# ferrule

Control panel wiring as code, the companion to pyrung (also Sam's). Milestones 1 to 3 are built. Milestone 4 is built except strip catalog parts, and milestone 5 except the rules that design.md §7 lists as not built. Milestone 6 (rendering) is in progress. Milestone 7 is the symbol library, and milestone 8 the I/O names, read from the CLICK nickname file.

## Read first

1. `docs/design.md`: the language, class model, strips, calculations, checks.
2. `docs/decisions.md`: what is decided now, grouped by topic. `docs/decisions-history.md` holds the numbered entries that code and docs cite. Don't relitigate a decision silently. A new or changed decision takes the next number in the history file and is then folded into its topic in decisions.md.
3. `examples/tumbler/`: a real 9-sheet package (PDF, local only) and its transcription (`tumbler.py`). This is the answer key.

## Principles

- **Reads like the drawing.** A sheet file passes the glance test. Detail lives one level down (declarations, lock), never missing.
- **Fourteen words.** `Sheet power wire as load sense feed`, pin verbs `.pin() .spare()`, the device verb `.mount()`, and from pyrung `~ Or And comment`. Adding a word needs the rule in design.md §3, and a numbered entry in decisions-history.md that is folded into decisions.md.
- **Never guess a connection.** Every pin connected somewhere, or an error whose message says how to fix it.
- **Library computes, agent judges.** Calculations return facts and Options; choosing parts is not library code.
- **Uniform over clever.** One way to do each thing.
- **Compose shallow.** A type composes small primitives and takes no keyword argument for each variant. The depth is 1 or 2 and never over 3. (#251).
- **Standards data from sources.** Ampacity, standard sizes and motor FLA are data files entered from current editions, never typed from memory. A part's ratings, such as a PLC's limits, are on its part class, entered from the maker's spec sheet with the page cited.

## Implementation notes

- **Block mechanics.** `Sheet`, `power` and `wire` are context managers that push frames onto a context-local stack. `load()`/`sense()`/`feed()` attach to the innermost frame. Every element records its source order (sheet, block, row) for layout and numbering.
- **Empty bodies.** Python can't see a body's text. A `wire` frame knows it was empty if nothing (load, sense, feed, nested block) registered during it; then it must have been bound with `as` and the point used by a `power()`, a `ret=` or a `.pin()` somewhere, checked at the end of the build.
- **`as`.** `__enter__` returns a Point (or a tuple of Points for multi-line wires). Names stay bound after the block, which is what makes named points work.
- **Device syntax.** `~dev` → `__invert__` returns its NC contact part (error if none). `dev("13")` → `__call__` labels the wire leaving that part. `dev.aux[2]` indexes contacts. `.pin()` resolves pin functions, labels, ranges and part names from the device definition; an unknown name is a finding that lists the device's pins.
- **Two passes.** Building the file only records. `ferrule.build(project)` then collects every connection as plain data (`connect.py`), resolves points, bonds, wires and numbers from the complete set (`resolve.py`), and runs each check in the registry (`checks/`; a check in `ADVICE` runs only when the build has no error), producing the built project (plain data) that every output reads. Keep the recording layer free of electrical logic. `tests/test_layers.py` checks that no recording module imports code that resolves or checks. The order of rows, sheets and declarations never changes which pins share a point, or which findings the build reports (decisions-history #201). The build sorts devices, strips and cables by tag and rails by name. So the place where one of them is declared changes no choice among equal answers. Two devices with one tag keep the order of their declarations, and `duplicate-tag` reports them. A device with no tag of its own sorts after the device that lends it the tag. Two such devices sort by the first pin of the lender that each one meets, then by type, then by the face of the lender that each one is on (#220). The order changes only these:
  - A choice among equal answers, until the lock holds it: the derived numbers, the new terminal picks, and the device that each wire of a chain starts at (#112, #177).
  - Where a thing is drawn: the number of a sheet without `number=` (#131), the sheet of a block that no `show=` lists (#130, #134), the page that a row lands on (#156), the page of the figure of a block's group that no `show=` lists, the place of each figure on its page, the row that a terminal's zone cites (#158), which row draws a wire into a shared pin of a block device, which wire owns a line that several runs share (the shortest, #189), and the rows that join a span (#190). So the `sheet-number` finding, and the findings that `package()` reports on a page, can change with the order too.
  - Where a finding points: its line (#75), and the order of the names that its message lists.
  - The comment that a channel's Name falls back to in the I/O list: the first `comment()` among the rows that name the channel (#211).
  - Whether a `.mount()` call is `mount-late`: add to a device before a row, `.pin()` or `.spare()` uses it (#219).
- **Pages come from the grid.** Every ladder sheet that ferrule writes is drawn from a grid of cells, in `src/ferrule/grid/` (decisions-history #189). `docs/grid.md` says how. The cells say what joins, and `grid.nets.check` compares them with the build's wires.
- **Drawing rules.** A page goes through these steps in order: compose, cut, layers, place, draw (`docs/grid.md`, "The steps"). Compose reads the build and knows nothing of pages. The cut decides where pages end. Layers, place and draw turn cells into text and geometry and add no meaning.
  - Only `ferrule.flow` knows which way the lines of a page run (#240). The code of the layout counts along the lines and across them, and the `Flow` returns x and y. Never compare the flow with `LEVEL` or `UPRIGHT` there. A rule about text that differs between the two pages goes in the table `ferrule.labels.LABELS`. The function of a symbol draws ink and pins, and places no text (#241).
  - A step never decides what only a later step knows. Compose never guesses where a page ends.
  - After the cut, a step may close or split what the cut crosses, through `split()` in `grid/cut.py`, and add arrows and references. It never adds or removes a line.
  - Never infer from geometry what the build knows. Which wire a line carries, or which row feeds a pin, comes from the build's wires.
  - Every wire of the build is drawn whole on some page of its sheet, once, with no false line. The checks read the grid and run on the composed drawings, not only on Tumbler. `package()` runs the check of the nets on the final pages too, and a sheet with a fault gets one `page-mismatch` warning. A wire that design §5 lists as not drawn yet is a `wire-not-drawn` info (#259).
  - Fix a drawing fault with a rule and a test over the composed drawings, never with a case for one sheet.
  - A text belongs to one symbol and stands by it.
- **Findings, not exceptions.** Every mistake, grammar included, becomes a finding with `file:line` and a fix; only Python errors stop a run.
- **Parse once, at the edge.** Each input becomes a typed object, or a finding, where the recorder takes it in. Code past that point trusts the type and never checks the value again. Parsing goes all the way to the type that a calculation reads. `None` means only "not stated". A stated value that a calculation can't use is an `Unusable` with the reason, and each caller handles it with `match` and `assert_never` (#124).
- **No runtime dependencies in the core.** Rendering and exports can have optional extras.
- **Split a file when part of it can stand alone as a module with one job.** `chain.py` is one step of the resolve pass, in a file of its own. A long file alone is not a reason to split.
- **Sample a cross product in `make test`.** When a test runs on hundreds of combinations of several lists of cases, `make test` runs it on a fixed sample of the combinations. The sample has each value of a long list, such as a list of drawings, at least once. It has every pair of values of two short lists. The other combinations run under the `hypothesis` marker (`make test-hypothesis`). Build the cases with `cross()` in `tests/crossed.py`, or pick the sample with `covering()` there.

## Milestones

1. **Model + recorder.** Primitives (design §5) and the block grammar. `examples/tumbler/tumbler.py` imports and records without errors.
2. **Points and wire list.** Resolve circuit points, apply inline and locked numbers, number the rest, write `ferrule.lock`. Output a from-to wire list for Tumbler and compare with the PDF.
3. **Checks.** The table in design §9, with fix-it messages. Each mistake in `examples/tumbler/README.md`'s table becomes a small test that reproduces it and expects the check to fire.
4. **Locations, terminals, cables.** Record strips and `feed()` (design §3). Choose which terminal a row lands on. The build never picks a cable core, because a row names it (#101). Sizes, parts and jumpers are in design §6.
5. **Calculations and requirements.** Design §7, with standards tables as data files. `ferrule check` notes what each part with no rating needs (#250).
6. **Rendering.** The package in the order of design §5, "Milestone 6 plan": ANSI symbol set, rows and feeders, cross-references, device blocks, title blocks, then the cover, BOM and lists. Compare visually with the PDF.
7. **Symbol library.** Batch 0 starts with the parts migration. Part classes with their ratings are built (#209, #210). Standard markings, relay + base and sensor shapes come next (design §5, "The order of the work"). Batch 0 also makes a type easy to write: `poles="NO NO NO NC"` and `contacts="NO NC"` in physical order, a side-aux socket, front blocks that stack, one generic aux block, a stable API for a custom symbol, and a page on writing your own type. Then the kinds that the reference drawings use most, from the survey of 16 packages (#194).
8. **I/O names.** Read the CLICK nickname file, which pyrung reads and writes too, and join it to the I/O list (#211). There is no TagMap export. More CLICK work is tabled (#258). WireViz YAML and uniwire JSON are dropped for now (#194).

Work in small vertical steps against Tumbler. Each milestone ends with tests that compare derived output to what the PDF shows.

## Commands

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest` on 6 workers; `PYTEST_WORKERS=0` runs one process). CI runs `make test` too.
- **Lint**: `make lint` (`ruff check --fix`, `ruff format`, `ty check`). It edits files; CI runs `uv run python devtools/lint.py --check`.
- **Build**: `make build`

## PDFs stay out of git

The repo is public. Reference drawings such as `examples/tumbler/Tumbler_Electrical_Package.pdf` live in the working tree only; `.gitignore` excludes `*.pdf`. Never force-add one. A test that needs the PDF skips when it is missing, so CI passes without it.

## Open questions

See design.md §12. Ask Sam rather than guess on shop practice (terminals, jumpers, colours, numbering).

Open faults and decided work that is not built are GitHub issues. The docs keep the rulings, the limits and the open questions. A pull request closes its issue with "Closes #N".
