"""Join the glyphs of a composed sheet into spans, and draw what a whole device or cable shows once.

`ferrule.grid.compose` puts each part and each core on the line of its
row. `Spans.drawn()` takes that `Grid` when every line stands, and
returns it after these steps:

- The parts of a block device on rows that follow each other become one
  span, such as the box of a PLC card. `Spans.shared()` returns the lines
  of such a span that leave it at a pin of a line above.
- The cores of a cable on rows that follow each other become one span, the
  capsule. The spare cores of a field cable join a capsule of it, or stand
  in a capsule of their own. The notes of the cable stand over its first
  capsule. Each free pin of a ZIPLink cable (`BuiltFreePin`) gets a row of
  its own, with the core between the card's pin and the module's terminal.
- Each glyph lists the molded plugs that its pins meet (`Glyph.plugs`).
- The first glyph of a device lists its spare leads and its notes
  (`Glyph.notes`).

None of these steps removes a line. A step can add tracks for the spare
cores and the free pins. The rows under such a track move down, and an
upright line that crosses it goes on through it. The only other lines that a
step adds stand on the rows of the free ZIPLink pins.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from typing import TypeAlias

from ferrule.built import (
    BOX,
    BuiltCable,
    BuiltFreePin,
    BuiltNote,
    BuiltPart,
    BuiltProject,
    BuiltSheet,
    chained_cords,
    drawn_cords,
    first_sheets,
)
from ferrule.grid.cells import (
    CAPSULES,
    NAME_KINDS,
    Cell,
    Glyph,
    GlyphKind,
    Grid,
    Link,
    PlugPin,
    Port,
    Range,
    Track,
    cells_of,
    renumbered,
)
from ferrule.grid.screws import Screws, pin_name
from ferrule.ids import NodeId, PinId

Carries = Callable[[str, int], frozenset[str]]
"""A function that says which stubs a symbol has a pin for.

It takes the name of the symbol and its number of lines. It returns a set
that holds "earth", "return", both or neither. `ferrule.symbols.stubs`
answers this for the symbol set of a style.
"""
ANY = frozenset({"earth", "return"})
"""The stubs of a glyph when no `Carries` says which ones its symbol has a pin for."""

Spreads = Callable[[str], bool]
"""A function that says whether the symbol of a name can stand as one box over the rows of a span.

`ferrule.grid.symbol.spreads` answers this for the symbol set of a style,
from the entry of the symbol (`ferrule.symbols.Entry.spread`).
"""

Prints = Callable[[str], str]
"""A function that says where the symbol of a name prints the names of its pins.

