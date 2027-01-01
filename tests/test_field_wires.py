"""Each field wire gets a terminal of its own while its bank has a free one (terminals.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
from bank_shapes import FROM_FIELD
from test_build import codes
from test_strips import build_any, wires
from test_terminals import again, lock_of, picks
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import package
from ferrule.style import Style

FEED = "with power(P): feed(TB.F)"


def side(tag: str) -> str:
    """Return how a row names the switch *tag*. Both kinds have two sides."""
    return f"{tag}.no"


def drawing(bank: str, tags: str, *rows: str, feed_last: bool = False, rail: str = "") -> str:
    """Return a drawing whose strip TB has *bank*, with a row from the bank F to each of *tags*.

    A tag that starts with F is a float switch in the field. Any other tag is a limit switch
    in the panel. Each switch feeds a relay of its own. *rows* come before the rows of the
    bank, or after them with *feed_last*. *rail* declares one more rail.
    """
    names = tags.split()
    floats = [tag for tag in names if tag[0] == "F"]
    switches = [tag for tag in names if tag[0] != "F"]
    body = "".join(f"    with wire({side(tag)}): load(R_{tag})\n" for tag in names)
    parts = [*(rows or [FEED]), f"with power(TB.F, ret=N):\n{body}"]
    if feed_last:
        parts.reverse()
    sheet = "\n".join(parts)
    lines = [
        "from ferrule import *",
        "from ferrule.hardware.generic import *",
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")',
        'MAIN, FIELD = Location("Main"), Location("Field")',
        rail,
        "with MAIN:",
        f'    TB = Strip("TB", {bank})',
        *(f'    {tag} = LimitSwitch("{tag}")' for tag in switches),
        *(f'    R_{tag} = ControlRelay("R{tag}").spare("contact")' for tag in names),
        *(f'with FIELD: {tag} = FloatSwitch("{tag}")' for tag in floats),
        'with Sheet("S"):',
        *(f"    {line}" for line in sheet.splitlines()),
    ]
    return "\n".join(lines) + "\n"


def landed(built: BuiltProject) -> dict[str, int | str]:
    """Return the terminal of each picked wire of the bank F, by the tag at its other end."""
    start = "TB:F "
    return {
        key.removeprefix(start).partition(":")[0]: number
        for key, number in picks(built).items()
        if key.startswith(start)
    }


# The drawing of issue 505.
FLOATS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
with Location("Main"):
    FU1 = Fuse("FU1", amps=2)
    TB1 = Strip("TB1", F=Bank(4), S=Terminals([5, 6, 7, 8]))
    R = {n: ControlRelay(f"R{n}", f"Tank {n} full").spare("contact") for n in (1, 2, 3, 4)}
with Location("Field"):
    FS = {n: FloatSwitch(f"FS{n}", f"Tank {n} level") for n in (1, 2, 3, 4)}
with Sheet("Tank levels"):
    with power(P, ret=N), wire(FU1, TB1.F):
        for n in (1, 2, 3, 4):
            with wire(FS[n].no, TB1[4 + n]): load(R[n])
"""


def test_four_floats_each_get_a_terminal(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, FLOATS)
    assert built.errors == []
    # The feed shares the first terminal with a float, because it comes from inside the panel.
    assert picks(built) == {
        "TB1:F FU1:2": 1,
        "TB1:F FS1:1": 1,
        "TB1:F FS2:1": 2,
        "TB1:F FS3:1": 3,
        "TB1:F FS4:1": 4,
    }


@pytest.mark.parametrize("style", STYLES.values(), ids=STYLES)
def test_the_page_of_the_floats_draws_every_wire(tmp_path: Path, style: Style) -> None:
    _, built = build_any(tmp_path, FLOATS)
    found = {f.code for f in package(built, style).findings}
    assert found.isdisjoint({"page-mismatch", "wire-not-drawn"})


