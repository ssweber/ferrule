"""Break a ladder sheet into the pages that fit above its title band (decisions #156).

`pages(built, sheet, fits)` returns the pages of one sheet. A sheet whose
rows fit is one page. Otherwise the sheet goes on over extra pages, which
print as sheets 4.1, 4.2 and so on. *fits* says whether some blocks fit
on one page. The layout answers it from the heights alone, so this module
knows no sizes.

The blocks go onto the pages in source order:

- A block that fits below the blocks before it goes there.
- A block that does not fit there, and that fits on a page of its own,
  starts the next page. So a block stays whole when it can.
- A block taller than a page starts below the blocks before it and breaks
  between the items of its body. The rest of the block goes on at the top
  of the next page, from the same rails and names.
- A row taller than a page breaks between the rows inside it. The row
  ends at arrows below the part of its body that fits, and the next page
  starts a block from the points of the row's lines. That is the block
  that a user would write with `as` and `power()`. An arrow prints the
  point's wire number when no `as` names the point.
- When the first item of a row's body cannot break below the headers
  around it, the row ends at arrows below its header. Its whole body
  starts the next page, under fewer headers. That item can be a row, or a
  load whose symbol is tall.

The rule holds at any depth. A piece of a block on a later page draws no
part that the page before draws: a block that starts from parts, such as
terminals, goes on from the points of those parts.

A row whose header alone is taller than a page cannot break. Neither can
a block whose sources and first end are taller than a page. Its block
goes on a page of its own, and `Page.tall` names the row or the block.
The layout sets the block aside, with a `row-not-drawn` error for a row
and a `block-too-tall` error for a block.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from ferrule.built import (
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
)
from ferrule.rungs import row_ends, supply_output

# Says whether the blocks of the first list fit on one page. The second list holds the
# sheet's other blocks. A row on the page ends at arrows when one of them starts from its
# lines, and the arrows need room.
Fits = Callable[[Sequence[BuiltPower], Sequence[BuiltPower]], bool]

# What a `ret=` names, as `BuiltPower.ret` holds it.
_Ret = BuiltRailRef | BuiltPointRef | BuiltPartRef | None

# Puts a piece back inside the blocks and rows around it. It returns the top-level block
# that then holds the piece, and the blocks that go on after it on later pages.
_Wrap = Callable[[BuiltPower | BuiltRow], tuple[BuiltPower, list[BuiltPower]]]


@dataclass(frozen=True)
class Page:
    """The blocks, and the pieces of blocks, that one page of a sheet draws.

    `sheet` is the built sheet with only those blocks on it. `extra` is 0
    for the sheet itself, and 1 for the first extra page, which prints as
    4.1. `tall` holds the index of each block on the page that holds a
    row taller than a page, with that row, or with the block when its
    sources alone are taller. The layout sets that block aside.
    """

    sheet: BuiltSheet
    extra: int
    tall: tuple[tuple[int, BuiltPower | BuiltRow], ...] = ()

    @property
    def label(self) -> str:
        """The sheet's number as the page prints it, such as "4" or "4.1"."""
        return label(self.sheet.number, self.extra)


def label(number: int, extra: int) -> str:
    """Return the number that extra page *extra* of sheet *number* prints, such as "4.1"."""
    return f"{number}.{extra}" if extra else str(number)


def pages(built: BuiltProject, sheet: BuiltSheet, fits: Fits) -> list[Page]:
    """Return the pages of *sheet*, in order. A sheet whose blocks fit is one page."""
    if fits(sheet.blocks, ()):
        return [Page(sheet, 0)]
    return _Pager(built, sheet, fits).run()


@dataclass(frozen=True)
class _Cut:
    """The piece of a block or a row that fits on a page, and what goes on after it.

    `head` is the piece. `rest` lists the blocks that the next pages start
    with. `tall` is the row or the block whose header alone is taller than
    a page, when the piece holds one.
    """

    head: BuiltPower | BuiltRow
    rest: list[BuiltPower]
    tall: BuiltPower | BuiltRow | None = None


