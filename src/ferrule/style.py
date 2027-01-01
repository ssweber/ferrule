"""The sizes of the drawing style: sheet, border, rows, symbols, strokes and text.

Every size that the ladder sheet, its symbols and its writers use is here, in
points (1/72 inch). `Style.sheet_size` is the paper, and `Style.sheet_layout`
says which way it lies. Every page has the same zone grid, with rows A to K and
columns 1 to 14, as the Tumbler package has.

A shape in a scene names a role, such as "line" or "tag", and no size. The
style gives each stroke role its width and dash, and each text role its size
and weight. A writer reads the sizes from here.

`Style.circuits` says which way the rows run on every ladder page. The
`us` preset draws level pages, and the `iec` preset upright ones.

A `Look` holds the relations that the eight principles of docs/symbols.md
state: the line gap in grid units, the pen as a share of it, and three text
sizes. `Style.line` and `Style.text` say how heavy each kind of line and text
is. `looked()` returns a style whose pens, text sizes and
symbol sizes are worked out from them. Both presets
of `PRESETS` have the look, and `STYLE`, the style of a project that names no
preset, is the `us` preset. A `Style()` built from the defaults of its fields
has no look.

A project sets any field of `Style`, and of the dataclasses that it holds,
from its ferrule.toml (`ferrule.settings`). `NAMED` lists the
types whose values the file writes as a name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from functools import cache, cached_property
from typing import Any, Generic, Literal, TypeVar

from ferrule.flow import FLOWS, FOOT, LEVEL, UPRIGHT, Flow
from ferrule.scene import Font, Stroke

SymbolSet = Literal["ansi", "iec"]
"""The name of each set of symbols that `ferrule.symbols.SYMBOLS` lists."""

Cap = Literal["butt", "round", "square"]
"""How the writer ends a line: the values of SVG's `stroke-linecap`."""

Join = Literal["miter", "round", "bevel"]
"""How the writer joins two lines at a corner: the values of SVG's `stroke-linejoin`."""


@dataclass(frozen=True)
class Pen:
    """How a stroke role is drawn: its width, and the length of each dash, or None for a solid line.

    `between` holds what stands between two dashes: a gap, or a gap, a dot and
    a gap. When it is empty, the gap is as long as the dash.
    """

    width: float
    dash: float | None = None
    between: tuple[float, ...] = ()


@dataclass(frozen=True)
class Type:
    """How a text role is drawn: its size, whether it is bold, and whether it reads along a line (`TextLevel`)."""

    size: float
    bold: bool = False
    along: bool = False


Role = TypeVar("Role", bound=str)
Value = TypeVar("Value")


class _ByRole(Generic[Role, Value]):
    """The base of a dataclass with one field for each role, and a value of one type in each."""

    def __getitem__(self, role: Role) -> Value:
        return getattr(self, role)

    def items(self) -> tuple[tuple[Role, Value], ...]:
        """Return each role and its value, in the order of the fields."""
        return tuple((f.name, getattr(self, f.name)) for f in fields(self))  # ty: ignore[invalid-argument-type, invalid-explicit-return]


@dataclass(frozen=True)
class Pens(_ByRole[Stroke, Pen]):
    """The pen of each stroke role. `style.pens["link"]` returns the pen of role "link"."""

    line: Pen = Pen(0.8)
    symbol: Pen = Pen(0.8)
    detail: Pen = Pen(0.5)
    link: Pen = Pen(0.5, 2.5)
    location: Pen = Pen(0.5, 8, (2, 1, 2))
    outline: Pen = Pen(1.2)
    grid: Pen = Pen(0.5)


@dataclass(frozen=True)
class Types(_ByRole[Font, Type]):
    """The type of each text role. `style.types["tag"]` returns the type of role "tag"."""

    tag: Type = Type(8.5, bold=True)
    port: Type = Type(8.5)
    cable: Type = Type(6.5)
    description: Type = Type(6.5)
    pin: Type = Type(5)
    number: Type = Type(6.5, along=True)
    rail: Type = Type(7, along=True)
    mark: Type = Type(10)
    note: Type = Type(7)
    zone: Type = Type(6)
    title: Type = Type(12, bold=True)
    package: Type = Type(24, bold=True)
    caption: Type = Type(7)
    xref: Type = Type(6.5)


def _units(points: float) -> float:
    """Return *points* as a count of grid units of 0.1 inch.

    The sizes of the ANSI symbols were chosen in points on that grid.
    """
    return points / 7.2


