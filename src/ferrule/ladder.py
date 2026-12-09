"""Draw one ladder sheet of a built project as a scene.

`ladder_sheet(built, number)` lays out the package with `layout.layout()`,
then draws the placements of sheet *number*: the border and title band,
each piece of wire, each mark and label, and each part's symbol with its
tag, pin names, rating and description.

Every drawn part, terminal, wire and point is one group, with what it
draws in the built project as `data` (decisions #136):

- a part has the classes ("part",) and the data `device`, its tag, and
  `part`, such as "OL1.trip";
- a terminal of a strip has ("terminal",), `device`, the strip's tag, and
  `terminal`, such as "TB4:2";
- a core of a cable has ("core",), `cable`, the cable's tag, and `core`,
  such as "CBL2:1";
- a point has ("point",) and `point`, its `BuiltPoint.id`, such as "OL1:96";
- a wire has ("wire",) and `wire`, its `BuiltWire.id`, such as
  "OL1:96>C1:A1". A wire's group sits inside the group of its point.

The groups carry no state at rest. A live session adds "live" to the
points and wires that have power, and "on" to the parts that are on.

A block that the layout set aside is a group with the classes ("aside",)
and no data. It holds a dashed outline and a note (decisions #154).

The figure of a device drawn as a block is a group with the classes
("figure",) and the data `figure`, the device's tag. Inside it, each
terminal is a group with the classes ("pin",), the data `pin`, such as
"PLC1:X1", and `point` when the pin is on one. The group holds the
terminal's circle, its stub and its zone. Each jumper is a group with the
classes ("jumper",) and the data `point`. The boxes of one device that the
layout joins into one tall box are a group with the classes ("slice",) and
the data `device` (decisions #158).
"""

from __future__ import annotations

from itertools import pairwise
from string import ascii_uppercase
from typing import assert_never

from ferrule import fonts, symbols, xref
from ferrule.built import BuiltPoint, BuiltProject
from ferrule.figures import FigurePlace, JumperPlace
from ferrule.layout import (
    LabelPlace,
    MarkPlace,
    PartPlace,
    SheetPlan,
    SlicePlace,
    Under,
    WirePlace,
    evenly_spaced,
    layout,
    line_span,
    ref_lines,
    slice_of,
)
from ferrule.layout import pin_name as _short
from ferrule.scene import (
    Arc,
    Box,
    Circle,
    Group,
    Item,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Shape,
    Text,
)
from ferrule.style import STYLE, Style
from ferrule.xref import XRef

# A text slot of a symbol, by its role, its pin and its line (`symbols.Slot`).
_Key = tuple[str, str | None, int]


def ladder_sheet(built: BuiltProject, number: int, style: Style = STYLE, extra: int = 0) -> Scene:
    """Return the scene of sheet *number* of *built*: its border, its zone grid and its rows.

    *extra* picks an extra page that the sheet's rows go on to: 1 for
    sheet 4.1 (decisions #156). Raise KeyError when *built* has no such
    sheet.
    """
    return draw_sheet(built, layout(built, style).sheet(number, extra), style)


def draw_sheet(built: BuiltProject, plan: SheetPlan, style: Style = STYLE) -> Scene:
    """Return the scene of the sheet that *plan* places, from the project *built*."""
    return _Draw(built, plan, style).scene()


