"""The texts of `comment()` on a page: each prints once, beside its own row, and nothing stands on it.

`commented()` puts a comment on every row of a built drawing that can have
one: each `power`, `wire`, `load`, `sense` and `feed`. `faults()` then reads
the pages. It takes the pins of each row from the build, and the place of each
comment from the texts that the page prints. The rules run over the
composed drawings, in each direction of each symbol set.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import count
from typing import TypeAlias

import pytest
from bank_shapes import BANKS
from crossed import cross
from pinned_shapes import PINNED
from test_build import TUMBLER
from test_contact_list import LISTS, lines_of
from test_contact_list import room_faults as list_faults
from test_label_room import COMPOSED, build
from ways import WAYS, sized

import ferrule
from ferrule import fonts
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
)
from ferrule.findings import Finding
from ferrule.flow import LEVEL
from ferrule.frame import Frame
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, Grid, fixed_tracks
from ferrule.grid.comments import narrowest
from ferrule.grid.compose import grid
from ferrule.grid.joined import rows_joined
from ferrule.grid.layers import AtComment
from ferrule.grid.nets import check_pages
from ferrule.grid.page import Package, Page, package
from ferrule.grid.place import overlaps, wires
from ferrule.scene import Box, Text
from ferrule.style import PRESETS, Style

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *

Project("Comments")
P, N = Rail.supply("P", "N")
"""

THREE_LINES = "the pump runs while the tank has water and no operator holds the stop button in"
ONE_WORD = "W" * 60
# Too long for the room that a row has anyway, beside a ladder row and under a path.
LONG = " ".join([THREE_LINES] * 3) + " with the overtemperaturealarmcontactofthedrive closed"

TEXTS: dict[str, Callable[[int], str]] = {
    "short": lambda n: f"row {n}",
    "three lines": lambda n: f"{n} {THREE_LINES}",
    "one long word": lambda n: f"{n}{ONE_WORD}",
    "every second row": lambda n: f"{n} {THREE_LINES}" if n % 2 else "",
}
"""What `commented()` writes on row *n*. Each text of a drawing differs from the others."""


def commented(built: BuiltProject, text: Callable[[int], str]) -> BuiltProject:
    """Return *built* with a comment on every row that can have one."""
    number = count(1)

    def on(item: BuiltPower | BuiltRow | BuiltEnd) -> BuiltPower | BuiltRow | BuiltEnd:
        said = text(next(number))
        if isinstance(item, BuiltEnd):
            return replace(item, comment=said)
        return replace(item, comment=said, body=tuple(on(each) for each in item.body))

    sheets = []
    for sheet in built.sheets:
        blocks = [on(block) for block in sheet.blocks]
        sheets.append(replace(sheet, blocks=tuple(b for b in blocks if isinstance(b, BuiltPower))))
    return replace(built, sheets=tuple(sheets))


@dataclass(frozen=True)
class Printed:
    """One comment on a page: its entry, the track that it hangs on, and its lines of text."""

    page: Page
    entry: int
    track: int
    text: str
    lines: tuple[Text, ...]

    def box(self) -> Box:
        """Return the box around the lines."""
        boxes = [fonts.box(line, self.page.placed.style) for line in self.lines]
        x, y = min(b.x for b in boxes), min(b.y for b in boxes)
        right, foot = max(b.x + b.w for b in boxes), max(b.y + b.h for b in boxes)
        return Box(x, y, right - x, foot - y)


def printed(page: Page) -> list[Printed]:
    """Return each comment of *page*."""
    found = []
    for put in page.placed.puts:
        entry = page.placed.entries[put.entry]
        if isinstance(entry.at, AtComment):
            found.append(Printed(page, put.entry, entry.at.track, entry.text, put.texts))
    return found


def wanted(built: BuiltProject) -> Counter[str]:
    """Return the text of each comment of *built*."""

    def inside(item: BuiltPower | BuiltRow | BuiltEnd) -> list[str]:
        body = () if isinstance(item, BuiltEnd) else item.body
        return [*([item.comment] if item.comment else []), *(c for b in body for c in inside(b))]

    return Counter(c for sheet in built.sheets for block in sheet.blocks for c in inside(block))


Item: TypeAlias = BuiltPower | BuiltRow | BuiltEnd


def items(built: BuiltProject) -> dict[str, Item]:
    """Return each block, row and end of *built* that has a comment, by the text of the comment."""

    def inside(item: Item) -> list[Item]:
        return [item, *(b for each in getattr(item, "body", ()) for b in inside(each))]

    every = [i for sheet in built.sheets for block in sheet.blocks for i in inside(block)]
    return {item.comment: item for item in every if item.comment}


def ends_met(built: BuiltProject) -> dict[str, list[Item]]:
    """Return the row around each end that names the same pins as another end of its sheet, by its comment.

    The page can join two such rows and draw the pins once
    (`ferrule.grid.joined`). The comment of the end then stands by the
    symbols of its own row. A sheet where no rows join has none.
    """
    found: dict[str, list[Item]] = {}
    for sheet in built.sheets:
        if rows_joined(built, sheet.number) is built:
            continue
        held: dict[frozenset[str], list[tuple[BuiltEnd, Item]]] = {}

        def note(item: Item, held: dict[frozenset[str], list[tuple[BuiltEnd, Item]]]) -> None:
            for each in getattr(item, "body", ()):
                if isinstance(each, BuiltEnd):
                    parts = [r for r in refs(each) if isinstance(r, BuiltPartRef | BuiltBankRef)]
                    pins = frozenset(str(p.pin) for r in parts for line in r.pins for p in line)
                    held.setdefault(pins, []).append((each, item))
                note(each, held)

        for block in sheet.blocks:
            note(block, held)
        for pins, ends in held.items():
            if len(pins) > 1 and len(ends) > 1:
                found |= {end.comment: [row] for end, row in ends if end.comment}
    return found