@dataclass(frozen=True)
class SymbolSizes:
    """The sizes of the pieces that symbols are built from, in grid units (`Pitch.unit`).

    A size named "half" is from the middle of the piece to its edge. A
    preset with another unit scales the bodies of the symbols with their
    pins. `Style.sizes` returns these sizes in points.
    """

    # Every symbol along the row, except a terminal and a round symbol that grows.
    width: float = _units(24)
    # The dashed link between the poles of one device reaches this far past the first and last line.
    # The link of a US fused disconnect passes this far outside its first fuse.
    link_reach: float = _units(3)
    # A box: a module's part, or a symbol with no drawing of its own.
    box_half_height: float = _units(6)

    # The small contact before a cross-reference under a coil: two plates with a short
    # lead on each side, about as tall as the text, and the slash of a normally closed one.
    ref_lead: float = _units(2)
    ref_half_gap: float = _units(1.25)
    ref_half_height: float = _units(2.5)
    ref_slash_reach: float = _units(1.25)

    # A contact: two plates across the line.
    plate_half_gap: float = _units(4)
    plate_half_height: float = _units(6)
    # The slash of a normally closed contact reaches this far past the plates on each side.
    slash_reach: float = _units(3)

    # A switch: a blade between two posts.
    post: float = _units(8)
    post_radius: float = _units(1.5)
    # The rod of an IEC float and the paddle of an IEC flow switch are this long.
    hang: float = _units(4)
    # The wedge on the blade of a limit switch, square to the blade.
    wedge_height: float = _units(4)
    # The thermal element of a US temperature switch: a line with two steps. It reaches
    # `element_step_half` to each side of its stem, and each step is `element_step` high.
    element_step_half: float = _units(4)
    element_step: float = _units(3)
    # A pushbutton, from Table 1 of Square D's Wiring Diagram Book: a bridge across the two
    # posts of a switch. The bridge stands `bridge_rise` above the line when normally open,
    # and under the posts when normally closed. A push rod rises from the middle of the
    # bridge to `push_rod` above an open bridge. A mushroom head is a shallow arc of radius
    # `head_radius` whose top is the top of the rod. An IEC mushroom head is a half circle of
    # radius `dome_radius`.
    bridge_rise: float = _units(4)
    push_rod: float = _units(5)
    head_radius: float = _units(6)
    dome_radius: float = _units(4.5)
    # The dashed link from the middle of an IEC blade up to the head that a hand or a foot
    # moves is `push_link` long. The link to any other actuator is `sense_link` long. The head
    # of a pushbutton is a bar `push_half` to each side, with a tail `push_tail` long at each
    # end, toward the contact.
    push_link: float = _units(9)
    sense_link: float = _units(8)
    push_half: float = _units(3)
    push_tail: float = _units(1.5)
    # The lever of a selector switch, from the table "Selectors" of the same book: a rod ends
    # `lever_rod` above an open bridge, or above the actuator of an IEC contact. The lever
    # starts there and ends `lever` higher. When it leans, it also ends `lever` to the side. Its
    # arrowhead is `lever_head` long.
    lever_rod: float = _units(4)
    lever: float = _units(5.5)
    lever_head: float = _units(3.5)

    # The mark of a timed contact. A US mark is a fork or an arrowhead at the foot of a stem,
    # `delay_head` long and `delay_half` to each side. An IEC mark is an arc of radius
    # `delay_radius` at the end of a double line. The top of the arc is `delay_reach` over the
    # middle of the blade, or over the line when the blade is under the line.
    # The box that marks the coil of an IEC timer is `delay_box` deep.
    delay_half: float = _units(3)
    delay_head: float = _units(4.5)
    delay_radius: float = _units(4.5)
    delay_reach: float = _units(9)
    delay_box: float = _units(4)

    # The curved arrow of a US speed switch: its radius, and the length of each of its heads.
    turn_radius: float = _units(3.5)
    turn_head: float = _units(2.5)
    # A maintained pushbutton. The US rod ends in a flat head that reaches `cap_half` to each
    # side. The link of an IEC one has a notch, `detent` long and `detent` deep.
    cap_half: float = _units(4)
    detent: float = _units(3)
    # The flag on the blade of a US foot switch stands this far off the blade.
    pedal_height: float = _units(4)
    # A resistor or a heating element. Each is `element_half_width` to each side of the middle.
    # The box of a US one is `element_half_height` to each side of the line, and the
    # box of an IEC resistor `resistor_half_height`.
    element_half_width: float = _units(9)
    element_half_height: float = _units(6)
    resistor_half_height: float = _units(3)

    # A proximity switch: a diamond, with a contact's plates inside it.
    diamond_half: float = _units(10)
    inner_half_gap: float = _units(3)
    inner_half_height: float = _units(5)

    # A fuse. In a style with a look, the ANSI fuse is a capped box: a bar across it
    # `fuse_bar` in from each end, and no line inside it.
    fuse_half_width: float = _units(8)
    fuse_half_height: float = _units(3)
    fuse_bar: float = _units(2.4)
    # A breaker: an arc over the two posts.
    breaker_radius: float = _units(10)
    breaker_rise: float = _units(2)
    # An overload: a thermal element as two half loops.
    loop_radius: float = _units(3)

    # A terminal: a circle, with a slash when the style has no look.
    terminal_radius: float = _units(3)

    # A cable: a capsule across its cores, its sides `capsule_room` clear of the text of each
    # core. Each end is a half circle, or as round as it can be when it reaches `capsule_rise`
    # over the text (`ferrule.symbols.capsule`). With a higher end, the oval around one core
    # would break principle 2 of `docs/symbols.md`.
    # Its symbol is `capsule_width` long, and longer when a text needs it. A spare core is a stub
    # that reaches `spare_tail` past the capsule at each end. The slash of a core with no capsule,
    # and of the mark of a wire, reaches `core_slash_half` along the row to each side and
    # `core_slash_rise` across it.
    capsule_room: float = _units(3.51)
    capsule_rise: float = _units(5.4)
    capsule_width: float = _units(28.8)
    core_slash_half: float = _units(1.8)
    core_slash_rise: float = _units(3.6)
    spare_tail: float = _units(5.4)
    # A chevron where a molded plug mates: its arms reach `chevron_half` back from its point
    # and to each side. The chevrons of one pin stand `chevron_pitch` apart.
    chevron_half: float = _units(2.7)
    chevron_pitch: float = _units(5.4)
    # The window of a sensor. The US winding has two loops of radius `window_loop` over the
    # first line, and leads that end `window_lead` under the last. The IEC loop has the
    # radius `window_radius`, and its lead is `window_lead` long. Each stroke across that lead
    # reaches `window_stroke` to each side.
    window_loop: float = _units(3.6)
    window_radius: float = _units(5.4)
    window_lead: float = _units(6.3)
    window_stroke: float = _units(1.8)

    # A round symbol: a coil, an IEC lamp or a motor. It grows with its lines (`symbols._round`).
    coil_radius: float = _units(10.5)
    motor_radius: float = _units(13)
    round_margin: float = _units(4)
    round_pad: float = _units(1.5)
    # An ANSI lamp: a ring smaller than a coil's, with four rays at 45°. Each ray starts
    # `lamp_gap` outside the ring and is `lamp_ray` long, both measured along the line. So
    # the rays of the smallest ring end at about the height of a coil.
    lamp_radius: float = _units(49 / 6)
    lamp_gap: float = _units(1.05)
    lamp_ray: float = _units(3.5)

    # A US solenoid valve: a bolt between two posts. Its upright stroke reaches `bolt_rise` over
    # and under the line, and each slanted stroke is `bolt_half` wide.
    bolt_half: float = _units(3)
    bolt_rise: float = _units(6)
    # A horn: a body and a flare.
    horn_half_width: float = _units(8)
    horn_body: float = _units(5)
    horn_flare: float = _units(5)
    horn_pad: float = _units(4)
    # A transformer: `winding_loops` half loops from each lead to the next for each winding, and a
    # core of two lines between the windings.
    winding_lead: float = _units(6)
    winding_loops: int = 4
    core_gap: float = _units(6)
    core_width: float = _units(2)
    winding_gap: float = _units(14)
    # A thermocouple: a junction dot `junction_reach` from the end of its lines, with a lead from
    # it to each line. The last `junction_lead` of each lead is level.
    junction_reach: float = _units(9)
    junction_lead: float = _units(2)
    junction_radius: float = _units(1.5)

    # The IEC set. Its contacts and switches have a blade that leans off the line, between
    # the same two places as the posts of an ANSI switch (`post`). The free end of the blade
    # of a normally open contact stands `blade_tilt` off the line. A normally closed contact
    # has a hook as long as `blade_tilt` at the end of its fixed lead, and its blade reaches
    # `blade_over` past the hook.
    blade_tilt: float = _units(6)
    blade_over: float = _units(1.5)
    # The half circle at the fixed end of an IEC power contact, and the cross at the fixed
    # end of an IEC breaker.
    contactor_radius: float = _units(2)
    cross_half: float = _units(2)
    # An IEC disconnect: a bar as long as the cross at the fixed end, and a circle that touches
    # it on the side of the blade. In Capital X IEC 228/44 and 228/32, the radius is three
    # fifths of half the bar.
    isolator_radius: float = _units(1.2)
    # An IEC overload: a box with a step in the line through it.
    thermal_half_width: float = _units(8)
    thermal_half_height: float = _units(5)
    thermal_step: float = _units(3)
    # The actuator of an IEC process switch or proximity switch is three times `sensor_half`
    # across. Each stroke of the double line of an IEC timed contact stands `sensor_bar_gap` from
    # the middle.
    sensor_half: float = _units(3)
    sensor_bar_gap: float = _units(1)
    # An IEC coil: a box `coil_half_along` from its middle along the line. Across the line,
    # it is as tall as the ring of an ANSI coil.
    coil_half_along: float = _units(6)
    # An IEC transformer: two rings that overlap by `transformer_overlap` along the line. The
    # rings keep their size on any number of lines, and the lead of each line bends to meet
    # its ring.
    transformer_radius: float = _units(7)
    transformer_overlap: float = _units(5)

    # The mark of a mechanical interlock: an open triangle, point down, that reaches
    # `interlock_half` to each side.
    interlock_half: float = _units(4.5)

    # An earth mark: three bars across the end of a stub from an earth pin. The first bar
    # reaches `earth_half` to each side. Each bar after it is `earth_step` further on, and
    # shorter by `earth_step` at each end.
    earth_half: float = _units(6)
    earth_step: float = _units(2)