class _Draw:
    """The lookups that drawing one sheet needs."""

    def __init__(self, built: BuiltProject, plan: SheetPlan, style: Style) -> None:
        self.built = built
        self.plan = plan
        self.st = style
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        self.wire_points = {w.id: w.point for w in built.wires}
        self.under = Under(built)

    def scene(self) -> Scene:
        st = self.st
        items: list[Item] = [Group(("border",), tuple(self._border()))]
        items += self._point_groups()
        # A part placed twice on one sheet is one group, whose box covers both places.
        parts: dict[tuple[str, str, str], tuple[list[Shape], Box]] = {}
        for place in self.plan.parts:
            key = (place.kind, place.ref.device, place.name)
            shapes, box = parts.get(key, ([], place.box))
            shapes.extend(self._part(place))
            parts[key] = (shapes, _union(box, place.box))
        items += [
            Group(
                (kind,),
                tuple(shapes),
                (("cable" if kind == "core" else "device", device), (kind, name)),
                box=box,
            )
            for (kind, device, name), (shapes, box) in parts.items()
        ]
        items += [self._slice(found) for found in self.plan.slices]
        items += [self._figure(figure) for figure in self.plan.figures]
        notes = [self._label(label) for label in self.plan.labels if label.role == "note"]
        if notes:
            items.append(Group(("notes",), tuple(notes)))
        for aside in self.plan.asides:
            box = aside.box
            outline: list[Shape] = [Rect(box.x, box.y, box.w, box.h, "link")]
            outline += [self._label(label) for label in aside.labels]
            items.append(Group(("aside",), tuple(outline)))
        return Scene(st.page_width, st.page_height, tuple(items))

    # ── The border ─────────────────────────────────────────────────────

    def _border(self) -> list[Shape]:
        """Return the frame, what its bands print as `Style.border` says, and the title band (decisions #180)."""
        st = self.st
        border = st.border
        m, w, h = st.margin, st.page_width, st.page_height
        inner = m + st.zone_band
        shapes: list[Shape] = [
            Rect(m, m, w - 2 * m, h - 2 * m, "outline"),
            Rect(inner, inner, w - 2 * inner, h - 2 * inner, "grid"),
        ]
        size = st.types["zone"].size
        col_w = (w - 2 * m) / st.zone_columns
        for i in range(st.zone_columns if border.columns is not None else 0):
            x = m + i * col_w
            if i:
                shapes += [Line(x, m, x, inner, "grid"), Line(x, h - inner, x, h - m, "grid")]
            label = str(i + 1) if border.columns == "numbers" else _letters(i)
            cx = x + col_w / 2
            shapes += [
                Text(cx, m + st.zone_band / 2 + size / 3, label, "zone", "middle"),
                Text(cx, h - m - st.zone_band / 2 + size / 3, label, "zone", "middle"),
            ]
        match border.rows:
            case "letters":
                row_h = (h - 2 * m) / len(st.zone_rows)
                for i, letter in enumerate(st.zone_rows):
                    y = m + i * row_h
                    if i:
                        shapes += [
                            Line(m, y, inner, y, "grid"),
                            Line(w - inner, y, w - m, y, "grid"),
                        ]
                    cy = y + row_h / 2 + size / 3
                    shapes += [
                        Text(m + st.zone_band / 2, cy, letter, "zone", "middle"),
                        Text(w - m - st.zone_band / 2, cy, letter, "zone", "middle"),
                    ]
            case "lines":
                shapes += self._lines(m + st.zone_band / 2, inner, -1)
                shapes += self._lines(w - m - st.zone_band / 2, w - inner, 1)
            case None:
                pass
            case _:
                assert_never(border.rows)
        if border.rail_lines:
            # A column of line numbers inside the frame, left of the left rail.
            edge = inner + st.zone_band
            shapes.append(Line(edge, inner, edge, h - inner - st.title_height, "grid"))
            shapes += self._lines(inner + st.zone_band / 2, edge, -1)
        shapes += self._title()
        return shapes

    def _lines(self, cx: float, edge: float, side: int) -> list[Shape]:
        """Return the line numbers of a band or column centred on *cx*, with a tick at each line.

        Each tick runs from *edge* into the band: left of it when *side* is
        -1, and right of it when *side* is 1. A number prints at each line
        that a reference names (`SheetPlan.lines`). It also prints at every
        `line_every`th line, unless a line beside that one prints its number,
        so that two numbers stand a line apart only when references name
        both lines.
        """
        st = self.st
        every = max(1, st.border.line_every)
        size = st.types["zone"].size
        tick = st.text_gap
        first, last = line_span(st)
        cited = self.plan.lines
        shapes: list[Shape] = []
        for n in range(first, last + 1):
            y = xref.line_y(n, st)
            shapes.append(Line(edge, y, edge + side * tick, y, "grid"))
            counted = n % every == 0 and n - 1 not in cited and n + 1 not in cited
            if n in cited or counted:
                shapes.append(Text(cx, y + size / 3, f"{n:02d}", "zone", "middle"))
        return shapes

    def _title(self) -> list[Shape]:
        """Return the title band: the project, the sheet's title and "Sheet n" (decisions #132)."""
        st = self.st
        inner = st.margin + st.zone_band
        left, right, bottom = inner, st.page_width - inner, st.page_height - inner
        top = bottom - st.title_height
        split1 = left + (right - left) * st.title_split
        split2 = right - st.title_sheet_width
        base = top + st.title_height / 2 + st.types["title"].size / 3
        caption = top + st.types["caption"].size + st.caption_gap
        inset = st.title_inset
        title = self.plan.title or ""
        if self.plan.extra:
            # An extra page of a sheet goes on from the sheet before it (decisions #156).
            title = f"{title} (continued)".lstrip()
        return [
            Line(left, top, right, top, "outline"),
            Line(split1, top, split1, bottom, "grid"),
            Line(split2, top, split2, bottom, "grid"),
            Text(left + inset, caption, "PROJECT", "caption"),
            Text(left + inset, base, self.built.project, "title"),
            Text(split1 + inset, caption, "TITLE", "caption"),
            Text(split1 + inset, base, title, "title"),
            Text(split2 + inset, caption, "SHEET", "caption"),
            Text(split2 + inset, base, f"Sheet {self.plan.label}", "title"),
        ]

    # ── Wires and points ───────────────────────────────────────────────

    def _point_groups(self) -> list[Item]:
        """Return a group for each point, with a group inside it for each of its wires."""
        order: list[str] = []
        wire_shapes: dict[str, dict[str | None, list[Shape]]] = {}
        point_shapes: dict[str, list[Shape]] = {}
        loose: list[Shape] = []
        for piece in self.plan.wires:
            # A wire's group sits in the group of the point whose name the wire carries.
            point = self.wire_points.get(piece.wire, piece.point) if piece.wire else piece.point
            shapes: list[Shape] = [Polyline(piece.points, "line")]
            if piece.number:
                shapes += self._number(piece, point)
            if point is None:
                loose += shapes
                continue
            if point not in order:
                order.append(point)
            wire_shapes.setdefault(point, {}).setdefault(piece.wire, []).extend(shapes)
        on_points: list[tuple[str | None, list[Shape]]] = [
            (mark.point, self._mark(mark)) for mark in self.plan.marks
        ]
        on_points += [
            (label.point, [self._label(label)])
            for label in self.plan.labels
            if label.role != "note"
        ]
        loose += [Polyline(bracket.points, "symbol") for bracket in self.plan.brackets]
        for point, shapes in on_points:
            if point is None:
                loose += shapes
                continue
            if point not in order and point not in point_shapes:
                order.append(point)
            point_shapes.setdefault(point, []).extend(shapes)
        groups: list[Item] = []
        for point in order:
            items: list[Item] = []
            for wire, shapes in wire_shapes.get(point, {}).items():
                if wire is None:
                    items += shapes
                else:
                    items.append(Group(("wire",), tuple(shapes), (("wire", wire),)))
            items += point_shapes.get(point, [])
            groups.append(Group(("point",), tuple(items), (("point", point),)))
        if loose:
            # Lines on no point, such as a line after a part that the build could not resolve.
            groups.append(Group((), tuple(loose)))
        return groups

    def _number(self, piece: WirePlace, point: str | None) -> list[Shape]:
        """Return the wire number, or the rail's name, over the level line of *piece*.

        The layout says where the middle of the number is (`WirePlace.at`).
        A piece whose longest straight level run is shorter than
        `number_run` shows no number.
        """
        found = self.points.get(point) if point is not None else None
        if found is None or found.name is None or piece.at is None:
            return []
        level = [(abs(b[0] - a[0]), a[1]) for a, b in pairwise(piece.points) if a[1] == b[1]]
        if not level:
            return []
        length, y = max(level)
        if length < self.st.number_run:
            return []
        return [Text(piece.at, y - self.st.label_gap, found.name, "number", "middle")]

    def _mark(self, mark: MarkPlace) -> list[Shape]:
        st = self.st
        x, y, a = mark.x, mark.y, st.arrow
        match mark.kind:
            case "dot":
                return [Circle(x, y, st.dot, "line", fill=True)]
            case "from":
                return [
                    Polygon(((x - a, y - 2 * a), (x + a, y - 2 * a), (x, y)), "line", fill=True)
                ]
            case "to":
                return [Polygon(((x, y - a), (x + 2 * a, y), (x, y + a)), "line", fill=True)]
            case "down":
                return [Polygon(((x - a, y), (x + a, y), (x, y + 2 * a)), "line", fill=True)]
            case "end":
                return list(symbols.place(symbols.symbol("terminal", style=st), x, y).shapes)
            case "name" | "stub":
                return []
            case "earth":
                half, step = st.earth_half, st.earth_step
                return [
                    Line(x - half + i * step, y + i * step, x + half - i * step, y + i * step)
                    for i in range(3)
                ]

    def _label(self, label: LabelPlace) -> Text:
        return Text(label.x, label.y, label.text, label.role, label.anchor)

    # ── Parts ──────────────────────────────────────────────────────────

    def _part(self, place: PartPlace) -> list[Shape]:
        """Return a part's symbol with its tag, pin names, rating and description."""
        st = self.st
        ref, symbol = place.ref, place.symbol
        sym = symbols.place(symbols.symbol(symbol, len(place.ys), ref.nc, st), place.x, place.ys[0])
        # The symbol spaces its lines evenly, so the layout must place them the same way.
        assert evenly_spaced(place.ys, st), place
        if slice_of(self.plan.slices, place) is not None:
            return self._in_slice(place)
        shapes: list[Shape] = list(sym.shapes)
        texts = self._texts(place, symbols.entry(symbol).box)
        size = st.types["description"].size
        slots = list(sym.slots)
        if place.earth and sym.earth is not None:
            # A stub to an earth mark leaves the bottom, so the description goes beside.
            slots = [s for s in slots if s.role != "description"] + [sym.earth.description]
            shapes.append(sym.earth.lead)
        elif place.ret and sym.ret is not None:
            # A stub to the name of a return leaves the bottom, so the description goes under
            # the name, which the layout places (decisions #175).
            slots = [s for s in slots if s.role != "description"] + [sym.ret.description]
            shapes.append(sym.ret.lead)
        for slot in slots:
            # A slot can hold several lines, such as a rating with a description under it.
            for i, text in enumerate(texts.get((slot.role, slot.pin, slot.line), ())):
                y = slot.y + i * (size + st.text_gap)
                shapes.append(Text(slot.x, y, text, slot.role, slot.anchor))
        above = len(texts.get(("description", None, 0), ()))
        lines = ref_lines(sym, place.earth, above, len(place.refs), st, ret=place.ret)
        for ref, (x, y) in zip(place.refs, lines, strict=True):
            shapes += self._ref(ref, x, y)
        return shapes

    def _in_slice(self, place: PartPlace) -> list[Shape]:
        """Return the pin names of a box that a slice draws, inside the slice (decisions #158).

        A line with one pin name has it in the middle. A line with two has
        the first at the left side and the last at the right side. A line
        whose first pin an earlier row draws prints only the last name
        (decisions #175).
        """
        st = self.st
        box = place.box
        shapes: list[Shape] = []
        for i, pins in enumerate(place.ref.pins):
            if not pins:
                continue
            y = place.ys[i] + st.types["pin"].size / 3
            first, last = _short(pins[0].pin), _short(pins[-1].pin)
            if i in place.hidden:
                if first != last:
                    shapes.append(Text(box.x + box.w - st.text_gap, y, last, "pin", "end"))
            elif first == last:
                shapes.append(Text(box.x + box.w / 2, y, first, "pin", "middle"))
            else:
                shapes.append(Text(box.x + st.text_gap, y, first, "pin"))
                shapes.append(Text(box.x + box.w - st.text_gap, y, last, "pin", "end"))
        return shapes

    def _slice(self, found: SlicePlace) -> Group:
        """Return the tall box of a slice, with the device's tag above it and its figure's zone below."""
        st = self.st
        box = found.box
        middle = box.x + box.w / 2
        shapes: list[Shape] = [
            Rect(box.x, box.y, box.w, box.h),
            Text(middle, box.y - st.label_gap, found.device, "tag", "middle"),
        ]
        if found.ref is not None:
            y = box.y + box.h + st.label_gap + st.types["xref"].size
            shapes += self._ref(found.ref, middle, y)
        return Group(("slice",), tuple(shapes), (("device", found.device),), box=box)

    # ── Figures ────────────────────────────────────────────────────────

    def _figure(self, figure: FigurePlace) -> Group:
        """Return the figure of a device drawn as a block (decisions #158)."""
        st = self.st
        box = figure.box
        items: list[Item] = [Rect(box.x, box.y, box.w, box.h)]
        items += [Text(t.x, t.y, t.text, t.role, t.anchor) for t in figure.texts]
        r = st.symbols.terminal_radius
        half = st.figure_pitch / 2
        for terminal in figure.terminals:
            dx, dy = {"west": (-1, 0), "east": (1, 0), "north": (0, -1), "south": (0, 1)}[
                terminal.side
            ]
            x, y = terminal.x, terminal.y
            shapes: list[Shape] = [Circle(x, y, r)]
            fx, fy = terminal.face(st)
            if terminal.here:
                # The second line just inside the face, beside a terminal of this page's rows.
                ix, iy = fx - dx * st.figure_here, fy - dy * st.figure_here
                shapes.append(Line(ix - dy * half, iy - dx * half, ix + dy * half, iy + dx * half))
            if terminal.point is not None:
                ex, ey = terminal.end(st)
                shapes.append(Line(x + dx * r, y + dy * r, ex, ey, "line"))
                if terminal.earth:
                    for i in range(3):
                        reach = st.earth_half - i * st.earth_step
                        bx, by = ex + dx * i * st.earth_step, ey + dy * i * st.earth_step
                        shapes.append(
                            Line(bx - dy * reach, by - dx * reach, bx + dy * reach, by + dx * reach)
                        )
            zone = terminal.zone
            if zone is not None and zone.text:
                shapes.append(Text(zone.x, zone.y, zone.text, zone.role, zone.anchor))
            data = [("pin", f"{figure.device}:{terminal.pin}")]
            if terminal.point is not None:
                data.append(("point", terminal.point))
            items.append(Group(("pin",), tuple(shapes), tuple(data)))
        for jumper in figure.jumpers:
            on = (("point", jumper.point),) if jumper.point is not None else ()
            items.append(Group(("jumper",), tuple(self._jumper(jumper)), on))
        note = figure.note
        if note is not None and note.text:
            items.append(Text(note.x, note.y, note.text, note.role, note.anchor))
        ink = figure.ink
        return Group(
            ("figure",),
            tuple(items),
            (("figure", figure.device),),
            box=Box(ink.x, ink.y, ink.w, ink.h),
        )

    def _jumper(self, jumper: JumperPlace) -> list[Shape]:
        """Return a jumper's link, with a dot at each terminal it joins and a hop over each other stub."""
        st = self.st
        (x1, y1), (x2, y2) = jumper.ends
        upright = x1 == x2
        shapes: list[Shape] = []
        x, y = x1, y1
        for hx, hy in jumper.hops:
            if upright:
                shapes.append(Line(x, y, x, hy - st.hop, "line"))
                shapes.append(Arc(hx, hy, st.hop, 90, 270, "line"))
                y = hy + st.hop
            else:
                shapes.append(Line(x, y, hx - st.hop, y, "line"))
                shapes.append(Arc(hx, hy, st.hop, 180, 360, "line"))
                x = hx + st.hop
        shapes.append(Line(x, y, x2, y2, "line"))
        shapes += [Circle(dx, dy, st.dot, "line", fill=True) for dx, dy in jumper.dots]
        return shapes

    def _ref(self, ref: XRef, x: float, y: float) -> list[Shape]:
        """Return one line of references under a part, with its middle at x and its baseline at y.

        A line under a coil starts with a small contact, in the middle of
        the text's height.
        """
        st = self.st
        middle = y - st.types["xref"].size / 3
        if ref.figure:
            mark, tall = st.figure_mark, st.figure_mark_height
            left = x - (mark + st.text_gap + fonts.text_width(ref.text, "xref", st)) / 2
            return [
                Rect(left, middle - tall / 2, mark, tall),
                Text(left + mark + st.text_gap, y, ref.text, "xref"),
            ]
        if ref.contact is None:
            return [Text(x, y, ref.text, "xref", "middle")]
        mark = symbols.ref_mark_width(st)
        left = x - (mark + st.text_gap + fonts.text_width(ref.text, "xref", st)) / 2
        return [
            *symbols.ref_mark(left, middle, ref.contact == "nc", st),
            Text(left + mark + st.text_gap, y, ref.text, "xref"),
        ]

    def _texts(self, place: PartPlace, box: bool) -> dict[_Key, tuple[str, ...]]:
        """Return the lines of text for each slot of a part, by the slot's role, pin and line.

        A box with one pin name prints the tag and the name once, such as
        "PLC1:X1", and no description.
        """
        ref = place.ref
        if place.kind in ("terminal", "core"):
            # The walk names the screw, such as "TB-8" or "PS1 -2" (decisions #179).
            return {("pin", None, 0): (place.text or place.name,)}
        names = {_short(pin.pin) for line in ref.pins for pin in line}
        if box and len(names) == 1:
            return {("tag", None, 0): (f"{ref.device}:{names.pop()}",)}
        texts: dict[_Key, tuple[str, ...]] = {("tag", None, 0): (ref.device,)}
        for i, pins in enumerate(ref.pins):
            if not pins:
                continue
            first, last = _short(pins[0].pin), _short(pins[-1].pin)
            if box and last == first:
                # A box centres a line's one pin name, such as Y1 of a PLC output.
                if i not in place.hidden:
                    texts["pin", None, i] = (first,)
                continue
            if i not in place.hidden:
                texts["pin", "in", i] = (first,)
            if len(pins) > 1 and last != first:
                texts["pin", "out", i] = (last,)
        # The pages count these lines too, so the layout says which ones a part prints.
        under = self.under.texts(ref, place.symbol)
        if under:
            texts["description", None, 0] = under
        return texts


def _letters(i: int) -> str:
    """Return the letters of zone column *i*, counted from 0: A to Z, then AA, AB and on."""
    head, tail = divmod(i, 26)
    return (_letters(head - 1) if head else "") + ascii_uppercase[tail]


def _union(a: Box, b: Box) -> Box:
    """Return the smallest box that holds both *a* and *b*."""
    x, y = min(a.x, b.x), min(a.y, b.y)
    return Box(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)
