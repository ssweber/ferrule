"""The checks on the windows of sensors: one with no wire, a jumper through one, and the current through one."""

from __future__ import annotations

from collections.abc import Set

from ferrule.checks._common import amps_text, at_least, joined, load_level, rating_at
from ferrule.checks.pins import _checked
from ferrule.currents import pole_current
from ferrule.findings import Finding, finding, site
from ferrule.hints import Code, Hint, New
from ferrule.ids import BankId, TerminalId
from ferrule.parts import Load, Through, Window
from ferrule.phasors import Sum
from ferrule.project import Element, name_order, py_name
from ferrule.quantities import AmpRange, Ratio
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, points_of, voltages


def unconnected_windows(model: Model) -> list[Finding]:
    """Report each window that no row names, and each place in a row where no wire passes through one.

    The window of a sensor with a bare `.spare()` may be empty. A device
    that has a finding is not reported again. An `Or` of named points starts
    new lines, so a sensor before it has no wire. Any mistake can keep a wire
    from a row, so the check looks at such places once the file has no error.
    """
    project, windows = model.project, model.collected.windows
    named = {(id(el.device), el.part) for el in windows}
    spare = {id(d.device) for d in project.spare_decls if not d.what}
    left_out = project.left_out
    reported = {id(rec) for rec in [*project.named, *left_out.devices, *left_out.entries]}
    found = [
        finding(
            "unconnected-window",
            site(rec.where, f"no line passes through {rec.part_text(name)}"),
            hint=Hint(
                "name it in the wire() header of the row whose line it measures: ",
                Code("with power(", New("L1"), "), wire(", rec.part_code(name), "): ..."),
            ),
        )
        for rec in project.devices
        if _checked(model, rec) and id(rec) not in spare | reported
        for name, part in rec.parts.items()
        if isinstance(part, Window) and (id(rec), name) not in named
    ]
    if any(f.level == "error" for f in [*project.findings, *model.collected.findings]):
        return found
    wired = {id(el) for c, _ in model.wire_of for el in c.windows}
    return found + [
        finding(
            "unconnected-window",
            site(el.where, "no wire of the row passes through this window"),
            hint=Hint(
                "name it between two places that a wire of the row joins. An Or of named points "
                "starts lines of its own, so name the sensor after it: ",
                Code("wire(Or(", New("A"), ", ", New("B"), "), ", el.words, ")"),
            ),
        )
        for el in windows
        if id(el) not in wired
    ]


def window_jumper(model: Model) -> list[Finding]:
    """Report each window that a jumper of one strip passes through, because no row draws a jumper."""
    found: dict[int, Finding] = {}
    for c, _ in model.wire_of:
        a, b = (model.collected.nodes[end].id for end in (c.a, c.b))
        if not isinstance(a, TerminalId | BankId) or not isinstance(b, TerminalId | BankId):
            continue
        for el in c.windows if a.tag == b.tag else ():
            found.setdefault(
                id(el),
                finding(
                    "window-jumper",
                    site(el.where, f"the jumper from {a} to {b} passes through this window"),
                    hint="end the row on a terminal of another strip, or name the sensor in the "
                    "row that runs to the load",
                ),
            )
    return list(found.values())


def sensor_current(model: Model) -> list[Finding]:
    """Warn about each sensor that reads about zero, and about each that carries more than it measures.

    - `sensor-lines`: every line of a motor passes through a window that is
      not marked `all_lines`, so their currents add up to about zero. A motor
      with more than three leads has three lines.
    - `sensor-range`: the current of the one line that passes is over the
      top of the stated range, or over the primary current of the ratio.
      Several places can name one sensor. When they are on different points,
      their currents may cancel in the opening, so there is no warning.

    `_carried()` finds the current at one end of the wires. Only a current
    that surely flows counts (currents.py). So a sensor in the line of
    several motors counts those that run together for sure. A current that
    neither end tells gives no warning, as between two terminals or in a line
    that feeds two breakers. A sensor gets one warning, at the first place in
    the file.
    """
    # The wires that pass at each place that names a window, by their point.
    passing: dict[int, tuple[Element, dict[int, set[int]]]] = {}
    for c, index in model.wire_of:
        wire = model.wires[index]
        # A later wire of a chain starts at a screw past the window (chain.py).
        if wire.chain in (None, wire.connection.a, wire.connection.b):
            for el in c.windows:
                points = passing.setdefault(id(el), (el, {}))[1]
                points.setdefault(wire.point, set()).add(index)
    # The wires on each screw, by index. A tie, such as to a mounted device, counts as -1.
    on: dict[int, set[int]] = {}
    ends = [(i, wire.connection) for i, wire in enumerate(model.wires)]
    ends += [(-1, c) for c in model.connections if c.kind in ("mount", "bar", "join", "link")]
    for index, c in ends:
        on.setdefault(c.a, set()).add(index)
        on.setdefault(c.b, set()).add(index)
    # The points that pass through each sensor, over all the places that name it.
    through: dict[tuple[int, str | None], set[int]] = {}
    for el, points in passing.values():
        through.setdefault((id(el.device), el.part), set()).update(points)
    found: dict[tuple[int, str | None], Finding] = {}
    for el, points in sorted(
        passing.values(), key=lambda x: (x[0].where.file, x[0].where.line, x[0].where.col)
    ):
        key, window = (id(el.device), el.part), el.device.parts[el.part or ""]
        if key in found or (isinstance(window, Window) and window.all_lines):
            continue
        each = [_carried(model, wires, on) for wires in points.values()]
        warning = None
        if len(each) > 1:
            warning = _reads_zero(model, el, [loads for _, loads in each])
        elif len(through[key]) == 1:
            warning = _over_range(el, each[0][0])
        if warning is not None:
            found[key] = warning
    return list(found.values())