@pytest.mark.parametrize("feed_last", [False, True])
def test_the_order_of_the_rows_leaves_each_float_its_own_terminal(
    tmp_path: Path, feed_last: bool
) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "F1 F2 F3 F4", feed_last=feed_last))
    assert built.errors == []
    assert landed(built) == {"P": 1, "F1": 1, "F2": 2, "F3": 3, "F4": 4}


@pytest.mark.parametrize("tags", ["C1 C2 C3 F1 F2 F3 F4", "F1 C1 F2 C2 F3 C3 F4"])
def test_no_panel_wire_takes_the_terminal_of_a_later_field_wire(tmp_path: Path, tags: str) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(4)", tags))
    assert codes(built) == []
    got = landed(built)
    assert [got[tag] for tag in ("F1", "F2", "F3", "F4")] == [1, 2, 3, 4]
    assert [got[tag] for tag in ("P", "C1", "C2", "C3")] == [1, 2, 3, 4]


def test_panel_wires_take_the_next_terminals(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "C1 C2 C3 F1"))
    assert landed(built) == {"F1": 1, "P": 1, "C1": 2, "C2": 3, "C3": 4}


def test_a_row_through_a_bank_inside_the_panel_uses_one_terminal(tmp_path: Path) -> None:
    row = "with power(P, ret=N):\n    with wire(C1.no, TB.F): load(R_C1)"
    text = drawing("F=Bank(4)", "C1", row)
    _, built = build_any(tmp_path, text[: text.index("    with power(TB.F, ret=N):")])
    assert built.errors == []
    assert landed(built) == {"C1": 1, "RC1": 1}


def test_a_field_wire_shares_a_terminal_only_when_each_one_has_a_field_wire(
    tmp_path: Path,
) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "F1 F2 F3 F4 F5"))
    assert codes(built) == []
    assert landed(built) == {"F1": 1, "F2": 2, "F3": 3, "F4": 4, "F5": 2, "P": 1}


def test_a_bank_is_full_with_the_same_number_of_wires(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(2)", "F1 F2 F3"))
    assert codes(built) == []
    _, built = build_any(tmp_path, drawing("F=Bank(2)", "F1 F2 F3 F4"))
    (finding,) = built.findings
    assert (finding.code, finding.problem) == ("strip-too-small", "TB:F has no room for 1 wire.")
    assert sorted(landed(built).values()) == [1, 1, 2, 2]


def test_a_bank_that_accepts_one_wire_on_each_terminal(tmp_path: Path) -> None:
    # No terminal can be shared, so the wires go in source order and the feed comes first.
    _, built = build_any(tmp_path, drawing("F=Bank(4, wires=1)", "F1 F2 F3"))
    assert codes(built) == []
    assert landed(built) == {"P": 1, "F1": 2, "F2": 3, "F3": 4}
    _, built = build_any(tmp_path, drawing("F=Bank(3, wires=1)", "F1 F2 F3"))
    assert [f.code for f in built.findings] == ["strip-too-small"]


def test_a_field_wire_takes_the_free_terminal_beside_a_comb(tmp_path: Path) -> None:
    # The comb leaves room for one wire on TB:3. F3 goes there and doesn't share TB:2.
    # The feed and F1 fill TB:1, so F4 shares TB:2.
    text = drawing("F=Bank(3), J=Comb(), G=Bank(2)", "F1 F2 F3 F4")
    _, built = build_any(tmp_path, text)
    assert codes(built) == []
    assert landed(built) == {"P": 1, "F1": 1, "F2": 2, "F3": 3, "F4": 2}


@pytest.mark.parametrize("feed_last", [False, True])
@pytest.mark.parametrize("tags", ["F1 F2 F3", "C1 F1 F2 F3", "F1 F2 F3 C1"])
def test_no_panel_wire_takes_the_place_that_a_comb_leaves_from_a_field_wire(
    tmp_path: Path, tags: str, feed_last: bool
) -> None:
    # The comb leaves room for one wire on TB:3, the first terminal of the bank F. The row of
    # the feed names TB:4, so the feed doesn't take that place.
    rows = "with power(P): feed(TB[4])"
    text = drawing("G=Bank(2), J=Comb(), F=Bank(3)", tags, rows, feed_last=feed_last)
    _, built = build_any(tmp_path, text)
    assert codes(built) == []
    got = landed(built)
    assert [got[tag] for tag in ("F1", "F2", "F3")] == [3, 4, 5]


def test_field_wires_that_go_to_a_joined_bank_get_terminals_of_their_own(tmp_path: Path) -> None:
    text = drawing("F=Bank(1), J=Comb(), G=Bank(3)", "F1 F2 F3")
    _, built = build_any(tmp_path, text)
    assert codes(built) == []
    # The feed takes the place that the comb leaves on TB:1, so all three go to the bank G.
    assert landed(built) == {"P": 1, "F1": 2, "F2": 3, "F3": 4}


def test_a_field_wire_that_a_row_puts_on_a_terminal_counts_first(tmp_path: Path) -> None:
    text = drawing(
        "F=Bank(4)", "F1 F2 F3", FEED, "with power(TB[1], ret=N):\n    with wire(F4.no): load(R_F4)"
    )
    more = '    R_F4 = ControlRelay("RF4").spare("contact")\nwith FIELD: F4 = FloatSwitch("F4")\n'
    _, built = build_any(tmp_path, text.replace("with FIELD:", f"{more}with FIELD:", 1))
    assert built.errors == []
    assert ("TB:1", "F4:1") in {(a, b) for a, b, _ in wires(built)}
    assert landed(built) == {"P": 1, "F1": 2, "F2": 3, "F3": 4}


def test_a_panel_wire_on_a_named_terminal_leaves_it_to_a_field_wire(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "F1 F2", "with power(P): feed(TB[1])"))
    assert built.errors == []
    assert landed(built) == {"F1": 1, "F2": 2}


