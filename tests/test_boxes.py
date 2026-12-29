"""A wire header reads as series-parallel boxes, with the built point of each port."""

from __future__ import annotations

from pathlib import Path

from test_shapes import NAMES, drawing
from texts import printed

import ferrule
from ferrule.boxes import Box, header
from ferrule.built import BuiltPointRef, BuiltProject, BuiltRow


def boxes(tmp_path: Path, rows: str) -> tuple[BuiltProject, Box]:
    """Build a drawing whose sheet holds *rows*, and return it with the header of its last row."""
    path = tmp_path / "panel.py"
    path.write_text(drawing(rows), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    row = built.sheets[0].blocks[-1].body[0]
    assert isinstance(row, BuiltRow)
    rails = {rail.name: p.id for p in built.points for rail in p.rails}
    return built, header(row.items, rails)


def kinds(box: Box) -> object:
    """Return *box* as its kind, or as its kind and the kinds of the boxes inside it."""
    return (box.kind, [kinds(b) for b in box.boxes]) if box.boxes else box.kind


def test_a_header_is_a_series_and_an_or_is_a_parallel_of_its_branches(tmp_path: Path) -> None:
    _, found = boxes(
        tmp_path,
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no, Or(LS2.no, And(LS3.no, LS4.no)), TB[1]): load(R1)\n",
    )
    assert kinds(found) == (
        "series",
        ["part", ("parallel", ["part", ("series", ["part", "part"])]), "part"],
    )
    assert found.lines == 1
    assert found.fed


def test_a_part_has_the_built_point_of_each_port(tmp_path: Path) -> None:
    built, found = boxes(
        tmp_path, "    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n"
    )
    (part,) = found.boxes
    assert part.lines == 3
    points = {p.id for p in built.points}
    assert set(part.ins) | set(part.outs) <= points
    assert printed(part.ins) == ("L1", "L2", "L3")
    assert printed(part.outs) == ("CB1:2", "CB1:4", "CB1:6")


def test_a_group_has_a_box_for_each_terminal(tmp_path: Path) -> None:
    _, found = boxes(
        tmp_path, "    with power(L1, L2, L3):\n        with wire(TB[4, 5, 6]): load(MTR1)\n"
    )
    (group,) = found.boxes
    assert (group.kind, group.lines) == ("group", 3)
    assert [b.kind for b in group.boxes] == ["part"] * 3
    assert group.ins == group.outs == tuple(b.outs[0] for b in group.boxes)


def test_a_name_has_no_port_on_the_left_and_is_as_wide_as_its_points(tmp_path: Path) -> None:
    _, found = boxes(
        tmp_path,
        NAMES["T4"]
        + "    with power(L1, L2, L3):\n        with wire(Or(T4, CB2), CB3): load(MTR1)\n",
    )
    parallel, after = found.boxes
    name, part = parallel.boxes
    assert (name.kind, name.lines, name.ins) == ("name", 3, ())
    assert isinstance(name.item, BuiltPointRef)
    assert name.outs == name.item.points
    assert len(name.outs) == 3
    assert not name.fed
    assert part.fed
    # A line enters the parallel through the breaker, and the series through the parallel.
    assert parallel.fed
    assert found.fed
    # The build joins each line of the breaker to the name's point on that line.
    assert parallel.outs == name.outs == after.ins


def test_a_rail_named_in_a_header_is_a_name_on_the_rails_point(tmp_path: Path) -> None:
    built, found = boxes(
        tmp_path, "    with power(P, ret=N1):\n        with wire(Or(LS1.no, Q), LS2.no): load(R1)\n"
    )
    rail = found.boxes[0].boxes[1]
    (point,) = (p.id for p in built.points if "Q" in printed(p.rails))
    assert (rail.kind, rail.outs) == ("name", (point,))


def test_a_parallel_stacks_the_branches_that_a_line_enters_over_the_names(tmp_path: Path) -> None:
    _, found = boxes(
        tmp_path,
        NAMES["X2"]
        + NAMES["X3"]
        + "    with power(P, ret=N1):\n        with wire(Or(X2, LS4.no, And(X3, LS5.no), LS6.no)): load(R1)\n",
    )
    (parallel,) = found.boxes
    assert [b.fed for b in parallel.boxes] == [False, True, False, True]
    assert parallel.stack == (1, 3, 0, 2)
    assert parallel.fed


def test_a_parallel_of_names_is_not_entered(tmp_path: Path) -> None:
    _, found = boxes(
        tmp_path,
        NAMES["X2"]
        + NAMES["X3"]
        + "    with power(P, ret=N1):\n        with wire(Or(X2, X3)): load(R1)\n",
    )
    assert not found.fed
    assert found.boxes[0].stack == (0, 1)


def test_a_parallel_leaves_on_the_point_that_the_build_states(tmp_path: Path) -> None:
    built, found = boxes(
        tmp_path,
        "    with power(P, ret=N1):\n        with wire(Or(LS1.no, LS2.no), LS3.no): load(R1)\n",
    )
    parallel, after = found.boxes
    assert printed(parallel.outs) == ("LS1:14",)
    assert after.ins == parallel.outs


def test_a_parallel_whose_branches_differ_in_width_leaves_only_where_the_build_joins(
    tmp_path: Path,
) -> None:
    built, found = boxes(
        tmp_path,
        NAMES["X2"] + "    with power(L1, L2, L3):\n        with wire(Or(X2, CB2)): load(MTR1)\n",
    )
    assert "line-count" in {f.code for f in built.findings}
    (parallel,) = found.boxes
    name, _ = parallel.boxes
    # The breaker makes the box three lines wide. The build joins only the name's line.
    assert parallel.lines == 3
    assert parallel.outs == (name.outs[0], None, None)