def _carried(
    model: Model, wires: Set[int], on: dict[int, set[int]]
) -> tuple[Sum, tuple[LoadVolts, ...]]:
    """Return the current that surely flows in *wires*, and each load that may draw one there.

    *wires* are on one point. When they are all that one screw has, their
    current is that of the one pole or load behind the screw. When no screw
    tells the current, the sum is empty.
    """
    ends = [model.wires[i].connection for i in wires]
    for n in sorted({c.a for c in ends} | {c.b for c in ends}):
        rec, pin = model.collected.nodes[n].device, model.collected.nodes[n].pin
        if rec is None or pin is None or on[n] != wires:
            continue
        behind = [name for name, part in rec.parts.items() if pin in part.pin_names]
        match [rec.parts[name] for name in behind]:
            case [Through() as part]:
                sides = [pin in (a.name, b.name) for a, b in (*part.poles, *part.nc)]
                if sides.count(True) == 1:
                    carries = pole_current(model, (rec, behind[0], sides.index(True)))
                    if carries.loads and not carries.shared:
                        return carries.sure, carries.loads
            # The lines of a larger load, such as a motor with six leads, may carry less than its draw.
            case [Load() as part] if len(part.pins) <= 3:
                load = next(
                    x for x in voltages(model).loads if x.rec is rec and x.part == behind[0]
                )
                known = isinstance(load.amps, int | float) and not load.mixed
                return Sum(load.amps, (load,)) if known else Sum(), (load,)
    return Sum(), ()


def _reads_zero(model: Model, el: Element, lines: list[tuple[LoadVolts, ...]]) -> Finding | None:
    """Return the warning that *el* is around all lines of a motor, or None. *lines* has the loads of each."""
    carried = [x for loads in lines for x in loads if x.part in x.rec.motors]
    whole = {
        py_name(x.rec.tag)
        for x in carried
        if sum(y.rec is x.rec for y in carried)
        >= max(2, min(3, len(points_of(model, x.rec, x.pins))))
    }
    if not whole:
        return None
    return finding(
        "sensor-lines",
        site(
            el.where,
            f"all lines of {joined(sorted(whole, key=name_order))} pass through this sensor, "
            "so it reads about zero",
        ),
        hint=Hint(
            "put it around one line: ",
            Code("wire((", el.words, ", ..." * (len(lines) - 1), "))"),
            ". A GroundFaultTransformer goes around all lines",
        ),
        level="warning",
    )


def _over_range(el: Element, current: Sum) -> Finding | None:
    """Return the warning that *current* is over what the sensor of *el* states that it measures, or None."""
    tag = py_name(el.device.tag)
    for value in el.device.values:
        match value.quantity:
            case AmpRange(high=top) if el.part in value.parts:
                over, need = f"range of {value.quantity}", "range"
            case Ratio(primary=top) if el.part in value.parts:
                over, need = f"primary current of {amps_text(top)}", "primary current"
            case _:
                continue
        if load_level(current.amps, top) == "error":
            loads = joined([x.text for x in current.loads])
            label = f"{amps_text(current.amps)} for {loads} passes through {tag}, over its {over}"
            least = f"{at_least(current.amps)} A"
            hint = f"use a {tag} with a higher {need}. The loads on this line draw {least} or more"
            return finding("sensor-range", rating_at(value, label), hint=hint, level="warning")
    return None
