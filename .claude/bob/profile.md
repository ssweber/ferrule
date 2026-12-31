# BOB profile: ferrule

Repo-specific rules for the `bob` plugin's skill. The plugin's own rules (merge on green, the
release is the user's, PR text) apply as written. This file adds ferrule's.

## Paths

- Main checkout `C:/Users/Sam/Documents/GitHub/ferrule`, branch `main`. No merge queue: this
  repo has no `[queue]` section in `config.toml`. Each READY branch becomes its own pull
  request.
- Worktrees: `R worktree new <name> --branch <type>/<name>` (`feat/`, `fix/`, `chore/`,
  `refactor/`, `docs/`), which makes `../ferrule-wt/<name>` from `origin/main`.
- `<jobs>` is `../ferrule-wt/.bob/jobs`: one folder per job (`BRIEF.md`, `HANDOFF.md`,
  `REVIEW.md`, `PR.md`). The live ledger is `<jobs>/catalog/QUEUE.md`. Sam's rulings are in
  `SAM.md` beside it.
- The GitHub issues are the plan of record. Arc docs live under `<jobs>/<arc>/ARC.md`, outside
  the repo. When an arc closes, open an issue for each question that it leaves.

## Correctness contract (put in every builder and reviewer brief)

- `AGENTS.md` and `docs/decisions.md` are the contract. Read them before writing code. If the
  code needs a ruling to change, the builder stops and says so in its hand-back. Once Sam
  agrees, the branch changes the line in `docs/decisions.md`. Nobody changes a ruling silently.
- The vocabulary is fifteen words. A new word in the language needs the rule in
  `docs/decisions.md`, "Language", and Sam's agreement.
- `examples/tumbler/tumbler.py` is the answer key. Code changes to fit it, not the other way
  round. A change to that file needs a reason in the hand-back.
- Building a file only records. `ferrule.build()` resolves, numbers and checks. Keep the
  recording layer free of electrical logic.
- Every mistake in a drawing file becomes a finding with `file:line` and a fix. Only Python
  errors stop a run.
- The core has no runtime dependencies.
- Standards data (ampacity, sizes, motor FLA) comes from a current edition, entered as a data
  file with its source. A part's ratings, such as a PLC's limits, go on its part class, from
  the maker's spec sheet, with the page cited in a comment. Never type either from memory.
- Terminal labels live in the device types, with their source cited. A label that no drawing
  or datasheet confirms is marked as unconfirmed.

## Private material (put in every brief)

- The repo is public. Never commit a PDF, and never force-add one. `.gitignore` excludes
  `*.pdf`.
- Reference drawings such as `examples/tumbler/Tumbler_Electrical_Package.pdf` stay in Sam's
  working tree. A test that needs one skips when it is missing.
- Never copy renders of a reference drawing into the repo or send them anywhere. The Tumbler
  title block holds a company address and an email.
- Sam's local reference files are in `<jobs>/refs-local` and `<jobs>/oracles-local`. Some belong to
  Sam's clients. Never commit one, and put nothing derived from a client's file into the repo
  without Sam's word.
- Files on Sam's Desktop are Sam's or Sam's clients'. Agents do not open them, and nothing
  derived from them goes into the repo without Sam's word.
- Nothing from Sam's own PLC programs goes into the repo.

## Gate

- **CI runs the full test suite, on the pull request** (Sam, 2026-12-22).
- The local gate is `devtools/lint.py --check` and the tests of the code that the branch changes.
  Where the skill says to run the local gate or the full gate, run these two. A branch is READY
  for its pull request once both of these hold on its last commit:
  - the review has no open BLOCKING finding;
  - the local gate passes, run after the last rebase.
- CI runs `devtools/lint.py --check` and `make test` on Linux for Python 3.11 and 3.14, summed up
  by the `ci` check, which `main` requires. A pull request merges only when CI is green on the
  reviewed commit.
- A pull request can merge while it is behind `main` (Sam, 2026-12-31: "I don't want to stifle
  help"). CI runs on `main` after each merge. So:
  - BOB doesn't rebase an open branch after each merge. BOB rebases it when it has a conflict, or
    when the merged change touches a source file of the branch. Compare
    `git diff --name-only origin/main...<branch>` with the files of the merged pull request. After
    a rebase, the local gate and CI run again.
  - BOB reads the CI run of `main` after each merge. While it is red, nothing merges but the fix.
  - A release needs a green CI run on its commit of `main`. `publish.yml` checks that.
- Run `make test` on this machine only in two cases. CI fails, and the failing test passes when
  you run it by itself here. Or the change can behave differently on Windows, for example in
  paths, line endings or the shell.
- A builder runs its targeted tests and `make lint` before it hands back. `make lint` rewrites
  files, so commit them. Afterwards the worktree must be clean.
- Tests on this machine run on Python 3.13, which `.python-version` names. Only CI covers 3.11
  and 3.14, and only on Linux.
- `make test-hypothesis` runs every test marked `hypothesis`. Never pass it a fixed
  `--hypothesis-seed`. With a fixed seed, every shard of a sharded test draws the same examples.
  - A branch that touches the drawing pipeline (`src/ferrule/grid/`, compose, cut, place or the
    page checks) needs one run of these tests before its pull request, on the grid files that
    `.github/workflows/grid.yml` lists. GitHub does the run, so that it takes no slot on this
    machine. Push the branch, then start the workflow with
    `gh workflow run grid.yml --ref <branch>`, and read the result with
    `gh run list --workflow grid.yml --branch <branch>`. Rebase a branch that has no
    `grid.yml` on main first. The workflow opens no issue. Other branches don't need it. BOB
    starts it. A builder doesn't push, and it doesn't run the grid files under
    `make test-hypothesis` here.
  - The nightly workflow (`.github/workflows/nightly.yml`) runs all of it each night, on new
    examples. For each failing test function it opens one issue labeled `nightly` that
    lists the failing cases. If that issue is open already, it comments on it.
  - Whoever fixes the failure adds the failing example as a regression case in the fix's
    branch. The fix's pull request closes the issue.
  - Once several branches land together, a train may run the grid files once more on the
    merged branches, as `../pyrung` does.
- There is no CHANGELOG yet. Sam decides when to start one.
- ferrule may break compatibility in any 0.x release (Sam, 2026-12-30). Each breaking change gets
  a line in the release notes that says what the user must do.

## When a job gets too large

These limits are Sam's (2026-12-30). They count the net lines that a branch adds in `src/`, with
docstrings and without tests: 300 for a fix, 100 for a refactor, 800 for a feature or a step of an
arc. A job over its limit stops and goes to an advisor, as after the verdict ADVISOR.

## Models

- Builders: Opus at `effort: high` by default. Sonnet for docs-only, tests-only or a single
  device type.
- Reviewers: Opus at `effort: high` for any code branch; Sonnet for docs-only and tests-only.
- Read-only questions about the code or the docs: `bob:bob-investigator`, Sonnet.
- Use Fable only when Sam asks for it.

## Machine budget

- Run up to about 3 builders in parallel. `targeted_slots = 3` bounds the test runs that all
  agents start at once. Each run is capped at 8 GB.
- A run of `tests/` ends any of its processes that uses more than 2 GB, and names the test
  (`PYTEST_MEMORY_CAP_MB`, in `tests/conftest.py`).
- Run every script that builds drawings through `R --timeout N`, also a script that a shell script
  starts. Without the bound, one script can use all the memory of the machine. The hook wraps
  `uv run python` and `bash <file>.sh`, but it can't see every way to start a script.
- Read a command's exit code directly. Never read it through a pipe without `pipefail`.
- Do not put multi-line content inline in a shell command. Write a file with Write, then run
  it.

## Ground truth

The Tumbler PDF, the control box of the 480 V machine, and Sam. Tests compare derived output
(points, wire numbers, the wire list) with what the PDF shows. Where the box is wired in another
way than the PDF, the box counts, except for the lead colors, which follow the PDF.
`examples/tumbler/README.md` lists those places and the PDF's known mistakes. Ask Sam about shop practice (terminals, jumpers, colors, numbering) rather than
guess. A pull request that depends on an answer stays open.

## Gotcha

Agent `isolation: worktree` may fail on this machine because paths differ in case
(`documents` and `Documents`). Always cut the worktree with `R worktree new`, and give the
builder the path in its brief.
