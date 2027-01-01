# ferrule

Control panel wiring as code, the companion to pyrung (also Sam's).

## Read first

1. `examples/pump/` is a small panel. `examples/tumbler/` is a real 9-sheet package (PDF, local only) and its transcription, `tumbler.py`. Tumbler is the answer key: code changes to fit it.
2. The GitHub issues hold what is to come: open faults, decided work that is not built, and open questions. Read the issue of your job with `gh issue view`.
3. `docs/decisions.md` holds Sam's rulings that the code can't explain. Never change one silently. Ask Sam, and change the line there in the same pull request.

The docstring of a module says what the module does. `docs/grid.md` explains how a page is drawn, and `docs/symbols.md` how to write a symbol. `docs/AGENTS.md` is the style guide of the user docs, which start at `docs/index.md`.

## Principles

- **Reads like the drawing.** A sheet file passes the glance test. Detail lives one level down (declarations, lock), never missing.
- **Sixteen words.** `Sheet power wire chain as load sense feed`, pin verbs `.pin() .spare()`, the device verb `.mount()`, `.no .nc` on a contact, and from pyrung `Or And comment`. A new word needs the rule in `docs/decisions.md`, "Language", and Sam's agreement.
- **Never guess a connection.** Every pin connected somewhere, or an error whose message says how to fix it.
- **Library computes, agent judges.** Calculations return facts; choosing parts is not library code.
- **Uniform over clever.** One way to do each thing.
- **Compose shallow.** A type composes small primitives and takes no keyword argument for each variant. The depth is 1 or 2 and never over 3.
- **Standards data from sources.** Ampacity, standard sizes and motor FLA are data files entered from current editions, never typed from memory. A part's ratings, such as a PLC's limits, are on its part class, entered from the maker's spec sheet with the page cited.

## Rules for the code

- **Two passes.** Building the file only records. `ferrule.build(project)` then resolves and checks it. Keep the recording layer free of electrical logic. `tests/test_layers.py` checks that no recording module imports code that resolves or checks.
- **The order of the file decides nothing electrical.** The order of rows, sheets and declarations never changes which pins share a point, or which findings the build reports. The docstring of `src/ferrule/build.py` lists the few things that the order may change.
- **Findings, not exceptions.** Every mistake, grammar included, becomes a finding with `file:line` and a fix; only Python errors stop a run.
- **Parse once, at the edge.** Each input becomes a typed object, or a finding, where the recorder takes it in. Code past that point trusts the type and never checks the value again. Parsing goes all the way to the type that a calculation reads. `None` means only "not stated". A stated value that a calculation can't use is an `Unusable` with the reason, and each caller handles it with `match` and `assert_never`.
- **No runtime dependencies in the core.** Rendering and exports can have optional extras.
- **Split a file when part of it can stand alone as a module with one job.** `terminals.py` is one step of the resolve pass, in a file of its own. A long file alone is not a reason to split.
- **Work in small vertical steps against Tumbler.** Tests compare derived output to what the PDF shows, except in the places that `examples/tumbler/README.md` lists: mistakes in the PDF, and places where the control box of the machine is wired in another way.
- **Sample a cross product in `make test`.** When a test runs on hundreds of combinations of several lists of cases, `make test` runs it on a fixed sample of the combinations. The sample has each value of a long list, such as a list of drawings, at least once. It has every pair of values of two short lists. The other combinations run under the `hypothesis` marker (`make test-hypothesis`). Build the cases with `cross()` in `tests/crossed.py`, or pick the sample with `covering()` there.

## Rules for the drawing

A page goes through these steps in order: compose, cut, layers, place, draw (`docs/grid.md`, "The steps"). Compose reads the build and knows nothing of pages. The cut decides where pages end. Layers, place and draw turn cells into text and geometry and add no meaning.

- Only `ferrule.flow` knows which way the lines of a page run. The code of the layout counts along the lines and across them, and the `Flow` returns x and y. Never compare the flow with `LEVEL` or `UPRIGHT` there. A rule about text that differs between the two pages goes in the table `ferrule.labels.LABELS`.
- The function of a symbol draws ink and pins, and places no text.
- A step never decides what only a later step knows. Compose never guesses where a page ends.
- After the cut, a step may close or split what the cut crosses, through `split()` in `grid/cut.py`, and add arrows and references. It never adds or removes a line.
- Never infer from geometry what the build knows. Which wire a line carries, or which row feeds a pin, comes from the build's wires.
- Every wire of the build is drawn whole on some page of its sheet, once, with no false line. `grid.nets.check` compares the cells with the build's wires, on the composed drawings of the tests and on the final pages. A sheet with a fault gets one `page-mismatch` warning. A wire that ferrule can't draw yet is a `wire-not-drawn` info.
- Fix a drawing fault with a rule and a test over the composed drawings, never with a case for one sheet.
- A text belongs to one symbol and stands by it.

## Docs, issues and spelling

- Change the docs only when what a user writes changes, or when a ruling in `docs/decisions.md` does. What the code does goes in its docstring. Plans and open questions go in an issue.
- Give the reason for a line of code in words, beside it.
- A pull request closes its issue with "Closes #N".
- Use American spelling everywhere: color, gray, center, labeled. A text quoted from a maker stays as it is printed.
- Ask Sam rather than guess on shop practice (terminals, jumpers, colors, numbering).

## Commands

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest` on 6 workers; `PYTEST_WORKERS=0` runs one process). CI runs `make test` too.
- **Lint**: `make lint` (`ruff check --fix`, `ruff format`, `ty check`). It edits files; CI runs `uv run python devtools/lint.py --check`.
- **Build**: `make build`
- **Docs site**: `make docs-check` builds it in `site/` and checks its pages and links. `make docs-serve` shows it in a browser. The nav of `mkdocs.yml` lists the pages.

## PDFs stay out of git

The repo is public. Reference drawings such as `examples/tumbler/Tumbler_Electrical_Package.pdf` live in the working tree only; `.gitignore` excludes `*.pdf`. Never force-add one. A test that needs the PDF skips when it is missing, so CI passes without it.