def refs(item: Item | BuiltItem) -> list[BuiltItem]:
    """Return each part, rail and named point in *item*: in its header, its sources and its body."""
    match item:
        case BuiltPower():
            held: tuple[Item | BuiltItem, ...] = (*item.sources, *item.body)
        case BuiltRow():
            held = (*item.items, *item.body)
        case BuiltEnd():
            held = (item.item,)
        case BuiltLines():
            held = item.places
        case BuiltBranches():
            held = item.items
        case _:
            return [item]
    return [ref for each in held for ref in refs(each)]


def draws(page: Page, track: int, item: Item) -> bool:
    """Say whether *page* draws a pin of *item* on *track*."""
    parts = [r for r in refs(item) if isinstance(r, BuiltPartRef | BuiltBankRef | BuiltGround)]
    pins = {str(at.pin) for ref in parts for line in ref.pins for at in line}
    cells = page.placed.grid.cells.items()
    return any(pins & {str(p.pin) for p in cell.ports} for (t, _), cell in cells if t == track)


def starts(page: Page, track: int, item: Item) -> bool:
    """Say whether *page* draws a symbol on *track* that *item* can start with.

    That is a pin of the item, a name that it writes, or a part that the
    build found no pins for. A piece that ferrule adds before a load or an
    input, such as the end of a cable, counts too.
    """
    grid, held = page.placed.grid, refs(item)
    tags = {ref.device for ref in held if isinstance(ref, BuiltPartRef | BuiltBankRef)}
    # A block can start at the name of a supply's output too, and that output is a part.
    named = isinstance(item, BuiltPower) or any(
        isinstance(ref, BuiltRailRef | BuiltPointRef) for ref in held
    )
    kinds = {"derived", *(NAME_KINDS - CUT_KINDS if named else ())}
    on = [cell for (t, _), cell in grid.cells.items() if t == track and cell.glyph is not None]
    glyphs = [(cell, grid.glyphs[cell.glyph]) for cell in on if cell.glyph is not None]
    return draws(page, track, item) or any(
        glyph.kind in kinds or (glyph.device in tags and not cell.ports) for cell, glyph in glyphs
    )


def plain(text: str) -> str:
    """Return *text* without its spaces and line breaks, which a break into lines changes."""
    return "".join(text.split())


def own_tracks(grid: Grid, said: Printed) -> range:
    """Return the tracks of the smallest block, row or end of *grid* that has the comment *said*."""
    held = [
        range(r.track, r.stop)
        for r in grid.ranges
        if r.comment == said.text and r.track <= said.track < r.stop
    ]
    return min(held, key=len)


def paths(page: Page) -> dict[int, float]:
    """Return the place of each line of *page* that is no name over a rail and no mark of a page cut."""
    grid = page.placed.grid
    lined = {t for (t, _), cell in grid.cells.items() if set("EW") & {*cell.sides}}
    inked = lined | {t for (t, _), cell in grid.cells.items() if cell.glyph is not None}
    return {
        t: page.placed.tracks[t].at
        for t in sorted(inked)
        if t in lined or grid.tracks[t].kind not in ("head", "names", "arrows")
    }


def past_halfway(page: Page, said: Printed, top: int, end: int) -> bool:
    """Say whether *said* reaches past halfway from the tracks *top* to *end* to the next path on a side.

    One long word may do that. The comment of a block can stand by the name over its rail.
    """
    style, lines = page.placed.style, paths(page)
    here = page.placed.tracks[said.track].at
    own = sorted({here, *(at for t, at in lines.items() if top <= t <= end)})
    _, _, first, last = style.circuits.spans(said.box())
    if last - first <= narrowest([said.text], style) + 0.01:
        return False
    before = [at for t, at in lines.items() if t < top]
    after = [at for t, at in lines.items() if t > end]
    return (bool(before) and first < (before[-1] + own[0]) / 2) or (
        bool(after) and last > (own[-1] + after[0]) / 2
    )


