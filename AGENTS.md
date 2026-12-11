# ferrule

Control panel wiring as code, the companion to pyrung (also Sam's). Milestones 1 to 3 are built. Milestone 4 is built except strip catalog parts, and milestone 5 except `ferrule requirements`. Milestone 6 (rendering) is in progress.

## Read first

1. `docs/design.md`: the language, class model, strips, calculations, checks.
2. `docs/decisions.md`: what is decided now, grouped by topic. `docs/decisions-history.md` holds the numbered entries that code and docs cite. Don't relitigate a decision silently. A new or changed decision takes the next number in the history file and is then folded into its topic in decisions.md.
3. `examples/tumbler/`: a real 9-sheet package (PDF, local only) and its transcription (`tumbler.py`). This is the answer key.

## Principles

- **Reads like the drawing.** A sheet file passes the glance test. Detail lives one level down (declarations, lock), never missing.
- **Thirteen words.** `Sheet power wire as load sense feed`, pin verbs `.pin() .unused()`, and from pyrung `~ Or And comment`. Adding a word needs the rule in design.md §3 and an entry in decisions.md.
- **Never guess a connection.** Every pin connected somewhere, or an error whose message says how to fix it.
- **Library computes, agent judges.** Calculations return facts and Options; choosing parts is not library code.
- **Uniform over clever.** One way to do each thing.
- **Standards data from sources.** Ampacity, standard sizes, motor FLA, PLC limits are data files entered from current editions and spec sheets, never typed from memory.

## Implementation notes

- **Block mechanics.** `Sheet`, `power` and `wire` are context managers that push frames onto a context-local stack. `load()`/`sense()`/`feed()` attach to the innermost frame. Every element records its source order (sheet, block, row) for layout and numbering.
- **Empty bodies.** Python can't see a body's text. A `wire` frame knows it was empty if nothing (load, sense, feed, nested block) registered during it; then it must have been bound with `as` and the point used by a `power()`, a `ret=` or a `.pin()` somewhere, checked at the end of the build.
- **`as`.** `__enter__` returns a Point (or a tuple of Points for multi-line wires). Names stay bound after the block, which is what makes named points work.
- **Device syntax.** `~dev` → `__invert__` returns its NC contact part (error if none). `dev("13")` → `__call__` labels the wire leaving that part. `dev.aux[2]` indexes contacts. `.pin()` resolves pin functions, labels, ranges and part names from the device definition; an unknown name is a finding that lists the device's pins.
- **Two passes.** Building the file only records. `ferrule.build(project)` then collects every connection as plain data (`connect.py`), resolves points, bonds, wires and numbers from the complete set (`resolve.py`), and runs each check in the registry (`checks/`), producing the built project (plain data) that every output reads. No result may depend on the order of rows, sheets or declarations, except derived numbers, new terminal picks, the device that each wire of a chain starts at until the lock holds the chain (decisions-history #112, #177), the sheet of a block that no `show=` lists (#130, #134), the page that a row lands on (#156), the page of the figure of a block's group that no `show=` lists, the place of each figure on its page and the row that a terminal's zone cites (#158), and the line a finding points at. Keep the recording layer free of electrical logic. `tests/test_layers.py` checks that no recording module imports code that resolves or checks.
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
5. **Calculations and requirements.** Design §7, with standards tables as data files; `ferrule requirements`.
6. **Rendering.** The package in the order of design §5, "Milestone 6 plan": ANSI symbol set, rows and feeders, cross-references, device blocks, title blocks, then the cover, BOM and lists. Compare visually with the PDF.
7. **Exports.** pyrung TagMap / I/O list, WireViz YAML, uniwire 2.0 JSON.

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