@dataclass(frozen=True)
class Pitch:
    """The grid unit of a style preset, and each gap of a page as a whole number of units.

    The unit belongs to the preset: 0.1 inch for an ANSI drawing.
    A density setting changes only the counts, and these counts are the normal density.
    `Style` has a property for each gap, in points.
    """

    # 0.1 inch, in points.
    unit: float = 7.2
    # Between two lines of one part, such as two poles of a breaker.
    pole: int = 2
    # The least length of the line between two symbols of a row.
    lead: int = 4
    # Between the lowest thing that a row prints and the highest thing that the next row prints.
    row_gap: int = 1
    # Between two blocks on a sheet's top level.
    block_gap: int = 3
    # The stub from an earth pin to its earth mark, and from a Return pin to the name of its point.
    stub: int = 2
    # A figure: between two terminals along a face, from a face in to a terminal's circle,
    # the stub out from a face, the least width of the body, and the band of the body
    # that a face on the top or the bottom takes.
    figure_pitch: int = 2
    figure_terminal: int = 1
    figure_stub: int = 2
    figure_body: int = 6
    figure_band: int = 3
    # The grid of `ferrule.grid.place`: the width of a column that an upright line runs in,
    # and the least room for the labels that stand beside a symbol on an upright path.
    lane: int = 2
    label_room: int = 8
    # The most width that the text of a `comment()` takes on a page.
    comment: int = 24


WireNumbers = Literal["sequential", "line"]
"""What the number of a new wire says.

- "sequential": nothing. The wires are numbered 1, 2, 3 and so on.
- "line": the line where the pages first print the number. 2091 is the first wire on line 209.

`ferrule.numberforms` has the form of each number that names a place.
"""

Border = Literal["both", "zones", "lines", "hundreds"]
"""What the border prints, and what a reference names.

- "both": zones on all four edges, and line numbers beside the left rail. A
  reference names the sheet and the line, such as "(6-06)".
- "zones": zones alone. A reference names the sheet and the zone, such as
  "(6-B-3)".
- "lines": a plain frame, and line numbers beside the left rail. A reference
  names the sheet and the line.
- "hundreds": the same as "lines", but each line number starts with the number
  of its page. Line 6 of sheet 6 is "606", also in a reference
  (`ferrule.xref.line_number`).

A line is a line of the grid (`Pitch.unit`). Line 1 is the first grid line
inside the frame. The value moves nothing that `ferrule.grid` places.
"""


@dataclass(frozen=True)
class Paper:
    """A size of paper: the width and the height of a landscape sheet, in points."""

    width: float
    height: float


def _millimeters(length: float) -> float:
    """Return a *length* in millimeters as points."""
    return length * 72 / 25.4


PAPERS: dict[str, Paper] = {
    "11x17": Paper(17 * 72, 11 * 72),
    "letter": Paper(11 * 72, 8.5 * 72),
    "legal": Paper(14 * 72, 8.5 * 72),
    "A3": Paper(_millimeters(420), _millimeters(297)),
    "A4": Paper(_millimeters(297), _millimeters(210)),
}
"""Each size of paper that a file can name."""