def faults(built: BuiltProject, pages: Package, style: Style) -> list[str]:
    """Return each comment that is missing, repeated, by another row, on other ink or out of the room."""
    found: list[str] = []
    said = [each for page in pages.pages for each in printed(page)]
    left = [f.problem for f in pages.findings if f.code == "comment-not-drawn"]
    for text, n in wanted(built).items():
        prints = sum(1 for each in said if each.text == text)
        unprinted = sum(1 for problem in left if f'"{text}"' in problem)
        if prints + unprinted != n:
            found.append(f"{text!r} prints {prints} times, and {unprinted} warnings name it")
    flow, room = style.circuits, Frame(style).rows
    owner, row_of = items(built), ends_met(built)
    for page in pages.pages:
        put, here = page.placed, printed(page)
        mine = {each.entry for each in here}
        found += [
            f"page {page.label}: {each.text.text!r} stands on something"
            for each in overlaps(put)
            if mine & {each.entry, each.other}
        ]
        # What a comment must stay clear of: every wire, symbol, figure, list and other comment.
        others = [box for box, _, _ in wires(put)] + [sym.box for sym in put.glyphs]
        others += [figure.ink for figure in page.figures]
        others += [box for line in lines_of(page) for box in line.ink(style)]
        fixed = fixed_tracks(put.grid)
        inked = {
            t
            for (t, _), c in put.grid.cells.items()
            if c.glyph is not None or set("EW") & {*c.sides}
        }
        across, along = put.grid.piece
        sheet = page.label.partition(".")[0]
        # The pages that hold the start of the same lines.
        before = [
            p
            for p in pages.pages
            if p.label.partition(".")[0] == sheet
            and p.placed.grid.piece[0] == across
            and p.placed.grid.piece[1] < along
        ]
        firsts: dict[int, float] = {}
        for k, each in enumerate(here):
            box = each.box()
            name = f"page {page.label}: {each.text!r}"
            if plain("".join(line.text for line in each.lines)) != plain(each.text):
                found.append(f"{name} prints other words")
            near = [other.box() for other in here[k + 1 :]]
            if any(box.meets(other) for other in (*others, *near)):
                found.append(f"{name} stands on other ink")
            inside = room.x <= box.x and box.x + box.w <= room.x + room.w + 0.01
            inside = inside and room.y <= box.y and box.y + box.h <= room.y + room.h + 0.01
            if not inside:
                found.append(f"{name} leaves the room")
            # The page draws a symbol of the row on the comment's track, and no page before it does.
            own = [owner[each.text], *row_of.get(each.text, [])]
            if not any(starts(page, each.track, item) for item in own):
                found.append(f"{name} stands by a track with no symbol of its row")
            if any(draws(p, each.track, owner[each.text]) for p in before):
                found.append(f"{name} stands on a page after the start of its row")
            # It stands by its own line: past the line before it, and before the line after it.
            top = bottom = each.track
            while fixed[top]:
                top -= 1
            while bottom + 1 < len(fixed) and fixed[bottom + 1]:
                bottom += 1
            _, _, first, last = flow.spans(box)
            # Under an upright path, it may pass the lines of the branches of its own row.
            end = bottom if flow == LEVEL else max(bottom, *own_tracks(put.grid, each))
            if any(first < put.tracks[t].at for t in inked if t < top):
                found.append(f"{name} reaches the row before")
            if any(last > put.tracks[t].at for t in inked if t > end):
                found.append(f"{name} reaches the row after")
            if flow != LEVEL and past_halfway(page, each, top, end):
                found.append(f"{name} reaches past halfway to the next path")
            # The first comment of a row stands at its line. The others stand under that one.
            if top not in firsts:
                firsts[top] = flow.spans(box)[0]
                if first > put.tracks[bottom].at + style.types["note"].size:
                    found.append(f"{name} stands off its row")
        if len({round(first, 6) for first in firsts.values()}) > 1:
            found.append(f"page {page.label}: the comments start at {sorted(firsts.values())}")
    return found


@pytest.mark.parametrize(
    ("text", "way", "said"), cross(COMPOSED, {n: n for n in WAYS}, {n: n for n in TEXTS})
)
def test_a_comment_on_each_row_of_a_composed_drawing(text: str, way: str, said: str) -> None:
    """Each comment prints once, on the page where its row starts, clear of all else."""
    built, style = commented(build(text), TEXTS[said]), WAYS[way]
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert list_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LISTS)
def test_the_comments_stand_past_the_contact_lists(name: str, way: str) -> None:
    """A coil with a long list and a long comment has room for both."""
    built, style = commented(build(LISTS[name]), TEXTS["three lines"]), WAYS[way]
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert list_faults(pages, style) == []
    for page in pages.pages:
        lists = [box for line in lines_of(page) for box in line.ink(style)]
        ends = [style.circuits.spans(box)[1] for box in lists]
        for each in printed(page):
            assert style.circuits.spans(each.box())[0] > max(ends, default=0.0)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LISTS)
def test_the_comments_have_room_when_the_lists_print_no_pictures(name: str, way: str) -> None:
    built = commented(build(LISTS[name]), TEXTS["three lines"])
    style = replace(WAYS[way], contact_images="off")
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert list_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LISTS)
def test_a_style_can_put_the_comments_before_the_rows(name: str, way: str) -> None:
    """`Style.comments` = "start" is the left of a level page and the head of an upright one."""
    built = commented(build(LISTS[name]), TEXTS["three lines"])
    style = replace(WAYS[way], comments="start")
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert list_faults(pages, style) == []
    for page in pages.pages:
        first = page.placed.columns[0].start
        for each in printed(page):
            assert style.circuits.spans(each.box())[1] < first


@pytest.mark.parametrize("way", WAYS)
def test_a_comment_on_each_row_of_tumbler(way: str) -> None:
    built = commented(ferrule.build(ferrule.record(TUMBLER)), TEXTS["three lines"])
    style = WAYS[way]
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert list_faults(pages, style) == []


