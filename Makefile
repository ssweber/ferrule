# Makefile for easy development workflows.
# CI calls uv directly for setup and lint, and runs `make test`, so that CI and a
# local run choose the same tests with the same options.

.DEFAULT_GOAL := default

# The number of pytest workers. 6 of 8 cores leaves room for other work. CI sets it to auto.
# 0 runs every test in one process.
# worksteal splits each file's tests over the workers and moves waiting tests to an idle one.
# On an 8-core machine the suite took 66 s with worksteal and 106 s with loadfile. Under
# loadfile, test_shapes.py kept one worker busy for 100 s. A module fixture is built once on
# each worker that runs the module's tests.
# With no worker restarts, the first worker that crashes (at the memory cap, say) ends the
# run, as a crash ends a run in one process. By default xdist starts a new worker and goes
# on, up to 4 times the number of workers.
# tests/conftest.py ends a worker that uses more than 2 GB, and names its test.
# PYTEST_MEMORY_CAP_MB changes that cap.
PYTEST_WORKERS ?= 6
PYTEST_PARALLEL = -n $(PYTEST_WORKERS) --dist=worksteal --max-worker-restart=0

.PHONY: default install lint test test-hypothesis specimen pages upgrade build
.PHONY: docs-generate docs-build docs-check docs-serve

default: install lint test

install:
	uv sync --locked --all-extras --dev

lint:
	uv run devtools/lint.py

test:
	uv run pytest $(PYTEST_PARALLEL)

# Lay out many drawings that Hypothesis composes, and run each case of a cross product that the
# sample of `make test` leaves out (tests/crossed.py). `make test` leaves this run out.
# PYTEST_ARGS adds options, such as the seed of the nightly run (.github/workflows/nightly.yml).
test-hypothesis:
	uv run pytest -m hypothesis $(PYTEST_PARALLEL) $(PYTEST_ARGS)

# Draw every symbol on one page, dist/specimen/symbols.svg. SPECIMEN_ARGS="--ref main" also
# draws the set at main and writes dist/specimen/compare.html. See docs/symbols.md.
specimen:
	uv run python devtools/specimen.py $(SPECIMEN_ARGS)

# Show each page of the pinned drawings that differs from main, in dist/pages/compare.html.
# PAGES_ARGS="--ref REF" compares with another commit. See docs/symbols.md.
pages:
	uv run python devtools/pages.py $(PAGES_ARGS)

upgrade:
	uv lock --upgrade
	uv sync --locked --all-extras --dev

build:
	uv build

# The docs site. The nav of mkdocs.yml lists its pages, and each line of docs-generate after the
# first writes some of them to docs_build/. The workflow docs.yml runs `make docs-check` too, so a
# script that you add here is part of the published site.
# DOCS_REF is the tag or branch that the site's links to files on GitHub lead to.
DOCS_REF ?= main
DOCS_RUN = uv run --group docs

docs-generate:
	$(DOCS_RUN) python devtools/prepare_docs.py --output-dir docs_build --ref "$(DOCS_REF)"
	$(DOCS_RUN) python docs/gen_devices.py --output-dir docs_build
	$(DOCS_RUN) python docs/gen_symbols.py --output-dir docs_build
	$(DOCS_RUN) python docs/gen_reference.py --output-dir docs_build

docs-build: docs-generate
	$(DOCS_RUN) zensical build --clean --strict

# Build the site and check it: the pages are those of the nav, and every link in them works.
docs-check: docs-build
	$(DOCS_RUN) python devtools/check_docs_site.py

# Show the site in a browser. Run `make docs-generate` again after a change to a page.
docs-serve: docs-generate
	$(DOCS_RUN) zensical serve
