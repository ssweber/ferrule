# Makefile for easy development workflows.
# Note GitHub Actions call uv directly, not this Makefile.

.DEFAULT_GOAL := default

.PHONY: default install lint test test-hypothesis specimen upgrade build

default: install lint test

install:
	uv sync --locked --all-extras --dev

lint:
	uv run devtools/lint.py

test:
	uv run pytest

# Lay out many drawings that Hypothesis composes. `make test` leaves this run out.
test-hypothesis:
	uv run pytest -m hypothesis

# Draw every symbol on one page, dist/specimen/symbols.svg. SPECIMEN_ARGS="--ref main" also
# draws the set at main and writes dist/specimen/compare.html. See docs/symbols.md.
specimen:
	uv run python devtools/specimen.py $(SPECIMEN_ARGS)

upgrade:
	uv lock --upgrade
	uv sync --locked --all-extras --dev

build:
	uv build
