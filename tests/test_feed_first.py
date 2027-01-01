"""The feed of a bank gets its terminal before the wires that draw from it (terminals.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_field_wires import drawing, landed
from test_strips import build_any
from test_terminals import again, picks
from ways import STYLES

from ferrule.built import BuiltProject
from ferrule.grid.page import package

FEED = "with power(P): feed(TB.F)"
TAGS = "F1 F2 F3 F4 F5 F6"
FULL = '[terminals]\n"TB:F F5:1" = "1"\n"TB:F F6:1" = "1"\n'


def gates(bank: str, name: str = "TB.F", *, feed: str = FEED, feed_last: bool = False) -> str:
    """Return a drawing with six switches in the field, in one `Or` behind the bank *name*."""
    text = drawing(bank, TAGS, "ROWS")
    rows = [
        feed,
        f"with power(P, ret=N), wire({name}, Or({', '.join(f'{tag}.no' for tag in TAGS.split())})): load(R_F1)",
    ]
    if feed_last:
        rows.reverse()
    idle = tuple(f"    R_F{n} = " for n in range(2, 7))
    head = [line for line in text[: text.index("    ROWS")].splitlines() if line[:11] not in idle]
    sheet = [f"    {line}" for row in rows for line in row.splitlines()]
    return "\n".join([*head, *sheet]) + "\n"


def draws_every_wire(built: BuiltProject) -> bool:
    found = [f.code for style in STYLES.values() for f in package(built, style).findings]
    return "page-mismatch" not in found


def too_small(built: BuiltProject) -> bool:
    return "strip-too-small" in {f.code for f in built.findings}


@pytest.mark.parametrize("feed_last", [False, True])
@pytest.mark.parametrize(
    ("size", "want"),
    [
        (6, [1, 2, 3, 4, 5, 6]),
        (5, [1, 2, 3, 4, 5, 2]),
        (4, [1, 2, 3, 4, 2, 3]),
        (3, [1, 2, 3, 2, 3, None]),
    ],
)
def test_the_feed_is_on_the_first_terminal_however_many_wires_leave(
    tmp_path: Path, size: int, want: list[int | None], feed_last: bool
) -> None:
    _, built = build_any(tmp_path, gates(f"F=Bank({size})", feed_last=feed_last))
    got = landed(built)
    assert got.get("P") == 1
    assert [got.get(tag) for tag in TAGS.split()] == want
    assert too_small(built) == (None in want)
    assert draws_every_wire(built)


@pytest.mark.parametrize("feed_last", [False, True])
def test_the_gates_start_beside_the_feed_or_after_it(tmp_path: Path, feed_last: bool) -> None:
    for name, first in (("TB.F", 1), ('TB["2.."]', 2)):
        _, built = build_any(tmp_path, gates("F=Bank(8)", name, feed_last=feed_last))
        want = {tag: n for n, tag in enumerate(TAGS.split(), first)}
        assert landed(built) == {"P": 1, **want}


@pytest.mark.parametrize("feed_last", [False, True])
def test_a_wire_to_another_bank_feeds_that_bank(tmp_path: Path, feed_last: bool) -> None:
    feed = "with power(P):\n    feed(TB.F)\n    with wire(TB.F): feed(TB.G)"
    text = gates("F=Bank(3), G=Bank(3)", feed=feed, feed_last=feed_last)
    _, built = build_any(tmp_path, text)
    assert not too_small(built)
    got = picks(built)
    assert (got["TB:F P"], got["TB:F TB:G"], got["TB:G TB:F"]) == (1, 1, 4)
    # The last two switches go to the bank G, and not the feed.
    assert [got[f"TB:F {tag}:1"] for tag in TAGS.split()] == [2, 3, 2, 3, 4, 5]
    assert draws_every_wire(built)


@pytest.mark.parametrize("feed_last", [False, True])
def test_the_feed_of_a_return_bank_comes_first_too(tmp_path: Path, feed_last: bool) -> None:
    text = drawing("F=Bank(6), G=Bank(3)", TAGS, FEED, "with power(N): feed(TB.G)")
    text = text.replace("ret=N", "ret=TB.G")
    if feed_last:
        text = text.replace("    with power(N): feed(TB.G)\n", "")
        text += "    with power(N): feed(TB.G)\n"
    _, built = build_any(tmp_path, text)
    got = picks(built)
    assert got["TB:G N"] == 7
    returns = [got.get(f"TB:G R{tag}:A2") for tag in TAGS.split()]
    assert returns == [7, 8, 9, 8, 9, None]


def test_the_lock_a_named_terminal_and_a_spare_come_before_the_feed(tmp_path: Path) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    lock.write_text(FULL, encoding="utf-8")
    assert landed(again(tmp_path, gates("F=Bank(4)")))["P"] == 2
    lock.write_text('[terminals]\n"TB:F P" = "3"\n', encoding="utf-8")
    assert landed(again(tmp_path, gates("F=Bank(4)")))["P"] == 3
    lock.unlink()

    _, built = build_any(tmp_path, gates("F=Bank(4)).spare(1"))
    assert landed(built)["P"] == 2

    named = "with power(TB[1], ret=N):\n    with wire(F1.no): load(R_F1)\n    with wire(F2.no): load(R_F2)"
    text = drawing("F=Bank(4)", "F1 F2 F3", FEED, named)
    text = text.replace(
        "        with wire(F1.no): load(R_F1)\n        with wire(F2.no): load(R_F2)\n        with wire(F3.no)",
        "        with wire(F3.no)",
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert landed(built) == {"P": 2, "F3": 2}


def test_several_feeds_take_a_terminal_each(tmp_path: Path) -> None:
    more = "with power(P), wire(F6.no): feed(TB.F)"
    text = drawing("F=Bank(4)", "F1 F2 F3 F4", FEED, more)
    text = text.replace("with FIELD: F1 ", 'with FIELD: F6 = FloatSwitch("F6")\nwith FIELD: F1 ')
    _, built = build_any(tmp_path, text)
    # A feed from the field comes before one from the panel.
    assert landed(built) == {"F6": 1, "P": 2, "F1": 1, "F2": 2, "F3": 3, "F4": 4}