SWITCHED = """\
from ferrule.hardware.automationdirect import C0_10DD2E_D
with Location("Main"):
    LS = [LimitSwitch(f"LS{k}", f"Guard {k}") for k in range(1, 21)]
    L1 = PilotLight("L1")
    L2 = PilotLight("L2")
    TB = Strip("TB", T=Terminals(2, wires=4))
    PLC1 = C0_10DD2E_D("PLC1")
with Sheet("Guards"):
    with power(P, ret=N):
"""
FIRST_ITEMS = {
    "a load": """\
        comment("LS1")
        with wire(*LS):
            comment("L1")
            load(L1)
            comment("L2")
            load(L2)
""",
    "a sense": """\
        comment("LS1")
        with wire(*LS):
            comment("PLC1")
            sense(PLC1.x[1])
""",
    "a feed": """\
        comment("LS1")
        with wire(*LS):
            comment("TB")
            feed(TB[1])
        with wire(TB[1]): load(L1)
""",
    "a nested wire": """\
        comment("LS1")
        with wire(*LS[:10]):
            comment("LS11")
            with wire(*LS[10:]):
                load(L1)
            comment("L2")
            load(L2)
""",
    "three deep": """\
        comment("LS1")
        with wire(*LS[:7]):
            comment("LS8")
            with wire(*LS[7:14]):
                comment("LS15")
                with wire(*LS[14:]):
                    comment("L1")
                    load(L1)
""",
}
"""Rows with an item that starts partway along the line. Each comment is the tag of the first part of its row."""
SIZES = {"17 x 11": (1224, 792), "8.5 x 11": (612, 792), "11 x 8.5": (792, 612)}


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", FIRST_ITEMS)
def test_the_comment_of_a_first_item_stands_on_the_page_of_that_item(
    name: str, way: str, size: str
) -> None:
    """A cut goes through the line, and the item is on a page after the start of the line."""
    wide, high = SIZES[size]
    built = build(HEAD + SWITCHED + FIRST_ITEMS[name])
    style = sized(WAYS[way], wide, high)
    pages = package(built, style)
    assert faults(built, pages, style) == []
    said = [(page, each) for page in pages.pages for each in printed(page)]
    assert Counter(each.text for _, each in said) == wanted(built)
    for page, each in said:
        glyphs = page.placed.grid.glyphs
        assert each.text in {g.device for g in glyphs if g.track == each.track}
    assert len({page.label for page, _ in said}) > 1


GUARDS = "The guards of the whole line are closed and the key switch is on"


@pytest.mark.parametrize("way", ["iec", "us-upright"])
def test_a_track_that_draws_nothing_on_a_page_takes_no_room_from_a_comment(way: str) -> None:
    """The second load is on the next page. The comment has the same lines with it and without it."""
    found = []
    for loads in ("load(L1)", "load(L1); load(L2)"):
        row = f"        comment({GUARDS!r})\n        with wire(*LS): {loads}\n"
        pages = package(build(HEAD + SWITCHED + row), WAYS[way]).pages
        ((each,), *others) = (printed(page) for page in pages)
        assert others and not any(others)
        found.append([line.text for line in each.lines])
    assert found[0] == found[1] and len(found[0]) == 2


def rows(n: int, comment: Callable[[int], str | None]) -> BuiltProject:
    """Return a drawing of one block of *n* loads, with *comment* on each load that it returns a text for."""
    lines = []
    for k in range(1, n + 1):
        said = comment(k)
        lines += [f"        comment({said!r})"] if said is not None else []
        lines += [f"        load(L{k})"]
    lamps = "\n".join(f'    L{k} = PilotLight("L{k}")' for k in range(1, n + 1))
    text = f'{HEAD}with Location("Main"):\n{lamps}\nwith Sheet("One"):\n    with power(P, ret=N):\n'
    return build(text + "\n".join(lines) + "\n")


BELT = "The belt runs while the guard is closed and nobody holds the stop button in"
UPRIGHT_WAYS = ["iec", "us-upright"]


def widest(said: Printed) -> float:
    """Return the width of *said*, across the lines of its page."""
    _, _, first, last = said.page.placed.style.circuits.spans(said.box())
    return last - first


@pytest.mark.parametrize("side", ["end", "start"])
@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_a_comment_ends_halfway_to_a_path_that_has_no_comment(way: str, side: str) -> None:
    """The comments of paths 2 and 4 break into the lines that they have when each path has one."""
    style = replace(WAYS[way], comments=side)
    found = []
    for built in (rows(5, lambda k: BELT if k % 2 == 0 else None), rows(5, lambda k: BELT)):
        (page,) = package(built, style).pages
        at = paths(page)
        said = {each.track: each for each in printed(page)}
        second, fourth = sorted(at)[1], sorted(at)[3]
        for track in (second, fourth):
            assert not past_halfway(page, said[track], track, track)
        found.append([[line.text for line in said[t].lines] for t in (second, fourth)])
    assert found[0] == found[1]


@pytest.mark.parametrize("side", ["end", "start"])
@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_the_comment_of_the_last_path_gets_no_more_than_the_path_before_it_leaves(
    way: str, side: str
) -> None:
    style = replace(WAYS[way], comments=side)
    (page,) = package(rows(3, lambda k: BELT if k == 3 else None), style).pages
    ((said,), at) = (printed(page), [*paths(page).values()])
    assert len(said.lines) > 1 and widest(said) <= at[2] - at[1]