It returns one of the values of `ferrule.drawing.Names`, such as "card" for
the box of a PLC card and "inside" for a plain box. `ferrule.grid.symbol.prints`
answers this for the symbol set of a style.
"""

# A cable on a page: its tag, and the class of a pre-made cable or None for a field cable.
_Cable: TypeAlias = "tuple[str, str | None]"


@dataclass
class Spans:
    """Draws the spans, the spare cores, the free pins, the plugs and the notes of one sheet."""

    built: BuiltProject
    sheet: BuiltSheet
    screws: Screws
    # The symbol of each part, by the tag of its device and the name of the part.
    symbols: Mapping[tuple[str, str], str]
    # The cores of the pre-made cables that stand after the pin of their card.
    after: Collection[NodeId]
    # The number of columns from one symbol column to the next, up to the column of the loads.
    group: int
    # The stubs that each symbol has a pin for, or None when every part can have every stub.
    carries: Carries | None
    # Which symbols can stand as one box over the rows of a span, or None when every symbol can.
    spreads: Spreads | None
    # Where each symbol prints the names of its pins, or None when the grid draws no PLC card.
    prints: Prints | None
    # Whether the sheet draws the spare conductors that have no note (`Style.draw_spares`).
    draw_spares: bool

    def __post_init__(self) -> None:
        built = self.built
        self.parts = {d.tag: d.parts for d in built.devices}
        self.blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
        # The parts that move others or that another moves. They print references of their own.
        self.moving = {
            (d.tag, part) for d in built.devices for k, v in d.moves.items() for part in (k, *v)
        }
        # The sheet that draws what stands once for a whole device or cable, by the tag.
        self.first = first_sheets(built)
        self.looks = self._looks()

    def drawn(self, found: Grid) -> Grid:
        """Return *found*, the grid of the sheet with every line in it, after each step of this module."""
        return self._noted(self._plugged(self._cabled(self._spanned(found))))

    # ── Spans ──────────────────────────────────────────────────────────

    def _spanned(self, found: Grid) -> Grid:
        """Return *found* with each run of parts of a block device that stand one under the other as one span.

        A part can join a span when it stands alone on its lines, has a
        symbol that can spread over the rows (`Spreads`), prints only the
        reference to its figure, and hangs no stub. Each of its tracks must
        reach the device once. A part of several lines, such as a channel
        with two pins, joins as a whole. The parts of a run are of one device,
        in one column. A row ends at each of them, or goes on through each.
        Their tracks follow each other, but for the tracks that
        `_Composer._free` left empty. No part appears twice in a
        run. The cut splits a span that a page ends in.
        """

        def span(run: list[int]) -> Glyph:
            glyph = found.glyphs[run[0]]
            n = sum(found.glyphs[i].lines for i in run)
            return replace(
                glyph,
                stubs=ANY if self.carries is None else self.carries(glyph.symbol or BOX, n),
            )

        return self._merged(found, self._span_runs(found), span)

    def shared(self, found: Grid) -> frozenset[tuple[NodeId, NodeId]]:
        """Return the first and the last pin of each line of a span of *found* that leaves it at a pin of a line above."""
        shared: set[tuple[NodeId, NodeId]] = set()
        for run in self._span_runs(found):
            drawn: set[NodeId] = set()
            for cell in (found.cells[at] for i in run for at in cells_of(found.glyphs[i])):
                if cell.token == "part" and cell.w and cell.w.pin and cell.e and cell.e.pin:
                    if cell.e.pin in drawn:
                        shared.add((cell.w.pin, cell.e.pin))
                    drawn.add(cell.e.pin)
        return frozenset(shared)

    def _span_runs(self, found: Grid) -> list[list[int]]:
        """Return the glyphs of each span of *found*, by index, from the top down (`_spanned`)."""
        reach: dict[tuple[int, str], int] = {}
        for glyph in found.glyphs:
            if glyph.device is not None:
                for track, _ in cells_of(glyph):
                    reach[track, glyph.device] = reach.get((track, glyph.device), 0) + 1
        hung = {stub.glyph for stub in found.stubs}
        runs: dict[tuple[str, str, int], list[int]] = {}
        for index, glyph in enumerate(found.glyphs):
            device = glyph.device
            if (
                glyph.kind not in ("part", "end")
                or device not in self.blocks
                or glyph.part is None
                or (device, glyph.part) in self.moving
                or index in hung
                or any(reach[track, device] != 1 for track, _ in cells_of(glyph))
                or not can_spread(glyph.symbol, self.spreads)
            ):
                continue
            runs.setdefault((device, glyph.kind, glyph.column), []).append(index)
        merged: list[list[int]] = []
        for members in runs.values():
            members.sort(key=lambda index: found.glyphs[index].track)
            run = [members[0]]
            for index in members[1:]:
                before, glyph = found.glyphs[run[-1]], found.glyphs[index]
                taken = {found.glyphs[i].part for i in run}
                between = range(before.track + before.lines, glyph.track)
                if self._goes_over(found, between, glyph.column) and glyph.part not in taken:
                    run.append(index)
                    continue
                merged.append(run)
                run = [index]
            merged.append(run)
        return [run for run in merged if len(run) > 1]

    @staticmethod
    def _goes_over(found: Grid, between: range, column: int) -> bool:
        """Say whether a run of glyphs in *column* goes on over the tracks *between*, which `_Composer._free` left empty."""
        return all(
            found.tracks[t].kind == "line" and (t, column) not in found.cells for t in between
        )

    # ── Cables ─────────────────────────────────────────────────────────

    def _cabled(self, found: Grid) -> Grid:
        """Return *found* with each run of cores of one cable as one capsule.

        A run is the cores of one cable, of one kind, in one column. Their
        tracks follow each other, but for the tracks that `_Composer._free`
        left empty. A capsule reaches over its run only,
        so it never crosses a row whose line is not a core of its cable.
        A cable split over rows that do not follow each other has a capsule
        for each run, and each prints the tag. A run of one core is a
        capsule too. A core is a lone core, a slash and its marking such as
        "W1-BK" with no capsule, when it is the only core of its cable that
        the sheet draws and the sheet draws none of the cable's spares and
        prints none of its notes. The cores of a run that starts at the second
        or a later line of a row are lone cores too.
        The first sheet whose rows draw a core of the cable draws its
        spares, on tracks of their own (`_spared`), when no `show=` lists the
        cable. That sheet also prints the cable's notes over the cable's
        first capsule (`_capsule_notes`). A ZIPLink cable has no spares: each
        sheet that the build puts free pins of it on (`BuiltFreePins`) draws
        them joined (`_connected`). A shielded cable's
        capsule is dashed. The capsule prints the cable's description, or
        its part when the cable has none.
        """
        runs = self._core_runs(found)
        if not runs:
            return found
        cables = {cable.tag: cable for cable in self.built.cables}
        looks = self.looks
        # Every core has the colors of its cable, and each capsule is made from a core.
        colored = {i: self._colors(cables, found.glyphs[i]) for run in runs for i in run}
        glyphs = (
            replace(g, colors=colored[i]) if i in colored else g for i, g in enumerate(found.glyphs)
        )
        found = replace(found, glyphs=tuple(glyphs))
        spares, noted = self._spares(cables)
        positions = self._positions()

        def cable_of(index: int) -> _Cable:
            glyph = found.glyphs[index]
            assert glyph.device is not None
            return glyph.device, glyph.cable

        drawn: dict[_Cable, int] = {}
        for run in runs:
            drawn[cable_of(run[0])] = drawn.get(cable_of(run[0]), 0) + len(run)
        capsules: list[list[int]] = []
        for run in runs:
            key = cable_of(run[0])
            lone = drawn[key] == 1 and not (spares.get(key) or noted.get(key) or positions.get(key))
            if not lone and found.tracks[found.glyphs[run[0]].track].kind != "line":
                capsules.append(run)

        def capsule(run: list[int]) -> Glyph:
            symbol, description = looks[cable_of(run[0])]
            return replace(
                found.glyphs[run[0]],
                symbol=symbol,
                parts=tuple(found.glyphs[i].part or "" for i in run),
                description=description,
            )

        found = self._merged(found, capsules, capsule)
        for key in sorted(drawn, key=lambda key: (key[0], key[1] or "")):
            if spares.get(key):
                found = _spared(found, key, looks[key], spares[key])
            if positions.get(key):
                found = self._connected(found, key, looks[key], positions[key])
            if noted.get(key):
                found = _capsule_notes(found, key, looks[key], noted[key])
        return found

    @staticmethod
    def _colors(cables: dict[str, BuiltCable], core: Glyph) -> tuple[tuple[str, str], ...]:
        """Return the color that each core of the cable of *core* prints after its marking (`Glyph.colors`)."""
        cable = cables.get(core.device or "") if core.cable is None else None
        printed = [] if cable is None else [cable.printed(each) for each in cable.cores]
        return tuple((words[0], words[1]) for words in printed if len(words) > 1)

    def _looks(self) -> dict[_Cable, tuple[str, str | None]]:
        """Return the symbol and the description of the capsule of each cable, by the cable's tag and the class of a pre-made cable."""
        found: dict[_Cable, tuple[str, str | None]] = {
            (cable.tag, None): (
                "cable" if cable.shield is None else "shielded_cable",
                cable.description or cable.part,
            )
            for cable in self.built.cables
        }
        for cords in drawn_cords(self.built).values():
            for cord in cords.cords:
                found[cord.tag, cord.type] = ("cable", cord.description)
        return found

    def _core_runs(self, found: Grid) -> list[list[int]]:
        """Return each run of cores of *found*, by index, from the top down (`_cabled`)."""
        held: dict[tuple[str, str | None, GlyphKind, int], list[int]] = {}
        for index, glyph in enumerate(found.glyphs):
            tag = glyph.device
            if (
                glyph.kind in ("core", "derived", "end")
                and tag is not None
                and (tag, glyph.cable) in self.looks
                and glyph.symbol == "core"
                and glyph.lines == 1
            ):
                key = (tag, glyph.cable, glyph.kind, glyph.column)
                held.setdefault(key, []).append(index)
        runs: list[list[int]] = []
        for members in held.values():
            members.sort(key=lambda index: found.glyphs[index].track)
            run = [members[0]]
            for index in members[1:]:
                between = range(found.glyphs[run[-1]].track + 1, found.glyphs[index].track)
                if self._goes_over(found, between, found.glyphs[index].column):
                    run.append(index)
                    continue
                runs.append(run)
                run = [index]
            runs.append(run)
        return sorted(
            runs, key=lambda run: (found.glyphs[run[0]].track, found.glyphs[run[0]].column)
        )

    def _spares(
        self, cables: dict[str, BuiltCable]
    ) -> tuple[dict[_Cable, tuple[str, ...]], dict[_Cable, tuple[BuiltNote, ...]]]:
        """Return the spare cores that this sheet draws of each cable, and the notes that it prints.

        The build says which sheet draws the spares
        (`BuiltProject.spare_cores`). The rows draw none of a cable that a
        `show=` lists. The first sheet whose rows draw a core of the cable
        prints its notes, also when a `show=` lists the cable. A core with
        a note is in the second value only, so it draws no stub.
        """
        spares: dict[_Cable, tuple[str, ...]] = {
            (each.tag, None): each.cores
            for each in self.built.spare_cores
            if self.draw_spares and not each.shown and each.sheet == self.sheet.number
        }
        noted: dict[_Cable, tuple[BuiltNote, ...]] = {
            (tag, None): tuple(note for note in self.built.notes if note.tag == tag)
            for tag in cables
            if self.first.get(tag) == self.sheet.number
        }
        return spares, noted

    def _positions(self) -> dict[_Cable, tuple[BuiltFreePin, ...]]:
        """Return the free pins of each pre-made cable that this sheet draws them for (`BuiltFreePins`)."""
        return {
            (each.tag, each.type): each.pins
            for each in self.built.free_pins
            if each.sheet == self.sheet.number
        }

    def _connected(
        self,
        found: Grid,
        cable: _Cable,
        look: tuple[str, str | None],
        positions: tuple[BuiltFreePin, ...],
    ) -> Grid:
        """Return *found* with each of *positions* of *cable* drawn joined, on a row of its own.

        A row holds the module terminal, the cable's core and the card's
        pin, in that order from the left when the topmost core of the cable
        on the sheet stands in front of the card, and the other way round
        when it stands after it (`after`). The line between them is a tie of
        mounting and no wire. A terminal that a wire of the build ends at
        has a name on its far side (`_joined`).

        The rows stand under the first capsule of the cable, from the top
        down, whose last track ends every row around it and has room under
        it (`_lane_room`), and the cores join that capsule as its last
        lines. Otherwise they stand in a capsule of their own, in the
        column of the topmost capsule or core of the cable, under the first
        such track below it. The last track of the sheet is always one. The
        card's pins on the rows join the span of the card's parts above
        them, when one ends on the track above (`_carded`).
        """
        held = sorted(
            (g.symbol == "core", g.track, g.column, index)
            for index, g in enumerate(found.glyphs)
            if (g.device, g.cable) == cable
            and g.symbol is not None
            and (g.symbol == "core" or g.symbol in CAPSULES)
        )
        markings = tuple(p.core.pin for p in positions)
        _, track, column, like = min(held, key=lambda each: each[1:])
        port = found.cells[track, column].w
        left = port is not None and port.pin in self.after
        # The pieces of a return stand in columns side by side, right of the loads.
        step = 1 if column > found.end else self.group
        # The columns that the rows take: the card's, the core's, the terminal's and the name's.
        far = step + (1 if any(p.wires for p in positions) else 0)
        reach = (column - step, column + far) if left else (column - far, column + step)

        def free(track: int) -> bool:
            return _ends_rows(found, track) and _lane_room(found, track, *reach)

        for lone, track, at, index in held:
            last = track + found.glyphs[index].lines - 1
            if not lone and at == column and free(last):
                found = _added(found, last, column, markings, index)
                break
        else:
            glyph = found.glyphs[like]
            last = next(
                t for t in range(glyph.track + glyph.lines - 1, len(found.tracks)) if free(t)
            )
            new = replace(glyph, symbol=look[0], description=look[1])
            found = _added(found, last, column, markings, None, new)
            index = len(found.glyphs) - 1
        # The first of these rows stands as any row does, and the others stand close under it.
        rows = range(last + 1, last + 1 + len(positions))
        kinds = (Track("row"), *(Track("close"),) * (len(rows) - 1))
        tracks = (*found.tracks[: rows.start], *kinds, *found.tracks[rows.stop :])
        found = replace(found, tracks=tracks)
        return self._joined(found, rows, column, step, index, positions, left)

    def _joined(
        self,
        found: Grid,
        rows: range,
        column: int,
        step: int,
        index: int,
        positions: tuple[BuiltFreePin, ...],
        left: bool,
    ) -> Grid:
        """Return *found* with the spare cores of capsule *index* on *rows* as *positions*, each joined.

        The card stands *step* columns left of the core when *left* is
        True, and the module terminal *step* columns right of it. A terminal
        that a wire of the build ends at, such as the one that
        `PLC1.pin("C1", N1)` asks for, has a short line on the side away from
        the cable, to the name that `_pinned` gives. A core with no terminal
        is the module's own pin (`BuiltFreePin.terminal`), so the name stands
        where the terminal would.
        """
        cells = dict(found.cells)
        glyphs = list(found.glyphs)
        capsule = glyphs[index]
        n = len(positions)
        base = capsule.lines - n
        glyphs[index] = replace(
            capsule,
            pins=capsule.pins[:base] + tuple((p.core.pin, None) for p in positions),
            spares=capsule.spares[: len(capsule.spares) - n],
        )
        cards: list[int] = []
        card = next((p.card.tag for p in positions if p.card is not None), None)
        runs = dict(found.runs)
        way = 1 if left else -1
        terminal_at, card_at = column + way * step, column - way * step
        for k, (track, p) in enumerate(zip(rows, positions, strict=True)):
            ends = [column]
            port = None
            # When the core is the module's own pin, the wires end at the core, so its cell lists them.
            alone = p.alone if p.terminal is None else ()
            cells[track, column] = Cell(
                "screw", "", index, base + k, Port(p.core, p.point, wires=alone)
            )
            name_at = terminal_at
            if p.terminal is not None:
                at_terminal = Port(p.terminal, p.point, wires=p.alone)
                cells[track, terminal_at] = Cell("screw", "", len(glyphs), 0, at_terminal)
                if isinstance(p.terminal, PinId):
                    glyphs.append(
                        pin_box(p.terminal, track, terminal_at, not left, self.parts, self.symbols)
                    )
                else:
                    glyphs.append(
                        Glyph(
                            "derived",
                            "terminal",
                            track,
                            terminal_at,
                            1,
                            self.screws.text(p.terminal) or str(p.terminal),
                            pins=((pin_name(p.terminal), None),),
                            device=p.terminal.tag,
                            part=self.screws.part(p.terminal),
                        )
                    )
                ends.append(terminal_at)
                name_at = terminal_at + way
            if p.wires:
                text, port = self._pinned(p)
                cells[track, name_at] = Cell("name", "", len(glyphs), 0, port)
                glyphs.append(Glyph("return" if left else "rail", None, track, name_at, 1, text))
                ends.append(name_at)
            if p.card is not None:
                pin = Port(p.card, p.point)
                cell = Cell("part", "", len(glyphs), 0, None, pin) if left else None
                cells[track, card_at] = cell or Cell("screw", "", len(glyphs), 0, pin)
                cards.append(len(glyphs))
                glyphs.append(pin_box(p.card, track, card_at, left, self.parts, self.symbols))
                ends.append(card_at)
            elif card is not None:
                # A pin of the cable that the card leaves free keeps a line of the card's box,
                # with no pin and no line to it, so the box stays whole.
                cells[track, card_at] = Cell("screw", "", len(glyphs), 0)
                cards.append(len(glyphs))
                glyphs.append(
                    Glyph(
                        "derived",
                        BOX,
                        track,
                        card_at,
                        1,
                        card,
                        pins=((None, None),),
                        device=card,
                    )
                )
            lo, hi = min(ends), max(ends)
            for c in range(lo, hi + 1):
                cell = cells.get((track, c)) or Cell("wire", "")
                sides = ("E" if c < hi else "") + ("W" if c > lo else "")
                cells[track, c] = replace(cell, sides=sides, east=Link(p.point) if c < hi else None)
            if port is not None:
                # The line between the terminal and the name draws each wire that no row draws.
                # It draws none of the others, and only names their point.
                at = min(name_at, name_at - way)
                cells[track, at] = replace(cells[track, at], east=Link(p.point, p.alone))
                for wire in p.alone:
                    runs[wire] = runs.get(wire, 0) + 1
        columns = max(found.columns, *(c + 1 for _, c in cells))
        found = replace(found, cells=cells, glyphs=tuple(glyphs), columns=columns, runs=runs)
        return self._carded(found, rows[0] - 1, card_at, cards, left)

    def _pinned(self, p: BuiltFreePin) -> tuple[str, Port]:
        """Return the name that the wires at *p* come from, and its port.

        The wires are those at the terminal, or at the core when *p* has no
        terminal. The name is the rail or the number of the point, as `_Composer._land` writes
        the name that a line ends at: "N1", or "TB-8 / N1" when a wire
        that no row draws comes from a screw (`Screws.lands`). The port
        lists only the wires that no row draws (`BuiltFreePin.alone`).
        """
        screws = self.screws.lands((p.core if p.terminal is None else p.terminal,), None)
        rails = self.screws.rail_ids.get(p.point, ()) if p.point is not None else ()
        name = self.screws.number(p.point) or (str(p.point) if p.point is not None else "?")
        text = ", ".join(self.screws.text(s) or str(s) for s in screws)
        port = Port(None, p.point, (*rails, *screws), wires=p.alone)
        return f"{text} / {name}" if text else name, port

    def _carded(self, found: Grid, last: int, column: int, cards: list[int], left: bool) -> Grid:
        """Return *found* with the card's pins *cards*, in *column* under track *last*, as spans.

        The pins on tracks that follow each other are one span. The first
        span joins the card's part or span that ends on track *last*, when
        each line of it ends there: no line leaves it on the side away
        from the cable.

        A span with a PLC card's symbol among its glyphs is a card (`Prints`),
        whatever its other parts are. A part on a row whose symbol does not
        spread, such as a coil, joins no card and stays above it. The first
        glyph of any other span gives the symbol, which has to spread
        (`Spreads`).
        """

        def drawn(run: list[int]) -> str:
            names = [found.glyphs[i].symbol or BOX for i in run]
            return next((name for name in names if is_card(name, self.prints)), names[0])

        runs: list[list[int]] = []
        for index in cards:
            glyph = found.glyphs[index]
            if runs and found.glyphs[runs[-1][-1]].track == glyph.track - 1:
                runs[-1].append(index)
            else:
                runs.append([index])
        above = found.cells.get((last, column))
        if runs and above is not None and above.glyph is not None:
            glyph = found.glyphs[above.glyph]
            away = "W" if left else "E"
            hung = {stub.glyph for stub in found.stubs}
            if (
                found.glyphs[runs[0][0]].track == last + 1
                and glyph.device == found.glyphs[runs[0][0]].device
                and glyph.device in self.blocks
                and not glyph.across
                and glyph.track + glyph.lines - 1 == last
                and above.glyph not in hung
                and all(away not in found.cells[at].sides for at in cells_of(glyph))
                and (
                    can_spread(glyph.symbol, self.spreads)
                    or not is_card(drawn(runs[0]), self.prints)
                )
            ):
                runs[0].insert(0, above.glyph)
        runs = [run for run in runs if len(run) > 1 and can_spread(drawn(run), self.spreads)]

        def span(run: list[int]) -> Glyph:
            symbol = drawn(run)
            n = sum(found.glyphs[i].lines for i in run)
            return replace(
                found.glyphs[run[0]],
                symbol=symbol,
                stubs=ANY if self.carries is None else self.carries(symbol, n),
            )

        return self._merged(found, runs, span)

    # ── Plugs ──────────────────────────────────────────────────────────

    def _plugged(self, found: Grid) -> Grid:
        """Return *found* with the molded plugs that each pin of a part goes through (`Glyph.plugs`).

        A pin counts at the cell of its line, and a pin of a stub at the
        stub's pin. The count comes from the build (`BuiltDevice.plugs`).
        """
        plugs = {d.tag: d.plugs for d in self.built.devices if d.plugs}
        if not plugs:
            return found

        def count(port: Port | None) -> int:
            pin = None if port is None else port.pin
            if not isinstance(pin, PinId):
                return 0
            return plugs.get(pin.tag, {}).get(pin.pin, 0)

        held: dict[int, list[tuple[PlugPin, int, int]]] = {}
        for index, glyph in enumerate(found.glyphs):
            if (
                glyph.device not in plugs
                or glyph.parts
                or glyph.kind in NAME_KINDS
                or glyph.cable is not None
            ):
                # A core of a ZIPLink cable meets no molded connector.
                continue
            for line, at in enumerate(cells_of(glyph)):
                cell = found.cells[at]
                for name, port in (("in", cell.w), ("out", cell.e)):
                    if n := count(port):
                        held.setdefault(index, []).append((name, line, n))
        for stub in found.stubs:
            if found.glyphs[stub.glyph].parts:
                continue
            n = max((count(port) for port in stub.pins), default=0)
            if n:
                held.setdefault(stub.glyph, []).append((stub.name, 0, n))
        if not held:
            return found
        glyphs = tuple(
            replace(glyph, plugs=tuple(held[index])) if index in held else glyph
            for index, glyph in enumerate(found.glyphs)
        )
        return replace(found, glyphs=glyphs)

    def _noted(self, found: Grid) -> Grid:
        """Return *found* with a line for the spare leads of each device (`Glyph.notes`).

        A cordset draws no core (`drawn_cords`), so its spare leads print
        as a line such as "WH spare". A lead is spare when no wire of the
        build ends at it (`BuiltCord.spares`) and the device has no pin on
        it, or a pin that is spare too. The line has no tag of the cordset,
        because the molded connector says which sensor the lead is from. A
        core that has only a number, such as that of an extension into a
        strip box, prints as "cable core 2 spare". A bare "2 spare" would
        read as pin 2 of the sensor.
        The build reports any other pin
        that has no wire, so its lead is not listed. A lead with a `note=`
        prints in the line of its note instead, such as "WH cut", and so
        does the lead of a pigtail. The lines stand on the
        first glyph of the device, on the first sheet whose rows draw the
        device.
        """
        drawn = chained_cords(self.built).keys() | drawn_cords(self.built).keys()
        open_pins = set(self.built.spares)
        spares: dict[str, list[str]] = {}
        marked = {(note.tag, core) for note in self.built.notes for core in note.cores}
        for d in self.built.devices:
            if d.premade:
                # The device at the end of the chain prints the line.
                continue
            taken = {
                (c.type, c.core)
                for name, cords in d.cords.items()
                if PinId(d.tag, name) not in open_pins
                for c in cords.cords
            }
            for name, cords in d.cords.items():
                if PinId(d.tag, name) in drawn:
                    continue
                for cord in cords.cords:
                    free = [each for each in cord.spares if (cord.type, each) not in taken]
                    listed = spares.setdefault(d.tag, [])
                    listed += [
                        each for each in free if each not in listed and (d.tag, each) not in marked
                    ]
        notes: dict[str, list[str]] = {}
        for tag, listed in spares.items():
            if listed and self.draw_spares:
                cores = "cable cores " if len(listed) > 1 else "cable core "
                numbered = cores if all(each.isdecimal() for each in listed) else ""
                notes[tag] = [f"{numbered}{', '.join(listed)} spare"]
        cables = {cable.tag for cable in self.built.cables}  # a capsule prints their notes
        for note in self.built.notes:
            if note.tag not in cables:
                notes.setdefault(note.tag, []).append(note.printed)
        noted = {
            tag: tuple(lines)
            for tag, lines in notes.items()
            if self.first.get(tag) == self.sheet.number
        }
        held = sorted(
            (glyph.track, glyph.column, index)
            for index, glyph in enumerate(found.glyphs)
            if glyph.device in noted and glyph.cable is None and glyph.kind not in NAME_KINDS
        )
        glyphs = list(found.glyphs)
        for _, _, index in held:
            tag = glyphs[index].device
            if tag in noted:
                glyphs[index] = replace(glyphs[index], notes=noted.pop(tag))
        return replace(found, glyphs=tuple(glyphs))

    @staticmethod
    def _merged(found: Grid, runs: list[list[int]], make: Callable[[list[int]], Glyph]) -> Grid:
        """Return *found* with the glyphs of each run of *runs* as one span, which *make* returns.

        Each run lists glyphs, each on tracks below the one before. The
        span takes the place of the run's first glyph and has each line of
        each glyph of the run, with its pins and its part. A part of
        several lines stands in `Glyph.parts` once for each. A glyph that is
        a span already gives its parts. A track between two glyphs of the run
        is a line of the span with no pin and no part.
        """
        if not runs:
            return found
        # Each glyph of a span moves to the span, which takes the place of its first part. Any
        # other glyph keeps the lines of its cells (`None`).
        where: dict[int, tuple[int, int | None]] = {}
        glyphs: list[Glyph] = []
        cells = dict(found.cells)
        firsts = {run[0]: run for run in runs}
        joined = {index for run in runs for index in run[1:]}
        for index, glyph in enumerate(found.glyphs):
            if index in joined:
                continue
            run = firsts.get(index)
            if run is None:
                where[index] = (len(glyphs), None)
                glyphs.append(glyph)
                continue
            pins: list[tuple[str | None, str | None]] = []
            parts: list[str] = []
            for i in run:
                member = found.glyphs[i]
                for line in range(len(pins), member.track - glyph.track):
                    cells[glyph.track + line, glyph.column] = Cell("screw", "", len(glyphs), line)
                    pins.append((None, None))
                    parts.append("")
                where[i] = (len(glyphs), len(pins))
                pins += member.pins
                parts += member.parts or (member.part or "",) * member.lines
            made = make(run)
            glyphs.append(replace(made, lines=len(pins), pins=tuple(pins), parts=tuple(parts)))
        for at, cell in found.cells.items():
            if cell.glyph is not None:
                index, line = where[cell.glyph]
                moved = cell.line if line is None else line + (cell.line or 0)
                cells[at] = replace(cell, glyph=index, line=moved)
        stubs = tuple(replace(stub, glyph=where[stub.glyph][0]) for stub in found.stubs)
        moves = {index: to for index, (to, _) in where.items()}
        return replace(found, cells=cells, glyphs=renumbered(glyphs, moves), stubs=stubs)


