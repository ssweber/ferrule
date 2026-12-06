"""The sizes of the drawing style: sheet, border, rows, symbols, strokes and text.

Every size that the ladder sheet, its symbols and its writers use is here, in
points (1/72 inch). Design §5 settles the sheet (ANSI B, landscape) and the
zone grid (rows A to K, columns 1 to 14). The rest are plain defaults that no
decision settles yet.

A shape in a scene names a role, such as "line" or "tag", and no size. The
style gives each stroke role its width and dash, and each text role its size
and weight. A writer reads the sizes from here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ferrule.scene import Font, Stroke


@dataclass(frozen=True)
class Pen:
    """How a stroke role is drawn: its width, and the length of each dash and gap, or None for a solid line."""

    width: float
    dash: float | None = None


@dataclass(frozen=True)
class Type:
    """How a text role is drawn: its size, and whether it is bold."""

    size: float
    bold: bool = False


def _pens() -> dict[Stroke, Pen]:
    return {
        "line": Pen(0.8),
        "symbol": Pen(0.8),
        "link": Pen(0.5, 2.5),
        "outline": Pen(1.2),
        "grid": Pen(0.5),
    }


def _types() -> dict[Font, Type]:
    return {
        "tag": Type(8.5, bold=True),
        "description": Type(6.5),
        "pin": Type(5),
        "number": Type(6.5),
        "rail": Type(7),
        "mark": Type(10),
        "note": Type(7),
        "zone": Type(6),
        "title": Type(12, bold=True),
        "caption": Type(7),
        "xref": Type(6.5),
    }


@dataclass(frozen=True)
class SymbolSizes:
    """The sizes of the pieces that symbols are built from.

    A size named "half" is from the middle of the piece to its edge.
    """

    # Every symbol along the row, except a terminal and a round symbol that grows.
    width: float = 24
    # The dashed link between the poles of one device reaches this far past the first and last line.
    link_reach: float = 3
    # A box: a module's part, or a symbol with no drawing of its own.
    box_half_height: float = 6

    # The small contact before a cross-reference under a coil: two plates with a short
    # lead on each side, about as tall as the text, and the slash of a normally closed one.
    ref_lead: float = 2
    ref_half_gap: float = 1.25
    ref_half_height: float = 2.5
    ref_slash_reach: float = 1.25

    # A contact: two plates across the line.
    plate_half_gap: float = 4
    plate_half_height: float = 6
    # The slash of a normally closed contact reaches this far past the plates on each side.
    slash_reach: float = 3

    # A switch: a blade between two posts.
    post: float = 8
    post_radius: float = 1.5
    blade_rise: float = 8
    blade_drop: float = 3
    # An actuator mark hangs this far below a limit switch's line, or below a contact's plates,
    # on a stem from the middle of the blade or the contact.
    hang: float = 4
    # The wedge of a limit switch.
    wedge_half: float = 2.5
    wedge_height: float = 4
    # The zigzag of a temperature switch, about as tall as a contact's plates.
    zigzag_half: float = 3
    zigzag_step: float = 2.5
    zigzag_turns: int = 3

    # A proximity switch: a diamond, with a contact's plates inside it.
    diamond_half: float = 10
    inner_half_gap: float = 3
    inner_half_height: float = 5

    # A fuse.
    fuse_half_width: float = 8
    fuse_half_height: float = 3
    # A breaker: an arc over the two posts.
    breaker_radius: float = 10
    breaker_rise: float = 2
    # An overload: a thermal element as two half loops.
    loop_radius: float = 3

    # A terminal: a circle with a slash.
    terminal_radius: float = 3

    # A round symbol: a coil, a lamp or a motor. It grows to reach every line.
    coil_radius: float = 10.5
    motor_radius: float = 13
    round_margin: float = 4
    round_pad: float = 1.5

    # A solenoid valve: a box with a diagonal.
    valve_half_width: float = 8
    valve_pad: float = 5
    # A horn: a body and a flare.
    horn_half_width: float = 8
    horn_body: float = 5
    horn_flare: float = 5
    horn_pad: float = 4
    # A transformer: half loops for each winding, and a core of two lines between them.
    winding_lead: float = 6
    winding_loops: int = 4
    winding_pad: float = 6
    core_gap: float = 6
    core_width: float = 2
    winding_gap: float = 14
    # A thermocouple: a junction dot, with a lead from it to each line.
    junction_inset: float = 6
    junction_radius: float = 1.5


@dataclass(frozen=True)
class Style:
    """The sizes of one drawing style, in points."""

    # The sheet: ANSI B, 17 x 11 inches, landscape.
    page_width: float = 17 * 72
    page_height: float = 11 * 72

    # The border: an outer frame, a band for the zone labels, and the inner frame.
    margin: float = 18
    zone_band: float = 14
    zone_rows: str = "ABCDEFGHIJK"
    zone_columns: int = 14
    # The title band, its columns and the inset of its text.
    title_height: float = 54
    title_split: float = 0.45
    title_sheet_width: float = 120
    title_inset: float = 6
    caption_gap: float = 4

    # The ladder: rails, rows and the column where rows end. The right rail sits on the
    # first zone line that leaves `end_inset` between it and the middle of the widest
    # row's last symbol, and at least `least_return` of the way across the sheet. It
    # sits no further right than `right_inset` from the inner frame.
    rail_inset: float = 64
    right_inset: float = 168
    end_inset: float = 40
    least_return: float = 0.5
    # The white space between the inner frame and the top of the tallest thing that can
    # stand over the rails of a page's first block: an arrow under a rail's name and a line
    # of references. Every page leaves room for it, so that every page starts its first
    # row at one y (decisions #157).
    head_margin: float = 12
    first_row: float = 22
    block_gap: float = 20
    # The space between the lowest thing that a row prints and the highest thing that the
    # next row prints. The rows are as far apart as this, and no further.
    row_clear: float = 8
    line_gap: float = 12
    lead: float = 24
    branch: float = 6

    # The marks on wires: a dot where lines join, an arrow where a point leaves the sheet,
    # and a hop where a line crosses another that it does not join.
    dot: float = 1.6
    # Half the base of an arrow. The arrow is twice this long (decisions #157).
    arrow: float = 4
    hop: float = 3
    # An earth mark: three level bars at the end of a stub from an earth pin. The first
    # bar reaches `earth_half` to each side. Each bar after it is `earth_step` lower, and
    # shorter by `earth_step` at each end.
    earth_stub: float = 12
    earth_half: float = 6
    earth_step: float = 2
    # The shortest straight run that a wire number is written over.
    number_run: float = 10

    # The gaps between text and what it labels.
    label_gap: float = 3
    pin_gap: float = 1
    text_gap: float = 2
    # The least space between a text and an upright line that runs beside it.
    line_clear: float = 3
    comment_inset: float = 14

    # The figure of a device drawn as a block (decisions #158). The figures of a page stand
    # in a column `figure_edge` left of the inner frame, the first one `figure_top` below
    # it, each `figure_gap` under the one before. Terminals are `figure_pitch` apart along
    # a face. A terminal's circle is `figure_terminal` inside the face, and its name
    # starts `figure_label` inside it. A stub runs `figure_stub` out from the face. The
    # body is at least `figure_body` wide. The line that marks the terminals of the page's
    # own rows runs `figure_here` inside the face. A face on the top or the bottom takes a
    # band of the body `figure_band` deep. The mark under a row's part that points to the
    # figure is a box `figure_mark` wide and `figure_mark_height` tall.
    figure_edge: float = 12
    figure_top: float = 10
    figure_gap: float = 22
    figure_pitch: float = 12
    figure_terminal: float = 7
    figure_label: float = 14
    figure_stub: float = 16
    figure_body: float = 42
    figure_here: float = 2
    figure_band: float = 22
    figure_mark: float = 6
    figure_mark_height: float = 4

    # The grid that every pin of every symbol falls on, in the symbol's own coordinates.
    # A symbol's width rounds up to it. `line_gap`, `lead` and `branch` are multiples of it.
    grid: float = 6

    symbols: SymbolSizes = field(default_factory=SymbolSizes)
    pens: dict[Stroke, Pen] = field(default_factory=_pens)
    types: dict[Font, Type] = field(default_factory=_types)


STYLE = Style()
