"""What a ladder sheet connects, before the layout places it (`ferrule.rungs`).

The cases are the probe set of test_ladder.py.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from test_build import build_text
from test_ladder import DEFECT_HEAD, DEFECTS, PROBES

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.rungs import LaneOf, Rungs, rungs


@pytest.fixture(scope="module", params=sorted(PROBES))
def case(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> BuiltProject:
    source = PROBES[request.param]
    if isinstance(source, Path):
        return ferrule.build(ferrule.record(source))
    return build_text(tmp_path_factory.mktemp("rungs"), source, "panel.py")[1]


def named(sheet: BuiltSheet) -> Counter[str]:
    """Return how many times a pin or a join of an `Or` on *sheet* names each wire, by its id.

    A part that a sheet draws twice, such as a load in two blocks, names
    the wire to its pin twice.
    """
    found: Counter[str] = Counter()

    def walk(item: object) -> None:
        for name in ("sources", "items", "body", "places"):
            for child in getattr(item, name, ()):
                walk(child)
        for name in ("ret", "item"):
            if getattr(item, name, None) is not None:
                walk(getattr(item, name))
        for line in getattr(item, "pins", ()):
            found.update(pin.wire for pin in line if pin.wire)
        for line in getattr(item, "joins", ()):
            found.update(w for w in line if w)

    for block in sheet.blocks:
        walk(block)
    return found


def carriers(found: Rungs) -> dict[str, list[tuple[object, object]]]:
    """Return the two ends of each run, piece of a net and supply's wire, by the wire it draws.

    An end is an anchor and a track. Two of them meet where they share an end.
    """
    by_wire: dict[str, list[tuple[object, object]]] = {}
    for run in found.runs:
        if run.wire is not None and not run.open:
            ends = ((run.start, run.track), (run.end, run.track))
            by_wire.setdefault(run.wire, []).append(ends)
    for net in found.nets:
        lane = LaneOf(net.id)
        for piece in net.pieces:
            if piece.wire is not None:
                ends = ((lane, piece.top), (lane, piece.bottom))
                by_wire.setdefault(piece.wire, []).append(ends)
        if net.head is not None:
            by_wire.setdefault(net.head, []).append(((lane, net.top), (lane, net.top)))
    return by_wire


def groups(pieces: list[tuple[object, object]]) -> int:
    """Return how many separate groups *pieces* make, joined through the ends that they share."""
    count, reached = 0, set()
    for start in range(len(pieces)):
        if start in reached:
            continue
        count += 1
        reached.add(start)
        todo = [start]
        while todo:
            ends = set(pieces[todo.pop()])
            for j, other in enumerate(pieces):
                if j not in reached and ends & set(other):
                    reached.add(j)
                    todo.append(j)
    return count


def test_every_wire_that_a_sheet_names_lands_on_runs_in_one_piece_for_each_name(
    case: BuiltProject,
) -> None:
    # A wire that the nested `Or`s name twice is one piece: the inner stub and the outer one.
    for sheet in case.sheets:
        found = carriers(rungs(case, sheet))
        names = named(sheet)
        assert set(found) == set(names), sheet.number
        for wire, pieces in found.items():
            assert groups(pieces) <= names[wire], (sheet.number, wire)


def test_the_walk_gives_the_same_rungs_twice(case: BuiltProject) -> None:
    for sheet in case.sheets:
        assert rungs(case, sheet) == rungs(case, sheet)


def defect(tmp_path: Path, name: str) -> Rungs:
    """Return the rungs of the one sheet of the defect drawing *name*."""
    built = build_text(tmp_path, DEFECT_HEAD + DEFECTS[name], "panel.py")[1]
    (sheet,) = built.sheets
    return rungs(built, sheet)


def test_a_nested_block_with_a_ret_of_its_own_has_a_right_rail_of_its_own(tmp_path: Path) -> None:
    found = defect(tmp_path, "a nested block with a ret= of its own")
    (returns,) = [c for c in found.channels if c.kind == "returns"]
    assert [found.nets[n].point for n in returns.nets] == ["R1:A2", "R2:A2"]


def test_a_branch_that_starts_at_a_point_is_not_joined_to_the_split(tmp_path: Path) -> None:
    found = defect(tmp_path, "an or whose branches all start at points")
    (split,) = [c for c in found.channels if c.kind == "split"]
    assert split.nets == ()
    # The line that leaves LS3 reaches nothing.
    (ls3,) = [g.id for g in found.glyphs if g.ref is not None and g.ref.device == "LS3"]
    assert not [r for r in found.runs if getattr(r.start, "glyph", None) == ls3]


def test_a_line_reaches_the_lane_that_a_later_row_drops_from(tmp_path: Path) -> None:
    found = defect(tmp_path, "a row whose first body item is a block")
    (drops,) = [c for c in found.channels if c.kind == "drops"]
    (net,) = drops.nets
    (ls1,) = [g.id for g in found.glyphs if g.ref is not None and g.ref.device == "LS1"]
    (run,) = [r for r in found.runs if r.end == LaneOf(net)]
    assert (getattr(run.start, "glyph", None), run.wire) == (ls1, None)


def test_a_name_of_three_points_starts_three_rails(tmp_path: Path) -> None:
    found = defect(tmp_path, "a block that starts from a name of three points")
    rails = [c for c in found.channels if c.kind == "rails" and c.nets]
    assert [len(c.nets) for c in rails] == [3, 3]
    # The first block's rails each have a name. T3 is written once at each place: beside
    # the three arrows that end its row, and over the three rails that start from it.
    assert [label.text for label in found.labels if label.kind == "rail"] == ["L1", "L2", "L3"]
    arrows, over = [label for label in found.labels if label.kind == "bracket"]
    assert (arrows.text, over.text) == ("T3", "T3")
    assert [found.glyphs[g].kind for g in arrows.glyphs] == ["arrow"] * 3
    assert over.nets == rails[1].nets
    assert not [label for label in found.labels if label.kind == "beside"]