SEALED = """\
with Location("Main"):
    PB1, R1 = Pushbutton("PB1", contacts="NO"), ControlRelay("R1")
    L1, L2, L3 = PilotLight("L1"), PilotLight("L2"), PilotLight("L3")
with Sheet("One"):
    with power(P, ret=N):
        comment({0!r})
        {1}
        load(L2)
        load(L3)
"""


@pytest.mark.parametrize("side", ["end", "start"])
@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_the_branches_of_a_row_are_one_path_with_it(way: str, side: str) -> None:
    """A comment ends halfway past the seal-in contact, and passes under the line of that contact."""
    style = replace(WAYS[way], comments=side)
    found = []
    for row in ("with wire(PB1): load(R1)", "with wire(Or(PB1, R1)): load(R1)"):
        built = build(HEAD + SEALED.format(BELT, row))
        pages = package(built, style)
        assert faults(built, pages, style) == []
        ((said,), at) = (printed(pages.pages[0]), [*paths(pages.pages[0]).values()])
        found.append((widest(said), at[1] - at[0]))
    (alone, pitch), (sealed, branch) = found
    assert alone <= pitch
    assert branch < sealed


@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_a_page_cut_inside_a_row_leaves_the_comment_its_width(way: str) -> None:
    """The comment of a row with 40 loads has the lines that it has over 3 loads."""
    found = []
    for n in (3, 40):
        lamps = "\n".join(f'    L{k} = PilotLight("L{k}")' for k in range(1, n + 1))
        loads = "; ".join(f"load(L{k})" for k in range(1, n + 1))
        built = build(
            f'{HEAD}with Location("Main"):\n    LS1 = LimitSwitch("LS1")\n{lamps}\n'
            f'with Sheet("One"):\n    with power(P, ret=N):\n'
            f"        comment({BELT!r})\n        with wire(LS1): {loads}\n"
        )
        pages = package(built, WAYS[way])
        assert faults(built, pages, WAYS[way]) == []
        found.append(pages.pages)
    short, cut = found
    assert len(short) == 1 and len(cut) > 1
    ((one,), (other,)) = (printed(short[0]), printed(cut[0]))
    assert [line.text for line in one.lines] == [line.text for line in other.lines]
    first, second = [*paths(cut[0]).values()][:2]
    assert widest(other) > second - first


@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_two_comments_at_one_track_have_the_width_of_the_shorter_path(way: str) -> None:
    """The outer comment is on a row of two loads, and the inner one on the first load."""
    text = f"""\
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    L1, L2, L3 = PilotLight("L1"), PilotLight("L2"), PilotLight("L3")
with Sheet("One"):
    with power(P, ret=N):
        load(L3)
        comment("outer {BELT}")
        with wire(LS1):
            comment("inner {BELT}")
            load(L1)
            load(L2)
"""
    (page,) = package(build(HEAD + text), WAYS[way]).pages
    outer, inner = printed(page)
    assert outer.track == inner.track
    assert not any(past_halfway(page, each, each.track, each.track) for each in (outer, inner))


@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_a_long_word_stays_clear_of_the_spare_core_beside_its_row(way: str) -> None:
    """The cores of a cable stand a fixed space apart, and the spare one is in no row."""
    word = "Overtemperaturealarmcontact"
    built = build(f"""\
{HEAD}PANEL, FIELD = Location("Panel"), Location("Field")
CBL1 = Cable("CBL1", cores=6, ends=(PANEL, FIELD))
with FIELD:
    LS1, LS2, L1 = LimitSwitch("LS1"), LimitSwitch("LS2"), PilotLight("L1")
with Sheet("One"):
    with power(P, ret=N):
        comment("{word}")
        with wire(LS1, Or(CBL1[1], CBL1[2]), LS2): load(L1)
""")
    assert faults(built, package(built, WAYS[way]), WAYS[way]) == []


@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_a_row_on_the_track_of_the_names_of_a_block_is_a_path(way: str) -> None:
    """The motor starts on rails of its own. Their names share a track with the row beside it."""
    built = build(
        PINNED["an Or of one-line branches beside a motor on rails of its own, issue 235"]
    )
    rows = len(items(commented(built, str)))
    for k in range(1, rows + 1):
        only = commented(built, lambda n, k=k: THREE_LINES if n == k else "")
        assert faults(only, package(only, WAYS[way]), WAYS[way]) == []


@pytest.mark.parametrize("way", UPRIGHT_WAYS)
def test_a_long_word_has_room_past_halfway(way: str) -> None:
    """The word stays whole, and the comment beside it gets out of its way."""
    word = "Overtemperaturealarmcontact"
    built = rows(3, lambda k: {1: BELT, 2: word}.get(k))
    pages = package(built, WAYS[way])
    assert faults(built, pages, WAYS[way]) == []
    assert [line.text for line in printed(pages.pages[0])[1].lines] == [word]


@pytest.mark.parametrize("way", WAYS)
def test_a_page_cut_counts_the_room_of_the_comments(way: str) -> None:
    """Rows with a comment of many lines go onto more pages than the same rows with none."""
    style = WAYS[way]
    built, bare = rows(40, lambda k: f"{k} {LONG}"), rows(40, lambda k: None)
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert len(pages.pages) > len(package(bare, style).pages) > 1
    assert min(len(each.lines) for page in pages.pages for each in printed(page)) >= 2
    assert "page-crowded" not in {f.code for f in pages.findings}