@dataclass(frozen=True)
class LabelStyle:
    """Where the grid of `ferrule.grid` prints pin names and terminals, and wire numbers beside them.

    A wire number stands in the middle half of its run of line, where it
    lines up with other numbers of the page (`ferrule.grid.numbers`). It
    stands beside the line: over a level line, and left or right of an
    upright one.

    `upright_pins` says which side of an upright line the pin names of a
    part stand on. With "left", the tag and the description stand left of
    the pin names, and a wire number stands right of its line. With
    "right", a wire number stands left of its line. One setting moves both
    texts, because a pin name and a wire number cannot share a side.
    `TextLevel.along` says whether each of the two reads along the line.

    `terminals` says how a terminal prints its strip and its screw.
    "joined" is one text, such as "X2-1": over a level terminal, and
    beside an upright one, on the side of the pin names. "split" is two
    texts. The strip stands over a level terminal and the screw under it.
    The strip stands left of an upright terminal and the screw right of
    it.

    `leads` says how a pin on a connector prints, such as the BK lead of a
    sensor with `connector=M12_4`. "color" prints the lead's color,
    "BK". "pin" prints the connector's pin number, "4". "both" prints the
    number and then the color, "4 BK". The wire list prints the color
    with every setting. "both" is the default, because Sam ruled on
    2026-12-18 that each lead of a cordset prints its pin and its color.
    """

    upright_pins: Literal["left", "right"] = "left"
    terminals: Literal["joined", "split"] = "joined"
    leads: Literal["color", "pin", "both"] = "both"


@dataclass(frozen=True)
class Look:
    """The relations that the pens, the text sizes and the symbol sizes of a style come from.

    Each of the first fields states a relation of the principles in
    docs/symbols.md. A module is a quarter of the line gap, and a pen is the
    line gap over `strokes`. `looked()` works out every size from these and
    from `LOOK_SIZES`. `ferrule.principles.broken()` measures a style
    against the principles, and the grid warns about each principle that a
    size breaks.

    `line_gap` is the rung spacing that the principles measure against. It
    sizes the symbols, the pens and the marks, and it places no line. The
    lines of one part stand `Pitch.pole` apart, 2 units, and
    `Style.line_gap` returns that gap (Sam, 2026-12-11).

    `texts` are points, and no relation ties them to the line gap. If you
    change `line_gap` or `strokes`, change `texts` too. Otherwise the stroke
    of a letter can stop matching the pen, which breaks principle 3.

    `cap` and `join` say how the writer ends and joins every line.
    `wire_cap` says how it ends a solid line in the role "line", such as a
    wire. A square end reaches half a pen past the end of the line. So two
    wires that meet at a corner, and a wire and the arc of a hop, join with
    no notch at the outside of the corner. A dashed line keeps `cap`, so
    that its dashes keep the lengths that the writer fits.
    """

    # Principle 1: the line gap, in grid units. A module is a quarter of it.
    line_gap: int = 3
    # Principle 3: the pen is the line gap over this number.
    strokes: int = 30
    # Principle 4: the pen of a mark around or across a line, and of the outer frame, as shares
    # of the wire's pen. `Style.line` says which lines take each. At half a pen, the marks of a
    # cable vanish in a simulated photocopy at Letter size.
    fine: float = 2 / 3
    frame: float = 3 / 2
    # Principle 5: an open round mark (a post, a terminal), in pens across.
    open_mark: float = 5
    # Principle 5: a filled round mark (a dot where lines join, a junction), in pens across.
    # A filled mark reads heavier than an open one, so it is smaller (Sam, 2026-12-11).
    filled_mark: float = 4
    # Principle 6: the three text sizes of the drawing, in points, the smallest first.
    texts: tuple[float, float, float] = (6, 7, 8)
    # The title of the title band, in points and bold. The title band is not the drawing.
    title: float = 10
    cap: Cap = "butt"
    join: Join = "miter"
    wire_cap: Cap = "square"

    def __post_init__(self) -> None:
        # `looked()` divides by it, so it can't wait for `Style.check()`.
        if not self.strokes > 0:
            raise ValueError("`look.strokes` has to be more than 0")


Weight = Literal["wire", "fine", "frame"]
"""How heavy a line is: the wire's pen, or `Look.fine` or `Look.frame` of it."""

Size = Literal["small", "middle", "large", "title"]
"""How big a text is: one of the three sizes of `Look.texts`, or `Look.title`."""


@dataclass(frozen=True)
class LineLevel:
    """The weight of a kind of line, and whether it is dashed. A dash is half a module long.

    The weight is a name, or the width of the pen in points. A line that is
    `dotted` has long dashes, with a dot between each two of them.
    """

    weight: Weight | float
    dashed: bool = False
    dotted: bool = False

    def pen(self, width: float, m: float) -> Pen:
        """Return the pen of this kind of line, *width* wide, in a look whose module is *m*."""
        if self.dotted:
            return Pen(width, 3 / 2 * m, (m / 3, m / 5, m / 3))
        return Pen(width, m / 2 if self.dashed else None)


@dataclass(frozen=True)
class TextLevel:
    """The size of a kind of text, whether it is bold, and which way it reads. The size is a name, or a number of points.

    `along` counts on an upright page, for a text about a line or about a
    point on it. When it is True, such a text reads from the bottom up,
    along the line. A preset turns only the texts about a line, such as wire
    numbers. The name of a pin is about its device, so it stays level unless a
    file turns it. Every text of a level page is level.
    """

    size: Size | float
    bold: bool = False
    along: bool = False


@dataclass(frozen=True)
class LineLevels(_ByRole[Stroke, LineLevel]):
    """How heavy each kind of line draws in a style with a look. `ferrule.scene.Stroke` says what each kind is.

    A wire runs through a terminal and into a symbol, so "line" and
    "symbol" share one weight. Sam: "we never make step changes on
    Connected lines".
    """

    line: LineLevel = LineLevel("wire")
    symbol: LineLevel = LineLevel("wire")
    detail: LineLevel = LineLevel("fine")
    link: LineLevel = LineLevel("fine", dashed=True)
    location: LineLevel = LineLevel("fine", dotted=True)
    outline: LineLevel = LineLevel("frame")
    grid: LineLevel = LineLevel("fine")