def test_the_lock_keeps_two_field_wires_on_one_terminal(tmp_path: Path) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    text = '[terminals]\n"TB:F F1:1" = "2"\n"TB:F F2:1" = "2"\n"TB:F P" = "1"\n'
    lock.write_text(text, encoding="utf-8")
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "F1 F2 F3 F4"))
    assert built.errors == []
    # The locked field wires count first, so F3 and F4 get the terminals with none.
    assert landed(built) == {"P": 1, "F1": 2, "F2": 2, "F3": 1, "F4": 3}
    fresh = {t.key: t.number for t in built.terminals if t.origin == "derived"}
    assert fresh == {"TB:F F3:1": 1, "TB:F F4:1": 3}


def test_a_drawing_with_a_lock_keeps_every_pick(tmp_path: Path) -> None:
    before = lock_of(tmp_path, drawing("F=Bank(4)", "F1 C1 F2"))
    lock = (tmp_path / "panel.ferrule.lock").read_bytes()
    built = again(tmp_path, drawing("F=Bank(4)", "F2 F1 C1", feed_last=True))
    assert picks(built) == before
    assert not ferrule.write_lock(built)
    assert (tmp_path / "panel.ferrule.lock").read_bytes() == lock


def test_a_field_wire_shares_a_terminal_of_its_bank_before_it_goes_to_a_joined_one(
    tmp_path: Path,
) -> None:
    # The comb takes a place on TB:2 and on TB:3. The feed and F1 fill TB:1.
    text = drawing("F=Bank(2), J=Comb(), G=Bank(2)", "F1 F2 F3 F4")
    _, built = build_any(tmp_path, text)
    assert codes(built) == []
    assert landed(built) == {"P": 1, "F1": 1, "F2": 2, "F3": 3, "F4": 4}
    _, built = build_any(tmp_path, text.replace("F=Bank(2)", "F=Bank(2, wires=3)"))
    assert landed(built) == {"F1": 1, "F2": 2, "F3": 1, "F4": 2, "P": 1}