@pytest.mark.parametrize("way", WAYS)
def test_an_error_that_only_the_comments_cause_names_the_comments(way: str) -> None:
    """No sheet has room for a comment of 100 lines. The row has room without it."""
    style = WAYS[way]
    assert "error" not in {f.level for f in package(rows(2, lambda k: None), style).findings}
    built = rows(2, lambda k: "\n".join(["a line"] * 100) if k == 1 else None)
    errors = [f for f in package(built, style).findings if f.level == "error"]
    assert errors
    for error in errors:
        assert "comment()" in error.problem and error.hint == "make the text shorter"


@pytest.mark.parametrize("way", WAYS)
def test_an_error_that_the_comments_do_not_cause_keeps_its_own_words(way: str) -> None:
    """The `Or` of 90 branches has no room on a sheet, with the long comment and without it."""
    names = [f"X{k}" for k in range(1, 91)]
    text = (
        HEAD
        + 'with Location("Main"):\n'
        + "".join(f'    {name} = LimitSwitch("{name}")\n' for name in names)
        + '    A1, A2 = PilotLight("A1"), PilotLight("A2")\n'
        + 'with Sheet("One"):\n    with power(P, ret=N):\n'
        + f"        with wire(Or({', '.join(names)})): load(A1)\n"
    )
    long = "\n".join(["a line"] * 100)
    bare = package(build(text + "        load(A2)\n"), WAYS[way]).findings
    built = build(text + f"        comment({long!r})\n        load(A2)\n")
    errors = [f.problem for f in package(built, WAYS[way]).findings if f.level == "error"]
    own = {problem for problem in errors if "comment()" not in problem}
    assert own and own <= {f.problem for f in bare if f.level == "error"}
    assert len(own) < len(errors)


LETTER = {name: sized(PRESETS[name], 612, 792) for name in ("us", "iec")}
"""The styles of the drawings of issue 410, on pages 8.5 inches wide and 11 inches high."""


def beside_a_card(first: str = "", last: str = "", branches: int = 0) -> str:
    """Return the drawing of issue 410, whose rows end on a PLC. The PLC has a figure on some pages.

    *first* is the comment of the first row, and *last* that of the last
    input. Each has a line of its own, also when it is empty, so a row has
    the same line number in each drawing. With *branches*, one more row has
    an `Or` of that many contacts.
    """
    first, last = (f"comment({text!r})" if text else "# no comment" for text in (first, last))
    names = [f"B{k}" for k in range(1, branches + 1)]
    more = "".join(f'    {name} = LimitSwitch("{name}")\n' for name in names)
    row = f"        with wire(Or({', '.join(names)})): load(L20)\n" if names else ""
    return f"""\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1")
    S = {{n: LimitSwitch(f"S{{n}}", f"Guard {{n}}") for n in range(1, 48)}}
    L13, L19, L20 = PilotLight("L13"), PilotLight("L19"), PilotLight("L20")
{more}with Sheet("S"):
    with power(P, ret=N):
        {first}
        with wire(S[2], S[3], Or(S[4], S[5]), S[6], S[7], S[8], S[9], S[10]):
            load(L13)
            with wire(S[14], S[15], S[16], S[17]):
                load(L19)
                with wire(S[20], S[21], Or(S[22], And(S[23], S[24]))):
                    sense(PLC1.x[1])
        with wire(S[28], S[29], Or(S[30], S[31]), S[32], S[33], Or(S[34], S[35])):
            sense(PLC1.x[2])
    with power(P, ret=N):
        with wire(S[44], S[45], S[46], S[47]):
            {last}
            sense(PLC1.x[3])
{row}"""


def errors_of(pages: Package) -> list[Finding]:
    return [f for f in pages.findings if f.level == "error"]


@pytest.mark.parametrize("name", LETTER)
def test_a_comment_beside_a_plc_figure_adds_no_page(name: str) -> None:
    """The room for a figure follows the rows that draw the PLC, whatever numbers their pages get.

    On an upright page one row of the drawing is too long for a sheet, with a
    comment and without one.
    """
    bare = package(build(beside_a_card()), LETTER[name])
    assert len(bare.pages) == {"us": 9, "iec": 5}[name]
    own = [(f.where.line, f.problem) for f in errors_of(bare)]
    assert [("comment()" in problem) for _, problem in own] == {"us": [], "iec": [False]}[name]
    for first, last in (("", "PLC1|50"), ("the guards", "PLC1|50"), ("", THREE_LINES)):
        pages = package(build(beside_a_card(first, last)), LETTER[name])
        assert len(pages.pages) == len(bare.pages)
        assert [(f.where.line, f.problem) for f in errors_of(pages)] == own
        texts = [each.text for page in pages.pages for each in printed(page)]
        assert texts == [text for text in (first, last) if text]


@pytest.mark.parametrize("name", LETTER)
def test_a_drawing_with_two_causes_names_both(name: str) -> None:
    """The `Or` of 90 branches is too long for a sheet, and so is the comment on another row."""
    text = beside_a_card(last="the first line\n" + "a line\n" * 99, branches=90)
    pages = package(build(text), LETTER[name])
    ((where, problem),) = [
        (f.where, f.problem) for f in errors_of(pages) if "comment()" in f.problem
    ]
    (page,) = [page for page in pages.pages if printed(page)]
    assert '"the first line..."' in problem and problem.endswith(f"sheet {page.label}")
    lines = text.splitlines()
    assert lines[where.line - 1].strip() == "sense(PLC1.x[3])"
    own = [f for f in errors_of(pages) if "comment()" not in f.problem]
    assert any("Or(B1, B2" in lines[f.where.line - 1] for f in own)