def can_spread(symbol: str | None, spreads: Spreads | None) -> bool:
    """Say whether a glyph with *symbol* can stand as one box over the rows of a span (`Spreads`)."""
    return spreads is None or spreads(symbol or BOX)


def is_card(symbol: str, prints: Prints | None) -> bool:
    """Say whether *symbol* is the box of a PLC card (`Prints`)."""
    return prints is not None and prints(symbol) == "card"


def pin_box(
    pin: PinId,
    track: int,
    column: int,
    left: bool,
    parts: Mapping[str, tuple[BuiltPart, ...]],
    symbols: Mapping[tuple[str, str], str],
) -> Glyph:
    """Return the glyph of a device's pin *pin* that a pre-made cable plugs into, at *track* and *column*.

    It draws the symbol of the device's part whose last pin is *pin*,
    or a box. The pin's name stands on the E side when *left* is True,
    toward a cable on its right, and on the W side otherwise.
    """
    part = next(
        (q.name for q in parts.get(pin.tag, ()) if q.pins[-1:] == (pin.pin,)),
        None,
    )
    return Glyph(
        "derived",
        BOX if part is None else symbols.get((pin.tag, part), BOX),
        track,
        column,
        1,
        pin.tag,
        pins=((None, pin.pin),) if left else ((pin.pin, None),),
        device=pin.tag,
        part=part,
    )