class _Pager:
    """The pages of one sheet while the blocks go onto them."""

    def __init__(self, built: BuiltProject, sheet: BuiltSheet, fits: Fits) -> None:
        self.sheet = sheet
        self.fits = fits
        self.points = {p.id: p for p in built.points}
        self.ends = row_ends(built, sheet)
        self.pages: list[list[BuiltPower]] = [[]]
        # The blocks that are still to go onto a page.
        self.queue: list[BuiltPower] = []

    def run(self) -> list[Page]:
        self.queue = list(self.sheet.blocks)
        # The row or block that is too tall, by the page and the index of its block there.
        tall: dict[tuple[int, int], BuiltPower | BuiltRow] = {}
        while self.queue:
            block = self.queue.pop(0)
            if self._fit([block]):
                self.pages[-1].append(block)
                continue
            if self.pages[-1]:
                self.pages.append([])
                if self._fit([block]):
                    self.pages[-1].append(block)
                    continue
                # The block is taller than a page, so it starts below the blocks before it.
                self.pages.pop()
            cut = self._split(block, lambda piece: (_power(piece), []), None, not self.pages[-1])
            if cut is None:
                # Nothing of the block fits below the blocks before it.
                self.pages.append([])
                self.queue.insert(0, block)
                continue
            if cut.tall is not None:
                tall[len(self.pages) - 1, len(self.pages[-1])] = cut.tall
            self.pages[-1].append(_power(cut.head))
            self.queue[0:0] = cut.rest
            self.pages.append([])
        found = [blocks for blocks in self.pages if blocks]
        return [
            Page(
                replace(self.sheet, blocks=tuple(blocks)),
                k,
                tuple(
                    (i, row) for (p, i), row in sorted(tall.items(), key=lambda t: t[0]) if p == k
                ),
            )
            for k, blocks in enumerate(found)
        ]

    def _fit(self, blocks: Sequence[BuiltPower], later: Sequence[BuiltPower] = ()) -> bool:
        """Say whether *blocks* fit below the blocks on the last page, before *later* blocks."""
        before = [b for page in self.pages[:-1] for b in page]
        return self.fits([*self.pages[-1], *blocks], [*before, *later, *self.queue])

    def _split(
        self,
        item: BuiltPower | BuiltRow,
        wrap: _Wrap,
        ret: _Ret,
        empty: bool,
    ) -> _Cut | None:
        """Return the largest piece of *item* that fits on the last page, and what goes on after it.

        *wrap* returns the block on the top level that holds a piece of
        *item*, and the blocks that go on after that block. *ret* is the
        `ret=` of the block that *item* is in. *empty* says whether the page
        holds nothing yet. When the first item of the body does not fit,
        the piece breaks inside that item if the page is empty. Otherwise
        the result is None, and the item starts the next page.
        """
        body = item.body
        if isinstance(item, BuiltPower):
            power = item
            ret = item.ret if item.ret is not None else ret

            def head(part: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]) -> BuiltPower | BuiltRow:
                return replace(power, body=part)

            def rest(part: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]) -> BuiltPower:
                return self._again(replace(power, body=part), ret)

        else:
            row = item
            names = self._names(row)

            def head(part: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]) -> BuiltPower | BuiltRow:
                return replace(row, body=part, points=names)

            def rest(part: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]) -> BuiltPower:
                # The block that the next page starts from the points of the row's lines.
                return BuiltPower(names, ret, part, None, part[0].file, part[0].line)

        def fit(n: int) -> bool:
            top, later = wrap(head(body[:n]))
            return self._fit([top], [*later, *([rest(body[n:])] if n < len(body) else [])])

        if not body:
            # A row with no body, such as one that ends at an arrow, is a piece of its own.
            top, later = wrap(item)
            if self._fit([top], later):
                return _Cut(item, [])
            return _Cut(item, [], item) if empty else None
        n = 0
        while n < len(body) and fit(n + 1):
            n += 1
        if n == len(body):
            return _Cut(head(body), [])
        if n:
            return _Cut(head(body[:n]), [rest(body[n:])])
        if not empty:
            return None
        child = body[0]
        if not fit(0):
            # The header alone is taller than a page. The item cannot break, and its block is
            # set aside.
            return _Cut(item, [], item)
        if isinstance(child, BuiltEnd):
            if isinstance(item, BuiltRow):
                # The header and the first end of the body are taller than a page. The row
                # ends at arrows below its header, and its body starts the next page.
                return _Cut(head(()), [rest(body)])
            # A block whose sources and first end are taller than a page cannot break.
            return _Cut(item, [], item)
        more = [rest(body[1:])] if len(body) > 1 else []

        def inner(piece: BuiltPower | BuiltRow) -> tuple[BuiltPower, list[BuiltPower]]:
            top, later = wrap(head((piece,)))
            return top, [*later, *more]

        sub = self._split(child, inner, ret, True)
        assert sub is not None
        if sub.tall is not None and isinstance(item, BuiltRow):
            # Below the headers around it, the first item of the body cannot break. The row then
            # ends at arrows below its header, and its body starts the next page under fewer
            # headers. The piece is the header alone, and `fit(0)` says that it fits.
            return _Cut(head(()), [rest(body)])
        return _Cut(head((sub.head,)), [*sub.rest, *more], sub.tall)

    def _names(self, row: BuiltRow) -> tuple[BuiltPointRef, ...]:
        """Return a name for each line that leaves the header of *row*.

        A row that `as` names on every line keeps its names. Otherwise each
        line gets a name of its own: the one that `as` gives its point, or a
        name with no text, which prints the point's wire number.
        """
        points = self.ends.get(id(row))
        if points is None or tuple(p for ref in row.points for p in ref.points) == points:
            return row.points
        out: list[BuiltPointRef] = []
        for point in points:
            named = [ref for ref in row.points if ref.points == (point,)]
            out.append(named[0] if named else BuiltPointRef(None, (point,) if point else ()))
        return tuple(out)

    def _again(self, block: BuiltPower, ret: _Ret) -> BuiltPower:
        """Return *block* as it goes on at the top of a page, below no line that feeds it.

        A part that the block starts from is drawn on the page before, so
        the block goes on from the points of the part's lines. A supply
        output is drawn as a rail and stays. A block inside another gets
        the `ret=` of the block that it is in.
        """
        sources: list[BuiltItem] = []
        for source in block.sources:
            match source:
                case BuiltPartRef() if supply_output(source, self.points) is None:
                    sources += _outs(source)
                case BuiltLines():
                    sources += [ref for place in source.places for ref in _outs(place)]
                case _:
                    sources.append(source)
        return replace(
            block,
            sources=tuple(sources),
            ret=block.ret if block.ret is not None else ret,
        )


def _outs(ref: BuiltPartRef) -> list[BuiltPointRef]:
    """Return a name with no text for the point where each line of *ref* leaves it."""
    return [
        BuiltPointRef(None, (pins[-1].point,) if pins and pins[-1].point else ())
        for pins in ref.pins or ((),)
    ]


def _power(item: BuiltPower | BuiltRow) -> BuiltPower:
    assert isinstance(item, BuiltPower), item
    return item