def test_a_wire_that_joins_two_banks_lands_right_after_the_feed(tmp_path: Path) -> None:
    text = drawing(
        "F=Bank(1), G=Bank(2)", "F1 F2", FEED, "with power(TB.F): feed(TB.G)", feed_last=True
    )
    _, built = build_any(tmp_path, text)
    assert "strip-too-small" not in {f.code for f in built.findings}
    got = picks(built)
    assert (got["TB:F TB:G"], got["TB:G TB:F"]) == (1, 2)
    # The feed and the joining wire fill TB:1, so F1 goes to the bank G.
    assert (got["TB:F P"], got["TB:F F1:1"]) == (1, 2)


@pytest.mark.parametrize(
    ("place", "field"),
    [("", False), ("with MAIN: ", False), ("with FIELD: ", True)],
    ids=["no location", "the panel", "the field"],
)
def test_a_rail_is_in_the_location_that_declares_it(
    tmp_path: Path, place: str, field: bool
) -> None:
    # A wire from the field gets its terminal before the panel wire of C2.
    rail = f'{place}Q, QN = Rail.supply("Q", neutral="QN", volts="24vdc")'
    rail += '\nwith MAIN: C2 = LimitSwitch("C2")'
    rows = ["with power(Q), wire(C2.no): feed(TB.F)", "with power(Q): feed(TB.F)"]
    _, built = build_any(tmp_path, drawing("F=Bank(4)", "F1", *rows, rail=rail))
    assert landed(built) == {"C2": 2 if field else 1, "Q": 1 if field else 2, "F1": 1}


@pytest.mark.parametrize("style", ["us", "iec"])
def test_two_branches_that_name_the_bank_meet_on_its_bar(tmp_path: Path, style: str) -> None:
    text = FROM_FIELD["bank, an Or from the field, whose branches both end at the bank"]
    _, built = build_any(tmp_path, text)
    assert {(str(w.start), str(w.end)) for w in built.wires if w.kind != "bar"} == {
        ("P", "LS1:13"),
        ("P", "LS2:13"),
        ("LS1:14", "TB:1"),
        ("LS2:14", "TB:2"),
        ("TB:1", "R1:A1"),
        ("N", "R1:A2"),
    }
    drawn = package(built, STYLES[style])
    assert "page-mismatch" not in {f.code for f in drawn.findings}
    (page,) = drawn.pages
    cells = page.placed.grid.cells
    track = {str(c.w.pin): at[0] for at, c in cells.items() if c.w and c.w.pin}
    assert track["TB:1"] == track["LS1:13"]
    assert track["TB:2"] == track["LS2:13"]
    assert track["LS1:13"] != track["LS2:13"]


@pytest.mark.parametrize(
    ("header", "tags"),
    [
        ("F1.no, TB.F, F2.no", "F1 F2"),
        ("C1.no, TB.F, F2.no", "C1 F2"),
        ("F1.no, TB.F, C2.no", "F1 C2"),
        ("C1.no, TB.F, C2.no", "C1 C2"),
        ("Or(F1.no, F2.no), TB.F", "F1 F2"),
        ("Or(And(C1.no, TB.F), C2.no)", "C1 C2"),
        ("Or(And(C1.no, TB.F), F2.no)", "C1 F2"),
        ("Or(And(F1.no, TB.F), F2.no)", "F1 F2"),
    ],
)
@pytest.mark.parametrize("strip", ["F=Bank(4)", "G=Bank(2), J=Comb(), F=Bank(4)"])
def test_a_line_through_a_written_name_uses_one_terminal(
    tmp_path: Path, header: str, tags: str, strip: str
) -> None:
    # The rows of F8 and F9 stand first, so other field wires are on the bank already.
    ahead = "".join(f"with power(P), wire({tag}.no): feed(TB.F)\n" for tag in ("F8", "F9"))
    first = tags.split()[0]
    row = f"with power(P, ret=N), wire({header}): load(R_{first})"
    text = drawing(strip, f"{tags} F8 F9", ahead + row)
    text = text[: text.rindex("    with power(TB.F, ret=N):")]
    unused = [f"    R_{tag} = " for tag in ("F8", "F9", tags.split()[1])]
    kept = [line for line in text.splitlines() if not line.startswith(tuple(unused))]
    _, built = build_any(tmp_path, "\n".join(kept) + "\n")
    assert built.errors == []
    got = landed(built)
    line = {number for tag, number in got.items() if tag not in ("F8", "F9")}
    assert len(line) == 1
    assert len({*line, got["F8"], got["F9"]}) == 3
    for style in STYLES.values():
        assert "page-mismatch" not in {f.code for f in package(built, style).findings}


