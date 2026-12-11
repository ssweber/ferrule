"""Draw one ladder sheet of a built project as a scene.

`ladder_sheet(built, number)` draws page *number* of the package that
`ferrule.grid.page` draws from the grid of each sheet: the border and
title band, the rows and the figures of the page. It keeps the package of
the last project and style that it drew, so the pages of one project come
from one package.

`draw_sheet(built, plan)` draws a sheet that `ferrule.layout` placed. No
output of ferrule calls `ferrule.layout` or `draw_sheet`. Both stay until
a later change deletes them, and the tests of the layout still read them.
The rest of this text describes the scene of `draw_sheet`.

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

import weakref
from itertools import pairwise

from ferrule import figures, fonts, frame, symbols
from ferrule.built import BuiltPoint, BuiltProject
from ferrule.grid import page
from ferrule.layout import (
    LabelPlace,
    MarkPlace,
    PartPlace,
    SheetPlan,
    SlicePlace,
    WirePlace,
    evenly_spaced,
    line_span,
    ref_lines,
    slice_of,
)
from ferrule.layout import pin_name as _short
from ferrule.scene import (
    Box,
    Circle,
    Group,
    Item,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Shape,
    Text,
)
from ferrule.style import STYLE, Style
from ferrule.under import Under
from ferrule.xref import XRef

# A text slot of a symbol, by its name, its pin and its line (`symbols.Slot`).
_Key = tuple[str, str | None, int]


def ladder_sheet(built: BuiltProject, number: int, style: Style = STYLE, extra: int = 0) -> Scene:
    """Return the scene of sheet *number* of *built*: its border, its rows and its figures.

    *extra* picks an extra page that the sheet's rows go on to: 1 for
    sheet 4.1 (decisions #156). The scene is the page of
    `ferrule.grid.page` that prints that number. Raise KeyError when
    *built* has no such page.
    """
    label = f"{number}.{extra}" if extra else str(number)
    return page.draw(built, _package(built, style).page(label), style)


_last: list[tuple[weakref.ref[BuiltProject], Style, page.Package]] = []
"""The package that `ladder_sheet()` drew last, with its project and style."""


def _package(built: BuiltProject, style: Style) -> page.Package:
    """Return the package of *built* in *style*, drawn once for the last pair asked for."""
    for project, kept, found in _last:
        if project() is built and kept == style:
            return found
    found = page.package(built, style)
    _last[:] = [(weakref.ref(built), style, found)]
    return found


def draw_sheet(built: BuiltProject, plan: SheetPlan, style: Style = STYLE) -> Scene:
    """Return the scene of the sheet that *plan* places, from the project *built*.

    *plan* comes from `ferrule.layout`, which no output calls.
    """
    return _Draw(built, plan, style).scene()


class _Draw:
    """The lookups that drawing one sheet needs."""

    def __init__(self, built: BuiltProject, plan: SheetPlan, style: Style) -> None:
        self.built = built
        self.plan = plan
        self.st = style
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        self.wire_points = {w.id: w.point for w in built.wires}
        self.under = Under(built, style)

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
        items += [figures.draw(figure, st) for figure in self.plan.figures]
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
        plan = self.plan
        return frame.border(
            self.built.project,
            plan.title,
            plan.label,
            bool(plan.extra),
            plan.lines,
            line_span(self.st),
            self.st,
        )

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
                return symbols.earth_mark(x, y, st)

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
        texts = self._texts(place, sym.names == "inside")
        size = st.types["description"].size
        stub = None
        if place.earth and sym.earth is not None:
            # A stub to an earth mark leaves the bottom, so the description goes beside.
            stub = sym.earth
        elif place.ret and sym.ret is not None:
            # A stub to the name of a return leaves the bottom, so the description goes under
            # the name, which the layout places (decisions #175).
            stub = sym.ret
        if stub is not None:
            shapes.append(stub.lead)
        for slot in sym.slots_for(stub):
            # A slot can hold several lines, such as a rating with a description under it.
            for i, text in enumerate(texts.get((slot.name, slot.pin, slot.line), ())):
                y = slot.y + i * (size + st.text_gap)
                shapes.append(Text(slot.x, y, text, slot.font, slot.anchor))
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
        """Return the lines of text for each slot of a part, by the slot's name, pin and line.

        A box with one pin name prints the tag and the name once, such as
        "PLC1:X1", and no description.
        """
        ref = place.ref
        if place.kind in ("terminal", "core"):
            # The walk names the screw, such as "TB-8" or "PS1 -2" (decisions #179).
            return {("screw", None, 0): (place.text or place.name,)}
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


def _union(a: Box, b: Box) -> Box:
    """Return the smallest box that holds both *a* and *b*."""
    x, y = min(a.x, b.x), min(a.y, b.y)
    return Box(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)
