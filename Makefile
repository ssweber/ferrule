# Makefile for easy development workflows.
# Note GitHub Actions call uv directly, not this Makefile.

.DEFAULT_GOAL := default

.PHONY: default install lint test test-hypothesis upgrade build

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

upgrade:
	uv lock --upgrade
	uv sync --locked --all-extras --dev

build:
	uv build