def _landed_rows(tmp_path: Path, strip: str, *rows: str) -> dict[str, int | str]:
    """Return the terminal of each pick of a clean drawing of *rows*, by its key in the lock.

    C1 to C5 are limit switches in the panel, and F1 to F4 are float switches in the field.
    """
    body = "\n".join(rows)
    every = ["C1", "C2", "C3", "C4", "C5", "F1", "F2", "F3", "F4"]
    tags = [tag for tag in every if tag in body]
    text = drawing(strip, " ".join(tags), *rows)
    text = text[: text.rindex("    with power(TB.F, ret=N):")]
    idle = tuple(f"    R_{tag} = " for tag in tags if f"load(R_{tag})" not in body)
    kept = [line for line in text.splitlines() if not line.startswith(idle)]
    _, built = build_any(tmp_path, "\n".join(kept) + "\n")
    assert built.errors == []
    for style in STYLES.values():
        assert "page-mismatch" not in {f.code for f in package(built, style).findings}
    return picks(built)


@pytest.mark.parametrize("comb", ["", "J=Comb(), "])
def test_no_other_line_takes_the_rest_of_a_line_that_a_join_began(
    tmp_path: Path, comb: str
) -> None:
    got = _landed_rows(
        tmp_path,
        f"F=Bank(6), {comb}G=Bank(5)",
        "with power(P, ret=N), wire(F1.no, TB.G, TB.F, C1.no): load(R_C1)",
        "with power(P, ret=N), wire(C2.no, TB.G, TB.F, F4.no): load(R_C2)",
    )
    # The wire that joins the banks stands for both rows. C1 leaves the terminal of that wire.
    assert (got["TB:F TB:G"], got["TB:F C1:13"], got["TB:F F4:1"]) == (1, 1, 2)
    assert got["TB:G TB:F"] == got["TB:G F1:4"] != got["TB:G C2:14"]


def test_a_field_wire_of_another_row_leaves_room_for_a_line_that_a_join_began(
    tmp_path: Path,
) -> None:
    got = _landed_rows(
        tmp_path,
        "F=Bank(6), G=Bank(5)",
        "with power(TB.G, ret=N), wire(F1.no): load(R_F1)",
        "with power(P, ret=N), wire(C1.no, TB.F, TB.G, C2.no): load(R_C1)",
    )
    assert got["TB:F C1:14"] == got["TB:F TB:G"]
    assert got["TB:G TB:F"] == got["TB:G C2:13"] != got["TB:G F1:1"]


def test_two_panel_branches_that_name_the_bank_land_on_two_terminals(tmp_path: Path) -> None:
    row = "with power(P, ret=N), wire(Or(And(C1.no, TB.F), And(C2.no, TB.F))): load(R_C1)"
    got = _landed_rows(tmp_path, "F=Bank(4)", row)
    assert got == {"TB:F C1:14": 1, "TB:F RC1:A1": 1, "TB:F C2:14": 2}