# ── Spare cores ────────────────────────────────────────────────────────


def _capsule_notes(
    found: Grid, cable: _Cable, look: tuple[str, str | None], notes: tuple[BuiltNote, ...]
) -> Grid:
    """Return *found* with *notes* over the first capsule of *cable*, from the top down.

    When no core of the cable has room for a capsule, as on the second line
    of a row, the cores with a note stand as spares in a capsule of their
    own (`_spared`), and the notes stand over it.
    """

    def first() -> int | None:
        held = [
            (g.track, g.column, index)
            for index, g in enumerate(found.glyphs)
            if (g.device, g.cable) == cable and g.symbol in CAPSULES
        ]
        return min(held)[2] if held else None

    at = first()
    if at is None:
        found = _spared(found, cable, look, tuple(core for note in notes for core in note.cores))
        at = first()
    if at is None:
        return found
    glyphs = list(found.glyphs)
    glyphs[at] = replace(glyphs[at], notes=tuple(note.printed for note in notes))
    return replace(found, glyphs=tuple(glyphs))


def _spared_under(found: Grid, cable: _Cable, spares: tuple[str, ...]) -> Grid | None:
    """Return *found* with the spare cores *spares* of *cable* under a capsule of it, or None.

    The spares stand under the first capsule of the cable, from the top
    down, that has room under its last track. The spares of another
    cable may stand on the tracks under it already, and then the spares
    of this cable stand beside them, on those tracks, with nothing on
    them in the capsule's column (`_spare_room`). `_added()` adds
    a track for each spare that these tracks leave over, under the last
    of them. No glyph may have lines both on that track and on the track
    below, and no line may go down from its cell in the capsule's
    column. The spares then join the capsule as its last lines. None
    means that no capsule of the cable has such room.
    """
    held = sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol in CAPSULES
    )
    for track, column, index in held:
        last = track + found.glyphs[index].lines - 1
        free = _spare_room(found, last, column, len(spares))
        if free == len(spares) or _lane_room(found, last + free, column, column):
            found = _beside(found, last, column, spares[:free], index)
            if free == len(spares):
                return found
            return _added(found, last + free, column, spares[free:], index)
    return None


