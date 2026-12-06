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
"""

from __future__ import annotations

from itertools import pairwise

from ferrule import fonts, symbols
from ferrule.built import BuiltDevice, BuiltPartRef, BuiltPoint, BuiltProject
from ferrule.layout import (
    RATED,
    LabelPlace,
    MarkPlace,
    PartPlace,
    SheetPlan,
    WirePlace,
    evenly_spaced,
    layout,
    ref_lines,
)
from ferrule.layout import pin_name as _short
from ferrule.quantities import AmpRange, Amps
from ferrule.scene import (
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
        self.devices: dict[str, BuiltDevice] = {d.tag: d for d in built.devices}
        self.wire_points = {w.id: w.point for w in built.wires}
        self.ratings = {(p.device, p.part): p.rating for p in built.protections}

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
        st = self.st
        m, w, h = st.margin, st.page_width, st.page_height
        inner = m + st.zone_band
        shapes: list[Shape] = [
            Rect(m, m, w - 2 * m, h - 2 * m, "outline"),
            Rect(inner, inner, w - 2 * inner, h - 2 * inner, "grid"),
        ]
        size = st.types["zone"].size
        col_w = (w - 2 * m) / st.zone_columns
        for i in range(st.zone_columns):
            x = m + i * col_w
            if i:
                shapes += [Line(x, m, x, inner, "grid"), Line(x, h - inner, x, h - m, "grid")]
            label = str(i + 1)
            cx = x + col_w / 2
            shapes += [
                Text(cx, m + st.zone_band / 2 + size / 3, label, "zone", "middle"),
                Text(cx, h - m - st.zone_band / 2 + size / 3, label, "zone", "middle"),
            ]
        row_h = (h - 2 * m) / len(st.zone_rows)
        for i, letter in enumerate(st.zone_rows):
            y = m + i * row_h
            if i:
                shapes += [Line(m, y, inner, y, "grid"), Line(w - inner, y, w - m, y, "grid")]
            cy = y + row_h / 2 + size / 3
            shapes += [
                Text(m + st.zone_band / 2, cy, letter, "zone", "middle"),
                Text(w - m - st.zone_band / 2, cy, letter, "zone", "middle"),
            ]
        shapes += self._title()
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
        shapes: list[Shape] = list(sym.shapes)
        texts = self._texts(place, symbols.entry(symbol).box)
        size = st.types["description"].size
        slots = list(sym.slots)
        if place.earth and sym.earth is not None:
            # A stub to an earth mark leaves the bottom, so the description goes beside.
            slots = [s for s in slots if s.role != "description"] + [sym.earth.description]
            shapes.append(sym.earth.lead)
        for slot in slots:
            # A slot can hold several lines, such as a rating with a description under it.
            for i, text in enumerate(texts.get((slot.role, slot.pin, slot.line), ())):
                y = slot.y + i * (size + st.text_gap)
                shapes.append(Text(slot.x, y, text, slot.role, slot.anchor))
        above = len(texts.get(("description", None, 0), ()))
        lines = ref_lines(sym, place.earth, above, len(place.refs), st)
        for ref, (x, y) in zip(place.refs, lines, strict=True):
            shapes += self._ref(ref, x, y)
        return shapes

    def _ref(self, ref: XRef, x: float, y: float) -> list[Shape]:
        """Return one line of references under a part, with its middle at x and its baseline at y.

        A line under a coil starts with a small contact, in the middle of
        the text's height.
        """
        st = self.st
        if ref.contact is None:
            return [Text(x, y, ref.text, "xref", "middle")]
        mark = symbols.ref_mark_width(st)
        left = x - (mark + st.text_gap + fonts.text_width(ref.text, "xref", st)) / 2
        middle = y - st.types["xref"].size / 3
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
            return {("pin", None, 0): (place.name.replace(":", "-"),)}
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
                texts["pin", None, i] = (first,)
                continue
            texts["pin", "in", i] = (first,)
            if len(pins) > 1 and last != first:
                texts["pin", "out", i] = (last,)
        if box:
            return texts
        device = self.devices.get(ref.device)
        under = (self._rating(ref, place.symbol), device.description if device else None)
        if any(under):
            texts["description", None, 0] = tuple(t for t in under if t)
        return texts

    def _rating(self, ref: BuiltPartRef, symbol: str) -> str | None:
        """Return the rating to print at a fuse, a breaker or an overload, such as "5 A".

        An overload prints the range that it can be set to, such as "2.5..4 A".
        """
        if symbol not in RATED or ref.part is None:
            return None
        amps = self.ratings.get((ref.device, ref.part))
        if amps is not None:
            return f"{amps:g} A"
        device = self.devices.get(ref.device)
        for value in device.values if device is not None else ():
            if ref.part not in value.parts:
                continue
            match value.quantity:
                case Amps(amps=float() | int() as stated) if value.kind == "rating":
                    return f"{stated:g} A"
                case AmpRange() as setting if value.kind == "setting":
                    return str(setting)
        return None


def _union(a: Box, b: Box) -> Box:
    """Return the smallest box that holds both *a* and *b*."""
    x, y = min(a.x, b.x), min(a.y, b.y)
    return Box(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)