@dataclass(frozen=True)
class TextLevels(_ByRole[Font, TextLevel]):
    """How each kind of text prints in a style with a look, and the gap around each text.

    `ferrule.scene.Font` says what each kind is. Only the tag of a device is
    bold, because a reader looks for it first. The names of kind "rail" that
    read along a line are those at a page cut, and their references turn
    with them.

    `gap` is the least clear paper between a text and a line, a symbol or
    another text, as a share of the smallest size of `Look.texts`.
    `looked()` makes no gap of the style smaller. `Style.clear_gap` is what a
    page is checked for.
    """

    tag: TextLevel = TextLevel("large", bold=True)
    port: TextLevel = TextLevel("large")
    cable: TextLevel = TextLevel("middle")
    description: TextLevel = TextLevel("middle")
    pin: TextLevel = TextLevel("small")
    number: TextLevel = TextLevel("middle", along=True)
    rail: TextLevel = TextLevel("middle", along=True)
    mark: TextLevel = TextLevel("large")
    note: TextLevel = TextLevel("middle")
    zone: TextLevel = TextLevel("small")
    title: TextLevel = TextLevel("title", bold=True)
    package: TextLevel = TextLevel(24, bold=True)
    caption: TextLevel = TextLevel("small")
    xref: TextLevel = TextLevel("middle")
    gap: float = 1 / 6

    def items(self) -> tuple[tuple[Font, TextLevel], ...]:
        """Return each kind of text and its level, without `gap`."""
        return tuple((name, level) for name, level in super().items() if name != "gap")


Measure = Literal["M", "U", "P", "O", "F"]
"""A measure of `LOOK_SIZES`.

"M" is a module, "U" a grid unit and "P" a pen. "O" is the width of an
open round mark, `Look.open_mark` pens, and "F" the width of a filled round
mark, `Look.filled_mark` pens.
"""

LOOK_SIZES: dict[str, tuple[float, Measure]] = {
    "width": (4, "U"),
    "link_reach": (1 / 2, "M"),
    "box_half_height": (1, "M"),
    "ref_lead": (1 / 3, "M"),
    "ref_half_gap": (1 / 4, "M"),
    "ref_half_height": (1 / 2, "M"),
    "ref_slash_reach": (1 / 4, "M"),
    "plate_half_gap": (1 / 2, "M"),
    "plate_half_height": (1, "M"),
    "slash_reach": (1 / 2, "M"),
    "post": (1, "U"),
    "post_radius": (1 / 2, "O"),
    "hang": (1 / 3, "M"),
    "wedge_height": (2 / 3, "M"),
    "element_step_half": (2 / 3, "M"),
    "element_step": (1 / 2, "M"),
    "bridge_rise": (3 / 4, "M"),
    "push_rod": (1, "M"),
    "head_radius": (1, "M"),
    "dome_radius": (3 / 4, "M"),
    "push_link": (3 / 2, "M"),
    "sense_link": (7 / 6, "M"),
    "push_half": (1 / 2, "M"),
    "push_tail": (1 / 4, "M"),
    "delay_half": (1 / 2, "M"),
    "delay_head": (3 / 4, "M"),
    "delay_radius": (3 / 4, "M"),
    "delay_reach": (3 / 2, "M"),
    "delay_box": (2 / 3, "M"),
    "lever_rod": (2 / 3, "M"),
    "lever": (11 / 12, "M"),
    "lever_head": (5 / 9, "M"),
    "turn_radius": (5 / 9, "M"),
    "turn_head": (2 / 5, "M"),
    "cap_half": (3 / 4, "M"),
    "detent": (1 / 2, "M"),
    "pedal_height": (2 / 3, "M"),
    "element_half_width": (3 / 2, "U"),
    "element_half_height": (1, "M"),
    "resistor_half_height": (2 / 3, "M"),
    "diamond_half": (3 / 2, "M"),
    "inner_half_gap": (1 / 3, "M"),
    "inner_half_height": (2 / 3, "M"),
    "fuse_half_width": (1, "U"),
    "fuse_half_height": (1 / 2, "M"),
    "fuse_bar": (1 / 3, "U"),
    "breaker_radius": (2, "M"),
    # The arc ends more than a pen above the posts. At 1/2, it almost touched them.
    "breaker_rise": (2 / 3, "M"),
    "loop_radius": (1 / 2, "M"),
    "terminal_radius": (1 / 2, "O"),
    "capsule_room": (0.65, "M"),
    "capsule_rise": (1, "M"),
    "capsule_width": (4, "U"),
    "core_slash_half": (1 / 3, "M"),
    "core_slash_rise": (2 / 3, "M"),
    "spare_tail": (1, "M"),
    "chevron_half": (1 / 2, "M"),
    "chevron_pitch": (1, "M"),
    "window_loop": (2 / 3, "M"),
    "window_radius": (1, "M"),
    "window_lead": (7 / 6, "M"),
    "window_stroke": (1 / 3, "M"),
    "coil_radius": (3 / 2, "M"),
    "motor_radius": (3, "M"),
    "round_margin": (1 / 2, "M"),
    "round_pad": (1 / 4, "M"),
    "lamp_radius": (7 / 6, "M"),
    "lamp_gap": (3 / 20, "M"),
    "lamp_ray": (1 / 2, "M"),
    "bolt_half": (1 / 2, "M"),
    "bolt_rise": (1, "M"),
    "horn_half_width": (1, "U"),
    "horn_body": (2 / 3, "U"),
    "horn_flare": (1 / 2, "M"),
    "horn_pad": (2 / 3, "M"),
    "winding_lead": (1, "M"),
    "core_gap": (13 / 12, "M"),
    "core_width": (1 / 3, "M"),
    "winding_gap": (5 / 2, "M"),
    "junction_reach": (3 / 2, "M"),
    "junction_lead": (1 / 3, "M"),
    "junction_radius": (1 / 2, "F"),
    "blade_tilt": (1, "M"),
    "blade_over": (1 / 4, "M"),
    "contactor_radius": (1 / 3, "M"),
    "cross_half": (1 / 3, "M"),
    "isolator_radius": (1 / 5, "M"),
    "thermal_half_width": (1, "U"),
    "thermal_half_height": (1, "M"),
    "thermal_step": (1 / 2, "M"),
    "sensor_half": (1 / 2, "M"),
    "sensor_bar_gap": (1 / 6, "M"),
    "coil_half_along": (1, "M"),
    "transformer_radius": (5 / 4, "M"),
    "transformer_overlap": (1, "M"),
    "interlock_half": (3 / 4, "M"),
    "earth_half": (1, "M"),
    "earth_step": (1 / 3, "M"),
}
"""Each size of `SymbolSizes` in a style with a look, as a count of one measure.

A size across the line is a count of modules, so that it keeps its place on
the ladder of principle 1. A length along the line that a pin binds, such
as the width or the fuse's body, is a count of grid units, because every
pin stands on the grid. The radius of a small round mark is half the width
of an open or a filled mark (principle 5). The circle of an
IEC disconnect is smaller, and is a count of modules.
"""