def _spared(
    found: Grid, cable: _Cable, look: tuple[str, str | None], spares: tuple[str, ...]
) -> Grid:
    """Return *found* with the spare cores *spares* of *cable*, each on a track of spares.

    *look* is the symbol and the description of the cable's capsule.

    The spares stand under a capsule of the cable when one has room
    (`_spared_under`). Otherwise they stand in a capsule of their own in
    the column of the topmost capsule or lone core of the cable, under
    the first track below it that has room and ends every row around it.
    That capsule prints the tag too. So a capsule crosses no line, and no
    spare stands on a line.
    """
    under = _spared_under(found, cable, spares)
    if under is not None:
        return under
    held = sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol in CAPSULES
    )
    held += sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol == "core"
    )
    if not held:
        return found
    track, column, index = min(held)
    first = track + found.glyphs[index].lines - 1
    after = next(
        t
        for t in range(first, len(found.tracks))
        if _lane_room(found, t, column, column) and _ends_rows(found, t)
    )
    like = replace(
        found.glyphs[index],
        symbol=look[0],
        description=look[1],
    )
    return _added(found, after, column, spares, None, like)


def _spare_room(found: Grid, track: int, column: int, most: int) -> int:
    """Return how many tracks under *track* hold spares only and nothing in *column*, up to *most*.

    The spares of another cable stand on such a track, so the spares of
    this cable can stand beside them under their own capsule.
    """
    free = 0
    while free < most:
        under = track + free + 1
        held = [cell for (t, _), cell in found.cells.items() if t == under]
        if (
            under >= len(found.tracks)
            or (under, column) in found.cells
            or not any(_spare_cell(found, cell) for cell in held)
            or not all(
                _spare_cell(found, cell) or (cell.token, cell.sides) == ("wire", "NS")
                for cell in held
            )
        ):
            break
        free += 1
    return free