@pytest.mark.parametrize("way", WAYS)
def test_an_error_that_several_comments_cause_names_the_longest(way: str) -> None:
    """The block, its row and its load each have a comment. A sheet has no room for two of the comments."""
    block, row, end = (
        f"{name}\n" + "a line\n" * n for name, n in (("a", 80), ("b", 81), ("c", 80))
    )
    built = build(f"""\
{HEAD}with Location("Main"):
    LS1, L1 = LimitSwitch("LS1"), PilotLight("L1")
with Sheet("One"):
    comment({block!r})
    with power(P, ret=N):
        comment({row!r})
        with wire(LS1):
            comment({end!r})
            load(L1)
""")
    error, *_ = errors_of(package(built, WAYS[way]))
    assert error.problem == (
        "the texts of comment() take so much room that the rows here don't fit on sheet 2."
        ' The longest text is "b..."'
    )


def test_the_only_comment_of_a_sheet_is_named_on_each_page_that_it_makes_too_wide() -> None:
    """The comment parts the two rows. The names of the switches then reach past both pages."""
    wide = "Overtemperature" * 8
    text = f"""\
{HEAD}with Location("Main"):
    S1, S2 = LimitSwitch("S1", {wide!r}), LimitSwitch("S2", {wide!r})
    L1, L2 = PilotLight("L1"), PilotLight("L2")
with Sheet("One"):
    with power(P, ret=N):
        {{said}}
        with wire(S1): load(L1)
        with wire(S2): load(L2)
"""
    bare = package(build(text.format(said="# no comment")), LETTER["us"])
    assert len(bare.pages) == 1 and errors_of(bare) == []
    said = "\n".join(["tall"] * 30)
    built = build(text.format(said=f"comment({said!r})"))
    here, there = errors_of(package(built, LETTER["us"]))
    lines = text.splitlines()
    for error in (here, there):
        assert lines[error.where.line - 1].strip() == "with wire(S1): load(L1)"
        assert 'the text "tall..." of comment() at this row' in error.problem
        assert error.hint == "make the text shorter"
    assert "on another sheet" in there.problem and "on another sheet" not in here.problem


@pytest.mark.parametrize("way", WAYS)
def test_a_page_with_no_comment_has_no_room_for_one(way: str) -> None:
    """The last load has a comment. The other pages draw as they do in a drawing with none."""
    style = WAYS[way]
    pages = package(rows(60, lambda k: "the last" if k == 60 else None), style).pages
    bare = package(rows(60, lambda k: None), style).pages
    assert len(pages) == len(bare) > 1
    assert printed(pages[-1]) and not any(printed(page) for page in pages[:-1])
    for a, b in zip(pages[:-1], bare[:-1], strict=True):
        assert (a.placed.columns, a.placed.tracks, a.placed.puts) == (
            b.placed.columns,
            b.placed.tracks,
            b.placed.puts,
        )


def lines(text: str, way: str = "us") -> list[str]:
    """Return the lines that a page prints for the comment *text* on the only row."""
    (page,) = package(rows(1, lambda k: text), WAYS[way]).pages
    return [line.text for each in printed(page) for line in each.lines]


@pytest.mark.parametrize("way", WAYS)
def test_a_comment_prints_as_the_author_typed_it(way: str) -> None:
    assert lines("Pump  running", way) == ["Pump  running"]
    assert lines("Pump running\n  while the door is shut", way) == [
        "Pump running",
        "  while the door is shut",
    ]
    assert lines("first\n\nlast", way) == ["first", "last"]
    assert lines("  ", way) == []


@pytest.mark.parametrize("way", WAYS)
def test_a_long_word_breaks_only_when_no_line_can_hold_it(way: str) -> None:
    style = WAYS[way]
    found = lines(ONE_WORD, way)
    assert len(found) > 1 and "".join(found) == ONE_WORD
    assert all(fonts.text_width(line, "note", style) <= style.comment_width for line in found)
    assert lines("Overtemperature alarm contact", way)[0].split()[0] == "Overtemperature"


def test_a_comment_is_level_with_its_row_on_a_level_page_and_centered_under_it_on_an_upright_one() -> (
    None
):
    for way, style in WAYS.items():
        (page,) = package(rows(3, lambda k: "Pump running" if k == 2 else None), style).pages
        ((each,), put) = (printed(page), page.placed)
        box, line = each.box(), put.tracks[each.track].at
        middle = box.y + box.h / 2 if style.circuits == LEVEL else box.x + box.w / 2
        assert middle == pytest.approx(line, abs=1.0), way
        # A comment has the size and the weight of a description.
        assert style.types["note"] == style.types["description"]


def test_a_comment_on_a_row_that_no_page_draws_gets_a_warning() -> None:
    """The header of the second row draws the terminal, so the feed of it draws nothing."""
    text = """\
with Location("Main"):
    TB = Strip("TB", T=Terminals(1, wires=4))
    L1 = PilotLight("L1")
with Sheet("One"):
    with power(P, ret=N):
        comment("said of nothing")
        feed(TB[1])
        with wire(TB[1]): load(L1)
"""
    built = build(HEAD + text)
    pages = package(built)
    (warning,) = [f for f in pages.findings if f.code == "comment-not-drawn"]
    assert warning.level == "warning" and '"said of nothing"' in warning.problem
    assert (HEAD + text).splitlines()[warning.where.line - 1].strip() == "feed(TB[1])"
    assert warning.hint.startswith("another row draws the same terminal")
    assert not any(printed(page) for page in pages.pages)