@dataclass(frozen=True)
class Style:
    """One drawing style: the way that its pages run, its symbols, and its sizes in points.

    Raise `ValueError` for a style whose pages are upright and whose
    border has line numbers (`has_lines`).
    `check()` refuses the other styles that no page can be drawn in.
    """

    def __post_init__(self) -> None:
        if self.has_lines:
            self.circuits.check_line_numbers()

    def check(self) -> None:
        """Raise `ValueError` when no page can be drawn in this style, and say which size is wrong.

        `ferrule.settings` calls it on the style that a file gives, once
        each value is in its place. `looked()` builds styles on the way
        whose sizes the file still changes, so building one checks no size.
        """
        above_zero: dict[str, float] = {
            "zone_columns": self.zone_columns,
            "pitch.unit": self.pitch.unit,
            "pitch.figure_pitch": self.pitch.figure_pitch,
            "contact_scale": self.contact_scale,
            "symbols.post": self.symbols.post,
            "symbols.winding_loops": self.symbols.winding_loops,
        }
        above_zero |= {f"line.{role}.weight": each.width for role, each in self.pens.items()}
        above_zero |= {f"text.{role}.size": each.size for role, each in self.types.items()}
        if self.look is not None:
            above_zero["look.line_gap"] = self.look.line_gap
        for name, size in above_zero.items():
            if not size > 0:
                raise ValueError(f"`{name}` has to be more than 0")
        if self.symbols.breaker_radius < self.symbols.post:
            # The arc of a breaker runs through both posts.
            raise ValueError("`symbols.breaker_radius` can't be less than `symbols.post`")
        if self.pitch.figure_stub < 2:
            # A jumper between two terminals of a block stands halfway along their stubs.
            raise ValueError(
                "`pitch.figure_stub` has to be 2 or more, so that a jumper stands clear of the block"
            )
        if self.has_zones and not self.zone_rows:
            raise ValueError(
                "`zone_rows` has to have a letter for each zone row, because the border prints"
                " the letters"
            )
        edge = self.margin + self.zone_band
        if self.page_width <= 2 * edge or self.page_height <= 2 * edge + self.title_height:
            raise ValueError(
                "the page has no room inside its border. Choose a larger `sheet_size`, or make"
                " `margin`, `zone_band` or `title_height` smaller"
            )

    def __hash__(self) -> int:
        # A style is a key of the caches of the symbols, and hashing every size of it on each
        # call is slow. A style never changes, so its hash is worked out once. It hashes the
        # fields that `__eq__` compares, as the hash of a frozen dataclass does.
        return self._hash

    @cached_property
    def _hash(self) -> int:
        return hash(tuple(getattr(self, f.name) for f in fields(self)))

    def __getstate__(self) -> dict[str, object]:
        # The hash of a string differs between two runs of Python. So a pickled or copied
        # style leaves its hash behind, and works it out again where it is used.
        return {name: value for name, value in self.__dict__.items() if name != "_hash"}

    # Which way the lines of the rows run on every ladder page. `LEVEL` draws rungs, from
    # left to right. `UPRIGHT` draws paths down the page, side by side. This is the one home
    # of the direction, and it does not depend on `symbol_set`.
    circuits: Flow = LEVEL

    # The foot of the page: the depth of the band between the return rail and the end of the
    # room for the rows, in grid units. The return rail of each block then
    # stands at one place on every page, and the loads stand in line before it. So a reader
    # finds them at the same height on each page. The rail of a page stands elsewhere when
    # its circuits, or its lists and comments, are too long for that place. None draws no
    # such band, and the rows end halfway along the page or further.
    foot: int | None = None

    # The paper, and which way it lies. No source asks for 11 x 17 inches. Neither setting
    # changes the way that the circuits run.
    sheet_size: Paper = PAPERS["11x17"]
    sheet_layout: Literal["landscape", "portrait"] = "landscape"

    # The border: an outer frame, a band for the zone labels, and the inner frame.
    margin: float = 18
    zone_band: float = 14
    zone_rows: str = "ABCDEFGHIJK"
    zone_columns: int = 14
    # What the border's bands print, and what a reference names.
    border: Border = "both"
    # How the `ferrule` command numbers a wire that has no number in the lock or in a row.
    wire_numbers: WireNumbers = "sequential"
    # The title band, its columns and the inset of its text.
    title_height: float = 54
    title_split: float = 0.45
    title_sheet_width: float = 120
    title_inset: float = 6
    caption_gap: float = 4

    # The marks on wires: a dot where lines join, an arrow where a point leaves the sheet,
    # and a hop where a line crosses another that it does not join.
    dot: float = 1.6
    # An arrow is about 8 widths of a wire long and 6 wide. Most published drawings have arrows that
    # are longer than they are wide, and two of the six that we measured have about this size.
    arrow_length: float = 6
    arrow_width: float = 4.5
    hop: float = 3
    # How a line crosses another that it does not join: "hop" arcs the
    # line along the row over the other, and "plain" draws both straight, with no dot. US
    # readers know the first, and IEC readers the second.
    crossing: Literal["hop", "plain"] = "hop"

    # The gaps between text and what it labels.
    label_gap: float = 3
    pin_gap: float = 1
    text_gap: float = 2
    # The least space between a text and an upright line that runs beside it.
    line_clear: float = 3

    # The figure of a device drawn as a block. The figures of a page stand in columns at least
    # `figure_edge` from the side of the inner frame, the first one of a column at least
    # `figure_top` below it, each at least `figure_gap` under the one before. A terminal's
    # name starts `figure_label` inside its face. The mark under a row's part that points to
    # the figure is a box `figure_mark` wide and `figure_mark_height` tall. The sizes that
    # place a line or a terminal of a figure are counts of `pitch`.
    figure_edge: float = 12
    figure_top: float = 10
    figure_gap: float = 22
    figure_label: float = 14
    figure_mark: float = 6
    figure_mark_height: float = 4

    # The grid unit and the gaps of a page, each a whole number of units.
    pitch: Pitch = field(default_factory=Pitch)

    # Whether the pages draw the spare conductors that have no note: a stub for each spare
    # core of a field cable that no `show=` lists, and a line such as "WH spare" under a sensor
    # with a cordset. `draw_spares` in ferrule.toml sets it.
    draw_spares: bool = True

    # Whether the pages draw a contact list by each coil. "auto" draws a list for each coil
    # that moves a contact, with a line for each contact. "off" draws no list, and prints the
    # references of the contacts under the coil. The picture on a line is the symbol of the
    # contact at `contact_scale` of its size in the rows, with its hinge at the left.
    contact_images: Literal["auto", "off"] = "auto"
    contact_scale: float = 0.6

    # Which end of the lines the texts of `comment()` stand at. "end" is a column right of the
    # return rail on a level page, and a band along the foot of an upright one. "start" is a
    # column left of the first rail, or a band along the head. No text is wider than
    # `Pitch.comment`.
    comments: Literal["end", "start"] = "end"

    # The set of symbols that the sheets draw, a key of `ferrule.symbols.SYMBOLS`, and
    # the sizes that its symbols are built from.
    symbol_set: SymbolSet = "ansi"
    symbols: SymbolSizes = field(default_factory=SymbolSizes)
    pens: Pens = Pens()
    types: Types = Types()

    # Where the grid prints pin names and terminals.
    labels: LabelStyle = LabelStyle()

    # How heavy each kind of line and of text is, and which way a text reads. `looked()` works out
    # `pens` and `types` from these two and the look. To change the look of one kind, change
    # its field here. To change every fine line, change `Look.fine`, and to change a text
    # size, change `Look.texts`. The placement measures each text in the size and the weight
    # that this gives it.
    line: LineLevels = LineLevels()
    text: TextLevels = TextLevels()

    # The relations that the sizes above come from, or None for sizes that no relation
    # ties. `looked()` sets it, with every size that it works out. With None, nothing reads
    # `line` and `text`, and `pens` and `types` keep the sizes that they have. A ferrule.toml
    # with `look = "none"` still works, because `ferrule.settings` works them out from the look
    # of the preset.
    look: Look | None = None

    @property
    def page_width(self) -> float:
        """The width of a page, in points."""
        paper = self.sheet_size
        return paper.width if self.sheet_layout == "landscape" else paper.height

    @property
    def page_height(self) -> float:
        """The height of a page, in points."""
        paper = self.sheet_size
        return paper.height if self.sheet_layout == "landscape" else paper.width

    @property
    def clear_gap(self) -> float:
        """The least clear paper that a text needs on each side: the smallest gap of the style.

        A `ferrule.toml` can make one gap smaller, and a text then stands that
        near on purpose.
        """
        return min(self.label_gap, self.pin_gap, self.text_gap, self.line_clear)

    @property
    def has_zones(self) -> bool:
        """Whether the border prints the zones."""
        return self.border in ("both", "zones")

    @property
    def has_lines(self) -> bool:
        """Whether line numbers stand beside the left rail, and a reference names a line."""
        return self.border != "zones"

    @property
    def sizes(self) -> SymbolSizes:
        """The sizes of `symbols` in points: each size times the grid unit."""
        return _in_points(self.symbols, self.pitch.unit)

    def on_grid(self, x: float) -> float:
        """Return *x*, or the grid line that *x* is on but for a rounding error.

        The unit of 0.1 inch is not a whole number of points, so two sums
        that reach one grid line can differ in their last bit. This returns
        the same number for both, the line's count times the unit. The
        board compares places exactly, so every place on the grid goes
        through here once it is a sum.
        """
        unit = self.pitch.unit
        n = round(x / unit)
        return n * unit if abs(x - n * unit) < 1e-6 else x

    @property
    def free_end(self) -> float:
        """How far a free end of a wire stops short of its place, so that its cap ends there.

        Under a look whose solid wires end with a square cap, the cap reaches
        half a pen past the end of the line (`Look.wire_cap`). An end that
        touches no other line, symbol or mark is free, and it stops half a
        pen short. With no look, a cap that is not square, or a dashed pen,
        it stops at its place. What draws a line knows whether its end is
        free, and draws it with `ferrule.scene.Line.stopped()`.
        """
        pen = self.pens["line"]
        if self.look is None or self.look.wire_cap != "square" or pen.dash is not None:
            return 0.0
        return pen.width / 2

    # Each size below is a count of `pitch`, in points.

    @property
    def grid(self) -> float:
        """The grid unit. Every pin of every symbol falls on this grid, and a symbol's width rounds up to it."""
        return self.pitch.unit

    def with_usual_foot(self) -> Style:
        """Return this style with the `foot` that goes with the way that its circuits run."""
        return replace(self, foot=FOOT[self.circuits])

    @property
    def line_gap(self) -> float:
        """The space between two lines of one part, such as two poles of a breaker.

        The placement makes it wider for a part whose texts need more (`ferrule.grid.symbol.roomy`).
        """
        return self.pitch.pole * self.pitch.unit

    @property
    def lead(self) -> float:
        """The least length of the line between two symbols of a row."""
        return self.pitch.lead * self.pitch.unit

    @property
    def row_clear(self) -> float:
        """The least space between the lowest thing that a row prints and the highest thing that the next row prints."""
        return self.pitch.row_gap * self.pitch.unit

    @property
    def block_gap(self) -> float:
        """The least space between two blocks on a sheet's top level."""
        return self.pitch.block_gap * self.pitch.unit

    @property
    def earth_stub(self) -> float:
        """The length of the stub from an earth pin to its earth mark, and of the stub of a return.

        The placement makes it longer for a pin with a long name (`ferrule.grid.symbol.roomy`).
        """
        return self.pitch.stub * self.pitch.unit

    @property
    def earth_half(self) -> float:
        """How far the first bar of an earth mark reaches to each side of its stub."""
        return self.sizes.earth_half

    @property
    def earth_step(self) -> float:
        """The space between two bars of an earth mark. Each bar is this much shorter at each end than the bar before it."""
        return self.sizes.earth_step

    @property
    def earth_extent(self) -> tuple[float, float]:
        """How far an earth mark reaches past the end of its stub, and how far to each side of the stub.

        The last bar of the mark stands the first number past the end of
        the stub. The first bar reaches the second number to each side.
        """
        return 2 * self.earth_step, self.earth_half

    @property
    def lane(self) -> float:
        """The width of a column of the grid that an upright line runs in."""
        return self.pitch.lane * self.pitch.unit

    @property
    def label_room(self) -> float:
        """The least room for the labels that stand beside a symbol on an upright path."""
        return self.pitch.label_room * self.pitch.unit

    @property
    def comment_width(self) -> float:
        """The most width that the text of a `comment()` takes on a page."""
        return self.pitch.comment * self.pitch.unit

    @property
    def figure_pitch(self) -> float:
        """The space between two terminals along a face of a figure."""
        return self.pitch.figure_pitch * self.pitch.unit

    @property
    def figure_terminal(self) -> float:
        """How far inside its face the circle of a figure's terminal is."""
        return self.pitch.figure_terminal * self.pitch.unit

    @property
    def figure_stub(self) -> float:
        """The length of the stub out from a face of a figure."""
        return self.pitch.figure_stub * self.pitch.unit

    @property
    def figure_body(self) -> float:
        """The least width of the body of a figure."""
        return self.pitch.figure_body * self.pitch.unit

    @property
    def figure_band(self) -> float:
        """The depth of the band of a figure's body that a face on the top or the bottom takes."""
        return self.pitch.figure_band * self.pitch.unit