def _spare_cell(found: Grid, cell: Cell) -> bool:
    """Say whether *cell* is the cell of a spare core of a capsule."""
    if cell.glyph is None:
        return False
    glyph = found.glyphs[cell.glyph]
    return (cell.line or 0) >= glyph.lines - len(glyph.spares)


def _beside(found: Grid, last: int, column: int, spares: tuple[str, ...], index: int) -> Grid:
    """Return *found* with *spares* under track *last* in *column*, as the last lines of capsule *index*.

    The tracks under *last* hold spares of other cables already
    (`_spare_room`), so no track is added.
    """
    if not spares:
        return found
    capsule = found.glyphs[index]
    cells = dict(found.cells)
    for k in range(len(spares)):
        cells[last + 1 + k, column] = Cell("screw", "", glyph=index, line=capsule.lines + k)
    glyphs = list(found.glyphs)
    glyphs[index] = replace(
        capsule,
        lines=capsule.lines + len(spares),
        pins=capsule.pins + ((None, None),) * len(spares),
        parts=capsule.parts + spares,
        spares=capsule.spares + spares,
    )
    return replace(found, cells=cells, glyphs=tuple(glyphs))


def _lane_room(found: Grid, track: int, left: int, right: int) -> bool:
    """Say whether tracks can be added under *track*, with nothing on them from column *left* to column *right*.

    No glyph may have lines on *track* and on the track below, and no line
    may go down from a cell of *track* in those columns.
    """
    if any(not g.across and g.track <= track < g.track + g.lines - 1 for g in found.glyphs):
        return False
    return all(
        (cell := found.cells.get((track, c))) is None or cell.south is None
        for c in range(left, right + 1)
    )


