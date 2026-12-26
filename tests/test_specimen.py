"""The specimen page of devtools/specimen.py, which `make specimen` writes."""

from __future__ import annotations

import importlib.util
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest
from compared import GUIDES
from test_symbols import variants

from ferrule.symbols import ANSI

SCRIPT = Path(__file__).parent.parent / "devtools" / "specimen.py"


@pytest.fixture(scope="module")
def specimen() -> ModuleType:
    spec = importlib.util.spec_from_file_location("specimen", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["specimen"] = module
    spec.loader.exec_module(module)
    return module


def test_the_page_draws_each_variant_that_the_rule_tests_check(
    specimen: ModuleType, tmp_path: Path
) -> None:
    cells = specimen.draw()
    names = {cell.name for cell in cells}
    for symbol_set, name, lines, nc in variants():
        if symbol_set != "ansi":
            # The page draws the ANSI set.
            continue
        # Symbols that share an entry share a row, and its cells take the first name.
        first = min(n for n in ANSI if ANSI[n] is ANSI[name])
        drawn = f"{first}-{lines}" + ("-nc" if nc else "")
        # Each is drawn on a level path and on an upright path.
        assert {drawn, f"{drawn}-up"} <= names
    stubs = {"motor-1-earth", "prox-1-ret", "motor-1-earth-up", "prox-1-ret-up"}
    returns = {"motor-1-through", "motor-1-through-up"}
    assert stubs | returns | {"ref_mark", "ref_mark-nc"} <= names
    specimen.write(cells, tmp_path)
    ET.parse(tmp_path / "symbols.svg")
    assert len(list((tmp_path / "cells").glob("*.svg"))) == len(cells)


def test_the_compare_page_shows_each_drawing_that_differs(
    specimen: ModuleType, tmp_path: Path
) -> None:
    after = specimen.draw()
    before = [replace(after[0], svg=after[1].svg), *after[2:]]
    assert specimen.compare(before, after, "HEAD", tmp_path) == 1
    page = (tmp_path / "compare.html").read_text(encoding="utf-8")
    assert "1 changed, 1 new, 0 gone" in page
    ET.parse(tmp_path / "overlay" / f"{after[0].name}.svg")


def test_the_overlay_draws_the_commit_in_red_and_this_tree_in_green(
    specimen: ModuleType,
) -> None:
    cells = specimen.draw()
    root = ET.fromstring(specimen.overlay(cells[0].svg, cells[1].svg))
    ns = "{http://www.w3.org/2000/svg}"
    colors = {"before": "#d00000", "after": "#008000"}
    groups = {g.get("class"): g for g in root.findall(f"{ns}g")}
    assert {scope: g.get("stroke") for scope, g in groups.items()} == colors
    # Neither copy keeps its white sheet, which would hide the copy under it.
    for group in groups.values():
        assert all(e.get("fill") != "white" for e in group.iter())
    # Every rule of the one style block applies inside one copy, in that copy's color.
    (style,) = root.findall(f"{ns}style")
    rules = [r for r in (style.text or "").split("\n") if r]
    assert rules
    for rule in rules:
        scope = rule.split(" ", 1)[0].lstrip(".")
        assert scope in colors, rule
        if rule.split(" ", 2)[1].startswith(GUIDES):
            # The guides draw once, in this tree's copy, in their own colors.
            assert (scope == "before") == ("display:none" in rule), rule
            continue
        if ".same" in rule:
            # A shape that is in both copies draws once, in gray.
            assert "display:none" in rule if scope == "before" else "#a0a0a0" in rule, rule
            continue
        found = set(re.findall(r"#[0-9a-fA-F]{6}|black", rule.split("{", 1)[1]))
        assert found <= {colors[scope]}, rule
    assert any("text" in r and colors["before"] in r for r in rules if r.startswith(".before"))


def test_the_set_of_a_commit_draws_from_that_commits_code(specimen: ModuleType) -> None:
    # draw_at() returns None when the drawing imported any ferrule but the commit's.
    before = specimen.draw_at("HEAD")
    assert before is not None
    assert {cell.name for cell in before} >= {"contact-1", "coil-1"}


def test_a_ref_that_git_does_not_know_draws_nothing(specimen: ModuleType) -> None:
    assert specimen.draw_at("--no-such-option") is None