@cache
def _in_points(sizes: SymbolSizes, unit: float) -> SymbolSizes:
    """Return *sizes* with each length times *unit*. A count, such as `winding_loops`, stays."""
    return replace(
        sizes, **{f.name: getattr(sizes, f.name) * unit for f in fields(sizes) if f.type == "float"}
    )


def module(look: Look) -> float:
    """Return the module of *look* in grid units: a quarter of its line gap."""
    return look.line_gap / 4


def pen(look: Look) -> float:
    """Return the pen of *look* in grid units: its line gap over `Look.strokes`."""
    return look.line_gap / look.strokes


def _points(size: str | float, named: Mapping[Any, float]) -> float:
    """Return *size* in points. A name has its size in *named*."""
    return named[size] if isinstance(size, str) else size


def looked(style: Style, look: Look = Look()) -> Style:
    """Return *style* with *look*, and with every pen, text size and symbol size worked out from it.

    `Style.line` says which pen each kind of line takes. `Style.text` says
    which size each kind of text takes, whether it is bold and which way it reads. The gaps
    between a text and what it labels are shares of the smallest size of `Look.texts`, and none
    is less than the clear gap (`TextLevels.gap`). A size of a
    symbol is its count in `LOOK_SIZES`. The grid unit, the pole pitch and
    every other gap of `Pitch` stay as *style* has them.
    """
    unit = style.pitch.unit
    per: dict[Measure, float] = {
        "M": module(look),
        "U": 1.0,
        "P": pen(look),
        "O": look.open_mark * pen(look),
        "F": look.filled_mark * pen(look),
    }
    counts = {name: count * per[measure] for name, (count, measure) in LOOK_SIZES.items()}
    p = pen(look) * unit
    m = module(look) * unit
    small, middle, large = look.texts
    clear = style.text.gap * small
    weights: dict[Weight, float] = {"wire": p, "fine": look.fine * p, "frame": look.frame * p}
    sizes: dict[Size, float] = {
        "small": small,
        "middle": middle,
        "large": large,
        "title": look.title,
    }
    return replace(
        style,
        look=look,
        symbols=replace(style.symbols, **counts),
        pens=Pens(
            **{
                role: line.pen(_points(line.weight, weights), m)
                for role, line in style.line.items()
            }
        ),
        types=Types(
            **{
                role: Type(_points(t.size, sizes), t.bold, t.along)
                for role, t in style.text.items()
            }
        ),
        dot=look.filled_mark / 2 * p,
        hop=m / 2,
        label_gap=max(small / 2, clear),
        line_clear=max(small / 2, clear),
        text_gap=max(small / 3, clear),
        pin_gap=clear,
    )