@pytest.mark.parametrize("wires", [2, 3, 4])
@pytest.mark.parametrize("first", ["C1.no", "F4.no", "Or(C1.no, C2.no)"])
def test_a_name_that_fans_out_gives_each_field_wire_a_terminal(
    tmp_path: Path, first: str, wires: int
) -> None:
    body = "".join(f"\n    with wire({tag}.no): load(R_{tag})" for tag in ("F1", "F2", "F3"))
    row = f"with power(P, ret=N), wire({first}, TB.F):{body}"
    got = _landed_rows(tmp_path, f"F=Bank(4, wires={wires})", row)
    assert [got[f"TB:F {tag}:1"] for tag in ("F1", "F2", "F3")] == [1, 2, 3]
    assert [n for key, n in got.items() if key.endswith((":14", "F4:4"))] == [1]


@pytest.mark.parametrize("wires", [2, 3, 4])
@pytest.mark.parametrize("order", ["F1 F2 C2 F3 C3", "C2 C3 F1 F2 F3", "C2 F1 C3 C4 F2 C5 F3"])
def test_the_panel_wires_of_a_name_leave_the_field_wires_a_terminal(
    tmp_path: Path, order: str, wires: int
) -> None:
    body = "".join(f"\n    with wire({side(tag)}): load(R_{tag})" for tag in order.split())
    row = f"with power(P, ret=N), wire(C1.no, TB.F):{body}"
    got = _landed_rows(tmp_path, f"F=Bank(4, wires={wires})", row)
    on = [got[f"TB:F {tag}:1"] for tag in ("F1", "F2", "F3")]
    assert len(set(on)) == 3
    assert got["TB:F C1:14"] == on[0]


@pytest.mark.parametrize(
    ("bank", "row", "after", "together"),
    [
        ("F=Bank(3)", "F1.no, TB.F): load(R_F1)", "F2 F3 F4", ("F1:4", "RF1:A1")),
        ("F=Bank(2, wires=3)", "C1.no, TB.F): {F1 C2}", "F2 F3", ("C1:14", "F1:1", "C2:13")),
    ],
)
def test_a_panel_wire_with_room_at_its_name_stays_there(
    tmp_path: Path, bank: str, row: str, after: str, together: tuple[str, ...]
) -> None:
    def body(tags: str) -> str:
        return "".join(f"\n    with wire({side(tag)}): load(R_{tag})" for tag in tags.split())

    first = row.replace(" {F1 C2}", body("F1 C2"))
    rows = f"with power(P, ret=N), wire({first}", f"with power(TB.F, ret=N):{body(after)}"
    got = _landed_rows(tmp_path, bank, *rows)
    assert [got[f"TB:F {end}"] for end in together] == [1] * len(together)


def test_each_field_wire_from_a_power_gets_its_own_terminal(tmp_path: Path) -> None:
    tags = " ".join(f"F{n}" for n in range(1, 11))
    _, built = build_any(tmp_path, drawing("F=Bank(10)", tags))
    assert built.errors == []
    assert landed(built) == {"P": 1, **{f"F{n}": n for n in range(1, 11)}}


@pytest.mark.parametrize("branches", ["first", "last"])
def test_the_wire_that_joins_two_branches_takes_no_terminal_of_its_own(
    tmp_path: Path, branches: str
) -> None:
    # Only the branch of LS1 names the bank. LS2 is joined to it on the terminal of LS1.
    text = FROM_FIELD[f"bank, an Or from the field, whose {branches} branch ends at the bank"]
    _, built = build_any(tmp_path, text)
    assert picks(built) == {"TB:A LS1:14": 1, "TB:A LS2:14": 1}


def test_a_wire_to_a_cable_core_is_a_field_wire(tmp_path: Path) -> None:
    rail = 'CBL = Cable("CBL", cores=["BN", "BU", "BK"], ends=(MAIN, FIELD))'
    text = drawing("F=Bank(4)", "F1 F2 F3", rail=rail)
    for tag, core in (("F1", "BN"), ("F2", "BU"), ("F3", "BK")):
        text = text.replace(f"wire({side(tag)})", f"wire(CBL.{core}, {side(tag)})")
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert [picks(built)[f"TB:F CBL:{core}"] for core in ("BN", "BU", "BK")] == [1, 2, 3]