def test_a_comment_on_a_feed_of_the_bank_that_its_block_starts_from_says_that_no_wire_ends_there() -> (
    None
):
    """No row draws the terminal on sheet Two, so the hint names no other row that does."""
    text = """\
with Location("Main"):
    TB = Strip("TB", A=Bank(6))
    L1 = PilotLight("L1")
with Sheet("One"):
    with power(P, ret=N):
        feed(TB[1])
        load(L1)
with Sheet("Two"):
    comment("said of the block")
    with power(TB[1], ret=N):
        comment("said of the feed")
        feed(TB.A)
"""
    pages = package(build(HEAD + text))
    left = [f for f in pages.findings if f.code == "comment-not-drawn"]
    assert [f.problem.split('"')[1] for f in left] == ["said of the block", "said of the feed"]
    assert all(f.hint.startswith("no wire ends at this row") for f in left)


def page_faults(built: BuiltProject, pages: Package) -> list[tuple[int, str, str]]:
    """Return what the page check finds on each sheet of *pages*."""
    found = []
    for sheet in built.sheets:
        own = [page.placed.grid for page in pages.pages if page.number == sheet.number]
        found += [(sheet.number, f.kind, f.text) for f in check_pages(own, built, sheet) if own]
    return found


def off_its_tracks(found: Grid) -> list[str]:
    """Return each comment of *found* on a track that its block, row or end does not take."""
    tracks = {each.comment: range(each.track, each.stop) for each in found.ranges if each.comment}
    return [
        said
        for (track, _), cell in found.cells.items()
        for said in cell.comments
        if track not in tracks[said]
    ]


@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("name", BANKS)
def test_a_comment_on_each_row_of_a_drawing_with_terminals(name: str, way: str) -> None:
    """Each comment prints once, on a track of its own row, or a warning says that no page draws the row."""
    bare, style = build(BANKS[name]), WAYS[way]
    built = commented(bare, TEXTS["short"])
    pages = package(built, style)
    assert faults(built, pages, style) == []
    assert page_faults(built, pages) == page_faults(bare, package(bare, style))
    for sheet in built.sheets:
        if sheet.blocks:
            assert off_its_tracks(grid(built, sheet)) == []


TERMINALS = """\
with Location("Main"):
    TB = Strip("TB", A=Bank(4))
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
"""
FIRST_SYMBOLS = {
    # TB:2 stands in the first row. The second row taps the line after it, and draws LS1 first.
    "a row from a terminal that another row draws": (
        """\
    with power(P, ret=N):
        comment("first")
        with wire(TB[2]): load(R1)
        comment("second")
        with wire(TB[2], LS1): load(R2)
""",
        {"first": "TB:2", "second": "LS1:13"},
    ),
    "a feed that ends at a terminal": (
        """\
    with power(P, ret=N):
        comment("feed")
        feed(TB.A)
    with power(TB.A, ret=N):
        comment("load")
        load(R1)
""",
        {"feed": "TB:1", "load": "TB:1"},
    ),
    # The only row of the first block starts at TB:3 in the block below, so the page leaves out the
    # name of the first block.
    "a block whose name the page leaves out": (
        """\
    with power(P, ret=N): feed(TB[2])
with Sheet("Two"):
    comment("block")
    with power(TB[3], ret=N):
        with wire(TB[3], LS1): load(R1)
    with power(P, ret=N):
        with wire(TB[3]): load(R2)
""",
        {"block": "LS1:13"},
    ),
    # A block that starts at the bank has its name there, and draws TB:3 too.
    "a block from a bank with a terminal that the block below draws": (
        """\
    with power(P, ret=N): feed(TB[2])
with Sheet("Two"):
    comment("block")
    with power(TB.A, ret=N):
        with wire(TB[3], LS1): load(R1)
    with power(P, ret=N):
        with wire(TB[3]): load(R2)
""",
        {"block": "TB / P"},
    ),
    # The line of the outer row starts at the name TB-4, and only the inner row joins it.
    "a row in a row that starts at a name": (
        """\
    with power(P, ret=N): feed(TB.A)
    with power(TB.A, ret=N):
        comment("outer")
        with wire(TB[4]):
            comment("inner")
            with wire(TB[2], TB[4]): load(R1)
""",
        {"outer": "TB-4", "inner": "TB:2"},
    ),
}
"""Rows from terminals, with the pin or the name of the symbol that each comment belongs to."""


@pytest.mark.parametrize("name", FIRST_SYMBOLS)
def test_a_comment_belongs_to_the_first_symbol_that_its_own_row_draws(name: str) -> None:
    text, want = FIRST_SYMBOLS[name]
    built = build(HEAD + TERMINALS + text)
    found = grid(built, built.sheets[-1])
    symbols = {
        said: str(cell.w.pin or found.glyphs[cell.glyph].text)
        for cell in found.cells.values()
        if cell.comments and cell.w is not None and cell.glyph is not None
        for said in cell.comments
    }
    assert symbols == want