# The styles that ferrule ships, by name, each with the default `Look`.
PRESETS: dict[str, Style] = {
    "us": looked(Style()),
    "iec": looked(
        Style(
            circuits=UPRIGHT,
            foot=FOOT[UPRIGHT],
            border="zones",
            symbol_set="iec",
            labels=LabelStyle(terminals="split"),
            crossing="plain",
        )
    ),
}

# The style of a project that names no preset.
STYLE = PRESETS["us"]

# The types whose values a ferrule.toml writes as a name, such as `circuits = "vertical"`.
NAMED: Mapping[type, Mapping[str, object]] = {Style: PRESETS, Flow: FLOWS, Paper: PAPERS}

# The fields that only `looked()` sets, and the field that a ferrule.toml sets in place of each.
WORKED_OUT: Mapping[str, str] = {"pens": "line", "types": "text"}

_PAPER = ('sheet_size = "letter"', 'sheet_layout = "portrait"')

# Each key that a ferrule.toml can't have, and the settings to write in place of it. The hint of
# the finding for the key names them. The settings for a page in points are examples.
INSTEAD: Mapping[str, tuple[str, ...]] = {
    **{name: (key,) for name, key in WORKED_OUT.items()},
    "page_width": _PAPER,
    "page_height": _PAPER,
}