def _ends_rows(found: Grid, track: int) -> bool:
    """Say whether every row and end that holds *track* ends on it."""
    return all(
        r.stop == track + 1 for r in found.ranges if r.kind != "block" and r.track <= track < r.stop
    )


def _added(
    found: Grid,
    after: int,
    column: int,
    spares: tuple[str, ...],
    index: int | None,
    like: Glyph | None = None,
) -> Grid:
    """Return *found* with a track for each of *spares* under track *after*, in *column*.

    Each line that goes down from a cell of *after* goes on through the
    tracks, as an upright wire. With *index*, the spares join that
    capsule as its last lines. Without it, they are a capsule of their
    own, of the cable of *like*.

    When every row and end that holds *after* ends on it, each spare is a
    row of its own beside them, so that a page cut can end between two
    spares (`ferrule.grid.cut`), and each piece prints the tag. Otherwise
    the spares are part of the row that holds *after*, and so is each
    block that holds it.
    """
    n = len(spares)

    def at(track: int) -> int:
        return track if track <= after else track + n

    cells = {(at(t), c): cell for (t, c), cell in found.cells.items()}
    runs = dict(found.runs)
    for (t, c), cell in found.cells.items():
        if t == after and cell.south is not None:
            for k in range(1, n + 1):
                cells[after + k, c] = Cell("wire", "NS", south=cell.south)
            for wire in cell.south.wires:
                runs[wire] = runs.get(wire, 0) + n
    glyphs = [replace(g, track=at(g.track)) for g in found.glyphs]
    if index is None:
        assert like is not None
        index = len(glyphs)
        glyphs.append(
            replace(
                like,
                kind="core",
                track=after + 1,
                lines=0,
                pins=(),
                part=None,
                parts=(),
                stubs=frozenset(),
                plugs=(),
            )
        )
    capsule = glyphs[index]
    for k in range(n):
        cells[after + 1 + k, column] = Cell("screw", "", glyph=index, line=capsule.lines + k)
    glyphs[index] = replace(
        capsule,
        lines=capsule.lines + n,
        pins=capsule.pins + ((None, None),) * n,
        parts=capsule.parts + spares,
        spares=capsule.spares + spares,
    )
    apart = _ends_rows(found, after)
    holds = [r for r in found.ranges if r.track <= after < r.stop]
    ranges: list[Range] = []
    for r in found.ranges:
        if r.track > after:
            ranges.append(replace(r, track=r.track + n, stop=r.stop + n))
        elif r in holds and (r.kind == "block" or not apart):
            ranges.append(replace(r, stop=r.stop + n))
        else:
            ranges.append(r)
    if apart and holds:
        rows = [r for r in holds if r.kind != "block"]
        outer = min(rows or holds, key=lambda r: r.depth)
        depth = outer.depth + (0 if rows else 1)
        ranges += [
            Range("row", after + 1 + k, after + 2 + k, depth, outer.file, outer.line)
            for k in range(n)
        ]
    # The spares of a capsule of their own start a row, so the tag over them has room.
    added = (Track("row" if like is not None else "line"), *(Track("line"),) * (n - 1))
    tracks = (*found.tracks[: after + 1], *added, *found.tracks[after + 1 :])
    problems = tuple(replace(p, track=at(p.track)) for p in found.problems)
    return replace(
        found,
        tracks=tracks,
        cells=cells,
        glyphs=tuple(glyphs),
        ranges=tuple(sorted(ranges, key=lambda r: (r.track, r.depth))),
        problems=problems,
        runs=runs,
    )
