# Contributing

**If you can't run the tests, please don't open a pull request.** Open an issue instead. A small drawing file that shows the fault helps more than a fix that nobody has run.

## Before you open a pull request

You need [uv](https://docs.astral.sh/uv/) 0.13.8 or later. It installs Python if you don't have it. Run these in the folder of your clone:

```
uv sync --all-extras --dev
uv run python devtools/lint.py
# The tests of your change. This is an example, for a change to terminal strips:
uv run pytest tests/test_strips.py
```

1. Run the lint. It formats your files and checks the types, and it must pass.
2. Run the test files that cover your change. They are in `tests/`, and most are named after a feature. If you change what the code does, add a test that fails without your change. You don't have to run the whole suite. CI runs it on your pull request, and that can take an hour.
3. Paste into the pull request each command that you ran and the last lines of its output.

You don't have to update your branch with `main` unless it has a conflict. CI runs again on `main` after the merge.

## Rules for the code

- Don't use a private name of Python or its standard library, such as a method that starts with `_`. ferrule has one exception: it calls `sys._getframe` to find the line of your drawing that a message is about.
- Don't add a runtime dependency. ferrule has none.
- Ask in an issue first when a change adds a word to the language, changes what the pages look like, or changes a rule about wiring.

[`AGENTS.md`](AGENTS.md) has the other rules for the code. [`docs/decisions.md`](docs/decisions.md) has the rulings on how ferrule behaves.
